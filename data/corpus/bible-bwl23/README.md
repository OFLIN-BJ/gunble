# Corpus Bible gun 1923 (BWL23) — données dérivées

Ce dossier est produit par `scripts/align_bible.py` à partir de trois bibles alignées verset par verset :

- **Gun :** *Biblu Wiwe Lọ 1923* (© Bible Society of Benin and Bible Society of Nigeria, 1923).
- **Français :** Louis Segond 1910 (domaine public).
- **Anglais :** King James Version (domaine public).

**Aucun texte biblique n'est publié ici.** Le dossier ne contient que des formes, des fréquences, des scores et des références de versets. Le texte source reste en local, hors de ce dépôt (voir `../bible`).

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
| `verification-lot-01.tsv` / `.json` | Chaque sens du lot 1 confronté à l'alignement : `confirme`, `a_verifier` ou `absent_bible` |
| `concordance.json` | Pour chaque forme, la liste des références de versets (sans texte) |
| `meta.json` | Versions utilisées, compteurs, chapitres écartés |

## Lire un score

Le score de Dice vaut `2 × versets communs / (versets du mot gun + versets du mot cible)`.
- **Proche de 1 :** les deux mots apparaissent presque toujours ensemble (`jiwheyẹwhe` ↔ `dieu` 0.96).
- **Mots grammaticaux** (`lẹ`, `po`, `sọ`) : ils s'alignent sur d'autres mots grammaticaux très fréquents (`et`, `de`). Le score est alors peu informatif.
- **Mots rares** (moins de 5 versets) : résultats fragiles.

C'est une preuve statistique, pas une traduction. La validation reste celle des locuteurs.

Les chapitres dont le nombre de versets diffère entre deux versions sont écartés (voir `meta.json`), pour éviter d'aligner de mauvais versets.
