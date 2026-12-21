# YourCut captions — faster-whisper job

Moteur séparé (faster-whisper MIT, poids Whisper MIT), jamais lié au cœur.
Skill `captions` : majuscules, 2-3 mots, ponctuation conservée, jamais à
cheval sur phrase/virgule/pause, jamais finir sur un mot de liaison,
milieu des capitales à 71,5 % de la hauteur, police 3,2 %, largeur max
68 % mesurée sur l'encre réelle au pic du pop 1,06, zone sûre Shorts
(haut 8 %, droite 16 %, bas 25 %) avec zéro warning exigé.

## Environnement dédié (prouvé 2026-12-21)

```bash
python3 -m venv .cache/venv-captions
.cache/venv-captions/bin/python -m pip install -r yourcut/captions/requirements-lock.txt
```

Versions verrouillées dans `requirements-lock.txt` : faster-whisper
1.2.1, ctranslate2 4.9.4, **av 16.1.0** (av 19 casse faster-whisper 1.2.1 :
`metadata_errors` inconnu, prouvé par exécution), pillow 13.0.0.
Modèle `small` int8 CPU téléchargé une fois dans
`.cache/models/faster-whisper/`, ensuite hors réseau.

## Usage

```bash
# vraie voix + script exact (orthographe restaurée par alignement)
.cache/venv-captions/bin/python yourcut/captions/captions_job.py transcribe \
  voix.wav --out-dir sortie --model small --language fr \
  --script script.txt --keep "YourCut AI"

# provisoire sans voix : timings estimés dans des fenêtres de phrases,
# étiqueté script_windows_provisional, à remplacer par la vraie voix
.cache/venv-captions/bin/python yourcut/captions/captions_job.py from-windows \
  windows.json --out-dir sortie --keep "YourCut AI"
```

Sorties : `words.json` (mot à mot, probabilités, alignement),
`captions.json` (piste éditable : ticks 254 016 000 000/s, mots sources,
style, QA), `captions.srt`, `captions.vtt`. Code de sortie non nul si
warning zone sûre ou chevauchement.

## Preuve Shorts phase 0 (2026-12-21)

Voix Kokoro ff_siwis lente 22,29 s transcrite en ~11,5 s CPU int8,
alignée sur le script : 53 mots, 29 captions, largeur max 67,9 %,
zéro warning, zéro chevauchement, zéro fin sur mot de liaison.
Sorties dans `.cache/shorts-phase0/captions/`. La voix réelle dure
22,3 s contre 30 s de timeline : le calage sur la timeline (offset,
vitesse ou plans resserrés) relève de la tâche export/QA.

Tests : `.cache/venv-captions/bin/python -m unittest discover -s yourcut/captions`
