# Prototype pur — contrat export GIF/WebP animé IA (simulation)

Date : 2026-12-21. Zone exclusive de ce lot :
`yourcut/catalogue/animated_export_sim/` (code + tests) et ce document.
Aucun commit/push, aucun branchement produit, aucun MCP (dernière
étape, règle Nlox), **aucun encodage réel**. Contexte catalogue 1320 :
id 785 (GIF) et id 835 (Exportation GIF, `a_creer`, caps matrice
960 px/30 fps/30 s + boucle + aperçu taille/poids avant envoi) ;
le WebP animé n'a pas d'id d'export propre dans la matrice (import
seulement, id 46) — il est modélisé ici en symétrie, à confirmer.
Outils cibles futurs : `yourcut.export.gif` / équivalent WebP — ce
prototype modélise le contrat qu'ils devraient honorer, il ne les
branche pas.

## Ce qui est livré

`contract.py`, logique pure sans E/S ni processus :
`plan_animated_export(request) -> AnimatedExportResult(ok, reasons,
preview)` et `list_presets()` (4 presets fermés, copies défensives).
Demande fermée (15 clés, aucune libre) : `format` (`gif`/`webp`),
`output_label` slug borné (jamais un chemin), `width`/`height`,
`fps`, `start_s`, `duration_s`, `loop_count` (0 = infini), `alpha`,
champs du format (`palette_colors` 2..256 + `dither` fermé pour GIF ;
`quality` 0..100 + `lossless` bool pour WebP ; les champs de l'autre
format doivent être `None`), `max_bytes` optionnel, et `source`
fermée (`width`/`height`/`fps`/`duration_s` déclarés).

- **Bornes taille/fps/durée** : GIF ≤ 960 px par côté, ≤ 30 fps,
  ≤ 30 s, ≤ 900 images (caps matrice id 835) ; WebP ≤ 1280 px,
  ≤ 60 fps, ≤ 60 s, ≤ 1800 images ; planchers 16 px, 1 fps, 0,1 s ;
  ratio dans [1/4, 4] ; boucle 0..100 ; borne combinée
  pixels-images ≤ 250 M (960×960×30 fps×30 s passe chaque borne seule
  mais est refusé combiné, testé).
- **Cohérence source** : upscale refusé, fps au-dessus de la source
  refusé (pas d'images inventées), plage `[start_s, start_s+durée]`
  au-delà de la source refusée (fin exactement à la fin : acceptée).
- **Aperçu** (seulement si tout passe) : extension, nombre d'images
  (`ceil(durée×fps)`), délai par image quantifié au format (GIF
  centisecondes min 2, WebP millisecondes) et fps effectif recalculé
  (30 fps GIF → délai 3 cs → 33,333 fps, avertissement), boucle
  infinie/finie, estimation de taille en **intervalle** (bas, haut)
  heuristique — palette/qualité/alpha/sans-perte la font croître,
  testé —, pixels-images, avertissements (`infinite_loop`,
  `fps_quantized_by_frame_delay`, `gif_alpha_is_1bit`,
  `webp_lossless_large_estimate`, `estimate_high_above_10mb`) et
  étapes descriptives du plan moteur (palette globale 2 passes GIF,
  etc. — du texte, aucune commande ni argument).
- **Refus fail-closed** : toute violation = `ok=False`, raisons en
  codes stables, `preview=None`, aucun plan partiel, aucune
  dégradation silencieuse (estimation haute > `max_bytes` ou >
  plafond dur 50 Mo = refus, pas de baisse auto de qualité/taille).
  Clés libres interdites nommées (`path`, `output_path`, `command`,
  `ffmpeg_args`, `filter`, `url`, `audio_codec` — une image animée
  n'a pas d'audio), clé inconnue/manquante/non-chaîne, types hostiles
  (`True` comme largeur, `480.0`, `"480"`, NaN, infini, label `../x`
  ou `a/b`, source hostile) : refus typé, jamais d'exception.

## Preuves exactes (2026-12-21)

```bash
PYTHONDONTWRITEBYTECODE=1 python3 -m unittest \
  yourcut.catalogue.animated_export_sim.test_animated_export_sim
# Ran 21 tests in 0.002s — OK
# (aperçu GIF/WebP, délai cs/ms, ceil images, boucle, avertissements,
#  estimation croissante palette/qualité, presets défensifs ;
#  caps GIF 960/30/30 et WebP 1280/60/60, planchers, ratio, combinée
#  pixels-images, upscale/fps/plage source, max_bytes sans dégradation,
#  champs croisés ; hostiles sans crash ; critic-loop ci-dessous)
grep -rnE "subprocess|os\.|open\(|socket|urllib|requests" \
  yourcut/catalogue/animated_export_sim/contract.py   # aucun résultat
# Démonstration aperçu (appel direct) :
# gif 480x270 15fps 4s palette128 -> ok, 60 images,
# estimation (275104, 2730305) octets, fps effectif 14.286,
# avertissements (infinite_loop, fps_quantized_by_frame_delay)
git status --short -- yourcut/catalogue/animated_export_sim \
  docs/catalogue/animated-export-sim.md
# ?? yourcut/catalogue/animated_export_sim/   (+ ce document, non suivi)
```

Passe critique (critic-loop) : WebP sans perte 1280×720 qui doit être
refusé par le plafond d'estimation (le premier cas choisi, 20 s,
était en fait refusé plus tôt par la borne pixels-images — cas
corrigé à 9 s pour isoler le plafond, vert), aucun aperçu partiel sur
demande mixte valide/invalide, déterminisme (même demande = même
aperçu), source exactement à la taille/fps demandés acceptée.

## Non vérifié (explicite)

- **Aucun encodage réel** : aucun GIF/WebP n'a été produit, lu ou
  mesuré ; ni palette 2 passes, ni encodeur WebP, ni moteur séparé
  n'est branché. L'estimation est une heuristique de simulation non
  calibrée sur des sorties réelles — l'intervalle peut être faux sur
  du contenu réel (bruit, aplats) tant qu'un moteur n'a pas rendu et
  comparé taille réelle vs aperçu.
- **Source déclarée, pas prouvée** : dimensions/fps/durée de la
  source sont fournies par l'appelant ; rien ne les relie à un asset
  réel du projet ni à un ffprobe.
- **Politiques non tranchées par Nlox** : caps WebP (1280/60/60,
  aucun id matrice), borne combinée 250 M pixels-images, plafond
  d'estimation 50 Mo, ratio max 4, boucle max 100, presets proposés,
  refus plutôt que dégradation proposée — choix de prototype à
  valider avant branchement à `yourcut.export.gif`, à l'UI ou au MCP
  (dernière étape).
- Comportement navigateur réel non testé : clamp des délais GIF
  < 2 cs, lecture WebP animé selon plateforme, boucle infinie selon
  lecteur — à prouver sur surface réelle lors du branchement moteur.
