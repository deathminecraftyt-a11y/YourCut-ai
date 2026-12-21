# Étape 5 — QA du style Quantum (agent 3/3, skill browser-qa-audit)

Préparation de l'audit qualité du style YourCut AI by Quantum, avant
application du style bleu royal translucide sur la base Craft
(FilmCraft/EffectCraft/SoundCraft). Aucun test n'a encore été exécuté :
ce document est le protocole, les critères d'acceptation et la grille de
rapport. Aucun résultat ne doit être annoncé sans capture ni mesure réelle.

Style de référence : skill `quantum-royal-glass-style` — bleu royal
`#1D4ED8` en clair / `#3B82F6` en sombre, surfaces verre dépoli
`backdrop-filter: blur(12px–24px) saturate(150%–170%)`, fond animé
(orbes, ruban, particules), fonds personnalisables comme les autres apps
Quantum (couleur, photo, vidéo muette en boucle, trend tactile), clair et
sombre, WCAG AA+, aucune mascotte, aucun néon.

## 1. Périmètre à inventorier avant tout test

Pour chaque surface de YourCut, lister routes/écrans et contrôles primaires
(boutons, icônes, menus, paramètres) ; un contrôle présent mais inerte est
un bug. Surfaces minimales :

- Accueil / projets, import média, bibliothèque d'assets.
- Timeline : pistes, clips, playhead, zoom, outils (sélection, lame, trim),
  transitions, titres, sous-titres.
- Moniteurs source/programme, scopes, panneau effets, étalonnage.
- Audio : mixeur, formes d'onde, niveaux.
- Export : presets, file de rendus, progression.
- Paramètres d'apparence : thème clair/sombre, intensité de translucidité
  (subtle/balanced/crystal), nuance d'accent, fond personnalisable
  (couleur/photo/vidéo/trend tactile), animations on/off.
- Modales, popovers, menus contextuels, toasts, écran « À propos ».

Chaque réglage d'apparence doit produire un effet visible immédiat et
persister après rechargement/redémarrage ; tester les deux.

## 2. Contraste WCAG sur surfaces translucides

Le piège du verre dépoli : le contraste dépend de ce qu'il y a derrière
(fond animé, photo ou vidéo de l'utilisateur, image vidéo du moniteur).
Protocole :

- Mesurer le contraste du texte sur le **pire fond réel**, pas sur la
  couleur théorique : fond le plus clair et le plus sombre atteignables
  (orbes au maximum, photo blanche, photo noire, vidéo claire en boucle).
- Seuils : texte normal ≥ 4,5:1, texte large et icônes porteuses de sens
  ≥ 3:1, bordures de champs et focus ≥ 3:1 (WCAG AA). Viser AAA (7:1)
  pour le texte des panneaux denses (timeline, inspecteur).
- Vérifier chaque combinaison : clair/sombre × 3 intensités de
  translucidité × 4 nuances d'accent × fonds (défaut, couleur extrême,
  photo claire, photo sombre, vidéo). Toute combinaison qui échoue doit
  soit être corrigée (opacité plancher, voile de lisibilité), soit bloquée
  dans le sélecteur avec explication.
- Ne jamais porter une information par la couleur seule : état sélectionné,
  piste verrouillée/muette, clip hors ligne, erreur d'export doivent avoir
  icône, texte ou motif en plus.
- Capturer chaque mesure avec l'outil de contraste et la capture d'écran
  correspondante ; joindre les deux au rapport.

## 3. Focus, clavier et tactile

- Navigation clavier complète : ordre de tabulation logique (header →
  panneaux → timeline → inspecteur), aucun piège, `Échap` ferme modales et
  menus et rend le focus à l'élément d'origine.
- Focus visible partout : anneau 2 px couleur accent (`#1D4ED8` clair /
  `#3B82F6` sombre) avec contraste ≥ 3:1 sur verre dépoli clair et sombre ;
  jamais `outline: none` sans remplacement.
- Raccourcis montage (lecture, coupe, zoom, annuler) : vérifier qu'ils ne
  se déclenchent pas pendant la saisie de texte (titre, sous-titre, recherche).
- Cibles tactiles ≥ 44×44 px (poignées de trim, boutons de piste, icônes
  d'outils) sur téléphone/tablette ; tester au doigt, pas seulement à la souris.
- États hover, active, disabled, sélectionné distinguables sans la couleur seule.

## 4. Reduced-motion et animations

- `prefers-reduced-motion: reduce` : orbes, ruban et particules coupés,
  fond statique, transitions réduites à l'essentiel ; vérifier que rien ne
  clignote plus de 3 fois par seconde.
- Réglage manuel « animations » dans l'app, indépendant du système,
  persistant.
- Fond vidéo personnalisable : muet, en boucle, pause automatique quand
  l'onglet/l'app est en arrière-plan ou pendant un export ; jamais de son
  surprise.
- Les animations d'interface (180–260 ms) ne doivent jamais retarder une
  action de montage ni déplacer la timeline sous le pointeur.

## 5. Performance de la translucidité sur la timeline

Le `backdrop-filter` sur de grandes surfaces qui bougent (timeline qui
défile, playhead, moniteur vidéo derrière des panneaux translucides) est le
risque principal. Budgets à mesurer, pas à supposer :

- Lecture vidéo + défilement timeline + zoom : **60 fps** soutenus sur
  bureau, **30 fps minimum** sur tablette/téléphone ; aucune chute visible
  pendant un scrub du playhead.
- Mesurer avec le fond animé complet (orbes + particules), puis fond photo,
  puis fond vidéo : chaque mode doit tenir le budget ou dégrader proprement
  (particules coupées, blur réduit) avec réglage automatique documenté.
- Limiter le nombre de surfaces `backdrop-filter` simultanées et leur aire ;
  préférer un fond translucide sans blur sur les zones qui défilent vite
  (règle des clips) si la mesure l'exige.
- Export en cours : l'interface reste réactive, la progression se met à
  jour sans saccade, aucun gel > 100 ms sur les interactions.
- Mémoire : fond vidéo + proxies + timeline longue, surveiller les fuites
  après 30 min d'édition simulée.
- Enregistrer les traces (fps, temps d'image, CPU/GPU) dans le rapport,
  avec la machine et la résolution exactes.

## 6. Tailles téléphone / tablette / bureau

Tester aux tailles réelles, portrait et paysage, aucun débordement
horizontal, aucun élément coupé, timeline toujours utilisable :

| Classe | Tailles à tester | Points critiques |
|---|---|---|
| Téléphone | 360×640, 390×844 | timeline tactile, panneaux en tiroir, moniteur lisible, export accessible |
| Tablette | 768×1024, 834×1112, 1024×768 | panneaux dockables, cibles 44 px, clavier externe |
| Bureau | 1280×800, 1440×900, 1920×1080 | multi-panneaux, scopes, densité d'information |

- Vérifier les zones sûres (encoche, barre gestuelle) et le plein écran.
- Captures avant/après style pour chaque taille et chaque thème, afin de
  détecter les régressions visuelles par comparaison.
- Texte à 200 % de zoom navigateur/système : rien ne doit disparaître.

## 7. Console, réseau et erreurs pendant l'audit

- Capturer erreurs console et réseau (500, 404, CORS, exceptions) pendant
  tout l'audit ; toute erreur silencieuse est un bug à rapporter.
- Exercer chaque contrôle primaire et vérifier l'effet promis, y compris
  les paramètres d'apparence et leur persistance.
- Tester les cas limites : projet vide, média hors ligne, export annulé,
  fond vidéo illisible, photo énorme, accent personnalisé extrême.

## 8. Grille de rapport de chaque bug

Pour chaque défaut : écran/surface, taille et thème, étapes de
reproduction, capture avant/après, mesure (contraste, fps, ms) si
applicable, cause racine, correction, preuve de re-test. Classer :
bloquant (perte de travail, illisible, inerte), majeur (contraste AA
raté, chute fps, focus perdu), mineur (cosmétique).

## 9. Critères d'acceptation du style

Le style n'est « terminé » que si, preuves à l'appui :

1. Contraste AA partout, y compris pire fond personnalisable, clair et sombre.
2. Focus visible et navigation clavier/tactile complète, cibles ≥ 44 px.
3. Reduced-motion respecté, fond vidéo muet et mis en pause hors écran.
4. Budgets fps tenus sur timeline dans les trois classes d'appareils.
5. Aucun débordement aux tailles testées, captures comparées.
6. Zéro erreur console/réseau non expliquée pendant l'audit.
7. Chaque réglage d'apparence a un effet visible et persiste.

Non vérifié à ce stade : tout l'audit reste à exécuter sur l'interface
YourCut réelle une fois le style appliqué à la base Craft ; ce document ne
prouve aucun rendu.
