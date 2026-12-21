# Nettoyage FilmCraft — inventaire (lecture seule, 2026-12-21)

Consigne de Nlox : pas de copier-coller de tout le code, le résultat doit
être utilisable, retirer le code inutile, changer interfaces et textes
(style, couleur, nom) en **YourCut AI by Quantum**. Aucune suppression
faite ici : inventaire avec taille et risque, pour décision.

État mesuré : `craft/filmcraft/` = **44 Mo, 1 461 fichiers, 1 058 Rust**.
Crates 26 Mo, docs 8,7 Mo, assets 7,4 Mo, packaging 688 Ko, apps 688 Ko.

## 1. À retirer sans risque (mort pour YourCut)

| Élément | Taille | Risque suppression |
|---|---|---|
| `.github/workflows/` upstream (16 workflows : ci-macos/windows, freebsd, nightly*, release, sonarcloud, nix, notify-services, house-rules, cache-prune, packaging-lint) | 72 Ko | Aucun : YourCut a sa propre CI à la racine ; ces workflows pointent vers storytold/craft-common-actions et leurs secrets de signature. À retirer pour ne pas déclencher de builds parasites dans le monorepo. |
| `sonar-project.properties` + workflow sonarcloud | 4 Ko | Aucun : projet SonarCloud `storytold_filmcraft`, pas le nôtre. |
| `.coderabbit.yaml`, `omastore.toml`, `.mcp.json`, `.config/` | ~16 Ko | Aucun : outils de l'équipe upstream. |
| `contributors/` | 32 Ko | Faible : liste contributeurs upstream ; garder l'attribution via NOTICE/ATTRIBUTION.md, pas ce dossier. |
| `docs/images/` (20 captures FilmCraft : hero, color, assembly, keyframes…) | 7,8 Mo | Aucun pour le code ; ce sont les captures marketing upstream avec leur interface. À remplacer par des captures YourCut. Plus gros gain immédiat. |
| `assets/app-icon/` icônes FilmCraft + variantes nightly (svg 1 Mo, icns, ico, png 1024, hicolor) | 4,7 Mo | Faible mais coordonné : marques à retirer de toute façon ; remplacer par le kit Y Nova Cut blanc sur noir déjà prêt (`assets/logo/` racine). Garder les `.attribution` tant que les fichiers existent. |
| `ROADMAP.md`, `docs/roadmap.md`, `docs/gaps.md`, `docs/*-parity.md`, `docs/nightly-*.md`, `docs/releasing.md`, `docs/egui-037-migration-plan.md` | ~250 Ko | Aucun : pilotage upstream. Garder en revanche `docs/architecture.md`, `control-protocol.md`, `agents.md`, `project-files.md` (utiles pour brancher le MCP). |
| `README.md` upstream (44 Ko, captures et liens ArtCraft) | 44 Ko | Aucun : à réécrire en README YourCut du module montage. |
| `CLAUDE.md` (11 octets), `AGENTS.md` upstream (16 Ko) | 16 Ko | Aucun : consignes pour leurs agents ; remplacer par les règles YourCut. |
| Packaging nightly (`packaging/nightly-*.py`, `nightly_paths.py`, tests nightly) | ~110 Ko | Faible : canal nightly ArtCraft avec signature ; YourCut part non signé + SHA256. Garder packaging linux/macos/windows de base à renommer. |

Gain sûr estimé : **~13 Mo sur 44** (docs/images + icônes + docs pilotage
+ CI upstream), sans toucher une ligne de moteur.

## 2. À retirer après vérification (probablement inutile)

| Élément | Taille | Risque |
|---|---|---|
| `apps/filmcraft-web` (build WASM navigateur) | 260 Ko code | Moyen : utile seulement si YourCut web/tablette passe par ce build ; l'interface Quantum web sera probablement séparée. Décision produit avant suppression. |
| `crates/golden` + goldens de test | 792 Ko | Moyen : tests de non-régression rendu ; les garder tant qu'on modifie le moteur, sinon on perd la preuve visuelle. |
| `crates/testkit`, fixtures, 677 fichiers avec `#[test]` | 68 Ko + fixtures | Moyen : même logique, garder pendant le fork actif. |
| `crates/engine/src/demo.rs`, `demo_poster.rs`, exemples (`examples/` 20 fichiers, benchs) | ~160 Ko | Faible : projet démo Ocean_Sunset ; utile pour la preuve Shorts phase 0, retirable ensuite ou remplacé par une démo YourCut. |
| i18n 17 langues (`crates/ui-egui/src/i18n/*.tsv`) | 2,9 Mo | Moyen : garder fr + en d'abord ; les autres langues contiennent les textes FilmCraft à retraduire. Ne pas supprimer avant de décider les langues YourCut. |
| `crates/dng` (RAW photo), `crates/cfb`, `crates/tts`+`tts-text` (Kokoro intégré) | 300+36+332 Ko | Moyen : DNG/CFB = formats de niche ; TTS intégré peut doublonner le rajout Kokoro séparé prévu. Vérifier l'usage réel par l'engine avant retrait (tous sont référencés dans le workspace). |
| `xtask` (ico, parity, version, web_fonts) | 96 Ko | Moyen : leurs outils de parité Adobe et d'icônes ; garder `version`, retirer `parity` quand on abandonne la copie Premiere. |

## 3. À garder (cœur utilisable)

Les 30 crates sont toutes référencées par le workspace (aucune crate
orpheline détectée par les `Cargo.toml`) : engine (5,4 Mo), ui-egui
(9 Mo), platform, render, codecs, export, interchange, media, edit,
project, audio-dsp, color, captions, automation (MCP), etc. Le code
« inutile » n'est donc pas dans le moteur mais autour : CI, docs,
captures, icônes, packaging nightly, pilotage upstream. Ne pas renommer
les crates internes `filmcraft-*` au début (coût énorme, 16 047
occurrences de « FilmCraft » dans 1 192 fichiers, surtout identifiants) :
renommer d'abord tout ce que l'utilisateur voit.

## 4. Textes visibles à renommer YourCut AI by Quantum

Comptages mesurés : « FilmCraft » 16 047 occurrences / 1 192 fichiers
(majorité code interne), « ArtCraft » 540 / 95 fichiers, « Premiere »
649 / 190 fichiers, « storytold » 533, « getartcraft » 81. Cibles
visibles, par priorité :

1. **Nom de fenêtre et identité OS** : `crates/ui-egui/src/os_window.rs`
   (`APP_ID = "ai.storyteller.filmcraft"`, nom affiché « FilmCraft » /
   « FilmCraft Nightly ») → nom YourCut AI by Quantum, nouvel APP_ID.
2. **Menu aide et liens** : `crates/ui-egui/src/links.rs` (« Join the
   ArtCraft Discord… », « ArtCraft Website », « FilmCraft on
   getartcraft.com », « FilmCraft on GitHub », À propos, mises à jour
   pointant vers leurs releases) → liens Quantum/YourCut, ou retrait.
   Idem tooltip Discord dans `header.rs`.
3. **Packaging** : `packaging/linux/ai.storyteller.filmcraft.desktop`
   (Name=FilmCraft, Icon, Exec, MimeType `application/x-filmcraft`),
   mime xml, nfpm.yaml, macos/windows : nom, icône Y Nova Cut,
   identifiants.
4. **Web** : `apps/filmcraft-web/web/index.html` (`<title>FilmCraft</title>`,
   « FilmCraft stopped working »), API `window.filmcraft`.
5. **CLI/MCP visibles** : messages `filmcraft-cli:` et « FilmCraft's
   Settings › AI Integrations » (`apps/filmcraft-cli/src/main.rs`),
   nom serveur MCP `filmcraft` (test workflows) → `yourcut`.
6. **Erreurs et notices** : « FilmCraft could not start its window »
   (`apps/filmcraft/src/graphics.rs`), « FilmCraft Nightly » session
   crash (`notices.rs`), variables d'environnement `FILMCRAFT`
   (`args.rs`) avec repli de compatibilité.
7. **Thème et style** : `crates/ui-egui/src/appearance.rs` (thèmes
   FilmCraft Dark/Studio/Pro, accent par défaut) → thème de suite
   `quantum.royal` bleu royal translucide, fond modifiable ; c'est le
   point de branchement du style, pas un simple renommage.
8. **Mentions Premiere** : 649 occurrences, surtout docs de parité et
   noms d'effets/dossiers type Premiere dans l'UI (44 dans ui-egui/apps)
   → libellés YourCut neutres, garder seulement l'import `.prproj`
   comme fonction d'interchange factuelle.
9. **À conserver tels quels** : `LICENSE-APACHE`, `LICENSE-MIT`,
   `NOTICE`, `ATTRIBUTION.md` et les 86 fichiers `.attribution`
   (obligation Apache), plus une mention factuelle « basé sur
   FilmCraft » dans À propos. Le dépôt amont dans `Cargo.toml`
   (`repository = storytold/filmcraft`) et les dépendances git
   craft-libs restent tant que le fork les suit.

## 5. Ordre de nettoyage recommandé

1. Retirer le §1 (gain ~13 Mo, zéro risque moteur), un commit par lot.
2. Renommer le visible (§4 points 1–6) + icônes Y Nova Cut, preuve par
   captures avant/après et CLI `--version`.
3. Brancher le thème `quantum.royal` (§4 point 7), captures clair/sombre.
4. Décider web/i18n/DNG/TTS (§2) après la preuve Shorts, pas avant.
5. Chaque suppression vérifiée par build CI + tests ciblés avant merge.
