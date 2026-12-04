"""GunbleOFLIN : relève les réponses envoyées par l'application (base Supabase).

    SUPABASE_URL=… SUPABASE_CLE_SECRETE=… python scripts/oflin.py

Première étape : compter, et garder la base éveillée. Ensuite viendra la validation par accord entre locuteurs.
N'affiche jamais d'identifiant d'appareil ni de clé.
"""
import json
import os
import sys
import urllib.error
import urllib.request
from collections import Counter

URL = os.environ.get("SUPABASE_URL", "").rstrip("/")
CLE = os.environ.get("SUPABASE_CLE_SECRETE", "")


def lire(table, colonnes, pas=1000):
    lignes, debut = [], 0
    while True:
        req = urllib.request.Request(
            f"{URL}/rest/v1/{table}?select={colonnes}&order=id.asc" if table == "contributions"
            else f"{URL}/rest/v1/{table}?select={colonnes}",
            headers={"apikey": CLE, "Range": f"{debut}-{debut + pas - 1}",
                     # ancienne clé service_role (un JWT) : aussi en Authorization ; la clé sb_secret_ n'en veut pas
                     **({"Authorization": f"Bearer {CLE}"} if CLE.startswith("eyJ") else {})},
        )
        req.add_header("User-Agent", "GunbleOFLIN")
        try:
            with urllib.request.urlopen(req, timeout=60) as r:
                lot = json.load(r)
        except urllib.error.HTTPError as e:
            # la réponse de Supabase dit pourquoi (droits, clé…), sans jamais contenir la clé
            sys.exit(f"[ARRÊT] {table} : HTTP {e.code} {e.read().decode('utf-8', 'replace')[:300]}")
        lignes += lot
        if len(lot) < pas:
            return lignes
        debut += pas


def main():
    if not URL or not CLE:
        sys.exit("[ARRÊT] SUPABASE_URL et SUPABASE_CLE_SECRETE manquent (secrets du dépôt).")
    gens = lire("contributeurs", "appareil")
    rep = lire("contributions", "id,bloc,verdict")
    print(f"[OK] {len(gens)} contributeurs, {len(rep)} réponses")
    for (bloc, verdict), n in sorted(Counter((r["bloc"], r["verdict"]) for r in rep).items()):
        print(f"  {bloc:13} {verdict:9} {n}")


if __name__ == "__main__":
    main()
