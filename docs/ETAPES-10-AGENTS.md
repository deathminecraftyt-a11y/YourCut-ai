# YourCut AI — 10 premières étapes, 3 agents IA par étape

Préparé à la demande de Nlox le 2026-12-21 : audit complet du code Craft
pour pouvoir tout ajouter facilement, style couleur comme ses autres apps
Quantum (bleu royal translucide, fond modifiable couleur/photo/vidéo/trend
tactile), phase 0 Shorts FilmCraft et préparation du fork. Les 30 agents
travaillent tous en même temps, chacun avec un skill, en lecture/préparation
sur une zone exclusive, rapport dans `docs/audit-craft/`. Aucun code tiers
exécuté hors binaires officiels déjà prouvés, aucun push par les agents.

## Étape 1 — Audit FilmCraft (montage)
1. Explorateur architecture — skill `evidence-based-completion`
2. Moteur timeline/codecs/export — skill `video-creator-ai`
3. CLI/protocole de contrôle/MCP — skill `critic-loop`

## Étape 2 — Audit EffectCraft (effets/motion)
1. Explorateur compositing — skill `evidence-based-completion`
2. Motion design/keyframes — skill `motion-design-premium`
3. Contrôle agent et interchange FilmCraft — skill `critic-loop`

## Étape 3 — Audit SoundCraft (audio)
1. Explorateur DAW — skill `evidence-based-completion`
2. Mixage/effets/loudness — skill `video-sound-design`
3. Contrôle agent et synchro timeline — skill `critic-loop`

## Étape 4 — Bibliothèques partagées Craft et licences
1. craft-libs / UI commune egui — skill `design-premium`
2. Thème et tokens de couleur actuels — skill `quantum-royal-glass-style`
3. Licences, notices, attributions — skill `vibe-coding-security-audit`

## Étape 5 — Style Quantum modifiable
1. Tokens bleu royal translucide clair/sombre — skill `quantum-royal-glass-style`
2. Fonds personnalisables couleur/photo/vidéo/trend tactile — skill `design-premium`
3. Accessibilité, contraste, performance, reduced-motion — skill `browser-qa-audit`

## Étape 6 — Fork et monorepo YourCut
1. Structure monorepo et synchronisation upstream — skill `evidence-based-completion`
2. Licence YourCut + notices Apache — skill `vibe-coding-security-audit`
3. Build Rust, CI, installeurs — skill `root-cause-debugger`

## Étape 7 — Noyau YourCut
1. Modèle projet JSON versionné — skill `evidence-based-completion`
2. Opérations, journal, undo/redo, snapshots — skill `critic-loop`
3. Approbations, sécurité des fichiers, sandbox — skill `vibe-coding-security-audit`

## Étape 8 — MCP Quantum `yourcut.*`
1. Correspondance commandes Craft → outils yourcut — skill `evidence-based-completion`
2. Scopes, guide IA, approbation par hash — skill `critic-loop`
3. Aperçus, plan_preview, QA automatique — skill `in-this-town-qa-video`

## Étape 9 — Preuve Shorts FilmCraft (phase 0)
1. Scénario et assets libres — skill `stock-assets`
2. Montage par CLI headless — skill `video-creator-ai`
3. QA vidéo/audio/sous-titres — skill `captions`

## Étape 10 — Rajouts en moteurs séparés
1. FFmpeg, Whisper, voix, sous-titres — skill `captions`
2. Blender, Natron, OBS, Ardour — skill `video-creator-ai`
3. Export, publication approuvée, interchange OTIO — skill `evidence-based-completion`

## Règle d'intégration
Craft en premier (code Apache repris et modifié, style Quantum), les
autres logiciels en rajout dessus comme moteurs séparés, jamais de code
GPL/AGPL copié dans YourCut. Chaque rapport cite fichiers et preuves,
dit ce qui n'est pas vérifié, et propose les points d'accroche exacts
pour ajouter la fonction sans casser l'upstream.
