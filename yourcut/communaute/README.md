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

Tests : `python3 -m unittest discover -s yourcut/communaute/tests -t . -v`
(packs + ajouts + alias, voir ci-dessous).

## Ajouts et fonctionnalités (`yourcut.community/1`)

Second format du même paquet canonique (`ajouts.py` + `magasin.py`,
ex-`yourcut/community/` — doublon tranché le 2026-12-21,
`yourcut.community` n'est plus qu'un alias de compatibilité sans
code propre pour la CLI/web ; l'identifiant de schéma
`yourcut.community/1` est conservé tel quel). Espace façon Claude :
les utilisateurs créent et publient publiquement des ajouts —
effets visuels, effets audio, transitions, modèles, presets,
**fonctionnalités** — parcourent le catalogue, installent et
activent un ajout dans le logiciel. Mêmes règles (décisions Nlox) :

- **Publication directe publique**, sans modération préalable ;
  un admin peut supprimer après coup (rôle `admin` confirmé par le
  serveur Quantum uniquement, jamais un e-mail ni un flag local).
- **Ajouts = données déclaratives validées par schéma**, jamais du
  code arbitraire : clés de code/URL/HTML/chemin refusées, scan de
  secrets, paramètres bornés (nombre/booléen/choix/couleur/texte),
  taille ≤ 64 Kio.
- Une **fonctionnalité** compose des outils typés `yourcut.*`
  existants (≤ 20 étapes) ; le dispatch brut Craft
  (`command_run`, `ui_*`…) est refusé et l'exécution repasse par
  plan → approbation humaine par hash → apply. Installer/activer
  n'exécute rien.
- **Approbation par hash** : `apercu` (`plan_preview`) montre le
  contenu exact et son SHA-256 ; publier/installer exigent ce hash
  exact. Journal chaîné par hash, révocation par l'auteur
  (installations désactivées), versions immuables, compteur
  honnête (magasin réel seulement, aucun gonflement du compteur de
  fonctionnalités). Licence de chaque ajout déclarée parmi
  CC0-1.0 / CC-BY-4.0 / MIT / Apache-2.0 / yourcut-community.
- Local d'abord : schéma + magasin fichiers (`Catalogue`, stockage
  sous `<root>/community/`, inchangé) et vue web « Ajouts »
  fonctionnent en local ; CLI locale alignée :
  `python3 -m yourcut.cli community …` et `account status` (état
  honnête : connexion « bientôt » tant que le client OAuth n'est pas
  pré-enregistré, continuer sans compte OK). La publication
  publique réelle passe par le compte Quantum et le **MCP Quantum
  unique**, en dernière étape seulement — pas de deuxième MCP,
  rien déployé ici. À terme : `quantum yourcut community …`.

### Contrat pour l'agent MCP (préparation, non déployé)

Outils proposés hors cœur gelé 72 (budget collab), scopes
`quantum:yourcut:read|write`, mêmes schémas que ce paquet :

| Outil | Effet | Garde-fou |
|---|---|---|
| `yourcut.community_list` | parcourir (type, recherche) | lecture |
| `yourcut.community_get` | détail + hash exact | lecture |
| `yourcut.community_plan_preview` | valider + hash à approuver | scan secrets/code |
| `yourcut.community_publish` | publication directe publique | compte Quantum + hash approuvé |
| `yourcut.community_install` / `_activate` / `_deactivate` / `_uninstall` | installation locale | hash approuvé, rien exécuté |
| `yourcut.community_revoke` | révocation auteur | compte auteur |
| `yourcut.community_delete_admin` | suppression après publication | rôle admin serveur (whoami) |
| `yourcut.community_journal` | journal chaîné | lecture |

## Branchement serveur préparé, fermé par défaut (lot L21)

`service.py` (`ServiceCommunaute`) est la façade du futur service
public : mêmes règles que ci-dessus, `auteur.compte_id` forcé
depuis la session Quantum dès `plan_preview`, signalement par
compte connecté, révocation auteur, suppression admin serveur
avec raison obligatoire et **tombstone définitif** (ajouts comme
packs : republication et réinstallation refusées pour tout
compte). La modération des packs exige désormais une autorisation
explicite : whoami admin serveur, ou `local_owner=True` assumé
pour le registre local de cette machine (CLI `moderate`, portée
locale affichée) — plus aucune modération implicite.

**Fermé par défaut** : sans activation explicite, toute opération
de la façade (lecture comprise) est refusée
(`service_non_active`). Décisions restantes pour Nlox avant toute
ouverture publique : hébergement sur le backend du compte Quantum
unique, lecture publique sans compte, format unique
`yourcut.community/1` (migration des packs). Aucun outil MCP
ajouté, rien déployé, rien publié de public par ce lot ; la
matrice communauté reste à 0/40 prouvées tant que le protocole de
preuve n'a pas tourné sur la surface déployée.

## Ce qui n'est pas encore branché (honnête)

- **Backend public** : le registre est local. Le même format/règles
  serviront au service public adossé au compte Quantum unique (une
  seule page d'auth) ; pas de second compte, pas de paiement.
- **MCP Quantum** : aucun outil `yourcut.*` ajouté au MCP unique —
  décision Nlox, c'est la toute dernière étape, quand tout est fini et
  prouvé. Les API Python (`Registry`, `Catalogue`) et le contrat
  `yourcut.community_*` ci-dessus sont prêts à y être exposés alors.
- **Alias `yourcut.community`** : à supprimer quand la CLI et le web
  (autres zones) importeront `yourcut.communaute` directement.
- **Application dans le rendu** : installer un pack le stocke et le
  vérifie ; l'application des paramètres par Montage/Effets/Audio
  (GUI natives) reste à brancher côté Craft, type par type.
- Signalement depuis la page web : local pour l'instant (la CLI
  `report`/`moderate` est la voie réelle).
