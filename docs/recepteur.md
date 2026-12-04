# Le récepteur de l'application (`dist/v1/app.json`)

L'application Gunble lit ce fichier au lancement : il décide des langues proposées, de quelques textes, des annonces,
de boutons et de pages entières, **sans nouvel APK**. Il ne contient jamais de code : l'application assemble seulement
des briques qu'elle connaît déjà, et un bouton ne peut faire que les actions de la liste ci-dessous.

## Modifier et publier

1. Modifier `dist/v1/app.json`.
2. `python scripts/sceller.py` : vérifie le fichier, augmente `version`, le signe (`dist/v1/app.json.sig`).
   La clé privée reste sur l'ordinateur d'OFLIN (`~/gunble-cle/config-ec.pem`) ; sans elle, rien ne peut être scellé.
3. Envoyer sur `main` : l'atelier « Récepteur » vérifie le sceau et vide le cache. Les téléphones le reçoivent au
   lancement suivant. Un fichier mal scellé ou plus ancien est ignoré.

## Contenu

| Clé | Rôle |
|---|---|
| `version` | nombre entier qui augmente à chaque publication (fait par `sceller.py`) |
| `langues` | `code` (ISO 639-3), `nom`, `local`, `dossier` (sous `dist/v1/`), `accroche`, `prete`, `lettres` (clavier), `recherche` (lettres confondues, dans l'ordre : `[["ɛ","e"], …]`) |
| `textes` | `accueil.texte` (avec `{mots}`, `{sans_definition}`, `{langue}`), `accueil.bouton`, `reglages.apropos` et `reglages.donnees` (avec `{version}`, `{langue}`) |
| `annonces` | `id`, `titre`, `texte`, `bouton`, `jusqua` (aaaa-mm-jj), `pages` (`accueil`, `reglages`, `profil`), `langues` ; fermée d'une croix, une annonce ne revient pas |
| `emplacements` | briques ajoutées à `accueil`, `reglages` ou `profil` |
| `pages` | `{ "id": { "titre": …, "briques": [ … ] } }`, ouvertes par une action `page` |
| `version_app` | `code` (versionCode de l'APK), `nom`, `lien`, `message` : annonce une nouvelle version aux téléphones plus anciens |

Une langue `"prete": false` est annoncée (« Bientôt ») ; dès que son dictionnaire est publié dans `dist/v1/<dossier>/`
(mêmes fichiers que le gun), passer `"prete": true` et sceller : le sélecteur de langue apparaît. Ne pas changer les
règles `recherche` du gun : elles servent aux clés des votes (comme `cle_gun` dans `scripts/oflin.py`).

**Briques** : `titre` (`texte`), `texte` (`texte`), `bouton` (`texte`, `couleur` : `vert`, `orange`, `gris`, `blanc` ;
`action`), `image` (`url`, `ratio`, `action` facultative), `son` (`url`, `texte`), `mots` (`titre`, `ids` d'entrées).
Une brique inconnue est ignorée (une version plus ancienne de l'application l'ignore aussi).

**Actions** : `lien` (`url` en https, `mailto:`, `tel:`, `sms:`, `whatsapp://`), `page` (`id`), `ecran` (`nom` :
`accueil`, `verifier`, `questions`, `profil`, `reglages`, `ajouter`), `chercher` (`texte`), `mot` (`id`),
`partager` (`texte`), `langue` (`code`), `mettre_a_jour`. Rien d'autre : ni base de données, ni code.

**Sons et images** : `url` en https, ou chemin relatif au dossier de la langue (`sons/do-1.mp3` →
`dist/v1/sons/do-1.mp3` pour le gun). Les voix des mots se donnent aussi dans le dictionnaire : `"audio"` sur une
entrée (un lien, ou une liste) ou sur un exemple ; l'application montre alors un bouton ▶.

## Exemple

```json
"annonces": [{"id": "concours-2027", "titre": "Concours OFLIN", "texte": "100 mots relus, un t-shirt !",
  "bouton": {"texte": "Participer", "couleur": "vert", "action": {"type": "ecran", "nom": "verifier"}},
  "jusqua": "2027-01-31"}],
"emplacements": {"reglages": [{"type": "bouton", "texte": "Aide", "action": {"type": "page", "id": "aide"}}]},
"pages": {"aide": {"titre": "Aide", "briques": [{"type": "texte", "texte": "Gunble marche sans réseau…"}]}}
```
