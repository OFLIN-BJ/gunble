#!/usr/bin/env python3
"""
align_bible.py — GunbleAligner (outil du projet Gunble)
=======================
Aligne la Bible gun (BWL23) avec des bibles française (LSG) et anglaise (KJV),
verset par verset, et en tire un lexique bilingue STATISTIQUE.

Principe : pour chaque mot gun, on regarde dans quels versets il apparaît, et
quels mots français/anglais apparaissent dans ces mêmes versets. Le score de Dice
  dice(g, f) = 2 × versets(g et f) / (versets(g) + versets(f))
vaut 1 si les deux mots apparaissent toujours ensemble, 0 s'ils ne se croisent jamais.
C'est une PREUVE STATISTIQUE, pas une traduction certaine : les mots grammaticaux
(lɛ, po, na…) et les mots rares donnent des résultats plus fragiles.

Le texte biblique reste en local (dépôt M:\\bible). Ce script ne publie que des
données dérivées : formes, fréquences, scores, références de versets.

Usage :
    python scripts/align_bible.py                          # bibles attendues dans ../bible/data
    python scripts/align_bible.py --bible-dir M:/bible/data --gun BWL23 --fr LSG --en KJV

Sorties (data/corpus/bible-bwl23/) :
    lexique-aligne.tsv        mot gun -> 5 meilleurs candidats FR et EN (score, nb de versets)
    formes.tsv                fréquences des formes gun (avec tons) + forme de base + squelette
    variantes-tonales.tsv     formes regroupées par squelette (ex: hinhọn / hinhọ́n)
    pont-cantiques.tsv        formes des cantiques -> formes bibliques (avec tons) + sens FR probable
    verification-lot-01.tsv   chaque entrée proposée du lot 1 confrontée à l'alignement
    concordance.json          forme -> références des versets (sans texte)
    meta.json                 versions, compteurs, chapitres écartés (versification différente)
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
from extract_ecc_corpus import normalize_form, skeleton, tokenize  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
OUT_DIR = ROOT / "data" / "corpus" / "bible-bwl23"
TOP_K = 5
TONE_MARKS = {"\u0300", "\u0301", "\u0302", "\u030C", "\u0304"}  # grave, aigu, circonflexe, caron, macron


# --- Tokenisation -------------------------------------------------------------
def base_form(form: str) -> str:
    """Orthographe gunble sans tons : ẹ -> ɛ, ọ -> ɔ, accents tonals retirés."""
    d = unicodedata.normalize("NFD", normalize_form(form))
    return unicodedata.normalize("NFC", "".join(c for c in d if c not in TONE_MARKS)).rstrip("'")


RE_WORD = re.compile(r"[^\W\d_]+", re.UNICODE)


def tokens_target(text: str) -> list:
    """Français / anglais : minuscules, élisions séparées (l’homme -> l homme)."""
    text = unicodedata.normalize("NFC", text.lower()).replace("’", "'")
    return RE_WORD.findall(text)


def tokens_gun(text: str) -> list:
    return [t["form"] for t in tokenize(text) if not t["form"].strip("'").isdigit()]


# --- Chargement -------------------------------------------------------------------
def load_version(path: Path) -> dict:
    f = path / "verses.jsonl"
    if not f.exists():
        print(f"[ERREUR] Introuvable : {f}")
        sys.exit(1)
    rows = {}
    for line in open(f, encoding="utf-8"):
        r = json.loads(line)
        rows[r["ref"]] = r
    return rows


def chapter_sizes(rows: dict) -> dict:
    sizes = Counter()
    for r in rows.values():
        sizes[(r["book"], r["chapter"])] += 1
    return sizes


def aligned_refs(gun: dict, other: dict):
    """Références communes, en écartant les chapitres dont le nombre de versets diffère."""
    gs, os_ = chapter_sizes(gun), chapter_sizes(other)
    bad = {ch for ch in gs if ch in os_ and gs[ch] != os_[ch]}
    refs = [ref for ref, r in gun.items() if ref in other and (r["book"], r["chapter"]) not in bad]
    return refs, sorted(f"{b}.{c}" for b, c in bad)


# --- Alignement ---------------------------------------------------------------------
def align(gun_tokens: dict, tgt_tokens: dict, refs: list, min_freq: int):
    """Retourne {forme_gun: [(cible, dice, nb_versets_communs), ...]}."""
    g_sets = {r: set(gun_tokens[r]) for r in refs}
    t_sets = {r: set(tgt_tokens[r]) for r in refs}
    g_df, t_df = Counter(), Counter()
    g_index = defaultdict(list)
    for r in refs:
        for g in g_sets[r]:
            g_df[g] += 1
            g_index[g].append(r)
        for t in t_sets[r]:
            t_df[t] += 1
    result = {}
    for g, n_g in g_df.items():
        if n_g < min_freq:
            continue
        co = Counter()
        for r in g_index[g]:
            co.update(t_sets[r])
        scored = []
        for t, c in co.items():
            if c < min_freq or t_df[t] < min_freq:
                continue
            scored.append((t, 2 * c / (n_g + t_df[t]), c))
        scored.sort(key=lambda x: (-x[1], -x[2], x[0]))
        result[g] = scored[:TOP_K]
    return result, g_df


def fmt(cands) -> str:
    return " | ".join(f"{t} ({d:.2f}, {c})" for t, d, c in cands)


# --- Programme principal ---------------------------------------------------------------
def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--bible-dir", type=Path, default=ROOT.parent / "bible" / "data")
    ap.add_argument("--gun", default="BWL23")
    ap.add_argument("--fr", default="LSG")
    ap.add_argument("--en", default="KJV")
    ap.add_argument("--min-freq", type=int, default=2, help="Nb minimal de versets pour un mot (défaut 2)")
    ap.add_argument("--lot", type=Path, default=ROOT / "data" / "proposals" / "ecc-lot-01.yaml")
    args = ap.parse_args()

    gun = load_version(args.bible_dir / args.gun)
    fr = load_version(args.bible_dir / args.fr)
    en = load_version(args.bible_dir / args.en)

    gun_tok = {ref: tokens_gun(r["text"]) for ref, r in gun.items()}
    fr_tok = {ref: tokens_target(r["text"]) for ref, r in fr.items()}
    en_tok = {ref: tokens_target(r["text"]) for ref, r in en.items()}

    refs_fr, bad_fr = aligned_refs(gun, fr)
    refs_en, bad_en = aligned_refs(gun, en)
    print(f"[INFO] {args.gun} : {len(gun)} versets | alignés avec {args.fr} : {len(refs_fr)} "
          f"({len(bad_fr)} chapitres écartés) | avec {args.en} : {len(refs_en)} ({len(bad_en)} écartés)")

    al_fr, g_df = align(gun_tok, fr_tok, refs_fr, args.min_freq)
    al_en, _ = align(gun_tok, en_tok, refs_en, args.min_freq)

    # --- Fréquences / concordance -------------------------------------------------------
    freq = Counter()
    conc = defaultdict(list)
    for ref, toks in gun_tok.items():
        for t in toks:
            freq[t] += 1
        for t in dict.fromkeys(toks):
            conc[t].append(ref)

    OUT_DIR.mkdir(parents=True, exist_ok=True)
    order = sorted(freq, key=lambda f: (-freq[f], f))

    with open(OUT_DIR / "formes.tsv", "w", encoding="utf-8", newline="\n") as f:
        f.write("forme\tfrequence\tnb_versets\tforme_base\tsquelette\n")
        for w in order:
            f.write(f"{w}\t{freq[w]}\t{len(conc[w])}\t{base_form(w)}\t{skeleton(w)}\n")

    with open(OUT_DIR / "lexique-aligne.tsv", "w", encoding="utf-8", newline="\n") as f:
        f.write("forme\tfrequence\tnb_versets\tforme_base\tcandidats_fr\tcandidats_en\n")
        for w in order:
            if w in al_fr or w in al_en:
                f.write(f"{w}\t{freq[w]}\t{len(conc[w])}\t{base_form(w)}\t"
                        f"{fmt(al_fr.get(w, []))}\t{fmt(al_en.get(w, []))}\n")

    with open(OUT_DIR / "concordance.json", "w", encoding="utf-8", newline="\n") as f:
        f.write("{\n")
        for i, w in enumerate(order):
            sep = "," if i < len(order) - 1 else ""
            f.write(f"{json.dumps(w, ensure_ascii=False)}: {json.dumps(conc[w])}{sep}\n")
        f.write("}\n")

    # --- Variantes tonales ---------------------------------------------------------------
    by_skel = defaultdict(list)
    for w in order:
        by_skel[skeleton(w)].append(w)
    with open(OUT_DIR / "variantes-tonales.tsv", "w", encoding="utf-8", newline="\n") as f:
        f.write("squelette\tfrequence_totale\tformes\n")
        for sk, forms in sorted(by_skel.items(), key=lambda kv: -sum(freq[x] for x in kv[1])):
            if len(forms) > 1:
                f.write(f"{sk}\t{sum(freq[x] for x in forms)}\t" + " | ".join(f"{x} ({freq[x]})" for x in forms) + "\n")

    # --- Pont cantiques -> Bible ---------------------------------------------------------
    hymn_forms = ROOT / "data" / "corpus" / "ecc-cantiques" / "formes.tsv"
    bridged = 0
    if hymn_forms.exists():
        with open(hymn_forms, encoding="utf-8") as fh, \
             open(OUT_DIR / "pont-cantiques.tsv", "w", encoding="utf-8", newline="\n") as f:
            f.write("forme_cantique\tfreq_cantiques\tformes_bible\tsens_fr_probable\n")
            for row in csv.DictReader(fh, delimiter="\t"):
                bforms = by_skel.get(skeleton(row["forme"]), [])
                if not bforms:
                    continue
                bridged += 1
                best = next((b for b in bforms if b in al_fr), None)
                sens = fmt(al_fr[best][:3]) if best else ""
                f.write(f"{row['forme']}\t{row['frequence']}\t" +
                        " | ".join(f"{b} ({freq[b]})" for b in bforms[:6]) + f"\t{sens}\n")

    # --- Vérification du lot de propositions -----------------------------------------------
    verdicts = Counter()
    lot_report = []
    if args.lot.exists():
        lot = yaml.safe_load(args.lot.read_text(encoding="utf-8"))
        stem = args.lot.stem.replace("ecc-", "")

        def matches(t, gloss_words):  # même mot, ou même début (mourir / mourut, believe / believed)
            return t in gloss_words or any(
                len(w) >= 4 and len(t) >= 4 and t[:4] == w[:4] for w in gloss_words)

        def check(gloss_words, explicit, auto):
            """Essaie les formes explicites (clé `bible`) sinon la forme exacte + 4 plus fréquentes."""
            tried = [b for b in explicit if b in al_fr or b in al_en] if explicit else auto
            if not tried:
                return "absent_bible", "", [], []
            best = tried[0] if explicit else max(tried, key=lambda b: freq[b])
            for b in tried:
                cf, ce = al_fr.get(b, []), al_en.get(b, [])
                if any(matches(t, gloss_words) for t, _d, _c in cf[:3] + ce[:3]):
                    return "confirme", b, cf, ce
            return "a_verifier", best, al_fr.get(best, []), al_en.get(best, [])

        with open(OUT_DIR / f"verification-{stem}.tsv", "w", encoding="utf-8", newline="\n") as f:
            f.write("headword\tsens\tsens_propose\tverdict\tforme_bible\tnb_versets\tcandidats_fr\tcandidats_en\n")
            for idx, item in enumerate(lot.get("entries", [])):
                senses = item.get("senses") or [{"fr": item.get("fr", ""), "en": item.get("en", "")}]
                skels = set(item.get("sk", [])) | {skeleton(x) for x in item.get("f", [])}
                skels.add(skeleton(base_form(item["hw"])))
                bforms = [b for sk in skels for b in by_skel.get(sk, []) if b in al_fr or b in al_en]
                # priorité à la forme dont l'orthographe (tons compris) est exactement le mot vedette
                hw_norm = unicodedata.normalize("NFC", item["hw"].lower())
                bforms.sort(key=lambda b: (normalize_form(b) != hw_norm, -freq[b]))
                auto = list(dict.fromkeys(bforms[:1] + sorted(bforms, key=lambda b: -freq[b])[:4]))
                rep = {"index": idx, "hw": item["hw"], "senses": []}
                for s_i, s in enumerate(senses, 1):
                    gloss_words = {w for g in (s.get("fr") or "", s.get("en") or "")
                                   for w in tokens_target(g) if len(w) >= 2}
                    explicit = s.get("bible") or item.get("bible") or []
                    verdict, best, cf, ce = check(gloss_words, explicit, auto)
                    verdicts[verdict] += 1
                    n_verses = len(conc.get(best, []))
                    rep["senses"].append({
                        "sense": s_i, "verdict": verdict, "form": best, "verses": n_verses,
                        "candidates_fr": [f"{t} ({d:.2f}, {c})" for t, d, c in cf[:3]],
                        "candidates_en": [f"{t} ({d:.2f}, {c})" for t, d, c in ce[:3]],
                    })
                    f.write(f"{item['hw']}\t{s_i}\t{s.get('fr', '')}\t{verdict}\t{best}\t{n_verses}\t"
                            f"{fmt(cf[:3])}\t{fmt(ce[:3])}\n")
                lot_report.append(rep)
        (OUT_DIR / f"verification-{stem}.json").write_text(
            json.dumps({"lot": args.lot.name, "corpus": f"bible-{args.gun.lower()}",
                        "generated_at": date.today().isoformat(), "entries": lot_report},
                       ensure_ascii=False, indent=1), encoding="utf-8")

    meta = {
        "versions": {"gun": args.gun, "fr": args.fr, "en": args.en},
        "generated_at": date.today().isoformat(),
        "generator": "GunbleAligner (scripts/align_bible.py)",
        "method": "Dice sur la co-occurrence au niveau du verset",
        "counts": {
            "gun_verses": len(gun),
            "aligned_fr": len(refs_fr),
            "aligned_en": len(refs_en),
            "gun_tokens": sum(freq.values()),
            "gun_forms": len(freq),
            "forms_aligned": len(al_fr),
            "hymn_forms_bridged": bridged,
        },
        "excluded_chapters_fr": bad_fr,
        "excluded_chapters_en": bad_en,
        "verification": dict(verdicts),
        "rights": "Données dérivées uniquement (aucun texte biblique). Texte source : © Bible Society of Benin and Bible Society of Nigeria, 1923.",
    }
    (OUT_DIR / "meta.json").write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")

    c = meta["counts"]
    print(f"[OK] {c['gun_tokens']} tokens, {c['gun_forms']} formes, {c['forms_aligned']} alignées, "
          f"{c['hymn_forms_bridged']} formes de cantiques reliées à la Bible")
    if verdicts:
        print(f"     {args.lot.stem} : " + ", ".join(f"{k} = {v}" for k, v in verdicts.most_common()))
    print(f"     -> {OUT_DIR.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
