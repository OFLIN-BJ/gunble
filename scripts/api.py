#!/usr/bin/env python3
"""
api.py — GunbleAPI (outil du projet Gunble)
===========================================
Produit l'API publique du dictionnaire : de simples fichiers JSON, servis par un CDN, sans serveur.

    dist/v1/meta.json            version des données, compteurs, empreintes (à lire en premier)
    dist/v1/dictionnaire.json    entrées et expressions
    dist/v1/a-collecter.json     mots français dont le gun manque
    dist/v1/a-expliquer.json     mots gun dont le sens manque

Exemple : https://cdn.jsdelivr.net/gh/jules-mahounou/gunble@main/dist/v1/meta.json

Les extraits de la Bible gun 1923 sont EXCLUS (droits réservés). La suite v1 ne change pas de forme :
on peut ajouter des champs, jamais en retirer ni changer leur sens.

Usage :
    python scripts/export_page.py && python scripts/api.py
"""

import hashlib
import json
import sys
from datetime import date
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "dist" / "v1"
LOADER = getattr(yaml, "CSafeLoader", yaml.SafeLoader)
SOURCES = {"ecc-cantiques": "cantiques", "bible-bwl23": "bible-1923", "wiktionnaire-gun": "wiktionnaire", "wikipedia-gun": "wikipedia"}


def libre(x: dict) -> bool:
    """Un exemple est publiable s'il ne vient pas de la Bible gun."""
    return not str(x.get("ref", "")).startswith("bible-") and "Bible gun" not in str(x.get("source", ""))


def exemple(x: dict) -> dict:
    return {k: v for k, v in {"gun": x.get("goun"), "fr": x.get("fr"), "source": x.get("source"), "ref": x.get("ref")}.items() if v}


def charger(dossier: str):
    for p in sorted((ROOT / "data" / dossier).glob("*.yaml")):
        yield yaml.load(p.read_text(encoding="utf-8"), LOADER) or {}


def main():
    entrees = []
    for d in charger("entries"):
        prov = d.get("provenance") or {}
        sens = []
        for s in d.get("senses") or []:
            o = {"fr": s.get("definition_fr", "")}
            if s.get("definition_en"):
                o["en"] = s["definition_en"]
            if s.get("domain"):
                o["domaine"] = s["domain"]
            ex = [exemple(x) for x in s.get("examples") or [] if libre(x)][:3]
            if ex:
                o["exemples"] = ex
            sens.append(o)
        att = d.get("attested_forms") or []
        o = {"id": d["id"], "mot": d["headword"], "categorie": d.get("pos"), "statut": d.get("status"), "sens": sens,
             "frequence": sum(int(a.get("count", 0)) for a in att),
             "sources": sorted({SOURCES.get(a.get("source"), a.get("source")) for a in att})}
        formes = sorted({a["form"] for a in att} - {d["headword"]})
        if formes:
            o["variantes"] = formes
        if d.get("phonetic"):
            o["prononciation"] = d["phonetic"]
        relu = (d.get("metadata") or {}).get("reviewers")
        if relu:
            o["relu_par"] = relu
        if any(e.get("corpus") == "wiktionnaire-gun" and e.get("verdict") == "confirme" for e in prov.get("evidence") or []):
            o["confirme_par"] = ["wiktionnaire"]
        entrees.append(o)

    expressions = []
    for d in charger("phrases"):
        o = {"id": d["id"], "gun": d.get("goun_normalized") or d["goun"], "fr": d.get("fr", ""), "statut": d.get("status")}
        if d.get("en"):
            o["en"] = d["en"]
        if d.get("segmentation"):
            o["mot_a_mot"] = [[x["form"], x.get("gloss_fr", "")] for x in d["segmentation"]]
        ex = [exemple(x) for x in d.get("examples") or [] if libre(x)][:2]
        if ex:
            o["exemples"] = ex
        expressions.append(o)

    page = json.loads((ROOT / "page" / "data.json").read_text(encoding="utf-8"))
    collecter = [{"fr": c["fr"], "en": c["en"], "categorie": c["pos"], "domaine": c["dom"]} for c in page["collect"]]
    expliquer = [{"mot": x["m"], "articles": x["n"],
                  "exemples": [{"gun": e["g"], "source": "Wikipédia en gun (CC BY-SA 4.0)", "ref": f"guwwiki:{e['page']}"} for e in x["ex"]]}
                 for x in page["explain"]]

    OUT.mkdir(parents=True, exist_ok=True)
    fichiers, empreinte = {}, hashlib.sha256()
    for nom, contenu in (("dictionnaire.json", {"entrees": entrees, "expressions": expressions}),
                         ("a-collecter.json", collecter), ("a-expliquer.json", expliquer)):
        b = json.dumps(contenu, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
        if b"bible-bwl23:" in b or "Bible gun 1923 (extrait)".encode() in b:
            sys.exit(f"[ARRÊT] {nom} contient un extrait de la Bible gun.")
        (OUT / nom).write_bytes(b)
        h = hashlib.sha256(b).hexdigest()
        fichiers[nom] = {"octets": len(b), "sha256": h}
        empreinte.update(h.encode())
    version = empreinte.hexdigest()[:12]
    meta_path = OUT / "meta.json"
    ancien = json.loads(meta_path.read_text(encoding="utf-8")) if meta_path.exists() else {}
    meta = {"api": 1, "version": version,
            "date": ancien.get("date") if ancien.get("version") == version else date.today().isoformat(),
            "entrees": len(entrees), "relues": sum(e["statut"] in ("review", "validated") for e in entrees),
            "expressions": len(expressions), "a_collecter": len(collecter), "a_expliquer": len(expliquer),
            "licence": "CC BY-SA 4.0", "attribution": "Gunble, Jules TODJINOU et contributeurs ; ECC-Cantiques, Wiktionnaire, Wikipédia en gun",
            "projet": "https://github.com/jules-mahounou/gunble", "fichiers": fichiers}
    meta_path.write_text(json.dumps(meta, ensure_ascii=False, indent=2) + "\n", encoding="utf-8", newline="\n")
    print(f"[OK] dist/v1 version {version} : {len(entrees)} entrées ({sum(any('exemples' in s for s in e['sens']) for e in entrees)} avec exemple), "
          f"{len(expressions)} expressions, {sum(f['octets'] for f in fichiers.values()) // 1024} Ko")


if __name__ == "__main__":
    main()
