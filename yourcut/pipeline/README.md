# YourCut pipeline — captions / voix / auto-edit bout en bout

Job typé unique qui enchaîne les moteurs existants, réponse aux manques
P0-2 / P1-3 / P1-4 / P1-5 de `docs/parite/ia.md` (aucun modèle de jobs,
moteurs non branchés entre eux). Aucun déploiement MCP ici : le registre
`PipelineJobs` est le contrat que le serveur local pourra exposer en
`job_start/status/cancel` sans le changer.

## Contrat

- Entrée : `PipelineJob(source_asset_id, voice_job?, silence_params?,
  scene_job?, captions?, words?)` — ids et paramètres bornés seulement,
  jamais de chemin/filtre/commande. Au moins une étape.
- Étapes, dans l'ordre : **voix** (Kokoro prédéfini / Pocket consentement
  bloquant, moteurs injectés par l'hôte, aucun poids bundlé ni téléchargé)
  → **auto-edit** (silences ffmpeg, propositions `pending_approval`)
  → **scènes** (points de split remappés) → **captions** (skill
  `captions` : 2-3 mots majuscules, ancre 71,5 %, police 3,2 %, largeur
  max 68 %, zone sûre Shorts, zéro warning exigé sinon échec).
- **Ripple** : les mots mesurés sont remappés à travers les coupes
  proposées avant chunking — un mot entièrement dans un silence coupé
  est retiré et compté, les captions suivantes sont recalées sur la
  timeline éditée. Les `keep_segments` portent `source_start_s` +
  ticks (`source_in_ticks`) : le catalogue `clip.add` actuel ne sait
  pas exprimer `source_in`, donc ils restent des données typées du
  rapport, pas des opérations qui perdraient le point d'entrée.
  Les captions, elles, sortent en opérations `caption.set` applicables
  telles quelles à `AtomicHistory`.
- Mots captions, par priorité : `words` typés mesurés → transcripteur
  hôte injecté (`callable(asset_id) -> [WordTiming]`, ex. faster-whisper)
  → estimation depuis le texte voix, étiquetée
  `script_windows_provisional` + warning (refusée si des coupes
  auto-edit existent : timings voix ≠ coupes source).
- Sortie : `PipelineResult` toujours `pending_approval`,
  `applied=false`, `plan_hash` sha256 sur coupes/keep/opérations/voix,
  divulgation « Voix générée par IA » si voix, artefacts
  `voice.wav?`, `captions.json/.srt/.vtt`, `pipeline.json` (aucun
  chemin absolu dans le rapport). Rien n'est appliqué à une timeline :
  l'application relève du plan approuvé existant.
- Jobs : `PipelineJobs.submit/status/cancel/wait`, progression monotone
  0→1 par étape, annulation coopérative entre étapes, échec ou
  annulation = dossier du job supprimé, aucun partiel. Étape demandée
  sans moteur hôte = échec fermé honnête. Le consentement voix est
  passé à `run()`, jamais stocké dans le job ni le résultat.

## Test synthétique local (prouvé 2026-12-21)

```bash
python3 -m unittest yourcut.pipeline.tests.test_pipeline -v
```

WAV généré ton 2 s / silence 2 s / ton 2 s, vrai moteur silences ffmpeg,
runner voix factice injecté (aucun poids), moteur scènes factice typé,
captions réelles mesurées PIL sur la police du dépôt : durée éditée
≈ 4,24 s, mot du silence retiré, caption finale recalée ≈ 2,44 s, zéro
warning zone sûre, opérations appliquées à `AtomicHistory` en test.

## Non vérifié / reste

- Voix réelle écoutée, LUFS après mix, transcription faster-whisper
  branchée comme transcripteur hôte (le job captions CLI existe déjà).
- Application des keep-segments : ajouter `source_in_ms` optionnel à
  `clip.add` (zone core, hors ce lot) ou une opération ripple dédiée.
- Exposition MCP `job_start/status/cancel` + canal d'approbation :
  lot serveur local, déploiement Quantum MCP toujours en dernière étape.
- Montage par le texte, remplissages, locuteurs, traduction : non faits.
