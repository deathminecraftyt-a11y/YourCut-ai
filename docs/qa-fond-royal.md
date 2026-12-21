# QA visuelle — fond royal, voile 0,45 (vague 5)

Skill : `browser-qa-audit` (inventorier écrans/contrôles, exercer chaque
contrôle, console/réseau ou logs, effet + persistance de chaque réglage,
téléphone/tablette/bureau, captures avant/après, bug = reproduction +
capture + cause + correction + re-test). Ce doc couvre le **fond**
(royal/couleur/photo/vidéo/trend) et son voile de lisibilité ; le
protocole Montage complet reste `docs/taches20/t04-b.md`, les preuves
fonds `docs/taches20/t07-b.md`.

Preuve calculée : `python3 scripts/qa-fond.py` — **92 contrôles, 0
écart** (2026-12-21). Le script relit les tokens réels de
`yourcut/theme/quantum.royal.json`, recompose les piles alpha en sRGB
et échoue si un verdict ci-dessous change, échecs connus inclus.
Aucune capture réelle n'existe encore : tout ce qui suit est calcul sur
tokens + protocole de capture, pas un rendu prouvé.

## 1. Pile réelle mesurée (état du code au 2026-12-21)

`background_render.rs` peint le fond sur la couche arrière ; le voile
n'existe que pour `photo`, couleur `surface.background` du thème
(`#E8EFFC` clair / `#060A14` sombre) à l'opacité `veil` bornée
0,45..=0,85, défaut 0,45 (`prefs.rs`, schéma `appearance.background.veil`).
`color` et `royal` sont peints sans voile ; `video`/`trend` retombent
sur `royal`. Les panneaux sont opaques aux tokens du thème : leur
contraste ne dépend donc pas du fond. Deux zones restent exposées au
fond : tout texte/icône posé **directement** sur le fond voilé (hors
panneau), et la future pile verre translucide du skill
`quantum-royal-glass-style` (subtle 0,76 / balanced 0,52 clair et
0,48 sombre / crystal 0,35 / elevated 0,72). Pires fonds : photo
blanche en sombre, photo noire en clair. Seuils AA : texte ≥ 4,5 ;
grand texte, icônes de sens, focus, bordures ≥ 3.

Correction des chiffres antérieurs : `t07-b.md` §4 supposait voile noir
pur/blanc pur, verre 0,52 des deux côtés et secondaire clair `#334155`.
Avec la couleur de voile réelle, le verre sombre 0,48 et le muted réel
`#475569`, les ratios baissent — d'où les échecs ci-dessous que le
tableau t07-b ne voyait pas.

## 2. Contrastes au voile 0,45 (script, ratios)

| Pile | Clair / photo noire | Sombre / photo blanche | Verdict |
|---|---|---|---|
| Panneau opaque (panel/chrome/lane/sunken) normal | 16,2–16,9 | 17,0–18,0 | ✅ |
| Panneau opaque muted | 6,9–7,2 | 12,0–12,7 | ✅ |
| Panneau opaque faint `#64748B`/`#94A3B8` | 4,3–4,5 | 6,9–7,3 | ⚠️ clair : décoratif |
| Sélection/hover opaques, normal+muted | 12,6/5,3 · 15,1/6,4 | 10,6/7,5 · 14,3/10,1 | ✅ |
| **Direct sur fond voilé, normal** | **3,37** | **3,02** | ❌ AA |
| **Direct sur fond voilé, muted** | **1,43** | **2,13** | ❌ |
| Verre balanced, normal | 9,01 | 6,99 | ✅ |
| Verre balanced, muted | **3,82** | 4,93 | ❌ clair |
| Verre balanced, faint | 2,40 | 2,85 | ❌ décoratif |
| Verre balanced, accent.text | 4,40 | 4,06 | ❌ limite |
| Verre balanced, focus | 3,38 | **2,88** | ❌ sombre (< 3) |
| Verre balanced, accent.indicator | 3,38 | 1,99 | ❌ sombre décoratif |
| Verre crystal 0,35, normal / muted | 6,75 / **2,86** | 5,48 / **3,86** | muted ❌ |
| Verre elevated 0,72, normal / muted / faint | 12,24 / 5,20 / 3,26 | 11,02 / 7,77 / 4,50 | ✅ (faint clair grand seul) |
| Verre subtle 0,76, normal / muted | 12,96 / 5,50 | 11,86 / 8,36 | ✅ |
| Nuances royal/saphir/ardoise/océan voilées, verre balanced normal+muted | ✅ tous | ✅ tous | ✅ |
| Blanc sur accent.fill (`#1D4ED8` clair / `#2563EB` sombre) | 6,70 | 5,17 | ✅ |
| Moniteur/scopes neutres `#1A1A1A`/`#101418`, normal/muted/faint | — | 16,6–17,7 / 11,7–12,5 / 6,8–7,2 | ✅ si opaques |

Voile minimal AA calculé (pas 0,001) : direct normal 0,536 clair /
0,570 sombre, direct muted 0,836 / 0,665 ; verre balanced muted
**0,584 clair** / 0,405 sombre ; verre crystal muted 0,711 / 0,513.
Le minimum 0,45 couvre donc normal partout sous verre et muted sombre
balanced, mais **pas** muted clair balanced, crystal, ni aucun texte
direct.

## 3. Règles bloquantes dérivées (avant livraison du fond)

1. **Aucun texte essentiel hors panneau** sur fond photo/couleur libre
   au voile 0,45 (3,37/3,02) : header, barre de statut, libellés de
   dock et toasts vivent sur panneau opaque ou verre elevated/subtle,
   sinon voile automatique ≥ 0,57 et muted interdit en direct.
2. **Panneaux de texte dense** (timeline, inspecteur, réglages) :
   opacité plancher elevated 0,72 (ou subtle 0,76) dès qu'un fond
   personnalisé est actif — c'est la seule pile où muted passe des
   deux côtés au voile 0,45. Balanced réservé au texte normal ;
   crystal interdit aux zones muted, ou voile forcé ≥ 0,72 clair /
   0,52 sombre avec message humain, jamais illisible en silence.
3. `text.faint` = décoratif, désactivé, grand libellé seulement ;
   aucun timecode, nom de clip, libellé d'action ni état (verrou,
   mute, hors ligne, erreur) porté par faint ou par la couleur seule.
4. Focus sombre : anneau sur panneau opaque/elevated (4,54) ou double
   anneau ; sur verre balanced sombre il tombe à 2,88 (< 3).
   `accent.indicator` sombre (1,99 balanced) ne porte aucun sens seul.
5. `kind=color` sans voile : une couleur libre extrême (blanc en
   sombre, noir en clair, jaune) casse tout texte direct ; appliquer
   les règles 1–2 à l'identique ou voiler aussi `color`. Les 4 nuances
   proposées passent voilées ; non voilées, à re-mesurer sur capture.
6. Moniteur programme et scopes : fond neutre opaque prouvé par
   échantillon pixel, identique avant/après changement de fond ;
   plein écran programme sans fond peint (déjà le cas dans le rendu).
7. Tout changement de token, d'alpha verre ou de borne de voile relance
   `scripts/qa-fond.py` ; un écart = doc et règles revus, pas seuils
   baissés en silence.

## 4. Captures requises (preuves, pas illustrations)

Même projet démo, mêmes timecodes, avant/après fond, build et machine
notés sur chaque série. Nommage :
`fond-<taille>-<clair|sombre>-<royal|couleur|photo-blanche|photo-noire|video-claire|trend>-<voile>-<avant|apres>.png`
dans le dossier de preuves du patch, jamais une capture d'un autre build.

| Axe | Valeurs minimales |
|---|---|
| Tailles | téléphone 360×640, 390×844 ; tablette 768×1024, 834×1112, 1024×768 ; bureau 1280×800, 1440×900, 1920×1080 |
| Thèmes | clair, sombre, système (bascule en cours de session) |
| Fonds | royal (orbes au repos + en dérive), couleur 4 nuances + blanc/noir/jaune libres, photo blanche, photo noire, photo réelle contrastée, vidéo claire en boucle (image fixe + poster pause), trend au repos + pointeur |
| Voile | 0,45 (défaut/minimum), 0,65, 0,85 ; tentative sous 0,45 refusée/bornée visible |
| Intensités verre | subtle/balanced/crystal/elevated au moins en bureau sombre + téléphone clair (pires cas §2) |
| Écrans | Montage complet, Réglages ▸ Apparence ▸ Fond, modale, menu contextuel, toast, export en cours, projet vide, média hors ligne |
| Mesures jointes | ratio de l'outil de contraste sur les pixels réels derrière normal/muted/focus de chaque cellule pire cas ; échantillon pixel moniteur/scopes ; logs sans erreur inexpliquée pendant la série |

Critères sur capture : aucun débordement horizontal ni élément coupé,
zones sûres respectées, texte zoom 200 % sans disparition, focus
visible au clavier sur fond extrême, aucun orbe/fond visible derrière
le moniteur, avant/après comparés pour régression.

## 5. Checklist appareil réel

À cocher sur l'appareil, pas en émulateur seul ; noter modèle, OS,
build, résolution. Téléphone et tablette de Nlox en priorité, bureau
ensuite.

- [ ] Chaque fond (5) appliqué au doigt : aperçu immédiat, vignette
      active visible, cibles ≥ 44×44 px (vignettes ≥ 48 dp), aucun
      contrôle inerte dans Réglages ▸ Apparence ▸ Fond.
- [ ] Curseurs flou/voile/intensité : effet visible en direct, voile
      bloqué à 0,45 minimum avec explication, « Revenir au bleu royal »
      en un toucher sans perdre les autres réglages.
- [ ] Persistance : fond + voile + flou + pause batterie identiques
      après redémarrage complet et après bascule clair/sombre/système.
- [ ] Lisibilité au soleil/pleine luminosité et en pièce sombre :
      timeline, inspecteur, header sur photo blanche (sombre) et noire
      (clair) au voile 0,45 — règles §3 vérifiées à l'œil.
- [ ] Performance : lecture + scrub + zoom timeline 60 fps bureau,
      ≥ 30 fps tablette/téléphone, chaque fond séparément ; aucun gel
      d'interaction > 100 ms pendant export ; traces fps/CPU/GPU jointes.
- [ ] Pause mesurée au compteur de frames : perte de focus, export,
      lecture moniteur, économie batterie, animations coupées /
      reduced-motion → fond figé (poster), reprise propre, aucun son.
- [ ] Fond vidéo ≤ 720p/30 fps, muet, boucle sans saut visible ;
      trend fluide au pointeur/doigt, coupé en reduced-motion.
- [ ] Repli : asset supprimé/corrompu, format refusé, fichier trop
      gros (> 25 Mo photo / 200 Mo vidéo), dossier en lecture seule →
      retour royal, message humain, préférence conservée, aucun crash.
- [ ] Clavier externe tablette/bureau : tabulation complète, Échap
      rend le focus, raccourcis montage inactifs pendant saisie.
- [ ] Batterie/chauffe : 15 min d'édition fond vidéo puis trend,
      % batterie et ressenti notés ; dégradation propre si budget raté.
- [ ] Aucun nom/logo Craft ou Adobe visible ; Y Nova Cut et
      « YourCut AI by Quantum » partout où l'utilisateur regarde.

## 6. Non vérifié

- Aucune capture, aucun fps, aucun essai appareil : le rendu fond
  (royal/couleur/photo) n'a pas été exercé ici, `video`/`trend`
  retombent encore sur royal dans le code lu.
- Ratios = calcul sur tokens et piles alpha idéales ; le flou réel,
  l'anticrénelage du texte et les pixels d'une vraie photo peuvent
  déplacer les mesures — d'où la matrice §4 sur pixels réels.
- Opacité réelle des panneaux egui (supposée opaque d'après les tokens
  hex) à confirmer sur capture ; si un panneau devient translucide,
  la pile verre §2 s'applique et les règles §3 deviennent bloquantes.
- Partage du réglage fond entre Montage/Effets/Audio non prouvé ici.
