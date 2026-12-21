# Audit i18n FR restant — interface et produit YourCut AI

Mesure du **2026-12-21 à 16:55 CET** (Europe/Brussels), en lecture seule :
aucune traduction appliquée, aucun code modifié, aucun test/build lancé,
aucun commit/push/MCP. Seul fichier écrit : ce rapport.

État mesuré : HEAD `1709a719e73b` (2026-12-21 13:18 UTC) **plus l'arbre de
travail non commité** (266 fichiers modifiés par les agents parallèles au
moment de la mesure, dont +752 lignes non commitées dans les catalogues FR
Montage/Effets/Audio). Les compteurs décrivent donc l'instantané lu, pas un
état commité ni garanti à la minute suivante. Comparaison faite avec
`docs/i18n-parite.md` (mesure du même jour à 02:44 CET, Effets + Audio
seulement) : le FR a fortement progressé entre les deux mesures.

## Résumé par surface

| Surface | FR présent | Univers mesuré | Manquant | Couverture | Depuis 02:44 |
|---|---:|---:|---:|---:|---|
| Montage — littéraux `tl!`/`tlf!` | 1 728 | 1 728 uniques | **0** | 100 % de cet univers | non mesuré |
| Montage — catalogue `fr.tsv` vs union des 17 autres | 4 440 lignes | 3 791 sources autres | **9** sources | FR = plus gros catalogue (+658 sources propres au FR) | non mesuré |
| Effets — menus | 651 | 651 clés d'arbre | **0** | 100 % | 26 → 0 |
| Effets — panneaux/dialogues | 1 352 | 1 370 | **18** | 98,69 % | 130 → 18 |
| Effets — noms / catégories d'effets | 308 / 21 | 308 / 21 | **0** | 100 % | inchangé |
| Effets — noms de paramètres (hors catalogue) | 52 | 1 511 uniques | **1 459** | 3,4 % | 1 176 → 1 459 (univers élargi, voir §3) |
| Effets — options `popup(&[…])` (extraction partielle) | 47 | 512 uniques | **465** | 9,2 % | 370 → 465 (idem) |
| Audio — chaînes source scannées | 706 | 809 uniques | **103** | 87,27 % | 373 → 103 |
| Audio — catalogue FR vs union des 4 catalogues | 1 688 | 2 365 | **677** | 71,37 % (proxy haut) | 764 → 677 |
| Audio — libellés de menus | 485 | 510 uniques | **25**, tous numériques | 95,1 % (100 % des vrais libellés) | `Beat Detective` désormais en ligne (identique à l'EN) |
| Audio — gabarits d'erreurs moteur | 0 | 255 (union pt-BR/es) | **255** | 0 % | inchangé |
| Chaînes codées en dur hors i18n (heuristique egui) | — | Montage 3, Effets 3, Audio 38 occurrences | **44** | — | non mesuré |
| PWA `yourcut/web` | FR natif (`lang="fr"`) | — | pas de bascule EN | FR 100 % apparent, EN absent | — |
| Coquilles web des 3 Craft | titres FR | 3 `index.html` en `lang="en"` | chargement/crash EN | partiel | — |
| Packaging (desktop/metainfo/MSI/plist) | FR de base | — | aucune variante EN | FR oui, EN non | — |
| Docs produit | README FR, `docs/` 100/102 FR (heuristique) | — | README Audio + docs Montage EN, LICENSE EN | mixte | — |

Lecture rapide :

- **Le FR d'interface « catalogue » est presque bouclé** côté Montage et
  Effets, et l'Audio a rattrapé l'essentiel du retard visible (scan source
  51,56 % → 87,27 %). Le build par défaut ne livre que FR+EN dans les trois
  modules, et la langue par défaut suit le système (`system` → FR sur un
  système FR, y compris `fr-BE` côté Audio) : un utilisateur francophone
  démarre bien en français, sans réglage.
- **Le reste visible se concentre en quatre endroits** : (1) les noms de
  paramètres et options d'effets Effets, hors catalogue et en partie dessinés
  sans passer par le traducteur ; (2) les 255 gabarits d'erreurs moteur
  Audio, toujours à 0 ; (3) les 103 chaînes source Audio restantes, surtout
  messages d'erreur/aide de fenêtres et préférences ; (4) les chaînes codées
  en dur, surtout le dialogue d'import AAF Audio (26 occurrences).
- **Le produit autour de l'interface est FR d'abord, parfois FR seulement**
  (PWA, packaging) : le manque symétrique est l'anglais (variantes EN des
  métadonnées d'installation/store, bascule de la PWA), plus quelques
  coquilles web restées `lang="en"` avec textes de chargement/crash en
  anglais.

## 1. Méthode (reproductible, lecture seule)

Scripts Python jetables hors dépôt (analyse statique des littéraux, aucun
code du dépôt exécuté) :

- **Montage** : parsing de `craft/filmcraft/crates/ui-egui/src/i18n/*.tsv`
  (contexte/source/traduction), extraction des littéraux `tl!`/`tlf!` des
  187 fichiers `.rs` de `crates/ui-egui/src` (hors `tests.rs`, coupure au
  module de tests comme le scan du dépôt `i18n/tests.rs::sources`), recoupement
  avec les sources de `fr.tsv`. Le rapport du dépôt
  (`cargo xtask i18n-report`, menus + `tl!` + noms dynamiques) n'a **pas** été
  lancé : lecture seule demandée.
- **Effets** : réplique des définitions du dépôt déjà utilisées à 02:44
  (`missing_menu_entries` sur l'arbre `TREE`, union catalogues panneaux +
  littéraux `tr`/`tr_args` des 83 fichiers `CONVERTED`, catalogues
  noms/catégories), plus extraction `p("id", "Nom", …)` (paramètres) et
  `popup(&[…])` (options) dans `crates/effects/src`.
- **Audio** : paires `"EN" => "FR"` de `locales/*/mod.rs` (partie principale
  et `error_templates!` séparées), réplique du scan
  `localization::text`/`localized_format!` et des libellés de
  `engine/catalog/menus.txt`, comme à 02:44.
- **Codé en dur** : heuristique `.label("…")`, `.button("…")`, `.heading`,
  `.on_hover_text`, `RichText::new("…")` avec littéral anglais direct dans
  les `crates/ui-egui/src` des trois modules (hors fichiers de test).
- **Produit** : lecture directe des `index.html`, du packaging
  (`.desktop`, metainfo, `.wxs`, `Info.plist.in`, nfpm), heuristique de
  langue par mots-outils sur README/docs, comptage d'accents sur
  `yourcut/**/*.py` (proxy grossier, voir limites).

Limites générales : statique uniquement, aucun rendu réel ; « visible » =
la chaîne retombe sur l'anglais source au lookup, pas une capture. Une
traduction identique à l'EN n'est pas forcément un oubli (marques, cognats,
formats) : comptée à part, tri manuel requis. Les dénominateurs Audio
(union des catalogues, scan source, menus) se recouvrent et ne s'additionnent
pas.

## 2. Montage (FilmCraft) — catalogue FR en tête, 9 sources à recoupement

- `fr.tsv` : **4 440 lignes**, 0 doublon (contexte, source), 0 vide,
  0 malformée, **0 écart de placeholders** `{…}`. C'est le plus gros des
  18 catalogues (les autres : 3 596 à 3 809 lignes, uk 458). Le FR possède
  **658 sources qu'aucun autre catalogue n'a** (menus, noms dynamiques,
  écrans récents traduits FR d'abord).
- Littéraux `tl!`/`tlf!` : 2 336 occurrences, **1 728 uniques, 0 sans ligne
  FR** (100 % de cet univers). Ce n'est pas 100 % de l'interface : les
  libellés de menus construits et les noms de registres traduits via
  `I18N.t(lang(), nom)` ne sont pas des littéraux et ne sont couverts que
  par le recoupement ci-dessous et par le rapport du dépôt non lancé.
- **9 sources présentes dans d'autres catalogues mais absentes du FR** :
  `1/2`, `Add Track`, `Delete Track`, `Duration (frames):`,
  `FilmCraft Updates`, `Select items to clear`, `Temporal Interpolation`,
  et 2 messages d'erreur de sortie audio (`Audio output failed: …`,
  `Audio output is not responding: …`). À vérifier au rendu : certaines
  peuvent être des clés périmées (renommage YourCut) plutôt que des écrans
  vivants ; les 2 erreurs audio, si vivantes, sont les plus visibles.
- Identiques à l'EN : **254 lignes (5,7 %)** — l'échantillon lu est
  légitime pour l'essentiel (formats/codecs `Apple ProRes 422 HQ`, marques,
  cognats `Timeline`, `Volume`, `Saturation`, unités). Suspects à trier à la
  main : `minute(s)`, `horizontal`/`vertical` (minuscules), `Services`,
  `Commits`, `Capture`, `Transitions`, `Clips`, `Destinations`.
- Codé en dur hors `tl!` : **3 occurrences** (`Use the hardware encoder when
  available`, `Show/Hide Effects and Sends`, `Audio Track Mixer menu` —
  infobulles/labels d'accessibilité des panneaux mixeur et export).
- Défaut de langue : préférence `general.interfaceLanguage = "system"` par
  défaut, résolution système → FR si le système est FR, repli EN sinon ;
  build par défaut FR+EN seulement (test du dépôt
  `default_build_offers_french_and_english_only`, lu non exécuté). Les
  labels d'automatisation suivent le texte affiché, donc la langue
  d'interface ; CLI et MCP restent en anglais **par conception documentée**
  dans `i18n.rs` (décision produit à assumer, pas un oubli).

## 3. Effets (EffectCraft) — catalogues quasi bouclés, paramètres hors catalogue

- **Menus : 651/651, 0 manquante** (les autres langues restent à 26
  manquantes). Les 10 clés de rebranding et les 16 entrées nouvelles de
  02:44 sont résolues, 0 ligne périmée, et `ASSIGN_SHORTCUT` a maintenant
  sa ligne FR (« Attribuer un raccourci à l'espace de travail « {name} » »).
  Identiques à l'EN : 44 (cognats/marques pour l'essentiel).
- **Panneaux/dialogues : 1 352 lignes FR, univers 1 370, 18 manquantes
  (98,69 %)**, FR toujours en tête des catalogues (sv 1 210 ensuite).
  Les 18 restantes : `Selector: Range/Wiggly/Expression`, `Animate:`,
  `Animate text`, `Add property or selector`, `All`, `Available`, `Missing`,
  `Clear search`, `GPU Frames Rendered at Once`,
  `No effects to show with these filters`, `Preset applied`,
  `Recently Used cleared`, `Recently Used is already empty`, et 3 messages
  de connexion Quantum/agent (`Quantum connection settings saved.`, etc.).
  Non compté, comme à 02:44 : `library_sources()` (noms Dolby Vision,
  crate externe) — le manquant réel est donc ≥ 18.
- **Noms d'effets 308/308, catégories 21/21** (11 noms identiques à l'EN,
  marques documentées).
- **Paramètres d'effets : le gros reste visible.** 2 410 occurrences du
  constructeur `p("id", "Nom", …)` dans 52 fichiers, **1 511 noms uniques,
  52 seulement avec une ligne FR, 1 459 sans**. L'univers mesuré a grossi
  depuis 02:44 (1 225 uniques alors) — registres d'effets ajoutés et/ou
  extraction plus large ; dans les deux cas c'est un plancher pour ce
  constructeur, pas un total du registre. Plus fréquents sans ligne FR :
  `Opacity` ×25, `Center` ×24, `Random Seed` ×24, `Direction` ×22,
  `Blend With Original` ×17, `Amount`/`Softness`/`Feather`/`Contrast` ×15.
  Aggravant inchangé : la Timeline traduit via `tr(&prop.name)` mais
  Effect Controls dessine `&prop.name` en direct
  (`panels/effect_controls/rows.rs`, 26 occurrences de `&prop.name`,
  0 `tr(&prop.name)`) : là, même les 52 noms traduits restent en anglais.
  C'est un chantier code + catalogue, pas de la traduction seule.
- **Options de listes `popup(&[…])`** : 770 occurrences, 512 uniques,
  **465 sans ligne FR** (dont une part de valeurs numériques/formats
  `10%`, `105mm Prime`, `ARGB`… qui n'ont pas à être traduites ; le tri
  reste à faire, extraction partielle d'un seul constructeur).
- Codé en dur : **3 occurrences**, toutes dans le dialogue de rendu de
  script (`Rendering script`, phrase d'explication, `Stop Render`,
  `app/frame.rs`) — écran modal bien visible quand il survient.
- Typographie : le catalogue panneaux FR est le plus soigné des trois
  (205 deux-points précédés d'une espace insécable `\u{a0}:`).

## 4. Audio (SoundCraft) — rattrapage net, erreurs moteur toujours à 0

- Catalogue FR : **1 688 paires** (1 378 à 02:44, +310 nettes dans la
  journée, dont +500 lignes non commitées dans l'arbre lu). Union des
  4 catalogues : 2 365 clés, **677 absentes du FR (71,37 %)** — proxy haut :
  l'union contient des clés périmées et des libellés passés en variable
  (commandes, préférences) que le scan source ne voit pas ; 618 des 677
  contiennent un vrai mot anglais, le reste est formats/numériques.
- **Scan source : 933 occurrences, 809 uniques, 103 manquantes (87,27 %)**
  contre 373 à 02:44. Répartition par fichier : `panels/windows.rs` 20,
  `preferences.rs` 9, `dialogs.rs` 7, `app/audio.rs` 5, puis playback,
  ops_windows, sends, slots, midi_editor, plugin_browser (4 chacun).
  Nature : surtout des **phrases d'aide et messages d'erreur** (périphérique
  audio à reconnecter ×3 variantes, disque trop lent, erreur interne,
  récupération de session, MIDI interrompu, bounce LUFS), pas des libellés
  de boutons — l'interface de base est en FR, l'anglais surgit dans les
  situations dégradées, là où l'utilisateur a le plus besoin de comprendre.
  Quelques formats sans mot (`{seconds:.2} s`, `0 dB`, `−∞`, `·`) gonflent
  légèrement le compte.
- **Menus : 510 libellés uniques, 25 manquants tous numériques** (formats
  de canaux `5.1`, `7.1.4`…) ; `Beat Detective`, seul vrai libellé manquant
  à 02:44, a maintenant une ligne FR… identique à l'anglais (choix ou
  oubli, à trancher).
- **Erreurs moteur : `error_templates! {}` toujours vide, 0/255.** Toute
  erreur moteur affichée via `error_text` reste en anglais en interface FR,
  là où pt-BR (255) et es (254) les traduisent. C'est, avec les paramètres
  Effets, le plus gros trou FR restant en volume et en criticité.
- Identiques à l'EN : **171 lignes (10,1 %)**. Part légitime (marques,
  formats : `CLAP`, `VST3`, `Ableton Link`, `Melodyne`…) et part à trier :
  `Bounce`, `Channel Strip`, `Clips`, `Commits`, `Master Fader`,
  `Playlists`, `Room Reverb`, `Pitch Shift Legacy`, `Time Stretch`,
  `Piano roll`, `Loudness`, `write`, `off`, `read`, `touch`, `master`,
  `clip` — plusieurs sont des termes métier que les studios FR gardent en
  anglais, mais le choix doit être explicite, pas subi.
- Codé en dur : **38 occurrences uniques**, dont **26 dans le dialogue
  d'import AAF** (`aaf_import.rs` : titres, explications, boutons `Cancel`,
  `Clear`, `All`… dessinés sans passer par `text()`), 7 dans
  `panels/windows.rs`, 2 toolbar, 1 dialogs, 1 shortcuts, 1 theme. Le
  dialogue AAF est donc quasi entièrement en anglais en interface FR, en
  plus des 3 phrases AAF du scan source.
- Garde-fous : les tests de catalogue incluent maintenant le FR
  (unicité/placeholders, `CATALOGS` = pt-BR/fr/es), mais les deux rapports
  « chaînes sans traduction » **excluent toujours le FR** (menus :
  zh-Hans/pt-BR/es ; scan source : pt-BR/zh-Hans) alors que le build livré
  est FR+EN : le retard FR ne remonte dans aucun rapport du dépôt.
- Formats : virgule décimale FR gérée (`localize_decimal` : FR/pt-BR/es →
  virgule) ; dates/heures d'interface non vérifiées au rendu.

## 5. Produit autour de l'interface

- **PWA `yourcut/web`** : FR natif de bout en bout (`lang="fr"`, titres,
  manifest FR, projets démo et catalogue de templates avec champs
  `note_fr`/`name_fr`), **aucune bascule de langue** : le manque est l'EN,
  pas le FR. Aucun mécanisme i18n à y brancher en l'état (chaînes en dur
  dans `index.html`/`app.js`).
- **Coquilles web Craft** : titres FR (`YourCut Effets`, `YourCut Montage`,
  `YourCut Audio`) mais `<html lang="en">` sur les trois, textes de
  chargement en anglais (`Loading YourCut Effets…`) et, côté Montage,
  écran de crash entièrement en anglais (« YourCut Montage stopped
  working… Reload ») — premier et dernier écran vus par l'utilisateur web.
- **Packaging** : FR de base partout (`.desktop` `GenericName=Montage
  vidéo IA`, metainfo FR, MSI `Language="1036"` fr-FR avec descriptions FR,
  `Info.plist` région `fr` + localisations déclarées fr/en), mais **aucune
  variante EN** : pas de `Name[en]`/`Comment[en]`, pas de `xml:lang` dans
  le metainfo, pas de dossier `.lproj` trouvé malgré la déclaration plist,
  installateur Windows FR seulement. Un utilisateur EN verra du FR dans
  l'installeur et les stores ; un utilisateur FR est servi.
- **Docs** : README racine FR, `docs/` 100/102 fichiers classés FR par
  heuristique mots-outils, README Effets FR (court). Restent en anglais :
  README Audio (héritage upstream, ~5 000 mots), docs Montage
  (`ATTRIBUTION.md`, `CONTRIBUTING.md`, README ui-egui), `LICENSE` et
  `NOTICE` (EN ; la mention d'attribution imposée est en anglais dans le
  logiciel — cohérent avec la licence, à assumer). Pas de documentation
  utilisateur FR séparée repérée : l'aide intégrée passe par les panneaux
  Learn/About, couverts par les catalogues ci-dessus (contenu Learn Effets
  dans le moteur, `engine/src/home/learn.rs`, non énuméré ici).
- **`yourcut/` Python** : cœur, MCP, connexion et export rédigés en FR
  (accents nombreux, messages utilisateur FR) ; moteurs `engines/`
  (ffmpeg, mlt, scenes, voice, blender) sans accents, chaînes EN — surfaces
  surtout internes/agent, mais leurs erreurs peuvent remonter à
  l'utilisateur. CLI des trois Craft et MCP : anglais par conception
  documentée côté Montage ; pas de décision équivalente lue pour les autres.

## 6. Classement des manques restants

### P0 — anglais visible dans le parcours FR normal ou dégradé

1. **Effets, paramètres et options** : 1 459 noms de paramètres sans ligne
   FR + dessin sans traducteur dans Effect Controls + 465 options popup
   sans ligne (tri numérique à faire). Plus gros volume visible restant.
2. **Audio, erreurs moteur** : 0/255 gabarits FR.
3. **Audio, 103 chaînes source** : aide/erreurs de fenêtres, préférences,
   playback/enregistrement, récupération — l'anglais des moments critiques.
4. **Audio, dialogue d'import AAF** : 26 chaînes codées en dur + 3 du scan.
5. **Montage, 2 erreurs de sortie audio** sans ligne FR (si écrans vivants,
   à confirmer au rendu) + 3 infobulles codées en dur.

### P1 — cohérence et surfaces d'entrée

6. Effets panneaux : 18 chaînes (dont 3 messages connexion Quantum).
7. Coquilles web : `lang="fr"`, chargement et crash FR sur les 3 modules.
8. Tri des identiques à l'EN : Audio 171, Montage 254, Effets menus 44 /
   panneaux 38 — décider terme par terme (métier gardé vs oubli).
9. Audio union 677 : trier clés périmées vs libellés en variable réels
   (préférences/commandes) pour connaître le vrai reste ; ajouter le FR
   aux deux rapports du dépôt pour que le retard remonte tout seul.
10. Packaging EN : variantes `[en]` desktop/metainfo, `.lproj` ou retrait
    de la déclaration, MSI EN ou multilingue — si le produit vise l'EN.

### P2 — finition

11. Typographie FR : Montage et Audio utilisent l'espace ordinaire avant
    « : » (307 et 124 occurrences fichier entier, clés EN incluses) là où
    Effets utilise l'insécable ; guillemets « » présents mais inégaux.
12. Docs EN restantes (README Audio, docs Montage, résumé FR de licence),
    bascule EN de la PWA, décision CLI/MCP pour Effets/Audio, pluriels et
    formats de date/heure à prouver au rendu (virgule décimale Audio déjà
    gérée en code).

## 7. Protocole de preuve GUI (à exécuter, non exécuté ici)

Objectif : prouver le FR sur la surface réelle, pas sur les catalogues.
Aucun point ci-dessous n'a été vérifié dans cet audit.

1. **Matrice de démarrage** : les 3 modules GUI (Montage/Effets/Audio) ×
   profils neufs × locales système `fr-BE`, `fr-FR`, `en-US` × premier
   lancement sans préférence sauvegardée. Preuve : capture de l'écran
   d'accueil + valeur de la préférence de langue lue dans le fichier de
   réglages. Attendu : FR sur système FR sans aucun clic, EN sur `en-US`,
   bascule manuelle FR↔EN persistée après redémarrage.
2. **Parcours par module, en FR** : menus déroulés un par un (capture par
   menu), accueil/home, réglages toutes pages, import, export, panneaux
   principaux, dialogues de confirmation, aide Learn/About, crédits.
   Chercher l'anglais résiduel avec la liste des manquants de ce rapport
   comme grille (18 Effets, 103 Audio, 9 Montage) : chaque chaîne de la
   liste doit être soit vue en FR, soit reproduite en EN et classée.
3. **Écrans dégradés forcés** : erreur moteur Audio déclenchée (commande
   invalide, périphérique absent), import AAF Audio, dialogue rendu de
   script Effets, erreur de sortie audio Montage, récupération après
   crash, média manquant/proxy, effet non installé. Ce sont les écrans des
   P0 : capture avant/après correction.
4. **Paramètres d'effets** : ouvrir 10 effets de catégories différentes,
   comparer Timeline vs Effect Controls (même paramètre, deux libellés),
   ouvrir les listes déroulantes d'options. Preuve du chantier P0-1.
5. **Formats FR** : nombres décimaux (virgule), durées, dates/heures
   d'enregistrement et de sauvegarde, pluriels 0/1/2 (« 1 clip »,
   « 2 clips »), tailles de fichier, pourcentages ; saisie au clavier
   AZERTY (raccourcis affichés vs touches réelles, `Ctrl`/`Cmd` selon OS).
6. **Mise en page** : libellés FR longs (souvent +20-30 % vs EN) aux
   tailles fenêtre minimale, 1280×720, plein écran ; thèmes clair/sombre ;
   aucune troncature de bouton, infobulles au survol lues en entier,
   accents é/è/ê/à/ç/ù/œ et « » rendus par la police embarquée (capture
   zoomée), espace insécable avant « : ; ! ? » sans retour à la ligne
   orphelin.
7. **Accessibilité** : arbre d'accessibilité (labels lecteur d'écran) en FR
   sur les écrans principaux, navigation clavier seule, focus visible ;
   vérifier que les 3 infobulles Montage codées en dur y apparaissent.
8. **Web** : coquilles des 3 modules (chargement, crash forcé, titre
   d'onglet, `lang` effectif), PWA `yourcut/web` sur téléphone/tablette/
   bureau (manifest, installation, hors-ligne).
9. **Installation** : installeur Windows, .deb/.rpm, DMG et fiche store
   (metainfo) sur OS FR puis EN ; nom, description et raccourcis affichés
   dans chaque langue.
10. **Preuves à archiver** : captures datées nommées
    `module-ecran-locale-taille.png`, journal des chaînes EN encore vues
    (texte exact + écran), versions/builds testés, et re-mesure des
    compteurs de ce rapport après correction (même méthode) pour fermer
    chaque P0/P1 par un chiffre, pas par une impression.

Critère de sortie proposé : 0 chaîne EN dans les parcours du point 2 hors
liste d'identiques assumés (P1-8), écrans du point 3 en FR, et rapports du
dépôt (i18n-report Montage, rapports Audio avec FR ajouté) au vert ou
listant uniquement des manquants classés.

## 8. Critic-loop — failles de cette mesure

- **Univers partiels** : Montage 100 % ne vaut que pour les littéraux
  `tl!`/`tlf!` ; menus construits, noms de registres et chaînes moteur
  affichées telles quelles échappent au scan. Effets paramètres/options :
  un constructeur chacun, plancher. Audio scan : libellés en variable
  invisibles, union 677 = plafond flou. Le vrai reste visible est entre
  ces bornes, seul le protocole GUI tranche.
- **Arbre sale et mouvant** : 266 fichiers modifiés, catalogues FR en cours
  d'écriture par d'autres agents ; les compteurs peuvent déjà avoir bougé,
  et rien ne garantit que l'arbre lu compile ou que ces lignes seront
  commitées telles quelles.
- **Heuristiques** : codé en dur (motifs egui seulement, `format!` et
  variables non vus), langue des docs (mots-outils), accents Python
  (commentaires et chaînes confondus). Ordres de grandeur, pas des preuves.
- **Qualité non relue** : présence, doublons, vides, placeholders et
  identité à l'EN mesurés ; justesse, ton et cohérence terminologique des
  traductions existantes non évalués. Un catalogue complet peut contenir
  de mauvaises traductions que ce rapport ne voit pas.
- **Non vérifié** : aucun rendu, aucun appareil, aucune session, aucun
  test du dépôt exécuté (rapports i18n du dépôt lus, pas lancés), contenu
  Learn Effets et noms Dolby Vision non énumérés, dates/pluriels non
  prouvés, installeurs non construits.

## 9. Compteurs bruts (2026-12-21 16:55 CET)

- Montage : `fr.tsv` 4 440 lignes (0 doublon/vide/malformée, 0 écart
  placeholder, 254 identiques EN) ; autres catalogues 3 596-3 809 lignes
  (uk 458) ; union autres 3 791 sources, 9 absentes du FR, 658 propres au
  FR ; `tl!`/`tlf!` 2 336 occ. / 1 728 uniques / 0 manquante ; codé en
  dur 3.
- Effets : menus FR 651 lignes, arbre 651 clés uniques (692 occ.),
  0 manquante, 0 périmée, 44 identiques ; panneaux FR 1 352, union
  catalogues 1 362, littéraux `tr` 819 occ. / 660 uniques, univers 1 370,
  18 manquantes, 38 identiques ; noms 308/308 (11 identiques), catégories
  21/21 ; paramètres 2 410 occ. / 1 511 uniques / 52 avec ligne FR ;
  options popup 770 occ. / 512 uniques / 47 avec ligne FR ; codé en dur 3.
- Audio : FR 1 688 paires (171 identiques), pt-BR 1 968, es 1 916,
  zh-Hans 1 448 ; union 2 365, 677 absentes du FR (618 avec mot anglais) ;
  scan 933 occ. / 809 uniques / 103 manquantes ; menus 1 374 occ. /
  510 uniques / 25 manquants numériques ; erreurs FR 0, pt-BR 255, es 254,
  union 255 ; codé en dur 38 (AAF 26).
- Produit : PWA FR sans bascule ; 3 coquilles web `lang="en"` ; packaging
  FR sans variante EN (MSI `Language=1036`) ; README racine FR, `docs/`
  100/102 FR (heuristique), README Audio et docs Montage EN, LICENSE EN.
