# Prototype `project_archive_sim` — contrat archive projet IA

Date : 2026-12-21. Zone exclusive : `yourcut/catalogue/project_archive_sim/`
(`sim.py`, `test_project_archive_sim.py`, `__init__.py`, `__main__.py`)
+ ce document. **Prototype logique pure : aucun code existant modifié,
aucun branchement MCP (dernier), aucun commit/push. La seule écriture
disque simulée est confinée au répertoire temporaire système.**

Contexte catalogue (`docs/catalogue/MATRICE-1320.md`, lecture seule) :
id 1206 « Archivage de projets terminés » (`a_creer`, aucun export
archive en production ; prochaine étape matrice : « format archive +
manifeste hashé, écriture atomique, approbation »), 1207 « Réouverture
d'archives » et 1208 « Restauration des médias archivés »
(`codee_non_prouvee`), 1140 « Gestion des archives » (`a_creer`). Ce
prototype simule le contrat à brancher ; **il ne re-promouvoit aucun
id** et ne prouve aucune archive réelle déclenchable par l'IA.

## Contrat simulé

L'IA ne fournit **jamais de chemin libre** : uniquement un objet fermé

```json
{"project_id": "projet_demo", "archive_id": "archive_demo",
 "manifeste_sha256": "<64 hex minuscules>"}
```

- `project_id` / `archive_id` : `[a-z][a-z0-9_-]{2,63}` (`fullmatch`).
  Tout ID ressemblant à un chemin (`/`, `\`, `..`, `~`, lecteur `C:`,
  NUL) → `chemin_libre_interdit` ; champ de chemin dans la demande
  (`path`, `chemin`, `destination`, `url`, `filename`, …) →
  `chemin_libre_interdit` ; champ inconnu → `champ_inconnu` ; champ
  requis absent → `champ_manquant` ; hash malformé → `hash_invalide`.
- Aucun rapport ne contient de chemin (testé par sérialisation JSON,
  y compris l'absence du chemin tmp réel).

### Manifeste hashé

Schéma `yourcut.project_archive/1`, JSON canonique (clés triées,
séparateurs compacts, assets triés par `asset_id`) ; l'empreinte
SHA-256 du manifeste canonique voyage **hors** manifeste, dans la
demande de relecture :

```json
{"schema": "yourcut.project_archive/1", "project_id": "projet_demo",
 "document": {"sha256": "<64 hex>", "taille": 123},
 "assets": [{"asset_id": "asset_clip_un", "kind": "video",
             "sha256": "<64 hex>", "taille": 456}],
 "nombre_assets": 1, "total_taille": 579}
```

- **Assets par ID uniquement** : `asset_id` stable, `kind` en liste
  fermée (`video`, `audio`, `image`, `texte`, `autre`), taille,
  SHA-256. Aucun nom de fichier ni chemin dans le manifeste.
- Plafonds de contrat (alignés bundle existant) : 2 000 assets,
  512 Mio par asset et au total, 64 Mio de document. Document ou
  asset vide refusé (`document_vide`, `asset_vide`).
- L'ordre d'insertion des assets n'influe pas sur l'empreinte (tri
  canonique) ; la construction est déterministe (testé).
- Relecture fail-closed, forme canonique exacte exigée : schéma
  inconnu → `schema_inconnu` ; champ en trop/manquant, doublon
  d'`asset_id` (`asset_en_double`), assets non triés
  (`manifeste_non_canonique`), compteurs incohérents ou non entiers
  (`compteurs_incoherents`), hash majuscule/malformé, taille
  booléenne/nulle/hors plafond, `kind` inconnu ou non chaîne →
  refus. Toute altération d'un champ → `manifeste_altere` face à
  l'empreinte attendue. Le hash prouve l'**intégrité**, pas
  l'origine : pas de signature dans ce prototype.

### Restauration en projection (aucune écriture)

`projeter_restauration(manifeste, hash_attendu, magasin, existants)` :
`magasin` = contenus relus par ID (+ clé `document`), `existants` =
empreintes déjà présentes côté cible. Vérifie manifeste, présence,
tailles et empreintes de **tout** le contenu, puis produit le plan :
`a_restaurer` / `deja_present` par asset et pour le document.

- Contenu manquant → `contenu_manquant` ; taille différente →
  `taille_incoherente` ; empreinte différente → `contenu_altere` ;
  contenu en trop → `contenu_inattendu` : refus **global**, jamais de
  restauration partielle silencieuse.
- ID existant avec une autre empreinte → `conflit_restauration` avec
  la liste des IDs en conflit : **aucun écrasement silencieux**
  (exigence id 1208). La projection ne modifie ni le magasin ni la
  cible (testé) ; l'exécution réelle, avec approbation, reste à
  brancher côté produit.

### Simulation tmp seulement

`simuler_ecriture_tmp` / `simuler_relecture_tmp` : la racine doit
vivre sous le répertoire temporaire système réel (résolu, lien
symbolique refusé), sinon `hors_tmp_systeme`. Disposition dérivée des
seuls IDs validés : `<archive_id>/manifeste.json`,
`<archive_id>/document.bin`, `<archive_id>/assets/<asset_id>.bin`.

- Écriture en dossier de staging puis renommage (pas d'archive à
  moitié visible sous son nom final) ; dossier d'archive déjà présent
  → `archive_existante`, aucun écrasement.
- Relecture : hash du manifeste **obligatoire** (absent →
  `champ_manquant`) ; archive absente → `archive_absente` ; lien
  symbolique (dossier, manifeste, document, assets, asset) →
  `lien_symbolique_interdit` ; fichier inattendu ou manquant à tout
  niveau → `contenu_inattendu` ; manifeste non JSON →
  `manifeste_illisible` ; `project_id` du manifeste ≠ demande →
  `projet_incoherent` ; asset altéré sur disque → `contenu_altere`.

## Preuves exécutées (2026-12-21)

```
python3 -m unittest yourcut.catalogue.project_archive_sim.test_project_archive_sim
→ Ran 26 tests in 0.014s — OK
python3 -m yourcut.catalogue.project_archive_sim
→ ecriture: {"manifeste_sha256": "b2352eff…", "nombre_assets": 2, "ok": true, …}
  projection: {"a_restaurer": 2, "document": "a_restaurer", "ok": true, …}
  hash faux: {"ok": false, "refus": "manifeste_altere"}
  OK (code retour 0)
```

Couverture : déterminisme et indépendance à l'ordre, altérations
manifeste/contenu/disque, structure hostile (champs, doublons, tri,
compteurs, types non chaîne/booléens sans crash), demande à chemin
libre, projection complète/déjà présent/conflit, aller-retour tmp,
hors-tmp, écrasement, symlink, fichier surprise, projet incohérent.

Passe critique : un `kind` non chaîne plantait sur `in frozenset` au
lieu de refuser — corrigé (`isinstance` avant appartenance, construction
et vérification) avec test de non-régression ; compteurs booléens
(`True == 1`) rejetés explicitement.

## Non vérifiés / limites assumées

- Aucun branchement produit ni MCP, aucune approbation utilisateur,
  aucun vrai projet/média YourCut archivé ou restauré.
- Pas de compression (id 1209), pas de chiffrement, pas de signature
  d'origine, pas de stockage froid/cloud ni de vérification
  périodique (id 1140), pas de registre de supports (id 1141).
- Concurrence non simulée : course entre contrôle d'existence et
  renommage, TOCTOU symlink entre contrôle et lecture — à traiter par
  le stockage produit réel (descripteurs, `O_NOFOLLOW`), pas par ce
  prototype tmp.
- Plafonds (2 000 assets / 512 Mio) repris des bornes bundle
  existantes, non mesurés sur archive réelle ; gros médias en mémoire
  dans la simulation (le produit devra streamer les empreintes).
- La restauration exécutée (écriture cible, reprise après crash,
  journal d'audit) n'est pas simulée : seule la projection l'est.
