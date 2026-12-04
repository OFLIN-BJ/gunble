"""GunbleSceau : vérifie et scelle dist/v1/app.json, le récepteur de l'application (langues, textes, annonces, pages).

    python scripts/sceller.py            # augmente "version", vérifie, signe : dist/v1/app.json.sig
    python scripts/sceller.py --meme     # signe sans changer la version

La clé privée (ECDSA P-256) reste sur l'ordinateur d'OFLIN : ~/gunble-cle/config-ec.pem, ou GUNBLE_CLE_CONFIG.
Elle n'est jamais affichée ni copiée dans un dépôt. L'application n'a que la clé publique (scripts/sceau-public.pem)
et refuse un app.json mal scellé. Il faut openssl (fourni avec Git pour Windows).

Ce que l'application sait faire de app.json : voir docs/recepteur.md.
"""
import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
FICHIER = ROOT / "dist" / "v1" / "app.json"
PUBLIQUE = ROOT / "scripts" / "sceau-public.pem"
CLE = Path(os.environ.get("GUNBLE_CLE_CONFIG", Path.home() / "gunble-cle" / "config-ec.pem"))

BRIQUES = {"titre", "texte", "bouton", "image", "son", "mots"}
ACTIONS = {"lien": "url", "page": "id", "ecran": "nom", "chercher": "texte", "mot": "id", "partager": "texte",
           "langue": "code", "mettre_a_jour": None}
ECRANS = {"verifier", "questions", "profil", "reglages", "ajouter", "accueil"}
LIEN = re.compile(r"^(https://|mailto:|tel:|sms:|whatsapp://)", re.I)


def openssl():
    for o in (shutil.which("openssl"), r"C:\Program Files\Git\usr\bin\openssl.exe", r"C:\Program Files\Git\mingw64\bin\openssl.exe"):
        if o and Path(o).exists():
            return o
    sys.exit("[ARRÊT] openssl introuvable.")


def verifier(c: dict) -> list:
    """Ce que l'application ignorerait en silence : on le dit avant de publier."""
    pb = []

    def action(a, ou):
        if not isinstance(a, dict) or a.get("type") not in ACTIONS:
            pb.append(f"{ou} : action inconnue {a!r}")
            return
        champ = ACTIONS[a["type"]]
        if champ and not a.get(champ):
            pb.append(f"{ou} : « {champ} » manque")
        if a["type"] == "lien" and not LIEN.match(a.get("url", "")):
            pb.append(f"{ou} : lien refusé (https, mailto, tel, sms ou whatsapp seulement)")
        if a["type"] == "ecran" and a.get("nom") not in ECRANS:
            pb.append(f"{ou} : écran inconnu {a.get('nom')!r}")
        if a["type"] == "page" and a.get("id") not in c.get("pages", {}):
            pb.append(f"{ou} : la page {a.get('id')!r} n'existe pas")

    def briques(liste, ou):
        for i, b in enumerate(liste or []):
            if b.get("type") not in BRIQUES:
                pb.append(f"{ou}[{i}] : brique inconnue {b.get('type')!r}")
            if b.get("type") == "bouton" or (b.get("type") == "image" and "action" in b):
                action(b.get("action"), f"{ou}[{i}]")

    if not isinstance(c.get("version"), int):
        pb.append("version : un nombre entier")
    codes = [l.get("code") for l in c.get("langues", [])]
    if "guw" not in codes:
        pb.append("langues : le gun (guw) doit y être")
    for l in c.get("langues", []):
        if not re.fullmatch(r"[a-z]{3}", l.get("code", "")) or not l.get("nom"):
            pb.append(f"langue {l!r} : code (3 lettres) et nom requis")
    for a in c.get("annonces", []):
        if not a.get("id"):
            pb.append(f"annonce sans id : {a!r}")
        if a.get("bouton"):
            action(a["bouton"].get("action"), f"annonce {a.get('id')}")
    for nom, liste in c.get("emplacements", {}).items():
        if nom not in {"accueil", "reglages", "profil"}:
            pb.append(f"emplacement inconnu {nom!r}")
        briques(liste, f"emplacements.{nom}")
    for pid, p in c.get("pages", {}).items():
        briques(p.get("briques"), f"pages.{pid}")
    v = c.get("version_app")
    if v and (not isinstance(v.get("code"), int) or not LIEN.match(v.get("lien", ""))):
        pb.append("version_app : code (versionCode de l'APK) et lien https requis")
    return pb


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    c = json.loads(FICHIER.read_text(encoding="utf-8"))
    pb = verifier(c)
    if pb:
        sys.exit("[ARRÊT] app.json :\n  " + "\n  ".join(pb))
    if not CLE.exists():
        sys.exit(f"[ARRÊT] clé de scellage absente : {CLE}")
    if "--meme" not in sys.argv:
        c["version"] += 1
    donnees = (json.dumps(c, ensure_ascii=False, indent=1) + "\n").encode("utf-8")
    FICHIER.write_bytes(donnees)
    o = openssl()
    sig = subprocess.run([o, "dgst", "-sha256", "-sign", str(CLE)], input=donnees, capture_output=True, check=True).stdout
    (FICHIER.parent / "app.json.sig").write_text(sig.hex() + "\n", encoding="ascii", newline="\n")
    # contrôle avec la clé publique, comme l'application
    tmp = FICHIER.parent / "app.json.sig.bin"
    tmp.write_bytes(sig)
    try:
        r = subprocess.run([o, "dgst", "-sha256", "-verify", str(PUBLIQUE), "-signature", str(tmp)], input=donnees, capture_output=True)
    finally:
        tmp.unlink()
    if r.returncode != 0:
        sys.exit("[ARRÊT] la signature ne se vérifie pas avec scripts/sceau-public.pem")
    print(f"[OK] app.json version {c['version']} scellé : {len(c.get('langues', []))} langues, {len(c.get('annonces', []))} annonces, "
          f"{len(c.get('pages', {}))} pages")


if __name__ == "__main__":
    main()
