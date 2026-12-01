# Corpus Bible gun 1923 (BWL23) — données dérivées

Ce dossier est produit par `scripts/align_bible.py` à partir de trois bibles alignées verset par verset :

- **Gun :** *Biblu Wiwe Lọ 1923* (© Bible Society of Benin and Bible Society of Nigeria, 1923).
- **Français :** Louis Segond 1910 (domaine public).
- **Anglais :** King James Version (domaine public).

**Aucun texte biblique intégral n'est publié ici.** Le dossier ne contient que des formes, des fréquences, des scores et des références de versets. Le texte source reste en local, hors de ce dépôt (voir `../bible`).

```bash
python scripts/align_bible.py --bible-dir ../bible/data
```

## Fichiers

| Fichier | Contenu |
|---|---|
| `lexique-aligne.tsv` | Pour chaque mot gun, les 5 meilleurs candidats en français et en anglais, sous la forme `mot (score, nb de versets communs)` |
| `formes.tsv` | Fréquence des formes gun (avec tons), forme de base gunble, squelette |
| `variantes-tonales.tsv` | Formes qui ne diffèrent que par les tons ou les points souscrits |
| `pont-cantiques.tsv` | Formes des cantiques (sans tons) reliées aux formes bibliques (avec tons) |
| `verification-<lot>.tsv` / `.json` | Chaque sens d'un lot confronté à l'alignement : `confirme`, `a_verifier` ou `absent_bible` |
| `noms-propres.tsv` | Noms propres repérés par GunbleHarvester (forme gun ↔ nom français / anglais), mis de côté pour le dictionnaire |
| `concordance.json` | Pour chaque forme, la liste des références de versets (sans texte) |
| `meta.json` | Versions utilisées, compteurs, chapitres écartés |

## Lire un score

Le score de Dice vaut `2 × versets communs / (versets du mot gun + versets du mot cible)`.
- **Proche de 1 :** les deux mots apparaissent presque toujours ensemble (`jiwheyẹwhe` ↔ `dieu` 0.96).
- **Mots grammaticaux** (`lẹ`, `po`, `sọ`) : ils s'alignent sur d'autres mots grammaticaux très fréquents (`et`, `de`). Le score est alors peu informatif.
- **Mots rares** (moins de 5 versets) : résultats fragiles.

C'est une preuve statistique, pas une traduction. La validation reste celle des locuteurs.

Pour un lot récolté dans la Bible (ex : `bible-lot-02`), le sens proposé vient de l'alignement lui-même. Le verdict
`confirme` y est donc attendu : il ne remplace pas une vérification indépendante.

## Extraits dans les entrées

Les entrées du dictionnaire peuvent citer de **courts extraits** de la Bible gun, toujours avec leur référence :
- un verset de 9 mots au plus, cité en entier avec sa traduction Louis Segond et King James (domaine public) ;
- sinon, une fenêtre de quelques mots autour du mot étudié, sans traduction.

Les chapitres dont le nombre de versets diffère entre deux versions sont écartés (voir `meta.json`), pour éviter d'aligner de mauvais versets.
