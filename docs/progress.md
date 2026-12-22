# YourCut — journal de progression autonome

Autorisation Nlox 2026-12-21 01:26 : continuer phase par phase en
continu pendant son absence (plusieurs heures), minimum 15 agents IA
en même temps par phase, skills réels, zones exclusives.
Limites : aucun achat, aucun secret, intégration un commit par
tâche, build vert à chaque pas, debug/corriger/réessayer jusqu'à
parfait. Publication pour test autorisée par Nlox le 2026-12-21
à 01:28 (« Tu peux publier pour test si tu veux a chaque fois ») :
releases de test et vidéo de test publiables à chaque phase.

## État au 2026-12-21 01:52 CET (audit vague 5, zone docs)

HEAD `8bf59ae` = `origin/main`. Détail tâche par tâche :
`docs/BILAN-RESTE-A-FAIRE.md` (tableau 50 tâches corrigé).
Compteur honnête : **38 ✅/🟡 commitées · 3 ⚠️ partielles (13 voix,
15 Shorts, 33 MCP live) · 8 🟠 en cours non commitées (41–47, 50) ·
1 ⬜ à faire (49 collaboration)**.

- Vagues 1+2 commitées : Montage `3f3f1fd`, Effets `2bd8166`,
  Audio `2d8e64a`, packaging `443468e`, licences `93fbcd9`,
  CI `0a839f9`, rajouts QA/FFmpeg/captions `0cd2883`.
  GUI réelles jamais capturées par l'audit : rendu non vérifié.
- Licences/sécurité `eca0d69` : NOTICE composite Craft,
  MODIFICATIONS-CRAFT.md, gitignore pycache/secrets, SHA WASM.
  Correctifs CI `ecf38bd` (lock sha2, workflow WASM).
- Vague 3 noyau IA `e84d87f` : bundle/migrations, journal WAL,
  snapshots, opérations, confinement, assets, catalogue allowlist,
  sémantique/lecture, plan/idempotence, tests crash/sécurité.
- Vague 4 MCP+rajouts `8bf59ae` : serveur MCP **local stdio**
  scopes `quantum:yourcut:read/write`, adaptateur Craft allowlist,
  guide IA ch. 06, moteurs scènes/silences/voix/Blender/MLT/OBS,
  export OTIO/EDL/FCPXML + publication approuvée, aperçus QA,
  templates Quantum (tâche 48), staging Linux, fond royal Montage.
  **MCP Quantum live (33) non branché/prouvé** ; PySceneDetect (34)
  absent de la machine, repli FFmpeg seul prouvé.
- Vague 5 en cours par d'autres agents, **rien de commité** au
  moment de l'audit (28 entrées dans l'arbre) : craft-libs/fond
  royal (41), fonds Effets/Audio (42), web tablette/téléphone (43),
  deny.toml ×3 + THIRD-PARTY.md (44), installeurs dmg/ps1 (45),
  release-test.yml (46), sync-upstream (47), relecture licence (50).
  Tâche 49 collaboration : aucun code trouvé.

## Preuves fraîches (audit 01:50 CET, skill evidence-based-completion)

- `python3 -m unittest discover -s yourcut -p 'test_*.py'` :
  **426 tests OK** (88,5 s).
- `validate_templates.py` : **OK, 6 templates**.
- `packaging/validate.py` : **ÉCHEC** — marque amont dans
  `scripts/licences.sh` et `scripts/sync-upstream.sh` (non commités) ;
  `test-stage-linux-tarball.sh` échoue en conséquence. À corriger
  avant tout commit vague 5 touchant packaging/licences/sync.
- Shorts `.cache/shorts-phase0/` : MP4 1080×1920, 30 fps, 23,21 s
  (ffprobe), voix Kokoro locale ; artefact non commité, QA visionnée
  non refaite, rien publié à ce stade.

## Non vérifié (explicite)

GUI des 3 apps lancées/capturées · dernier run CI · run WASM ·
MCP Quantum live list-tools · PySceneDetect/Blender/MLT/OBS réels ·
faster-whisper modèle chargé · ducking/loudness mesurés · appareil
tablette/téléphone réel · installeurs produits + SHA256 · release
publiée · sync upstream réelle · conclusion licence/marque.

## Prochaines étapes

1. Corriger licences.sh/sync-upstream.sh → validate.py vert.
2. Committer la vague 5 par lots avec preuve réelle par lot.
3. Coder la tâche 49 (collaboration/import sandboxé).
4. Brancher et prouver le MCP Quantum live (33), puis release de
   test publiée et vérifiée (46, accord Nlox 01:28).

## Checkpoint 2026-12-21 02:40 CET (coordinateur autonome)

- Vagues 1-5 poussées : eca0d69, ecf38bd, e84d87f, 8bf59ae, ee6a4e8.
- 30 agents (3/tâche, 10 tâches) intégrés : 1ec22c4 (correctif build
  Montage fond royal E0308, tokens verre AA, plan fork craft-libs,
  roadmap parité, fiches Shorts/appareil/release, patch préparation
  MCP local) + 153fb8f (PWA icônes/offline/responsive, relais MCP
  durci, staging Linux durci, licence relecture, contraste Audio).
- Preuves fraîches : web 18 tests OK, mcp 88 tests OK, service-worker
  node OK, qa-fond 92 contrôles 0 écart, packaging validate OK,
  Blender réel (lower-third + title-3d alpha) OK, OBS absent prouvé
  (faux serveur 30/30), MLT/PySceneDetect absents (repli FFmpeg),
  captures PWA 390/800/1280 dans docs/captures/, planche Shorts vue.
- CI 50708839532 (153fb8f) + installeurs 50708865494 en cours.
- MCP Quantum : yourcut.* déployé puis RETIRÉ du live (revert 3c01efb)
  sur décision Nlox 02:20-02:25 ; redéploiement en DERNIÈRE étape
  absolue seulement, après tout le reste (02:28-02:29).
- Shorts : MP4 prêt, SHA256 9d409f32..., -14,18 LUFS ; publication
  test = asset de la prerelease GitHub, pas YouTube sans accord clair.
- Non vérifié : GUI natives lancées, appareil réel Nlox, juriste
  licence/marque (risque marque élevé documenté), signatures payantes.

## Checkpoint 2026-12-21 03:45 CET
- CI 3 apps verte ubuntu-22.04 (50715642888), licences cargo-deny verte,
  packaging vert. Release test v0.1.0-test publiée (tarball Linux +
  Shorts + SHA256SUMS) : https://github.com/deathminecraftyt-a11y/YourCut-ai/releases/tag/v0.1.0-test
- GUI réelles lancées Xvfb : Effets et Audio capturées (docs/captures/),
  Montage fond seul -> thème quantum.royal invalide découvert et corrigé
  (accent.solid/border, radius complet), rebuild en cours.
- Moteurs réels : Blender, MLT melt 7.22, PySceneDetect 0.7.4 (6 scènes
  exactes sur Shorts), FFmpeg ducking mesuré, OBS absent (faux serveur).
- Installeurs : Linux OK, Windows build OK mais validate.py échoue sur
  runner (sortie désormais affichée), macOS en cours.
- MCP Quantum yourcut.* : toujours en dernier, non déployé.

## Checkpoint 2026-12-21 ~06:20 CET (coordinateur)
- Bug Montage UI invisible corrigé d88a912 (fond peint en tête de frame), CI 50732470000 success, capture Home réelle 9ad0aec.
- Release test v0.1.0-test: tarball Linux à jour (sha 99f7d0c3…), DMG macOS non signé (43458fa3…), Shorts MP4, SHA256SUMS.
- Installeurs run 50727452566: Linux success, Windows/macOS en cours (validate Windows sortie visible).
- MCP Quantum final préparé localement branche yourcut-final (cherry-pick yourcut sur 61 outils, conflits résolus, 73 outils, guide v1.7.0, tests 197/197) — push/déploiement EN DERNIER après installeurs.

## Checkpoint 2026-12-21 ~10:38 CET
- Installeurs run 50747143939: Linux success, macOS success (DMG release sha 92fb07fd…), Windows failure MSI PowerShell Count (validate.py Windows corrigé eafe0dc/7c16d33, staging OK).
- Correctifs MSI f08ade3 (@() tableaux), cache-on-failure 56491bd, nouveau run 50771871277.
- MCP final toujours en attente du MSI (dernier), prêt localement 73 outils guide v1.7.0 tests 197/197.

## Ordre Nlox 2026-12-21 13:12 CET
Short de test repoussé après MCP. Ordre final: installeur Windows, release complète, captures, parité/moteurs, licence, déploiement yourcut.* MCP Quantum + retest, PUIS Short QA + publication test en dernier.
- Règle Nlox 13:22: runs locaux d'abord, GitHub seulement Windows/macOS réel + confirmation finale; regrouper correctifs, preuve locale avant push. Appliqué: validate.py OK local, MCP 108 tests OK local, audit statique MSI (pas de pwsh/dotnet local).
- Nlox 14:04: plus de minutes GitHub ce mois, aucun nouveau run, local d'abord, push main [skip ci]. Run installeurs 50792250403 annulé (Linux/mac success, Windows cancelled, MSI reporté). Scenes worker -P prouvé local venv 11 tests OK. Connexion Quantum: spec docs/connexion-quantum/ + prototype yourcut/connexion/ 21 tests OK.

## Checkpoint 2026-12-22 ~14:45 CET (coordinateur relancé)
- Web déployée https://yourcut-web.vercel.app : HTTP 200 vérifié.
- CI run 51062959323 (86dcf8e) : check rapide vert, gitleaks vert,
  3 jobs Craft rouges. Causes lues dans les logs :
  soundcraft 1 test grid_lines (correctif local clips.rs par un autre
  agent, non commité) ; effectcraft 5 tests (prefs panel_fill glass,
  i18n catalogues non rebrandés hors fr, repaint fond 1re frame +
  repli photo animé) ; filmcraft 8 tests dont 6 « langue non offerte »
  (feature all-languages absente du build test, défaut produit FR+EN),
  perf_ui repaint, workspaces_ui panneaux.
- Correctifs coordinateur en cours (zones libres, mcp/ réservé aux
  agents actifs) : effectcraft prefs/i18n/background, filmcraft
  all-languages en dev-dependency. Preuve locale en attente (cargo).
- MCP yourcut.* : toujours NON déployé, en dernier, terminé/prouvé.
- Non vérifié : CI verte complète, perf_ui/workspaces_ui filmcraft,
  appareil réel, compte Quantum serveur (scope/client_id), licence.

## Inventaire intégration 2026-12-22 ~15:05 CET (main 75f8f9f)
- `git status` complet : 14 modifiés + 1 non suivi, aucun staged,
  main synchrone avec origin/main avant ce commit.
- Autre équipe, EXCLUS (non touchés, non commités, preuve cargo en
  attente) : 13 fichiers craft — effectcraft prefs.rs, i18n.rs,
  i18n/ui.rs, theme/background.rs ; filmcraft Cargo.toml + tests it/
  clip_audio_ui, clip_dialogs_ui, graphics_notice_ui,
  marker_color_keys_ui, menus_ui, perf_ui, scripted, workspaces_ui.
- Ignorer ici : `docs/mcp-quantum-yourcut-staged.patch` non suivi —
  patch du dépôt quantum-mcp (server/, guide 06-yourcut), pas de
  YourCut ; périmé (73 outils/guide v1.7.0 annoncés, réel 107/v1.21.0) ;
  déploiement yourcut.* toujours en dernier, non fait. À régénérer
  dans quantum-mcp le moment venu, ne pas appliquer tel quel.
- Intégré : ce checkpoint docs/progress.md seul (commit atomique).
  Preuves revérifiées : https://yourcut-web.vercel.app HTTP 200 ;
  CI run 51062959323 = failure sur 86dcf8e (gh) ; git diff --check OK ;
  aucun secret réel dans progress/patch (motifs regex seulement).
- Reste exact : intégrer les 13 craft après preuve locale cargo par
  l'équipe propriétaire, CI verte complète, perf_ui/workspaces_ui,
  appareil réel, compte Quantum serveur, licence/marque, puis en
  tout dernier déploiement yourcut.* MCP + Short.
