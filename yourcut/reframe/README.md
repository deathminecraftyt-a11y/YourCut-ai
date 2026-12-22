# Reframe 16:9 → 9:16 (`yourcut/reframe`)

Deux modes pour passer une vidéo horizontale en vertical Shorts/Reels/TikTok
(1080×1920 par défaut), sans jamais confondre les deux :

| Mode | Ce qu'il fait | Disponible |
|---|---|---|
| `blur` (défaut) | Source 16:9 nette et **entière** centrée (1080×608, bandes de 656 px), fond = même image plein cadre floutée proprement (downscale → `gblur` → upscale lanczos, légèrement assombrie/désaturée). Aucun crop, aucune barre noire. | Toujours (FFmpeg) |
| `ai_outpaint` | Bandes haut/bas **générées** par un modèle d'inpainting local (diffusers, `local_files_only`, aucun téléchargement). L'avant-plan original est recollé après génération : le sujet n'est jamais réinventé. | Seulement si modèle + runtime présents |

## Aucun faux succès IA

- Sans modèle configuré (`model_path` ou variable `YOURCUT_OUTPAINT_MODEL`
  pointant vers un dossier diffusers avec `model_index.json`) ou sans
  `diffusers`/`torch`, le mode IA lève `OutpaintUnavailable` **avant** de
  créer le moindre fichier de sortie ; la CLI sort en code **3** et peut
  quand même écrire la planche d'aperçu « IA indisponible — aucun rendu IA
  n'a été produit », avec les raisons.
- Un provider injecté (moteur externe, double de test) est rapporté tel
  quel : `ai_rendered` n'est vrai que si le provider déclare
  `is_ai_model = True`. Un fond flou/miroir n'est jamais étiqueté IA.
- `python3 -m yourcut.reframe --status` donne l'état réel de disponibilité.

## Usage

```sh
# Fond flou + planche avant/après
python3 -m yourcut.reframe entree-16x9.mp4 sortie-9x16.mp4 \
    --mode blur --preview apercu.png --preview-at 1.0

# IA (refuse proprement, code 3, si le modèle est absent)
python3 -m yourcut.reframe entree-16x9.mp4 sortie-9x16.mp4 \
    --mode ai_outpaint --model /chemin/modele-inpaint-local \
    --prompt "extend the room naturally" --preview apercu-ia.png
```

```python
from yourcut.reframe import reframe_video, preview_outpaint_frame, outpaint_status

report = reframe_video("in.mp4", "out.mp4", mode="blur",
                       preview_path="apercu.png")   # rapport ffprobe inclus
preview = preview_outpaint_frame("in.mp4", "apercu-ia.png", at_s=1.0)
# modèle absent -> preview["ai_rendered"] is False, raisons dans preview["status"]
```

L'audio source est conservé (AAC) quand il existe ; la sortie existante
n'est jamais écrasée sans `overwrite=True` ; la source ne peut pas être la
sortie. La cible doit être 9:16 paire (1080×1920, 720×1280, 360×640…).

## Preuves

- Tests : `python3 -m unittest yourcut.reframe.tests.test_reframe`
  (géométrie, rendu flou mesuré au pixel : bande non noire, fond moins net
  que l'avant-plan, centre fidèle à la source ; refus IA sans fichier ;
  canvas/masque ; plomberie provider via double déterministe étiqueté
  non-IA ; plafond de frames ; anti-écrasement). Lents sous charge
  (vrais rendus FFmpeg).
- Artefacts : `docs/reframe-2026-12-22/` (source synthétique 16:9, sortie
  1080×1920 fond flou, planches avant/après flou et IA-indisponible,
  frames, `rapport.json` avec ffprobe, hashes et métriques pixels).

## Manquants / non prouvés (honnête)

- **Aucun modèle d'outpainting n'est présent dans cet environnement**
  (`diffusers`/`torch` non installés, aucun modèle local) : le chemin
  diffusers est codé mais **non prouvé de bout en bout**. À prouver avec un
  vrai modèle local (licence à vérifier avant tout usage) sur une frame,
  puis un clip court.
- Outpainting vidéo = frame par frame : **cohérence temporelle non
  garantie** (scintillement possible), plafond `max_ai_frames=300` par
  défaut. Pas de modèle vidéo natif, pas de suivi de sujet.
- Pas encore branché à l'UI, au CLI principal `yourcut/cli`, ni au MCP
  `yourcut.*` (zone reframe isolée volontairement : arbre partagé avec
  d'autres agents). L'intégration doit passer par le plan approuvé habituel.
- Pas de choix de position verticale du sujet (centré), pas de fond
  couleur/dégradé, pas de safe-zones captions dans la planche.
- Aperçu = planche PNG statique (avant/après à un instant), pas de
  comparateur interactif ni de scrub vidéo.
