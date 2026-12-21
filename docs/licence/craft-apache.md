# Carve-out Apache Craft — audit des notices (agent 2/5)

Date : 2026-12-21. Périmètre lu : `LICENSE`, `NOTICE` (racine),
`craft/{filmcraft,effectcraft,soundcraft}/{LICENSE-APACHE,LICENSE-MIT,NOTICE,ATTRIBUTION.md,UPSTREAM.md}`,
`LICENSES/` (README, `Apache-2.0.txt`, `MIT-*.txt`, `OFL-*.txt`,
`craft/*-NOTICE.txt`, `craft/*-ATTRIBUTION.md`, `craft/effectcraft-sam2-NOTICE.txt`).
Aucun commit. **Ceci n'est pas un avis juridique définitif** : relecture par un
juriste requise avant distribution publique (déjà noté dans `LICENSES/README.md`).

## Verdict court

Le carve-out est présent et globalement cohérent : le code Craft d'origine
reste MIT **ou** Apache-2.0 au choix du réutilisateur — donc réutilisable et
vendable par d'autres — et l'interdiction de vente ne vise que le code YourCut
et les produits qui le contiennent. Les textes de licence et les notices
amont sont conservés en double (dans chaque `craft/*/` et copiés dans
`LICENSES/`). Les manques sont surtout : (1) la frontière entre modifications
YourCut faites *dans* les fichiers Craft et code Craft d'origine n'est pas
délimitée fichier par fichier, et une formulation peut se lire comme si ces
modifications étaient elles-mêmes Apache ; (2) craft-libs n'a pas de notice ;
(3) plusieurs fichiers d'attribution/upstream sont périmés après les vagues
de restyle (marques, icônes) ; (4) la conformité Apache §4(b)/(d) en
distribution binaire dépend du packaging, non vérifié ici.

## 1. Ce qui est correct et complet

- **Carve-out en tête de `LICENSE`** : « This license covers only the code
  written for YourCut AI by Quantum… Portions derived from the Crafting Apps
  (FilmCraft, EffectCraft, SoundCraft, craft-libs)… remain under the MIT
  License or the Apache License 2.0, at your option… Nothing in this license
  restricts rights granted by those licenses over those portions. » Le §3
  répète que l'interdiction de vente vise le code YourCut et tout produit ou
  service qui le contient, en tout ou en partie. C'est la bonne architecture :
  Apache-2.0 §4 (dernier alinéa) permet des conditions différentes pour ses
  propres modifications, à condition de respecter Apache pour la partie
  d'origine — ce que le carve-out déclare.
- **Conséquence assumée et écrite honnêtement** dans `LICENSES/README.md`
  (couche 1) : « ces parties d'origine restent réutilisables et même
  vendables par d'autres sous MIT/Apache. La licence YourCut ne peut pas les
  relicencier ni retirer ces droits. » Exact : quiconque peut prendre
  FilmCraft/EffectCraft/SoundCraft d'origine (ou les extraire d'ici, hors
  ajouts YourCut) et les vendre. La protection YourCut ne porte que sur les
  ajouts (cerveau IA, MCP `yourcut.*`, style, identité, logo Y Nova Cut…).
- **Textes intégraux présents** : `LICENSES/Apache-2.0.txt` (§§1–9 complets,
  jusqu'à « END OF TERMS AND CONDITIONS » ; pas d'annexe-modèle, ce qui est
  l'usage courant), un `MIT-*.txt` par app avec sa ligne de copyright propre
  (ArtCraft Team and the FilmCraft/EffectCraft/SoundCraft contributors),
  identiques en lecture aux `craft/*/LICENSE-MIT`, et les deux textes aussi
  dans chaque `craft/*/LICENSE-APACHE` / `LICENSE-MIT` (178 lignes chacun
  pour Apache). `LICENSES/README.md` affirme une vérification par `cmp` le
  2026-12-21 ; non re-vérifiée ici (lecture seule).
- **Notices amont conservées** : chaque `craft/*/NOTICE` est présent avec son
  en-tête « Licensed under the MIT License or the Apache License, Version
  2.0, at your option » et ses notices tierces détaillées (polices egui :
  emoji-icon-font MIT, Noto Emoji OFL, Ubuntu Light UFL-1.0, Hack
  MIT/Bitstream Vera ; base64/brotli BSD/MIT ; CPAL Apache ; pulseaudio MIT ;
  côté EffectCraft : winx Apache-2.0 WITH LLVM-exception avec texte complet,
  rustix MIT, jpeg-encoder MIT+IJG avec mention « based in part on the work
  of the Independent JPEG Group », sctk-adwaita MIT, winapi-util MIT…).
  Copies dans `LICENSES/craft/*-NOTICE.txt` et `*-ATTRIBUTION.md`, plus
  `effectcraft-sam2-NOTICE.txt` (port SAM 2, Apache-2.0, Hugging Face/Meta).
- **Attribution des assets** : `craft/*/ATTRIBUTION.md` très détaillés
  (auteur/source/licence par asset, sidecars `.attribution`), y compris les
  exceptions non-Apache : fixtures IJG, polices OFL, domaine public
  NASA/films, CC0, modèles téléchargeables (MobileSAM, MediaPipe, Whisper —
  Apache/MIT, non bundlés), code transcrit AMD AMF et NVIDIA NVENC (MIT, en-têtes
  conservés), catalogue d'icônes craft-libs (ISC/MIT/Apache).
- **Polices** : 5 textes OFL dans `LICENSES/` (Inter, JetBrains Mono,
  Noto Serif, Noto Sans Symbols 2, Noto Sans SC avec nom réservé « Source »).
- **Provenance épinglée** : `UPSTREAM.md` de chaque app donne dépôt
  storytold et révision importée le 2026-12-21 (FilmCraft `c4e987c…`,
  EffectCraft `fac86c5…`, SoundCraft `5335078…`), choix Apache-2.0 pour la
  partie reprise (Film/Effect), retrait de `docs/brand/`, aucun push amont.
- **Marques** : `NOTICE` racine et `LICENSES/README.md` disent que les noms/
  logos ArtCraft sont des marques, retirés de l'interface et du produit,
  attribution factuelle seulement, sans approbation implicite — conforme à
  Apache §6.

## 2. Manques et incohérences (par gravité)

### A. Frontière ajouts YourCut / code Craft : le point faible principal

1. `LICENSE` dit « Portions **derived from** the Crafting Apps… remain under
   MIT or Apache », et `LICENSES/README.md` couche 1 dit « Code de
   FilmCraft… **modifié ou non**. Double licence MIT OU Apache-2.0 ».
   Lus littéralement, les modifications YourCut apportées *dans* les
   fichiers Craft (restyle bleu royal, renommages, identité, correctifs)
   seraient elles-mêmes MIT/Apache — donc extractibles et vendables par
   d'autres. Or l'intention (couche 2, `UPSTREAM.md` Effect/Sound : « la
   licence sans vente ne couvre que le code et les ajouts de Nlox ») est
   l'inverse. Apache §4 autorise des conditions différentes pour ses
   modifications : il faut le dire sans ambiguïté, p. ex. « the original
   Craft portions remain MIT OR Apache-2.0; modifications and additions by
   Nlox/Quantum are YourCut Code under this license », et corriger
   « modifié ou non » dans `LICENSES/README.md`.
2. Aucune délimitation fichier par fichier : les règles de fork de
   `LICENSES/README.md` (en-tête YourCut seulement sur fichiers nouveaux ou
   substantiellement réécrits, attribution Craft conservée, modifications
   marquées dans `docs/MODIFICATIONS-CRAFT.md`) sont la bonne méthode, mais
   leur application réelle dans `craft/**` n'a pas été vérifiée ici
   (hors périmètre de lecture). Sans en-têtes/marquage effectifs, un tiers
   de bonne foi ne peut pas distinguer ce qui est Apache vendable de ce qui
   est YourCut non vendable — et un tiers de mauvaise foi plaidera
   l'ambiguïté. Apache §4(b) exige en outre que les fichiers modifiés
   portent un avis visible de modification ; une liste centrale
   (`docs/MODIFICATIONS-CRAFT.md`, citée par `NOTICE` racine) seule est
   discutable au regard du texte (« modified files to carry prominent
   notices »).
3. Incohérences d'attribution des assets déjà visibles, qui brouillent
   cette frontière : icônes Y Nova Cut déclarées licence YourCut dans
   Film/Effect, mais `filmcraft-nightly-1024.png` encore « Brandon Thomas,
   MIT OR Apache », `packaging/macos/dmg/background.tiff` (rendu du SVG
   YourCut) étiqueté MIT/Apache — risque de « fuite » du logo sous Apache ;
   côté Effect, fond DMG encore « dérivé de l'icône EffectCraft, MIT/Apache »
   et icônes nightly encore EffectCraft contributors ; côté Sound,
   `ATTRIBUTION.md` liste toujours l'icône nightingale et les assets
   d'origine en MIT/Apache, sans aucune ligne YourCut. À harmoniser asset
   par asset.

### B. craft-libs et dépendances : notices incomplètes

4. Le carve-out de `LICENSE` inclut **craft-libs**, mais il n'y a ni
   `craft/craft-libs/` ni `LICENSES/craft/craft-libs-NOTICE.txt` :
   `LICENSES/README.md` l'admet (« reste à ajouter… aujourd'hui seulement
   en dépendance épinglée »). Idem pour les forks storytold d'egui et de
   CPAL et l'ensemble des dépendances Rust : les `NOTICE` Craft n'en
   couvrent qu'une partie. `THIRD-PARTY.md` existe à la racine mais
   `LICENSES/README.md` dit encore qu'il « reste à générer par cargo about
   avant la première release » — texte périmé ou fichier non régénéré,
   à trancher. Tant que craft-libs (qui contient notamment les icônes
   ISC/MIT/Apache et `craft-image-codecs`) n'a pas sa notice, l'ensemble
   n'est pas complet pour une distribution binaire.
5. Polices optionnelles `craft-fonts` (BIZ UDPGothic, Shippori Mincho,
   Noto Sans CJK/Arabic/Thai/Devanagari/Georgian, OFL) : citées dans les
   `ATTRIBUTION.md`/`NOTICE` Film, mais aucun texte OFL correspondant dans
   `LICENSES/`. Acceptable seulement si le build distribué ne les embarque
   pas ; si `CRAFT_FONTS_DIR` est utilisé pour une release, les
   `OFL-<famille>.txt` doivent partir dans le package.

### C. Notices périmées après les vagues de modification

6. `UPSTREAM.md` FilmCraft (« Patchs Quantum : aucun pour l'instant ») et
   EffectCraft (« Modifications YourCut : aucune à l'import ») ne reflètent
   plus l'état réel (icônes remplacées au minimum, d'après leurs propres
   `ATTRIBUTION.md`). SoundCraft est le plus vague : pas de date d'import,
   pas de choix Apache explicite, « marque `docs/brand` retirée **si
   présente** », pas d'engagement §4(b) aussi net que les deux autres.
7. Les trois `ATTRIBUTION.md` et les trois `NOTICE` amont listent toujours
   `docs/brand/artcraft-*` et renvoient à `docs/brand/LICENSE-brand.txt`,
   alors que `docs/brand/` a été retiré à l'import : références pendantes.
   Il ne faut pas réécrire les notices amont (Apache §4(c)/(d) : les
   conserver), mais ajouter un addendum YourCut daté disant que ces fichiers
   de marque ne sont pas distribués — Apache §4(d) autorise expressément
   des notices d'attribution additionnelles en addendum.
8. `NOTICE` racine dit « Apache License 2.0, **chosen** from MIT OR
   Apache-2.0 » quand `LICENSE` dit « **at your option** » : les deux se
   défendent (choix de conformité du projet vs option du réutilisateur sur
   l'original), mais la formulation devrait préciser que le choix Apache
   par YourCut ne retire pas l'option MIT sur le code Craft d'origine,
   pour éviter de paraître restreindre les droits amont.

### D. Distribution binaire (non vérifié, à prouver)

9. `NOTICE` racine ne reproduit pas le contenu des notices amont : il
   renvoie à `LICENSES/craft/*` et `craft/*/NOTICE`. Apache §4(d) exige une
   copie lisible des attributions du fichier NOTICE amont dans la
   distribution dérivée (fichier NOTICE, source/doc fournie, ou écran
   d'affichage). Si un installeur ne contient ni `craft/` ni `LICENSES/`
   ni écran « À propos » équivalent, la condition tombe. Même question pour
   les mentions IJG (documentation du binaire), OFL/UFL/Bitstream des
   polices embarquées et la mention YourCut obligatoire « inside the
   software » (README, NOTICE, About screen) du §2 de `LICENSE`.
   Le packaging n'était pas dans le périmètre lu : à vérifier sur les
   artefacts de release réels, pas sur le dépôt.
10. Divers : `LICENSE` est en anglais seul (cohérent avec l'usage, mais le
    public de Nlox est francophone — une traduction de courtoisie, marquée
    non contractuelle, aiderait) ; aucune mention des brevets côté YourCut
    (Apache §3 ne couvre que les contributeurs Craft) ; le §4 « rights end
    immediately » en cas de violation n'a pas de délai de régularisation
    (choix possible, mais à assumer en connaissance de cause).

## 3. Réponses aux trois questions

- **Notices complètes ?** Pour les trois apps Craft importées : oui, textes
  MIT/Apache intégraux, NOTICE et ATTRIBUTION amont conservés et copiés
  dans `LICENSES/`, provenance épinglée. Pour l'ensemble distribuable :
  non — craft-libs sans notice, dépendances Rust et polices craft-fonts
  conditionnelles, références `docs/brand/` pendantes, upstream périmés.
- **Code Craft reste Apache vendable par autres ?** Oui, et c'est
  inévitable autant qu'assumé par écrit : MIT ou Apache-2.0 au choix, vente
  incluse, pour le code d'origine. Le carve-out le dit correctement et
  n'essaie pas de le restreindre.
- **Ajouts YourCut protégés ?** Le principe est posé (licence permanente
  sans vente, mention obligatoire dans le logiciel, marques YourCut/
  Quantum réservées, interdiction étendue à tout produit contenant le code
  YourCut). La protection réelle dépend de la délimitation : tant que
  « portions derived from » / « modifié ou non » peuvent se lire comme
  couvrant les modifications YourCut dans les fichiers Craft, et tant que
  les en-têtes/marquages par fichier ne sont pas prouvés, un extracteur
  peut contester la frontière. C'est le correctif n°1.

## 4. Correctifs recommandés (hors zone de cet agent, aucun commit)

1. Reformuler le carve-out (`LICENSE` + `LICENSES/README.md` couche 1) :
   original Craft = MIT OR Apache-2.0 ; modifications/ajouts Nlox = code
   YourCut, y compris dans les fichiers Craft modifiés.
2. Prouver/appliquer le marquage §4(b) par fichier modifié et les en-têtes
   YourCut selon les règles de fork déjà écrites ; tenir
   `docs/MODIFICATIONS-CRAFT.md` à jour.
3. Ajouter la notice craft-libs (+ egui/CPAL forks) et régénérer
   `THIRD-PARTY.md` ; corriger le « reste à faire » de `LICENSES/README.md`.
4. Addendum daté dans `NOTICE` racine : `docs/brand/` non distribué, choix
   Apache sans retrait de l'option MIT sur l'original.
5. Mettre à jour les trois `UPSTREAM.md` (patchs réels, SoundCraft aligné
   sur Film/Effect) et harmoniser les lignes d'attribution des icônes/DMG.
6. Vérifier sur les installeurs réels la présence de `LICENSE`, `NOTICE`,
   `LICENSES/`, mentions IJG/OFL et écran À propos ; inclure les OFL
   craft-fonts si le build les embarque.
7. Relecture juriste avant distribution publique (déjà prévue).
