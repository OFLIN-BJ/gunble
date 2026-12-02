#!/usr/bin/env python3
"""
find_gun.py — GunbleFinder (outil du projet Gunble)
===================================================
Part de listes de mots français/anglais (data/listes/*.yaml) et cherche, pour chacun,
l'équivalent gun dans la Bible alignée (gun 1923 / Louis Segond / King James).

Pour chaque mot de la liste :
  - « déjà couvert »  : un sens du dictionnaire porte déjà ce mot ;
  - « trouvé »        : un mot gun s'aligne bien (score ≥ 0.35) -> proposition dans le lot ;
  - « incertain »     : alignement faible (0.2 – 0.35) -> proposition à faible confiance ;
  - « à collecter »   : absent de la Bible ou introuvable -> liste pour les locuteurs.

Le score combine l'alignement avec le français ET avec l'anglais (moyenne des scores de Dice),
ce qui limite les faux amis d'une seule traduction.

Usage :
    python scripts/find_gun.py                               # toutes les listes -> lot vie-courante-lot-04
    python scripts/find_gun.py --lot vie-courante-lot-04 --force

Sorties :
    data/proposals/<lot>.yaml               brouillon de lot (relecture : <lot>-relecture.yaml)
    data/proposals/<lot>-candidats.tsv      chaque mot de liste, son statut et ses 3 meilleurs candidats
    data/listes/a-collecter.tsv             mots à collecter auprès des locuteurs
    data/listes/A_COLLECTER.md              la même liste, lisible et classée par domaine
    data/listes/couverture.json             couverture de chaque liste (lue par GunbleStats)
"""

import argparse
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
from extract_ecc_corpus import normalize_form  # noqa: E402
from align_bible import aligned_refs, base_form, load_version, tokens_gun, tokens_target  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
LISTS = ROOT / "data" / "listes"
PROPOSALS = ROOT / "data" / "proposals"
ENTRIES = ROOT / "data" / "entries"
FOUND, UNSURE = 0.35, 0.20

STATUS_FR = {"deja_couvert": "déjà couvert", "trouve": "trouvé", "incertain": "incertain",
             "a_collecter": "à collecter"}


# --- Listes ----------------------------------------------------------------------------------
def parse_list(path: Path):
    d = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    items = []
    for raw in d.get("mots", []):
        parts = [p.strip() for p in raw.split("|")]
        fr_forms = [f.strip() for f in parts[0].split(",") if f.strip()]
        en_forms = [f.strip() for f in parts[1].split(",") if f.strip()] if len(parts) > 1 else []
        pos = parts[2] if len(parts) > 2 and parts[2] else "nom"
        dom = parts[3] if len(parts) > 3 and parts[3] else d.get("domaine", "vie_quotidienne")
        items.append({"liste": d.get("liste", path.stem), "fr": fr_forms[0], "fr_forms": fr_forms,
                      "en": en_forms[0] if en_forms else "", "en_forms": en_forms, "pos": pos, "d": dom})
    return d.get("liste", path.stem), d.get("titre", path.stem), items


def search_forms(forms: list, noun: bool, lang: str) -> list:
    """Formes de recherche : on écarte celles qui ont une précision entre parenthèses
    (affichage seulement) et on ajoute le pluriel régulier des noms."""
    out = []
    for f in forms:
        if "(" in f:
            continue
        out.append(f.lower())
        if noun and " " not in f:
            if lang == "fr" and not f.endswith(("s", "x", "z")):
                out.append(f.lower() + ("x" if f.endswith(("au", "eu")) else "s"))
            if lang == "en" and not f.endswith("s"):
                out += [f.lower() + "s", f.lower() + "es"]
    return list(dict.fromkeys(out))


def concept_verses(forms: list, index: dict) -> set:
    """Versets contenant au moins une des formes (une forme de plusieurs mots : tous ses mots)."""
    verses = set()
    for f in forms:
        toks = tokens_target(f)
        if not toks:
            continue
        s = set(index.get(toks[0], set()))
        for t in toks[1:]:
            s &= index.get(t, set())
        verses |= s
    return verses


def strip_accents(s: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFD", s.lower()) if not unicodedata.combining(c))


# --- Dictionnaire existant -------------------------------------------------------------------
def dictionary_index(own_lot: str):
    """(formes gun déjà couvertes, sens français déjà présents), sans les entrées du lot en cours."""
    bases, glosses = defaultdict(list), set()
    for p in ENTRIES.glob("*.yaml"):
        d = yaml.safe_load(p.read_text(encoding="utf-8")) or {}
        if own_lot in (d.get("tags") or []):
            continue
        forms = {d.get("headword", "")} | {a.get("form", "") for a in d.get("attested_forms") or []}
        for f in forms:
            if f:
                bases[base_form(str(f).lower())].append(d.get("id"))
        for s in d.get("senses") or []:
            for seg in re.split(r"[;,()«»:]", str(s.get("definition_fr", ""))):
                seg = strip_accents(seg.strip())
                if seg:
                    glosses.add(seg)
    return bases, glosses


def gloss_known(lemma: str, glosses: set) -> bool:
    lem = strip_accents(re.sub(r"\(.*?\)", "", lemma).strip())
    return any(g == lem or g.startswith(lem + " ") for g in glosses)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--lot", default="vie-courante-lot-04")
    ap.add_argument("--bible-dir", type=Path, default=ROOT.parent / "bible" / "data")
    ap.add_argument("--force", action="store_true", help="Écraser un brouillon existant")
    args = ap.parse_args()

    out_yaml = PROPOSALS / f"{args.lot}.yaml"
    if out_yaml.exists() and not args.force:
        print(f"[ARRÊT] {out_yaml.relative_to(ROOT)} existe déjà. Utilisez --force pour l'écraser.")
        sys.exit(1)

    # --- Corpus aligné --------------------------------------------------------------------------
    gun = load_version(args.bible_dir / "BWL23")
    fr, en = load_version(args.bible_dir / "LSG"), load_version(args.bible_dir / "KJV")
    refs_fr, _ = aligned_refs(gun, fr)
    refs_en, _ = aligned_refs(gun, en)
    g_sets = {r: set(tokens_gun(v["text"])) for r, v in gun.items()}
    f_idx, e_idx = defaultdict(set), defaultdict(set)
    gf, ge = defaultdict(set), defaultdict(set)
    for r in refs_fr:
        for t in set(tokens_target(fr[r]["text"])):
            f_idx[t].add(r)
        for g in g_sets[r]:
            gf[g].add(r)
    for r in refs_en:
        for t in set(tokens_target(en[r]["text"])):
            e_idx[t].add(r)
        for g in g_sets[r]:
            ge[g].add(r)

    bases, glosses = dictionary_index(args.lot)

    # --- Recherche --------------------------------------------------------------------------------
    results, coverage = [], defaultdict(Counter)
    titles = {}
    for path in sorted(LISTS.glob("*.yaml")):
        name, title, items = parse_list(path)
        titles[name] = title
        for it in items:
            noun = it["pos"] in ("nom", "nom_propre")
            c_fr = concept_verses(search_forms(it["fr_forms"], noun, "fr"), f_idx)
            c_en = concept_verses(search_forms(it["en_forms"], noun, "en"), e_idx)
            cands = Counter()
            for r in c_fr:
                cands.update(g_sets[r])
            for r in c_en:
                cands.update(g_sets[r])
            scored = []
            for g in cands:
                if len(gf[g] | ge[g]) < 3:
                    continue
                d_fr = 2 * len(gf[g] & c_fr) / (len(gf[g]) + len(c_fr)) if c_fr else None
                d_en = 2 * len(ge[g] & c_en) / (len(ge[g]) + len(c_en)) if c_en else None
                vals = [v for v in (d_fr, d_en) if v is not None]
                scored.append((g, sum(vals) / len(vals), d_fr, d_en))
            scored.sort(key=lambda x: (-x[1], x[0]))
            best = scored[0] if scored else None

            if gloss_known(it["fr"], glosses):
                status = "deja_couvert"
            elif max(len(c_fr), len(c_en)) < 3 or not best:
                status = "a_collecter"
                it["raison"] = "absent de la Bible de 1923"
            elif best[1] >= FOUND:
                status = "trouve"
            elif best[1] >= UNSURE:
                status = "incertain"
            else:
                status = "a_collecter"
                it["raison"] = f"alignement trop faible (meilleur : {best[0]} {best[1]:.2f})"
            if status in ("trouve", "incertain") and base_form(best[0]) in bases:
                status = "deja_couvert"   # le mot gun est déjà au dictionnaire (peut-être avec un autre sens)
                it["note_couvert"] = f"forme {best[0]} déjà présente : {', '.join(bases[base_form(best[0])][:3])}"
            it.update({"status": status, "best": best, "top": scored[:3], "n_fr": len(c_fr), "n_en": len(c_en)})
            coverage[name][status] += 1
            results.append(it)

    # --- Propositions (regroupées quand deux mots de liste mènent au même mot gun) ----------------
    props = {}
    for it in results:
        if it["status"] not in ("trouve", "incertain"):
            continue
        g, score, d_fr, d_en = it["best"]
        hw = normalize_form(g)
        variants = [c[0] for c in it["top"] if base_form(c[0]) == base_form(g) and c[1] >= 0.7 * score]
        q = [f"Trouvé par GunbleFinder (liste « {titles[it['liste']]} ») : score {score:.2f} "
             f"(français {d_fr if d_fr is None else round(d_fr, 2)}, anglais {d_en if d_en is None else round(d_en, 2)})."]
        if it["status"] == "incertain":
            q.append("Alignement faible : à vérifier en priorité par un locuteur.")
        if hw in props:
            p = props[hw]
            p["fr"] += f" ; {it['fr']}"
            p["en"] += f"; {it['en']}"
            p["q"].append(q[0])
            p["_from"].append(it["fr"])
            continue
        props[hw] = {"hw": hw, "pos": it["pos"], "fr": it["fr"], "en": it["en"], "bible": variants or [g],
                     "d": it["d"], "c": round(min(0.85, 0.3 + 0.6 * score), 2), "q": q, "_from": [it["fr"]]}

    # --- Relecture (fichier séparé, jamais écrasé) ------------------------------------------------
    review_path = PROPOSALS / f"{args.lot}-relecture.yaml"
    to_collect = {}   # mot de liste -> raison (candidat écarté à la relecture)
    if review_path.exists():
        raw = (yaml.safe_load(review_path.read_text(encoding="utf-8")) or {}).get("relecture", {})
        review = {unicodedata.normalize("NFC", k): v for k, v in raw.items()}
        def target(key):   # une ligne de relecture désigne le mot gun OU le mot français de la liste
            if key in props:
                return key
            return next((h for h, p in props.items() if key in p["_from"]), None)
        unknown = [k for k in review if target(k) is None]
        for k, v in review.items():
            h = target(k)
            if h is None:
                continue
            if v == "drop":           # candidat faux : le(s) mot(s) de liste partent « à collecter »
                for w in props[h]["_from"]:
                    to_collect[w] = f"candidat écarté à la relecture ({props[h]['hw']})"
                del props[h]
                continue
            if v == "collect":        # détacher ce mot d'une proposition fusionnée
                if k in props[h]["_from"]:
                    props[h]["_from"].remove(k)
                to_collect[k] = f"candidat écarté à la relecture ({props[h]['hw']})"
                continue
            for key in ("hw", "pos", "fr", "en", "d", "c", "senses", "status", "reviewers", "note", "et", "origin", "bible"):
                if key in v:
                    props[h][key] = v[key]
            props[h]["q"] += v.get("q", [])
        if unknown:
            print(f"[ATTENTION] Relecture : {len(unknown)} mot(s) introuvable(s) : {' '.join(unknown)}")
        print(f"[INFO] Relecture appliquée ({len(review)} lignes)")

    for it in results:
        if it["fr"] in to_collect and it["status"] in ("trouve", "incertain"):
            coverage[it["liste"]][it["status"]] -= 1
            coverage[it["liste"]]["a_collecter"] += 1
            it["status"], it["raison"] = "a_collecter", to_collect[it["fr"]]

    # --- Écriture -----------------------------------------------------------------------------------
    def flow(d: dict) -> str:
        return "{" + ", ".join(f"{k}: {json.dumps(v, ensure_ascii=False)}" for k, v in d.items()) + "}"

    header = f"""# Lot de propositions — {args.lot} : vocabulaire de base et vie courante
# =============================================================================
# CE FICHIER CONTIENT DES HYPOTHÈSES, PAS DES VÉRITÉS.
# Auteur : Jules TODJINOU (projet Gunble). Brouillon produit par GunbleFinder : pour chaque mot
# des listes data/listes/*.yaml, l'équivalent gun le mieux aligné dans la Bible 1923
# (français ET anglais). Les mots introuvables sont dans data/listes/A_COLLECTER.md.
#
# Génération :
#     python scripts/align_bible.py --lot data/proposals/{args.lot}.yaml
#     python scripts/build_proposed_entries.py data/proposals/{args.lot}.yaml

source: listes+bible-bwl23
author: "Jules TODJINOU"
generator: "GunbleGenerator"
assistant: "Claude Opus 5.5 (assistant pilote)"
finder: "GunbleFinder (scripts/find_gun.py)"
date: "{date.today().isoformat()}"

entries:
"""
    with open(out_yaml, "w", encoding="utf-8", newline="\n") as f:
        f.write(header)
        for p in props.values():
            f.write(f"  - {flow({k: v for k, v in p.items() if not k.startswith('_')})}\n")

    with open(PROPOSALS / f"{args.lot}-candidats.tsv", "w", encoding="utf-8", newline="\n") as f:
        f.write("liste\tfr\ten\tstatut\tversets_fr\tversets_en\tcandidats (score)\tremarque\n")
        for it in results:
            top = " | ".join(f"{g} ({s:.2f})" for g, s, *_ in it["top"])
            f.write(f"{it['liste']}\t{it['fr']}\t{it['en']}\t{STATUS_FR[it['status']]}\t{it['n_fr']}\t{it['n_en']}\t"
                    f"{top}\t{it.get('raison') or it.get('note_couvert', '')}\n")

    LISTS.mkdir(parents=True, exist_ok=True)
    todo = [it for it in results if it["status"] == "a_collecter"]
    with open(LISTS / "a-collecter.tsv", "w", encoding="utf-8", newline="\n") as f:
        f.write("liste\tdomaine\tfr\ten\tcategorie\traison\n")
        for it in todo:
            f.write(f"{it['liste']}\t{it['d']}\t{it['fr']}\t{it['en']}\t{it['pos']}\t{it['raison']}\n")
    by_dom = defaultdict(list)
    for it in todo:
        by_dom[it["d"]].append(it)
    md = ["# 🗣️ Mots à collecter auprès des locuteurs\n",
          f"*Généré par GunbleFinder le {date.today().isoformat()}.* Ces mots des listes de référence n'ont pas "
          "d'équivalent gun fiable dans nos corpus (cantiques, Bible 1923). Ce sont les premières questions à poser "
          "aux locuteurs : « Comment dit-on … en gun ? »\n",
          f"**{len(todo)} mots à collecter.**\n"]
    for dom in sorted(by_dom):
        md.append(f"\n## {dom}\n")
        md.append("| Français | Anglais | Catégorie | Pourquoi |\n|---|---|---|---|")
        for it in by_dom[dom]:
            md.append(f"| {it['fr']} | {it['en']} | {it['pos']} | {it['raison']} |")
    (LISTS / "A_COLLECTER.md").write_text("\n".join(md) + "\n", encoding="utf-8", newline="\n")

    cov = {name: {"titre": titles[name], "total": sum(c.values()), **{STATUS_FR[k]: v for k, v in c.items()}}
           for name, c in coverage.items()}
    (LISTS / "couverture.json").write_text(json.dumps(cov, ensure_ascii=False, indent=2), encoding="utf-8")

    for name, c in coverage.items():
        tot = sum(c.values())
        print(f"[OK] {titles[name]} : {tot} mots — " + ", ".join(f"{STATUS_FR[k]} {v}" for k, v in c.most_common()))
    print(f"     {len(props)} propositions -> {out_yaml.relative_to(ROOT)} ; {len(todo)} mots à collecter -> data/listes/A_COLLECTER.md")


if __name__ == "__main__":
    main()
