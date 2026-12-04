# Gunble — Dictionnaire Numérique de la langue GOUN

**Gunble** est un projet open-source visant à créer un dictionnaire numérique complet, structuré et évolutif de la langue GOUN du Bénin (Gun-Gbe).

##  Objectifs du projet

- Documenter le vocabulaire GOUN avec précision (tons, phonétique, étymologie).
- Offrir une source de données structurée (JSON/YAML) interopérable.
- Servir de base pour des applications futures (API, site web, outils NLP).

## 📁 Architecture des données

Les données sont la source de vérité du projet. Elles sont stockées au format YAML pour être lisibles par les humains tout en étant structurées pour les machines.

- `data/entries/` : Contient les mots du dictionnaire (1 fichier = 1 entrée).
- `data/phrases/` : Expressions, phrases, vers et proverbes avec traduction et découpage mot à mot (`schema/phrase.schema.json`).
- `data/proposals/` : Lots de propositions (hypothèses IA/contributeurs) qui servent à générer des entrées `proposed`.
- `data/corpus/` : Corpus attestés extraits automatiquement (ex : cantiques ECC). Couche « preuve », ne pas éditer à la main.
- `data/domains/` : Taxonomie des domaines lexicaux (ex: anatomie, cuisine).
- `data/grammar/` : Documentation sur les règles grammaticales.
- `data/phonology/` : Documentation sur les tons et l'alphabet.
- `schema/` : Schéma de validation JSON Schema (`entry.schema.json`).
- `scripts/` : Outils Python pour manipuler et valider les données.

## 🔎 Propositions et validation citoyenne

Le dictionnaire accepte des **propositions** (générées par IA, par script ou par un contributeur) qui ne sont pas encore vérifiées.
Elles portent `status: proposed` et un bloc `provenance` obligatoire (origine, références corpus, confiance, questions ouvertes).
Elles ne deviennent `validated` qu'après vérification par des locuteurs.

| Statut | Signification |
|---|---|
| `proposed` | Proposition automatique ou IA, à vérifier |
| `draft` | Brouillon rédigé par un humain |
| `review` | En relecture |
| `validated` | Vérifié par des locuteurs |
| `deprecated` | Retiré |

### Chaîne de production des propositions

```bash
# 1. Corpus attesté (preuves) : formes, fréquences, vers, concordance
python scripts/extract_ecc_corpus.py --ecc ../ecc-cantiques

# 2. Entrées proposées : hypothèses (data/proposals/*.yaml) + preuves du corpus
python scripts/build_proposed_entries.py data/proposals/ecc-lot-01.yaml           # crée les nouvelles
python scripts/build_proposed_entries.py data/proposals/ecc-lot-01.yaml --update  # régénère les `proposed`

# 3. Validation
python scripts/validate_entries.py
```

Pour un lot récolté dans la Bible (texte local dans `../bible`, voir `data/corpus/bible-bwl23/README.md`) :

```bash
python scripts/align_bible.py                                         # lexique aligné gun / français / anglais
python scripts/harvest_bible.py --lot bible-lot-02                    # brouillon + relecture (bible-lot-02-relecture.yaml)
python scripts/align_bible.py --lot data/proposals/bible-lot-02.yaml  # preuves par sens
python scripts/build_proposed_entries.py data/proposals/bible-lot-02.yaml
```

Pour un lot construit à partir de listes de mots français (`data/listes/*.yaml`) :

```bash
python scripts/find_gun.py --lot vie-courante-lot-04                 # brouillon + relecture (vie-courante-lot-04-relecture.yaml)
python scripts/align_bible.py --lot data/proposals/vie-courante-lot-04.yaml
python scripts/build_proposed_entries.py data/proposals/vie-courante-lot-04.yaml
```

Les mots sans équivalent fiable vont dans [data/listes/A_COLLECTER.md](data/listes/A_COLLECTER.md) : ce sont les questions
à poser en priorité aux locuteurs.

Les exemples bibliques sont de **courts extraits** : un verset de 9 mots au plus (avec la Louis Segond et la King James,
du domaine public), ou une fenêtre de quelques mots autour du mot, toujours avec sa référence.

- `data/proposals/` : les hypothèses, en format compact (sens, catégorie, confiance, questions).
- Le générateur ne réécrit que les entrées de son lot en statut `proposed` ou `review`. Il ne touche jamais une entrée
  `draft`, `validated` ou `deprecated`.
- **Un locuteur corrige un sens ?** La bonne méthode est de l'écrire dans le lot (ou dans le fichier `*-relecture.yaml`)
  avec `status: review`, `reviewers: [...]` et une `note`, puis de régénérer. Les nouveaux mots apportés par un locuteur
  vont dans un lot de contributions (ex : `data/proposals/locuteur-01.yaml`, avec `origin: contributeur`).
- **Vous corrigez une entrée directement dans son fichier ?** Passez son statut à `draft` : elle sera alors protégée.
- **Où en est le dictionnaire ?** `python scripts/stats.py` met à jour [STATS.md](STATS.md).

## 🛠️ Contribuer

### Ajouter une entrée

1. Copiez le modèle existant dans `data/entries/`.
2. Nommez le fichier avec l'ID du mot (ex: `goun-mot-001.yaml`).
3. Remplissez les champs en respectant le schéma de validation.
4. Assurez-vous d'indiquer les tons correctement (ex: `á`, `à`, `a`).

### Valider les entrées

Pour vérifier que vos entrées respectent le schéma officiel, exécutez le script Python :

```bash
# Nécessite Python 3 avec les packages : pip install pyyaml jsonschema
python scripts/validate_entries.py
```

## 📖 Documentation Linguistique

Avant de contribuer, il est fortement recommandé de lire la documentation :
- [Phonologie et Tons](data/phonology/phonologie-goun.md)
- [Grammaire GOUN](data/grammar/grammaire-goun.md)

## 🤝 Validation par la communauté OFLIN

Les réponses de l'application arrivent dans une base Supabase. Chaque nuit, GunbleOFLIN (`scripts/oflin.py`,
atelier `.github/workflows/oflin.yml`) les compte et décide, une voix par téléphone, les tons ne comptant pas :

| État | Règle |
|---|---|
| en attente | un mot nouveau proposé par une seule personne : il est montré aux autres dans Vérifier |
| proposé | au moins 2 voix pour, plus de pour que de contre : le mot nouveau entre dans le dictionnaire |
| validé | au moins 3 voix, dont 80 % pour |
| discuté | au moins 2 voix contre, sans validation : à trancher ([data/communaute/a-trancher.md](data/communaute/a-trancher.md)) |
| relu | un téléphone relecteur (secret `OFLIN_RELECTEURS`) a dit juste : son avis l'emporte toujours |

Le résultat (`data/communaute/etat.json`, sans aucun identifiant de téléphone) est publié dans le bloc `communaute` de
`dictionnaire.json` : l'application y lit les mots à faire vérifier et l'état des réponses de chacun.

## 🔌 API

Des fichiers JSON, sans serveur ni inscription :

| Fichier | Contenu |
|---|---|
| [`meta.json`](https://cdn.jsdelivr.net/gh/OFLIN-BJ/gunble@main/dist/v1/meta.json) | version, date, empreintes : à lire en premier |
| `dictionnaire.json` | entrées et expressions |
| `a-collecter.json`, `a-expliquer.json` | questions à poser aux locuteurs |

Mise à jour : `python scripts/export_page.py && python scripts/api.py`. Application : `gunble-android`.

## 📚 Sources externes

- **Wiktionnaire** (entrées gun, via kaikki.org) et **Wikipédia en gun** : CC BY-SA 4.0, voir
  [wiktionnaire-gun](data/corpus/wiktionnaire-gun/README.md) et [wikipedia-gun](data/corpus/wikipedia-gun/README.md).
- **Bible gun 1923** : © Bible Society of Benin and Bible Society of Nigeria, voir [bible-bwl23](data/corpus/bible-bwl23/README.md).
- **Louis Segond 1910** et **King James** : domaine public (via eBible.org).

## ⚖️ Licence

Données : **CC BY-SA 4.0**. Scripts et page : **MIT**. Les extraits de la Bible gun 1923 ne sont pas couverts. Voir [LICENSE.md](LICENSE.md).

## 👤 Auteur

Projet initié et mené par **Jules TODJINOU** — julestodjinou1@gmail.com

**Assistant pilote :** Claude Opus (Anthropic).

### Outils Gunble

| Outil | Script | Rôle |
|---|---|---|
| **GunbleTokenizer** | `scripts/extract_ecc_corpus.py` | Extrait des cantiques un corpus attesté (vers, formes, fréquences, concordance) |
| **GunbleAligner** | `scripts/align_bible.py` | Aligne la Bible gun avec le français et l'anglais, et vérifie les propositions |
| **GunbleHarvester** | `scripts/harvest_bible.py` | Récolte dans la Bible alignée les mots absents du dictionnaire et prépare un brouillon de lot |
| **GunbleGenerator** | `scripts/build_proposed_entries.py` | Génère les entrées `proposed` à partir des lots d'hypothèses et des preuves |
| **GunbleFinder** | `scripts/find_gun.py` | Part de listes de mots français (Swadesh, vie courante) et cherche l'équivalent gun ; produit la liste des mots à collecter |
| **GunbleAvis** | `scripts/avis.py` | Importe les réponses de la page Relecture (`data/avis/`) ; GunbleGenerator les applique à chaque génération |
| **GunbleExport** | `scripts/export_page.py` | Prépare les données de la page Relecture |
| **GunbleWiktionnaire** | `scripts/wiktionnaire.py` | Compare le dictionnaire au Wiktionnaire gun : confirmations, prononciations, mots nouveaux |
| **GunbleWikipedia** | `scripts/wikipedia.py` | Vocabulaire actuel de la Wikipédia en gun : titres traduits, mots à expliquer |
| **GunbleAPI** | `scripts/api.py` | Produit l'API JSON publique (`dist/v1/`), sans les extraits de la Bible gun |
| **GunbleOFLIN** | `scripts/oflin.py` | Chaque nuit : relève les réponses de l'application (base Supabase), décide par accord entre locuteurs du statut des mots, republie le dictionnaire |
| **GunbleSceau** | `scripts/sceller.py` | Vérifie et scelle `dist/v1/app.json`, le récepteur de l'application : langues, annonces, boutons et pages sans nouvel APK ([docs/recepteur.md](docs/recepteur.md)) |
| **GunbleLangue** | `scripts/langue_bible.py` | Autres langues (bariba, ditammari…) : aligne leur Bible avec Louis Segond et la King James, écrit une entrée YAML par mot dans `data/langues/<code>/entries/` (même format que le gun) ; `api.py` les compile dans `dist/v1/<code>/` |
| **GunbleWiktionnaire (langues)** | `scripts/wiktionnaire_langue.py` | Relève les mots d'une langue sur le Wiktionnaire français et anglais (`data/langues/<code>/wiktionnaire.json`) |
| **GunbleStats** | `scripts/stats.py` | Fait le point : volume, statuts, domaines, preuves, couverture des corpus ([STATS.md](STATS.md)) |

Chaque entrée proposée indique l'outil qui l'a produite (`provenance.generator`) et l'assistant
qui a aidé à la rédiger (`provenance.assistant`).
