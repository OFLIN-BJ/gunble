#!/usr/bin/env python3
"""
build_proposed_entries.py — GunbleGenerator (outil du projet Gunble)
==================================
Transforme un lot de propositions (data/proposals/*.yaml) en entrées complètes
`status: proposed`, en y rattachant les preuves du corpus :
  - formes attestées et nombre d'occurrences (attested_forms)
  - vrais vers des cantiques comme exemples (avec référence exacte)
  - provenance (générateur, confiance, questions ouvertes)

Les hypothèses (sens, catégorie, tons) viennent du fichier de propositions ;
les preuves viennent de data/corpus/ecc-cantiques/ (voir extract_ecc_corpus.py).

Usage:
    python scripts/build_proposed_entries.py data/proposals/ecc-lot-01.yaml
    python scripts/build_proposed_entries.py data/proposals/ecc-lot-01.yaml --update   # régénère les `proposed` existantes

Règles de sécurité :
  - une entrée existante dont le statut n'est PAS `proposed` n'est jamais touchée
    (son ID est réservé, la proposition prend le numéro suivant) ;
  - une entrée `proposed` existante n'est réécrite qu'avec --update.
    => Dès qu'un humain retouche une entrée, il doit passer son statut à draft/review.
"""

import argparse
import csv
import json
import re
import sys
from datetime import date
from pathlib import Path

try:
    import yaml
except ImportError:
    print("[ERREUR] Dépendance manquante. Exécutez : pip install pyyaml")
    sys.exit(1)

sys.path.insert(0, str(Path(__file__).resolve().parent))
from extract_ecc_corpus import skeleton  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
CORPUS_DIR = ROOT / "data" / "corpus" / "ecc-cantiques"
ENTRIES_DIR = ROOT / "data" / "entries"
PHRASES_DIR = ROOT / "data" / "phrases"
MAX_EXAMPLES = 3
MAX_REFS = 10


# --- Corpus -------------------------------------------------------------------
def load_corpus():
    verses = [json.loads(l) for l in open(CORPUS_DIR / "vers.jsonl", encoding="utf-8")]
    with open(CORPUS_DIR / "formes.tsv", encoding="utf-8") as f:
        freq = {r["forme"]: int(r["frequence"]) for r in csv.DictReader(f, delimiter="\t")}
    with open(CORPUS_DIR / "concordance.json", encoding="utf-8") as f:
        concordance = json.load(f)
    return verses, freq, concordance


def pick_examples(verses, forms=None, pattern=None, n=MAX_EXAMPLES):
    """Choisit n vers courts, distincts, de cantiques différents, de façon déterministe."""
    rx = re.compile(pattern) if pattern else None
    cands = []
    for v in verses:
        if forms is not None and not (set(v["tokens"]) & forms):
            continue
        if rx and not rx.search(v["text"]):
            continue
        cands.append(v)
    cands.sort(key=lambda v: (abs(len(v["tokens"]) - 6), v["number"] or 0, v["block"], v["line"]))
    out, seen_txt, seen_hymn = [], set(), set()
    for v in cands:
        key = v["text"].lower().strip(" ,.;!?")
        if key in seen_txt or v["hymn_id"] in seen_hymn:
            continue
        seen_txt.add(key)
        seen_hymn.add(v["hymn_id"])
        out.append(v)
        if len(out) == n:
            break
    return out, len(cands)


def example_obj(v):
    return {"goun": v["text"], "source": "ECC-Cantiques", "ref": f"ecc-cantiques:{v['ref']}"}


def ascii_of(hw: str) -> str:
    return re.sub(r"[^a-z0-9]", "", skeleton(hw.lower()))


# --- Entrées existantes -----------------------------------------------------------
def existing_status(path: Path):
    try:
        return (yaml.safe_load(path.read_text(encoding="utf-8")) or {}).get("status")
    except Exception:
        return "unknown"


def dump_yaml(path: Path, header: str, data: dict):
    body = yaml.safe_dump(data, allow_unicode=True, sort_keys=False, width=1000, default_flow_style=False)
    path.write_text(header + body, encoding="utf-8", newline="\n")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("lot", type=Path, help="Fichier de propositions (data/proposals/....yaml)")
    ap.add_argument("--update", action="store_true", help="Réécrire les entrées encore en statut proposed")
    ap.add_argument("--evidence", type=Path,
                    help="Vérification issue de align_bible.py (défaut : data/corpus/bible-bwl23/verification-<lot>.json)")
    args = ap.parse_args()

    lot = yaml.safe_load(args.lot.read_text(encoding="utf-8"))
    lot_name = args.lot.stem
    generator = lot.get("generator", "inconnu")
    author = lot.get("author", "inconnu")
    assistant = lot.get("assistant")
    today = lot.get("date") or date.today().isoformat()
    verses, freq, concordance = load_corpus()
    lot_rel = args.lot.resolve().relative_to(ROOT).as_posix()

    # Preuves bibliques (facultatives), produites par scripts/align_bible.py
    ev_path = args.evidence or (ROOT / "data" / "corpus" / "bible-bwl23" /
                                f"verification-{lot_name.replace('ecc-', '')}.json")
    evidence = {}
    if ev_path.exists():
        ev = json.loads(ev_path.read_text(encoding="utf-8"))
        evidence = {e["index"]: e for e in ev.get("entries", [])}
        ev_corpus = ev.get("corpus", "bible")
        print(f"[INFO] Preuves chargées : {ev_path.relative_to(ROOT).as_posix()} ({len(evidence)} entrées)")

    # IDs réservés : entrées humaines (non proposed)
    reserved = set()
    for p in ENTRIES_DIR.glob("*.yaml"):
        if existing_status(p) != "proposed":
            reserved.add(p.stem)

    header = (f"# PROPOSITION GÉNÉRÉE — à vérifier par des locuteurs.\n"
              f"# Auteur : {author}  |  Lot : {lot_rel}  |  Outil : {generator}\n"
              f"# Si vous corrigez cette entrée, passez `status` à draft ou review.\n\n")

    written = skipped = 0
    warnings = []
    covered_forms = set()
    assigned = set()

    for idx, item in enumerate(lot.get("entries", [])):
        hw = item["hw"]
        forms = set(item.get("f", []))
        for sk in item.get("sk", []):
            forms |= {f for f in freq if skeleton(f) == sk}
        forms -= set(item.get("x", []))
        missing = [f for f in item.get("f", []) if f not in freq]
        if missing:
            warnings.append(f"{hw} : forme(s) absente(s) du corpus {missing}")
        forms &= set(freq)
        covered_forms |= forms

        # sens
        raw_senses = item.get("senses") or [{"fr": item["fr"], "en": item.get("en"), "match": item.get("match")}]
        senses, all_refs = [], []
        for i, s in enumerate(raw_senses, 1):
            s_forms = set(s["f"]) & set(freq) if s.get("f") else forms
            if i > 1 and not (s.get("match") or s.get("f")):
                # sens secondaire sans critère propre : on ne recopie pas les exemples du sens 1
                exs, n_cands = [], 0
            else:
                exs, n_cands = pick_examples(verses, s_forms, s.get("match"))
            if not exs:
                warnings.append(f"{hw} sens {i} : aucun exemple trouvé")
            sense = {"id": i, "definition_fr": s["fr"]}
            if s.get("en"):
                sense["definition_en"] = s["en"]
            sense["domain"] = s.get("d") or item.get("d", "grammaire")
            if item.get("reg"):
                sense["register"] = item["reg"]
            if exs:
                sense["examples"] = [example_obj(v) for v in exs]
                all_refs += [v["ref"] for v in exs]
            sense["translations"] = {"fr": s["fr"].split(" (")[0].split(" ;")[0]}
            if s.get("en"):
                sense["translations"]["en"] = s["en"].split(" (")[0].split(";")[0].strip()
            senses.append(sense)

        # références corpus supplémentaires
        for f in sorted(forms, key=lambda x: -freq[x]):
            for r in concordance.get(f, []):
                if len(all_refs) >= MAX_REFS:
                    break
                if r not in all_refs:
                    all_refs.append(r)

        questions = list(item.get("q", []))
        questions.append("Tons et transcription phonétique à établir par des locuteurs.")

        # ID
        base = ascii_of(hw)
        n = 1
        while f"goun-{base}-{n:03d}" in reserved or f"goun-{base}-{n:03d}" in assigned:
            n += 1
        entry_id = f"goun-{base}-{n:03d}"
        assigned.add(entry_id)

        entry = {
            "id": entry_id,
            "headword": hw,
            "headword_ascii": base,
            "pos": item["pos"],
            "senses": senses,
        }
        if item.get("et"):
            entry["etymology"] = {"notes": item["et"]}
        entry["attested_forms"] = [
            {"form": f, "source": "ecc-cantiques", "count": freq[f]}
            for f in sorted(forms, key=lambda x: (-freq[x], x))
        ]
        entry["provenance"] = {
            "origin": "generateur",
            "generator": generator,
            **({"assistant": assistant} if assistant else {}),
            "corpus_refs": [f"ecc-cantiques:{r}" for r in all_refs[:MAX_REFS]],
            "confidence": item.get("c", 0.5),
            "open_questions": questions,
        }
        ev_item = evidence.get(idx)
        if ev_item and ev_item.get("hw") == hw:
            ev_list = []
            for e in ev_item["senses"]:
                if e["sense"] > len(senses):
                    continue
                rec = {"corpus": ev_corpus, "sense": e["sense"], "verdict": e["verdict"]}
                if e.get("form"):
                    rec.update({"form": e["form"], "verses": e["verses"]})
                for k in ("candidates_fr", "candidates_en"):
                    if e.get(k):
                        rec[k] = e[k]
                ev_list.append(rec)
            if ev_list:
                entry["provenance"]["evidence"] = ev_list
        elif evidence:
            warnings.append(f"{hw} : preuves désalignées (relancer align_bible.py après modification du lot)")
        entry["metadata"] = {
            "contributor": author,
            "source": "ECC-Cantiques (goun), voir data/corpus/ecc-cantiques/",
            "created_at": today,
            "updated_at": today,
            "version": 1,
        }
        entry["status"] = "proposed"
        entry["tags"] = [lot_name, "cantique"]

        path = ENTRIES_DIR / f"{entry_id}.yaml"
        if path.exists() and not args.update:
            skipped += 1
            continue
        dump_yaml(path, header, entry)
        written += 1

    # --- Expressions -> data/phrases ----------------------------------------------
    PHRASES_DIR.mkdir(parents=True, exist_ok=True)
    for item in lot.get("expressions", []):
        exs, _ = pick_examples(verses, None, item["match"])
        if not exs:
            warnings.append(f"expression « {item['goun']} » : aucun vers trouvé")
        pid = f"ph-ecc-expr-{ascii_of(item['hw'])}"
        phrase = {
            "id": pid,
            "type": "expression",
            "goun": item["goun"],
            "goun_normalized": item["hw"],
            "segmentation": [{"form": f, "gloss_fr": g} for f, g in item.get("seg", [])],
            "fr": item["fr"],
        }
        if item.get("en"):
            phrase["en"] = item["en"]
        if exs:
            phrase["examples"] = [{"goun": v["text"], "ref": f"ecc-cantiques:{v['ref']}"} for v in exs]
        phrase["source"] = {"corpus": "ecc-cantiques"}
        if exs:
            phrase["source"]["ref"] = exs[0]["ref"]
            phrase["source"]["file"] = exs[0]["file"]
        phrase["domain"] = item.get("d", "religion")
        phrase["provenance"] = {
            "origin": "generateur",
            "generator": generator,
            **({"assistant": assistant} if assistant else {}),
            "confidence": item.get("c", 0.5),
            "open_questions": list(item.get("q", [])) + ["Sens et découpage à confirmer par des locuteurs."],
        }
        phrase["status"] = "proposed"
        phrase["tags"] = [lot_name, "expression"]
        phrase["metadata"] = {"contributor": author, "created_at": today, "updated_at": today}

        path = PHRASES_DIR / f"{pid}.yaml"
        if path.exists() and (not args.update or existing_status(path) != "proposed"):
            skipped += 1
            continue
        dump_yaml(path, header, phrase)
        written += 1

    # --- Bilan --------------------------------------------------------------------------
    print(f"[OK] {written} fichier(s) écrit(s), {skipped} ignoré(s) (déjà présents ; --update pour régénérer)")
    for w in warnings:
        print(f"  [ATTENTION] {w}")
    top = [f for f, _ in sorted(freq.items(), key=lambda kv: -kv[1])[:200]]
    uncovered = [f"{f}({freq[f]})" for f in top if f not in covered_forms]
    tokens_total = sum(freq.values())
    covered_tokens = sum(freq[f] for f in covered_forms)
    print(f"  Couverture : {covered_tokens}/{tokens_total} tokens du corpus "
          f"({100 * covered_tokens / tokens_total:.0f} %) rattachés à une entrée.")
    print(f"  Formes du top 200 non couvertes ({len(uncovered)}) : " + " ".join(uncovered))


if __name__ == "__main__":
    main()
