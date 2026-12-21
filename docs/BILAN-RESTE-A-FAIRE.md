# YourCut AI by Quantum — bilan complet de ce qui reste

2026-12-21 01:23. Fait et prouvé : dépôt, licence, logo, audit 30
agents, import fork 3 apps nettoyé 92 Mo poussé, 40 rapports prêts.
Build CI nettoyage encore en cours : c'est la porte d'entrée, rien
ne se pousse avant son verdict. Chaque tâche ci-dessous = zone
exclusive, skill réel, preuve exigée, aucun commit par les agents,
intégration Muse une tâche par commit, build vert à chaque pas.

## Vague 0 — porte (1 agent, en cours)
0. Verdict build CI + artefact SHA256. Skill evidence-based-completion.

## Vague 1 — identité et style, codage parallèle (12 agents)
1. Renommage visible Montage (patch t01) — design-premium — craft/filmcraft UI
2. Renommage visible Effets (patch t02, déjà git apply --check) — design-premium
3. Renommage visible Audio + vocabulaire neutre (t03) — design-premium
4. Thème quantum.royal branché Montage (t04) — quantum-royal-glass-style
5. Tokens Effets bleu royal (t05) — quantum-royal-glass-style
6. Tokens Audio bleu royal, meters intacts (t06) — quantum-royal-glass-style
7. Icônes Y Nova Cut régénérées Montage/Effets (t08) — design-logo
8. Packaging YourCut branché CI, ancien packaging retiré par lots — evidence-based-completion
9. i18n FR+EN, autres langues gelées hors build (~3 Mo) — critic-loop
10. Web hors build par défaut, job WASM séparé — evidence-based-completion
11. .gitignore durci + LICENSES/ textes copiés — vibe-coding-security-audit
12. CI corrigée : plus d'annulation main, matrice 3 apps CLI+GUI — root-cause-debugger

## Vague 2 — utilisable prouvé (8 agents)
13. Voix Kokoro installée + voix Shorts générée — video-voiceover-elevenlabs
14. Captions mot à mot faster-whisper sur la Shorts — captions
15. Export Shorts final + QA complète visionnée, rien publié — in-this-town-qa-video
16. Rajout FFmpeg encodage rapide presets sociaux — video-creator-ai
17. Ducking voix automatique Audio — video-sound-design
18. Presets loudness livraison -14/-16/-23 — video-sound-design
19. Fonds modifiables Montage modèle+UI (t07) — design-premium
20. QA rendu module yourcut/qa codé + tests synthétiques — evidence-based-completion

## Vague 3 — noyau IA (10 agents)
21. Bundle projet.yourcut + yourcut.json schéma v1 codé — evidence-based-completion
22. Journal durable hash-chaîné + WAL + snapshots — critic-loop
23. Undo/redo lots atomiques, rollback snapshot pré-lot — root-cause-debugger
24. Confinement dossiers Montage racines fail-closed — vibe-coding-security-audit
25. Registre asset_id + import approuvé — vibe-coding-security-audit
26. Catalogue commandes généré + allowlist fermée — critic-loop
27. Outils sémantiques yourcut.* lecture — evidence-based-completion
28. plan_preview + approbation hash + idempotence — critic-loop
29. Tests crash/concurrence/idempotence (21 tests t14) — root-cause-debugger
30. Tests sécurité traversée/symlink/injection (28 tests t19) — critic-loop

## Vague 4 — MCP Quantum et rajouts (10 agents)
31. Scopes quantum:yourcut read/write + consentement — critic-loop
32. Guide IA chapitre 06-yourcut + exemples — evidence-based-completion
33. Branchement MCP Quantum live prouvé list-tools — evidence-based-completion
34. Rajout PySceneDetect plans — video-creator-ai
35. Rajout auto-editor silences proposition approuvée — video-creator-ai
36. Rajout Pocket TTS clonage consentement bloquant — video-voiceover-elevenlabs
37. Moteur séparé Blender templates bpy — video-creator-ai
38. Moteur séparé MLT/melt interchange — evidence-based-completion
39. Moteur séparé OBS capture/direct approbation séparée — vibe-coding-security-audit
40. Export/publication presets + OTIO pertes rapportées — in-this-town-qa-video

## Vague 5 — complet et distribution (10 agents)
41. Fork craft-libs aligné revs + vrai verre dépoli/fonds — quantum-royal-glass-style
42. Fonds Effets/Audio partagés store de suite — design-premium
43. Interface tablette/téléphone web prouvée appareil réel — browser-qa-audit
44. cargo deny/about licences transitives CI — vibe-coding-security-audit
45. Installeurs Linux/Windows/macOS non signés + SHA256 — evidence-based-completion
46. Release GitHub seulement sur accord Nlox, 6 preuves — evidence-based-completion
47. Sync upstream hebdomadaire revs testées — critic-loop
48. Templates motion Quantum Effets — motion-design-premium
49. Collaboration/import projet partagé sandboxé — vibe-coding-security-audit
50. Relecture licence + risque marque avant stores — critic-loop

Total : 50 tâches de codage, 50 agents en vagues parallèles par zone.
Vagues 1 et 2 peuvent partir dès le build vert ; 3 après 1 ; 4 après 3 ;
5 en continu. Décisions Nlox en attente : aucune bloquante vague 1.
