# YourCut AI by Quantum — registre des manquants priorisés

Créé le 2026-12-21 au soir (zone docs uniquement, aucun code produit
touché, aucun commit/push par cette tâche). HEAD au moment de la
rédaction : `40f4a05`. Arbre en dérive multi-agents : des zones non
suivies existent déjà (`yourcut/catalogue/`, `yourcut/community/`,
`yourcut/wave20/`, `yourcut/engines/edit_effects/`,
`yourcut/engines/music/`, captures) — **rien de non commité n'est
compté comme livré ni prouvé ici**.

## Sources utilisées (preuves)

| Source | Date/état | Ce qu'elle prouve |
|---|---|---|
| Edit Gojo test local `~/workspace/yourcut-short-gojo/edit-reel/RAPPORT-YOURCUT.md` | 2026-12-21, rejeté par Nlox (pas de vraie synchro, musique placeholder) | 11 manquants notés sur un vrai montage |
| Edit Gojo synchronisé `~/workspace/yourcut-short-gojo/edit-sync/RAPPORT-SYNC.md` | 2026-12-21, QA pass 13,97 s, -14,03 LUFS | 9 manquants restants après synchro réelle |
| `docs/AUDIT-CRAFT-SYNTHESE.md` + `docs/audit-craft/` (30 rapports) | 2026-12-21 | Base Craft, limites style/sécurité/licences |
| `docs/audit-securite-final.md` | base `8bf59ae` (vague 4) | P0/P1/P2 avant public — **à re-vérifier sur HEAD actuel**, plusieurs points traités depuis (tâches 1, 3, 9) |
| `docs/revue-bugs.md` | QA Linux, critic-loop | 9 bugs rejugés + bugs manqués |
| `docs/catalogue/MATRICE-1320.md` | 1 320 fonctionnalités classées | Totaux et détail par section (§2 ci-dessous) |
| `docs/plan-concret/tache-01…13*.md` (40 checkpoints) | 2026-12-21 soir | « Non vérifié / reste » de chaque tâche du plan 13 |
| `docs/BILAN-RESTE-A-FAIRE.md`, `docs/progress.md` | 01:52 puis checkpoints jusqu'à ~14:04 | État vagues 1-5, release test, ordre Nlox |
| `docs/roadmap-parite.md`, `docs/qa-appareil-reel.md`, `docs/licence-relecture.md` | 2026-12-21 | Vagues 6-11, protocole appareil, risques licence/marque |

## Échelle

- **Priorité** : P0 = bloque distribution publique, MCP Quantum ou
  montage réel demandé par Nlox · P1 = bloque un usage quotidien ·
  P2 = parité pro / durcissement · P3 = long terme / niche.
- **Impact** : 5 = produit inutilisable/invendable sans · 1 = confort.
- **Preuve** : source exacte ; « rapporté » = non revérifié ici.
- **Zone** : zone exclusive suggérée pour l'agent qui corrigera.

---

## 1. Synthèse catalogue — les 1 320 fonctionnalités

Totaux de `docs/catalogue/MATRICE-1320.md` (recomptés ligne par ligne
le 2026-12-21 au soir, cohérents avec l'en-tête du fichier) :

| Statut | Nombre | Part |
|---|---:|---:|
| `disponible_prouvee_ia` | 10 | 0,8 % |
| `codee_non_prouvee` | 894 | 67,7 % |
| `a_creer` | 282 | 21,4 % |
| `moteur_separe` (GPL/AGPL ou externe, jamais copié) | 82 | 6,2 % |
| `materiel_cloud_licence` | 52 | 3,9 % |
| **Total** | **1 320** | 100 % |

Lecture honnête : le produit est surtout **codé mais non prouvé par
l'IA** (894). Le manquant n°1 n'est pas d'écrire du code, c'est de
**brancher + prouver** (outil IA typé, approbation, test bout en bout
sur média réel, promotion dans la matrice). Les lots catalogue 7a-7f
(médias, export, audio, effets, QC, archivage : 5-6 ids chacun) sont
codés en paquets isolés mais **aucun id n'a été promu**
`disponible_prouvee_ia` : branchement MCP + test IA e2e manquants
(`docs/plan-concret/tache-07*.md`, section « Non vérifié » de chacun).

### Détail par section (recompté)

| Section | Total | Prouvées IA | Codées non prouvées | À créer | Moteur séparé | Matériel/cloud/licence |
|---|---:|---:|---:|---:|---:|---:|
| 1. Projets et espace de travail | 40 | 6 | 26 | 7 | 0 | 1 |
| 2. Importation et gestion des médias | 75 | 2 | 52 | 7 | 11 | 3 |
| 3. Montage vidéo et timeline | 85 | 2 | 73 | 10 | 0 | 0 |
| 4. Transformation de l'image | 33 | 0 | 32 | 1 | 0 | 0 |
| 5. Effets visuels et filtres | 60 | 0 | 49 | 8 | 2 | 1 |
| 6. Masques, incrustation, composition | 42 | 0 | 32 | 3 | 5 | 2 |
| 7. Animation et motion design | 49 | 0 | 42 | 5 | 2 | 0 |
| 8. Titres, textes, typographie | 41 | 0 | 28 | 12 | 1 | 0 |
| 9. Étalonnage et couleur | 55 | 0 | 47 | 6 | 0 | 2 |
| 10. Audio | 76 | 0 | 61 | 7 | 5 | 3 |
| 11. Sous-titres, transcription, traduction | 36 | 0 | 25 | 6 | 5 | 0 |
| 12. IA intégrée | 76 | 0 | 32 | 20 | 16 | 8 |
| 13. Caméra et cinématographique | 32 | 0 | 19 | 12 | 1 | 0 |
| 14. Génération graphique et ressources | 35 | 0 | 16 | 17 | 0 | 2 |
| 15. 3D et effets avancés | 35 | 0 | 15 | 9 | 10 | 1 |
| 16. Formats et compatibilité | 60 | 0 | 45 | 8 | 6 | 1 |
| 17. Exportation et rendu | 60 | 0 | 49 | 5 | 4 | 2 |
| 18. Publication et réseaux sociaux | 40 | 0 | 29 | 7 | 2 | 2 |
| 19. Collaboration et équipe | 40 | 0 | 34 | 1 | 0 | 5 |
| 20. Performance et optimisation | 30 | 0 | 16 | 9 | 0 | 5 |
| 21. Automatisation et scripting | 25 | 0 | 14 | 3 | 7 | 1 |
| 22. Interface et ergonomie | 30 | 0 | 19 | 10 | 0 | 1 |
| 23. Sécurité et données | 25 | 0 | 15 | 8 | 0 | 2 |
| 24. Accessibilité et matériel | 30 | 0 | 21 | 9 | 0 | 0 |
| 25. Pro cinéma/TV/broadcast | 60 | 0 | 27 | 27 | 2 | 4 |
| 26. Immersif, 360°, VR | 25 | 0 | 0 | 25 | 0 | 0 |
| 27. Médias avancés et archivage | 30 | 0 | 21 | 9 | 0 | 0 |
| 28. Qualité et contrôle automatique | 33 | 0 | 32 | 1 | 0 | 0 |
| 29. Productivité créateurs | 32 | 0 | 13 | 19 | 0 | 0 |
| 30. Écosystème avancé | 30 | 0 | 10 | 11 | 3 | 6 |

Priorité de promotion suggérée (impact montage quotidien d'abord) :
sections 3 (timeline), 17 (export), 10 (audio), 2 (médias),
11 (captions), 5/7 (effets/motion), 9 (couleur), 28 (QC), puis 12 (IA).
Sections 25/26/29/14 : gros volumes `a_creer`, impact faible à court
terme pour les Shorts/YouTube de Nlox → P3, ne pas commencer par là.

---

## 2. P0 — bloqueurs distribution, MCP Quantum, compte

| ID | Manquant | Impact | Priorité | Preuve | Zone |
|---|---|---:|---|---|---|
| M-01 | Déploiement `yourcut.*` dans le MCP Quantum unique : patch serveur non appliqué ni testé sur le `main` actuel, aucun endpoint `/yourcut/*` live, retest non exécuté. Décision Nlox : **en toute dernière étape**, après tout le reste | 5 | P0 (dernier) | `tache-12-mcp-quantum.md`, `tache-12c-revocation.md` §6, `progress.md` 02:20-02:29 | MCP Quantum + relais |
| M-02 | Relais local incomplet : écritures en attente d'approbation locale exacte + hash, approbation renforcée (import/rendu/voix/export/création), appairage réel bout en bout, révocation/pause serveur inexistantes (local seulement) | 5 | P0 | `tache-12`, `tache-12b`, `tache-12c`, `tache-12d` (`wired=false`, jeton mémoire seule, QR « bientôt ») | `yourcut/mcp/relay*` + UI appairage |
| M-03 | Client OAuth officiel YourCut absent côté Quantum (natif `CLIENT_ID=None`, web `clientId:null`) : refus fermé, aucun flux live possible ; `/whoami` + émission/rotation/TTL refresh non prouvés serveur | 5 | P0 | `tache-02`, `tache-02b`, `tache-02c` | Connexion + serveur quantum-mcp |
| M-04 | Coffres OS réels non exercés (Keychain/Credential Manager/Secret Service/Keystore Android), transport HTTPS épinglé et entropie Windows/wasm non câblés, écrans Rust `quantum_account.rs` non compilés dans la vraie crate ni capturés | 4 | P0 | `tache-02b`, `tache-02c` | Connexion native + `craft/filmcraft/.../quantum_account.rs` |
| M-05 | Arbitrage opt-in `YOURCUT_CRAFT_RAW_COMMANDS=1` : code/docs le prévoient, le script `scripts/test-craft-raw-doors.sh` exige l'inverse ; tant que non tranché, script rouge sur binaires release. Portes hors MCP à fermer/prouver : CLI `exec`/`run`/`script` à id libre, canal de contrôle GUI, helper hors PATH, tests négatifs sur binaires release | 5 | P0 | `tache-01-mcp-craft.md` ; audit sécurité P0-1 (base `8bf59ae`, à re-vérifier) | MCP Craft `crates/automation` ×3 |
| M-06 | Mapping plan approuvé → CraftCall partiel : 4/10 opérations traduites, 6 restent documentaires ; `jti` non consommé par le chemin Craft (ré-exécution possible dans la fenêtre d'assertion) ; aucun outil MCP n'expose `execute_craft_calls`, aucun vrai binaire Craft testé (faux CLI seulement) | 5 | P0 | `tache-03`, `tache-03b`, `tache-03c` | `yourcut/mcp/` approbation |
| M-07 | Outils canoniques restants : après vagues 1-2 (8 lecture + 7), **19 restants** (opérations core texte/vitesse, moteurs, stores/comptes) ; relais non étendu aux écritures ; estimations non calibrées sur l'appareil de Nlox ; QA fichier sur synthétique seulement | 4 | P0/P1 | `tache-06`, `tache-06b`, `tache-06c` | `yourcut/mcp/registry*` |
| M-08 | Licence/marque : relecture juriste non faite (coexistence vente interdite / Apache-MIT Craft, risque marque « YourCut » documenté élevé) ; notices transitives par paquet incomplètes (`cargo deny`/`cargo about` non exécutés ici, `webpki-root-certs` 1.0.11 non vérifié) ; bundle licence dans un artefact **actuel** non prouvé sur les 3 OS (Linux périmé, DMG non extraits, aucun MSI local) ; contrôle CI post-assemblage jamais tourné sur runners | 5 | P0 avant public/stores | `tache-09` à `tache-09d`, `docs/licence-relecture.md`, audit sécurité P0-2/P0-3 (à re-vérifier) | Licence/packaging/CI |
| M-09 | Installeurs : MSI Windows jamais installé/lancé sur vrai Windows, DMG macOS non signé, signatures/notarisation absentes ; notes de release v0.1.0-test encore à corriger avant partage ; origine commit/run des assets Linux/macOS non renseignée | 4 | P0 avant partage | `tache-09`, `progress.md` 10:38/13:12, `revue-bugs.md` bug 9 | Packaging/CI |
| M-10 | Intégration : prototypes `yourcut/catalogue/` (1 460 fichiers à l'audit 11, non référencés par le produit), `yourcut/pipeline/`, `yourcut/quantum_connection/` vs `yourcut/connexion/` (canonique à trancher), `yourcut/wave20/`, `yourcut/community/` non suivis ; décision requise : commit étiqueté prototypes, tri par vagues, ou exclusion — jamais mélangés au produit | 4 | P0 avant push | `tache-11`, `tache-11b` ; `git status` 2026-12-21 soir | Intégration/coordinateur |
| M-11 | gitleaks CI jamais tourné (faux positifs possibles), historique Git ancien non scanné, binaires non scannés en contenu | 3 | P1 | `tache-11c`, `tache-11d` | CI/sécurité |
| M-12 | Short officiel : préparé en local seulement, publication après MCP prouvé + approbation Nlox sur le fichier exact ; appareil réel, écoute humaine, chaîne/horaire YouTube, anti-doublon non vérifiés | 3 | P0 (dernier, après M-01) | `tache-13`, `tache-13b`, `tache-13c`, `docs/shorts-test.md` | Short/QA |

## 3. P0/P1 — manquants prouvés par l'edit Gojo (vrai montage rejeté puis synchronisé)

C'est la preuve la plus concrète : un edit 15 s demandé par Nlox,
rendu via le MCP local YourCut, rejeté pour absence de synchro/musique,
puis refait synchronisé (13,97 s, QA pass) avec les mêmes manquants
d'effets. Aucun contournement silencieux n'a été accepté.

| ID | Manquant | Impact | Priorité | Preuve | Zone |
|---|---|---:|---|---|---|
| G-01 | Reframe vertical plein cadre depuis source carrée : rendu scale+pad, letterbox noir visible ; crop-fill 9:16 avec placement sujet manquant | 5 | P0 | Gojo reel §2, sync §6 | Moteur rendu/FFmpeg + timeline |
| G-02 | Punch zoom animé + keyframes : `yourcut.keyframe_set` non branché, zoom statique seulement | 5 | P0 | Gojo reel §4, sync §2 ; tâche 8 titres/transitions même cause | Registre/outils + rendu |
| G-03 | Shake impact/handheld : aucun effet shake au catalogue rendu (fade/blur/zoom/color seulement) | 5 | P0 | Gojo reel §3, sync §1 | Effets rendu |
| G-04 | Rotations +6°/−6° : pas d'effet rotation rendu | 4 | P1 | Gojo reel §5, sync §3 | Effets rendu |
| G-05 | Velocity curve 1,5x→0,5x→1,5x : vitesse constante par clip seulement, `clip_speed_set` non branché ; `speed != 1` refusé à l'écriture MCP tant que l'état ne porte pas la vitesse rationnelle | 5 | P0 | Gojo reel §6, sync §4 ; `tache-08b` | Noyau état + registre + rendu |
| G-06 | Transitions whip/slide/flash : `transition_set` non branché, déclarées non rendues (coupe franche + warning) | 5 | P0 | Gojo reel §7, sync §5 ; `tache-08` blocages | `core.operations` + rendu |
| G-07 | Import asset IA : `yourcut.asset_import` déclaré non branché (`write_not_available`), assets placés à la main dans le bundle | 5 | P0 | Gojo reel §1, sync §8 ; `tache-08` import | MCP serveur + noyau assets |
| G-08 | Placement/style captions précis en zone sûre : incrustées bas par défaut, pas de position typée rendue ; titres/templates absents de `tools/list` | 4 | P1 | Gojo reel §8, sync §7 ; `tache-08` titres | Captions/templates + registre |
| G-09 | Détection BPM/drop/accents intégrée + beat-sync IA : analyse faite hors moteur ; génération musique non branchée | 4 | P1 | Gojo sync §9, reel §9 | Moteurs audio/IA |
| G-10 | Bug zoom fort : intensity 0,65-0,9 → échec FFmpeg code 234 reproduit, 0,5 utilisé à la place | 3 | P1 | Gojo reel §10 | Moteur rendu |
| G-11 | Incohérence registre : `render_create` marqué « déclaré non branché » au catalogue CLI alors que le serveur local le rend | 2 | P2 | Gojo reel §11 ; `tache-08` dérive, `tache-12b` | Registre/CLI |
| G-12 | Ducking MCP absent de `tools/list` (`audio_ducking_create` non enregistré, rendu = `amix`) alors que le moteur existe hors MCP | 4 | P1 | `tache-08` blocages | Registre + audio |

Note : `yourcut/engines/edit_effects/` et `yourcut/engines/music/`
sont apparus non suivis le 2026-12-21 au soir (autre agent, probable
réponse à G-03/G-09) — à prouver et intégrer avant de fermer ces ids.

## 4. Reste du plan 13 tâches, par tâche

| Tâche | Manquant restant | Impact | Priorité | Preuve | Zone |
|---|---|---:|---|---|---|
| 1 MCP Craft lecture seule | Voir M-05 ; suites automation complètes à relancer avant intégration | 5 | P0 | `tache-01` | `crates/automation` ×3 |
| 2 Connexion Quantum | Voir M-03, M-04 | 5 | P0 | `tache-02*` | Connexion |
| 3 Approbation signée | Voir M-06 ; 2 échecs `test_server+test_guard` connus au checkpoint 03, à revérifier après intégration ; step-up Quantum publication/clonage fermé hors-ligne | 5 | P0 | `tache-03*` | `yourcut/mcp/` |
| 4 Noyau | Windows/macOS réels non testés (verrous, noms réservés, casse) ; vraie coupure électrique jamais rejouée (preuve par construction fsync) ; fsync dossier Windows impossible en stdlib (no-op documenté), macOS `F_FULLFSYNC` non testé sur Mac réel ; supports réseau/cloud/exFAT sans garantie | 3 | P1/P2 | `tache-04`, `04b`, `04c` | `yourcut/core/` |
| 5 Moteurs bornés | `melt` absent sur la machine : rendu MLT réel non prouvé ici ; Windows Job Object seulement mocké (`NtResumeProcess` à valider sur vrai Windows) ; descendant `setsid` non couvert hors Linux subreaper ; écriture via symlink frais bornée en temps, pas empêchée ; Pocket TTS sans runner, Kokoro poids absents | 4 | P1 | `tache-05`, `05b` | `yourcut/engines/` |
| 6 Outils canoniques 72 | Voir M-07, G-02/G-05/G-06/G-08/G-12 | 4 | P0/P1 | `tache-06*` | Registre MCP |
| 7 Catalogue 1320 | Lots 7a-7f codés isolés, aucun promu : branchement MCP + e2e IA manquants ; UI de chaque lot non faite ; cas limites non prouvés (vidéo longue, HDR/10 bits, LUFS EBU R128 dans le gate QC, NAS/très gros arbres, etc.) | 4 | P1 | `tache-07*` | Catalogue + MCP |
| 8 Montage IA CLI/MCP | Rendu Craft (FilmCraft) de la timeline non vérifié ; appareil réel de Nlox non testé ; OTIO non ouvert dans Resolve/Premiere ; pas de VMAF ; pipeline ne porte pas `source_in` ; bundles déjà corrompus par l'ancien bug split = réconciliation manuelle | 4 | P1 | `tache-08`, `08b` | QA montage/noyau |
| 9 Licence/CI/release | Voir M-08, M-09 ; Flatpak/deb/rpm sans artefact | 5 | P0 | `tache-09*` | Packaging |
| 10 Captures/style | Appareil réel, GPU réel, Wayland non vérifiés ; captures natives 3 apps après fix Craft à refaire ; vue Connexion non capturée/auditée ; « Lower-third » à franciser à la source templates | 3 | P1 | `tache-10` | Web/captures |
| 11 Intégration | Voir M-10, M-11 ; verdict 19:47 : « PAS PRÊT pour intégration/push » (à réévaluer, des commits d'intégration ont suivi : HEAD `40f4a05`) | 4 | P0 | `tache-11*` | Coordinateur |
| 12 MCP Quantum | Voir M-01, M-02 | 5 | P0 dernier | `tache-12*` | MCP/relais |
| 13 Short officiel | Voir M-12 | 3 | P0 dernier | `tache-13*` | Short |

## 5. Audit sécurité et bugs GUI — reste à re-vérifier sur HEAD actuel

L'audit sécurité date de la base `8bf59ae` ; les tâches 1/3/5/9 ont
traité une partie. Ne pas fermer sans re-audit sur binaire livré.

| ID | Manquant | Impact | Priorité | Preuve | Zone |
|---|---|---:|---|---|---|
| S-01 | Confinement couche 2 absent côté moteurs Craft : CLI `exec`/`run` sans racines d'automation, course TOCTOU théorique | 4 | P1 avant écriture IA non supervisée | Audit sécu P1-5 | Craft CLI + adaptateur |
| S-02 | Environnement hérité (jetons inclus) et `stdin` non fermé sur FFmpeg/scènes/silences/MLT, incohérent avec la règle env minimal | 3 | P1 | Audit sécu P1-6 | `yourcut/engines/` |
| S-03 | Erreurs moteurs partiellement brutes (`stderr` avec chemins locaux) vers l'appelant MCP | 3 | P1 | Audit sécu P1-7 | Moteurs/MCP |
| S-04 | Plafond de sortie adaptateur après lecture complète ; `--root` défaut `.` à encadrer dans le guide public (jamais le home) | 2 | P2 | Audit sécu P2-8/9 | MCP local |
| B-01 | Bugs GUI confirmés QA Linux : thème clair Montage (P0, corrigé depuis selon `progress.md` 06:20 — capture finale à refaire, tâche 10), noms/versions internes visibles (P0), `--help` Effets inconnu (P1), titre tronqué 640 px (P1), fenêtre Effets non maximisée + lien Discord (P1), warnings doublons + check de mise à jour (P1), UI anglaise non prouvée → retest obligatoire (P1) | 3-4 | P0/P1 | `docs/revue-bugs.md` bugs 1-9 | GUI Craft ×3 |
| B-02 | Bugs manqués par la QA : double barre de menus Montage, onglets tronqués à 1600 px, accueil Montage vide, Audio hors charte (verts/jaunes/rouges saturés), installation tarball manuelle, 697 Mo extraits jamais questionnés, projet corrompu non testé | 3 | P1/P2 | `docs/revue-bugs.md` § bugs manqués | GUI/packaging |
| B-03 | Style : egui sans backdrop-blur, surfaces opaques exigées par le format de thème ; vrai verre dépoli + fond modifiable couleur/photo/vidéo demande du code fork craft-libs ; moniteur/scopes neutres opaques assumés | 3 | P2 | `AUDIT-CRAFT-SYNTHESE.md` | craft-libs/thème |

## 6. Preuves produit et appareil réel (vague 6 roadmap)

| ID | Manquant | Impact | Priorité | Preuve | Zone |
|---|---|---:|---|---|---|
| Q-01 | Aucun test sur appareil réel de Nlox (tablette SM-X115 / téléphone) : PWA lecture seule démo, pas l'app de montage ; protocole prêt, jamais exécuté | 4 | P1 | `docs/qa-appareil-reel.md` état honnête | Web/QA |
| Q-02 | GUI natives : captures finales clair/sombre des 3 apps après corrections, focus clavier, reduced-motion, hover — non prouvés | 3 | P1 | `tache-10`, `tache-02c` | GUI/captures |
| Q-03 | Moteurs réels inégalement prouvés : Blender/MLT/PySceneDetect/ducking mesurés selon `progress.md` 03:45, mais OBS absent (faux serveur), faster-whisper modèle chargé, Pocket TTS clonage réel, Ardour/Natron non prouvés | 3 | P1 | `progress.md`, `tache-05*`, bilan tâches 14/34/36-39 | Moteurs |
| Q-04 | Collaboration/import projet partagé sandboxé : aucun code trouvé au bilan (tâche 49/50) ; communauté locale codée non suivie, backend public + application dans le rendu Craft + appareil réel non prouvés | 3 | P2 | Bilan tâche 49 ; `git status` (`yourcut/community/`) | Collab/communauté |

## 7. Parité long terme (roadmap vagues 7-11, résumé)

Détail et preuves de sortie dans `docs/roadmap-parite.md`. Ordre
recommandé par la roadmap, inchangé ici :

| Vague | Manquants principaux | Impact | Priorité | Zone |
|---|---|---:|---|---|
| 7 Montage quotidien CapCut/Premiere | Captions karaoké GUI+IA, montage par le texte, recadrage intelligent 16:9→9:16 suivi sujet, proxies + file de jobs, autosave/récupération visuelle, smart bins, rampes vitesse/stabilisation, clips imbriqués/multicam, bibliothèque assets libres, templates Shorts | 5 | P1 après P0 | Montage/captions/noyau |
| 8 Couleur + audio pro Resolve/Fairlight | Scopes temps réel, LUT .cube, OpenColorIO/ACES, HDR, EQ/comp/de-esser GUI+IA, débruitage/stems Demucs, mixage multipiste loudness, plugins LV2/VST sandboxés | 4 | P2 | Couleur/audio/moteurs |
| 9 IA créative | Montage automatique complet approuvable, recherche sémantique rushes, détourage SAM 2/rembg, upscale/interpolation, traduction/doublage consenti, génération B-roll libre, hooks/titres | 4 | P2 | Noyau/moteurs GPU |
| 10 Effets/motion Fusion/AE | Graph editor keyframes, masques/roto IA, nodal Natron/OpenFX, caméra/texte 3D Blender, expressions sandboxées, templates motion partageables, Manim | 4 | P2/P3 | Effets/moteurs |
| 11 Collab/mobile/stores | Revue commentée, collab temps réel, AAF/import Kdenlive-Shotcut-OpenShot, apps mobiles natives, signature/stores (après licence/marque), sync cloud chiffrée opt-in | 3 | P3 | Collab/mobile/packaging |

Hors roadmap (décisions Nlox, ne pas rouvrir sans lui) : MCP Quantum
en dernier, aucun code GPL copié (moteurs séparés), aucun achat,
publication Short après MCP prouvé.

## 8. Ordre de fermeture recommandé

1. **Montage réel d'abord** (preuve Gojo) : G-01, G-07, G-06, G-02,
   G-05, G-03, puis G-04/G-08/G-09/G-10/G-12 — retester le même edit
   Gojo synchronisé, verdict Nlox.
2. **Brancher/prouver le catalogue** par sections quotidiennes
   (3, 17, 10, 2, 11) : promouvoir des ids dans la matrice, pas
   seulement coder des prototypes (M-10).
3. **Fermer les portes** : M-05 (arbitrage opt-in), M-06 (mapping
   10/10 + jti), S-01 à S-03, re-audit sécurité sur binaire livré.
4. **Compte + relais** : M-03, M-04, M-02 (client officiel, whoami/
   refresh, coffres réels, appairage/révocation).
5. **Distribution** : M-08, M-09 (juriste, notices, bundle licence
   prouvé par extraction, MSI/DMG installés en réel, notes corrigées).
6. **Preuves appareil** : Q-01, Q-02, B-01/B-02 retestés.
7. **En dernier, dans cet ordre** : M-01 déploiement `yourcut.*` MCP
   Quantum + retest live, puis M-12 Short officiel + approbation Nlox.

## Non vérifié par ce registre

- Aucun code relu ni test relancé pour ce document : compilation,
  rendu, appareil réel, CI et live MCP sont rapportés depuis les
  sources ci-dessus, datées du 2026-12-21.
- L'audit sécurité et le bilan datent de bases antérieures
  (`8bf59ae`, 01:52) : leurs P0/P1 doivent être re-vérifiés sur HEAD
  `40f4a05` + arbre non commité avant fermeture.
- Les zones non suivies (`catalogue/`, `community/`, `wave20/`,
  `engines/edit_effects/`, `engines/music/`) n'ont pas été auditées
  ici ; elles peuvent déjà fermer certains ids (notamment G-03/G-09,
  Q-04) une fois prouvées et intégrées.
- Aucun rapport Gojo n'existe dans `docs/` du dépôt : les sources
  Gojo sont hors dépôt (`~/workspace/yourcut-short-gojo/`), citées
  telles quelles.
