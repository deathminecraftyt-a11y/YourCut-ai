# Espace communautaire YourCut

Créer et publier publiquement des **effets visuels/audio, presets,
templates, transitions et LUTs** pour YourCut AI by Quantum — en
contenu **déclaratif uniquement** : des paramètres validés et bornés,
jamais de code arbitraire exécuté, jamais d'URL, de chemin de fichier
ni de plugin binaire. C'est la réponse sûre aux lignes « effets
personnalisés / importer des effets, transitions, modèles, LUT » de la
matrice (`docs/catalogue/MATRICE-1320.md`, n° 60-64, 235-238) : on
importe des paramètres, pas des programmes.

## Modèle de publication

- Un pack valide est **publié publiquement et directement**, sans
  validation préalable (même décision que Wiki-AI).
- **Modération après coup** : signalement par les utilisateurs, puis
  admin : `hide` (masquer), `restore`, `remove` (suppression +
  tombstone définitif qui bloque republication et réinstallation, et
  désinstalle localement).
- L'auteur déclare détenir les droits (`rights_declared: true`) et
  choisit une licence libre pour son pack (CC0, CC-BY, CC-BY-SA, MIT,
  Apache-2.0). Les vidéos montées avec un pack restent monétisables ;
  la mention « Basé sur YourCut AI by Quantum, créé par Nlox » vit dans
  le logiciel, pas dans les vidéos. La licence source-available de
  YourCut (vente du logiciel interdite) ne s'applique pas aux packs des
  auteurs ; le code Craft Apache-2.0 d'origine reste réutilisable.
- Une version publiée est **immuable** : même `id@version` avec un
  contenu différent = refus, incrémenter la version. Chaque pack est
  hashé (SHA-256 canonique), vérifié à l'installation et à la lecture ;
  un fichier altéré est refusé.

## Format d'un pack (`yourcut-community-pack/1`)

```json
{
  "schema": "yourcut-community-pack/1",
  "id": "vignette-royale",
  "version": "1.0.0",
  "kind": "visual_effect",
  "title": "Vignette royale",
  "description": "Vignette douce bleu royal translucide…",
  "author": {"name": "Communauté Quantum", "id": "quantum"},
  "license": "CC0-1.0",
  "rights_declared": true,
  "tags": ["royal", "vignette"],
  "params": {"vignette": 0.45, "saturation": 1.1, "blend_mode": "soft_light"}
}
```

Types (`kind`) : `visual_effect`, `audio_effect`, `preset`,
`template`, `transition`, `lut`. Chaque type a sa liste blanche de
paramètres (nombres bornés, énumérations fermées, couleurs `#RRGGBB`,
booléens) dans `pack.py` (`PARAM_SPECS`) ; toute clé inconnue, tout
paramètre hors bornes, toute clé `script/code/url/path/plugin…` fait
échouer la validation (échec fermé). Schéma descriptif : `schema.json`.
Exemples fournis (un par type) : `examples/`.

Note LUT : le pack communautaire porte l'étalonnage déclaratif
(lift/gamma/gain, saturation, température, intensité). L'import de
fichiers `.cube` existant côté FilmCraft reste un chemin séparé, hors
espace communautaire.

## Usage (local, dès maintenant)

```bash
python3 -m yourcut.communaute seed                 # publier les exemples
python3 -m yourcut.communaute list [--kind lut]
python3 -m yourcut.communaute search "bleu royal"  # accents ignorés
python3 -m yourcut.communaute validate mon-pack.json
python3 -m yourcut.communaute publish mon-pack.json
python3 -m yourcut.communaute install lut-nuit-bleue[@1.0.0]
python3 -m yourcut.communaute installed
python3 -m yourcut.communaute uninstall lut-nuit-bleue
python3 -m yourcut.communaute report <id> "raison"
python3 -m yourcut.communaute moderate <id> hide|restore|remove --reason "…"
python3 -m yourcut.communaute catalogue > catalogue.json
```

Registre local : `$YOURCUT_COMMUNAUTE_DIR` ou
`~/.local/share/yourcut/communaute` (surcharge `--root`).
Interface web (style bleu royal translucide, recherche, filtres,
installer/désinstaller, formulaire de publication générant le pack) :

```bash
python3 -m http.server 8765 --directory yourcut/communaute
# puis http://127.0.0.1:8765/web/
```

`catalogue.json` fourni = export public des 6 exemples, régénérable
par la commande `catalogue` ci-dessus.

Tests : `python3 -m unittest yourcut.communaute.tests.test_communaute -v`

## Ce qui n'est pas encore branché (honnête)

- **Backend public** : le registre est local. Le même format/règles
  serviront au service public adossé au compte Quantum unique (une
  seule page d'auth) ; pas de second compte, pas de paiement.
- **MCP Quantum** : aucun outil `yourcut.*` ajouté au MCP unique —
  décision Nlox, c'est la toute dernière étape, quand tout est fini et
  prouvé. L'API Python (`Registry`) est prête à y être exposée alors.
- **Application dans le rendu** : installer un pack le stocke et le
  vérifie ; l'application des paramètres par Montage/Effets/Audio
  (GUI natives) reste à brancher côté Craft, type par type.
- Signalement depuis la page web : local pour l'instant (la CLI
  `report`/`moderate` est la voie réelle).
