# Agent 5/15 vague 2 — Sécurité analyse audio : garde-fous ffmpeg de `music_analyze`

Date : 2026-12-23 · Base : `main 3564f4c` · Zone exclusive : sécurité
analyse audio. Aucun commit/push. Non touchés : `soundcraft_tools.py`,
CLI, timeline, effets, registre, journal de progression. (D'autres
fichiers modifiés dans l'arbre au moment du rapport — `cli/main.py`,
`core/read_tools.py`, `mcp/server.py` — appartiennent aux agents
parallèles, pas à cette zone.)

## Faille traitée (P1 agent 9, confirmée dans le code)

`yourcut/engines/music/analyze.py` lançait ffmpeg en
`subprocess.run(capture_output=True, timeout=120)` dans `_decode` et
`_loudness`, sans `reject_nested_manifest()`, sans
`-protocol_whitelist file`, sans lanceur borné : un HLS/DASH/ffconcat
déguisé en média dans la racine faisait ouvrir à ffmpeg des segments
`../`, absolus ou distants (http) — lecture hors racine + egress
réseau depuis un outil lecture seule — avec l'environnement parent
complet hérité (secrets, `LD_*`), stdout/stderr bufferisés sans cap
(~53 Mio de PCM à 600 s), pas de kill de groupe, et `_loudness` sans
`-t` quand aucune durée n'était demandée (parcours du fichier entier).

## Correctif (2 fichiers)

### `yourcut/engines/music/analyze.py` (+67/−13)

Même régime que les autres moteurs (ffmpeg/scenes/silences/captions) :

1. **`_guard_media_file(path)`** appelé avant tout ffmpeg, dans
   `_decode` **et** `_loudness` : absent/symlink →
   `music_not_found` (inchangé) ; `reject_nested_manifest()`
   (`engines/_confinement.py`, suffixe + sniff contenu 64 Kio +
   motif séquence `%03d`) → nouvelle erreur typée
   **`music_manifest_refused`**, message sans chemin serveur. Le code
   se propage tel quel côté MCP (`CanonicalToolError(exc.code, …)`
   déjà en place dans le handler, non modifié). Dans `_loudness`, le
   refus se propage : seuls les échecs de *mesure* restent avalés en
   loudness `None` (comportement historique conservé).
2. **`-protocol_whitelist file`** avant `-i` dans les deux commandes
   (+ `-nostats`), défense en profondeur si un format imbriqué
   échappait au sniff : aucun protocole réseau/pipe en entrée.
3. **Lanceur borné `run_bounded`** (`engines/_proc.py`) à la place de
   `subprocess.run` (import `subprocess` supprimé du fichier) :
   environnement minimal allowlisté (secrets/`LD_*`/`PYTHONPATH`
   exclus), stdin fermé, timeout dur 120 s
   (`FFMPEG_TIMEOUT_S`) avec kill du groupe/descendants, caps
   stdout/stderr **streamés pendant l'exécution** :
   - décodage : stdout = durée × 22050 × 4 o (PCM f32le exact) +
     1 Mio de marge, `binary=True` ; stderr 1 Mio ;
   - loudness : stdout 1 Mio, stderr 4 Mio.
   `ProcError`/`OSError` → `music_decode_failed` typé (inchangé).
4. **`-t` systématique dans `_loudness`** : borné à
   `min(duration_s ou 600, 600)` comme le décodage, jamais le fichier
   entier.

### `yourcut/engines/music/tests/test_music_analyze_securite.py` (nouveau, 8 tests)

Tests négatifs + positifs prouvés par exécution, dont un faux ffmpeg
qui enregistre argv/env et des modes inondation/sommeil.

## Preuves exécutées

```
PYTHONDONTWRITEBYTECODE=1 python3 -m unittest \
  yourcut.engines.music.tests.test_music_analyze_securite -v
→ Ran 8 tests in 4.739s — OK

PYTHONDONTWRITEBYTECODE=1 python3 -m unittest \
  yourcut.engines.music.tests.test_music_analyze
→ Ran 10 tests in 10.527s — OK   (régression : vrai ffmpeg + MCP)
```

Ce que chaque test prouve :

| Test | Preuve |
|---|---|
| `test_manifests_refuses_avant_tout_ffmpeg` | 6 manifests refusés `music_manifest_refused` : HLS déguisé `.mp4` → segment `http://127.0.0.1:9/…` (réseau), ffconcat déguisé `.wav` → `../outside.wav`, DASH déguisé `.m4a` → BaseURL distante, cue déguisée `.mp3` → `FILE "../outside.wav"`, `.m3u8` assumé → `../outside.ts`, motif `frame_%03d.wav`. Binaire ffmpeg volontairement inexistant : le code `music_manifest_refused` (≠ `music_decode_failed`) prouve le refus **avant tout spawn**, donc aucune référence réseau/hors racine n'est jamais ouverte. Message sans chemin serveur. |
| `test_manifest_refuse_via_mcp` | Même refus bout en bout via `CanonicalTools.call("yourcut.music_analyze", {"file": "track.mp4"})` → `CanonicalToolError` code `music_manifest_refused`. |
| `test_loudness_refus_manifest_non_avale` | `_loudness` propage le refus au lieu de le masquer en `None`. |
| `test_whitelist_t_systematique_et_env_minimal` | Faux ffmpeg enregistreur : 2 appels (décodage + loudness), chacun avec `-protocol_whitelist file` **avant** `-i` et `-t 600.000` sans durée demandée ; sentinel `YOURCUT_SENTINEL_SECRET` et `LD_PRELOAD` posés dans l'env parent **absents** de l'env enfant, `PATH` présent. |
| `test_caps_sortie_streames` | Faux ffmpeg inondant stdout (8 Mio, cap durée 1 s ≈ 1,08 Mio) puis stderr (8 Mio, cap 1 Mio) : tué au cap pendant l'exécution, `music_decode_failed`, < 30 s (pas le timeout 120 s, pas de bufferisation complète). |
| `test_timeout_dur` | `FFMPEG_TIMEOUT_S` patché à 1 s, faux ffmpeg dormant 30 s : erreur typée en < 15 s. |
| `test_analyse_normale_wav_reel` | Vrai WAV 8 s (bursts 120 BPM) + vrai ffmpeg : schéma OK, BPM ≈ 120, loudness LUFS mesurée non nulle, JSON sans NaN ; segment `start_s=1, duration_s=4` OK. L'analyse normale n'est pas cassée par whitelist/caps/env minimal. |
| `test_symlink_refuse` | Symlink vers un WAV valide refusé `music_not_found` (inchangé, verrouillé par test). |

Vérification statique : plus aucune occurrence de
`subprocess`/`capture_output`/`shell` dans `analyze.py` (grep, 0) ;
`py_compile` OK. ffmpeg local : 9.1.

## Compromis assumés

- Un fichier légitime dont le nom contient un motif `%d`/`%03d`, ou un
  média corrompu inondant stderr > 1 Mio en décodage, est désormais
  refusé/coupé avec erreur typée — même régime que les autres
  moteurs, fail-closed.
- Loudness d'un fichier très bavard en warnings (> 4 Mio stderr) :
  mesure `None` non fatale, analyse conservée.

## Non vérifiés / résiduels (explicites)

- **TOCTOU** entre le sniff du garde et l'ouverture par ffmpeg
  (échange de fichier/symlink entre les deux) : même limite que les
  autres moteurs, suppose un accès écriture local à la racine ;
  non traité ici.
- **Hardlink** dans la racine pointant hors racine : le contenu lu est
  l'inode lui-même, sans référence imbriquée après le garde ; le
  périmètre `file=` confiné racine du handler (agent 9, P3 : racine
  entière, pas projet) est hors zone, non modifié.
- Formats réels autres que WAV (mp3/m4a/mp4 vidéo multi-pistes) non
  rejoués ici : couverts indirectement par la suite existante (WAV +
  MCP) ; le `-map 0:a:0` loudness signalé par l'agent 4 (P2) n'est
  pas dans cette zone sécurité et n'a pas été touché.
- Windows/macOS : `run_bounded` y a ses propres chemins (Job Object /
  groupe POSIX) déjà éprouvés par les autres moteurs, non ré-exécutés
  ici (Linux seulement).
- Quota/rate-limit des lectures coûteuses (agent 9, P2) et probe
  `asset_import` sans whitelist (P2) : hors zone exclusive de cet
  agent, toujours ouverts.
- Matrice Craft/MCP/CLI (33/1320) : inchangée par ce correctif
  (durcissement d'un outil déjà branché, aucun nouvel outil).
