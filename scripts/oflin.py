"""GunbleOFLIN : relève les réponses envoyées par l'application (base Supabase) et décide, par accord entre locuteurs,
du statut de chaque mot.

    SUPABASE_URL=… SUPABASE_CLE_SECRETE=… [OFLIN_RELECTEURS=uuid,uuid] python scripts/oflin.py

Écrit (sans aucun identifiant de téléphone) :
    data/communaute/etat.json     statut de chaque mot voté et de chaque mot nouveau ; api.py le publie
    data/communaute/a-trancher.md ce qui attend la décision d'un relecteur
    data/communaute/<code>/…      la même chose pour chaque autre langue de dist/v1/app.json (bariba, ditammari…) :
                                  l'application y préfixe la clé de ses réponses par le code (« bba:… »)

Règles (une voix par téléphone ; les tons ne comptent pas pour reconnaître un même mot) :
    en attente   un seul avis : le mot nouveau est montré aux autres dans Vérifier
    proposé      au moins PROPOSER voix pour, plus de pour que de contre : il entre dans le dictionnaire
    validé       au moins VALIDER voix, dont ACCORD au moins sont pour
    discuté      au moins CONTESTER voix contre, sans validation
    relu         un relecteur (OFLIN_RELECTEURS) a dit juste : son avis l'emporte toujours
    refusé       un relecteur a dit faux pour un mot nouveau

N'affiche jamais d'identifiant d'appareil ni de clé.
"""
import hashlib
import json
import os
import re
import sys
import unicodedata
import urllib.error
import urllib.request
from collections import Counter, defaultdict
from datetime import date
from pathlib import Path

URL = os.environ.get("SUPABASE_URL", "").rstrip("/")
CLE = os.environ.get("SUPABASE_CLE_SECRETE", "")
RELECTEURS = {x.lower() for x in re.split(r"[\s,;]+", os.environ.get("OFLIN_RELECTEURS", "")) if x}
ROOT = Path(__file__).resolve().parent.parent
SORTIE = ROOT / "data" / "communaute"

PROPOSER, VALIDER, ACCORD, CONTESTER = 2, 3, 0.8, 2
POUR, CONTRE = {"juste", "propose"}, {"faux", "corrige"}


# --- les mêmes clés que l'application (Recherche.cleGun / cleFr) -----------------------------------------------------

def _sans_accents(s: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFD", s.lower()) if unicodedata.category(c) != "Mn")


REGLES_GUN = [("ɛ", "e"), ("ɔ", "o"), ("ɖ", "d"), ("ŋ", "n"), ("x", "h"), ("'", ""), ("’", "")]
regles = REGLES_GUN      # celles de la langue en cours (dist/v1/app.json « recherche »), comme Recherche.regles


def cle_gun(s: str) -> str:
    s = _sans_accents(s)
    for a, b in regles:
        s = s.replace(a, b)
    return s.strip(" \t\n\r\f\v")


def cle_fr(s: str) -> str:
    return re.sub(r"[ \t\n\r\f\v]+", " ", _sans_accents(s).replace("œ", "oe").replace("’", "'")).strip(" ")


# --- lecture de la base ----------------------------------------------------------------------------------------------

def lire(table, colonnes, pas=1000):
    lignes, debut = [], 0
    while True:
        req = urllib.request.Request(
            f"{URL}/rest/v1/{table}?select={colonnes}&order=id.asc" if table == "contributions"
            else f"{URL}/rest/v1/{table}?select={colonnes}",
            headers={"apikey": CLE, "Range": f"{debut}-{debut + pas - 1}", "User-Agent": "GunbleOFLIN",
                     # ancienne clé service_role (un JWT) : aussi en Authorization ; la clé sb_secret_ n'en veut pas
                     **({"Authorization": f"Bearer {CLE}"} if CLE.startswith("eyJ") else {})},
        )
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


# --- décision --------------------------------------------------------------------------------------------------------

def etat(pour: int, contre: int, relecteur: str | None, nouveau: bool) -> str:
    if relecteur in POUR:
        return "relu"
    if relecteur == "faux":
        return "refuse" if nouveau else "discute"
    if relecteur == "corrige":
        return "discute"
    n = pour + contre
    if n >= VALIDER and pour >= ACCORD * n:
        return "valide"
    if contre >= CONTESTER:
        return "discute"
    if nouveau:
        return "propose" if pour >= PROPOSER and pour > contre else "en_attente"
    return "en_cours"


def decider(gens: list, rep: list) -> dict:
    pseudo = {g["appareil"]: g["pseudo"].strip() for g in gens}
    mots = defaultdict(lambda: {"pour": set(), "contre": set(), "aime": set(), "relecteur": None, "remarques": []})
    nouveaux = defaultdict(lambda: {"pour": set(), "contre": set(), "relecteur": None, "gun": Counter(), "fr": Counter(),
                                    "exemple": Counter(), "remarques": [], "date": None, "par": None})
    # « Revoir » : autres définitions et exemples proposés depuis une fiche ; chaque proposition a ses J'aime
    props = defaultdict(dict)                        # mot -> id -> proposition
    aimes = defaultdict(lambda: defaultdict(set))    # mot -> id -> téléphones
    for r in sorted(rep, key=lambda r: r["date_reponse"]):
        a, v, b = r["appareil"], r["verdict"], r["bloc"]
        qui = pseudo.get(a) or "anonyme"
        if b == "revoir":
            # cle = <id du mot>~<horodatage> : une ligne par proposition, aucune n'en écrase une autre
            mot = r["cle"].split("~")[0]
            sens, ex, trad = (r["sens"] or "").strip(), (r["exemple"] or "").strip(), (r["note"] or "").strip()
            if v != "propose" or not (cle_fr(sens) or cle_gun(ex)):
                continue
            k = hashlib.sha1(f"{mot}|{cle_fr(sens)}|{cle_gun(ex)}".encode()).hexdigest()[:8]
            pr = props[mot].setdefault(k, {"id": k, "sens": sens, "exemple": ex, "traduction": trad, "date": r["date_reponse"][:10],
                                           "par": pseudo.get(a) or None, "auteurs": set()})
            if trad and not pr["traduction"]:
                pr["traduction"] = trad
            pr["auteurs"].add(a)
            continue
        if b == "aime" and "#" in r["cle"]:
            mot, k = r["cle"].split("#", 1)
            aimes[mot][k].add(a)
            continue
        if b in ("reponses", "aime"):
            # J'aime sur une définition : une voix pour, et un compteur à part
            m = mots[r["cle"]]
            gun = fr = None
            if b == "aime":
                m["aime"].add(a)
        else:
            # un mot nouveau, d'où qu'il vienne : (gun, sens français), comme la clé « ajouts » de l'application
            # (un vote Juste / Faux sur un mot en attente arrive en « ajouts » avec la même clé ; Faux peut être sans texte)
            gun, fr = {"collecte": (r["gun"], r["cle"]), "explications": (r["cle"], r["sens"])}.get(b, (r["mot"], r["sens"]))
            if v not in POUR | CONTRE or (b != "ajouts" and not (cle_gun(gun) and cle_fr(fr))):
                continue
            m = nouveaux[r["cle"] if b == "ajouts" else f"{cle_gun(gun)}={cle_fr(fr)}"]
        if v not in POUR | CONTRE:
            continue      # sais_pas, pas_gun : pas une voix
        (m["pour"] if v in POUR else m["contre"]).add(a)
        (m["contre"] if v in POUR else m["pour"]).discard(a)   # chacun peut changer d'avis : la dernière réponse compte
        if a.lower() in RELECTEURS:
            m["relecteur"] = v
        if gun is not None and cle_gun(gun) and cle_fr(fr) and (v == "propose" or (v == "juste" and not m["gun"])):
            poids = 1000 if a.lower() in RELECTEURS else 1     # la graphie d'un relecteur l'emporte
            if v == "propose" and m["date"] is None:      # première proposition : date et auteur
                m["date"], m["par"] = r["date_reponse"][:10], pseudo.get(a) or None
            m["gun"][gun.strip()] += poids
            m["fr"][fr.strip()] += poids
            if r["exemple"]:
                m["exemple"][r["exemple"].strip()] += poids
        if v == "corrige" or (v == "faux" and (r["sens"] or r["note"])):
            m["remarques"].append({"qui": qui, "sens": r["sens"], "exemple": r["exemple"], "note": r["note"]})

    def compte(m, nouveau):
        e = {"etat": etat(len(m["pour"]), len(m["contre"]), m["relecteur"], nouveau), "pour": len(m["pour"]),
             "contre": len(m["contre"])}
        if m.get("aime"):
            e["aime"] = len(m["aime"])
        if m["relecteur"] in POUR:
            e["relu_par"] = sorted({pseudo.get(a) or "relecteur" for a in m["pour"] if a.lower() in RELECTEURS})
        return e

    sortie_mots = {k: compte(m, False) for k, m in sorted(mots.items()) if m["pour"] or m["contre"]}
    sortie_nouveaux = []
    for k, m in sorted(nouveaux.items()):
        if not m["pour"] and not m["contre"]:
            continue
        if not m["gun"]:          # que des votes, sans la proposition elle-même (retirée) : on ignore
            continue
        e = {"cle": k, "id": "goun-oflin-" + hashlib.sha1(k.encode()).hexdigest()[:10],
             "gun": m["gun"].most_common(1)[0][0], "fr": m["fr"].most_common(1)[0][0], **compte(m, True)}
        if m["exemple"]:
            e["exemple"] = m["exemple"].most_common(1)[0][0]
        for c in ("date", "par"):
            if m[c]:
                e[c] = m[c]
        sortie_nouveaux.append(e)
    remarques = {k: m["remarques"] for k, m in list(mots.items()) + list(nouveaux.items()) if m["remarques"]}
    sortie_props = {}
    for mot, d in sorted(props.items()):
        liste = []
        for k, pr in d.items():
            o = {c: pr[c] for c in ("id", "sens", "exemple", "traduction", "date", "par") if pr[c]}
            o["aime"] = len(pr["auteurs"] | aimes[mot][k])     # l'auteur aime sa proposition
            liste.append(o)
        sortie_props[mot] = sorted(liste, key=lambda o: (-o["aime"], o["date"], o["id"]))
    sortie = {"mots": sortie_mots, "nouveaux": sortie_nouveaux}
    if sortie_props:
        sortie["propositions"] = sortie_props
    return sortie, remarques


def a_trancher(etat_: dict, remarques: dict) -> str:
    lignes = ["# À trancher", "",
              "Écrit chaque nuit par GunbleOFLIN (`scripts/oflin.py`). Ne pas modifier : les décisions se prennent dans "
              "l'application avec un téléphone relecteur (Juste / Faux), ou dans `data/avis/decisions.yaml`.", ""]

    def remarque(k):
        for x in remarques.get(k, []):
            t = " ; ".join(f"{c} : {x[c]}" for c in ("sens", "exemple", "note") if x[c])
            lignes.append(f"  - {x['qui']} — {t}")

    disc = [(k, v) for k, v in etat_["mots"].items() if v["etat"] == "discute"]
    lignes += [f"## Mots du dictionnaire contestés ({len(disc)})", ""]
    for k, v in disc:
        lignes.append(f"- `{k}` : {v['pour']} pour, {v['contre']} contre")
        remarque(k)
    for titre, etats in (("Mots nouveaux contestés", {"discute"}), ("Mots nouveaux entrés dans le dictionnaire", {"propose", "valide"}),
                         ("Mots nouveaux en attente d'un deuxième avis", {"en_attente"})):
        liste = [n for n in etat_["nouveaux"] if n["etat"] in etats]
        lignes += ["", f"## {titre} ({len(liste)})", ""]
        for n in liste:
            lignes.append(f"- **{n['gun']}** = {n['fr']} : {n['pour']} pour, {n['contre']} contre ({n['etat']})")
            remarque(n["cle"])
    props = etat_.get("propositions") or {}
    lignes += ["", f"## Fiches revues : autres définitions et exemples ({sum(map(len, props.values()))})", ""]
    for mot, liste in props.items():
        lignes.append(f"- `{mot}`")
        for o in liste:
            t = " ; ".join(f"{c} : {o[c]}" for c in ("sens", "exemple", "traduction") if o.get(c))
            lignes.append(f"  - {o['aime']} j'aime — {t} ({o.get('par') or 'anonyme'}, {o['date']})")
    return "\n".join(lignes) + "\n"


def langues() -> set:
    """Codes des autres langues que le gun, d'après le récepteur de l'application (dist/v1/app.json)."""
    f = ROOT / "dist" / "v1" / "app.json"
    codes = {l.get("code", "") for l in json.loads(f.read_text(encoding="utf-8")).get("langues", [])} if f.exists() else set()
    return {c for c in codes if re.fullmatch(r"[a-z]{3}", c)} - {"guw"}


def par_langue(rep: list, codes: set) -> dict:
    """Réponses rangées par langue ; la clé perd son préfixe « bba: »."""
    groupes = defaultdict(list)
    for r in rep:
        code, _, reste = r["cle"].partition(":")
        if code in codes and reste:
            groupes[code].append({**r, "cle": reste})
        else:
            groupes["guw"].append(r)
    return groupes


def regles_de(code: str) -> list:
    f = ROOT / "dist" / "v1" / "app.json"
    for l in (json.loads(f.read_text(encoding="utf-8")).get("langues", []) if f.exists() else []):
        if l.get("code") == code and l.get("recherche"):
            return [tuple(x) for x in l["recherche"]]
    return REGLES_GUN


def ecrire(dossier: Path, contributeurs: int, rep: list, gens: list):
    global regles
    regles = REGLES_GUN if dossier == SORTIE else regles_de(dossier.name)
    contenu, remarques = decider(gens, rep)
    contenu = {"regles": {"proposer": PROPOSER, "valider": VALIDER, "accord": ACCORD, "contester": CONTESTER},
               "contributeurs": contributeurs, "reponses": len(rep), **contenu}
    dossier.mkdir(parents=True, exist_ok=True)
    fichier = dossier / "etat.json"
    ancien = json.loads(fichier.read_text(encoding="utf-8")) if fichier.exists() else {}
    # la date ne change que si le contenu change : pas de mise à jour inutile du dictionnaire
    contenu = {"date": ancien.get("date") if {k: v for k, v in ancien.items() if k != "date"} == contenu else date.today().isoformat(),
               **contenu}
    fichier.write_text(json.dumps(contenu, ensure_ascii=False, indent=1) + "\n", encoding="utf-8", newline="\n")
    (dossier / "a-trancher.md").write_text(a_trancher(contenu, remarques), encoding="utf-8", newline="\n")
    ou = "" if dossier == SORTIE else f"[{dossier.name}] "
    for nom, d in (("mots votés", Counter(v["etat"] for v in contenu["mots"].values())),
                   ("mots nouveaux", Counter(n["etat"] for n in contenu["nouveaux"]))):
        print(f"[OK] {ou}{nom} : " + (", ".join(f"{n} {e}" for e, n in sorted(d.items())) or "aucun"))


def main():
    if not URL or not CLE:
        sys.exit("[ARRÊT] SUPABASE_URL et SUPABASE_CLE_SECRETE manquent (secrets du dépôt).")
    gens = lire("contributeurs", "appareil,pseudo")
    rep = lire("contributions", "id,appareil,bloc,cle,mot,verdict,sens,gun,exemple,note,date_reponse")
    print(f"[OK] {len(gens)} contributeurs, {len(rep)} réponses, {len(RELECTEURS)} téléphone(s) relecteur(s)")
    for (bloc, verdict), n in sorted(Counter((r["bloc"], r["verdict"]) for r in rep).items()):
        print(f"  {bloc:13} {verdict:9} {n}")

    groupes = par_langue(rep, langues())
    ecrire(SORTIE, len(gens), groupes.pop("guw", []), gens)
    for code, lignes in sorted(groupes.items()):
        ecrire(SORTIE / code, len({r["appareil"] for r in lignes}), lignes, gens)


if __name__ == "__main__":
    main()
