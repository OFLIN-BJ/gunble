# Phonologie et Alphabet de la Langue GOUN
# Gunble — Dictionnaire GOUN du Bénin

> Version de référence : 0.1 — Août 2026
> Statut : Document de travail

---

## 1. Présentation de la langue GOUN

Le **GOUN** (aussi écrit GUN ou GUN-GBE) est une langue de la famille Gbe,
sous-groupe des langues Kwa (Niger-Congo). Il est principalement parlé dans le
département de l'**Ouémé**, au Bénin, notamment à Porto-Novo, Adjarra, Adjohoun,
Avrankou, Dangbo, Sèmè-Podji.

La langue est très proche du **Fon** (dont certains linguistes la considèrent un
dialecte) et du **Wémè**. Elle est mutuellement intelligible avec le Fon à environ
85–90%.

**Nombre de locuteurs estimés** : 200 000 – 500 000 (estimation 2020)

---

## 2. Système de tons

Le GOUN est une **langue à tons lexicaux**. Le ton fait partie intégrante du mot :
deux mots phonétiquement proches peuvent avoir des sens entièrement différents selon
leur ton.

### 2.1 Tons de base

| Ton | Notation | Diacritique | Exemple | Signification |
|-----|----------|-------------|---------|---------------|
| Haut (H) | H | accent aigu ´ | `jí` | monter |
| Bas (B) | B | accent grave ` | `jì` | descendre |
| Moyen (M) | M | macron ¯ ou rien | `ji` | aller (variante) |

### 2.2 Tons modulés

| Ton | Notation | Exemple | Note |
|-----|----------|---------|------|
| Montant (BH) | BH | `jǐ` | rare, surtout en liaison |
| Descendant (HB) | HB | `jî` | fréquent en final de syntagme |

### 2.3 Règles de notation des tons

- **Obligatoire** : noter le ton sur chaque syllabe dans les entrées du dictionnaire
- En cas de neutralisation tonale (sandhi), noter le ton de base + annoter en `usage_note`
- Le ton haut sur voyelle courte : `á, é, í, ó, ú, ɛ́, ɔ́`
- Le ton bas : `à, è, ì, ò, ù, ɛ̀, ɔ̀`

---

## 3. Inventaire phonémique

### 3.1 Voyelles orales

| Graphème | IPA | Description | Exemple GOUN | Sens |
|----------|-----|-------------|--------------|------|
| a | /a/ | Voyelle ouverte centrale | `atín` | arbre |
| e | /e/ | Voyelle mi-fermée antérieure | `ewé` | feuille |
| ɛ | /ɛ/ | Voyelle mi-ouverte antérieure | `ɛ̀n` | non |
| i | /i/ | Voyelle fermée antérieure | `ìdó` | eau |
| o | /o/ | Voyelle mi-fermée postérieure | `ólò` | huile |
| ɔ | /ɔ/ | Voyelle mi-ouverte postérieure | `ɔ̀` | il/elle |
| u | /u/ | Voyelle fermée postérieure | `ùn` | moi |

### 3.2 Voyelles nasales

| Graphème | IPA | Exemple GOUN | Sens |
|----------|-----|--------------|------|
| an | /ã/ | `àn` | toi (sujet) |
| en | /ẽ/ | `ɛ̃n` | oui |
| in | /ĩ/ | — | |
| on | /ɔ̃/ | `òn` | eux/elles |
| un | /ũ/ | `ùn` | moi |

### 3.3 Consonnes

| Graphème | IPA | Description | Exemple GOUN | Sens |
|----------|-----|-------------|--------------|------|
| b | /b/ | Occlusive bilabiale voisée | `bó` | venir |
| d | /d/ | Occlusive alvéolaire voisée | `dò` | mettre |
| ɖ | /ɖ/ | Occlusive rétroflexe voisée | `ɖò` | être à |
| f | /f/ | Fricative labiodentale non voisée | `fí` | souffler |
| g | /g/ | Occlusive vélaire voisée | `gàn` | long |
| gb | /g͡b/ | **Occlusive labialo-vélaire voisée** ⚠️ | `gbɛ` | voix |
| h | /h/ | Fricative glottale | `hùn` | porte |
| j | /d͡ʒ/ | Affriquée palato-alvéolaire | `jì` | descendre |
| k | /k/ | Occlusive vélaire non voisée | `kɔ̀` | cou |
| kp | /k͡p/ | **Occlusive labialo-vélaire non voisée** ⚠️ | `kpó` | voir |
| l | /l/ | Latérale alvéolaire | `lɛ̀` | PL (pluriel) |
| m | /m/ | Nasale bilabiale | `mì` | vous |
| n | /n/ | Nasale alvéolaire | `nɔ̀` | rester |
| ŋ | /ŋ/ | Nasale vélaire | `ŋɔ̀` | bouche |
| p | /p/ | Occlusive bilabiale non voisée | — | (rare) |
| r | /r/ | Battue alvéolaire | `ró` | (onomat.) |
| s | /s/ | Fricative alvéolaire non voisée | `só` | courir |
| t | /t/ | Occlusive alvéolaire non voisée | `tɔ̀` | père |
| v | /v/ | Fricative labiodentale voisée | `vì` | enfant |
| w | /w/ | Semi-voyelle labio-vélaire | `wɛ̀` | COP (copule) |
| x | /x/ | Fricative vélaire non voisée | `xó` | parler |
| y | /j/ | Semi-voyelle palatale | `yì` | aller |
| z | /z/ | Fricative alvéolaire voisée | `zò` | courir vite |

> ⚠️ **`gb` et `kp`** sont des phonèmes à part entière, pas des séquences de deux consonnes.
> Ils sont caractéristiques des langues Gbe et doivent être traités comme des graphèmes uniques.

---

## 4. Structure syllabique

Le GOUN a des syllabes de type **CV** (Consonne + Voyelle) principalement.

- Structure de base : **CV** — `bó`, `jì`, `kpó`
- Syllabes à voyelle nasale : **CVN** — `bòn`, `gàn`
- Syllabe sur nasale seule : **N** — `m̀`, `ŋ̀` (rare)
- Pas de groupes consonantiques en attaque, sauf `gb` et `kp` (phonèmes uniques)

---

## 5. Processus phonologiques

### 5.1 Harmonie vocalique
Le GOUN présente une forme d'harmonie de la qualité vocalique : les suffixes
s'harmonisent avec la voyelle du radical ([+ATR] / [-ATR]).

### 5.2 Sandhi tonal
En liaison syntagmatique, des changements de ton surviennent :
- Un ton Bas peut monter à Moyen devant un Haut suivant
- Ces modifications doivent être notées dans `usage_note` des exemples

### 5.3 Élision vocalique
Certaines voyelles finales s'élident en parole rapide. La forme de citation
(forme du dictionnaire) conserve la voyelle.

---

## 6. Conventions orthographiques du dictionnaire Gunble

1. **Forme de citation** : toujours avec tons et voyelles non élidées
2. **Diacritiques** : utiliser l'encodage Unicode canonique (NFD ou NFC — choisir NFC)
3. **Graphèmes spéciaux** : `ɛ`, `ɔ`, `ɖ`, `ŋ`, `gb`, `kp` — jamais de substituts ASCII
4. **Ordre alphabétique** : voir `/data/phonology/alphabetical_order.md`
5. **Voyelles nasales** : notées avec le graphème + `n` (ex: `an`, `en`, `on`, `un`)

---

## 7. Références

- Capo, Hounkpati B.C. (1991). *A Comparative Phonology of Gbe*. Foris / Garome.
- Fandohan, A.B. (2010). *Grammaire du Goun*. Université d'Abomey-Calavi.
- WALS Online — Gbe languages : https://wals.info
- Ethnologue — Gun-Gbe : https://www.ethnologue.com/language/guw
