# Moteur MLT — interchange timeline JSON ⇄ MLT XML + melt headless

Zone vague 4 tâche 38. Python stdlib uniquement, aucune dépendance.

## Licence / processus séparé (GPL)

MLT et `melt` ne sont **jamais liés, importés ni copiés** dans YourCut.
Ce module écrit du **MLT XML** (format d'interchange documenté, lisible par
Kdenlive/Shotcut/melt) puis confie le fichier au binaire externe `melt`
en **processus enfant séparé**, presets fermés, aucun shell, aucun
argument libre. Les modules GPL de MLT restent donc dans leur processus ;
la licence sans vente de YourCut est intacte. Distribution : détecter le
`melt` système d'abord ; tout binaire embarqué exigerait sources/notices
et une décision de Nlox.

## Entrée : timeline JSON simple (version 1)

```json
{
  "version": 1,
  "title": "demo",
  "profile": {"width": 1280, "height": 720, "fps_num": 30, "fps_den": 1},
  "tracks": [
    {"id": "V1", "kind": "video", "clips": [
      {"id": "c1", "start_frame": 0, "in_frame": 0, "out_frame": 29,
       "source": {"kind": "file", "path": "/media/a.mp4"}},
      {"id": "c2", "start_frame": 30, "in_frame": 0, "out_frame": 29,
       "source": {"kind": "color", "color": "#1D4ED8"}}
    ]},
    {"id": "A1", "kind": "audio", "clips": [
      {"id": "c3", "start_frame": 0, "in_frame": 0, "out_frame": 59,
       "source": {"kind": "tone", "frequency_hz": 440}, "gain_db": -12}
    ]}
  ]
}
```

- `tracks[0]` = piste du **bas** ; les pistes vidéo suivantes sont
  compositées par-dessus (transition `composite`), l'audio est mixé
  (transition `mix`, `sum=1`), fond noir opaque sous tout.
- Frames entières, `out_frame` **inclusif** (convention MLT) ; les trous
  deviennent des `<blank>`, chaque playlist couvre la durée totale.
- Sources : `file` (avformat-novalidate), `color` (#RRGGBB ou nom de
  base), `tone` (20–20000 Hz), `silence`. Options clip : `gain_db`
  (filtre `volume`, clampé −60…+24 dB), `muted`, effets `gain`/`mute`.
  Piste `muted`/`hidden` gérées.
- Chevauchements sur une même piste : **refusés** (ValueError), jamais devinés.

## Rapport de pertes (jamais de perte silencieuse)

Tout ce que l'interchange v1 ne sait pas représenter est consigné dans
un `LossReport` JSON (`code`, `severity` info/minor/major, `path` JSON,
`detail`) : effets non mappés, transitions (cut franc), `opacity`/`speed`
non appliqués, clips texte/source inconnue remplacés par du noir
(timing préservé), clés inconnues, ids assainis/dupliqués, gain clampé,
fichier source absent (si `check_files`), piste cachée rendue en blank.

## API et CLI

```python
from yourcut.engines.mlt import (timeline_to_mlt_xml, validate_mlt_xml,
                                 probe_melt, render_timeline, synthetic_timeline)
xml, loss = timeline_to_mlt_xml(timeline_dict)      # déterministe
stats = validate_mlt_xml(xml)                        # sans melt
info = probe_melt()                                  # present/path/version
result = render_timeline(timeline_dict, "jobs", "demo", preset_id="mp4-h264",
                         assets_root="/media/projet")  # requis si clips file
```

Presets fermés : `mp4-h264`, `webm-vp9`, `wav`, `null` (validation sans
fichier). Rendu headless : `SDL_*DRIVER=dummy`, `QT_QPA_PLATFORM=offscreen`,
timeout, échec = fichier partiel supprimé, sortie confinée au dossier de
job, nom de sortie assaini, pas d'écrasement sans `overwrite=True`.
Si `melt` est absent : `MeltNotFound`, mais le `.mlt` et le rapport de
pertes sont quand même écrits (portables vers une autre machine).

## Sécurité des chemins (audit 2026-12-21)

La timeline et le `.mlt` sont traités comme **non fiables** (melt/avformat
ouvrirait sinon `http://…`, `/etc/passwd`, etc.) :

- **Protocoles toujours refusés** dans les ressources `file` : tout schéma
  (`http:`, `file:`, `concat:`, `pipe:`, `subfile,,…:`, …), UNC/réseau,
  lecteur Windows, antislashs, `?query`, playlists imbriquées
  (`.m3u8`, `.mlt`, …). Séparateurs `/` uniquement.
- **Confinement `assets_root`** : tout rendu qui ouvre des fichiers exige
  `assets_root` ; le chemin résolu (symlinks suivis, relatif résolu contre
  la racine ou, pour un `.mlt` existant, contre son dossier = cwd de melt)
  doit rester dans la racine, et c'est le chemin résolu qui est émis —
  le fichier validé est le fichier ouvert. La génération XML seule
  (`timeline_to_mlt_xml`/`convert` sans racine) reste possible pour
  l'interchange, mais `render_mlt_file` refusera un `.mlt` à fichiers
  sans racine ou hors racine.
- **`.mlt` existant = monde fermé** : éléments/attributs/services MLT en
  liste fermée (producteurs `avformat[-novalidate]`/`color`/`tone`,
  filtre `volume`, transitions `mix`/`composite`), pas de `<consumer>`,
  pas d'attribut `root=`, pas de DOCTYPE/entités, plafond 10 Mo.
- **Validation avant écriture, overwrite vérifié en premier** : preset,
  nom, timeout, timeline/XML et refus d'écrasement des **trois** sorties
  (`.mlt`, `.loss.json`, fichier rendu) sont vérifiés avant de créer le
  dossier ou d'écrire un octet — un refus ne clobber jamais les
  intermédiaires préexistants. Écritures sans suivi de symlink
  (`O_NOFOLLOW`/`O_EXCL`), symlink en cible refusé même avec overwrite.
- **Environnement melt minimal** : allowlist (`PATH`, `HOME`, `LANG`,
  `LC_ALL`, `TMPDIR`, `TZ`, variables Windows) + `SDL_*=dummy`,
  `QT_QPA_PLATFORM=offscreen`, `LC_NUMERIC=C` ; aucun secret ni
  `LD_PRELOAD`/`MLT_REPOSITORY` hérité, y compris pour `probe`.

```bash
python3 -m yourcut.engines.mlt probe
python3 -m yourcut.engines.mlt convert timeline.json -o out.mlt --loss loss.json
python3 -m yourcut.engines.mlt render timeline.json --out-dir jobs --name demo --assets-root /media/projet
python3 -m yourcut.engines.mlt synthetic --out-dir jobs --name demo1s
```

## Tests / preuves

```bash
python3 -m unittest discover -s yourcut/engines/mlt/tests -v
```

Validation XML structurelle toujours exécutée (références résolues,
playlists = durée du tractor, in ≤ out). Le rendu réel synthétique 1 s
(320×180@30, couleur bleu royal + tonalité 440 Hz) ne tourne que si
`melt` est présent, sinon il est **sauté proprement** et rapporté comme
tel — jamais compté comme réussi.

**Preuve réelle du 2026-12-21 (machine Muse)** : `melt 7.22.0`
(`/usr/bin/melt`, paquet `melt 7.22.0-1build6`) et Kdenlive 23.08.5
sont présents — aucune installation nécessaire. Commande :
`python3 -m yourcut.engines.mlt synthetic --out-dir /tmp/yourcut-mlt-proof --name demo1s`
→ MP4 de 20 392 octets, perte nulle ; `ffprobe` : h264 320×180@30,
30 frames lues, durée vidéo 1,000 s, aac 48 kHz stéréo, durée totale
1,002 s. Contenu vérifié : pixel central [18, 80, 217] ≈ #1D4ED8,
tonalité mesurée 439,6 Hz (passages à zéro). Ce rendu a révélé un bug
réel corrigé le même jour : le producteur MLT `tone` lit la propriété
`frequency` (défaut 1000 Hz), pas `resource` — avant correctif, le clip
440 Hz rendait 1000 Hz mesurés ; test de non-régression
`test_tone_emits_frequency_property`. Suite : 18 tests, OK (1 sauté :
le test « sans melt », inapplicable ici). Audit sécurité du 2026-12-21 :
`tests/test_mlt_security.py` (12 tests hostiles synthétiques, faux melt
local : protocoles, traversée, symlinks, overwrite, XML hostile, env
minimal) — suite totale 30 tests OK, 1 sauté (melt réel absent de la VM
de l'audit, rendu réel non re-prouvé ce jour-là). Non vérifié : ouverture du
`.mlt` dans l'interface Kdenlive/Shotcut (binaire présent, pas d'écran),
rendu de sources `file` réelles et presets `webm-vp9`/`wav`.
