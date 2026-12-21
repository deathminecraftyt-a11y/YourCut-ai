# YourCut AI — synthèse des 20 tâches / 40 agents

2026-12-21. 40 rapports, 7 126 lignes, `docs/taches20/`. Aucun agent
n'a commité. Intégration par Muse, une tâche par commit, build vert
à chaque pas. Règle Nlox : utilisable et prouvé, code inutile retiré,
interfaces/textes style-couleur-nom Quantum.

## Décisions qui sortent des rapports

1. **Renommer le visible, jamais le stocké.** Titres, menus, À propos,
   liens, icônes → YourCut AI by Quantum, pages Montage/Effets/Audio.
   Formats `.fcproj/.ecproj/.scraft`, ids de commandes, crates, clés
   serde, dossiers de réglages : alias + migration, sinon projets et
   préférences cassés en silence. Liens dangereux coupés en premier :
   mises à jour et issues pointaient encore chez l'équipe Craft.
2. **Style quantum.royal prêt.** Thème JSON créé et validé
   (`yourcut/theme/quantum.royal.json`, contrastes mesurés AA),
   tokens Effets/Audio chiffrés champ par champ, meters et moniteur
   neutres opaques intouchés. Vrai verre dépoli + fond modifiable =
   code fork craft-libs, egui sans backdrop-blur. Voile minimum
   mesuré : 0,45 sur fond personnalisé, sinon échec AA prouvé.
3. **Fonds modifiables** modèle complet prêt : royal/couleur/photo/
   vidéo/trend, asset par hash jamais chemin libre, pauses batterie,
   repli bleu royal.
4. **Packaging YourCut propre créé et validé** (`packaging/`,
   APP_ID io.github.deathminecraftyt_a11y.YourCut, MIME, Flatpak,
   macOS, Windows), zéro marque Craft dedans. Icônes : Audio déjà
   Y Nova Cut, Montage/Effets à régénérer par script unique.
5. **Web gardé, langues réduites.** Shells WASM = 1,03 Mo et seule
   route tablette : garder, hors build par défaut. i18n FR+EN phase 1,
   gain ~3,06 Mo. AEP gardé en module compatibilité étiqueté.
   Polices OFL propres, aucun poids de modèle dans le dépôt.
6. **Shorts phase 0 montée pour de vrai** par CLI : 1080×1920,
   6 plans, titres, captions, musique, QA visuelle corrigée.
   Manquent voix Kokoro, captions mot à mot, export final.
7. **Encodage : FFmpeg en rajout.** Cause racine mesurée : H.264
   logiciel maison alpha, 57,5 s pour 1 s de vidéo contre 0,6–3,2 s
   FFmpeg/libx264 même machine. Rendu timeline innocent (2,2 s).
8. **Noyau avant MCP.** Failles critiques à corriger dans le design
   avant code : ids Craft réutilisés après undo, révision ne couvrant
   que l'overlay, panic FilmCraft gardant les edits d'un lot,
   confinement dossiers absent côté FilmCraft (`confined: false`).
   Allowlist fermée, jamais `command_run` brut, défaut refus.
9. **CI corrigée dans le design** : notre `cancel-in-progress`
   annulait nos propres builds sur main ; matrice 3 jobs (un par
   app) à cause du plafond cache 10 Go. Distribution non signée
   + SHA256, 6 preuves avant « téléchargeable ».

## Ordre d'intégration

Build CI vert d'abord. Puis : rapports + packaging + thème (docs),
renommage visible Montage, Effets, Audio (un commit par app),
thème/tokens, icônes, i18n FR+EN, voix + export Shorts prouvé,
noyau journal, confinement, MCP Quantum, rajouts moteurs.
