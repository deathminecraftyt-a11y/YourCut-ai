---
name: yourcut-short-edit-pro
description: Monter un Short vertical professionnel avec YourCut, hook, rythme, shakes, placements, zooms, whip pan, speed ramp, masking, tracking, captions zone sûre, sound design, color, motion, export et QA mesurée. Utiliser pour Short/Reel/TikTok ou vidéo verticale courte, même sans le mot short. Ne pas utiliser pour scénario seul, miniature seule ou film long horizontal. Aucune publication sans accord explicite, Short officiel après MCP.
---

# YourCut Short Edit Pro

## Procédure
1. Promesse unique, 1 question ouverte, registre promesses avec résolution.
2. Hook frame 0 en mouvement, premier mot ≤0,30s, 9-11 mots 0-3s, phrase ≤12 mots, test muet 0/1/3s.
3. Plan JSON, valider avec scripts/validate_timeline.py jusqu'à zéro erreur.
4. Aperçu court début + passage dense, planche frames, corriger.
5. Montage : changements médiane 1,5-3s, max statique 4s, silences >0,3s coupés, cuts 1 frame avant mot.
6. Effets motivés seulement, un mouvement principal par plan, voir references/effets.md.
7. Captions 1-4 mots, 62-80px, CPS FR ≤17, zone sûre, 1 mot clé max. Exception formats sans sous-titres décidés par Nlox.
8. Audio voix d'abord, musique -8 à -12dB sous voix, -14 LUFS ±1, true peak ≤-1dBTP, SFX 3-6/30-45s.
9. Color correction avant look, peau naturelle, Rec709.
10. Export 1080x1920, QA téléphone muet/son, loop, rapport mesures. Publication seulement accord explicite.

Musique : restructurer section d'abord, détecter BPM/drop/accents sur fichier fourni, marqueurs waveform, cuts sur temps forts ±1 frame, velocity avant/après accent, shake au drop avec decay, feedback frame par frame et v2. Jamais inventer un drop ni télécharger musique protégée.

Lire references/rythme-hook.md pour structure, references/effets.md pour shakes/zooms/whip/ramp/mask/track, references/placements.md pour zones, references/synchronisation-musique.md pour sync, references/sources.md pour preuves.

Analyse paroles 13 tutos : lire references/analyse-13-tutos.md avant edit synchronisé musique. Règles issues des transcriptions : marqueurs drops waveform d'abord, clips entre drops, velocity graph U + ease, recentrer sujet après zoom/blur, shake petit au drop avec decay, effets motivés limités, feedback horodaté et v2.

Analyse musique IA : utiliser d'abord `yourcut.music_analyze` (CLI `yourcut music analyze <fichier> --json`) au lieu d'écouter/décrire la musique dans le contexte. JSON compact : BPM/confiance, beats/downbeats, drop, accents, sections, loudness, recommandations cuts/shakes/velocity/texte centre translucide. Vérifier drop à l'oreille si confiance basse, musique exacte jamais modifiée.

Retour Nlox v2 Gojo 2026-12-21, règles obligatoires : ancien edit synchronisé meilleur que v2 effets. Anti-zoom excessif : tête entière, contexte visible, jamais tête coupée plein cadre ; zoom modéré, court, motivé, retour cadrage lisible, recentrer sujet. Garder animation vidéo : aucun freeze/suite de photos, velocity seulement si mouvement source reste fluide et lisible. Texte : aucun texte décoratif tant que tuto texte du guide ressources n'a pas été étudié et validé sur aperçu ; pas de gros texte milieu improvisé. Lire references/guide-ressources-34.md avant texte, zoom, cadrage ou mouvement.

Direction complète 34 vidéos : lire references/direction-34-techniques.md avant tout edit. Paroles sous-titres publics 33/34, seule BlLzfJN2HM8 sans piste. Que techniques et conseils, timestamps, workflow analyser-décider-exécuter-QA, paramètres décisionnels. Texte mot par mot, sélecteur 0-100 % en 20 images avec lissage, contour/ombre ; cuts impacts/temps 4, silence avant impact, eye trace ; sound en couches alignées waveform ; couleur correction avant look, LUT dosée.
