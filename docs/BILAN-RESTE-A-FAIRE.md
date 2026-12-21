# YourCut AI by Quantum — bilan corrigé des 50 tâches

Mis à jour le 2026-12-21 à 01:52 CET, HEAD `8bf59ae` (= `origin/main`
au moment de l'audit). Méthode : skill `evidence-based-completion` —
un commit ou des tests verts sont un indice, pas une preuve sur la
surface réelle ; tout ce qui n'a pas été vérifié est listé comme tel.
Aucun commit fait par cet audit (zone docs uniquement).

## Preuves fraîches de cet audit (2026-12-21 ~01:50 CET)

- `python3 -m unittest discover -s yourcut -p 'test_*.py'` :
  **426 tests, OK, 88,5 s** (catalogue : 748 commandes,
  sha256 `5c7e87a8…f9439009` affiché par les tests).
- `python3 yourcut/templates/validate_templates.py` : **OK, 6 templates**.
- `python3 packaging/validate.py` : **ÉCHEC** — « marque amont dans
  `scripts/licences.sh` » et « marque amont dans
  `scripts/sync-upstream.sh` » (scripts vague 5 non commités, en cours
  par d'autres agents). Conséquence : `scripts/test-stage-linux-tarball.sh`
  échoue aussi (« packaging/validate.py échoue, staging annulé »).
- Shorts locale `.cache/shorts-phase0/out/yourcut-shorts-phase0.mp4`
  (non commitée) : ffprobe = 1080×1920, 30 fps, 23,21 s, 29 426 317 o,
  piste audio présente. QA visionnée non refaite par cet audit.
- Arbre de travail : 28 entrées modifiées/non suivies au moment de
  l'audit = vague 5 en cours par d'autres agents (fonds Effets/Audio,
  web, deny.toml, sync-upstream, installeurs, release-test…). Rien de
  tout cela n'est commité ni prouvé ici.

## Légende

- ✅ code commité + tests locaux verts (preuve fraîche ou du commit)
- 🟡 code commité, surface réelle (GUI/appareil/service) non vérifiée
- ⚠️ partiel : artefact local ou maillon live manquant
- 🟠 en cours, non commité (autre agent, vague 5)
- ⬜ à faire, aucun code trouvé

## Compteur honnête

38 tâches ✅/🟡 commitées · 3 ⚠️ partielles (13, 15, 33) ·
8 🟠 en cours non commitées (41–47, 50) · 1 ⬜ à faire (49).
Total 50. Aucune tâche GUI n'a été vérifiée sur l'app réelle lancée
par cet audit : « commité » ne veut pas dire « vu fonctionner ».

## Vague 0 — porte
| # | Tâche | Statut | Commit | Preuve | Non vérifié |
|---|---|---|---|---|---|
| 0 | Verdict build CI + artefact SHA256 | 🟡 | — | progress.md : CI verte 01:25, run 50699517960, SHA256 OK (rapporté) | run non revérifié par cet audit |

## Vague 1 — identité et style
| # | Tâche | Statut | Commit | Preuve | Non vérifié |
|---|---|---|---|---|---|
| 1 | Renommage visible Montage | 🟡 | `3f3f1fd` | 94 fichiers, tests UI ajustés | GUI réelle lancée/capture |
| 2 | Renommage visible Effets | 🟡 | `2bd8166` | 59 fichiers | GUI réelle |
| 3 | Renommage visible Audio | 🟡 | `2d8e64a` | 107 fichiers | GUI réelle |
| 4 | Thème quantum.royal Montage | 🟡 | `3f3f1fd`, fond rendu `8bf59ae` | `background_render.rs` +423 l. | capture réelle (QA fond en cours, 🟠) |
| 5 | Tokens Effets bleu royal | 🟡 | `2bd8166` | diff commité | rendu réel/contraste vu |
| 6 | Tokens Audio bleu royal | 🟡 | `2d8e64a` | diff commité | meters vus en réel |
| 7 | Icônes Y Nova Cut Montage/Effets | 🟡 | `5ae4890`, `3f3f1fd`, `2bd8166` | assets commités | rendu OS/dock réel ; Audio non cité |
| 8 | Packaging YourCut CI | ⚠️ | `443468e`, staging `8bf59ae` | identité Linux/macOS/Windows/Flatpak | **validate.py ÉCHEC aujourd'hui** (scripts vague 5) |
| 9 | i18n FR+EN | 🟡 | `3f3f1fd`, `2d8e64a` | diffs commités | langues gelées/taille non mesurées |
| 10 | Web hors build, job WASM séparé | 🟡 | `0a839f9`, `eca0d69`, `ecf38bd` | workflow manuel + SHA corrigé | run WASM réel non vérifié |
| 11 | .gitignore durci + LICENSES/ | ✅ | `93fbcd9`, `eca0d69` | LICENSES Apache/MIT/OFL, NOTICE composite, MODIFICATIONS-CRAFT.md | licences transitives = tâche 44 |
| 12 | CI matrice 3 apps CLI+GUI | 🟡 | `0a839f9`, `ecf38bd` | workflows commités, annulation PR seulement | dernier run CI non revérifié ici |

## Vague 2 — utilisable prouvé
| # | Tâche | Statut | Commit | Preuve | Non vérifié |
|---|---|---|---|---|---|
| 13 | Voix Kokoro + voix Shorts | ⚠️ | — (artefact local) | `.cache/…/voix-shorts-ff_siwis.wav` + finale.wav présents | non commité, écoute non refaite |
| 14 | Captions faster-whisper | 🟡 | `0cd2883`, `e84d87f`, `8bf59ae` | code + tests dans les 426 verts | transcription réelle modèle chargé non prouvée |
| 15 | Export Shorts + QA, rien publié | ⚠️ | scripts `0cd2883` | MP4 local ffprobe ci-dessus | QA visionnée non refaite, non commité |
| 16 | FFmpeg presets sociaux | ✅ | `0cd2883`, `e84d87f` | moteur typé confiné + tests verts | encodage long réel non mesuré |
| 17 | Ducking voix Audio | 🟡 | `2d8e64a` | automation commitée | écoute/mesure réelle |
| 18 | Presets loudness -14/-16/-23 | 🟡 | `2d8e64a` | presets commités | mesure LUFS sur sortie réelle |
| 19 | Fonds modifiables Montage | 🟡 | `3f3f1fd`, rendu `8bf59ae` | modèle+UI+rendu commités | capture GUI réelle |
| 20 | QA rendu yourcut/qa | ✅ | `0cd2883`, `e84d87f` | tests synthétiques dans les 426 | QA sur rendu utilisateur réel |

## Vague 3 — noyau IA (tout dans `e84d87f`, 35 fichiers, +16 136 l.)
| # | Tâche | Statut | Commit | Preuve | Non vérifié |
|---|---|---|---|---|---|
| 21 | Bundle projet.yourcut schéma v1 | ✅ | `e84d87f` | bundle+migrations+tests verts | projet réel utilisateur |
| 22 | Journal hash-chaîné + WAL + snapshots | ✅ | `e84d87f` | journal/snapshots+tests verts | crash machine réelle |
| 23 | Undo/redo lots atomiques | ✅ | `e84d87f` | operations+tests verts | branché à la GUI Craft : non prouvé |
| 24 | Confinement dossiers fail-closed | ✅ | `e84d87f` | confinement+tests verts | intégration apps réelles |
| 25 | Registre asset_id + import approuvé | ✅ | `e84d87f` | assets+tests verts | import réel approuvé en UI |
| 26 | Catalogue commandes + allowlist | ✅ | `e84d87f` | 748 commandes, sha256 affiché aux tests | catalogue = commandes réelles des 3 apps |
| 27 | Outils sémantiques lecture | ✅ | `e84d87f` | semantic/read_tools+tests verts | lecture projet Craft réel |
| 28 | plan_preview + approbation hash + idempotence | ✅ | `e84d87f` | plan/idempotence+tests verts | approbation UI réelle |
| 29 | Tests crash/concurrence/idempotence | ✅ | `e84d87f` | test_crash_concurrence dans les 426 | — |
| 30 | Tests sécurité traversée/symlink/injection | ✅ | `e84d87f` | test_securite dans les 426 | audit externe |

## Vague 4 — MCP et rajouts (tout dans `8bf59ae`, 84 fichiers, +17 445 l.)
| # | Tâche | Statut | Commit | Preuve | Non vérifié |
|---|---|---|---|---|---|
| 31 | Scopes quantum:yourcut read/write + consentement | ✅ | `8bf59ae` | `yourcut/mcp/scopes.py` + test_scopes verts | écran consentement Quantum réel non branché |
| 32 | Guide IA ch. 06-yourcut | ✅ | `8bf59ae` | `docs/guide-ia/06-yourcut-montage.md` (725 l.) | lecture par une IA externe |
| 33 | MCP Quantum live list-tools | ⚠️ | `8bf59ae` | serveur MCP **local stdio** + tests serveur verts | **branchement Quantum live non prouvé** |
| 34 | Rajout PySceneDetect | ⚠️ | `8bf59ae` | repli FFmpeg + faux worker testés ; README : backend absent de la machine | vrai PySceneDetect installé/exécuté |
| 35 | Rajout silences proposition approuvée | ✅ | `8bf59ae` | moteur + tests synthétiques verts | auto-editor réel sur vidéo réelle |
| 36 | Pocket TTS clonage consentement bloquant | ✅ | `8bf59ae` | consent.py bloquant + tests verts | clonage Pocket réel exécuté |
| 37 | Moteur Blender templates bpy | 🟡 | `8bf59ae` | 2 templates + tests verts | rendu Blender réel |
| 38 | Moteur MLT/melt interchange | 🟡 | `8bf59ae` | interchange + tests verts | melt réel installé/exécuté |
| 39 | Moteur OBS capture/direct | 🟡 | `8bf59ae` | client + tests protocole verts | OBS réel connecté, direct réel |
| 40 | Export presets + OTIO/EDL/FCPXML, publication approuvée | ✅ | `8bf59ae` | export/publish + tests verts | import dans un autre logiciel ; publication réelle non faite (volontaire) |

## Vague 5 — complet et distribution
| # | Tâche | Statut | Commit | Preuve | Non vérifié |
|---|---|---|---|---|---|
| 41 | Fork craft-libs revs + vrai verre dépoli/fonds | 🟠 | fond Montage `8bf59ae` | non commité : `scripts/check-craft-libs.sh`, `docs/craft-libs/`, `scripts/qa-fond.py`, `docs/qa-fond-royal.md` | revs alignées prouvées, capture verre réel |
| 42 | Fonds Effets/Audio store de suite | 🟠 | — | non commité : `theme/` Effets+Audio, frame/header/app modifiés | tout : build, rendu, persistance |
| 43 | Interface tablette/téléphone web | 🟠 | — | non commité : `yourcut/web/` (PWA + tests) | appareil réel tablette/téléphone |
| 44 | cargo deny/about licences transitives CI | 🟠 | — | non commité : `deny.toml` ×3, `scripts/licences.sh`, `THIRD-PARTY.md` | job CI branché ; validate.py échoue sur licences.sh |
| 45 | Installeurs Linux/Windows/macOS + SHA256 | 🟠 | staging Linux `8bf59ae` | non commité : `build-dmg.sh`, `build-installer.ps1` + tests | aucun installeur produit/vérifié ; test staging échoue aujourd'hui |
| 46 | Release GitHub, 6 preuves | 🟠 | — | non commité : `.github/workflows/release-test.yml` ; accord test Nlox 01:28 (progress.md) | aucune release publiée vérifiée, 6 preuves non réunies |
| 47 | Sync upstream hebdomadaire | 🟠 | — | non commité : `scripts/sync-upstream.sh`, `docs/SYNC-UPSTREAM.md` | aucune sync réelle ; validate.py échoue sur le script |
| 48 | Templates motion Quantum Effets | ✅ | `8bf59ae` | validate_templates OK : 6 templates (preuve fraîche) | rendu dans Effets réel |
| 49 | Collaboration/import projet partagé sandboxé | ⬜ | — | aucun code trouvé (grep collaboration/partagé) | tout |
| 50 | Relecture licence + risque marque avant stores | 🟠 | base `eca0d69` | non commité : `docs/licence-relecture.md` (préparation, pas un avis juridique), `docs/audit-securite-final.md` | conclusion juridique, stores |

## Reste à faire, par priorité

1. **Débloquer packaging** : corriger la marque amont dans
   `scripts/licences.sh` et `scripts/sync-upstream.sh` (vague 5) →
   validate.py vert → staging Linux retesté (tâches 8/44/45/47).
2. **Committer la vague 5 par lots prouvés** (41–47, 50) : chaque lot
   avec sa preuve réelle (capture fond, appareil web, deny CI vert,
   installeur + SHA256, sync à blanc), pas seulement des fichiers.
3. **Tâche 49** collaboration/import sandboxé : à coder.
4. **Maillons live manquants** : MCP Quantum branché list-tools (33),
   vrai PySceneDetect (34), Blender/MLT/OBS réels (37–39),
   faster-whisper réel (14), GUI des 3 apps lancées et capturées
   (1–7, 17–19), release de test publiée + vérifiée (46).
5. **Artefacts locaux à décider** : voix/Shorts `.cache/` (13, 15) —
   publier pour test (autorisé 01:28) ou archiver, mais ne pas les
   compter comme livrés tant qu'ils restent en `.cache/`.
