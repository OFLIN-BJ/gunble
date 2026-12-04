#!/usr/bin/env python3
"""GunbleWiktionnaire (autres langues) : relève les mots d'une langue sur le Wiktionnaire français et anglais.

    python scripts/wiktionnaire_langue.py bba --fr bariba --en Baatonum

Écrit data/langues/<code>/wiktionnaire.json (relevé brut, CC BY-SA) ; scripts/langue_bible.py en fait une preuve de plus
pour un mot déjà proposé, ou une entrée YAML. Les traductions relues à la main vont dans wiktionnaire-fr.json.
Une requête toutes les 2 secondes.
"""
import argparse
import json
import re
import sys
import time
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

    # relevé brut (CC BY-SA) : scripts/langue_bible.py en fait des entrées YAML ou des preuves
    (dossier / "wiktionnaire.json").write_text(json.dumps(mots, ensure_ascii=False, indent=1, sort_keys=True) + "\n",
                                                encoding="utf-8", newline="\n")
    print(f"[OK] {a.code} : {len(mots)} mots relevés au Wiktionnaire -> data/langues/{a.code}/wiktionnaire.json")
    print("     Relancer ensuite scripts/langue_bible.py pour les entrées YAML.")


if __name__ == "__main__":
    main()
