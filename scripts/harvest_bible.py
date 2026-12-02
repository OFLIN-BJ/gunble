#!/usr/bin/env python3
"""
harvest_bible.py — GunbleHarvester (outil du projet Gunble)
===========================================================
Récolte dans le lexique aligné de la Bible (produit par GunbleAligner) les mots gun
qui ne sont pas encore dans le dictionnaire, et écrit un BROUILLON de lot de
propositions (data/proposals/<lot>.yaml) à relire avant génération.

Critères (réglables) :
  - le mot apparaît dans au moins --min-verses versets ;
  - il s'aligne avec un mot français PORTEUR DE SENS (hors « et, de, le… ») avec un
    score ≥ --min-score (ou un mot anglais avec un score ≥ --min-score + 0.05) ;
  - ce n'est pas un nom propre (Moïse, Juda…) : ceux-là partent dans
    data/corpus/bible-bwl23/noms-propres.tsv ;
  - sa forme de base n'est couverte par aucune entrée ni aucun autre lot.

Les formes qui ne diffèrent que par les tons sont regroupées si elles s'alignent
sur le même mot français, et séparées sinon (ex : mí « nous » / mì « vous »).

Usage :
    python scripts/harvest_bible.py --lot bible-lot-02 --max 250
    python scripts/harvest_bible.py --lot bible-lot-02 --force   # écrase un brouillon existant

Ensuite : relire le brouillon, puis
    python scripts/align_bible.py --lot data/proposals/bible-lot-02.yaml
    python scripts/build_proposed_entries.py data/proposals/bible-lot-02.yaml
"""

import argparse
import csv
import json
import re
import sys
import unicodedata
from collections import Counter, defaultdict
from datetime import date
from pathlib import Path

try:
    import yaml
except ImportError:
    print("[ERREUR] Dépendance manquante. Exécutez : pip install pyyaml")
    sys.exit(1)

# lecture rapide (analyseur C) quand il est disponible
yaml.safe_load = lambda s: yaml.load(s, Loader=getattr(yaml, "CSafeLoader", yaml.SafeLoader))

sys.path.insert(0, str(Path(__file__).resolve().parent))
from extract_ecc_corpus import normalize_form, skeleton  # noqa: E402
from align_bible import base_form  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
BIBLE_DERIVED = ROOT / "data" / "corpus" / "bible-bwl23"
HYMN_FORMS = ROOT / "data" / "corpus" / "ecc-cantiques" / "formes.tsv"
PROPOSALS = ROOT / "data" / "proposals"
ENTRIES = ROOT / "data" / "entries"

STOP_FR = set("""a à ai ait au aux avec avait avaient avez avons ayant c ce ceci cela celle celles celui ces cet cette
chacun chez comme d dans de des donc dont du elle elles en encore est et étaient était été être eu eux fut furent
il ils j je l la le les leur leurs lui m ma mais me même mes moi mon n ne ni nos notre nous on ont ou où par
pas plus point pour qu que quel quelle qui s sa sans se ses si son sont sous sur t ta te tes toi ton tous tout
toute toutes tu un une vos votre vous y voici voilà ainsi alors aussi car contre entre vers après avant
dit dis dirent disant afin lorsque quand comme parce selon jusqu point celui ceux cela""".split())
STOP_EN = set("""a an and are as at be been but by did do for from had has have he her him his i if in into is it its
me my no not of on or our shall she so that the thee their them then there these they thine this those thou thy
to unto up upon us was we were what when which who whom will with ye you your said saith also all any hath
let shalt wilt art one out over""".split())

RE_CAND = re.compile(r"^(.+?) \(([\d.]+), (\d+)\)$")
RE_WORDS = re.compile(r"[^\W\d_][\ẁ-ͯ']*", re.UNICODE)


def parse_cands(cell: str):
    out = []
    for part in (cell or "").split(" | "):
        m = RE_CAND.match(part.strip())
        if m:
            out.append((m.group(1), float(m.group(2)), int(m.group(3))))
    return out


def best_content(cands, stop):
    return [c for c in cands if c[0] not in stop and len(c[0]) > 1]


# --- Noms propres ----------------------------------------------------------------------
def capital_ratio(verses_path: Path):
    """Pour chaque mot (minuscule) : part des occurrences avec majuscule hors début de phrase,
    et l'écriture avec majuscule la plus fréquente (« Joseph », « Jelusalẹm »)."""
    cap, tot = Counter(), Counter()
    surfaces = defaultdict(Counter)
    with open(verses_path, encoding="utf-8") as f:
        for line in f:
            text = unicodedata.normalize("NFC", json.loads(line)["text"])
            for sent in re.split(r"[.!?;:]\s+", text):
                words = RE_WORDS.findall(sent)
                for w in words[1:]:  # le 1er mot d'une phrase est toujours en majuscule
                    w = w.strip("'")
                    key = w.lower()
                    tot[key] += 1
                    if w[:1].isupper():
                        cap[key] += 1
                        surfaces[key][w] += 1
    ratios = {k: cap[k] / tot[k] for k in tot if tot[k] >= 3}
    display = {k: c.most_common(1)[0][0] for k, c in surfaces.items()}
    return ratios, display


# --- Couverture existante ----------------------------------------------------------------
def covered_bases(own_lot: str) -> set:
    """Formes déjà couvertes par le dictionnaire, SANS les entrées du lot en cours
    (sinon relancer la récolte d'un lot ferait sauter ses propres mots)."""
    bases = set()
    for p in ENTRIES.glob("*.yaml"):
        d = yaml.safe_load(p.read_text(encoding="utf-8")) or {}
        if own_lot in (d.get("tags") or []):
            continue
        bases.add(base_form(str(d.get("headword", "")).lower()))
        for a in d.get("attested_forms") or []:
            bases.add(base_form(str(a.get("form", "")).lower()))
        for e in (d.get("provenance") or {}).get("evidence") or []:
            if e.get("form"):
                bases.add(base_form(e["form"]))
    return {b for b in bases if b}


def harvest_expressions(bible_dir: Path, lex_rows: list, max_n: int, min_verses: int = 12,
                        min_score: float = 0.45, min_gain: float = 0.15) -> list:
    """Suites de 2-3 mots gun dont le sens naît de la combinaison.

    On garde une suite si elle s'aligne sur un mot français porteur de sens avec un score
    de Dice supérieur d'au moins `min_gain` à celui du meilleur de ses mots pris seul
    (ex : « dù ahọlu » s'aligne sur « régna » bien mieux que « dù » ou « ahọlu » seuls).
    """
    from align_bible import aligned_refs, load_version, tokens_gun, tokens_target
    gun, fr = load_version(bible_dir / "BWL23"), load_version(bible_dir / "LSG")
    refs, _bad = aligned_refs(gun, fr)
    g_tok = {r: tokens_gun(gun[r]["text"]) for r in refs}
    f_sets = {r: set(tokens_target(fr[r]["text"])) for r in refs}
    w_vs, f_vs, ng_vs = defaultdict(set), defaultdict(set), defaultdict(set)
    for r in refs:
        for t in g_tok[r]:
            w_vs[t].add(r)
        for t in f_sets[r]:
            f_vs[t].add(r)
        toks = g_tok[r]
        for n in (2, 3):
            for i in range(len(toks) - n + 1):
                ng_vs[tuple(toks[i:i + n])].add(r)
    function_words = {w for w, _ in sorted(w_vs.items(), key=lambda kv: -len(kv[1]))[:40]}
    gloss = {}
    for r in lex_rows:
        c = best_content(parse_cands(r["candidats_fr"]), STOP_FR)
        if c:
            gloss[r["forme"]] = c[0][0]

    found = []
    for ng, vs in ng_vs.items():
        if len(vs) < min_verses or all(t in function_words for t in ng):
            continue
        co = Counter()
        for r in vs:
            co.update(f_sets[r])
        best = None
        for t, c in co.items():
            if t in STOP_FR or len(t) < 3 or len(f_vs[t]) < min_verses:
                continue
            d = 2 * c / (len(vs) + len(f_vs[t]))
            if best is None or d > best[1]:
                best = (t, d)
        if best is None or best[1] < min_score:
            continue
        t, d = best
        comp = max(2 * len(w_vs[w] & f_vs[t]) / (len(w_vs[w]) + len(f_vs[t])) for w in ng)
        if d - comp >= min_gain:
            found.append((ng, t, d, comp, len(vs)))

    # une seule expression par paire (mots, sens) : on écarte les suites contenues dans une autre retenue
    found.sort(key=lambda x: (-x[2], -x[4]))
    kept = []
    for ng, t, d, comp, n in found:
        s = " ".join(ng)
        if any(t == kt and (s in " ".join(kng) or " ".join(kng) in s) for kng, kt, *_ in kept):
            continue
        kept.append((ng, t, d, comp, n))
    kept.sort(key=lambda x: -(x[2] * x[4]))
    out = []
    for ng, t, d, comp, n in kept[:max_n]:
        out.append({
            "goun": " ".join(ng),
            "hw": " ".join(normalize_form(w) for w in ng),
            "fr": t,
            "seg": [[w, gloss.get(w, "?")] for w in ng],
            "bible_ngram": list(ng),
            "d": "a_classer",
            "c": round(min(0.85, 0.3 + 0.6 * d), 2),
            "q": [f"Alignement biblique : « {t} » {d:.2f} pour l'expression, contre {comp:.2f} au mieux "
                  f"pour un mot seul ({n} versets)."],
        })
    return out


def guess_pos(fr: str, en: str) -> str:
    if en.endswith(("ed", "eth")) or fr.endswith(("er", "ir", "èrent", "irent", "urent")):
        return "verbe"
    if fr.endswith(("ment",)) and len(fr) > 6:
        return "adverbe"
    return "nom"


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--lot", default="bible-lot-02", help="Nom du lot à créer (défaut bible-lot-02)")
    ap.add_argument("--bible-dir", type=Path, default=ROOT.parent / "bible" / "data",
                    help="Bibles locales (pour repérer les noms propres)")
    ap.add_argument("--min-verses", type=int, default=6)
    ap.add_argument("--min-score", type=float, default=0.45)
    ap.add_argument("--max", type=int, default=250, help="Nombre maximal d'entrées proposées")
    ap.add_argument("--force", action="store_true", help="Écraser un brouillon existant")
    ap.add_argument("--names", action="store_true", help="Ajouter les noms propres au lot (catégorie nom_propre)")
    ap.add_argument("--expressions", action="store_true", help="Récolter aussi les expressions de 2-3 mots")
    ap.add_argument("--expr-max", type=int, default=80, help="Nombre maximal d'expressions (défaut 80)")
    args = ap.parse_args()

    out_yaml = PROPOSALS / f"{args.lot}.yaml"
    if out_yaml.exists() and not args.force:
        print(f"[ARRÊT] {out_yaml.relative_to(ROOT)} existe déjà (il a peut-être été relu à la main). "
              f"Utilisez --force pour l'écraser.")
        sys.exit(1)

    rows = list(csv.DictReader(open(BIBLE_DERIVED / "lexique-aligne.tsv", encoding="utf-8"), delimiter="\t"))
    cap_gun, disp_gun = capital_ratio(args.bible_dir / "BWL23" / "verses.jsonl")
    cap_fr, disp_fr = capital_ratio(args.bible_dir / "LSG" / "verses.jsonl")
    _cap_en, disp_en = capital_ratio(args.bible_dir / "KJV" / "verses.jsonl")
    covered = covered_bases(args.lot)
    for lot_file in PROPOSALS.glob("*.yaml"):
        if lot_file.stem == args.lot:
            continue
        lot = yaml.safe_load(lot_file.read_text(encoding="utf-8")) or {}
        for it in lot.get("entries", []):
            covered.add(base_form(it["hw"].lower()))
            for x in list(it.get("f", [])) + list(it.get("bible", [])):
                covered.add(base_form(str(x).lower()))
    hymn_skels = set()
    if HYMN_FORMS.exists():
        hymn_skels = {skeleton(r["forme"]) for r in csv.DictReader(open(HYMN_FORMS, encoding="utf-8"), delimiter="\t")}

    groups = defaultdict(list)       # (base, fr) -> [row...]
    proper, skipped = [], Counter()
    for r in rows:
        form, n_vers = r["forme"], int(r["nb_versets"])
        base = base_form(form)
        if n_vers < args.min_verses or len(base) < 2 or base.strip("'").isdigit():
            skipped["rare"] += 1
            continue
        fr = best_content(parse_cands(r["candidats_fr"]), STOP_FR)
        en = best_content(parse_cands(r["candidats_en"]), STOP_EN)
        ok_fr = bool(fr) and fr[0][1] >= args.min_score
        ok_en = bool(en) and en[0][1] >= args.min_score + 0.05
        if not (ok_fr or ok_en):
            skipped["alignement_faible"] += 1
            continue
        top_fr = fr[0][0] if fr else ""
        if cap_gun.get(form, 0) >= 0.7 or (top_fr and cap_fr.get(top_fr, 0) >= 0.7):
            proper.append((form, int(r["frequence"]), top_fr, en[0][0] if en else "",
                           fr[0][1] if fr else (en[0][1] if en else 0)))
            continue
        if base in covered:
            skipped["deja_couvert"] += 1
            continue
        groups[(base, top_fr or (en[0][0] if en else ""))].append((r, fr, en))

    # --- Construction des propositions ------------------------------------------------------
    items = []
    for (base, _key), members in groups.items():
        members.sort(key=lambda m: -int(m[0]["frequence"]))
        r0, fr, en = members[0]
        forms = [m[0]["forme"] for m in members]
        total = sum(int(m[0]["frequence"]) for m in members)
        fr_g = [fr[0][0]] if fr else []
        if len(fr) > 1 and fr[1][1] >= 0.75 * fr[0][1] and fr[1][0][:4] != fr[0][0][:4]:
            fr_g.append(fr[1][0])
        en_g = [en[0][0]] if en else []
        dice = fr[0][1] if fr else (en[0][1] if en else 0)
        hw = normalize_form(r0["forme"])
        it = {
            "hw": hw,
            "pos": guess_pos(fr_g[0] if fr_g else "", en_g[0] if en_g else ""),
            "fr": ", ".join(fr_g) or "?",
            "en": ", ".join(en_g) or "?",
            "bible": forms,
            "d": "a_classer",
            "c": round(min(0.85, 0.3 + 0.6 * dice), 2),
            "q": ["Sens déduit de l'alignement biblique (Louis Segond / King James) : à confirmer par des locuteurs.",
                  "Catégorie grammaticale à vérifier."],
        }
        if skeleton(base) in hymn_skels:
            it["sk"] = [skeleton(base)]
            it["q"].append("Formes des cantiques rattachées par simple ressemblance graphique : à vérifier.")
        items.append((total, it, r0, fr, en))

    items.sort(key=lambda x: -x[0])
    items = items[:args.max]

    # --- Noms propres (option --names) : variantes regroupées par nom français ----------------
    name_items = []
    if args.names:
        rows_by_form = {r["forme"]: r for r in rows}
        ngroups = defaultdict(list)
        for form, n, frw, enw, d in proper:
            key = (frw or enw).lower()
            if key and base_form(form) not in covered:
                ngroups[key].append((form, n, frw, enw, d))
        for mem in ngroups.values():
            mem.sort(key=lambda m: -m[1])
            form, _n, frw, enw, d = mem[0]
            fr_name = disp_fr.get(frw, frw.capitalize()) if frw else ""
            en_name = disp_en.get(enw, enw.capitalize()) if enw else ""
            it = {
                "hw": normalize_form(disp_gun.get(form, form.capitalize())),
                "pos": "nom_propre",
                "fr": f"{fr_name or en_name} (nom propre biblique)",
                "en": en_name or fr_name,
                "bible": [m[0] for m in mem],
                "d": "noms_propres",
                "c": round(min(0.9, 0.3 + 0.6 * d), 2),
                "q": ["Nom propre biblique (personne, peuple ou lieu) : transcription gun à confirmer."],
            }
            name_items.append((sum(m[1] for m in mem), it, rows_by_form[form], [], []))
        name_items.sort(key=lambda x: -x[0])

    # --- Expressions (option --expressions) ---------------------------------------------------
    expr_items = harvest_expressions(args.bible_dir, rows, args.expr_max) if args.expressions else []

    # --- Relecture humaine (fichier séparé, jamais écrasé) ------------------------------------
    review_path = PROPOSALS / f"{args.lot}-relecture.yaml"
    n_reviewed = n_dropped = 0
    if review_path.exists():
        raw = (yaml.safe_load(review_path.read_text(encoding="utf-8")) or {}).get("relecture", {})
        review = {unicodedata.normalize("NFC", k): v for k, v in raw.items()}
        by_hw = {it["hw"]: it for _t, it, *_ in items + name_items}
        by_hw.update({e["hw"]: e for e in expr_items})
        unknown = [k for k in review if k not in by_hw]
        drop = {k for k, v in review.items() if v == "drop"}
        for k, v in review.items():
            if k not in by_hw or v == "drop":
                continue
            it = by_hw[k]
            for key in ("pos", "fr", "en", "d", "c", "senses", "status", "reviewers", "note", "et", "origin"):
                if key in v:
                    it[key] = v[key]
            if "goun" in v and "goun" in it:
                it["goun"] = v["goun"]
            if "pos" in v:
                it["q"] = [q for q in it["q"] if q != "Catégorie grammaticale à vérifier."]
            it["q"] += v.get("q", [])
            for other in v.get("merge", []):
                other = unicodedata.normalize("NFC", other)
                if other in by_hw:
                    it["bible"] += [b for b in by_hw[other]["bible"] if b not in it["bible"]]
                    drop.add(other)
            n_reviewed += 1
        before = len(items) + len(name_items) + len(expr_items)
        items = [x for x in items if x[1]["hw"] not in drop]
        name_items = [x for x in name_items if x[1]["hw"] not in drop]
        expr_items = [e for e in expr_items if e["hw"] not in drop]
        n_dropped = before - len(items) - len(name_items) - len(expr_items)
        if unknown:
            print(f"[ATTENTION] Relecture : {len(unknown)} mot(s) introuvable(s) : {' '.join(unknown)}")
        print(f"[INFO] Relecture appliquée : {n_reviewed} entrées corrigées, {n_dropped} écartées/fusionnées")

    # --- Écriture du brouillon -------------------------------------------------------------
    def flow(d: dict) -> str:
        parts = []
        for k, v in d.items():
            parts.append(f"{k}: {json.dumps(v, ensure_ascii=False)}")
        return "{" + ", ".join(parts) + "}"

    header = f"""# Lot de propositions — {args.lot} : vocabulaire récolté dans la Bible gun 1923
# =============================================================================
# CE FICHIER CONTIENT DES HYPOTHÈSES, PAS DES VÉRITÉS.
# Auteur : Jules TODJINOU (projet Gunble). Brouillon produit par GunbleHarvester à partir de
# l'alignement Bible gun / Louis Segond / King James (GunbleAligner), puis relu.
# Mêmes clés que ecc-lot-01.yaml ; `bible` = formes bibliques rattachées à l'entrée.
#
# Génération :
#     python scripts/align_bible.py --lot data/proposals/{args.lot}.yaml
#     python scripts/build_proposed_entries.py data/proposals/{args.lot}.yaml

source: bible-bwl23
author: "Jules TODJINOU"
generator: "GunbleGenerator"
assistant: "Claude Opus 5.5 (assistant pilote)"
harvester: "GunbleHarvester (scripts/harvest_bible.py)"
date: "{date.today().isoformat()}"

entries:
"""
    PROPOSALS.mkdir(parents=True, exist_ok=True)
    with open(out_yaml, "w", encoding="utf-8", newline="\n") as f:
        f.write(header)
        for _t, it, *_ in items:
            f.write(f"  - {flow(it)}\n")
        if name_items:
            f.write("\n  # ---------------------------------------------------------------- noms propres\n")
            for _t, it, *_ in name_items:
                f.write(f"  - {flow(it)}\n")
        if expr_items:
            f.write("\nexpressions:\n")
            for e in expr_items:
                f.write(f"  - {flow(e)}\n")

    with open(PROPOSALS / f"{args.lot}-candidats.tsv", "w", encoding="utf-8", newline="\n") as f:
        f.write("hw\tpos_devine\tfr\ten\tfrequence\tformes_bible\tcandidats_fr\tcandidats_en\n")
        for total, it, r0, fr, en in items + name_items:
            f.write(f"{it['hw']}\t{it['pos']}\t{it['fr']}\t{it['en']}\t{total}\t{' | '.join(it['bible'])}\t"
                    f"{r0['candidats_fr']}\t{r0['candidats_en']}\n")

    with open(BIBLE_DERIVED / "noms-propres.tsv", "w", encoding="utf-8", newline="\n") as f:
        f.write("forme_gun\tfrequence\tfr\ten\n")
        for form, n, frw, enw, _d in sorted(proper, key=lambda x: -x[1]):
            f.write(f"{form}\t{n}\t{frw}\t{enw}\n")

    print(f"[OK] {len(items)} mots + {len(name_items)} noms propres + {len(expr_items)} expressions "
          f"-> {out_yaml.relative_to(ROOT)}")
    print(f"     {len(proper)} noms propres mis de côté -> data/corpus/bible-bwl23/noms-propres.tsv")
    print(f"     écartés : " + ", ".join(f"{k} = {v}" for k, v in skipped.most_common()))
    print(f"     à relire : data/proposals/{args.lot}-candidats.tsv")


if __name__ == "__main__":
    main()
