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
result = render_timeline(timeline_dict, "jobs", "demo", preset_id="mp4-h264")
```

Presets fermés : `mp4-h264`, `webm-vp9`, `wav`, `null` (validation sans
fichier). Rendu headless : `SDL_*DRIVER=dummy`, `QT_QPA_PLATFORM=offscreen`,
timeout, échec = fichier partiel supprimé, sortie confinée au dossier de
job, nom de sortie assaini, pas d'écrasement sans `overwrite=True`.
Si `melt` est absent : `MeltNotFound`, mais le `.mlt` et le rapport de
pertes sont quand même écrits (portables vers une autre machine).

```bash
python3 -m yourcut.engines.mlt probe
python3 -m yourcut.engines.mlt convert timeline.json -o out.mlt --loss loss.json
python3 -m yourcut.engines.mlt render timeline.json --out-dir jobs --name demo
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
tel — jamais compté comme réussi. Sur la machine Muse du 2026-12-21,
`melt` est absent : rendu réel **non vérifié**, à prouver sur une machine
avec MLT installé (ou dans Kdenlive/Shotcut en ouvrant le `.mlt`).
