# Reframe 16:9 → 9:16 (`yourcut/reframe`)

Deux modes pour passer une vidéo horizontale en vertical Shorts/Reels/TikTok
(1080×1920 par défaut), sans jamais confondre les deux :

| Mode | Ce qu'il fait | Disponible |
|---|---|---|
| `blur` (défaut) | Source 16:9 nette et **entière** centrée (1080×608, bandes de 656 px), fond flou propre. `bg_style="mirror"` (défaut) : bandes = reflet vertical de l'avant-plan, raccord continu à la couture (ciel en haut, sol en bas), flou fort (downscale → `gblur` → upscale lanczos, assombri/désaturé). `bg_style="cover"` : ancien fond zoomé plein cadre. Aucun crop, aucune barre noire. | Toujours (FFmpeg) |
| `ai_outpaint` | Bandes haut/bas **générées** par un modèle d'inpainting local : **MI-GAN ONNX** (recommandé, ci-dessous) ou modèle diffusers local. L'avant-plan original est recollé après génération : le sujet n'est jamais réinventé. | Seulement si modèle + runtime présents |

## Modèle IA retenu : MI-GAN (prouvé le 2026-12-22)

- **MI-GAN 512 Places2**, Sargsyan et al. (ICCV 2023, Picsart AI Research),
  export ONNX « pipeline » de l'auteur : `migan_pipeline_v2.onnx`,
  **28 079 181 octets**, SHA-256
  `6f1f3530a1a2324b19752018ce756088b07973cda8d7d890034ace5c8a48c40b`.
- **Licence MIT pour le code ET les poids** (`LICENSE-WEIGHTS` amont,
  copié dans `LICENSE-MIGAN.txt`). Réserve honnête : entraîné sur
  Places2, dont les conditions des données visent la
  recherche/éducation non commerciale. YourCut ne redistribue ni
  n'embarque jamais le modèle : téléchargement explicite par
  l'utilisateur, à trancher juridiquement avant toute distribution
  commerciale du modèle lui-même.
- Runtime : `onnxruntime` CPU + numpy + Pillow. Aucun GPU, aucun compte,
  aucun achat. Inférence à largeur de travail 540 par défaut, init en
  miroir vertical (mesuré meilleur que gris/flou/2 étapes), couture
  fondue, avant-plan recollé exact. Modèle déterministe sans texte :
  `prompt`/`seed` ignorés, dit honnêtement.
- Écartés : Big-LaMa ONNX (~208 Mo, pas de licence poids séparée
  amont), SD1.5 inpainting (~1,7 Go, CreativeML OpenRAIL-M).
- **Qualité honnête** : les bandes font ~68 % du canvas, hors
  distribution d'entraînement (masques d'objets). Ciel/sol/textures
  plausibles, mais hallucinations possibles sur motifs durs (strie de
  nuage visible dans les preuves). Le fond miroir flou reste le défaut
  sûr ; juger l'aperçu avant/après avant tout rendu vidéo. Vidéo =
  frame par frame, cohérence temporelle non garantie, plafond
  `max_ai_frames=300`.

```sh
# 1) Télécharger le modèle — explicite, SHA-256 vérifié, jamais silencieux
python3 -m yourcut.reframe --fetch-migan ~/modeles/
pip install onnxruntime   # runtime CPU, si absent

# 2) Aperçu IA d'une frame, puis clip court si l'aperçu convainc
python3 -m yourcut.reframe entree-16x9.mp4 sortie-9x16.mp4 \
    --mode ai_outpaint --model ~/modeles/migan_pipeline_v2.onnx \
    --preview apercu-ia.png
```

## Aucun faux succès IA

- Sans modèle configuré (`model_path` ou variable `YOURCUT_OUTPAINT_MODEL`
  pointant vers un `.onnx` MI-GAN de la bonne taille, ou un dossier
  diffusers avec `model_index.json`) ou sans runtime, le mode IA lève
  `OutpaintUnavailable` **avant** de créer le moindre fichier de sortie ;
  la CLI sort en code **3** et peut quand même écrire la planche
  d'aperçu « IA indisponible — aucun rendu IA n'a été produit ».
- Un provider injecté (moteur externe, double de test) est rapporté tel
  quel : `ai_rendered` n'est vrai que si le provider déclare
  `is_ai_model = True`. Un fond flou/miroir n'est jamais étiqueté IA.
- `python3 -m yourcut.reframe --status` donne l'état réel, le modèle
  recommandé et ses raisons de blocage exactes.

## Usage

```sh
# Fond miroir flou (défaut) + planche avant/après
python3 -m yourcut.reframe entree-16x9.mp4 sortie-9x16.mp4 \
    --mode blur --bg-style mirror --preview apercu.png --preview-at 1.0
```

```python
from yourcut.reframe import (fetch_migan_model, reframe_video,
                             preview_outpaint_frame, outpaint_status)

fetch_migan_model("~/modeles/")          # explicite, vérifié SHA-256
report = reframe_video("in.mp4", "out.mp4", mode="blur",
                       preview_path="apercu.png")   # rapport ffprobe inclus
preview = preview_outpaint_frame(
    "in.mp4", "apercu-ia.png", at_s=1.0,
    model_path="~/modeles/migan_pipeline_v2.onnx")
```

L'audio source est conservé (AAC) quand il existe ; la sortie existante
n'est jamais écrasée sans `overwrite=True` ; la source ne peut pas être la
sortie. La cible doit être 9:16 paire (1080×1920, 720×1280, 360×640…) ;
les marges sont forcées paires (une bande impaire plantait ffmpeg 9.1).

## Preuves

- Tests : `python3 -m unittest yourcut.reframe.tests.test_reframe`
  (10 tests, rendus FFmpeg réels mesurés au pixel : miroir et cover,
  refus IA sans fichier, statut/fetch MI-GAN sans réseau, canvas/masque,
  plomberie provider étiquetée non-IA, plafond, anti-écrasement).
- Artefacts IA réels : `docs/reframe-migan-2026-12-22/` (scène libre de
  droits, aperçu avant/après MI-GAN 1080×1920, clip IA 720×1280 de
  12 frames, fond miroir 1080×1920, `rapport.json` : licences,
  candidats écartés, temps CPU, hashes, limites).
- Artefacts fond flou d'origine : `docs/reframe-2026-12-22/`.

## Manquants / non prouvés (honnête)

- Qualité MI-GAN sur de **vrais clips** (scène synthétique seulement) et
  cohérence temporelle sur clip long : non prouvées. Temps mesurés sur
  VM partagée (1,5 CPU) : ~11 s/frame en aperçu 1080 (travail 540),
  clip 720×1280 de 12 frames en ~124 s — à remesurer sur l'appareil réel.
- Le chemin diffusers reste codé mais non prouvé (aucun modèle présent).
- Pas encore branché à l'UI, au CLI principal `yourcut/cli`, ni au MCP
  `yourcut.*` (zone reframe isolée : arbre partagé avec d'autres
  agents). L'intégration doit passer par le plan approuvé habituel.
- Pas de choix de position verticale du sujet (centré), pas de fond
  couleur/dégradé, pas de safe-zones captions dans la planche.
- Aperçu = planche PNG statique (avant/après à un instant), pas de
  comparateur interactif ni de scrub vidéo.
