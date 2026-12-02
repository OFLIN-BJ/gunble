#!/usr/bin/env python3
"""
wiktionnaire.py — GunbleWiktionnaire (outil du projet Gunble)
=============================================================
Lit l'extrait gun du Wiktionnaire anglais (kaikki.org, licence CC BY-SA) et le compare au dictionnaire.

Source (à télécharger hors du dépôt) :
    https://kaikki.org/dictionary/Gun/kaikki.org-dictionary-Gun.jsonl

Usage :
    python scripts/wiktionnaire.py            # compare, écrit data/corpus/wiktionnaire-gun/
    python scripts/wiktionnaire.py --lot      # écrit aussi le lot (traductions : traductions.yaml)

Sorties (data/corpus/wiktionnaire-gun/) :
    mots.json       mots regroupés (graphies d'un même mot réunies par prononciation et sens)
    accords.json    entrée du dictionnaire -> mot du Wiktionnaire qui confirme son sens
                    (GunbleGenerator en tire la prononciation et une preuve indépendante)
    a-comparer.tsv  même graphie mais sens différent : homonymes probables, ou désaccords
"""

import argparse
import json
import re
import sys
import unicodedata
from collections import defaultdict
from pathlib import Path

import yaml

sys.path.insert(0, str(Path(__file__).resolve().parent))
from align_bible import base_form  # noqa: E402
from extract_ecc_corpus import normalize_form  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "data" / "corpus" / "wiktionnaire-gun"
LOADER = getattr(yaml, "CSafeLoader", yaml.SafeLoader)
LOT = "wiktionnaire-lot-05"
POS = {"noun": "nom", "verb": "verbe", "name": "nom_propre", "pron": "pronom", "adv": "adverbe", "det": "déterminant",
       "adj": "adjectif", "num": "numéral", "prep": "préposition", "conj": "conjonction", "particle": "particule",
       "intj": "interjection", "postp": "postposition", "phrase": "locution", "proverb": "locution"}
STOP = set("the and for that with from person one who something someone used form noun nouns describing first second "
           "third singular plural personal pronoun possessive adjective".split())


def flat(w):
    return "".join(c for c in unicodedata.normalize("NFD", w) if c.isalpha())


def key(w):
    """Clé de rapprochement : sans tons, graphies du Bénin (x, ɖ) et du Nigeria (h, d) confondues."""
    w = base_form(unicodedata.normalize("NFC", w).lower()).replace("ɖ", "d").replace("x", "h").replace("ṣ", "s")
    return flat(w.replace("ɛ", "e").replace("ɔ", "o").replace("ṣ", "s"))


def vowels(w):
    """Comme key(), mais garde la différence e/ɛ et o/ɔ : « oto » (oreille) ≠ « otɔ » (père)."""
    w = base_form(unicodedata.normalize("NFC", w).lower()).replace("ɖ", "d").replace("x", "h")
    return "".join(c for c in unicodedata.normalize("NFD", w) if c.isalpha())


def stems(t):
    return {w[:5] for w in re.findall(r"[a-z]+", t.lower()) if len(w) > 2 and w not in STOP}


def load_words(path: Path):
    groups, seen = [], {}
    for line in open(path, encoding="utf-8"):
        r = json.loads(line)
        if r.get("pos") in ("suffix", "prefix", "character", "letter"):
            continue
        glosses = []
        for s in r.get("senses", []):
            if {"form-of", "alt-of"} & set(s.get("tags") or []):
                continue
            glosses += [g for g in s.get("glosses", []) if g not in glosses]
        if not glosses:
            continue
        ipa = next((x["ipa"] for x in r.get("sounds", []) if x.get("ipa")), "")
        pos = POS.get(r["pos"], "nom")
        k = (key(r["word"]), flat(ipa), ipa, tuple(sorted(stems(" ".join(glosses)))) or tuple(glosses))
        if k in seen:
            g = seen[k]
            if r["word"] not in g["formes"]:
                g["formes"].append(r["word"])
            continue
        g = {"formes": [r["word"]], "pos": pos, "en": glosses, "ipa": ipa, "ety": r.get("etymology_text", "")}
        seen[k] = g
        groups.append(g)
    for g in groups:
        nig = [f for f in g["formes"] if not set(f.lower()) & set("xɖ")]   # graphie déjà employée par Gunble
        g["hw"] = normalize_form(sorted(nig or g["formes"], key=lambda f: (len(f), f))[0])
        g["id"] = f"{key(g['hw'])}|{g['ipa']}|{g['en'][0][:30]}"
    return groups


def load_entries():
    idx, all_e = defaultdict(list), {}
    for p in sorted((ROOT / "data" / "entries").glob("*.yaml")):
        e = yaml.load(p.read_text(encoding="utf-8"), LOADER) or {}
        if LOT in (e.get("tags") or []):
            continue
        all_e[e["id"]] = e
        for k in {key(str(w)) for w in [e["headword"]] + [a["form"] for a in e.get("attested_forms") or []]}:
            idx[k].append(e)
    return idx, all_e


def prononciation(ipa: str) -> str:
    """Prononciation utilisable : écartée si tous les tons sont moyens (valeur par défaut du Wiktionnaire)."""
    tons = set(unicodedata.normalize("NFD", ipa)) & {"\u0300", "\u0301", "\u0302", "\u030c"}
    return ipa if tons else ""


def appliquer(entry: dict) -> None:
    """Ajoute à une entrée la confirmation indépendante du Wiktionnaire (preuve, prononciation, désaccords)."""
    if not (OUT / "accords.json").exists():
        return
    global _ACC
    try:
        acc = _ACC
    except NameError:
        acc = _ACC = json.loads((OUT / "accords.json").read_text(encoding="utf-8"))
    prov = entry.setdefault("provenance", {"origin": "generateur"})
    for g in acc["confirme"].get(entry["id"], []):
        if acc["vedettes"].get(entry["id"]) != entry["headword"]:
            continue   # l'identifiant ne désigne plus le même mot
        n = next((s["id"] for s in entry["senses"] if stems(s.get("definition_en", "")) & stems(" ".join(g["en"]))), 1)
        prov.setdefault("evidence", []).append({"corpus": "wiktionnaire-gun", "sense": n, "verdict": "confirme",
                                                "form": g["formes"][0], "candidates_en": g["en"][:3]})
        # une prononciation seulement si l'entrée n'a qu'un sens et que le Wiktionnaire n'en donne qu'une
        une = len({x["ipa"] for x in acc["confirme"][entry["id"]]}) == 1 and len(entry["senses"]) == 1
        if une and prononciation(g["ipa"]) and not entry.get("phonetic"):
            entry["phonetic"] = g["ipa"]
            entry.setdefault("metadata", {})
            entry["metadata"]["notes"] = " ".join(filter(None, [entry["metadata"].get("notes"),
                                                  "Prononciation : Wiktionnaire (CC BY-SA), à confirmer."]))
    for g in acc["desaccord"].get(entry["id"], []):
        prov.setdefault("open_questions", []).append(
            f"Le Wiktionnaire donne un autre sens à {' / '.join(g['formes'])} {g['ipa']} : « {' ; '.join(g['en'])} ». Homonyme, ou erreur ?")


def ecrire_lot(nouveaux, trad, idx, words):
    """Lot de propositions : mots du Wiktionnaire + titres de Wikipédia retenus (titres-lot.yaml)."""
    import wikipedia as WP
    nkeys = defaultdict(int)
    for g in words:
        nkeys[key(g["hw"])] += 1
    phrases = defaultdict(list)
    if (WP.SRC / "guwwiki.xml.bz2").exists():
        for pid, _t, text in WP.articles():
            for sent in re.split(r"(?<=[.!?])\s+|\n+", WP.plain(text)):
                sent = re.sub(r"\s+", " ", sent).strip()
                toks = [t["form"] for t in WP.tokenize(sent)]
                if 5 <= len(toks) <= 14 and sent[-1:] in ".!?":
                    for k in {key(t) for t in toks}:
                        if len(phrases[k]) < 10:
                            phrases[k].append((len(toks), pid, sent))
    items = []
    for g in nouveaux:
        t = trad.get(g["id"], {})
        if not t.get("fr"):
            continue
        formes = g["formes"] + g.get("autres", [])
        pron = prononciation(g["ipa"])
        hw = unicodedata.normalize("NFC", g["hw"])
        it = {"hw": hw, "pos": "nom" if g["pos"] == "nom_propre" and t["d"] != "noms_propres" else g["pos"],
              "fr": t["fr"], "en": "; ".join(g["en"])[:120], "d": t["d"], "c": 0.75,
              "attest": {"source": "wiktionnaire-gun", "formes": formes}, "q": []}
        if pron:
            it["phon"] = pron
        if g["ety"] and len(g["ety"]) < 200:
            it["et"] = "Wiktionnaire (en anglais) : " + g["ety"]
        homo = [e for e in idx.get(key(hw), [])]
        if homo:
            it["q"].append("Même graphie que " + ", ".join(f"{e['headword']} ({e['id']})" for e in homo[:3]) + " : le ton les distingue-t-il ?")
        # une phrase de Wikipédia seulement si la graphie ne désigne qu'un mot
        if not homo and nkeys[key(hw)] == 1:
            it["ex"] = [{"goun": s, "source": "Wikipédia en gun (CC BY-SA 4.0)", "ref": f"guwwiki:{p}"} for _n, p, s in sorted(phrases[key(hw)])[:2]]
        items.append(it)
    tl = ROOT / "data" / "corpus" / "wikipedia-gun" / "titres-lot.yaml"
    for x in (yaml.load(tl.read_text(encoding="utf-8"), LOADER)["titres"] if tl.exists() else []):
        hw = normalize_form(x["mot"])
        items.append({"hw": hw, "pos": x.get("pos", "nom"), "fr": x["fr"], "en": x["en"], "d": x["d"], "c": x.get("c", 0.65),
                      "attest": {"source": "wikipedia-gun", "formes": [x["mot"]]},
                      "ex": [{"goun": s, "source": "Wikipédia en gun (CC BY-SA 4.0)", "ref": f"guwwiki:{p}"}
                             for _n, p, s in sorted(phrases[key(x["mot"])])[:2]],
                      "q": ["Sens tiré du titre d'un article de Wikipédia et de son équivalent français ou anglais : à confirmer."] + x.get("q", [])})
    head = f"""# Lot de propositions — {LOT} : Wiktionnaire gun et titres de la Wikipédia gun
# =============================================================================
# CE FICHIER CONTIENT DES HYPOTHÈSES, PAS DES VÉRITÉS. Généré par GunbleWiktionnaire : ne pas modifier à la main,
# corriger data/corpus/wiktionnaire-gun/traductions.yaml ou data/corpus/wikipedia-gun/titres-lot.yaml.
# Sources : Wiktionnaire anglais (via kaikki.org) et Wikipédia en gun, licence CC BY-SA.

source: wiktionnaire+wikipedia
author: "Jules TODJINOU"
generator: "GunbleGenerator"
assistant: "Claude Opus 5.5 (assistant pilote)"
origin: publication
date: "2026-12-02"

entries:
"""
    flow = lambda d: "{" + ", ".join(f"{k}: {json.dumps(v, ensure_ascii=False)}" for k, v in d.items()) + "}"
    (ROOT / "data" / "proposals" / f"{LOT}.yaml").write_text(head + "".join(f"  - {flow(i)}\n" for i in items), encoding="utf-8", newline="\n")
    print(f"[OK] {len(items)} propositions -> data/proposals/{LOT}.yaml "
          f"({sum('phon' in i for i in items)} avec prononciation, {sum(bool(i.get('ex')) for i in items)} avec exemple)")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--source", type=Path, default=ROOT.parent / "corpus-externes" / "wiktionnaire" / "gun.jsonl")
    ap.add_argument("--lot", action="store_true")
    ap.add_argument("--liste", action="store_true", help="Afficher les mots à traduire")
    args = ap.parse_args()

    words, (idx, tous) = load_words(args.source), load_entries()
    accords, comparer, nouveaux = {}, [], []
    for g in words:
        cands = {e["id"]: e for f in g["formes"] for e in idx.get(key(f), [])}
        ok = [e for e in cands.values()
              if stems(" ".join(s.get("definition_en", "") for s in e["senses"])) & stems(" ".join(g["en"]))]
        # une seule entrée confirmée par mot : celle dont les voyelles collent le mieux
        ok.sort(key=lambda e: (vowels(e["headword"]) not in {vowels(f) for f in g["formes"]}, e["id"]))
        if ok:
            accords.setdefault(ok[0]["id"], []).append(g)
        else:
            if cands:
                comparer.append((g, list(cands.values())))
            nouveaux.append(g)

    trad = {}
    if (OUT / "traductions.yaml").exists():
        trad = yaml.load((OUT / "traductions.yaml").read_text(encoding="utf-8"), LOADER)["traductions"]
    by_id = {g["id"]: g for g in nouveaux}
    desaccords = defaultdict(list)
    for g in nouveaux:
        t = trad.get(g["id"], {})
        if t.get("confirme"):
            accords.setdefault(t["confirme"], []).append(g)
        elif t.get("compare"):
            desaccords[t["compare"]].append(g)
        elif t.get("avec") in by_id:
            by_id[t["avec"]].setdefault("autres", []).extend(g["formes"])

    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "mots.json").write_text(json.dumps(words, ensure_ascii=False, indent=1), encoding="utf-8", newline="\n")
    (OUT / "accords.json").write_text(json.dumps(
        {"vedettes": {i: tous[i]["headword"] for i in sorted(set(accords) | set(desaccords))},
         "confirme": accords, "desaccord": desaccords}, ensure_ascii=False, indent=1), encoding="utf-8", newline="\n")
    with open(OUT / "a-comparer.tsv", "w", encoding="utf-8", newline="\n") as f:
        f.write("mot\tprononciation\tsens_wiktionnaire\tentrees_gunble\n")
        for g, es in comparer:
            f.write(f"{' / '.join(g['formes'])}\t{g['ipa']}\t{' ; '.join(g['en'])}\t" +
                    " | ".join(f"{e['id']} {e['headword']} = {e['senses'][0]['definition_fr']}" for e in es) + "\n")
    print(f"[OK] {len(words)} mots regroupés : {sum(map(len, accords.values()))} confirment {len(accords)} entrées, "
          f"{len(nouveaux)} à ajouter (dont {len(comparer)} homonymes ou désaccords)")
    if args.lot:
        ecrire_lot(nouveaux, trad, idx, words)
    if args.liste:
        for i, g in enumerate(nouveaux):
            print(f"{i}|{g['hw']}|{g['pos'][:5]}|{'; '.join(g['en'])[:90]}")


if __name__ == "__main__":
    main()
