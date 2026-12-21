# Protocole captures finales — 3 apps, clair/sombre, fonds, accessibilité

Date : 2026-12-21. Zone exclusive : ce fichier uniquement.
**Aucune capture réelle, aucun commit/push, aucun MCP dans cette tâche.**
Ce protocole définit comment produire et juger les captures finales ; il ne
prouve pas que les écrans passent. Références : `p1-interface.md` (seuils
pixel clair/sombre), `fond-prefs-sim.md` (contrat fonds), 
`accessibilite-gate-sim.md` (règles déclaratives à re-prouver sur rendu),
`docs/captures-linux/RAPPORT-CLAIR-SOMBRE.md` (mesures existantes).

Apps : **Montage** (FilmCraft), **Effets** (EffectCraft), **Audio**
(SoundCraft). Surfaces : GUI native et PWA/web de chaque app — une surface
ne prouve jamais l'autre.

## 1. État actuel connu (point de départ, pas un verdict final)

| Surface | État connu | Conséquence pour ce protocole |
|---|---|---|
| GUI sombre (3 apps) | partiel : captures bureau existantes | à refaire dans la matrice complète, pas réutilisables comme « finales » |
| PWA clair | partiel | à refaire ; ne compense pas la GUI |
| Montage clair GUI | **cassé, mesuré** : luminance moy. 34,0 vs 28,6 sombre (Δ +5,4), 2,2 % de pixels > 180, `appearanceMode: "light"` pourtant persisté | bloqueur P0 : aucune série « finale » tant que le §7.1 n'est pas vert sur l'artefact livré |
| Effets clair GUI | mesuré OK bureau : Δ +171,0, 79,9 % pixels clairs | à re-prouver aux autres tailles/surfaces |
| Audio clair GUI | mesuré OK bureau : Δ +157,6, 86,4 % pixels clairs | idem |
| Fonds modifiables | contrat logique simulé seulement, rendu GUI non vérifié | captures §5 obligatoires, aucun acquis |
| Accessibilité | garde déclarative simulée, aucun rendu/lecteur d'écran réel | §6 sur rendu réel obligatoire |

## 2. Conditions de capture (identiques pour toute la série)

- **Artefact nommé** : version + commit + SHA256 du binaire (GUI) ou URL +
  hash du build servi (PWA). Capturer l'artefact livré, pas un build local
  différent. Toute recapture après correctif = nouvelle série datée, jamais
  écrasement silencieux des échecs.
- **Profil isolé et décrit** : HOME/config vierges par app, plus le profil
  cassé connu Montage (`appearanceMode=light`, store sombre) en cas dédié.
  Prefs relues et jointes (expurgées de tout secret/chemin personnel) après
  chaque bascule de thème/fond.
- **État déterministe** : même projet démo (hash du projet joint), même frame
  média (pause, timecode noté), horloge/animation figées ou horodatage hors
  zone capturée, curseur masqué sauf captures focus/hover dédiées, aucune
  notification OS, langue `fr_BE.UTF-8` + pref `fr`.
- **PNG brut non retouché** : pas de recadrage, compression avec perte,
  filtre ni annotation sur l'original ; les annotations vivent dans des
  copies suffixées `-annote`. Échecs conservés et listés, jamais supprimés
  pour embellir la série.
- **Journaux joints** : stderr de lancement (GUI), console + réseau (PWA :
  erreurs JS, 404/500/CORS), pendant toute la session de capture.

## 3. Matrice cœur (obligatoire, par app et par surface)

Tailles (CSS px / fenêtre, DPR noté au manifeste) :

| Classe | Taille | Notes |
|---|---|---|
| Téléphone | 390×844 | + 360×800 si un débordement est suspecté |
| Tablette | 820×1180 | portrait ; paysage 1180×820 pour l'écran éditeur |
| Bureau | 1440×900 | + 1600×1000 (comparable au rapport QA existant) et 1366×768 (petit bureau) pour l'écran éditeur |

Écrans par app (mêmes états clair et sombre) :

| # | Écran | Montage | Effets | Audio |
|---|---|---|---|---|
| E1 | Accueil / projet démo chargé | ✓ | ✓ | ✓ |
| E2 | Éditeur principal (timeline/canvas/pistes visibles) | ✓ | ✓ | ✓ |
| E3 | Réglages ▸ Apparence + Fond | ✓ | ✓ | ✓ |
| E4 | Menu ou dialogue primaire ouvert | ✓ | ✓ | ✓ |
| E5 | Export / partage (avant lancement) | ✓ | ✓ | ✓ |
| E6 | État vide ou erreur lisible (sans données personnelles) | ✓ | ✓ | ✓ |

Matrice cœur = 3 apps × 2 surfaces × 2 thèmes × 3 classes de taille ×
6 écrans = **216 captures**, plus les variantes bureau/tablette-paysage de
E2. Si une surface n'existe pas encore à une taille (ex. GUI native
téléphone), la case est marquée `N/A-surface` avec justification écrite au
manifeste — jamais silencieusement omise, jamais remplacée par l'autre
surface.

Bascule prouvée, pas seulement état final : pour E2 bureau, séquence
sombre → clair → sombre **en session** (Réglages ▸ Apparence, sans
redémarrage), plus clair posé par `prefs.set` headless puis GUI ouverte
(Montage d'abord, puis Effets/Audio), plus mode système si disponible.

## 4. Fonds modifiables (sous-matrice, écran E2 + E3)

Kinds du contrat : `couleur`, `photo`, `video`, `trend`
(orbes/ruban/particules), par thème clair et sombre, fond bleu royal
translucide par défaut. Cas obligatoires (bureau + téléphone, GUI + PWA) :

1. Défaut royal clair et sombre (référence).
2. Couleur extrême : blanc en sombre, noir en clair, rouge saturé.
3. Photo claire en sombre et photo sombre en clair (zone locale
   défavorable incluse : le contraste moyen ne suffit pas, §6).
4. Vidéo : frame claire et frame sombre du même asset, boucle, **sans
   audio**, puis `prefers-reduced-motion` activé (image figée, choix
   conservé).
5. Trend : chaque motif, intensité min et max, reduced-motion figé.
6. Voile au minimum demandé (0) : le rendu doit montrer le voile imposé
   ≥ 0,45, pas un fond illisible.
7. Asset absent/invalide/licence retirée : repli bleu royal visible +
   message, jamais fond vide ni crash.
8. Persistance : choix posé, app relancée, même fond ; choix clair et
   sombre indépendants (changer l'un ne réécrit pas l'autre).
9. Le fond ne capte aucun clic/toucher : un contrôle au-dessus du fond
   répond sur la capture d'interaction jointe (état avant/après).

## 5. Accessibilité sur rendu (captures + mesures, pas déclarations)

- **Contraste mesuré sur pixels rendus** (translucidité comprise) :
  ≥ 4,5:1 texte normal, ≥ 3:1 texte large et icônes seules, sur chaque
  thème × fond du §4. Échantillonner les zones réelles de texte, y compris
  la zone locale la plus défavorable d'une photo/vidéo — pas la couleur
  moyenne déclarée.
- **Focus clavier visible** : captures Tab sur E2/E3/E4 montrant l'anneau
  de focus à chaque étape primaire ; ordre logique, aucun piège, Échap
  ferme les dialogues. Une capture statique ne prouve pas l'ordre : joindre
  la liste ordonnée des contrôles visités.
- **Cibles tactiles ≥ 44×44 px** mesurées sur les captures téléphone ;
  aucun contrôle primaire coupé, aucun débordement horizontal, à toutes
  les tailles du §3.
- **Zoom 200 % / reflow** bureau et taille de police système augmentée
  (téléphone/tablette) sur E2/E3 : contenu lisible, pas de perte de
  fonction.
- **Reduced-motion** : vidéo/trend figés (§4.4–4.5), aucune animation non
  essentielle subsistante.
- **Pas d'information par la couleur seule** : états (sélection, erreur,
  enregistrement) distinguables en capture niveaux de gris jointe.
- **Labels** : icônes seules avec nom accessible vérifié dans l'arbre
  d'accessibilité/DOM (PWA) ou l'outil d'inspection GUI — la capture seule
  ne le prouve pas ; joindre l'extrait. Lecteur d'écran réel
  (TalkBack/VoiceOver/NVDA selon surface) : hors captures, à rapporter
  séparément, jamais déduit des images.

## 6. Nommage, manifeste et preuves par hash

Nommage : `<app>-<surface>-<theme>-<taille>-<ecran>-<fond>.png`
(ex. `montage-gui-clair-390x844-e2-royal.png`), minuscules, sans espace.

Manifeste `manifest.json` (ou CSV équivalent) joint à la série, une ligne
par capture :

- fichier, **SHA256 du PNG**, dimensions réelles en pixels, DPR ;
- app, surface, version, commit, SHA256 du binaire ou du build PWA ;
- thème demandé **et** thème relu dans les prefs après capture, fond
  (kind + paramètres + hash d'asset le cas échéant) ;
- taille demandée, OS/navigateur + version, locale, projet démo (hash),
  timecode/frame, date-heure avec fuseau, opérateur/outil de capture ;
- SHA256 des journaux joints (stderr/console/réseau) et des prefs expurgées ;
- verdict par critère du §7 (`pass`/`fail`/`N/A` + justification), mesures
  (Δ luminance, % pixels > 180, contrastes échantillonnés, plus petite
  cible tactile).

Règles hash :

- SHA256 clair ≠ SHA256 sombre pour le même écran/taille/fond ; deux
  captures identiques ne comptent jamais comme deux preuves.
- Retour sombre après aller-retour : hash égal à la référence sombre
  **ou** écart expliqué et mesuré (horloge, frame) — jamais accepté sans
  explication.
- Le hash prouve l'intégrité du fichier livré, pas sa conformité : un
  hash présent avec un verdict `fail` reste un échec.
- Vérification indépendante : `sha256sum -c` sur le manifeste rejoué par
  une autre personne/agent avant acceptation ; résultat joint.

## 7. Critères d'acceptation (tous requis pour « captures finales »)

1. **Clair réel (bloqueur Montage)** : par app/surface/écran E1–E3,
   Δ luminance moyenne clair − sombre ≥ 30 (0–255) **et** ≥ 40 % de
   pixels de luminance > 180 en clair, moniteurs/timeline légitimement
   sombres documentés si masque de mesure utilisé (masque joint, jamais
   ajusté après coup pour passer). Référence cassée : Δ +5,4 / 2,2 %.
2. **Tokens** : au moins un échantillon fond/panneau proche (±24/canal) de
   `surface.background`/`surface.panel` de la variante affichée ; aucun
   fond sombre `#060a14` en mode clair hors moniteurs.
3. **Matrice complète** : 216 cases du §3 présentes ou `N/A-surface`
   justifiées ; §4 et §5 complets ; aucun écran primaire coupé/débordant.
4. **Fonds** : les 9 cas du §4 passent, repli royal et voile imposé
   visibles, persistance après relance prouvée.
5. **Accessibilité** : contrastes rendus AA, focus visible et ordre joint,
   cibles ≥ 44 px, zoom 200 % sans perte, reduced-motion figé.
6. **Identité** : titre de fenêtre, À propos et écrans en YourCut sur
   capture ; noms/URLs amont seulement en attribution licence.
7. **Propreté** : aucune donnée personnelle, aucun secret, aucun chemin
   personnel dans captures, prefs jointes ou journaux ; FR visible sur
   les écrans (restes anglais listés par app, pas masqués).
8. **Journaux** : aucune erreur console/réseau/stderr nouvelle pendant la
   série ; tout warning listé avec disposition.
9. **Manifeste vérifié** : §6 complet, `sha256sum -c` rejoué et joint,
   échecs conservés dans la série avec leur verdict.

Un seul critère en échec = série « intermédiaire », rapportée comme telle
avec la liste exacte des cases en échec et la prochaine action.

## 8. Passe critique (critic-loop) — pièges et garde-fous

- **Luminance qui passe, texte illisible** : le §7.1 ne remplace ni le
  contraste échantillonné (§5) ni la relecture humaine de chaque E2/E3.
- **Capture choisie** : série produite en une session scriptée quand
  possible ; toute reprise manuelle d'une case est notée au manifeste.
- **PWA ≠ GUI** : le clair PWA partiel actuel ne doit pas masquer le
  Montage clair GUI cassé ; verdicts séparés par surface, toujours.
- **Fond photo/vidéo** : contraste sur moyenne déclarée insuffisant —
  zone locale défavorable obligatoire (§4.3, §5).
- **Translucidité** : mesurer sur le composite rendu, jamais sur les
  tokens seuls ; un fond différent derrière le verre change le verdict.
- **Hash différent ≠ thème différent** : un curseur ou une horloge suffit
  à changer le hash ; d'où état déterministe (§2) + seuils pixel (§7.1).
- **Téléphone GUI inexistant** : `N/A-surface` explicite plutôt qu'une
  fenêtre bureau réduite présentée comme téléphone.
- **Appareil réel** : Xvfb/émulateur ne prouvent ni GPU réel, ni tactile,
  ni lecteur d'écran ; au moins E2 clair/sombre par app sur l'appareil de
  Nlox avant de dire « final » au sens produit.

## 9. Non vérifié par ce document

- Aucune capture produite ici ; l'état du §1 vient des mesures existantes
  citées, non rejouées dans cette tâche.
- Seuils 30/40 % calibrés sur le bureau : à confirmer au téléphone, où les
  moniteurs occupent une part plus grande de l'écran (ajuster par masque
  documenté, pas en abaissant le seuil en silence).
- Outil de capture GUI/PWA, disponibilité des surfaces téléphone/tablette
  natives et lecteur d'écran réel : à établir par l'équipe qui exécutera
  la série.
