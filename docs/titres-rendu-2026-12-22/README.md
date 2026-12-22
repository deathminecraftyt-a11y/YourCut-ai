# Rendu visuel des titres — preuves frames (2026-12-22, agent 5/20)

Écart corrigé : les titres du bundle (section `texts`, posés par
`text.set`, templates fermés) étaient stockés/validés mais **jamais
rendus**. Ils sont maintenant incrustés en ASS/libass
(`yourcut/mcp/title_render.py`, branché dans `jobs_render`) ou
refusés honnêtement (texte trop long pour la zone sûre, chevauchement
même position, titre hors timeline) — jamais perdus en silence.

Style selon skill `yourcut-short-edit-pro` (tutos texte) : texte
d'importance au milieu seulement, centre exact 50 %/50 %, révélation
opacité + tracking qui se resserre (`\fad` + `\fsp` animé), texte
blanc royal à 82 % sur cartouche verre `#0F172A` à 45 %
(translucide, la vidéo transparaît), aucun style libre (ni police, ni
couleur, ni taille : dérivées du template), `top` à 12 % et
`lower_third` à 70 % (zones sûres portrait).

Frames (fond bleu uni 360×640, rendu réel `RenderEngine`) :

- `frame-centre-translucide.png` — t=0,55 s, « IMPACT »
  (`title-royal-center`) au centre ;
- `frame-lower-third.png` — t=1,3 s, « Nom invite »
  (`lower-third-royal-glass`) à 70 % ;
- `frame-top.png` — t=2,0 s, « Chapitre 1 » à 12 % ;
- `frame-sans-titre.png` — t=0,05 s, aucun titre hors fenêtre.

Mesures automatisées : `yourcut/mcp/tests/test_title_render.py`
(centroïde vertical du texte clair par frame, pixels du mélange
translucide ≈ (17,45,124) sur fond (32,64,192), zéro texte hors
fenêtre, refus et injection ASS neutralisée).

Non vérifié : rendu sur l'appareil réel de Nlox, lisibilité sur vraie
vidéo animée (fond uni de test), police Inter absente (repli Arial/
sans-serif système, comme prévu par le template).
