#!/usr/bin/env python3
"""
avis.py — GunbleAvis (outil du projet Gunble)
=============================================
Intègre les réponses des locuteurs (page Relecture Gunble) au dictionnaire.

    data/avis/<locuteur>.yaml    réponses, MOT POUR MOT (importées, jamais réécrites à la main)
    data/avis/decisions.yaml     comment chaque correction est intégrée (relu à la main)

GunbleGenerator applique les deux à chaque génération (fonction `appliquer`).

Import des réponses enregistrées par la page (un fichier JSON par réponse) :
    python scripts/avis.py --json DOSSIER --locuteur "Jules TODJINOU"

Règles :
  - « juste »   : statut `review`, locuteur ajouté aux relecteurs ; le sens n'est pas modifié ;
  - « corrige » : appliqué seulement si decisions.yaml dit comment ; sinon signalé ;
  - `remplace: true` : le sens 1 est remplacé (fr, en) ; l'ancien reste en question ouverte ;
  - `attente: true` dans une décision : l'entrée reste `proposed`, la réponse est gardée en note ;
  - si le mot vedette a changé depuis la réponse, celle-ci n'est PAS appliquée.
"""

import argparse
import json
import re
import sys
import unicodedata
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parent.parent
AVIS = ROOT / "data" / "avis"
nfc = lambda s: unicodedata.normalize("NFC", str(s))


def charger():
    """(réponses par id d'entrée, décisions par id d'entrée)."""
    reponses, decisions = {}, {}
    if not AVIS.is_dir():
        return reponses, decisions
    for p in sorted(AVIS.glob("*.yaml")):
        d = yaml.safe_load(p.read_text(encoding="utf-8")) or {}
        if p.stem == "decisions":
            decisions = d.get("decisions") or {}
            continue
        for r in d.get("reponses") or []:
            reponses.setdefault(r["entree"], []).append({**r, "locuteur": d["locuteur"]})
    return reponses, decisions


def _exemples(items, locuteur):
    return [{"goun": nfc(x["goun"]), "fr": x["fr"], "source": f"{locuteur} (locuteur)",
             "translation_status": "reviewed"} for x in items or []]


def appliquer(entry: dict, reponses: dict, decisions: dict, warnings: list) -> None:
    """Modifie `entry` selon les réponses des locuteurs. Sans réponse, ne change rien."""
    dec = decisions.get(entry["id"]) or {}
    fait = False   # la décision d'intégration ne s'applique qu'une fois, même après plusieurs réponses
    for r in reponses.get(entry["id"], []):
        if nfc(r["mot"]) != nfc(entry["headword"]):
            warnings.append(f"{entry['id']} : avis donné pour « {r['mot']} », mot vedette actuel « {entry['headword']} » — non appliqué")
            continue
        who, jour = r["locuteur"], str(r["date"])[:10]
        meta, prov = entry.setdefault("metadata", {}), entry.setdefault("provenance", {"origin": "generateur"})
        notes = [meta["notes"]] if meta.get("notes") else []
        if r["verdict"] == "juste":
            notes.append(f"Sens confirmé par {who} (locuteur) le {jour}.")
        else:
            txt = " | ".join(f"{k} : {r[k]}" for k in ("sens", "exemple", "note") if r.get(k))
            notes.append(f"Réponse de {who} (locuteur) le {jour} [{r['verdict']}] {txt}")
            if not dec:
                warnings.append(f"{entry['id']} : correction sans décision d'intégration (data/avis/decisions.yaml)")
        meta["notes"] = " ".join(notes)
        meta["updated_at"] = max(jour, str(meta.get("updated_at") or ""))
        if dec.get("attente") or (r["verdict"] != "juste" and not dec):
            if dec.get("attente") and not fait:
                prov.setdefault("open_questions", []).extend(dec.get("q") or [])
                fait = True
            continue
        entry["status"] = "review"
        if who not in meta.setdefault("reviewers", []):
            meta["reviewers"].append(who)
        if fait:
            continue
        fait = True
        s1 = entry["senses"][0]
        if dec.get("resolu_wiktionnaire"):   # désaccord tranché par le locuteur
            prov["open_questions"] = [q for q in prov.get("open_questions", []) if not q.startswith("Le Wiktionnaire donne un autre sens")]
        prov.setdefault("open_questions", []).extend(dec.get("q") or [])
        if dec.get("remplace"):              # l'ancien sens est abandonné : la preuve biblique ne le confirme plus
            for v in prov.get("evidence", []):
                if v["corpus"].startswith("bible") and v["sense"] == 1:
                    v["verdict"] = "a_verifier"
        if dec.get("en"):
            s1["definition_en"] = dec["en"]
            s1.setdefault("translations", {})["en"] = re.split(r" \(| ;|;|,", dec["en"])[0]
        if dec.get("fr"):
            s1["definition_fr"] = dec["fr"]
            s1.setdefault("translations", {})["fr"] = re.split(r" \(| ;|,", dec["fr"])[0]
        if dec.get("ex"):
            s1["examples"] = _exemples(dec["ex"], who) + (s1.get("examples") or [])
        for a in dec.get("ajouts") or []:
            s = {"id": len(entry["senses"]) + 1, "definition_fr": a["fr"], "domain": a.get("d", s1.get("domain"))}
            if a.get("ex"):
                s["examples"] = _exemples(a["ex"], who)
            s["translations"] = {"fr": re.split(r" \(| ;|,", a["fr"])[0]}
            entry["senses"].append(s)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--json", type=Path, required=True, help="Dossier des réponses (un JSON par réponse)")
    ap.add_argument("--locuteur", required=True)
    args = ap.parse_args()
    rows = []
    for f in sorted(args.json.rglob("*.json")):
        d = json.loads(f.read_text(encoding="utf-8"))
        d = d.get("data", d)
        if d.get("verdict") and d.get("entree"):
            rows.append({k: d[k] for k in ("entree", "mot", "verdict", "sens", "exemple", "note", "date") if d.get(k)})
    if not rows:
        sys.exit("[ARRÊT] Aucune réponse trouvée.")
    rows.sort(key=lambda r: r["date"])
    slug = re.sub(r"[^a-z0-9]+", "-", unicodedata.normalize("NFD", args.locuteur).encode("ascii", "ignore").decode().lower()).strip("-")
    AVIS.mkdir(parents=True, exist_ok=True)
    out = AVIS / f"{slug}.yaml"
    flow = lambda o: "  - {" + ", ".join(f"{k}: {json.dumps(v, ensure_ascii=False)}" for k, v in o.items()) + "}\n"
    out.write_text("# Réponses importées de la page Relecture Gunble, mot pour mot. Ne pas modifier :\n"
                   "# les choix d'intégration vont dans decisions.yaml.\n\n"
                   f"locuteur: {json.dumps(args.locuteur, ensure_ascii=False)}\nreponses:\n" + "".join(map(flow, rows)),
                   encoding="utf-8", newline="\n")
    print(f"[OK] {len(rows)} réponses -> {out.relative_to(ROOT).as_posix()}")


if __name__ == "__main__":
    main()
