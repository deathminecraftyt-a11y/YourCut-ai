# Tâche 5/13 — Moteurs YourCut bornés (checkpoint 2026-12-21)

Zone exclusive respectée : `yourcut/engines/` + ce checkpoint.
Aucun commit/push. Arbre déjà très modifié à l'arrivée (autres
agents) : préservé, seuls les fichiers moteurs ci-dessous touchés.
Skills : root-cause-debugger (reproduction avant correction),
evidence-based-completion (preuves + non-vérifiés explicites).

## État à l'arrivée (déjà en place, vérifié, non réécrit)

- `engines/_proc.run_bounded` : env minimal allowlist (secrets et
  hooks `LD_*`/`PYTHONPATH` refusés même via `env_extra`), pas de
  shell, timeout + kill de groupe, caps stdout/stderr en streaming,
  `watch_files` pendant l'exécution, refus NaN/inf/bool/str.
- Tous les moteurs passent par `run_bounded` (grep : aucun
  `subprocess.run/Popen` hors `_proc.py`, aucun `shell=True`) :
  ffmpeg (engine/ducking/dialogue/encoders), MLT runner (sortie
  watchée + cap post, timeout/cap finis validés, env headless
  minimal), scenes, silences, captions, voix (kokoro runner),
  Blender, et le runner QA (`yourcut/qa/runner.py`, hors zone,
  seulement vérifié : ffprobe réel rc=0, timeout NaN refusé).
- HLS/manifests confinés (`_confinement.reject_nested_manifest`,
  refus suffixe + contenu déguisé) dans ffmpeg/scenes/silences/
  captions ; assets résolus sous `assets_root`, symlink d'évasion
  refusé (test_hls_confinement).
- Consentement voix épinglé : v3 Ed25519 seul, v2 signé, v1
  parse-only jamais autorisant, algorithme/signer/sujet épinglés
  par le trust store hôte (le document ne choisit pas), révocations
  consent_id/key_id, `min_version=3` possible, liaison profil +
  SHA-256 de la référence exacte + purpose/langue/commercial,
  disclosure hash v3, fail-closed sans trust store.

## Trous reproduits puis corrigés (cause racine → correctif)

1. **Descendant survivant** : un petit-fils ayant fermé ses pipes
   survivait à `run_bounded` après la sortie propre du parent
   (reproduit : marqueur écrit 1 s après le retour) et pouvait
   continuer à écrire des sorties. → kill du groupe
   inconditionnel après `wait()` (POSIX). Windows : `proc.kill()`
   orphelinait les descendants → `taskkill /PID /T /F` pendant que
   le parent vit (timeout/cap).
2. **Caps agrégés absents** : Blender watchait chaque frame au cap
   total (240 frames × 2 Gio possibles sur disque), captions
   transcription écrivait dans le job dir sans borne, kokoro
   écrivait le WAV sans borne pendant la synthèse. → nouveau
   `watch_dirs` (agrégat, early-exit, >10 000 entrées = cap) ;
   Blender `watch_dirs=[output_dir]`, captions job dir ≤ 256 Mio
   pendant le run + `captions.json` ≤ 16 Mio + ≤ 10 000 spans
   finis, kokoro watch sortie + `.tmp.wav` ≤ 512 Mio, moteur voix
   refus post-run > 512 Mio / durée > 3 600 s / sample-rate hors
   8–192 kHz. Worker kokoro borné en interne (stdin ≤ 1 Mio,
   ≤ 1 000 blocs, ≤ 10 000 chars, speed finie 0,5–2, ≤ 64 M
   échantillons) ; worker scenes threshold/min_len finis bornés.
3. **NaN/inf dans les QA** : durée NaN acceptée par silences,
   comparaisons QA toutes fausses avec NaN (ffmpeg/captions),
   loudness `-inf` non filtrée, cuts worker non validés. → refus
   fini explicite : probe ffmpeg/scenes/silences/captions
   (durée, fps ≤ 1 000, dimensions 16–16 384), `build_scenes`/
   `parse_silencedetect`, cuts ≤ 100 000 finis, congestion OBS
   NaN/inf → 0. Constructeurs ffmpeg/scenes/silences/captions/
   Blender/kokoro : timeout et caps validés finis > 0 dès la
   construction (`validate_positive_finite` partagé dans `_proc`).
4. **Confinement déguisé** : MPD derrière un commentaire XML de
   5 Kio accepté (sniff 512 o), cue sheet et séquence d'images
   `frame_%03d.png` acceptées (le démuxeur ouvre les voisins non
   enregistrés). → sniff 64 Kio, `<mpd`/`<smil`/`<asx` cherchés
   dans toute la tête, suffixes `.cue/.sdp/.strm` refusés, cue
   déguisée détectée (FILE+TRACK), motif `%03d` refusé.
5. **PNG bomb Blender** : `zlib.decompress` sans borne (50 Mio
   expansés depuis 51 Kio, en-tête 100 000×100 000). →
   dimensions ≤ 16 384 et décompression bornée à la taille
   attendue exacte + 1.
6. **Consentement/MLT non bornés en taille** : document de
   consentement arbitrairement grand parsé, listes
   purposes/languages sans cap ; CLI MLT lisait le timeline JSON
   sans cap. → consentement ≤ 64 Kio (str/bytes/dict),
   purposes ≤ 4, languages ≤ 32 ; timeline CLI ≤ 10 Mio
   (même cap que le XML MLT).

Fichiers touchés : `engines/_proc.py`, `_confinement.py`,
`ffmpeg/engine.py`, `scenes/{engine,worker}.py`,
`silences/engine.py`, `captions/engine.py`, `blender/engine.py`,
`voice/{types,engine,runner,kokoro_worker,consent}.py`,
`mlt/__main__.py`, `obs/client.py` (congestion),
`engines/tests/test_task05_bounds.py` (nouveau, 14 tests).

## Preuves (exécutions réelles locales, 2026-12-21)

- Nouveau `test_task05_bounds.py` : **14/14 OK** (8,4 s) —
  descendant détaché tué, taskkill /T (mock, pas de Windows ici),
  watch_dirs agrégé tué pendant le run, manifests déguisés,
  constructeurs NaN/inf, probe NaN, PNG bomb refusé < 5 s,
  captions/kokoro bornés pendant le run (faux workers flood +
  sleep, tués bien avant timeout, job dir nettoyé), voix
  surdimensionnée/sur-longue refusée, consentement géant refusé,
  timeline MLT géante refusée (rc=2, aucun fichier écrit).
- Suites existantes relancées après correctifs, toutes OK :
  proc_bounds 15, hls_confinement 1, mlt_security 18,
  mlt_interchange 18 (1 skip melt), consent_signature 18,
  consent_v3 10, kokoro_runner 3 (1 skip), voice_engine 28,
  obs_client 18, obs_protocol 12, scenes/silences timeline 3+4.
- Moteurs réels : captions 4 OK (18,8 s), **Blender 4.0.2 réel**
  10 OK (2 frames alpha 0..255, lower-third + title-3d),
  scenes 11 OK, silences 11 OK (coupes synthétiques exactes),
  ffmpeg 5 OK (encode réel 1080x1920 h264/aac 2,00 s,
  loudness −14,05 LUFS).
- HLS réel : segment MPEG-TS réel hors root + playlist dedans
  référençant `../outside/seg.ts`, et même playlist déguisée en
  `.mp4` → les deux refusées avant tout job (aucun dossier créé).
- MLT CLI : `probe` → melt absent (rc=3) ; `synthetic
  --timeout nan` → refusé rc=2, rien écrit ; `synthetic` valide
  → `.mlt` + loss report écrits, rc=3 melt absent (artefacts
  portables, aucun rendu prétendu).
- Baseline complète moteurs avant/pendant correctifs : 20 fichiers
  de tests, aucune failure visible (encodes réels HEVC/AV1/ducking/
  dialogue inclus) ; les suites lourdes ffmpeg ducking/dialogue/
  encoders n'ont pas été relancées après correctifs (constructeur
  seul touché pour elles, couvert par test_ffmpeg_engine relancé).

## Non vérifié / limites honnêtes

- **melt absent** sur cette machine : rendu MLT réel non prouvé
  (bornes prouvées par tests unitaires/sécurité + CLI ci-dessus).
- **Windows non testé** : `taskkill /T` seulement mocké ; un
  descendant Windows survivant à une sortie propre du parent
  n'est pas reapé (il faudrait un Job Object ctypes).
- Descendant POSIX qui fait `setsid()` échappe au groupe : non
  couvert (limite connue, pas de cgroup/sandbox ici).
- Un worker qui crée un symlink dans le job dir puis écrit au
  travers n'est pas borné par `watch_dirs` (pas de suivi de
  symlink) ; le confinement d'écriture reste celui du processus.
- Pocket TTS : aucun runner provisionné (refus fail-closed
  existant) ; synthèse clonée réelle non prouvée. Kokoro réel
  non relancé (skip existant, poids absents).
- Qualité visuelle/audio non jugée (QA numériques seulement).
