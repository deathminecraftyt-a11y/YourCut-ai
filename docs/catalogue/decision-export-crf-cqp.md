# Décision export id 856 — CRF vs CQP vs débit Mbps (à trancher par Nlox)

Date : 2026-12-21. Zone exclusive de ce lot : ce document uniquement.
Aucun commit, aucun push, aucun MCP, aucune autre modification.
**Rien n'est décidé ici** : ce fichier prépare le choix de Nlox
(options, conséquences, recommandation motivée), il ne le remplace pas.

## 1. Deux questions confondues à séparer

1. **Id 856 « Contrôle de la qualité »** (`MATRICE-1320.md:952`,
   statut `codee_non_prouvee`) : l'outil IA
   `yourcut.export_encoding_plan` doit-il exposer `bitrate_mode=crf`
   ou `bitrate_mode=cqp` (et la valeur `crf`/`qp` bornée) ?
2. **P0-5 « qualité CRF ou débit Mbps »** (`decisions-nlox-v3.md:153`,
   non tranchée : les « A » y sont des recommandations, pas des
   décisions) : les 7 presets de livraison promettent un débit en
   Mbps, le moteur FFmpeg livre du CRF — un seul des deux doit rester
   écrit partout (presets, QA, interface, outil IA).

Trancher l'une sans l'autre laisserait une promesse fausse quelque
part : les options du §4 répondent donc aux deux à la fois.

## 2. État constaté dans le dépôt (preuves, 2026-12-21)

| Surface | Ce qui est écrit | Preuve |
|---|---|---|
| Presets livraison (7) | Débit Mbps figé : YouTube 1080p 16, 4K 45, Shorts 12, TikTok 10, Reels 8, aperçu 2 Mbps ; audio AAC 320/192/96 kbps ou PCM 24-bit (ProRes, sans débit vidéo) | `yourcut/export/presets.py:80,87,94,101,108,122` |
| Moteur FFmpeg (11 presets) | Qualité CRF : H.264 CRF 18 (Shorts/YouTube), HEVC CRF 24/22, AV1 CRF 30/32, proxy CRF 23 ; audio 192/256/96 kbps ; aucun débit vidéo | `yourcut/engines/ffmpeg/presets.py:28-62` ; `engine.py:121-122` (`-b:a` seulement) |
| Traduction par encodeur | Le même « CRF » du preset devient `-crf` (libx264/libx265/libsvtav1/libaom-av1), `-cq` (NVENC), `-global_quality` (QSV), `-q:v` inversé (VideoToolbox), `-qp` 0..255 (rav1e) | `yourcut/engines/ffmpeg/encoders.py:81-110` |
| FilmCraft (Craft) | `BitrateMode` = CBR / VBR 1 passe (défaut) / VBR 2 passes / CRF (encodeur intégré H.264) / CQP (QP fixe, encodeurs matériels et supportés ; refusé en H.264 logiciel) ; CRF et QP bornés 0..51 | `craft/filmcraft/crates/export/src/settings.rs:107-133` ; `format.rs:355-365,598-613` |
| Prototype routes export | Accepte `crf` **et** `cqp` sans défaut, XOR, jamais avec débit cible ; ne choisit pas | `docs/catalogue/export-route-sim.md:36-41` |

Conséquence immédiate : aujourd'hui, un export « YouTube 1080p
16 Mbps » produit en réalité un fichier CRF 18 de taille et de débit
inconnus avant encodage, et l'audio livré (192/256 kbps) ne correspond
pas non plus aux 320 kbps promis (`p0-export-pipeline.md:24`).
Ce n'est pas un bug d'encodage, c'est un contrat contradictoire.

## 3. Ce que chaque mode fait vraiment

### CRF — qualité (perceptuelle) constante, débit libre

- L'encodeur vise une qualité visuelle à peu près constante : il
  dépense beaucoup de bits sur les scènes complexes (mouvement, grain,
  texte fin) et très peu sur les scènes simples (plan fixe, fond uni).
- Échelle x264/x265 : 0 (sans perte) à 51 (très dégradé), 23 par
  défaut ; ±6 ≈ débit doublé/divisé par deux, à contenu égal.
- **Le chiffre n'est pas portable** : CRF 18 en H.264, CRF 24 en HEVC
  et CRF 30 en AV1 visent une qualité comparable dans les presets
  actuels, mais ce sont trois échelles différentes (SVT-AV1 et
  libaom montent à 63, pas 51). Même codec, autre encodeur
  (NVENC `-cq`, QSV `-global_quality`, VideoToolbox `-q:v`) = autre
  compromis qualité/taille, malgré le même nombre affiché.
- Taille finale **imprévisible avant encodage** : c'est le prix de la
  qualité constante.

### CQP — quantificateur constant, débit libre aussi

- QP fixe appliqué partout, sans l'adaptation perceptuelle du CRF
  (pas de modulation selon le type d'image et la complexité locale).
- Même nombre ≠ même résultat : à QP égal au CRF, la qualité perçue
  est en général moins bien répartie (trop de bits là où l'œil ne
  voit rien, pas assez là où il regarde) et la taille varie encore
  plus selon le contenu.
- Son vrai usage : les encodeurs matériels qui n'offrent pas de CRF,
  les intermédiaires quasi sans perte à QP très bas, et les cas où
  l'on veut un pas de quantification strictement fixe.
- Dans FilmCraft, le CQP est d'ailleurs réservé aux encodeurs
  matériels/supportés et refusé en H.264 logiciel
  (`format.rs:602-603`) : le promouvoir en mode par défaut
  contredirait la base Craft.

### Débit Mbps — taille constante, qualité libre

- VBR 1 passe (cible + plafond), VBR 2 passes (analyse puis
  encodage, meilleure répartition, ~2× le temps) ou CBR (débit fixe,
  surtout diffusion en direct).
- Taille prévisible : `taille ≈ (débit vidéo + débit audio) × durée / 8`.
  Exemples avec les presets actuels, pour 60 s : YouTube 1080p
  (16 + 0,32 Mbps) ≈ 122 Mo ; Shorts (12 + 0,192) ≈ 91 Mo ;
  Reels (8 + 0,192) ≈ 61 Mo ; 4K (45 + 0,32) ≈ 340 Mo.
- Qualité variable : gaspillage sur les scènes simples, dégradation
  visible (blocs, flou) sur les scènes complexes si le débit est
  trop bas pour le contenu. À taille égale, un CRF bien réglé fait
  en général mieux qu'un VBR 1 passe, parce qu'il n'a pas de budget
  à respecter.
- C'est le langage des plateformes (limites d'envoi, recommandations
  d'upload) et le seul mode qui garantit « le fichier fera X Mo ».

### Compatibilité : ce que le mode ne change pas

Un lecteur ou une plateforme ne voit pas « CRF » ou « CQP » : il voit
un codec, un conteneur, un profil/niveau, une chroma, un débit. À
codec et conteneur égaux, les trois modes produisent des fichiers
également lisibles. Ce qui peut casser la compatibilité, ce sont les
**pics de débit** sans plafond (CRF/CQP sur scène très complexe) face
à une limite de plateforme ou de décodeur, et le choix du codec
lui-même (HEVC/AV1 moins universels que H.264) — ce dernier point est
hors id 856. ProRes n'est concerné par aucun des trois modes (profil
intra fixe). L'audio (kbps/PCM) est un réglage séparé, non tranché ici.

### Ordres de grandeur taille (simulation, pas mesure)

Estimation du prototype `export-route-sim.md:61-66` (60 s, 1920×1080,
30 fps, AAC 192 kbps) : H.264 CRF 23 → 32,4–104,3 Mo ; H.264 CQP 23 →
24,0–138,5 Mo. Les intervalles se recouvrent et sont larges : c'est
exactement l'imprévisibilité à assumer en CRF/CQP, et ces chiffres
sont des ordres de grandeur de simulation, **pas** des encodages
mesurés. Aucun équivalent « CRF 18 = 16 Mbps » n'existe : l'équivalence
dépend du contenu, de la résolution et du fps.

## 4. Options

### A. CRF partout, promesse Mbps retirée (recommandation P0-5 des sources)

- Presets de livraison réécrits en CRF par codec (valeurs actuelles du
  moteur : 18/24/30…), QA qui **mesure** débit et taille réels après
  encodage au lieu de vérifier une promesse.
- Id 856 : `bitrate_mode=crf` seul exposé à l'IA (valeur bornée par
  encodeur), CQP gardé en interne pour le matériel.
- Qualité : la meilleure à taille donnée, constante d'une vidéo à
  l'autre. Taille : imprévisible (facteur ~3 entre scènes simples et
  complexes à CRF égal, cf. simulation). Compatibilité : inchangée,
  sauf pics de débit non plafonnés.
- Travail : le plus faible — le moteur fait déjà du CRF ; on aligne
  les textes, la QA et le schéma IA. Risque principal : déception
  « fichier énorme » sur contenu bruité/grain, et envois plateforme
  plus lourds que nécessaire sur contenu simple.

### B. Débit Mbps imposé partout, moteur aligné

- Presets de livraison inchangés (16/45/12/10/8/2 Mbps), moteur et QA
  alignés dessus : VBR 1 passe avec cible + plafond (et option
  2 passes pour H.264, déjà modélisée côté FilmCraft).
- Id 856 : le contrôle qualité devient secondaire (débit cible/max
  exposés à l'IA, ids 853-855) ; CRF/CQP non exposés ou mode expert.
- Qualité : variable, moindre à taille égale sur scènes complexes,
  gaspillage sur scènes simples. Taille : prévisible au Mo près.
  Compatibilité : la meilleure face aux limites d'envoi plateforme.
- Travail : replan du lot export (moteur, QA, presets, tests) —
  c'est le choix « non-A » qui impose un replan avant codage
  (`decisions-nlox-v3.md`, règle QA synthèse v2 §2.3).

### C. Hybride : CRF par défaut + plafond Mbps optionnel, CQP expert/matériel

- Défaut = CRF (qualité constante) ; chaque preset plateforme peut
  ajouter un **plafond** Mbps (qualité contrainte : CRF + débit max),
  qui ne mord que sur les scènes complexes pour borner taille et pics.
- Id 856 : `bitrate_mode=crf` exposé à l'IA avec `max_bitrate_mbps`
  optionnel ; `cqp` exposé seulement en mode expert ou quand
  l'encodeur choisi (matériel) n'a pas de CRF — jamais en défaut,
  toujours nommé comme tel dans le manifeste.
- Qualité : celle du CRF tant que le plafond ne mord pas ; quand il
  mord, dégradation localisée sur les scènes complexes (à signaler
  dans le rapport QA, pas en silence). Taille : bornée supérieurement,
  libre en dessous. Compatibilité : pics maîtrisés.
- Travail : moyen — le plafond se traduit différemment par encodeur
  (VBV x264/x265, `-maxrate` NVENC/QSV…) et doit être prouvé par
  encodeur, pas supposé. C'est l'option la plus complète et la plus
  exigeante en tests.

### D. CQP par défaut

- QP fixe partout, CRF et Mbps retirés.
- Qualité : moins bien répartie que le CRF à taille égale ; taille
  encore plus variable ; aucun bénéfice pour l'utilisateur final.
  Contredit FilmCraft (CQP refusé en H.264 logiciel) et obligerait à
  réécrire les presets moteur qui sont en CRF.
- Mentionnée pour exhaustivité ; **déconseillée**.

## 5. Comparaison

| Critère | A. CRF seul | B. Mbps imposé | C. Hybride CRF + plafond | D. CQP défaut |
|---|---|---|---|---|
| Qualité perçue | Constante, optimale à taille égale | Variable, creux sur scènes complexes | Constante, sauf si plafond mord | Moins bien répartie |
| Taille fichier | Imprévisible (~×3 selon contenu) | Prévisible | Bornée au-dessus | Très imprévisible |
| Pics de débit / limites plateforme | Non plafonnés | Plafonnés | Plafonnés | Non plafonnés |
| Compatibilité lecteur | Identique à codec égal | Identique | Identique | Identique |
| Cohérence avec le moteur actuel | Totale (déjà CRF) | À refaire | Partielle (plafond à ajouter) | À refaire |
| Cohérence avec FilmCraft | Bonne (CRF intégré) | Bonne (VBR défaut Craft) | Bonne | Mauvaise (CQP matériel) |
| Simplicité pour l'utilisateur/IA | Un chiffre qualité par codec | Un chiffre Mbps familier | Deux chiffres, défaut simple | Un chiffre trompeur |
| Travail estimé | Faible | Élevé (replan lot E) | Moyen | Moyen, sans bénéfice |

## 6. Recommandation (à valider ou rejeter par Nlox)

**Option C si le plafond est prouvé par encodeur, sinon option A.**
Raison : YourCut vise la qualité de livraison (Shorts/YouTube
ré-encodés par les plateformes, où partir d'une source propre compte
plus qu'un débit exact) et son moteur est déjà en CRF ; le seul vrai
défaut du CRF pur — taille et pics imprévisibles — est corrigé par le
plafond optionnel de C, sans payer le replan de B ni la qualité
variable du Mbps imposé. Le CQP reste disponible là où il est le bon
outil (matériel, expert), sans devenir le langage par défaut.

Si Nlox préfère la simplicité absolue (un seul chiffre, aucun plafond
à tester), A est le repli propre. B ne se justifie que si la taille
prévisible au Mo près est une exigence produit (envois contraints,
quotas) supérieure à la qualité constante.

## 7. Garde-fous quelle que soit l'option (passe critique)

- **Jamais d'équivalence inventée** CRF ↔ Mbps ↔ QP dans l'interface,
  la QA ou l'outil IA : les trois échelles ne se convertissent pas.
- **Bornes par encodeur, pas uniformes** : 0..51 vaut pour
  x264/x265/FilmCraft, pas pour SVT-AV1/libaom (0..63) ni rav1e
  (QP 0..255). Le schéma IA doit borner selon l'encodeur réel.
- **Repli matériel annoncé** : quand le « CRF » devient `-cq`,
  `-global_quality` ou `-q:v` (encoders.py:87-99), le manifeste et le
  rapport QA nomment l'encodeur et le mode réellement utilisés ;
  sinon deux exports « CRF 18 » de qualités différentes portent le
  même nom.
- **Plafond qui mord = avertissement QA**, avec timecodes si possible,
  jamais une dégradation silencieuse.
- **Un seul texte fait foi** : presets livraison, presets moteur, QA,
  interface et schéma IA disent le même mode et les mêmes valeurs
  (y compris l'audio 320 vs 192/256 kbps, à aligner dans le même lot).
- **Preuve avant « fait »** (id 856, matrice) : même clip, deux
  qualités → tailles et PSNR/SSIM différents mesurés par ffprobe,
  sur un corpus couvrant scène simple, mouvement, grain/bruit, texte
  fin et scène sombre ; plus un export réel par preset avec QA et
  manifeste. Aucun de ces encodages n'est fait dans ce lot.

## 8. Formulaire de décision pour Nlox

```text
Id 856 / P0-5 export — je choisis :
[ ] A. CRF partout, promesse Mbps retirée, QA mesure le réel
[ ] B. Débit Mbps imposé partout (replan du lot export accepté)
[ ] C. Hybride CRF par défaut + plafond Mbps optionnel, CQP expert/matériel
[ ] D. CQP par défaut (déconseillé)
Précisions éventuelles : plafond par preset ? CQP visible ou caché ?
```

Sans réponse, l'état reste celui du §2 : 0 route d'export sur 7
`ready`, promesse Mbps et moteur CRF contradictoires, id 856
`codee_non_prouvee`.

## 9. Limites de ce document

- Aucun encodage réel réalisé ici : les tailles citées sont soit des
  calculs arithmétiques (Mbps × durée), soit la simulation du
  prototype routes export, explicitement non mesurée.
- Aucune vérification sur l'appareil de Nlox, aucun envoi plateforme
  testé, aucun encodeur matériel (NVENC/QSV/VideoToolbox) exercé.
- Les échelles et comportements d'encodeurs sont posés de connaissance
  générale cohérente avec le code lu ; ils devront être confirmés par
  les preuves du §7 avant tout branchement.
- Ce document ne modifie ni presets, ni moteur, ni QA, ni schéma IA :
  l'implémentation de l'option choisie appartient aux zones concernées,
  après décision de Nlox.
