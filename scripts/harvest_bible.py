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
def capital_ratio(verses_path: Path) -> dict:
    """Pour chaque mot (minuscule) : part des occurrences avec majuscule hors début de phrase."""
    cap, tot = Counter(), Counter()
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
    return {k: cap[k] / tot[k] for k in tot if tot[k] >= 3}


# --- Couverture existante ----------------------------------------------------------------
def covered_bases() -> set:
    bases = set()
    for p in ENTRIES.glob("*.yaml"):
        d = yaml.safe_load(p.read_text(encoding="utf-8")) or {}
        bases.add(base_form(str(d.get("headword", "")).lower()))
        for a in d.get("attested_forms") or []:
            bases.add(base_form(str(a.get("form", "")).lower()))
        for e in (d.get("provenance") or {}).get("evidence") or []:
            if e.get("form"):
                bases.add(base_form(e["form"]))
    return {b for b in bases if b}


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
    args = ap.parse_args()

    out_yaml = PROPOSALS / f"{args.lot}.yaml"
    if out_yaml.exists() and not args.force:
        print(f"[ARRÊT] {out_yaml.relative_to(ROOT)} existe déjà (il a peut-être été relu à la main). "
              f"Utilisez --force pour l'écraser.")
        sys.exit(1)

    rows = list(csv.DictReader(open(BIBLE_DERIVED / "lexique-aligne.tsv", encoding="utf-8"), delimiter="\t"))
    cap_gun = capital_ratio(args.bible_dir / "BWL23" / "verses.jsonl")
    cap_fr = capital_ratio(args.bible_dir / "LSG" / "verses.jsonl")
    covered = covered_bases()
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
            proper.append((form, int(r["frequence"]), top_fr, en[0][0] if en else ""))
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

    # --- Relecture humaine (fichier séparé, jamais écrasé) ------------------------------------
    review_path = PROPOSALS / f"{args.lot}-relecture.yaml"
    n_reviewed = n_dropped = 0
    if review_path.exists():
        raw = (yaml.safe_load(review_path.read_text(encoding="utf-8")) or {}).get("relecture", {})
        review = {unicodedata.normalize("NFC", k): v for k, v in raw.items()}
        by_hw = {it["hw"]: it for _t, it, *_ in items}
        unknown = [k for k in review if k not in by_hw]
        drop = {k for k, v in review.items() if v == "drop"}
        for k, v in review.items():
            if k not in by_hw or v == "drop":
                continue
            it = by_hw[k]
            for key in ("pos", "fr", "en", "d", "c"):
                if key in v:
                    it[key] = v[key]
            if "pos" in v:
                it["q"] = [q for q in it["q"] if q != "Catégorie grammaticale à vérifier."]
            it["q"] += v.get("q", [])
            for other in v.get("merge", []):
                other = unicodedata.normalize("NFC", other)
                if other in by_hw:
                    it["bible"] += [b for b in by_hw[other]["bible"] if b not in it["bible"]]
                    drop.add(other)
            n_reviewed += 1
        before = len(items)
        items = [x for x in items if x[1]["hw"] not in drop]
        n_dropped = before - len(items)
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

    with open(PROPOSALS / f"{args.lot}-candidats.tsv", "w", encoding="utf-8", newline="\n") as f:
        f.write("hw\tpos_devine\tfr\ten\tfrequence\tformes_bible\tcandidats_fr\tcandidats_en\n")
        for total, it, r0, fr, en in items:
            f.write(f"{it['hw']}\t{it['pos']}\t{it['fr']}\t{it['en']}\t{total}\t{' | '.join(it['bible'])}\t"
                    f"{r0['candidats_fr']}\t{r0['candidats_en']}\n")

    with open(BIBLE_DERIVED / "noms-propres.tsv", "w", encoding="utf-8", newline="\n") as f:
        f.write("forme_gun\tfrequence\tfr\ten\n")
        for form, n, frw, enw in sorted(proper, key=lambda x: -x[1]):
            f.write(f"{form}\t{n}\t{frw}\t{enw}\n")

    print(f"[OK] {len(items)} propositions -> {out_yaml.relative_to(ROOT)}")
    print(f"     {len(proper)} noms propres mis de côté -> data/corpus/bible-bwl23/noms-propres.tsv")
    print(f"     écartés : " + ", ".join(f"{k} = {v}" for k, v in skipped.most_common()))
    print(f"     à relire : data/proposals/{args.lot}-candidats.tsv")


if __name__ == "__main__":
    main()
