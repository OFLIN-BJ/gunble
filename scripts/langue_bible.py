#!/usr/bin/env python3
"""GunbleLangue : prépare le dictionnaire d'une autre langue (bariba, ditammari…) à partir de sa Bible, alignée verset par
verset avec Louis Segond (français) et la King James (anglais), toutes deux du domaine public.

    python scripts/langue_bible.py bba --bible M:/bible/data/BBA
    python scripts/langue_bible.py tbz --bible M:/bible/data/TBZ --lsg M:/bible/data/LSG --kjv M:/bible/data/KJV

Le texte biblique reste en local (dépôt privé M:\\bible : licence de la SIM, sans modification ni usage commercial).
Seules des données dérivées sont écrites ici, jamais un verset :

    data/langues/<code>/formes.tsv      chaque mot de la Bible : forme, clé sans tons, fréquence, nom propre
    data/langues/<code>/alignement.tsv  pour chaque mot, les meilleurs candidats français et anglais (score de Dice)
    data/langues/<code>/entries/*.yaml  une entrée par fichier, au format du gun (data/entries/) : noms propres, mots les
                                        plus sûrs, animaux et mots de tous les jours, mots du Wiktionnaire.
                                        Statut « proposed » : à relire. Un fichier passé en draft (corrigé à la main),
                                        relu ou validé n'est plus jamais réécrit.
    data/langues/<code>/meta.json       source, licence, compteurs

Score de Dice : 2 × versets(mot et candidat) / (versets(mot) + versets(candidat)). Une correspondance n'est retenue que
si elle est réciproque (le meilleur candidat du mot a ce mot pour meilleur candidat) : c'est une preuve statistique, pas
une traduction sûre ; chaque mot reste « proposé » jusqu'à la relecture d'un locuteur.
"""
import argparse
import yaml
import csv
import json
import re
import sys
import unicodedata
from collections import Counter, defaultdict
from datetime import date
from difflib import SequenceMatcher
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
MOT = re.compile(r"(?:[^\W\d_]|[\u0300-\u036f])+(?:['’](?:[^\W\d_]|[\u0300-\u036f])+)*")

# variantes typographiques des Bibles de la SIM : ɑ et ɡ s'écrivent a et g au Bénin
GRAPHIES = {"ɑ": "a", "ɡ": "g", "’": "'", "ʼ": "'"}

VIDES_FR = set("""a à afin ai aie aient ainsi alors as au aucun aupres auprès aussi autre autres aux avait avaient avais avait
avec avez aviez avoir avons ayant c ça car ce ceci cela celle celles celui ces cet cette ceux chacun chaque ci comme comment
d dans de des desquels donc dont du elle elles en encore entre es est et étaient était étais été êtes être eu eurent eut
eux fait fais faisait fit fut furent il ils j je jusqu jusque l la laquelle le lequel les lesquels leur leurs lui m ma mais
me même mêmes mes moi mon n ne ni non nos notre nous o on ont or ou où par parce pas peu plus point pour pourquoi qu quand
que quel quelle quelles quels qui quoi s sa sans se ses si sien soi soient soit son sont sous suis sur t ta te tes toi ton
tous tout toute toutes tu un une unes uns vers voici voilà vos votre vous y""".split())
VIDES_EN = set("""a about after again all also am an and any are as at be because been before being but by came come did do
does doth even for from had hast hath have he her him his how i if in into is it its let made may me my no not now o of on
one or our out said say saith shall she should so that the thee their them then there therefore these they thine this those
thou thus thy to unto up upon us was we were what when which who whom why will with ye yea yet you your""".split())
# majuscules de Louis Segond qui ne sont pas des noms propres
COMMUNS_MAJ = {"Dieu", "Éternel", "Seigneur", "Esprit", "Père", "Fils", "Roi", "Christ", "Saint", "Très", "Haut", "Tout",
               "Puissant", "Agneau", "Parole", "Messie", "Maître"}

# domaines du quotidien, cherchés un par un dans la Bible (mot français -> meilleur mot de la langue)
DOMAINES = {
    "animaux": """agneau aigle âne ânesse abeille bélier bœuf boeufs bouc brebis chameau chameaux chacal chèvre chèvres chien
chiens cheval chevaux colombe coq corbeau génisse lion lions loup loups mouton moutons oiseau oiseaux ours passereau poisson
poissons porc pourceaux renard sauterelle sauterelles serpent serpents taureau taureaux tourterelle vache vaches vipère
mouche mouches fourmi grenouilles hibou cerf gazelle léopard""",
    "corps": """bouche bras cœur coeur cheveux cou dents doigt dos épaule front genou langue lèvres main mains nez oeil œil
oreille oreilles os peau pied pieds poitrine sang tête ventre visage yeux chair cuisse""",
    "famille": """enfant enfants épouse femme femmes fille filles fils frère frères mari mère père pères sœur soeur
veuve héritier""",
    "nature": """arbre arbres ciel eau eaux étoile étoiles feu fleuve herbe lune mer montagne montagne nuée pierre pierres
pluie rivière sable soleil terre vent désert champ champs jardin forêt rocher""",
    "nourriture": """blé farine figue figues fruit fruits huile lait miel orge pain pains raisin sel viande vin semence""",
    "maison": """maison maisons porte portes toit lit ville villes village chemin route tente vêtement vêtements habits
coupe vase marmite""",
    "temps": """jour jours nuit nuits matin soir année années mois sabbat heure semaine aujourd demain hier""",
    "nombres": """deux trois quatre cinq six sept huit neuf dix vingt trente quarante cinquante cent mille""",
}


def graphie(s: str) -> str:
    s = unicodedata.normalize("NFC", s)
    for a, b in GRAPHIES.items():
        s = s.replace(a, b)
    return s


def sans_tons(s: str) -> str:
    return unicodedata.normalize("NFC", "".join(c for c in unicodedata.normalize("NFD", s.lower()) if not unicodedata.combining(c)))


def charger(dossier: Path) -> dict:
    lignes = {}
    for l in open(dossier / "verses.jsonl", encoding="utf-8"):
        r = json.loads(l)
        lignes[r["ref"]] = r
    return lignes


def mots(texte: str, langue: bool) -> list:
    """[(forme, majuscule, début de phrase)] ; la langue garde ses tons, le français et l'anglais aussi."""
    # français, anglais : l'élision se coupe (l'agneau -> l agneau)
    t = graphie(texte) if langue else re.sub(r"['’]", " ", unicodedata.normalize("NFC", texte))
    sortie, debut = [], True
    for m in MOT.finditer(t):
        w = m.group(0)
        sortie.append((w, w[0].isupper(), debut))
        avant = t[m.end():m.end() + 3]
        debut = bool(re.match(r"\s*[.!?:;«“\"]", avant))
    return sortie


def chapitres(v: dict) -> Counter:
    return Counter((r["book"], r["chapter"]) for r in v.values())


def communs(a: dict, b: dict) -> list:
    """Versets des deux bibles, sans les chapitres dont la numérotation diffère."""
    ca, cb = chapitres(a), chapitres(b)
    ecarts = {c for c in ca if c in cb and ca[c] != cb[c]}
    return [r for r, x in a.items() if r in b and (x["book"], x["chapter"]) not in ecarts]


def aligner(src: dict, cib: dict, refs: list, min_n: int = 2, top: int = 5) -> dict:
    """{mot: [(candidat, dice, versets communs)]}"""
    s_df, c_df, index = Counter(), Counter(), defaultdict(list)
    for r in refs:
        for w in src[r]:
            s_df[w] += 1
            index[w].append(r)
        for w in cib[r]:
            c_df[w] += 1
    res = {}
    for w, n in s_df.items():
        if n < min_n:
            continue
        co = Counter()
        for r in index[w]:
            co.update(cib[r])
        cands = [(t, 2 * c / (n + c_df[t]), c) for t, c in co.items() if c >= min_n]
        cands.sort(key=lambda x: (-x[1], -x[2], x[0]))
        res[w] = cands[:top]
    return res


def slug(s: str) -> str:
    d = sans_tons(s)
    for x, y in (("ɛ", "e"), ("ɔ", "o"), ("ŋ", "n"), ("ɖ", "d")):
        d = d.replace(x, y)
    return re.sub(r"[^a-z0-9]+", "-", d).strip("-") or "mot"


ENTETE = """# ENTRÉE GÉNÉRÉE par GunbleLangue (scripts/langue_bible.py), à relire par un locuteur.
# Auteur : Jules TODJINOU  |  Langue : {nom} ({code})  |  Outil : GunbleLangue
# Si vous corrigez ce fichier à la main, passez `status` à draft (sinon il sera régénéré).

"""


def ecrire_entrees(code: str, nom: str, liste: list, source: str) -> int:
    """Une entrée par fichier YAML, au format du gun. Garde tout fichier qui n'est plus « proposed » (corrigé, relu,
    validé) ; retire les fichiers générés qui ne sont plus proposés. Renvoie le nombre de fichiers écrits ou modifiés."""
    dossier = ROOT / "data" / "langues" / code / "entries"
    dossier.mkdir(parents=True, exist_ok=True)
    existants = {}
    for p in sorted(dossier.glob("*.yaml")):
        d = yaml.safe_load(p.read_text(encoding="utf-8")) or {}
        existants[(sans_tons(d["headword"]), (d.get("senses") or [{}])[0].get("definition_fr", "").lower())] = (p, d)
    pris = {p.stem for p, _ in existants.values()}
    gardes, ecrits, aujourdhui = set(), 0, date.today().isoformat()
    for e in liste:
        p, ancien = existants.get((sans_tons(e["mot"]), e["sens"][0]["fr"].lower()), (None, None))
        if ancien and ancien.get("status") != "proposed":
            gardes.add(p)              # corrigé ou relu : on n'y touche plus
            continue
        if p is None:
            n = 1
            while f"{code}-{slug(e['mot'])}-{n:03d}" in pris:
                n += 1
            p = dossier / f"{code}-{slug(e['mot'])}-{n:03d}.yaml"
            pris.add(p.stem)
        gardes.add(p)
        sens = [{"id": i + 1, "definition_fr": s["fr"], **({"definition_en": s["en"]} if s.get("en") else {}),
                 **({"domain": s["domaine"]} if s.get("domaine") else {})} for i, s in enumerate(e["sens"])]
        formes = [{"form": e["mot"], "source": "bible-sim", "count": e["frequence"]}] if e["frequence"] else []
        if e["origine"] == "wiktionnaire":
            formes.append({"form": e["mot"], "source": "wiktionnaire", "count": 0})
        doc = {"id": p.stem, "language": code, "headword": e["mot"], "headword_ascii": slug(e["mot"]).replace("-", " "),
               "pos": e["categorie"], "senses": sens, "attested_forms": formes,
               "provenance": {"origin": e["origine"], "generator": "GunbleLangue", "assistant": "Claude Opus 5.5 (assistant pilote)",
                              "confidence": e["confiance"],
                              "open_questions": ["Sens tiré d'un alignement statistique avec Louis Segond et la King James : à confirmer."]
                              if e["origine"] == "alignement" else ["Définition du Wiktionnaire : à confirmer par un locuteur."],
                              "evidence": e["evidence"]},
               "metadata": {"contributor": "Jules TODJINOU",
                            "source": f"Bible {nom} de la SIM ({source}) : formes et fréquences seulement" if e["frequence"]
                            else "Wiktionnaire (CC BY-SA)",
                            "created_at": (ancien or {}).get("metadata", {}).get("created_at", aujourdhui),
                            "updated_at": aujourdhui, "version": 1},
               "status": "proposed", "tags": [code] + sorted({s["domaine"] for s in e["sens"] if s.get("domaine")})}
        if ancien:
            # même contenu : on ne touche pas au fichier (pas de date qui bouge pour rien)
            doc["metadata"]["updated_at"] = ancien.get("metadata", {}).get("updated_at", aujourdhui)
            if doc == ancien:
                continue
            doc["metadata"]["updated_at"] = aujourdhui
        p.write_text(ENTETE.format(nom=nom, code=code) + yaml.safe_dump(doc, allow_unicode=True, sort_keys=False, width=120),
                     encoding="utf-8", newline="\n")
        ecrits += 1
    for p, d in existants.values():
        if p not in gardes and d.get("status") == "proposed":
            p.unlink()               # plus proposé par l'outil, et jamais relu
    return ecrits


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("code")
    ap.add_argument("--bible", type=Path, required=True)
    ap.add_argument("--lsg", type=Path, default=Path("M:/bible/data/LSG"))
    ap.add_argument("--kjv", type=Path, default=Path("M:/bible/data/KJV"))
    ap.add_argument("--nom", default="")
    a = ap.parse_args()
    sys.stdout.reconfigure(encoding="utf-8")
    sortie = ROOT / "data" / "langues" / a.code
    sortie.mkdir(parents=True, exist_ok=True)

    bib, lsg, kjv = charger(a.bible), charger(a.lsg), charger(a.kjv)
    meta_bible = json.loads((a.bible / "meta.json").read_text(encoding="utf-8"))

    # --- formes : fréquence, majuscules (hors début de phrase) ---------------------------------------------------
    freq, versets, maj, milieu, graphies = Counter(), Counter(), Counter(), Counter(), defaultdict(Counter)
    tok_l = {}
    for ref, r in bib.items():
        ws = mots(r["text"], True)
        tok_l[ref] = {w.lower() for w, _, _ in ws}
        for w, m, d in ws:
            k = w.lower()
            freq[k] += 1
            graphies[k][w] += 1
            if not d:
                milieu[k] += 1
                maj[k] += m
        for k in tok_l[ref]:
            versets[k] += 1
    nom = {k for k in freq if milieu[k] >= 1 and maj[k] / milieu[k] >= 0.9}

    def jolie(k):        # la graphie usuelle : minuscule, sauf pour un nom propre
        return graphies[k].most_common(1)[0][0] if k in nom else k

    fr_maj, fr_mil, fr_g = Counter(), Counter(), defaultdict(Counter)
    tok_fr, tok_en = {}, {}
    for ref, r in lsg.items():
        ws = mots(r["text"], False)
        tok_fr[ref] = {w.lower() for w, _, _ in ws if w.lower() not in VIDES_FR}
        for w, m, d in ws:
            fr_g[w.lower()][w] += 1
            if not d:
                fr_mil[w.lower()] += 1
                fr_maj[w.lower()] += m
    for ref, r in kjv.items():
        tok_en[ref] = {w.lower() for w, _, _ in mots(r["text"], False) if w.lower() not in VIDES_EN}
    fr_nom = {k for k in fr_mil if fr_maj[k] / fr_mil[k] >= 0.9 and fr_g[k].most_common(1)[0][0] not in COMMUNS_MAJ}
    en_g = defaultdict(Counter)
    for r in kjv.values():
        for w, _, _ in mots(r["text"], False):
            en_g[w.lower()][w] += 1

    refs_fr, refs_en = communs(bib, lsg), communs(bib, kjv)
    al_fr = aligner(tok_l, tok_fr, refs_fr)
    al_en = aligner(tok_l, tok_en, refs_en)
    inv_fr = aligner(tok_fr, tok_l, refs_fr, top=3)
    inv_en = aligner(tok_en, tok_l, refs_en, top=3)

    def reciproque(k, al, inv):
        c = al.get(k)
        if not c:
            return None
        t, d, n = c[0]
        retour = inv.get(t)
        return (t, d, n) if retour and retour[0][0] == k else None

    # --- entrées proposées ----------------------------------------------------------------------------------------------
    entrees, vus = {}, set()

    def ajouter(k, fr, en, categorie, domaine, preuve):
        cle = (sans_tons(k), fr.lower())
        if cle in vus:
            return
        vus.add(cle)
        mot = jolie(k)
        s = {"fr": fr}
        if en:
            s["en"] = en
        if domaine:
            s["domaine"] = domaine
        entrees[cle] = {"mot": mot, "categorie": categorie, "sens": [s], "frequence": freq[k], "preuve": {**preuve, "forme": k}}

    def anglais(k, propre):
        r = reciproque(k, al_en, inv_en)
        if r and r[1] >= 0.4:
            t = r[0]
            return en_g[t].most_common(1)[0][0] if propre else t
        return ""

    # 1. noms propres : majuscule des deux côtés, réciproques, score élevé
    for k in sorted(nom, key=lambda x: -freq[x]):
        r = reciproque(k, al_fr, inv_fr)
        # et qui se ressemblent un peu (Aburahamu / Abraham), sauf accord très fort
        proche = SequenceMatcher(None, sans_tons(k), sans_tons(r[0])).ratio() >= 0.45 if r else False
        if r and r[0] in fr_nom and r[2] >= 2 and ((r[1] >= 0.6 and proche) or (r[1] >= 0.9 and r[2] >= 4)):
            ajouter(k, fr_g[r[0]].most_common(1)[0][0], anglais(k, True), "nom_propre", None,
                    {"dice": round(r[1], 3), "versets": r[2]})

    # 2. mots de tous les jours, domaine par domaine : le meilleur mot de la langue pour chaque mot français
    domaine_de = {w: d for d, ws in DOMAINES.items() for w in ws.split()}
    for fr_mot, dom in domaine_de.items():
        c = inv_fr.get(fr_mot)
        if not c:
            continue
        k, d, n = c[0]
        retour = al_fr.get(k)
        if k in nom or not retour or d < 0.35 or n < 3:
            continue
        # réciproque, ou le mot français est au moins deuxième candidat (pluriel, accord…)
        if fr_mot not in [t for t, _, _ in retour[:2]]:
            continue
        ajouter(k, fr_mot, anglais(k, False), None, dom, {"dice": round(d, 3), "versets": n})

    # 3. les correspondances les plus sûres, tous mots confondus
    for k in sorted(al_fr, key=lambda x: -freq[x]):
        if k in nom:
            continue
        r = reciproque(k, al_fr, inv_fr)
        if r and r[1] >= 0.6 and r[2] >= 8 and r[0] not in fr_nom:
            ajouter(k, r[0], anglais(k, False), None, domaine_de.get(r[0]), {"dice": round(r[1], 3), "versets": r[2]})

    # --- Wiktionnaire (relevé par scripts/wiktionnaire_langue.py) : preuve de plus, ou mot de plus ----------------------
    wikt_f, trad_f = sortie / "wiktionnaire.json", sortie / "wiktionnaire-fr.json"
    wikt = json.loads(wikt_f.read_text(encoding="utf-8")) if wikt_f.exists() else {}
    trad = {k: v for k, v in json.loads(trad_f.read_text(encoding="utf-8")).items() if k != "_"} if trad_f.exists() else {}
    natures = {"noun": "nom", "verb": "verbe", "adjective": "adjectif", "adverb": "adverbe", "proper noun": "nom_propre",
               "nom propre": "nom_propre"}
    par_mot = defaultdict(list)
    for e in entrees.values():
        par_mot[sans_tons(e["mot"])].append(e)
    for titre, w in sorted(wikt.items()):
        fr = trad.get(titre) or "; ".join(w["fr"][:3])
        en = "; ".join(w["en"][:3])
        preuve = {"corpus": f"wiktionnaire-{a.code}", "verdict": "confirme", "form": titre,
                  **({"candidates_fr": w["fr"][:3]} if w["fr"] else {}), **({"candidates_en": w["en"][:3]} if w["en"] else {})}
        meme = [e for e in par_mot.get(sans_tons(titre), []) if sans_tons(e["sens"][0]["fr"]) in sans_tons(fr)]
        if meme:
            meme[0]["wiktionnaire"] = preuve
            continue
        k = titre.lower()
        entrees[(sans_tons(titre), fr.lower())] = {
            "mot": titre, "categorie": natures.get(w.get("categorie") or "", w.get("categorie")),
            "sens": [{"fr": fr, **({"en": en} if en else {})}], "frequence": freq.get(k, 0), "wiktionnaire": preuve}

    liste = sorted(entrees.values(), key=lambda e: (e["categorie"] == "nom_propre", sans_tons(e["mot"])))

    def candidats(al, k):
        return [f"{x} ({d:.2f}, {n})" for x, d, n in al.get(k, [])[:3]]

    for e in liste:
        ev = []
        if "preuve" in e:
            k = e["preuve"]["forme"]
            ev.append({"corpus": f"bible-sim-{a.code}", "sense": 1, "verdict": "a_verifier", "form": e["mot"],
                       "verses": versets[k], "dice": e["preuve"]["dice"],
                       "candidates_fr": candidats(al_fr, k), "candidates_en": candidats(al_en, k)})
        if "wiktionnaire" in e:
            ev.append({"sense": 1, **e["wiktionnaire"]})
        e["evidence"] = ev
        e["confiance"] = round(min(0.9, e["preuve"]["dice"]) if "preuve" in e else 0.7, 2)
        e["origine"] = "alignement" if "preuve" in e else "wiktionnaire"
    n_yaml = ecrire_entrees(a.code, a.nom, liste, meta_bible.get("source", ""))

    # --- écriture ----------------------------------------------------------------------------------------------------------
    with open(sortie / "formes.tsv", "w", encoding="utf-8", newline="\n") as f:
        w = csv.writer(f, delimiter="\t", lineterminator="\n")
        w.writerow(["forme", "cle", "frequence", "versets", "nom_propre"])
        for k in sorted(freq, key=lambda x: (-freq[x], x)):
            w.writerow([jolie(k), sans_tons(k), freq[k], versets[k], int(k in nom)])
    with open(sortie / "alignement.tsv", "w", encoding="utf-8", newline="\n") as f:
        w = csv.writer(f, delimiter="\t", lineterminator="\n")
        w.writerow(["forme", "frequence", "francais", "anglais"])
        for k in sorted(al_fr, key=lambda x: (-freq[x], x)):
            w.writerow([jolie(k), freq[k], " ".join(f"{t}:{d:.2f}:{n}" for t, d, n in al_fr[k]),
                        " ".join(f"{t}:{d:.2f}:{n}" for t, d, n in al_en.get(k, []))])
    (sortie / "entrees.json").unlink(missing_ok=True)       # ancien format
    meta = {"langue": a.code, "nom": a.nom, "date": date.today().isoformat(),
            "source": meta_bible.get("source"), "licence_source": "Bible de la SIM, CC BY-NC-ND : texte jamais publié, "
            "seulement des formes, fréquences et correspondances", "versets": len(bib), "versets_alignes_fr": len(refs_fr),
            "versets_alignes_en": len(refs_en), "formes": len(freq), "noms_propres": sum(e["categorie"] == "nom_propre" for e in liste),
            "entrees": len(liste), "fichiers_ecrits": n_yaml,
            "par_domaine": dict(Counter(s.get("domaine") or "autre" for e in liste for s in e["sens"] if e["categorie"] != "nom_propre"))}
    (sortie / "meta.json").write_text(json.dumps(meta, ensure_ascii=False, indent=1) + "\n", encoding="utf-8", newline="\n")
    print(f"[OK] {a.code} : {len(freq)} formes, {meta['noms_propres']} noms propres, {len(liste) - meta['noms_propres']} mots "
          f"({meta['par_domaine']}) -> {sortie.relative_to(ROOT).as_posix()}")


if __name__ == "__main__":
    main()
