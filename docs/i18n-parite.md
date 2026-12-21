# Parité FR — Effets (EffectCraft) et Audio (SoundCraft)

Mesure du 2026-12-21 à 02:44 CET, en lecture seule, par script Python de lecture
(analyse des littéraux Rust, aucun code du dépôt exécuté, aucun `cargo test` lancé).
Aucun code modifié, aucun commit. Le dépôt bouge vite (autres agents) : ce sont les
chiffres de l'instantané lu, pas un état garanti à la minute suivante.

## Résumé

| Périmètre | FR présent | Univers mesuré | Manquant FR | Couverture |
|---|---:|---:|---:|---:|
| Effets — menus (clés `(commande, libellé EN)` de l'arbre) | 625 | 651 | **26** | 96,01 % |
| Effets — panneaux/dialogues (union catalogues + littéraux `tr`/`tr_args`) | 1 212 | 1 342 | **130** | 90,31 % |
| Effets — noms d'effets | 308 | 308 | **0** | 100 % |
| Effets — catégories d'effets | 21 | 21 | **0** | 100 % |
| Audio — catalogue FR vs union des 4 catalogues (fr/pt-BR/es/zh-Hans) | 1 378 | 2 142 | **764** | 64,33 % |
| Audio — chaînes source scannées (`localization::text`/`localized_format!`) | 397 | 770 uniques | **373** | 51,56 % |
| Audio — libellés de menus (`engine/catalog/menus.txt`, uniques) | 484 | 510 | **26** dont 25 numériques | 94,90 % |
| Audio — union visible scan + menus (uniques) | 833 | 1 232 | **399** | 67,61 % |
| Audio — gabarits d'erreurs moteur (`ERROR_TEMPLATES`) | 0 | 255 (union pt-BR/es) | **255** | 0 % |

Lecture rapide :

- **Effets** : le FR est au niveau des meilleures langues dans les catalogues
  (menus à égalité, panneaux en tête, noms d'effets complets). Le trou visible
  principal est **hors catalogue** : les noms de paramètres d'effets (voir §2.4).
- **Audio** : le FR est un ancien instantané, très en retard sur pt-BR/es.
  C'est là que l'anglais reste le plus visible, erreurs moteur comprises.
- Les dénominateurs audio ne se additionnent pas : ce sont trois vues
  (union des catalogues, scan source, menus) qui se recouvrent partiellement.

## 1. Méthode (reproductible)

Définitions reprises des rapports déjà présents dans le code, répliquées en lecture :

- **Effets menus** : `missing_menu_entries` de
  `craft/effectcraft/crates/ui-egui/src/i18n.rs` — lignes de `TREE`
  (`craft/effectcraft/crates/engine/src/menus.rs`), clé `(commande, libellé EN)`
  dédupliquée, cherchée dans le catalogue `FRENCH` du même fichier.
- **Effets panneaux** : `ui::missing` de `.../src/i18n/ui.rs` — union des clés EN
  de tous les catalogues panneaux, plus les littéraux `tr("…")`/`tr_args("…")`
  des 83 fichiers `CONVERTED`, dédupliqués, cherchés dans `FRENCH`.
  **Non compté** : `library_sources()` (noms Dolby Vision de la crate externe
  craft-media, hors zone de lecture) ; le manquant réel est donc **≥ 130**.
- **Effets noms/catégories** : lignes `FRENCH`/`FRENCH_CATEGORIES` de
  `.../src/i18n/effects.rs` contre l'union des 6 catalogues d'effets
  (zh-hans/zh-hant/ja/ka/sv/fr) ; catégories recoupées avec `CATEGORIES`
  (21 entrées) de `craft/effectcraft/crates/effects/src/lib.rs`.
- **Audio catalogue** : paires `"EN" => "FR"` de
  `craft/soundcraft/crates/ui-egui/locales/fr/mod.rs`, comparées à pt-BR, es et
  zh-Hans du même dossier ; gabarits d'erreurs comptés après `error_templates!`.
- **Audio scan source** : réplique de `scan_source_strings` de
  `craft/soundcraft/crates/ui-egui/src/localization.rs` (marqueurs
  `localization::text("` et `localized_format!("` dans `crates/ui-egui/src/**/*.rs`,
  hors `localization.rs`), appliquée au FR.
- **Audio menus** : réplique de `menu_labels_without_a_translation_are_reported`
  (libellés de `menus.txt` découpés sur ` > `), appliquée au FR.

Constat de garde : côté Audio, ces deux rapports du dépôt **n'incluent pas le FR**
(menus : zh-Hans/pt-BR/es ; scan source : pt-BR/zh-Hans), alors que le build
YourCut par défaut ne livre que FR+EN (`localization.rs`, commentaire
« YourCut phase 1 ships FR+EN »). Le retard FR n'est donc signalé par aucun test.
Côté Effets, `missing_translations_report` inclut bien `fr`.

Limites de la mesure :

- Statique uniquement : aucun rendu réel, aucun appareil, aucune session connectée
  vérifiés. « Visible » = la chaîne retombe sur l'anglais source au lookup
  (`tr`/`text` rendent la source quand la ligne manque), pas une capture d'écran.
- Le scan audio rate les libellés passés en variable (commandes moteur,
  préférences : `text(label)`, `text(title)`…) et les littéraux conditionnels :
  l'univers visible réel dépasse 1 232 clés, d'où l'union des catalogues (2 142)
  comme proxy haut — qui peut contenir des clés périmées.
- Une traduction **identique à l'EN** n'est pas forcément un oubli (marques,
  cognats FR/EN, termes techniques) : comptée à part, tri manuel requis.
- Le scan panneaux Effets inclut les littéraux éventuels de code de test des
  fichiers `CONVERTED`, comme le rapport du dépôt.

## 2. Effets (EffectCraft)

### 2.1 Menus — 26 manquantes, à égalité avec les autres langues

Lignes par catalogue : 635 pour ja/zh-hans/zh-hant/uk/es/pt-br/ru/**fr**/de/cs/sv,
634 ka, 633 pl. Arbre : 651 clés uniques. Manquant vs arbre : **26 pour le FR**,
26 aussi pour ja/zh-hans/zh-hant/uk/es/pt-br/ru/de/cs/sv (27 ka, 28 pl).
Doublons FR : 0. Traductions vides : 0. Identiques à l'EN : 43 (surtout cognats
et marques : `Composition`, `Audio`, `Animation`, `Position...`, `Lottie...`).

Les 26 manquantes se décomposent en deux groupes :

- **10 paires de rebranding** : le catalogue FR garde 10 clés périmées
  (`EffectCraft`, `About EffectCraft...`, `Hide EffectCraft`, `Quit EffectCraft`,
  `EffectCraft Project...`, `EffectCraft Help...`, `Join the ArtCraft Discord...`,
  `ArtCraft Website`, `EffectCraft Home Page`, `EffectCraft on GitHub`) pendant que
  l'arbre affiche les nouveaux libellés sans ligne FR : `YourCut AI — Effets`,
  `About YourCut AI — Effets...`, `Hide YourCut Effets`, `Quit YourCut Effets`,
  `YourCut Effets Project...`, `YourCut Effets Help...`, `YourCut Community...`,
  `YourCut AI by Quantum`, `YourCut Effets`, `YourCut on GitHub`.
  Même défaut dans toutes les langues (635 lignes partout) : à corriger par
  renommage des clés, pas par traduction nouvelle.
- **16 entrées nouvelles** sans ligne dans aucun catalogue :
  `Timeline Interchange File...` (`file.importTimeline`),
  `Quick Set Anchor` + ses 9 positions (`Top Left`, `Top`, `Top Right`, `Left`,
  `Center`, `Right`, `Bottom Left`, `Bottom`, `Bottom Right`),
  `Reset Camera Pose at Current Time`, `Un-precompose`,
  `Install Effect Plug-in...`, `Install Effect Plug-in Bundle (Folder)...`,
  `Plug-in Library...`.

Cas dynamiques : Annuler/Rétablir FR présent, « Afficher dans l'Explorateur /
le gestionnaire de fichiers » FR présent, mais `ASSIGN_SHORTCUT` n'a **pas de
ligne fr** (ni de/ru) : les 2 libellés dynamiques
`Assign Shortcut to “{name}” Workspace` / `… 3D View` restent en anglais.

### 2.2 Panneaux et dialogues — 130 manquantes, FR en tête

Lignes par catalogue : **fr 1 212**, sv 1 210, ja 1 105, zh-hans 1 087,
zh-hant 1 042, pt-br 723, pl 719, ka 712 (+195 panneaux ka), uk 542, cs 536,
es 531. (de et ru ont un catalogue menus mais pas de catalogue panneaux.)
Union des clés catalogues : 1 228. Littéraux `tr`/`tr_args` des 83 fichiers
`CONVERTED` : 821 occurrences, 653 uniques. Univers : 1 342.
Manquant FR : **130** (sv 132, ja 237, zh-hans 255, zh-hant 300, les autres
619 à 811). Doublons : 0. Vides : 0. Écarts de placeholders `{}` : 0.
Identiques à l'EN : 36 (cognats/marques pour l'essentiel : `Composition`,
`Audio`, `Mode`, `Type`, `Zoom`, `Options`…).

Détail des 130 :

- **16 existent dans un autre catalogue** mais pas en FR :
  `Active Camera ({})`, `Selector: Range`, `Selector: Wiggly`,
  `Selector: Expression`, `Property: {}`, `Variable Font Axes: {}`,
  `GPU Frames Rendered at Once`, `Animate:`, `Add property or selector`,
  `Animate text`, `All`, `Available`, `Missing`, `Filter by footage status`,
  `Check for Updates`, `Update check is not supported in the web browser.`
  (dont 10 sans littéral `tr` dans les fichiers convertis : texte venu de
  données moteur, ex. les `Selector: …`).
- **114 ne sont que des littéraux** récents sans ligne dans aucun catalogue,
  concentrés dans les écrans nouveaux : réglages/plug-ins
  (`Search plug-ins and effects`, `Fetch Catalog`, `Install`, `Update`,
  `Refresh`, `No plug-ins match the search.`…), accueil/en-tête
  (`Welcome to YourCut Effets`, `Tools`, `Workspaces`…), import
  (`Import Folder`, `Sequence`, `No preview`…), purge des caches
  (11 phrases de confirmation), désimbrication précomp, infos couleur
  (`Red: {}`, `Green: {}`…), effet non installé
  (`Effect not installed` ×4 occurrences, `{} (effect not installed)` ×2).
- 125 des 130 contiennent un vrai mot anglais (≥ 3 lettres hors placeholders) ;
  5 sont des formats (`{}, {}`, `X: {}`, `Y: {}`, `By {}`, `↑ Up`).

### 2.3 Noms et catégories d'effets — complets

308 lignes FR pour 308 ids dans l'union des 6 catalogues (chaque catalogue :
308) ; recoupement : 308 ids `ec.…` réels dans `crates/effects/src` (261 via le
constructeur `spec(`, le reste via d'autres constructeurs), tous couverts.
Catégories : 21/21. Doublons d'id : 0.
Identiques à l'EN, voulus d'après l'en-tête du fichier (marques) :
`Cryptomatte`, `EXtractoR`, `IDentifier`, `Minimax`, `Colorama`, `Tritone`,
`Vibrance`, `Vegas`, `Unmult`, plus `Ellipse` et `Timecode` (cognats) ;
catégories identiques : `Audio`, `Perspective`, `Simulation`, `Transition`.

### 2.4 Hors catalogue : noms de paramètres et options — le gros reste visible

Constat en lecture seule, hors des trois catalogues ci-dessus :

- Les définitions d'effets portent **1 225 noms de paramètres uniques**
  (1 869 occurrences du constructeur `p("id", "Nom", …)` dans
  `craft/effectcraft/crates/effects/src/*.rs`). Seuls **49** ont une ligne dans
  le catalogue panneaux FR ; **1 176 n'en ont aucune**.
- La Timeline traduit le nom via `tr(&prop.name)`
  (`panels/timeline.rs:4746`) : ces 1 176 noms s'y affichent donc en anglais
  (`Center` ×23 occurrences, `Opacity` ×19, `Direction` ×17,
  `Random Seed` ×17, `Blend With Original` ×16, `Feather` ×15, `Amount` ×14…).
- Effect Controls dessine le nom **sans passer par le catalogue**
  (`&prop.name` direct, `panels/effect_controls/rows.rs:231` et `:424`,
  groupes `:830`) : là, même les 49 noms traduits restent en anglais.
- Options de listes déroulantes des effets (`popup(&[…])` seulement, extraction
  partielle) : 410 uniques, 40 avec ligne FR, **370 sans**.

C'est, en volume visible, très supérieur aux 156 manquantes des catalogues
(26 menus + 130 panneaux + 0 effets). À confirmer au rendu réel avant chantier :
la mesure est statique et l'extraction des paramètres ne couvre qu'un
constructeur.

## 3. Audio (SoundCraft)

### 3.1 Catalogue FR — ancien instantané, 764 clés derrière l'union

| Catalogue | Lignes (uniques) | Gabarits d'erreurs | Identiques à l'EN |
|---|---:|---:|---:|
| **fr** | **1 378** | **0** | 157 |
| pt-BR | 2 026 | 255 | 165 |
| es | 1 969 | 254 | 229 |
| zh-Hans | 1 448 | 0 (choix documenté) | 77 |

Union des clés principales : 2 142. Manquant FR : **764** (695 avec un vrai mot
anglais, 69 formats/numériques/symboles). Le FR est un sous-ensemble de es
(1 378/1 378 clés communes) et quasi de pt-BR (1 377/1 378) ; aucune clé FR
n'existe qu'en FR. Parmi les 764 manquantes : 591 existent en pt-BR **et** es,
115 seulement en zh-Hans, 6 seulement en pt-BR, 137 dans les trois autres.
Doublons : 0. Vides : 0. Écarts de placeholders : 0.

Identiques à l'EN : 157, dont une part légitime (marques, formats, sigles :
`CLAP`, `VST3`, `MIDI`, `EQ 7-Band`, `Ableton Link`…) et une part à trier
(`Bounce`, `Channel Strip`, `Clips`, `Commits`, `Master Fader`, `Playlists`,
`Room Reverb`, `Pitch Shift Legacy`, `Time Stretch`, `write`, `off`…).

### 3.2 Chaînes source — la moitié seulement couverte

Scan `localization::text`/`localized_format!` : 897 occurrences, 770 uniques.
FR manquant : **373 uniques (423 occurrences)**, soit 51,56 % de couverture en
uniques et 52,84 % en occurrences. Comparaison sur le même scan : pt-BR manque
243, zh-Hans 251, es 272 — même les catalogues à jour ont du retard sur le code
récent, mais le FR est le plus loin. 351 des 373 contiennent un vrai mot
anglais ; 22 sont des formats (`{seconds:.2} s`, `0 dB`, `·`, `−∞`…).

Plus fréquentes : `This preference is not available yet.` ×5,
`Search plugins and presets` ×4, `Automation mode for {}` ×3, `Insert` ×3,
`Copy to` ×3, `Move to` ×3, `Preset name` ×3, puis 33 chaînes ×2
(`Effects`, `Favorites`, `Recent`, `Folder to scan`, `Done: {action}`…).

### 3.3 Menus — presque complets, un vrai libellé manquant

510 libellés uniques (1 374 occurrences dans les chemins). Manquant FR : 26,
mais 25 sont des formats de canaux numériques (`1`, `5.1`, `7.1.4`, `9.0.6`…)
que pt-BR/es/zh-Hans « traduisent » par eux-mêmes. Le seul libellé anglais réel
sans ligne FR : **`Beat Detective`**. pt-BR/es/zh-Hans : 0 manquant.

### 3.4 Erreurs moteur — aucune traduction FR

`error_templates! {}` est vide dans le catalogue FR : **0 gabarit**, contre 255
en pt-BR et 254 en es (union 255). Toute erreur moteur affichée via
`error_text` reste donc en anglais en interface FR (ex. `stop recording first`,
`bad parameters for \`{c}\`: {why}`, `unknown command \`{c}\``…), là où pt-BR/es
les traduisent avec leurs valeurs. zh-Hans fait le même choix, mais documenté
comme volontaire ; rien de tel n'est écrit pour le FR.

## 4. Top 20 chaînes à traduire

Critère : occurrences dans le code d'abord, centralité de l'écran ensuite ;
10 Audio + 10 Effets. Traductions proposées, non appliquées.

| # | Module | Chaîne EN (occurrences) | Proposition FR |
|---:|---|---|---|
| 1 | Audio | `This preference is not available yet.` (×5) | Cette préférence n'est pas encore disponible. |
| 2 | Effets | `Effect not installed` (×4) | Effet non installé |
| 3 | Audio | `Search plugins and presets` (×4) | Rechercher des plug-ins et des préréglages |
| 4 | Audio | `Automation mode for {}` (×3) | Mode d'automation pour {} |
| 5 | Audio | `Insert` (×3) | Insertion |
| 6 | Audio | `Preset name` (×3) | Nom du préréglage |
| 7 | Audio | `Copy to` (×3) | Copier vers |
| 8 | Audio | `Move to` (×3) | Déplacer vers |
| 9 | Effets | `{} (effect not installed)` (×2) | {} (effet non installé) |
| 10 | Audio | `Effects` (×2) | Effets |
| 11 | Audio | `Favorites` (×2) | Favoris |
| 12 | Audio | `Recent` (×2) | Récents |
| 13 | Effets | `Tools` (en-tête) | Outils |
| 14 | Effets | `Workspaces` (en-tête) | Espaces de travail |
| 15 | Effets | `Welcome to YourCut Effets` (accueil) | Bienvenue dans YourCut Effets |
| 16 | Effets | `Search plug-ins and effects` (réglages) | Rechercher des plug-ins et des effets |
| 17 | Effets | `Install` (réglages plug-ins) | Installer |
| 18 | Effets | `Update` (réglages plug-ins) | Mettre à jour |
| 19 | Effets | `Refresh` (réglages plug-ins) | Actualiser |
| 20 | Effets | `Install Effect Plug-in...` (menu Effet) | Installer un plug-in d'effet… |

Juste derrière : `Beat Detective` (seul libellé de menu Audio manquant),
le groupe `Quick Set Anchor` + 9 positions (menu Effets), les 11 confirmations
de purge des caches (Effets), `Folder to scan` / `Done: {action}` (Audio ×2),
et, en chantier séparé, les noms de paramètres d'effets les plus fréquents
(`Center`, `Opacity`, `Direction`, `Random Seed`, `Blend With Original`…).

## 5. Ce qui n'a pas été vérifié

- Aucun rendu réel (application lancée, capture, appareil) : « visible » est
  déduit du mécanisme de repli sur l'anglais, pas observé.
- Aucun test du dépôt exécuté (lecture seule demandée) : les rapports
  `missing_translations_report` (Effets) et les tests de catalogue (Audio)
  n'ont pas été lancés pour recouper les chiffres.
- Noms Dolby Vision (`library_sources()`, crate externe) non comptés côté
  Effets panneaux : manquant réel ≥ 130.
- Libellés Audio passés en variable (commandes, préférences) non énumérés :
  le manquant visible réel est entre 399 (scan + menus) et 764 (union des
  catalogues), gabarits d'erreurs (255) en plus.
- Extraction des paramètres/options d'effets partielle (un constructeur chacun) :
  1 176 noms sans ligne FR est un plancher pour ce constructeur, pas un total
  du registre.
- Qualité des traductions existantes non relue : seuls présence, doublons,
  vides, placeholders et identité à l'EN ont été mesurés.
