#!/usr/bin/env python3
"""GunbleLangue : prépare le dictionnaire d'une autre langue (bariba, ditammari…) à partir de sa Bible, alignée verset par
verset avec Louis Segond (français) et la King James (anglais), toutes deux du domaine public.

    python scripts/langue_bible.py bba --bible M:/bible/data/BBA
    python scripts/langue_bible.py tbz --bible M:/bible/data/TBZ --lsg M:/bible/data/LSG --kjv M:/bible/data/KJV

Le texte biblique reste en local (dépôt privé M:\\bible : chaque Bible a ses droits, SIM, Alliance biblique…).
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

from phonetique import phonetique

ROOT = Path(__file__).resolve().parent.parent
EDITEUR = "la SIM"          # éditeur de la Bible source (--editeur), pour les mentions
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
        if p is None and vide(existants.get((sans_tons(e["mot"]), ""), (None, None))[1]):
            p, ancien = existants[(sans_tons(e["mot"]), "")]           # la fiche « à définir » devient l'entrée proposée
            ancien = None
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
        formes = [{"form": e["mot"], "source": "bible", "count": e["frequence"]}] if e["frequence"] else []
        if e["origine"] == "wiktionnaire":
            formes.append({"form": e["mot"], "source": "wiktionnaire", "count": 0})
        doc = {"id": p.stem, "language": code, "headword": e["mot"], "headword_ascii": slug(e["mot"]).replace("-", " "),
               "pos": e["categorie"], "senses": sens, "attested_forms": formes,
               "provenance": {"origin": e["origine"], "generator": "GunbleLangue", "assistant": "Claude Opus 5.5 (assistant pilote)",
                              "confidence": e["confiance"],
                              "open_questions": (["Sens tiré d'un alignement statistique avec Louis Segond et la King James : à confirmer."]
                                                 if e["origine"] == "alignement" else ["Définition du Wiktionnaire : à confirmer par un locuteur."])
                              + ([PRONONCIATION] if e["categorie"] != "nom_propre" else []),
                              "evidence": e["evidence"]},
               "metadata": {"contributor": "Jules TODJINOU",
                            "source": f"Bible {nom} de {EDITEUR} ({source}) : formes et fréquences seulement" if e["frequence"]
                            else "Wiktionnaire (CC BY-SA)",
                            "created_at": (ancien or {}).get("metadata", {}).get("created_at", aujourdhui),
                            "updated_at": aujourdhui, "version": 1},
               "status": "proposed", "tags": [code] + sorted({s["domaine"] for s in e["sens"] if s.get("domaine")})}
        if e["categorie"] != "nom_propre" and phonetique(e["mot"]):
            doc["phonetic"] = phonetique(e["mot"])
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


PRONONCIATION = "Prononciation (phonetic) déduite de l'écriture par scripts/phonetique.py : tons pas toujours notés, à vérifier."


def vide(d) -> bool:
    """Fiche « à définir » que personne n'a encore remplie."""
    return bool(d) and d.get("status") == "a_definir" and not any((s.get("definition_fr") or "").strip()
                                                                  for s in d.get("senses") or [])


ENTETE_VIDE = """# MOT SANS DÉFINITION, relevé dans la Bible {nom} de {editeur} par GunbleLangue (scripts/langue_bible.py).
# Tu connais ce mot ? Remplis definition_fr (et si tu peux definition_en, pos, domain, phonetic), puis propose une
# pull request. Les candidats ci-dessous (mots français et anglais des mêmes versets) ne sont que des indices.
# Une fois definition_fr rempli, le mot entre au dictionnaire comme « proposé » et ce fichier n'est plus réécrit.

"""


def ecrire_vides(code: str, nom: str, groupes: dict, al_fr: dict, al_en: dict, versets: Counter, source: str) -> tuple:
    """Une fiche « a_definir » pour chaque mot de la Bible qui n'a encore aucune entrée. Renvoie (écrites, retirées)."""
    dossier = ROOT / "data" / "langues" / code / "entries"
    charge = getattr(yaml, "CSafeLoader", yaml.SafeLoader)
    couverts, vides = set(), {}
    for p in sorted(dossier.glob("*.yaml")):
        d = yaml.load(p.read_text(encoding="utf-8"), charge) or {}
        k = sans_tons(d.get("headword") or "")
        if vide(d):
            vides[k] = (p, d)
        else:
            couverts.add(k)
    pris = {p.stem for p in dossier.glob("*.yaml")}
    ecrites, aujourdhui = 0, date.today().isoformat()
    for k, graphies in sorted(groupes.items()):
        if k in couverts or not k:
            continue
        p, ancien = vides.pop(k, (None, None))
        mot = graphies[0][0]
        if p is None:
            n = 1
            while f"{code}-{slug(mot)}-{n:03d}" in pris:
                n += 1
            p = dossier / f"{code}-{slug(mot)}-{n:03d}.yaml"
            pris.add(p.stem)
        forme = graphies[0][2]
        propre = any(np for _, _, _, np in graphies)
        indice = {"corpus": f"bible-{code}", "sense": 1, "verdict": "indice", "form": mot, "verses": versets[forme],
                  "candidates_fr": [f"{x} ({s:.2f}, {n})" for x, s, n in al_fr.get(forme, [])[:3]],
                  "candidates_en": [f"{x} ({s:.2f}, {n})" for x, s, n in al_en.get(forme, [])[:3]]}
        doc = {"id": p.stem, "language": code, "headword": mot, "headword_ascii": slug(mot).replace("-", " "),
               "pos": "nom_propre" if propre else None,
               "senses": [{"id": 1, "definition_fr": "", "definition_en": "", "domain": None, "examples": []}],
               "attested_forms": [{"form": g, "source": "bible", "count": n} for g, n, _, _ in graphies],
               "provenance": {"origin": "releve", "generator": "GunbleLangue", "assistant": "Claude Opus 5.5 (assistant pilote)",
                              "confidence": 0, "open_questions": ["Sens à trouver par un locuteur."] + ([] if propre else [PRONONCIATION]),
                              "evidence": [indice] if indice["candidates_fr"] or indice["candidates_en"] else []},
               "metadata": {"contributor": "Jules TODJINOU",
                            "source": f"Bible {nom} de {EDITEUR} ({source}) : formes et fréquences seulement",
                            "created_at": (ancien or {}).get("metadata", {}).get("created_at", aujourdhui),
                            "updated_at": aujourdhui, "version": 1, "reviewers": []},
               "status": "a_definir", "tags": [code, "sans-definition"] + (["nom-propre"] if propre else []),
               "phonetic": None if propre else phonetique(mot) or None}
        if ancien:
            doc["metadata"]["updated_at"] = ancien.get("metadata", {}).get("updated_at", aujourdhui)
            if doc == ancien:
                continue
            doc["metadata"]["updated_at"] = aujourdhui
        p.write_text(ENTETE_VIDE.format(nom=nom, editeur=EDITEUR) + yaml.safe_dump(doc, allow_unicode=True, sort_keys=False, width=120),
                     encoding="utf-8", newline="\n")
        ecrites += 1
    for p, _ in vides.values():      # mot couvert entre-temps par une entrée : la fiche vide n'a plus lieu d'être
        p.unlink()
    return ecrites, len(vides)


def dossiers(code: str, nom: str, freq: Counter, groupes: dict, al_fr: dict, inv_fr: dict, source: str):
    """Les mêmes dossiers que le gun (data/phonology, grammar, phrases, listes, avis, proposals), propres à la langue.
    Les fichiers écrits à la main ne sont jamais touchés ; seuls ceux marqués GÉNÉRÉ sont refaits."""
    import unicodedata as ud
    base = ROOT / "data" / "langues" / code

    def ecrire(chemin: str, texte: str, genere: bool):
        f = base / chemin
        f.parent.mkdir(parents=True, exist_ok=True)
        if f.exists() and (not genere or "GÉNÉRÉ" not in f.read_text(encoding="utf-8")[:300]):
            return
        f.write_text(texte, encoding="utf-8", newline="\n")

    # phonologie : lettres et diacritiques relevés dans la Bible
    lettres, marques = Counter(), Counter()
    for k, n in freq.items():
        for c in ud.normalize("NFD", k):
            (marques if ud.combining(c) else lettres)[c] += n
    total = sum(lettres.values())
    noms_marques = {"\u0300": "grave (ton bas)", "\u0301": "aigu (ton haut)", "\u0303": "tilde (nasale)",
                    "\u0302": "circonflexe", "\u030c": "caron", "\u0304": "macron"}
    ecrire("phonology/alphabet.md",
           f"<!-- GÉNÉRÉ par GunbleLangue (scripts/langue_bible.py) : relevé automatique, à relire. -->\n"
           f"# Lettres du {nom.lower()} dans la Bible de {EDITEUR}\n\n"
           f"Relevé sur {nombre(sum(freq.values()))} mots. Gunble ramène « ɑ » et « ɡ » (typographie de certaines Bibles) à a et g.\n\n"
           "| Lettre | Fréquence |\n|---|---|\n" +
           "".join(f"| {c} | {n / total:.2%} |\n" for c, n in sorted(lettres.items(), key=lambda x: -x[1]) if c.isalpha()) +
           "\n## Diacritiques\n\n| Signe | Nom | Occurrences |\n|---|---|---|\n" +
           "".join(f"| ◌{c} | {noms_marques.get(c, ud.name(c, '?').lower())} | {nombre(n)} |\n" for c, n in marques.most_common()) +
           "\nÀ compléter par un locuteur : voyelles, consonnes, tons, nasales, ordre alphabétique (comme data/phonology/ du gun).\n",
           True)
    # grammaire : les mots les plus fréquents (mots grammaticaux probables), point de départ
    top = sorted(((k, n) for k, n in freq.items() if n >= 500), key=lambda x: -x[1])[:60]
    ecrire("grammar/mots-frequents.md",
           f"<!-- GÉNÉRÉ par GunbleLangue : relevé automatique, à relire. -->\n# Mots les plus fréquents du {nom.lower()}\n\n"
           "Les mots qui reviennent le plus dans la Bible sont souvent grammaticaux (pronoms, marques de temps, liaisons). "
           "Les candidats français sont ceux des mêmes versets : des indices, pas des traductions.\n\n"
           "| Mot | Fréquence | Candidats français |\n|---|---|---|\n" +
           "".join(f"| {k} | {nombre(n)} | {', '.join(x for x, _, _ in al_fr.get(k, [])[:3])} |\n" for k, n in top), True)
    ecrire("grammar/grammaire.md",
           f"# Éléments de grammaire du {nom.lower()}\n\nÀ écrire par des locuteurs, sur le modèle de data/grammar/grammaire-goun.md :\n"
           "structure de la phrase, pronoms, temps et aspects, négation, pluriel, noms et classes, nombres.\n"
           "Voir grammar/mots-frequents.md pour les mots grammaticaux probables.\n", False)
    # listes : Swadesh, avec le meilleur candidat de la Bible pour chaque mot
    sw = yaml.safe_load((ROOT / "data" / "listes" / "swadesh.yaml").read_text(encoding="utf-8"))
    lignes = []
    for m in sw["mots"]:
        fr, en = m.split("|")[0].split(",")[0].strip(), m.split("|")[1].split(",")[0].strip()
        c = inv_fr.get(fr.lower())
        cand = f"{c[0][0]} ({c[0][1]:.2f}, {c[0][2]})" if c else ""
        lignes.append(f'  - {{fr: "{fr}", en: "{en}", {code}: "", candidat: "{cand}"}}\n')
    ecrire("listes/swadesh.yaml",
           f"# GÉNÉRÉ par GunbleLangue : liste de Swadesh ({len(lignes)} mots de base) pour le {nom.lower()}.\n"
           f"# « candidat » : le mot de la Bible le plus lié au mot français (indice). Remplir « {code} » après vérification,\n"
           "# puis retirer « GÉNÉRÉ » de la première ligne pour que le fichier ne soit plus refait.\n\n"
           f"liste: swadesh\nlangue: {code}\nmots:\n" + "".join(lignes), True)
    for d, texte in (("phrases", "Expressions et phrases, une par fichier YAML, au format de data/phrases/ du gun "
                                 "(id, type, la phrase, sa traduction, mot à mot)."),
                     ("avis", "Avis et décisions des relecteurs, au format de data/avis/ du gun."),
                     ("proposals", "Lots de propositions à relire, au format de data/proposals/ du gun.")):
        ecrire(f"{d}/README.md", f"# {d}\n\n{texte}\n", False)
    ecrire("README.md",
           f"# {nom} ({code})\n\nMême organisation que le gun (data/), pour le {nom.lower()} :\n\n"
           "| Dossier | Contenu |\n|---|---|\n"
           "| entries/ | une entrée YAML par mot ; `a_definir` : mot de la Bible encore sans sens, à remplir |\n"
           "| phonology/ | lettres, diacritiques, tons |\n| grammar/ | grammaire, mots fréquents |\n"
           "| phrases/ | expressions et phrases |\n| listes/ | Swadesh et listes de mots à collecter |\n"
           "| avis/, proposals/ | décisions des relecteurs, lots à relire |\n"
           "| formes.tsv, alignement.tsv | tous les mots de la Bible, et leurs candidats français et anglais |\n"
           "| wiktionnaire.json | mots relevés au Wiktionnaire |\n\n"
           f"Source : Bible {nom} de {EDITEUR} ({source}), sous droits : son texte n'est jamais publié ici, seulement des formes, "
           "des fréquences et des correspondances. Les domaines sont ceux du gun (data/domains/).\n\n"
           "Contribuer : ouvrir un fichier de entries/, remplir le sens, proposer une pull request ; ou répondre dans "
           "l'application Gunble (Vérifier, Questions).\n", False)


def nombre(n: int) -> str:
    return f"{n:,}".replace(",", " ")


def correspondances_gun() -> tuple:
    """Paires français / anglais du dictionnaire gun (data/entries), les relues l'emportant."""
    charge = getattr(yaml, "CSafeLoader", yaml.SafeLoader)
    rang = {"validated": 3, "review": 2, "proposed": 1}
    fe, ef = {}, {}
    docs = [yaml.load(p.read_text(encoding="utf-8"), charge) or {} for p in sorted((ROOT / "data" / "entries").glob("*.yaml"))]
    for d in sorted(docs, key=lambda d: rang.get(d.get("status"), 0)):
        for s in d.get("senses") or []:
            fr, en = (s.get("definition_fr") or "").strip(), (s.get("definition_en") or "").strip()
            if fr and en:
                fe[fr.lower()], ef[en.lower()] = en, fr
    return fe, ef


def traduire(texte: str, dico: dict, al: dict, inv: dict) -> str:
    """« papa, père » -> « father » : le dictionnaire gun d'abord, puis Louis Segond <-> King James (mot à mot,
    correspondance réciproque seulement)."""
    t = texte.strip()
    if t.lower() in dico:
        return dico[t.lower()]
    sortie = []
    for morceau in re.split(r"[;,]", t):
        q = morceau.strip().lower()
        if not q:
            continue
        if q in dico:
            sortie.append(dico[q])
            continue
        q = re.sub(r"^(le|la|les|l'|un|une|the|a|an|to) ", "", q)
        if " " in q or "(" in q:
            continue
        c = al.get(q)
        if c and c[0][1] >= 0.4 and c[0][2] >= 3 and inv.get(c[0][0]) and inv[c[0][0]][0][0] == q:
            sortie.append(c[0][0])
    return ", ".join(dict.fromkeys(sortie))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("code")
    ap.add_argument("--bible", type=Path, required=True)
    ap.add_argument("--lsg", type=Path, default=Path("M:/bible/data/LSG"))
    ap.add_argument("--kjv", type=Path, default=Path("M:/bible/data/KJV"))
    ap.add_argument("--nom", default="")
    ap.add_argument("--editeur", default="la SIM", help="éditeur de la Bible, pour les mentions (« l'Alliance biblique du Togo »)")
    a = ap.parse_args()
    global EDITEUR
    EDITEUR = a.editeur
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

    # un sens connu dans une seule langue : on cherche l'autre (père -> father)
    gun_fe, gun_ef = correspondances_gun()
    refs_fe = communs(lsg, kjv)
    al_fe, al_ef = aligner(tok_fr, tok_en, refs_fe, min_n=3, top=3), aligner(tok_en, tok_fr, refs_fe, min_n=3, top=3)
    for e in liste:
        for s in e["sens"]:
            if e["categorie"] == "nom_propre":
                continue
            if s.get("fr") and not s.get("en"):
                en = traduire(s["fr"], gun_fe, al_fe, al_ef)
                if en:
                    s["en"] = en
                    e["traduit"] = "anglais"
            elif s.get("en") and (not s.get("fr") or s["fr"] == s["en"]):
                fr = traduire(s["en"], gun_ef, al_ef, al_fe)
                if fr:
                    s["fr"] = fr
                    e["traduit"] = "français"
            if not s.get("fr"):
                s["fr"] = s.get("en", "")       # sans traduction trouvée : l'anglais en attendant

    def candidats(al, k):
        return [f"{x} ({d:.2f}, {n})" for x, d, n in al.get(k, [])[:3]]

    for e in liste:
        ev = []
        if "preuve" in e:
            k = e["preuve"]["forme"]
            ev.append({"corpus": f"bible-{a.code}", "sense": 1, "verdict": "a_verifier", "form": e["mot"],
                       "verses": versets[k], "dice": e["preuve"]["dice"],
                       "candidates_fr": candidats(al_fr, k), "candidates_en": candidats(al_en, k)})
        if "wiktionnaire" in e:
            ev.append({"sense": 1, **e["wiktionnaire"]})
        if "traduit" in e:
            ev.append({"corpus": "traduction", "sense": 1, "verdict": "a_verifier",
                       "note": f"Sens {e['traduit']} déduit de l'autre langue : dictionnaire gun relu, sinon Louis Segond ↔ King James."})
        e["evidence"] = ev
        e["confiance"] = round(min(0.9, e["preuve"]["dice"]) if "preuve" in e else 0.7, 2)
        e["origine"] = "alignement" if "preuve" in e else "wiktionnaire"
    n_yaml = ecrire_entrees(a.code, a.nom, liste, meta_bible.get("source", ""))
    # tous les autres mots de la Bible : une fiche à remplir chacun
    groupes = defaultdict(list)
    for k in freq:
        groupes[sans_tons(k)].append((jolie(k), freq[k], k, k in nom))
    for g in groupes.values():
        g.sort(key=lambda x: (-x[1], x[0]))
    n_vides, n_retires = ecrire_vides(a.code, a.nom, groupes, al_fr, al_en, versets, meta_bible.get("source", ""))
    dossiers(a.code, a.nom, freq, groupes, al_fr, inv_fr, meta_bible.get("source", ""))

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
            "source": meta_bible.get("source"), "editeur": EDITEUR, "licence_source": f"Bible de {EDITEUR}, sous droits : texte jamais publié, "
            "seulement des formes, fréquences et correspondances", "versets": len(bib), "versets_alignes_fr": len(refs_fr),
            "versets_alignes_en": len(refs_en), "formes": len(freq), "noms_propres": sum(e["categorie"] == "nom_propre" for e in liste),
            "entrees": len(liste), "fichiers_ecrits": n_yaml, "fiches_a_definir_ecrites": n_vides,
            "fiches_a_definir_retirees": n_retires,
            "par_domaine": dict(Counter(s.get("domaine") or "autre" for e in liste for s in e["sens"] if e["categorie"] != "nom_propre"))}
    (sortie / "meta.json").write_text(json.dumps(meta, ensure_ascii=False, indent=1) + "\n", encoding="utf-8", newline="\n")
    print(f"[OK] {a.code} : {len(freq)} formes, {meta['noms_propres']} noms propres, {len(liste) - meta['noms_propres']} mots "
          f"({meta['par_domaine']}) -> {sortie.relative_to(ROOT).as_posix()}")


if __name__ == "__main__":
    main()
