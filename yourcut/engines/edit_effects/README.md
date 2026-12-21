# Effets d'edit Shorts (`yourcut/engines/edit_effects`)

Lot testable d'effets de montage vertical, en constructeurs de filtres /
graphes FFmpeg **typés et fermés** : aucun filtre libre, aucun chemin,
aucune chaîne ne vient de l'appelant. L'exécution (processus, confinement
des médias, approbation, journal) reste à l'hôte qui compose le graphe.

| Effet | Classe | Notes |
|---|---|---|
| Shake amorti/soutenu | `Shake` | sin/cos déterministe, overscan calculé, axe au choix |
| Punch zoom | `PunchZoom` | pic au cut, retour exponentiel (`scale eval=frame` + crop fixe : `crop` w/h n'a pas accès à `t`) |
| Zoom animé | `AnimatedZoom` | start→end, easings fermés (linear/ease_in/ease_out/ease_in_out) |
| Rotation animée | `Rotation` | angle signé amorti ou soutenu, coins masqués par overscan |
| Vélocité | `VelocityCurve` | rampe linéaire en temps de sortie ; vidéo `setpts` inverse quadratique exacte, audio segmenté `atempo` à vitesse moyenne par segment |
| Flash d'accent | `Flash` | luminosité décroissante depuis le cut |
| Reframe | `Reframe` | `fill` (point focal), `fit` (pad), `blur_fill` (graphe split/overlay) |
| Transitions | `Transition` | `whip` (slide rapide plafonné 0,6 s, sans flou directionnel synthétisé), `slide` 4 directions, `flash` (`fadewhite`) ; xfade + acrossfade, validation contre les durées des clips |
| Captions centre translucide | `build_center_ass` | ASS libass, centre exact 50 %/50 %, cartouche translucide (BorderStyle 3 + alpha), texte translucide possible, overrides neutralisés |

Composition d'un clip : `build_video_chain(effects, width, height)`
impose un ordre déterministe (timing → reframe → zooms → shake →
rotation → flash) et refuse les doublons de type. `blur_fill` et les
transitions sont des graphes `filter_complex` séparés.

Exemple :

```python
from yourcut.engines.edit_effects import (
    PunchZoom, Reframe, Shake, build_video_chain)

chain = build_video_chain(
    [Reframe(mode="fill", focal_x=0.7), PunchZoom(peak=1.3),
     Shake(amplitude_px=10)], 1080, 1920)
# -> liste de filtres à joindre par "," dans le graphe de l'hôte
```

Tests (validation, maths de vélocité, rendus FFmpeg réels sur signaux
synthétiques, durées/dimensions sondées, mouvement prouvé sur source
statique par framemd5) :

```sh
python3 -m unittest yourcut.engines.edit_effects.tests.test_edit_effects
```

Limites honnêtes : pas encore branché au plan d'opérations ni au rendu
principal (intégration par l'hôte) ; whip sans flou de mouvement ;
l'audio de vélocité est une approximation segmentée (8 segments par
défaut), pas un time-stretch continu.
