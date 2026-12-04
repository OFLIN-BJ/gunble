#!/usr/bin/env python3
"""
api.py — GunbleAPI (outil du projet Gunble)
===========================================
Produit l'API publique du dictionnaire : de simples fichiers JSON, servis par un CDN, sans serveur.

    dist/v1/meta.json            version des données, compteurs, empreintes (à lire en premier)
    dist/v1/dictionnaire.json    entrées et expressions
    dist/v1/a-collecter.json     mots français dont le gun manque
    dist/v1/a-expliquer.json     mots gun dont le sens manque
    dist/v1/formes.json          mots de la Bible gun et des cantiques sans définition (formes et fréquences)

Exemple : https://cdn.jsdelivr.net/gh/OFLIN-BJ/gunble@main/dist/v1/meta.json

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
SOURCES = {"ecc-cantiques": "cantiques", "bible-bwl23": "bible-1923", "wiktionnaire-gun": "wiktionnaire", "wikipedia-gun": "wikipedia",
           "bible-sim": "bible"}


def libre(x: dict) -> bool:
    """Un exemple est publiable s'il ne vient pas de la Bible gun."""
    return not str(x.get("ref", "")).startswith("bible-") and "Bible gun" not in str(x.get("source", ""))


def exemple(x: dict) -> dict:
    return {k: v for k, v in {"gun": x.get("goun"), "fr": x.get("fr"), "source": x.get("source"), "ref": x.get("ref")}.items() if v}


def charger(dossier: str):
    for p in sorted((ROOT / "data" / dossier).glob("*.yaml")):   # dossier : « entries », « langues/bba/entries »…
        yield yaml.load(p.read_text(encoding="utf-8"), LOADER) or {}


PROMOUVOIR, EXEMPLE = 3, 2     # J'aime qu'il faut à une autre définition pour passer devant, à un exemple pour entrer


def appliquer_communaute(entrees: list, f: Path = ROOT / "data" / "communaute" / "etat.json") -> dict:
    """Décisions de la communauté OFLIN (data/communaute/etat.json, écrit chaque nuit par oflin.py).

    - un mot validé par les locuteurs passe `validated` ; un mot relu par un relecteur passe `review` ;
    - un mot contesté garde son statut et porte `discute: true` ;
    - les mots nouveaux proposés ou validés entrent dans le dictionnaire (`origine: oflin`) ;
    - « Revoir » : une autre définition proposée depuis la fiche prend la place de l'actuelle quand elle est plus aimée
      qu'elle (PROMOUVOIR J'aime au moins) ; l'ancienne reste affichée (`revu.avant`). Un exemple proposé entre dans la
      fiche à partir de EXEMPLE J'aime. Toutes les propositions restent visibles, datées, avec leurs J'aime ;
    - le bloc `communaute` donne à l'application l'état de chaque vote : mots en attente à faire vérifier,
      et de quoi dire à chacun où en sont ses réponses.
    """
    if not f.exists():
        return {"mots": {}, "nouveaux": []}
    c = json.loads(f.read_text(encoding="utf-8"))
    for o in entrees:
        v = c["mots"].get(o["id"])
        if not v:
            continue
        if v["etat"] == "valide" and o["statut"] == "proposed":
            o["statut"] = "validated"
        elif v["etat"] == "relu":
            o["statut"] = "review"
            o["relu_par"] = sorted(set(o.get("relu_par") or []) | set(v.get("relu_par") or []))
        elif v["etat"] == "discute":
            o["discute"] = True
    props = c.get("propositions") or {}
    for o in entrees:
        liste = props.get(o["id"])
        if not liste or not o.get("sens"):
            continue
        actuel = (c["mots"].get(o["id"]) or {}).get("aime", 0)
        s = o["sens"][0]
        meilleure = next((p for p in liste if p.get("sens")), None)
        if meilleure and meilleure["aime"] >= PROMOUVOIR and meilleure["aime"] > actuel and meilleure["sens"] != s.get("fr"):
            o["revu"] = {"avant": s.get("fr", ""), "date": meilleure["date"], "aime": meilleure["aime"],
                         **({"par": meilleure["par"]} if meilleure.get("par") else {})}
            s["fr"] = meilleure["sens"]
            s.pop("en", None)        # le sens anglais était celui de l'ancienne définition
        for p in liste:
            if p.get("exemple") and p["aime"] >= EXEMPLE and all(x.get("gun") != p["exemple"] for x in s.get("exemples", [])):
                s.setdefault("exemples", []).append(
                    {"gun": p["exemple"], **({"fr": p["traduction"]} if p.get("traduction") else {}),
                     "source": f"proposé par {p.get('par') or 'un locuteur'}, {p['date']}"})
    statut = {"propose": "proposed", "valide": "validated", "relu": "review"}
    for n in c["nouveaux"]:
        if n["etat"] not in statut:
            continue
        s = {"fr": n["fr"]}
        if n.get("exemple"):
            s["exemples"] = [{"gun": n["exemple"], "source": "OFLIN (locuteurs)"}]
        o = {"id": n["id"], "mot": n["gun"], "categorie": None, "statut": statut[n["etat"]], "sens": [s], "frequence": 0,
             "sources": ["oflin"], "origine": "oflin"}
        if n.get("relu_par"):
            o["relu_par"] = n["relu_par"]
        entrees.append(o)
    return {"date": c.get("date"), "regles": c["regles"], "contributeurs": c["contributeurs"],
            "mots": {k: [v["etat"], v["pour"], v["contre"], v.get("aime", 0)] for k, v in c["mots"].items()},
            "nouveaux": [{k: n[k] for k in ("cle", "id", "gun", "fr", "exemple", "etat", "pour", "contre", "date", "par") if k in n}
                         for n in c["nouveaux"]],
            "propositions": props}


def formes_sans_definition(entrees: list) -> dict:
    """Tous les mots relevés dans la Bible gun 1923 et les cantiques ECC qui ne sont pas encore dans le dictionnaire.

    Sans définition : on peut les chercher, les trouver, et proposer un sens. Seules les formes et leurs fréquences sont
    publiées, jamais le texte. Les tons ne comptent pas pour reconnaître un mot (même clé que l'application).
    """
    from oflin import cle_gun
    couverts = {cle_gun(f) for e in entrees for f in [e["mot"], *e.get("variantes", [])]}
    noms = {cle_gun(r["forme_gun"]) for r in tsv("bible-bwl23/noms-propres.tsv")}
    groupes = {}
    for fichier, colonne, i in (("bible-bwl23/formes.tsv", "forme_base", 1), ("ecc-cantiques/formes.tsv", "forme_normalisee", 2)):
        for r in tsv(fichier):
            k = cle_gun(r[colonne])
            if not k or k in couverts:
                continue
            g = groupes.setdefault(k, [{}, 0, 0])
            g[0][r[colonne]] = g[0].get(r[colonne], 0) + int(r["frequence"])
            g[i] += int(r["frequence"])
    liste = []
    for k, (graphies, bible, cantiques) in groupes.items():
        mot = max(graphies.items(), key=lambda x: (x[1], x[0]))[0]   # la graphie la plus fréquente
        liste.append([mot, bible, cantiques, 1] if k in noms else [mot, bible, cantiques])
    liste.sort(key=lambda x: (-(x[1] + x[2]), x[0]))
    return {"sources": {"bible": "Biblu Wiwe Lọ 1923 : formes et fréquences seulement", "cantiques": "Cantiques ECC"},
            "colonnes": ["mot", "bible", "cantiques", "nom_propre"], "formes": liste}


def tsv(chemin: str):
    import csv
    with open(ROOT / "data" / "corpus" / chemin, encoding="utf-8", newline="") as f:
        yield from csv.DictReader(f, delimiter="\t")


def entree(d: dict) -> dict:
    """Une entrée YAML (data/entries/ ou data/langues/<code>/entries/) telle que l'application la lit."""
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
    if any(str(e.get("corpus", "")).startswith("wiktionnaire") and e.get("verdict") == "confirme" for e in prov.get("evidence") or []):
        o["confirme_par"] = ["wiktionnaire"]
    return o


def main():
    entrees = [entree(d) for d in charger("entries")]
    communaute = appliquer_communaute(entrees)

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
    for nom, contenu in (("dictionnaire.json", {"entrees": entrees, "expressions": expressions, "communaute": communaute}),
                         ("a-collecter.json", collecter), ("a-expliquer.json", expliquer),
                         ("formes.json", formes_sans_definition(entrees))):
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
            "formes_sans_definition": len(json.loads((OUT / "formes.json").read_bytes())["formes"]),
            "licence": "CC BY-SA 4.0", "attribution": "Gunble, Jules TODJINOU et contributeurs ; ECC-Cantiques, Wiktionnaire, Wikipédia en gun",
            "projet": "https://github.com/OFLIN-BJ/gunble", "fichiers": fichiers}
    meta_path.write_text(json.dumps(meta, ensure_ascii=False, indent=2) + "\n", encoding="utf-8", newline="\n")
    print(f"[OK] dist/v1 version {version} : {len(entrees)} entrées ({sum(any('exemples' in s for s in e['sens']) for e in entrees)} avec exemple), "
          f"{len(expressions)} expressions, {sum(f['octets'] for f in fichiers.values()) // 1024} Ko")


# --- autres langues (bariba, ditammari…) : data/langues/<code>/ -> dist/v1/<code>/ -------------------------------------

def regles(code: str) -> list:
    """Lettres confondues dans la recherche de cette langue, comme dans l'application (dist/v1/app.json)."""
    for l in json.loads((OUT / "app.json").read_text(encoding="utf-8")).get("langues", []):
        if l.get("code") == code and l.get("recherche"):
            return [tuple(x) for x in l["recherche"]]
    return [("ɛ", "e"), ("ɔ", "o"), ("ŋ", "n"), ("'", ""), ("’", "")]


def cle_langue(s: str, r: list) -> str:
    import unicodedata
    s = "".join(c for c in unicodedata.normalize("NFD", s.lower()) if unicodedata.category(c) != "Mn")
    for a, b in r:
        s = s.replace(a, b)
    return s.strip()


def publier_langue(code: str):
    """Dictionnaire d'une autre langue : entrées YAML (data/langues/<code>/entries/, écrites par GunbleLangue et relues),
    décisions de la communauté (data/communaute/<code>/etat.json), mots de la Bible encore sans définition.
    Mêmes fichiers que le gun : l'application les reçoit quand on choisit la langue."""
    import csv
    src, out = ROOT / "data" / "langues" / code, OUT / code
    r = regles(code)
    entrees = []
    for d in charger(f"langues/{code}/entries"):                         # même format que le gun
        if d.get("status") == "a_definir":
            if not any((s.get("definition_fr") or "").strip() for s in d.get("senses") or []):
                continue                      # fiche encore vide : le mot reste dans formes.json (« sans définition »)
            d = {**d, "status": "proposed"}  # remplie par un contributeur : proposée, à relire
        entrees.append(entree(d))
    communaute = appliquer_communaute(entrees, ROOT / "data" / "communaute" / code / "etat.json")
    couverts = {cle_langue(e["mot"], r) for e in entrees}
    with open(src / "formes.tsv", encoding="utf-8", newline="") as f:
        lignes = list(csv.DictReader(f, delimiter="\t"))
    groupes = {}
    for l in lignes:
        k = cle_langue(l["forme"], r)
        if k and k not in couverts:
            g = groupes.setdefault(k, [l["forme"], 0, l["nom_propre"] == "1"])
            g[1] += int(l["frequence"])
    formes = sorted(([m, n, 0, 1] if np else [m, n, 0] for m, n, np in groupes.values()), key=lambda x: (-x[1], x[0]))
    fr_couverts = {s["fr"].lower() for e in entrees for s in e["sens"]}
    page = json.loads((ROOT / "page" / "data.json").read_text(encoding="utf-8"))
    collecter = [{"fr": c["fr"], "en": c["en"], "categorie": c["pos"], "domaine": c["dom"]} for c in page["collect"]
                 if c["fr"].lower() not in fr_couverts]
    # mots fréquents sans définition : sans exemple (le texte de la Bible n'est pas publié)
    expliquer = [{"mot": x[0], "articles": 0, "exemples": []} for x in formes if len(x) == 3][:300]
    meta_src = json.loads((src / "meta.json").read_text(encoding="utf-8"))
    out.mkdir(parents=True, exist_ok=True)
    fichiers, empreinte = {}, hashlib.sha256()
    for nom, contenu in (("dictionnaire.json", {"entrees": entrees, "expressions": [], "communaute": communaute}),
                         ("a-collecter.json", collecter), ("a-expliquer.json", expliquer),
                         ("formes.json", {"sources": {"bible": f"Bible {meta_src.get('nom') or code} ({meta_src.get('editeur', 'la SIM')}) : formes et fréquences seulement"},
                                          "colonnes": ["mot", "bible", "cantiques", "nom_propre"], "formes": formes})):
        b = json.dumps(contenu, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
        (out / nom).write_bytes(b)
        h = hashlib.sha256(b).hexdigest()
        fichiers[nom] = {"octets": len(b), "sha256": h}
        empreinte.update(h.encode())
    version = empreinte.hexdigest()[:12]
    meta_path = out / "meta.json"
    ancien = json.loads(meta_path.read_text(encoding="utf-8")) if meta_path.exists() else {}
    meta = {"api": 1, "langue": code, "version": version,
            "date": ancien.get("date") if ancien.get("version") == version else date.today().isoformat(),
            "entrees": len(entrees), "relues": sum(e["statut"] in ("review", "validated") for e in entrees), "expressions": 0,
            "a_collecter": len(collecter), "a_expliquer": len(expliquer), "formes_sans_definition": len(formes),
            "licence": "CC BY-SA 4.0",
            "attribution": f"Gunble, Jules TODJINOU et contributeurs ; correspondances tirées de la Bible de {meta_src.get('editeur', 'la SIM')} (formes "
                           "seulement), de Louis Segond 1910 et de la King James ; Wiktionnaire",
            "projet": "https://github.com/OFLIN-BJ/gunble", "fichiers": fichiers}
    meta_path.write_text(json.dumps(meta, ensure_ascii=False, indent=2) + "\n", encoding="utf-8", newline="\n")
    print(f"[OK] dist/v1/{code} version {version} : {len(entrees)} entrées, {len(formes)} mots sans définition, "
          f"{sum(f['octets'] for f in fichiers.values()) // 1024} Ko")


if __name__ == "__main__":
    main()
    for d in sorted((ROOT / "data" / "langues").glob("*/entries")):
        publier_langue(d.parent.name)
