# Audit Craft — synthèse des 30 agents (2026-12-21)

10 étapes × 3 agents IA avec skill, rapports complets dans
`docs/audit-craft/` (30 rapports, 5 210 lignes). Lecture seule, aucun
agent n'a poussé. Décision de Nlox : les Craft en premier, les autres en
rajout dessus, le tout modifié au style Quantum (bleu royal translucide,
fond modifiable comme ses autres apps).

## Ce que l'audit prouve

- **FilmCraft** : vrai moteur, ~440 000 lignes Rust, 30 crates en couches,
  748 commandes moteur, CLI headless + MCP stdio natifs prouvés par
  exécution (inspect JSON, rendu image, export TikTok 1080×1920 réel,
  OTIO/EDL/FCPXML exportés). Timeline complète, 85 transitions, Lumetri,
  Whisper et Kokoro intégrés, presets verticaux −14 LUFS. Alpha ~56 %
  prêt réel selon l'équipe. Encodage CPU lent mesuré (98 s pour 3 s) :
  FFmpeg en rajout pour l'encodage rapide.
- **EffectCraft** : ~670 000 lignes, 306 effets, keyframes complets,
  expressions, SAM 2, projet JSON, MCP natif confiné, plugins WASM et
  helpers externes — la porte propre pour brancher les moteurs GPL.
  Peut remplacer Remotion comme moteur motion, licence permissive.
- **SoundCraft** : DAW type Pro Tools, mixeur complet, loudness
  BS.1770/EBU R128 natif, stems, MCP confiné. Manquent ducking auto et
  presets loudness : à construire côté YourCut.
- **craft-libs est le vrai socle** : ~3 000 000 de lignes, 279 crates
  (codecs, conteneurs, UI, thème, MCP). Forker les trois apps sans
  craft-libs ne suffit pas. Leurs révisions épinglées divergent :
  alignement obligatoire dans le monorepo.
- **Licences** : MIT OU Apache-2.0 au choix pour les trois apps et
  craft-libs ; choisir Apache-2.0 pour la partie reprise. Marques
  ArtCraft exclues : retirer leurs logos, mettre Y Nova Cut, garder
  l'attribution factuelle. ~1 000 dépendances par app à auditer
  (cargo deny) avant distribution.
- **Style Quantum** : FilmCraft a déjà le thème de suite partagé
  (tokens, accent personnalisable) : un thème `quantum.royal` JSON
  donne le bleu royal partout en un seul endroit. Limite honnête :
  egui n'a pas de backdrop-blur et le format de thème exige des
  surfaces opaques ; le vrai verre dépoli + fond modifiable
  couleur/photo/vidéo/trend tactile demande du code dans le fork
  craft-libs (alpha sur surfaces, couche fond animée, prototype de
  flou à mesurer). Moniteur et scopes restent neutres opaques.
- **Sécurité IA** : ne jamais exposer `command_run` brut ni les outils
  UI ; FilmCraft headless n'a pas encore de confinement de dossiers.
  YourCut ajoute scopes, plan_preview, approbation par hash, révision
  attendue, idempotence, asset_id, journal chaîné, sandbox moteurs.
- **Noyau** : bundle `projet.yourcut/` avec JSON maître au-dessus des
  documents Craft intacts, journal append-only, undo par lots,
  historique branchant type EffectCraft.
- **Preuve Shorts prête** : scénario 30 s, assets domaine public/CC0
  revérifiés, commandes CLI exactes, QA chiffrée (1080×1920, −14 LUFS,
  zones sûres, sous-titres). Rien publié.
- **Rajouts en ordre** : FFmpeg, faster-whisper/captions, PySceneDetect,
  auto-editor, Kokoro, Pocket TTS ; MLT, Blender, OBS, Ardour, Natron
  en moteurs séparés, jamais de code GPL copié.

## Points de conflit à trancher avant le fork

1. La clause 3 de la licence YourCut (« tout produit contenant le code »)
   est inopposable aux parties Apache/MIT : ajouter le carve-out préparé
   dans `etape6-licence-fork.md` avant d'importer du code Craft.
2. Build : Rust 1.95 absent de la machine Muse, RAM limitée ; builds
   via GitHub Actions du dépôt public, d'abord un workflow minuscule
   pour prouver qu'Actions démarre sur le compte.
3. Structure retenue : monorepo unique, `craft/filmcraft|effectcraft|
   soundcraft/` + craft-libs aligné, code maison dans `yourcut/`,
   `UPSTREAM.md` par app, sync hebdomadaire sur rev épinglées testées.

## Non vérifié

Aucune compilation Rust, aucun rendu GUI stylé, licences transitives une
par une, fidélité Adobe, performance sur tablette de Nlox. L'audit est
une préparation prouvée par lecture et exécution des binaires officiels,
pas encore le fork.
