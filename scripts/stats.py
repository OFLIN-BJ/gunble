#!/usr/bin/env python3
"""
stats.py — GunbleStats (outil du projet Gunble)
===============================================
Fait le point sur le dictionnaire : volume, statuts, lots, catégories, domaines,
preuves, confiance, couverture des corpus, validations par des locuteurs.

Usage :
    python scripts/stats.py            # écrit STATS.md (lisible) et data/stats.json (machine)

À relancer après chaque génération de lot.
"""

import csv
import json
import sys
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

ROOT = Path(__file__).resolve().parent.parent
ENTRIES = ROOT / "data" / "entries"
PHRASES = ROOT / "data" / "phrases"
DOMAINS = ROOT / "data" / "domains" / "domains.yaml"
HYMNS = ROOT / "data" / "corpus" / "ecc-cantiques" / "formes.tsv"
BIBLE = ROOT / "data" / "corpus" / "bible-bwl23" / "formes.tsv"
LIST_COVERAGE = ROOT / "data" / "listes" / "couverture.json"

STATUS_LABEL = {"proposed": "proposée (à vérifier)", "draft": "brouillon humain", "review": "relue par un locuteur",
                "validated": "validée", "deprecated": "retirée"}
ORIGIN_LABEL = {"generateur": "outils Gunble", "contributeur": "contribution de locuteur", "terrain": "terrain",
                "corpus": "corpus", "publication": "publication"}


def load_all(folder: Path):
    out = []
    for p in sorted(folder.glob("*.yaml")):
        d = yaml.safe_load(p.read_text(encoding="utf-8")) or {}
        d["_file"] = p.name
        out.append(d)
    return out


def corpus_coverage(path: Path, attested: set):
    if not path.exists():
        return None
    total = covered = forms = forms_cov = 0
    with open(path, encoding="utf-8") as f:
        for r in csv.DictReader(f, delimiter="\t"):
            n = int(r["frequence"])
            total += n
            forms += 1
            if r["forme"] in attested:
                covered += n
                forms_cov += 1
    return {"tokens": total, "tokens_couverts": covered, "pct_tokens": round(100 * covered / total, 1) if total else 0,
            "formes": forms, "formes_couvertes": forms_cov}


def pct(a, b):
    return f"{100 * a / b:.0f} %" if b else "—"


def table(rows, headers):
    out = ["| " + " | ".join(headers) + " |", "|" + "|".join("---" for _ in headers) + "|"]
    out += ["| " + " | ".join(str(c) for c in r) + " |" for r in rows]
    return "\n".join(out)


def main():
    entries, phrases = load_all(ENTRIES), load_all(PHRASES)
    domains = {d["id"]: d.get("label_fr", d["id"])
               for d in (yaml.safe_load(DOMAINS.read_text(encoding="utf-8")) or {}).get("domaines", [])}

    n = len(entries)
    status = Counter(e.get("status", "?") for e in entries)
    origin = Counter((e.get("provenance") or {}).get("origin", "saisie manuelle") for e in entries)
    pos = Counter(e.get("pos", "?") for e in entries)
    lots = defaultdict(Counter)
    for e in entries:
        tags = e.get("tags") or []
        lot = next((t for t in tags if "lot" in t or t.startswith("locuteur")), "saisie manuelle")
        lots[lot][e.get("status", "?")] += 1
    dom = Counter()
    senses = 0
    for e in entries:
        for s in e.get("senses") or []:
            senses += 1
            dom[s.get("domain", "?")] += 1

    verdicts = Counter()
    for e in entries:
        for ev in (e.get("provenance") or {}).get("evidence") or []:
            verdicts[ev.get("verdict", "?")] += 1

    conf = Counter()
    for e in entries:
        c = (e.get("provenance") or {}).get("confidence")
        if c is None:
            conf["non renseignée"] += 1
        elif c >= 0.8:
            conf["élevée (≥ 0,8)"] += 1
        elif c >= 0.6:
            conf["moyenne (0,6 – 0,8)"] += 1
        else:
            conf["faible (< 0,6)"] += 1

    src = Counter()
    att_h, att_b = set(), set()
    for e in entries:
        s = {a.get("source") for a in e.get("attested_forms") or []}
        for a in e.get("attested_forms") or []:
            {"ecc-cantiques": att_h, "bible-bwl23": att_b}.get(a.get("source"), set()).add(a.get("form"))
        if "ecc-cantiques" in s and "bible-bwl23" in s:
            src["cantiques + Bible"] += 1
        elif "ecc-cantiques" in s:
            src["cantiques seulement"] += 1
        elif "bible-bwl23" in s:
            src["Bible seulement"] += 1
        elif "wiktionnaire-gun" in s or "wikipedia-gun" in s:
            src["Wiktionnaire ou Wikipédia"] += 1
        else:
            src["aucun corpus (saisie manuelle)"] += 1

    ex_total = ex_hymn = ex_bible = ex_trad = 0
    no_example = 0
    for e in entries:
        has = False
        for s in e.get("senses") or []:
            for x in s.get("examples") or []:
                has = True
                ex_total += 1
                ref = str(x.get("ref", ""))
                ex_hymn += ref.startswith("ecc-cantiques")
                ex_bible += ref.startswith("bible-bwl23")
                ex_trad += "fr" in x
        no_example += not has

    questions = sum(len((e.get("provenance") or {}).get("open_questions") or []) for e in entries)
    reviewed = [e for e in entries if e.get("status") in ("review", "validated")]
    reviewers = Counter(r for e in entries for r in (e.get("metadata") or {}).get("reviewers") or [])
    contributors = Counter((e.get("metadata") or {}).get("contributor", "?") for e in entries)

    lists = json.loads(LIST_COVERAGE.read_text(encoding="utf-8")) if LIST_COVERAGE.exists() else {}
    cov_h = corpus_coverage(HYMNS, att_h)
    cov_b = corpus_coverage(BIBLE, att_b)

    stats = {
        "date": date.today().isoformat(),
        "entrees": n, "sens": senses, "phrases_expressions": len(phrases),
        "statuts": dict(status), "origines": dict(origin), "categories": dict(pos),
        "lots": {k: dict(v) for k, v in lots.items()}, "domaines": dict(dom),
        "preuves_par_sens": dict(verdicts), "confiance": dict(conf), "sources": dict(src),
        "exemples": {"total": ex_total, "cantiques": ex_hymn, "bible": ex_bible, "avec_traduction": ex_trad,
                     "entrees_sans_exemple": no_example},
        "questions_ouvertes": questions,
        "relues_par_locuteur": [{"id": e.get("id"), "headword": e.get("headword"),
                                 "par": (e.get("metadata") or {}).get("reviewers", [])} for e in reviewed],
        "relecteurs": dict(reviewers), "contributeurs": dict(contributors),
        "couverture_cantiques": cov_h, "couverture_bible": cov_b,
        "domaines_vides": [d for d in domains if dom.get(d, 0) == 0],
        "listes_de_reference": lists,
    }
    (ROOT / "data" / "stats.json").write_text(json.dumps(stats, ensure_ascii=False, indent=2), encoding="utf-8")

    # --- STATS.md ------------------------------------------------------------------------------
    L = []
    L.append(f"# 📊 Gunble — où en est le dictionnaire ?\n")
    L.append(f"*Généré par GunbleStats le {stats['date']} — `python scripts/stats.py` pour mettre à jour.*\n")
    L.append("## En bref\n")
    L.append(table([
        ["Entrées (mots, noms propres)", n],
        ["Sens", senses],
        ["Expressions et phrases", len(phrases)],
        ["Relues par un locuteur", f"{len(reviewed)} ({pct(len(reviewed), n)})"],
        ["Encore à vérifier (`proposed`)", f"{status.get('proposed', 0)} ({pct(status.get('proposed', 0), n)})"],
        ["Exemples", f"{ex_total} (cantiques {ex_hymn}, Bible {ex_bible}, dont {ex_trad} traduits)"],
        ["Questions ouvertes pour les locuteurs", questions],
        ["Couverture des cantiques", f"{cov_h['pct_tokens']} % des mots" if cov_h else "—"],
        ["Couverture de la Bible 1923", f"{cov_b['pct_tokens']} % des mots" if cov_b else "—"],
    ], ["Indicateur", "Valeur"]))

    if lists:
        L.append("\n## Listes de référence\n")
        L.append("Pour chaque mot des listes `data/listes/` (GunbleFinder) : déjà dans le dictionnaire, proposé "
                 "à partir de la Bible, ou à collecter auprès des locuteurs.\n")
        rows = []
        for name, c in lists.items():
            tot = c.get("total", 0)
            have = c.get("déjà couvert", 0) + c.get("trouvé", 0) + c.get("incertain", 0)
            rows.append([c.get("titre", name), tot, c.get("déjà couvert", 0), c.get("trouvé", 0) + c.get("incertain", 0),
                         c.get("à collecter", 0), pct(have, tot)])
        L.append(table(rows, ["Liste", "Mots", "Déjà couverts", "Proposés", "À collecter", "Avec une entrée"]))
        L.append("\n➡️ Les mots à collecter sont dans [data/listes/A_COLLECTER.md](data/listes/A_COLLECTER.md).\n")

    L.append("\n## Statut de validation\n")
    L.append(table([[STATUS_LABEL.get(k, k), v, pct(v, n)] for k, v in status.most_common()],
                   ["Statut", "Entrées", "Part"]))

    L.append("\n## Par lot\n")
    L.append(table([[lot, sum(c.values()), ", ".join(f"{STATUS_LABEL.get(s, s)} {k}" for s, k in c.most_common())]
                    for lot, c in sorted(lots.items(), key=lambda kv: -sum(kv[1].values()))],
                   ["Lot", "Entrées", "Statuts"]))

    L.append("\n## Origine\n")
    L.append(table([[ORIGIN_LABEL.get(k, k), v] for k, v in origin.most_common()], ["Origine", "Entrées"]))

    L.append("\n## Catégories grammaticales\n")
    L.append(table([[k, v] for k, v in pos.most_common()], ["Catégorie", "Entrées"]))

    L.append("\n## Domaines (par sens)\n")
    L.append(table([[domains.get(k, k), k, v] for k, v in dom.most_common()], ["Domaine", "Code", "Sens"]))
    if stats["domaines_vides"]:
        L.append("\n**Domaines encore vides :** " + ", ".join(domains[d] for d in stats["domaines_vides"]) + "\n")

    L.append("\n## Preuves et confiance\n")
    L.append("Preuves bibliques, par sens (`confirme` = le sens proposé figure parmi les meilleurs alignements) :\n")
    L.append(table([[k, v] for k, v in verdicts.most_common()], ["Verdict", "Sens"]))
    L.append("\nConfiance déclarée :\n")
    L.append(table([[k, v, pct(v, n)] for k, v in conf.most_common()], ["Confiance", "Entrées", "Part"]))

    L.append("\n## Sources\n")
    L.append(table([[k, v] for k, v in src.most_common()], ["Attestée dans", "Entrées"]))
    if cov_h:
        L.append(f"\n- **Cantiques :** {cov_h['formes_couvertes']} formes sur {cov_h['formes']} rattachées à une entrée, "
                 f"soit {cov_h['pct_tokens']} % des {cov_h['tokens']} mots du corpus.")
    if cov_b:
        L.append(f"- **Bible 1923 :** {cov_b['formes_couvertes']} formes sur {cov_b['formes']}, "
                 f"soit {cov_b['pct_tokens']} % des {cov_b['tokens']} mots du corpus.")
    L.append(f"- **Entrées sans aucun exemple :** {no_example}.")

    L.append("\n## Relues par un locuteur\n")
    if reviewed:
        L.append(table([[e.get("headword"), e.get("id"), ", ".join((e.get("metadata") or {}).get("reviewers", [])),
                         " ; ".join(s.get("definition_fr", "") for s in e.get("senses") or [])] for e in reviewed],
                       ["Mot", "ID", "Relu par", "Sens"]))
    else:
        L.append("Aucune pour l'instant.")

    L.append("\n## Contributeurs\n")
    L.append(table([[k, v] for k, v in contributors.most_common()], ["Contributeur", "Entrées"]))
    L.append("")

    (ROOT / "STATS.md").write_text("\n".join(L), encoding="utf-8", newline="\n")
    print(f"[OK] STATS.md et data/stats.json : {n} entrées, {len(phrases)} phrases, "
          f"{len(reviewed)} relues par un locuteur, couverture cantiques {cov_h['pct_tokens'] if cov_h else '—'} %, "
          f"Bible {cov_b['pct_tokens'] if cov_b else '—'} %")


if __name__ == "__main__":
    main()
