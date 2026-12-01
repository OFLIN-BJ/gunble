#!/usr/bin/env python3
"""
extract_ecc_corpus.py — GunbleTokenizer (outil du projet Gunble)
==============================
Extrait un corpus GOUN attesté à partir du dépôt ECC-Cantiques
(https://github.com/jules-mahounou/ecc-cantiques).

Rien n'est inventé ici : chaque forme et chaque vers produit est tiré
tel quel des cantiques, avec sa référence. C'est la base « vérifiable »
sur laquelle les propositions (IA ou contributeurs) viendront s'appuyer.

Usage:
    python scripts/extract_ecc_corpus.py                       # ECC attendu dans ../ecc-cantiques
    python scripts/extract_ecc_corpus.py --ecc /chemin/vers/ecc-cantiques

Sorties (dans data/corpus/ecc-cantiques/) :
    vers.jsonl        un vers par ligne, avec référence, texte brut et tokens
    formes.tsv        liste de fréquence des formes (+ forme normalisée proposée)
    concordance.json  forme -> références de tous les vers où elle apparaît
    variantes.tsv     formes probablement apparentées (même squelette sans diacritiques)
    meta.json         provenance (commit ECC, date, compteurs, doublons écartés)

Dépendances:
    pip install pyyaml
"""

import argparse
import hashlib
import json
import re
import subprocess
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

ROOT = Path(__file__).resolve().parent.parent
OUT_DIR = ROOT / "data" / "corpus" / "ecc-cantiques"

# --- Lignes de structure (pas des paroles) -----------------------------------
RE_STANZA_NUM = re.compile(r"^\s*(\d+|[IVXLC]+)\s*[.)]?\s*$")          # "1.", "IV"
RE_MARKER = re.compile(r"^\s*\((ni[sṣ]?[ẹe]?.*|bis|\d+\s*fois)\)\s*$", re.I)  # (Niṣẹ), (bis), (3fois)
RE_SOLFA = re.compile(r"^[\sdrmfslt:;,.\-|']+$", re.I)                  # s:s:l:s:d:-
RE_REFRAIN = re.compile(r"^\s*b[ẹe]ji\s*:\s*", re.I)                    # "Bẹji:" (refrain)
RE_INLINE_MARK = re.compile(r"\((bis|\d+\s*fois)\)", re.I)

# --- Tokenisation -------------------------------------------------------------
APOSTROPHES = "’‘`´ʼʹ"
# Séparateurs : tout sauf lettres, chiffres, apostrophe et accents combinants (U+0300–U+036F).
# Sans ces derniers, « hinhọ́n » (ọ + accent aigu combinant) serait coupé en « hinhọ » + « n ».
RE_SPLIT = re.compile(r"[^\w'̀-ͯ]+", re.UNICODE)
TONE_MARKS = {"̀", "́", "̂", "̃", "̄", "̌", "̆", "̈"}
DOT_BELOW = "̣"


def nfc(s: str) -> str:
    return unicodedata.normalize("NFC", s)


def clean_text(s: str) -> str:
    s = nfc(s)
    for a in APOSTROPHES:
        s = s.replace(a, "'")
    return s


def tokenize(line: str) -> list[dict]:
    """
    Découpe un vers en tokens. Les élisions sont séparées et marquées :
      n'dopẹ -> [n'] [dopẹ]      (clitique élidé à droite)
      'To    -> [to]  elided_initial=True   (voyelle initiale élidée, ex. Oto)
    """
    tokens = []
    for raw in RE_SPLIT.split(line.lower()):
        raw = raw.strip("_")
        if not raw or raw.strip("'") == "" or raw.strip("'").isdigit():
            continue
        parts = raw.split("'")
        for i, part in enumerate(parts):
            if not part:
                continue
            if i < len(parts) - 1:          # suivi d'une apostrophe : forme élidée
                tokens.append({"form": part + "'", "surface": raw, "elided": "final"})
            elif i > 0 and parts[i - 1] == "":  # précédé d'une apostrophe initiale
                tokens.append({"form": part, "surface": raw, "elided": "initial"})
            else:
                tokens.append({"form": part, "surface": raw})
    return tokens


def normalize_form(form: str) -> str:
    """Proposition d'orthographe gunble : ẹ -> ɛ, ọ -> ɔ (tons conservés)."""
    d = unicodedata.normalize("NFD", form)
    out = []
    i = 0
    while i < len(d):
        c = d[i]
        rest = d[i + 1:]
        marks = []
        j = 0
        while j < len(rest) and unicodedata.combining(rest[j]):
            marks.append(rest[j])
            j += 1
        if c in "eo" and DOT_BELOW in marks:
            c = "ɛ" if c == "e" else "ɔ"
            marks = [m for m in marks if m != DOT_BELOW]
        out.append(c + "".join(marks))
        i += 1 + j
    return nfc("".join(out))


def skeleton(form: str) -> str:
    """Squelette sans tons ni points souscrits, pour repérer les variantes graphiques."""
    d = unicodedata.normalize("NFD", form.replace("ɛ", "e").replace("ɔ", "o"))
    d = "".join(c for c in d if not unicodedata.combining(c))
    return d.rstrip("'")


# --- Lecture des cantiques ----------------------------------------------------
def read_hymn(path: Path) -> tuple[dict, str]:
    text = path.read_text(encoding="utf-8")
    m = re.match(r"^---\s*\n(.*?)\n---\s*\n(.*)$", text, re.S)
    if not m:
        raise ValueError(f"En-tête YAML introuvable : {path}")
    return yaml.safe_load(m.group(1)) or {}, m.group(2)


def parse_body(body: str) -> list[dict]:
    """Retourne la liste des vers (paroles uniquement) avec bloc/ligne/refrain."""
    verses = []
    block_idx = 0
    line_idx = 0
    in_refrain = False
    new_block = True
    for raw_line in body.splitlines():
        line = clean_text(raw_line).strip()
        if not line:
            new_block = True
            continue
        if RE_STANZA_NUM.match(line) or RE_MARKER.match(line) or RE_SOLFA.match(line):
            if RE_STANZA_NUM.match(line):
                in_refrain = False
                new_block = True
            continue
        refrain_here = False
        if RE_REFRAIN.match(line):
            in_refrain = True
            refrain_here = True
            new_block = True
            line = RE_REFRAIN.sub("", line).strip()
            if not line:
                continue
        if new_block:
            block_idx += 1
            line_idx = 0
            new_block = False
            if not refrain_here:      # un nouveau bloc sans "Bẹji:" clôt le refrain
                in_refrain = False
        line = RE_INLINE_MARK.sub("", line).strip()
        line = line.rstrip(".").strip() if line.endswith("...") else line
        if not line:
            continue
        line_idx += 1
        verses.append({"block": block_idx, "line": line_idx, "refrain": in_refrain, "text": line})
    return verses


def git_head(repo: Path) -> str | None:
    try:
        return subprocess.check_output(
            ["git", "-C", str(repo), "rev-parse", "HEAD"], text=True, stderr=subprocess.DEVNULL
        ).strip()
    except Exception:
        return None


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--ecc", type=Path, default=ROOT.parent / "ecc-cantiques",
                    help="Chemin du dépôt ecc-cantiques (défaut : ../ecc-cantiques)")
    ap.add_argument("--lang", default="goun", help="Langue à extraire (défaut : goun)")
    args = ap.parse_args()

    hymn_dir = args.ecc / "hymns" / args.lang
    if not hymn_dir.is_dir():
        print(f"[ERREUR] Dossier introuvable : {hymn_dir}")
        sys.exit(1)

    seen_bodies: dict[str, str] = {}
    duplicates = []
    all_verses = []

    for path in sorted(hymn_dir.glob("*.md")):
        meta, body = read_hymn(path)
        hymn_id = str(meta.get("id") or path.stem)
        verses = parse_body(body)
        digest = hashlib.sha1("\n".join(v["text"].lower() for v in verses).encode("utf-8")).hexdigest()
        if digest in seen_bodies:
            duplicates.append({"id": hymn_id, "duplicate_of": seen_bodies[digest]})
            continue
        seen_bodies[digest] = hymn_id
        for v in verses:
            v.update({
                "ref": f"{hymn_id}#{v['block']}.{v['line']}",
                "hymn_id": hymn_id,
                "number": meta.get("number"),
                "variant": meta.get("variant"),
                "title": meta.get("title"),
                "file": f"hymns/{args.lang}/{path.name}",
            })
            v["tokens"] = [t["form"] for t in tokenize(v["text"])]
            all_verses.append(v)

    # --- Fréquences / concordance ---------------------------------------------
    freq = Counter()
    hymns_per_form = defaultdict(set)
    concordance = defaultdict(list)
    first_example = {}
    for v in all_verses:
        for form in v["tokens"]:
            freq[form] += 1
            hymns_per_form[form].add(v["hymn_id"])
            if not concordance[form] or concordance[form][-1] != v["ref"]:
                concordance[form].append(v["ref"])
            first_example.setdefault(form, v)

    # --- Variantes graphiques probables ---------------------------------------
    by_skel = defaultdict(list)
    for form in freq:
        by_skel[skeleton(form)].append(form)
    variant_groups = {k: sorted(v, key=lambda f: -freq[f]) for k, v in by_skel.items() if len(v) > 1}

    # --- Écriture --------------------------------------------------------------
    OUT_DIR.mkdir(parents=True, exist_ok=True)

    with open(OUT_DIR / "vers.jsonl", "w", encoding="utf-8", newline="\n") as f:
        for v in all_verses:
            row = {k: v[k] for k in ("ref", "hymn_id", "number", "variant", "title",
                                     "block", "line", "refrain", "text", "tokens", "file")}
            if row["variant"] is None:
                del row["variant"]
            f.write(json.dumps(row, ensure_ascii=False) + "\n")

    with open(OUT_DIR / "formes.tsv", "w", encoding="utf-8", newline="\n") as f:
        f.write("forme\tfrequence\tnb_cantiques\tforme_normalisee\tsquelette\texemple_ref\texemple\n")
        for form, n in sorted(freq.items(), key=lambda kv: (-kv[1], kv[0])):
            ex = first_example[form]
            f.write(f"{form}\t{n}\t{len(hymns_per_form[form])}\t{normalize_form(form)}\t"
                    f"{skeleton(form)}\t{ex['ref']}\t{ex['text']}\n")

    with open(OUT_DIR / "concordance.json", "w", encoding="utf-8", newline="\n") as f:
        ordered = [k for k, _ in sorted(freq.items(), key=lambda kv: (-kv[1], kv[0]))]
        f.write("{\n")
        for i, k in enumerate(ordered):
            sep = "," if i < len(ordered) - 1 else ""
            f.write(f"{json.dumps(k, ensure_ascii=False)}: {json.dumps(concordance[k])}{sep}\n")
        f.write("}\n")

    with open(OUT_DIR / "variantes.tsv", "w", encoding="utf-8", newline="\n") as f:
        f.write("squelette\tfrequence_totale\tformes\n")
        for skel, forms in sorted(variant_groups.items(), key=lambda kv: -sum(freq[x] for x in kv[1])):
            total = sum(freq[x] for x in forms)
            f.write(f"{skel}\t{total}\t" + " | ".join(f"{x} ({freq[x]})" for x in forms) + "\n")

    meta = {
        "source": "https://github.com/jules-mahounou/ecc-cantiques",
        "source_commit": git_head(args.ecc),
        "language": args.lang,
        "generated_at": date.today().isoformat(),
        "generator": "GunbleTokenizer (scripts/extract_ecc_corpus.py)",
        "counts": {
            "hymns": len(seen_bodies),
            "verses": len(all_verses),
            "tokens": sum(freq.values()),
            "forms": len(freq),
            "variant_groups": len(variant_groups),
        },
        "duplicates_skipped": duplicates,
        "ref_format": "<hymn_id>#<bloc>.<ligne>  (bloc = strophe ou refrain, compté à partir de 1)",
    }
    with open(OUT_DIR / "meta.json", "w", encoding="utf-8", newline="\n") as f:
        json.dump(meta, f, ensure_ascii=False, indent=2)

    c = meta["counts"]
    print(f"[OK] {c['hymns']} cantiques, {c['verses']} vers, {c['tokens']} tokens, "
          f"{c['forms']} formes, {c['variant_groups']} groupes de variantes")
    if duplicates:
        print(f"     {len(duplicates)} doublon(s) écarté(s) : "
              + ", ".join(f"{d['id']}={d['duplicate_of']}" for d in duplicates))
    print(f"     -> {OUT_DIR.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
