# Vague 2, agent 04 — SoundCraft bounce/stems/QA loudness

Date : 2026-12-23 · Base HEAD `3564f4c` · Aucun push, aucun secret,
aucune publication. Skill suivi : `evidence-based-completion`.
Rapports lus : `agent-03-soundcraft-midi-bounce.md` (§2.3, §2.4, §3.2–3.4),
`agent-04-audio-analyse-ducking.md` (QA normalisation sans porte, P2).

## Fichiers créés (disjoints, aucun fichier partagé touché)

- `yourcut/mcp/soundcraft_bounce_qa.py` — module pur, zéro dépendance
  moteur/ffmpeg, prêt à brancher par le coordinateur.
- `yourcut/mcp/tests/test_soundcraft_bounce_qa.py` — 16 tests.
- Ce rapport.

Non touchés : `registry*`, `scopes.py`, `server.py`, manifeste,
`PROGRESS*`, `soundcraft_tools.py` (les modifications vues dans
`git status` sur ces fichiers viennent des autres agents de la vague).

## Ce que le module prouve / corrige côté validation

1. **`validate_bounce_request(params)`** — catalogue strict miroir moteur
   (`cmd/file.rs`, `io.rs`) : mode mix|stems, format wav|aiff|flac (mp3/ogg
   déclarés absents), bit_depth 16|24|32 (32 = float32, déclaré), plage
   0 ≤ start < end ≤ 4 h, types stricts sans coercition (`"16"`, `True`,
   NaN refusés — le moteur retomberait silencieusement en 24 bits).
   - **Stems + `loudness_preset`/`normalize` = refus typé
     `unsupported_combination`** (agent-03 §2.3 : aujourd'hui acceptés puis
     ignorés en silence par `bounce()` mode stems = faux succès).
   - Mix + preset + normalize = refus (deux normalisations, comme moteur).
   - **Chemins libres refusés** : toute clé `path/dir/output/source/url/
     work_dir/...` → `free_path_refused`, sans écho du chemin dans le
     message. Clés inconnues (`tail_s`, `tracks` — non supportées moteur)
     refusées plutôt qu'ignorées.
2. **`plan_loudness_gain(lufs, tp, preset)`** — miroir de
   `LoudnessPreset::gain_db` : gain linéaire unique, **aucun limiteur**,
   plafond −1 dBTP, `limited_by_true_peak` et LUFS prédit déclarés ;
   silence (≤ −70 LUFS, seuil gating BS.1770) → `applicable: False`.
   Cibles honnêtes = moteur : shorts-youtube −14 ±1, podcast −16 ±1,
   broadcast-ebu-r128 −23 ±0,5, plafond −1 dBTP partout.
3. **`qa_loudness(measurements, preset, bit_depth)`** — verdict
   pass|warn|fail|**silent**|**unmeasured** : jamais `pass` sans mesure
   LUFS+TP finie, bounce silencieux signalé (agent-03 §2.4), TP > plafond
   +0,05 dB = fail (tolérance re-mesure en warn), pic ≥ 0 dBFS en entier
   16/24 = fail clipping (toléré en float32), écart LUFS > tolérance+1 =
   fail, sans preset l'absence de cible est déclarée.
4. **`compare_measurements(engine, remeasured)`** — re-mesure du fichier
   publié vs mesures moteur, tolérances agent-03 §3.2.3 (0,3 LU / 0,3 dB),
   `unmeasured` si un côté manque.
5. **`plan_stem_names(session, tracks, fmt)`** — nommage moteur
   `<session> - <piste>.<ext>` + déduplication homonymes
   (`Kick`, `kick` → 2 fichiers, agent-03 §3.3.5) + neutralisation des
   séparateurs de chemin dans les noms.
6. **`validate_bounce_artifacts(files, work_dir, mode, fmt)`** —
   confinement réel dans le dossier de travail interne, **symlink
   sortant refusé** (`free_path_refused`), `.part` résiduel refusé,
   extension conforme, taille > 0, mix = exactement 1 fichier, stems ≥ 1,
   aucun doublon de nom.

## Preuve exécutée

```
PYTHONDONTWRITEBYTECODE=1 python3 -m unittest \
  yourcut.mcp.tests.test_soundcraft_bounce_qa -v
→ Ran 16 tests in 0.010s — OK   (16/16, dont confinement/symlink sur
  vrai FS temporaire, gain plafonné quiet+transient, silence, clipping)
python3 -m py_compile yourcut/mcp/soundcraft_bounce_qa.py \
  yourcut/mcp/tests/test_soundcraft_bounce_qa.py → py_compile_ok
```

## Branchement restant (coordinateur, fichiers partagés — hors périmètre)

1. `soundcraft_tools.bounce()` : appeler `validate_bounce_request` en
   entrée (ou dans `registry_tools` avant `_sc.bounce`) et convertir
   `BounceQaError` en `SoundcraftError`/`CanonicalToolError` (mêmes
   champs `code`/`message_fr`). Effet immédiat : stems+preset cesse
   d'être un faux succès.
2. Après bounce : `validate_bounce_artifacts(bounced["files"], work, ...)`
   avant `_publish_artifact`, et `qa_loudness(result, preset, bit_depth)`
   dans `measurements` du retour MCP (statut silent/unmeasured visibles).
3. Re-mesure fichier (ffmpeg loudnorm ou meter) + `compare_measurements`
   : à brancher quand l'artefact publié est re-mesurable ; le module juge,
   il ne mesure pas.
4. Mesures par stem (agent-03 §2.3) : toujours absentes côté moteur
   (`file.bounce_stems` ne retourne que les chemins) — `qa_loudness`
   s'appliquera par stem dès que le moteur les remontera ou après
   re-mesure de chaque fichier.

## Non vérifié

- Aucun bounce moteur réel rejoué par cet agent (module pur ; le bounce
  réel est couvert par `test_soundcraft_tools.py`, non relancé ici pour
  ne pas concurrencer les autres agents sur les fichiers partagés).
- Branchement MCP non fait (fichiers partagés interdits) : le module
  n'est pas encore appelé par `audio_bounce_create`, donc le faux succès
  stems+preset reste présent en production jusqu'au branchement §1.
- Cibles/presets recopiés du code moteur lu (`io.rs:584-589`), pas
  re-mesurés sur un fichier bounce de cette session.
