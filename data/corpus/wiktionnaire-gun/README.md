# Wiktionnaire gun — données dérivées

Produit par `scripts/wiktionnaire.py` (GunbleWiktionnaire) à partir des entrées gun du
[Wiktionnaire anglais](https://en.wiktionary.org/wiki/Category:Gun_language), extraites par
[kaikki.org](https://kaikki.org/dictionary/Gun/index.html).

**Licence des données d'origine : CC BY-SA 4.0.** Auteurs : les contributeurs du Wiktionnaire. Les définitions ont été
traduites en français ; les mots, prononciations et étymologies viennent du Wiktionnaire.

| Fichier | Contenu |
|---|---|
| `mots.json` | Mots, graphies d'un même mot réunies (Bénin : x, ɖ ; Nigeria : h, d) |
| `traductions.yaml` | Traduction française de chaque mot nouveau, ou entrée qu'il confirme (`confirme`) ou contredit (`compare`) |
| `accords.json` | Confirmations et désaccords, appliqués par GunbleGenerator (preuve indépendante, prononciation) |
| `a-comparer.tsv` | Même graphie, sens différent : homonymes ou désaccords |

**Prononciations :** celles dont tous les tons sont moyens sont écartées, car c'est une valeur par défaut du Wiktionnaire.
Une prononciation n'est reprise que si l'entrée n'a qu'un sens et que le Wiktionnaire n'en donne qu'une.
