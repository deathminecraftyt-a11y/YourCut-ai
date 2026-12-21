# Audit branding restant — Craft / ArtCraft / Discord (hors `craft/`, hors `docs/catalogue/`)

- **Date de mesure** : 2026-12-21 16:52–16:54 CET (Europe/Brussels)
- **Dépôt** : `~/workspace/YourCut-ai`, HEAD `1709a71`, arbre de travail sale
  (266 fichiers modifiés par d'autres chantiers au moment de la mesure :
  les compteurs sont un instantané, pas un état commité)
- **Nature** : inventaire en lecture seule. Aucune correction appliquée,
  aucun commit/push/MCP. Ce fichier est la seule écriture de l'audit.

## Méthode (reproductible)

- Périmètre inclus : `yourcut/` (y compris `yourcut/catalogue/`, qui n'est
  pas `docs/catalogue/`), `assets/`, `packaging/`, `plugins/`, `scripts/`,
  `.github/`, `docs/` hors `docs/catalogue/`, et la racine (`README.md`,
  `LICENSE`, `NOTICE`, `THIRD-PARTY.md`, `LICENSES/`).
- Exclus : `craft/` (amont, zone d'autres agents), `docs/catalogue/`,
  `.git/`, `.cache/`, `__pycache__/`, fichiers binaires.
- Motif, insensible à la casse, variantes espacées/tiret/underscore incluses :
  `artcraft | filmcraft | effectcraft | soundcraft | discord | craft`
  (catégories mutuellement exclusives : `FilmCraft` compte 1, pas 2).
- 1 795 fichiers texte scannés, 62 binaires écartés (images non OCRisées).
- Faux positifs retirés : 112 occurrences de `craft` dans
  `deathminecraftyt` / `deathminecraftyt_a11y` (identifiant GitHub de Nlox).

## Compteurs

| Mesure | Valeur |
|---|---:|
| Occurrences brutes | 10 062 |
| Faux positifs `…minecraft…` | −112 |
| **Occurrences réelles** | **9 950** dans **415 fichiers** (6 415 lignes touchées, brut) |
| `filmcraft` | 3 444 |
| `craft` (seul ou composé : `craft-libs`, `craft_adapter`…) | 2 804 |
| `effectcraft` | 1 871 |
| `soundcraft` | 1 542 |
| `artcraft` | 209 |
| `discord` | 80 |

Par zone : `yourcut/` 5 944 · `docs/` hors catalogue 3 139 ·
licence/notice racine 675 · `.github/` 75 · `scripts/` 74 ·
`README.md` 28 · `packaging/` 15 · `assets/` + `plugins/` **0**.

### Classification (buckets mutuellement exclusifs, somme = 9 950)

| Classe | Occ. | Fichiers | Verdict |
|---|---:|---:|---|
| **D — Licence/notices `yourcut/`** (`p1_licence/inventaire-notices.md` 3 295, gates/collecteur de notices) | 3 548 | 15 | À garder : attribution Apache/MIT |
| **C — Docs internes hors catalogue** (`taches20/` ~1 023, `audit-craft/` ~845, `nettoyage/`, `craft-libs/`, parité, captures…) | 2 720 | 116 | Interne dépôt ; visible sur GitHub public, pas dans le produit |
| **C — Interne `yourcut/catalogue/`** (simulations, gates, specs `agent_*`) | 1 065 | 214 | Interne, non livré tel quel à l'utilisateur |
| **B/C — Données moteurs `yourcut/catalogues/`** (`catalogue-filmcraft.json` 750, `regles-curees-minimales.json` 53) | 815 | 3 | Clés de routage internes (`filmcraft:edit.undo`…) |
| **D — Licence/notice racine** (`THIRD-PARTY.md` 564, `LICENSES/README.md` 73, `NOTICE`, `LICENSE`) | 675 | 7 | À garder |
| **D — Docs licence** (`docs/licence/`, `licence-relecture.md`) | 419 | 8 | À garder |
| **C — Tests `yourcut/`** hors catalogue | 256 | 10 | Interne |
| **B — Code produit `yourcut/`** hors catalogue/tests (dont `core/semantic.toml` 63, `core/rules.toml` 61, `mcp/craft_adapter.py` 43) | 254 | 25 | Surtout identifiants/commentaires ; 1 description visible IA (voir P2) |
| **C — CI `.github/`** (4 workflows) | 75 | 4 | Interne (noms d'artefacts/chemins `craft/…`) |
| **C — `scripts/`** (`licences.sh` 30, `check-craft-libs.sh` 20, `sync-upstream.sh` 13…) | 74 | 7 | Interne |
| **A — `README.md` racine** | 28 | 1 | Visible public (attribution, voir P2) |
| **A/B — `packaging/`** | 15 | 4 | Aucune métadonnée store visible ; voir détail |
| **A — Web/PWA `yourcut/web/`** | 6 | 1 | **Visible utilisateur (P1)** |

Lecture : **46,7 % (4 642/9 950) est de la licence/attribution à garder**,
l'essentiel du reste est interne (docs de chantier, simulations, tests, CI).
Le visible utilisateur strict dans le périmètre tient en **6 occurrences
PWA + 28 README** (≤ 0,5 %).

## Constats par terme

### Discord — propre côté produit
- 80 occurrences : 70 en docs internes, 10 dans `yourcut/` — uniquement
  `yourcut/catalogue/theme_clair_gate_sim/gate.py` (5) et son test (5),
  c'est-à-dire **le garde-fou qui interdit** le branding Discord, pas un
  lien visible. Aucun `discord.gg/…` dans le code produit du périmètre.
- Reste attesté **hors périmètre** (`craft/`) : bouton Discord GUI signalé
  dans `docs/revue-bugs.md:111-120` (P1 là-bas, pointe vers GitHub).
  À vérifier/corriger par la zone `craft/`, non compté ici.

### ArtCraft — absent du produit
- 209 occurrences : 195 en docs internes/licence, 9 en licence racine,
  3 dans `packaging/validate.py` (regex d'interdiction + mention de
  contrôle « jamais visible produit »), 1 `scripts/sync-upstream.sh`,
  1 `README.md:52` (attribution). **0 dans `yourcut/`, `assets/`,
  métadonnées packaging.**

### Craft / FilmCraft / EffectCraft / SoundCraft — masse interne
- Noms de fichiers réels contenant un terme : **45** (38 docs internes,
  3 `LICENSES/MIT-{film,effect,sound}craft.txt` à garder,
  3 `yourcut/` : `mcp/craft_adapter.py`, son test,
  `catalogues/catalogue-filmcraft.json`, 1 `scripts/check-craft-libs.sh`).
  Les 4 noms `packaging/…deathminecraftyt…` sont des faux positifs.
- PWA : `app.js`, `index.html`, `manifest.webmanifest`,
  `templates-catalogue.json` sont **propres** ; seul
  `demo-projects.json` porte le terme (P1 ci-dessous).
- Packaging visible (`.desktop`, metainfo, mime, Flatpak, `Info.plist`,
  `yourcut.wxs`) : **aucun branding Craft visible** hors identifiant
  `deathminecraftyt`. Restent internes et documentés :
  `packaging/identity.json` `ci_binary: filmcraft/effectcraft/soundcraft`
  (renommés en `yourcut-montage/effets/audio` au staging, « jamais visible
  dans le produit ») et `*.scraft` en `legacy_project_globs_import_only`
  (import seul). `packaging/validate.py` contient la liste d'interdiction
  elle-même : à garder.

## Corrections proposées (non appliquées)

### P1 — visible utilisateur, dans le périmètre
1. `yourcut/web/demo-projects.json` : champ `engine` des 4 projets démo
   (« FilmCraft + FFmpeg », « FilmCraft + EffectCraft »,
   « FilmCraft + SoundCraft », « FilmCraft + FFmpeg » — 6 occ., fichier
   « lu par la PWA » d'après sa propre note). Proposition :
   `Montage YourCut + FFmpeg`, `Montage + Effets YourCut`,
   `Montage + Audio YourCut`. Risque faible (donnée d'affichage) ;
   vérifier le rendu PWA après changement (non fait ici).

### P1 — visible mais hors périmètre (à transmettre à la zone `craft/`)
2. `docs/installation-linux.md:87-95` atteste encore :
   `yourcut-*-cli --version` affiche « filmcraft-cli 0.21.1 » /
   « effectcraft-cli 0.27.1 » / « soundcraft-cli 0.21.0 », démos GUI
   « EFFECTCRAFT » et « FilmCraft – Demo Project ». Non mesuré ici
   (`craft/` exclu) : à confirmer sur binaires réels puis corriger là-bas.
3. Bouton Discord GUI (`docs/revue-bugs.md:111-120`) : retirer ou
   renommer « Communauté YourCut » avec URL réelle ; ne pas laisser un
   libellé Discord pointant vers GitHub.

### P2 — visible public / IA, décision de ton
4. `README.md` (28 occ., lignes 51-60, 75, 191-197, 205, 247-253) :
   attribution légitime et probablement à conserver (base amont
   MIT/Apache), mais réductible hors section licence : tableau
   « FilmCraft modifié » → « moteur Montage YourCut (base amont modifiée,
   voir NOTICE) », schéma « base Craft modifiée » → « moteurs YourCut ».
   Garder les chemins `craft/filmcraft` des instructions de build tant
   que le dossier s'appelle ainsi. Décision Nlox (transparence vs marque).
5. Notes de release `docs/release-notes-v0.1.0-test.md:19-20` et
   `docs/release-test-notes.md:46-47` (4 occ. chacune) : même traitement
   que le README, attribution conservée en une ligne.
6. `yourcut/core/semantic.toml:244` : description d'outil MCP visible
   par l'IA « Motion EffectCraft par calque nommé… » →
   « Motion Effets YourCut par calque nommé… ». Seule description
   Craft trouvée dans `yourcut/mcp/` + `yourcut/core/`.
7. `yourcut/theme/quantum.royal.json` : clé `apps.filmcraft` et
   `schema: craft-design-theme` (2 occ.) — clés internes possiblement
   lues par le thème amont ; renommer seulement avec alias de
   compatibilité et test de chargement, pas en sed aveugle.

### P3 — interne, seulement si un renommage coordonné est décidé
8. Clés de routage `engine = "filmcraft"` (`semantic.toml`, `rules.toml`,
   `catalogues/*.json`, 815+124 occ.) et `craft_adapter.py`/`CraftAdapter` :
   ce sont des identifiants d'allowlist fermée ; un renommage exige une
   couche d'alias + régénération des catalogues + tests, jamais un
   remplacement textuel. Bénéfice cosmétique interne, risque réel :
   **recommandation : ne pas toucher** tant que l'amont garde ces noms.
9. Docs internes (2 720 occ., 38 noms de fichiers) : historiques de
   chantier ; les renommer casserait les références croisées
   (`docs/audit-craft/…` cités dans le code). À archiver tels quels,
   éventuellement hors dépôt public si Nlox veut une vitrine nette.
10. `scripts/check-craft-libs.sh`, workflows `.github/` : noms internes
    cohérents avec `craft/` ; suivre un éventuel renommage amont, pas avant.

### À garder explicitement
- `LICENSE`, `NOTICE`, `THIRD-PARTY.md`, `LICENSES/` (675 occ.),
  inventaires de notices `yourcut/` (3 548), docs licence (419) :
  attribution des bases FilmCraft/EffectCraft/SoundCraft (ArtCraft,
  MIT/Apache-2.0) et de craft-libs. Ne pas « nettoyer ».
- Garde-fous qui contiennent les termes pour les interdire :
  `packaging/validate.py`, `theme_clair_gate_sim` (+ tests).
- `*.scraft` / `*.fcproj` / `*.ecproj` en import legacy seul
  (`packaging/identity.json`) : compatibilité fichiers, pas du branding.
- Autres apps sœurs citées en docs (`PhotoCraft`, `VectorCraft`…,
  `docs/OBJECTIFS.md:103-104`) : références factuelles internes.

## Limites (critic-loop)

- **`craft/` exclu par consigne** : l'essentiel des chaînes GUI/CLI
  visibles y vit ; cet audit ne prouve donc pas « zéro branding visible
  dans l'app », seulement hors `craft/` et hors `docs/catalogue/`.
  Les P1 hors périmètre reposent sur des docs, pas sur une mesure ici.
- Arbre sale (266 fichiers, autres agents actifs) : les compteurs
  peuvent bouger d'ici le prochain commit ; remesurer avant correction.
- 62 binaires écartés sans OCR (captures `docs/captures*/`, icônes) :
  un texte incrusté dans une image échapperait au scan. Les SVG texte
  d'`assets/` sont scannés et propres.
- `.cache/` exclu (artefacts de build) : les binaires livrés n'ont pas
  été inspectés (`strings` non fait) ; le `--version` P1 reste à prouver
  sur l'artefact réel.
- « Visible » déduit du type de fichier (PWA, README, métadonnées),
  sans exécution de la PWA ni capture : le champ `engine` démo est
  présumé affiché, non prouvé à l'écran.
- Aucun secret lu ni reproduit ; les identifiants cités sont des noms
  de fichiers/termes publics du dépôt.
