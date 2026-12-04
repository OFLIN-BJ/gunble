#!/usr/bin/env python3
"""GunbleWiktionnaire (autres langues) : relève les mots d'une langue sur le Wiktionnaire français et anglais.

    python scripts/wiktionnaire_langue.py bba --fr bariba --en Baatonum

Écrit data/langues/<code>/wiktionnaire.json (CC BY-SA, comme le Wiktionnaire) ; api.py le publie avec les autres mots.
Un mot déjà proposé par l'alignement biblique et confirmé ici porte « confirme_par ». Une requête toutes les 2 secondes.
"""
import argparse
import hashlib
import json
import re
import sys
import time
import unicodedata
import urllib.parse
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
AGENT = "GunbleWiktionnaire/1.0 (dictionnaire libre ; https://github.com/OFLIN-BJ/gunble)"


def api(base: str, **p) -> dict:
    time.sleep(2)
    u = f"https://{base}/w/api.php?" + urllib.parse.urlencode({**p, "format": "json"})
    for essai in range(4):
        try:
            return json.load(urllib.request.urlopen(urllib.request.Request(u, headers={"User-Agent": AGENT}), timeout=30))
        except urllib.error.HTTPError as e:
            if e.code != 429:
                raise
            time.sleep(20 * (essai + 1))
    sys.exit("[ARRÊT] le Wiktionnaire refuse (trop de requêtes) ; relancer plus tard.")


def membres(base: str, categorie: str) -> list:
    r = api(base, action="query", list="categorymembers", cmtitle=categorie, cmlimit=500)
    return [m["title"] for m in r["query"]["categorymembers"] if m["ns"] == 0]


def propre(s: str) -> str:
    """Wikicode -> texte : [[a|b]] -> b, {{lexique|…}} retiré, ''italique'' retiré."""
    s = re.sub(r"\{\{(?:lexique|term|figuré|familier|lb|label)\|[^{}]*\}\}\s*", "", s)
    s = re.sub(r"\{\{[^{}|]*\|([^{}|]*)(?:\|[^{}]*)?\}\}", r"\1", s)
    s = re.sub(r"\[\[(?:[^\]|]*\|)?([^\]]*)\]\]", r"\1", s)
    return re.sub(r"\s+", " ", s.replace("''", "")).strip(" .;")


def definitions(base: str, titre: str, langue_fr: str | None, langue_en: str | None) -> tuple:
    t = api(base, action="parse", page=titre, prop="wikitext")["parse"]["wikitext"]["*"]
    if langue_fr:
        m = re.search(r"==\s*\{\{langue\|" + langue_fr + r"\}\}\s*==(.*?)(?=\n==\s*\{\{langue\||\Z)", t, re.S)
    else:
        m = re.search(r"\n==\s*" + langue_en + r"\s*==(.*?)(?=\n==[^=]|\Z)", t, re.S)
    if not m:
        return None, []
    bloc = m.group(1)
    nature = re.search(r"===\s*\{\{S\|(nom|verbe|adjectif|adverbe|nom propre)|====?\s*(Noun|Verb|Adjective|Adverb|Proper noun)", bloc)
    defs = [propre(d) for d in re.findall(r"^#\s*([^:*#].*)$", bloc, re.M)]
    return (nature and (nature.group(1) or nature.group(2)).lower()), [d for d in defs if d]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("code")
    ap.add_argument("--fr", help="nom de la catégorie sur fr.wiktionary (ex. bariba)")
    ap.add_argument("--en", help="nom de la langue sur en.wiktionary (ex. Baatonum)")
    a = ap.parse_args()
    sys.stdout.reconfigure(encoding="utf-8")
    dossier = ROOT / "data" / "langues" / a.code
    mots = {}
    if a.fr:
        for titre in membres("fr.wiktionary.org", f"Catégorie:{a.fr}"):
            nat, defs = definitions("fr.wiktionary.org", titre, a.code, None)
            if defs:
                mots.setdefault(titre, {"categorie": nat, "fr": [], "en": []})["fr"] += defs
    if a.en:
        for titre in membres("en.wiktionary.org", f"Category:{a.en} lemmas"):
            nat, defs = definitions("en.wiktionary.org", titre, None, a.en)
            if defs:
                m = mots.setdefault(titre, {"categorie": nat, "fr": [], "en": []})
                m["en"] += defs
                m["categorie"] = m["categorie"] or nat

    natures = {"noun": "nom", "verb": "verbe", "adjective": "adjectif", "adverb": "adverbe", "proper noun": "nom_propre",
               "nom propre": "nom_propre"}
    entrees = json.loads((dossier / "entrees.json").read_text(encoding="utf-8"))
    cle = lambda s: unicodedata.normalize("NFC", "".join(c for c in unicodedata.normalize("NFD", s.lower()) if not unicodedata.combining(c)))
    deja = {cle(e["mot"]): e for e in entrees}
    sortie, confirmes = [], 0
    # traductions relues à la main, pour les mots définis seulement en anglais (ou mal rendus)
    trad = dossier / "wiktionnaire-fr.json"
    trad = {k: v for k, v in json.loads(trad.read_text(encoding="utf-8")).items() if k != "_"} if trad.exists() else {}
    for titre, m in sorted(mots.items()):
        fr = trad.get(titre) or "; ".join(m["fr"][:3])
        en = "; ".join(m["en"][:3])
        e = deja.get(cle(titre))
        if e and fr and any(cle(s["fr"]) in cle(fr) for s in e["sens"]):
            e["confirme_par"] = ["wiktionnaire"]
            confirmes += 1
            continue
        sens = {"fr": fr or en, **({"en": en} if en else {})}   # pas de français : l'anglais en attendant
        sortie.append({"id": f"{a.code}-wikt-" + hashlib.sha1(titre.encode()).hexdigest()[:8], "mot": titre,
                       "categorie": natures.get(m["categorie"] or "", m["categorie"]), "statut": "proposed", "sens": [sens],
                       "frequence": 0, "sources": ["wiktionnaire"], "confirme_par": ["wiktionnaire"]})
    (dossier / "entrees.json").write_text(json.dumps(entrees, ensure_ascii=False, indent=1) + "\n", encoding="utf-8", newline="\n")
    (dossier / "wiktionnaire.json").write_text(json.dumps(sortie, ensure_ascii=False, indent=1) + "\n", encoding="utf-8", newline="\n")
    print(f"[OK] {a.code} : {len(mots)} mots au Wiktionnaire, {confirmes} confirment l'alignement, {len(sortie)} ajoutés")
    for e in sortie:
        print("  ", e["mot"], "=", e["sens"][0]["fr"][:70])


if __name__ == "__main__":
    main()
