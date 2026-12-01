#!/usr/bin/env python3
"""
export_page.py — GunbleExport (outil du projet Gunble)
======================================================
Prépare les données de la page de relecture et de collecte (page/relecture.html) :
    page/data.json   entrées à vérifier (mots les plus fréquents d'abord) + mots à collecter

Usage :
    python scripts/export_page.py
"""

import csv
import json
import sys
from pathlib import Path

try:
    import yaml
except ImportError:
    print("[ERREUR] Dépendance manquante. Exécutez : pip install pyyaml")
    sys.exit(1)

ROOT = Path(__file__).resolve().parent.parent
GENERIC_Q = "Tons et transcription phonétique à établir par des locuteurs."


def main():
    entries = []
    for p in sorted((ROOT / "data" / "entries").glob("*.yaml")):
        d = yaml.safe_load(p.read_text(encoding="utf-8")) or {}
        prov = d.get("provenance") or {}
        ev = {e.get("sense"): e for e in prov.get("evidence") or []}
        senses = []
        for s in d.get("senses") or []:
            exs = []
            for x in (s.get("examples") or [])[:2]:
                ex = {"g": x.get("goun", ""), "ref": x.get("ref", "")}
                if x.get("fr"):
                    ex["fr"] = x["fr"]
                exs.append(ex)
            e = ev.get(s.get("id"), {})
            senses.append({"fr": s.get("definition_fr", ""), "en": s.get("definition_en", ""),
                           "ex": exs, "proof": (e.get("candidates_fr") or [])[:2], "verdict": e.get("verdict")})
        tags = d.get("tags") or []
        lot = next((t for t in tags if "lot" in t or t.startswith("locuteur")), "saisie manuelle")
        freq = sum(int(a.get("count", 0)) for a in d.get("attested_forms") or [])
        entries.append({
            "id": d.get("id"), "hw": d.get("headword"), "pos": d.get("pos"), "lot": lot,
            "status": d.get("status"), "c": prov.get("confidence"), "freq": freq,
            "dom": (d.get("senses") or [{}])[0].get("domain", ""),
            "senses": senses,
            "q": [q for q in prov.get("open_questions") or [] if q != GENERIC_Q][:2],
            "by": (d.get("metadata") or {}).get("reviewers", []),
        })
    entries.sort(key=lambda e: (-e["freq"], e["hw"] or ""))

    collect = []
    tsv = ROOT / "data" / "listes" / "a-collecter.tsv"
    if tsv.exists():
        with open(tsv, encoding="utf-8") as f:
            for r in csv.DictReader(f, delimiter="\t"):
                collect.append({"fr": r["fr"], "en": r["en"], "pos": r["categorie"], "dom": r["domaine"],
                                "why": r["raison"], "list": r["liste"]})

    out = ROOT / "page"
    out.mkdir(exist_ok=True)
    (out / "data.json").write_text(json.dumps({"entries": entries, "collect": collect}, ensure_ascii=False,
                                              separators=(",", ":")), encoding="utf-8")
    size = (out / "data.json").stat().st_size
    print(f"[OK] page/data.json : {len(entries)} entrées, {len(collect)} mots à collecter ({size // 1024} Ko)")


if __name__ == "__main__":
    main()
