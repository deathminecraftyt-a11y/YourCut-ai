# Checkpoint git YourCut — 2026-12-21 15:52 CET (14:52 UTC)

Audit **lecture seule** de `~/workspace/YourCut-ai` (aucun fichier touché hors ce rapport,
aucun commit/push). Chiffres mesurés **avant** l'écriture de ce fichier : après écriture,
ajouter +1 non suivi (`docs/catalogue/checkpoint-git.md` lui-même → 900 non suivis réels,
184 dans `docs/catalogue/`).

## État exact (preuves : commandes exécutées)

- Branche : `main`, upstream `origin/main`
  (`https://github.com/deathminecraftyt-a11y/YourCut-ai.git`).
- HEAD : `1709a719e73be2a49dd67ceb7f538b074afbe290`
  « CI partie par partie: 9 builds parallèles checkpoints, check fail-fast,
  cache-on-failure [skip ci] », 2026-12-21 13:18:06 +0000, auteur Nlox Ai.
- Avance/retard vs `origin/main` : `0 0` (`git rev-list --left-right --count HEAD...@{u}`) —
  rien de commité en attente de push, et rien de nouveau sur le distant.
- Index (staged) : **0 fichier**. Stash : **aucun**.
- `git status --porcelain=v1` : **257 entrées** = 211 ` M` (modifiés non stagés,
  aucune suppression, aucun renommage) + 46 `??` (non suivis, dossiers repliés).
- `git status --porcelain=v1 --untracked-files=all` : **1 110 fichiers réels**
  = 211 modifiés + **899 non suivis**. Les 46 entrées repliées masquent donc 853 fichiers.
- Diff des modifiés : **211 fichiers, +9 492 / −1 492 lignes** (`git diff --shortstat`).
- Non suivis : **18,1 Mio** (18 975 112 octets), surtout PNG (35 fichiers ; plus gros :
  `docs/connexion/captures/connexion-1280-sombre.png`, 911 321 octets) et
  `docs/catalogue/MATRICE-1320.md` (475 250 octets). Extensions : 470 `.py`, 304 `.json`,
  68 `.md`, 35 `.png`, 7 `.txt`, 3 `.rs`, 3 `.sh`, 3 `.cjs`, 1 `.ico`, 1 `.patch`,
  1 `.html`, 1 `.css`.
- Ignorés (`.gitignore` présent, 634 octets) : 186 entrées repliées `!!`.
  Ce rapport n'est pas ignoré (`git check-ignore` : aucun match).

## Par grande zone

### Modifiés (211)

| Zone | Fichiers | Diff |
|---|---|---|
| `craft/` | 131 | +3 425 / −554 |
| `yourcut/` | 52 | +5 273 / −765 |
| `packaging/` | 12 | +288 / −47 |
| `.github/workflows/` | 5 | +46 / −22 |
| `scripts/` | 4 | +100 / −6 |
| `docs/` | 2 | +69 / −16 |
| Racine (`LICENSE`, `LICENSES/README.md`, `NOTICE`, `README.md`, `THIRD-PARTY.md`) | 5 | +291 / −82 |

Détail 2 niveaux (modifiés) : `craft/filmcraft` 50, `craft/effectcraft` 42,
`craft/soundcraft` 39 ; `yourcut/engines` 20, `yourcut/web` 18, `yourcut/mcp` 7,
`yourcut/core` 2, `yourcut/export` 2, `yourcut/templates` 2 ;
`packaging/linux` 3, `packaging/macos` 3, `packaging/windows` 3, `packaging/flatpak` 1,
`packaging/README.md` 1, `packaging/validate.py` 1 ;
`docs/release-test-notes.md` 1, `docs/securite-command-run.md` 1.

### Non suivis réels (899)

| Zone | Fichiers |
|---|---|
| `yourcut/` | 634 |
| `docs/` | 256 |
| `craft/` | 3 |
| `scripts/` | 3 |
| `packaging/` | 2 |
| `assets/` | 1 (`assets/logo/yourcut.ico`) |

Détail 2 niveaux (non suivis) : `yourcut/catalogue/` **596** (tranches `agent_*`,
`p0_*`, `p1_*`), `docs/catalogue/` **183** (dont `agents/` 150),
`docs/captures-linux/` 24, `docs/captures-pwa-tablette/` 20, `docs/connexion/` 11,
`yourcut/mcp/` 11, `yourcut/engines/` 8, `docs/licence/` 7, `docs/parite/` 6,
`yourcut/pipeline/` 6, `yourcut/quantum_connection/` 5, `yourcut/wave20/` 5,
`yourcut/templates/` 2 (`catalogue.py`, `test_catalogue.py`),
`yourcut/web/templates-catalogue.json` 1, `craft/` 3 fichiers `.rs`
(`craft/filmcraft/.../quantum_account.rs`, `craft/soundcraft/.../ducking.rs`,
`craft/effectcraft/crates/effects/examples/`), `scripts/` 3
(`bench-effets.sh`, `release-notes.py`, `test-release-notes.sh`),
`packaging/STORES-CHECKLIST.md` + `packaging/macos/pad_icon.py`,
docs divers : `connexion-quantum.md`, `installation-linux.md`,
`mcp-quantum-yourcut-staged.patch`, `release-notes-v0.1.0-test.md`, `revue-bugs.md`.

### Catalogue : suivi ou non ?

- **Suivi** (déjà commité, `git ls-files '*catalogue*'`) : seulement 3 fichiers, sous
  `yourcut/catalogues/` (pluriel) : `RAPPORT.md`, `catalogue-filmcraft.json`,
  `regles-curees-minimales.json`.
- **Non suivi** : tout le reste — `yourcut/catalogue/` (596 fichiers, singulier),
  `docs/catalogue/` (183), `yourcut/templates/catalogue.py` + `test_catalogue.py`,
  `yourcut/web/templates-catalogue.json`. Le catalogue 1320 n'existe donc **que sur
  cette machine**.

## Risques de perte de données

1. **Tout le travail depuis le HEAD de 13:18 UTC est uniquement local** : 211 modifiés
   (+9 492 lignes) + 899 non suivis (18,1 Mio), 0 stagé, 0 stash, 0 commit d'avance.
   Un remplacement/perte de VM, un `git checkout -- .`, `git restore .`,
   `git clean -fd` ou un reset dur effacerait tout, sans récupération git possible
   (les non suivis ne sont dans aucun objet git).
2. **Compteurs trompeurs** : `git status` sans `--untracked-files=all` affiche 46
   entrées là où il y a 899 fichiers — un nettoyage « des 46 trucs » détruirait
   le catalogue entier.
3. **Écritures concurrentes en cours** : des fichiers de `docs/catalogue/` portent des
   horodatages 14:47–14:51 UTC, pendant l'audit même ; les chiffres bougent en direct
   et un commit global attraperait des fichiers à moitié écrits par d'autres agents.
4. **Binaires** : 35 PNG de captures (~plusieurs Mio) + 1 `.ico` non suivis ; les
   committer tels quels gonfle le dépôt définitivement (historique git). Décider
   avant : git-lfs, captures hors dépôt, ou acceptation explicite.
5. **`docs/mcp-quantum-yourcut-staged.patch`** non suivi : un patch orphelin dont le
   contenu n'a pas été vérifié ici ; s'il porte du travail MCP non appliqué, il est
   aussi fragile que le reste.
6. Noms de fichiers sensibles parmi les non suivis : aucun `.env`/`.pem`/`.key`/
   secret/credential ; seul match `yourcut/catalogue/agent_117/theme_tokens.py`
   (nom seulement — contenu **non vérifié**, pas plus que le contenu des diffs).

## Proposition de découpage en commits (partie par partie, à valider avant exécution)

Ordre pensé pour que chaque commit reste cohérent et testable seul ; ne rien committer
pendant que les agents écrivent encore dans la zone concernée.

1. **Licences/racine** : `LICENSE`, `LICENSES/README.md`, `NOTICE`, `README.md`,
   `THIRD-PARTY.md` + `scripts/licences.sh`, `scripts/check-craft-libs.sh` (7 fichiers).
2. **CI** : `.github/workflows/` (5 fichiers) — seul, pour isoler tout échec CI.
3. **Craft, un commit par crate** : `craft/filmcraft` 50 modifiés + 1 nouveau,
   puis `craft/effectcraft` 42 + 1, puis `craft/soundcraft` 39 + 1
   (build/test Rust par crate avant le suivant).
4. **YourCut moteurs** : `yourcut/engines` 20 modifiés + 8 nouveaux (tests inclus).
5. **YourCut web** : `yourcut/web` 18 modifiés + `templates-catalogue.json`.
6. **YourCut MCP** : `yourcut/mcp` 7 modifiés + 11 nouveaux ; trancher le sort de
   `docs/mcp-quantum-yourcut-staged.patch` (appliquer ou supprimer, pas committer tel quel).
7. **YourCut divers** : `yourcut/core` 2, `yourcut/export` 2, `yourcut/templates`
   2 modifiés + `catalogue.py`/`test_catalogue.py`, `yourcut/pipeline/` 6,
   `yourcut/quantum_connection/` 5, `yourcut/wave20/` 5.
8. **Catalogue code** : `yourcut/catalogue/` 596 fichiers — **avant** : vérifier que la
   collecte de tests/CI ne ramasse pas les tranches `agent_*` non intégrées, sinon
   committer d'abord hors chemin de collecte ou avec exclusion explicite.
9. **Docs catalogue** : `docs/catalogue/` 183 (+ ce rapport) — un seul commit docs.
10. **Docs restants** : `docs/` 2 modifiés + `connexion/` 11, `licence/` 7, `parite/` 6
    et les 5 fichiers racine docs ; captures (`captures-linux/` 24,
    `captures-pwa-tablette/` 20, PNG de `connexion/`) **seulement après** décision
    binaires du risque n° 4.
11. **Packaging** : `packaging/` 12 modifiés + 2 nouveaux + `assets/logo/yourcut.ico`,
    `scripts/bench-effets.sh`, `scripts/release-notes.py`, `scripts/test-release-notes.sh`.

Après chaque commit : `git status --porcelain --untracked-files=all | wc -l` doit
décroître du nombre annoncé ; push seulement sur accord (aucun push fait ici).

## Non vérifié

Contenu des diffs et des fichiers non suivis, secrets éventuels dans le contenu,
état des tests/CI sur cet arbre, complétude des tranches `agent_*`, et si d'autres
agents écrivent encore (horodatages récents constatés). Audit git uniquement.
