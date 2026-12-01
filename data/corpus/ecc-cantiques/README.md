# Corpus ECC-Cantiques (GOUN)

Données **dérivées automatiquement** des cantiques goun du dépôt
[ecc-cantiques](https://github.com/jules-mahounou/ecc-cantiques).
Ne pas modifier à la main : régénérer avec

```bash
python scripts/extract_ecc_corpus.py --ecc ../ecc-cantiques
```

Rien n'est inventé ici. Chaque forme et chaque vers est **attesté** et porte sa référence.
C'est la couche « preuve » sur laquelle s'appuient les propositions d'entrées
(`data/entries/`) et de phrases (`data/phrases/`).

## Fichiers

| Fichier | Contenu |
|---|---|
| `vers.jsonl` | Un vers par ligne : référence, texte original, tokens, refrain ou non |
| `formes.tsv` | Fréquence de chaque forme, nombre de cantiques, forme normalisée proposée, premier exemple |
| `concordance.json` | Pour chaque forme, la liste des vers où elle apparaît |
| `variantes.tsv` | Formes qui ne diffèrent que par les diacritiques (`wiwe` / `wiwé`, `we` / `wẹ`) : à trancher par des locuteurs |
| `meta.json` | Commit ECC source, date, compteurs, doublons écartés |

## Références

Format : `<id_cantique>#<bloc>.<ligne>` (ex : `goun_46#1.1` = cantique goun 46, 1er bloc, 1re ligne).
Un bloc est une strophe ou un refrain, numéroté à partir de 1 dans l'ordre du fichier.

## Règles d'extraction

- Ignorés (structure, pas des paroles) : numéros de strophe (`1.`), `(Niṣẹ)`, `(bis)`, `(3fois)`, lignes de sol-fa.
- `Bẹji:` marque un refrain : le préfixe est retiré, les vers sont marqués `"refrain": true`.
- Élisions séparées : `n'dopẹ` → `n'` + `dopẹ` ; `'To` → `to` (voyelle initiale élidée).
- Cantiques en double (même texte) : un seul est gardé, voir `meta.json`.
- `forme_normalisee` est une **proposition** mécanique (`ẹ → ɛ`, `ọ → ɔ`). Elle ne restitue ni les tons ni les élisions.

## Limites connues

- L'orthographe des cantiques est l'orthographe d'église (influence yoruba), avec peu de tons et des tons irréguliers.
- Le vocabulaire est très marqué par le registre religieux.
- Les numéros ne sont pas toujours alignés d'une langue à l'autre (ex : `goun_46` ↔ `francais_46bis`).
