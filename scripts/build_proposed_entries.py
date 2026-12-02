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

# lecture rapide (analyseur C) quand il est disponible
yaml.safe_load = lambda s: yaml.load(s, Loader=getattr(yaml, "CSafeLoader", yaml.SafeLoader))

sys.path.insert(0, str(Path(__file__).resolve().parent))
import wiktionnaire  # noqa: E402
from avis import appliquer as appliquer_avis, charger as charger_avis  # noqa: E402
from extract_ecc_corpus import skeleton, tokenize  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
CORPUS_DIR = ROOT / "data" / "corpus" / "ecc-cantiques"
BIBLE_DIR = ROOT / "data" / "corpus" / "bible-bwl23"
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


def load_bible():
    """Données dérivées de la Bible (formes + références), si GunbleAligner a tourné."""
    if not (BIBLE_DIR / "formes.tsv").exists():
        return {}, {}
    with open(BIBLE_DIR / "formes.tsv", encoding="utf-8") as f:
        freq = {r["forme"]: int(r["frequence"]) for r in csv.DictReader(f, delimiter="\t")}
    with open(BIBLE_DIR / "concordance.json", encoding="utf-8") as f:
        concordance = json.load(f)
    return freq, concordance


class BibleTexts:
    """Texte local des bibles (dépôt ../bible, jamais publié en entier) pour de COURTS extraits.

    - verset court (≤ SHORT_VERSE mots) : cité en entier, avec Louis Segond / King James ;
    - sinon : fenêtre de quelques mots autour du mot, sans traduction.
    """
    SHORT_VERSE = 9
    WINDOW = 4

    def __init__(self, bible_dir: Path):
        self.ok = False
        gun_path = bible_dir / "BWL23" / "verses.jsonl"
        if not gun_path.exists():
            return
        self.gun, self.rank = {}, {}
        for i, line in enumerate(open(gun_path, encoding="utf-8")):
            r = json.loads(line)
            self.gun[r["ref"]] = r["text"]
            self.rank[r["ref"]] = i
        self.tr = {}
        sizes = self._sizes(self.gun)
        for abbr in ("LSG", "KJV"):
            p = bible_dir / abbr / "verses.jsonl"
            if not p.exists():
                continue
            rows = {}
            for line in open(p, encoding="utf-8"):
                r = json.loads(line)
                rows[r["ref"]] = r["text"]
            other = self._sizes(rows)
            same = {ch for ch in sizes if other.get(ch) == sizes[ch]}  # même découpage en versets
            self.tr[abbr] = (rows, same)
        self.ok = True

    @staticmethod
    def _sizes(rows: dict) -> dict:
        sizes = {}
        for ref in rows:
            ch = ref.rsplit(".", 1)[0]
            sizes[ch] = sizes.get(ch, 0) + 1
        return sizes

    def examples(self, forms: set, refs: list, n: int, used: set, ngram=None) -> list:
        if not self.ok or n <= 0:
            return []
        short, longer = [], []
        for ref in refs:
            if ref in used or ref not in self.gun:
                continue
            toks = [t["form"] for t in tokenize(self.gun[ref])]
            (short if len(toks) <= self.SHORT_VERSE else longer).append(ref)
        short.sort(key=lambda r: (len(self.gun[r].split()), self.rank[r]))
        longer.sort(key=lambda r: self.rank[r])
        out, books = [], set()
        for ref in short + longer:            # versets courts d'abord, un par livre
            book = ref.split(".")[0]
            if book in books:
                continue
            ex = self._example(ref, forms, full=ref in short, ngram=ngram)
            if ex:
                out.append(ex)
                books.add(book)
                used.add(ref)
            if len(out) == n:
                break
        return out

    def ngram_examples(self, ngram: list, n: int, used: set) -> list:
        """Exemples pour une expression : versets contenant la suite de mots `ngram`."""
        if not self.ok or n <= 0:
            return []
        if getattr(self, "_toks", None) is None:
            self._toks = {r: [t["form"] for t in tokenize(txt)] for r, txt in self.gun.items()}
        k = len(ngram)
        refs = [r for r, toks in self._toks.items()
                if any(toks[i:i + k] == ngram for i in range(len(toks) - k + 1))]
        return self.examples(set(), refs, n, used, ngram=ngram)

    def _window(self, text: str, forms: set, ngram):
        """Indices (début, fin) de la fenêtre de mots autour du mot ou de l'expression."""
        words = text.split()
        flat = []  # (forme, indice du mot)
        for i, w in enumerate(words):
            flat += [(t["form"], i) for t in tokenize(w)]
        if ngram:
            k = len(ngram)
            for j in range(len(flat) - k + 1):
                if [f for f, _ in flat[j:j + k]] == ngram:
                    return words, flat[j][1], flat[j + k - 1][1]
        else:
            for f, i in flat:
                if f in forms:
                    return words, i, i
        return words, None, None

    def _example(self, ref: str, forms: set, full: bool, ngram=None):
        text = self.gun[ref]
        ex = {"goun": text, "source": "Bible gun 1923 (extrait)", "ref": f"bible-bwl23:{ref}"}
        if full:
            ch = ref.rsplit(".", 1)[0]
            for abbr, key in (("LSG", "fr"), ("KJV", "en")):
                rows, same = self.tr.get(abbr, ({}, set()))
                if ch in same and ref in rows:
                    ex[key] = rows[ref]
            if "fr" in ex:
                ex["translation_status"] = "proposed"
            return ex
        words, start, end = self._window(text, forms, ngram)
        if start is None:
            return None
        a, b = max(0, start - self.WINDOW), min(len(words), end + self.WINDOW + 1)
        ex["goun"] = ("… " if a > 0 else "") + " ".join(words[a:b]) + (" …" if b < len(words) else "")
        return ex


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
def existing_meta(path: Path) -> dict:
    try:
        return yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    except Exception:
        return {"status": "unknown"}


def existing_status(path: Path):
    return existing_meta(path).get("status")


def dump_yaml(path: Path, header: str, data: dict):
    body = yaml.safe_dump(data, allow_unicode=True, sort_keys=False, width=1000, default_flow_style=False)
    path.write_text(header + body, encoding="utf-8", newline="\n")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("lot", type=Path, help="Fichier de propositions (data/proposals/....yaml)")
    ap.add_argument("--update", action="store_true", help="Réécrire les entrées encore en statut proposed")
    ap.add_argument("--bible-dir", type=Path, default=ROOT.parent / "bible" / "data",
                    help="Bibles locales pour les courts extraits (défaut ../bible/data ; ignoré si absent)")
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
    b_freq, b_conc = load_bible()
    avis_reponses, avis_decisions = charger_avis()   # réponses des locuteurs (data/avis/)
    bible_texts = BibleTexts(args.bible_dir)
    if not bible_texts.ok:
        print(f"[INFO] Bibles locales absentes ({args.bible_dir}) : pas d'extraits bibliques.")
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

    # Propriété des fichiers :
    #  - le générateur peut réécrire les entrées de SON lot en statut `proposed` ou `review`
    #    (le statut `review` est posé par le lot lui-même, après relecture par un locuteur) ;
    #  - il ne touche jamais aux entrées des autres lots ni aux entrées retouchées à la main
    #    (`draft`, `validated`, `deprecated`) : leur ID est réservé, ou l'élément du lot est sauté.
    GENERATOR_STATUSES = {"proposed", "review"}
    reserved, protected = set(), set()
    for p in ENTRIES_DIR.glob("*.yaml"):
        m = existing_meta(p)
        own = lot_name in (m.get("tags") or [])
        if own and m.get("status") not in GENERATOR_STATUSES:
            protected.add(p.stem)
        elif not own:
            reserved.add(p.stem)

    header = (f"# PROPOSITION GÉNÉRÉE — à vérifier par des locuteurs.\n"
              f"# Auteur : {author}  |  Lot : {lot_rel}  |  Outil : {generator}\n"
              f"# Si vous corrigez ce fichier à la main, passez `status` à draft (sinon il sera régénéré).\n\n")
    header_relue = header.replace("PROPOSITION GÉNÉRÉE — à vérifier par des locuteurs.", "ENTRÉE GÉNÉRÉE, relue par un locuteur.")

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
        used_bible_refs = set()
        for i, s in enumerate(raw_senses, 1):
            s_forms = set(s["f"]) & set(freq) if s.get("f") else forms
            if i > 1 and not (s.get("match") or s.get("f")):
                # sens secondaire sans critère propre : on ne recopie pas les exemples du sens 1
                exs, n_cands = [], 0
            else:
                exs, n_cands = pick_examples(verses, s_forms, s.get("match"))
            # compléter avec de courts extraits bibliques : seulement si le sens a ses propres
            # formes bibliques (clé `bible` du sens), ou si l'entrée n'a qu'un seul sens
            s_bible = s.get("bible") if s.get("bible") is not None else (
                item.get("bible") if len(raw_senses) == 1 else [])
            s_bible = [b for b in (s_bible or []) if b in b_freq]
            b_refs = [r for b in sorted(s_bible, key=lambda x: (-b_freq[x], x)) for r in b_conc.get(b, [])]
            bex = bible_texts.examples(set(s_bible), b_refs, MAX_EXAMPLES - len(exs), used_bible_refs)
            if not exs and not bex and not item.get("attest"):
                warnings.append(f"{hw} sens {i} : aucun exemple trouvé")
            sense = {"id": i, "definition_fr": s["fr"]}
            if s.get("en"):
                sense["definition_en"] = s["en"]
            sense["domain"] = s.get("d") or item.get("d", "grammaire")
            if item.get("reg"):
                sense["register"] = item["reg"]
            if exs or bex:
                sense["examples"] = [example_obj(v) for v in exs] + bex
                all_refs += [v["ref"] for v in exs]
            sense["translations"] = {"fr": s["fr"].split(" (")[0].split(" ;")[0]}
            if s.get("en"):
                sense["translations"]["en"] = s["en"].split(" (")[0].split(";")[0].strip()
            senses.append(sense)

        # références corpus supplémentaires
        for f in sorted(forms, key=lambda x: (-freq[x], x)):
            for r in concordance.get(f, []):
                if len(all_refs) >= MAX_REFS:
                    break
                if r not in all_refs:
                    all_refs.append(r)
        refs = [f"ecc-cantiques:{r}" for r in all_refs[:MAX_REFS]]

        # formes bibliques (clé `bible`) : attestations + références de versets (sans texte)
        b_forms = [b for b in item.get("bible", []) if b in b_freq]
        for b in sorted(b_forms, key=lambda x: (-b_freq[x], x)):
            for r in b_conc.get(b, [])[:max(0, MAX_REFS - len(refs))]:
                refs.append(f"bible-bwl23:{r}")

        questions = list(item.get("q", []))
        questions.append("Tons et transcription phonétique à établir par des locuteurs.")

        # ID
        base = ascii_of(hw)
        n = 1
        while f"goun-{base}-{n:03d}" in reserved or f"goun-{base}-{n:03d}" in assigned:
            n += 1
        entry_id = f"goun-{base}-{n:03d}"
        assigned.add(entry_id)
        if entry_id in protected:
            print(f"  [PROTÉGÉE] {entry_id} a été retouchée à la main : laissée telle quelle.")
            skipped += 1
            continue
        status = item.get("status", "proposed")
        reviewers = item.get("reviewers") or []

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
        ] + [
            {"form": b, "source": "bible-bwl23", "count": b_freq[b]}
            for b in sorted(b_forms, key=lambda x: (-b_freq[x], x))
        ] + [{"form": f, "source": item["attest"]["source"]} for f in (item.get("attest") or {}).get("formes", [])]
        if item.get("phon"):
            entry["phonetic"] = item["phon"]
        if item.get("ex"):      # exemples fournis par le lot (Wikipédia)
            entry["senses"][0].setdefault("examples", []).extend(item["ex"])
        entry["provenance"] = {
            "origin": item.get("origin") or lot.get("origin", "generateur"),
            "generator": generator,
            **({"assistant": assistant} if assistant else {}),
            "corpus_refs": refs,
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
        sources = {"wiktionnaire-gun": ["Wiktionnaire (gun), CC BY-SA"], "wikipedia-gun": ["Wikipédia en gun, CC BY-SA 4.0"]}.get(
            (item.get("attest") or {}).get("source"), [])
        if forms:
            sources.append("ECC-Cantiques (goun), voir data/corpus/ecc-cantiques/")
        if b_forms:
            sources.append("Bible gun 1923, données dérivées, voir data/corpus/bible-bwl23/")
        entry["metadata"] = {
            "contributor": author,
            "source": " ; ".join(sources) or "inconnue",
            "created_at": today,
            "updated_at": item.get("updated") or today,
            "version": 1,
        }
        if reviewers:
            entry["metadata"]["reviewers"] = reviewers
        if item.get("note"):
            entry["metadata"]["notes"] = item["note"]
        entry["status"] = status
        entry["tags"] = [lot_name] + (["cantique"] if forms else []) + (["bible"] if b_forms else [])
        wiktionnaire.appliquer(entry)
        appliquer_avis(entry, avis_reponses, avis_decisions, warnings)

        path = ENTRIES_DIR / f"{entry_id}.yaml"
        if path.exists() and not args.update:
            skipped += 1
            continue
        dump_yaml(path, header_relue if entry["status"] == "review" else header, entry)
        written += 1

    # --- Expressions -> data/phrases ----------------------------------------------
    PHRASES_DIR.mkdir(parents=True, exist_ok=True)
    from_bible = str(lot.get("source", "")).startswith("bible")
    for item in lot.get("expressions", []):
        exs = pick_examples(verses, None, item["match"])[0] if item.get("match") else []
        bex = bible_texts.ngram_examples(item["bible_ngram"], MAX_EXAMPLES - len(exs), set()) \
            if item.get("bible_ngram") else []
        if not exs and not bex:
            warnings.append(f"expression « {item['goun']} » : aucun exemple trouvé")
        pid = f"ph-{'bible' if from_bible else 'ecc'}-expr-{ascii_of(item['hw'])}"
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
        examples = [{"goun": v["text"], "ref": f"ecc-cantiques:{v['ref']}"} for v in exs]
        examples += [{k: b[k] for k in ("goun", "fr", "en", "ref") if k in b} for b in bex]
        if examples:
            phrase["examples"] = examples
        if exs:
            phrase["source"] = {"corpus": "ecc-cantiques", "ref": exs[0]["ref"], "file": exs[0]["file"]}
        elif bex:
            phrase["source"] = {"corpus": "bible-bwl23", "ref": bex[0]["ref"].split(":", 1)[1]}
        else:
            phrase["source"] = {"corpus": "bible-bwl23" if from_bible else "ecc-cantiques"}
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
    # --- Nettoyage : fichiers de CE lot qui n'en font plus partie (proposition écartée, renommée…) ------
    # Seuls les fichiers encore en `proposed` / `review` sont retirés ; jamais une entrée retouchée à la main.
    expr_ids = {f"ph-{'bible' if from_bible else 'ecc'}-expr-{ascii_of(it['hw'])}" for it in lot.get("expressions", [])}
    removed = []
    for folder, keep in ((ENTRIES_DIR, assigned), (PHRASES_DIR, expr_ids)):
        for p in folder.glob("*.yaml"):
            m = existing_meta(p)
            if lot_name in (m.get("tags") or []) and m.get("status") in GENERATOR_STATUSES and p.stem not in keep:
                p.unlink()
                removed.append(p.stem)
    if removed:
        print(f"[INFO] {len(removed)} fichier(s) retiré(s), ils ne font plus partie du lot : {' '.join(removed)}")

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
