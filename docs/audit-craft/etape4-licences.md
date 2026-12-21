# Étape 4 — Audit licences, notices et attributions Craft

Agent 3/3, skill `vibe-coding-security-audit` (vérifier dans le vrai code,
preuves fichier par fichier, ne jamais déclarer « conforme » sans preuve).
Audit du 2026-12-21 sur les clones locaux `.cache/audit/filmcraft` et
`.cache/audit/effectcraft`, et via l'API GitHub pour `soundcraft`
(clone local incomplet au moment de l'audit). Aucun push.

## 1. Licence du code Craft : double MIT OU Apache-2.0

Prouvé dans les trois dépôts :

| Dépôt | Preuve | Licence |
|---|---|---|
| FilmCraft | `Cargo.toml` racine : `license = "MIT OR Apache-2.0"` ; `LICENSE-MIT` + `LICENSE-APACHE` + `NOTICE` à la racine ; 30 crates, chacun avec son champ `license` | MIT OU Apache-2.0, au choix |
| EffectCraft | idem : `Cargo.toml`, `LICENSE-MIT`, `LICENSE-APACHE`, `NOTICE`, 30 crates | MIT OU Apache-2.0 |
| SoundCraft | racine GitHub : `LICENSE-MIT`, `LICENSE-APACHE`, `NOTICE`, `ATTRIBUTION.md` ; NOTICE : « Licensed under the MIT License or the Apache License, Version 2.0, at your option » | MIT OU Apache-2.0 |

Copyright : « Copyright (c) 2026 ArtCraft Team and the <X> contributors »
dans chaque NOTICE.

Conséquences pour le fork YourCut :
- Fork, modification, renommage, intégration dans un produit plus large :
  autorisés par les deux licences.
- **Choix recommandé : Apache-2.0** pour la partie reprise. Apache impose
  de conserver les notices, de signaler les fichiers modifiés et contient
  une concession de brevets avec clause de représailles ; MIT est plus
  court mais sans clause brevets. Dans les deux cas, le code d'origine
  reste réutilisable et vendable par n'importe qui : la licence YourCut
  sans vente ne peut pas retirer ces droits sur le code Craft d'origine,
  elle ne protège que le code et les ajouts de Nlox.
- Ne jamais présenter le code Craft repris comme couvert par la licence
  YourCut : séparer clairement dans `LICENSE`/`NOTICE` ce qui est Craft
  (MIT/Apache) et ce qui est YourCut (licence permanente sans vente).

## 2. Ce qu'il faut garder tel quel dans le fork

Pour chaque app reprise (Film/Effect/SoundCraft) :

1. `LICENSE-MIT` et `LICENSE-APACHE` (textes complets, non modifiés).
2. `NOTICE` complet : il contient les notices tierces obligatoires
   (polices egui, winx, rustix, jpeg-encoder…). Apache-2.0 §4(d) exige de
   reproduire les notices d'attribution du NOTICE d'origine.
3. `ATTRIBUTION.md` + les fichiers sidecars `<fichier>.attribution` :
   liste par fichier (auteur, source, licence) de chaque asset non-code.
   Leur CI `cargo xtask assets` échoue si un asset n'a pas sa ligne :
   garder ce mécanisme dans le fork.
4. Les mentions de copyright dans les fichiers sources repris.
5. `assets/fonts/OFL-*.txt` à côté de chaque police (voir §3).
6. L'écran « À propos » / page licences du logiciel doit afficher ces
   notices (obligation Apache/MIT de reproduction dans la distribution).

À ajouter côté YourCut :
- Dans `NOTICE` racine : section « Based on FilmCraft, EffectCraft and
  SoundCraft by the ArtCraft Team and contributors, licensed under
  MIT OR Apache-2.0 » + liens dépôts + indication des modifications.
- La mention YourCut existante (« Based on YourCut AI by Quantum, created
  by Nlox », déjà dans `NOTICE`) reste, dans le logiciel seulement.

## 3. Assets tiers embarqués (à garder avec leurs licences)

- **Polices OFL-1.1** : Inter, Noto Serif, JetBrains Mono (+ Noto Sans
  Symbols2 chez EffectCraft, sous-ensemble Noto Sans SC web chez
  SoundCraft). OFL : usage et redistribution libres, vente de la police
  seule interdite, nom réservé à ne pas réutiliser pour une police
  modifiée. Garder les `OFL-*.txt`.
- **Polices egui embarquées** (dépendance épinglée `storytold/egui`) :
  Ubuntu Light (Ubuntu Font Licence 1.0), Hack (MIT + Bitstream Vera),
  Noto Emoji (OFL-1.1), emoji-icon-font (MIT). Notices complètes déjà
  reproduites dans chaque `NOTICE` Craft : ne pas les retirer.
- **craft-fonts** (builds officiels) : polices CJK/arabe/thai/géorgien
  OFL-1.1 supplémentaires. Si le fork build avec `CRAFT_FONTS_DIR`,
  embarquer leurs `OFL-<famille>.txt`.
- **Fixtures de test** : images libjpeg-turbo sous licence IJG
  (FilmCraft `crates/codecs/tests/fixtures/`) ; images NASA/films domaine
  public et musique CC0 dans les captures README. Garder les lignes
  d'attribution ou retirer les fichiers du fork.
- **Icônes d'app Craft** (hibou FilmCraft, licorne EffectCraft,
  rossignol SoundCraft) : MIT OU Apache-2.0 (`assets/app-icon/LICENSE.txt`),
  mais ce sont leurs identités : à remplacer par le logo Y Nova Cut
  YourCut, ne pas les garder comme icône du produit.

## 4. Marques : le point dur

Prouvé dans `docs/brand/LICENSE-brand.txt` (FilmCraft, même texte dans les
trois dépôts) et chaque `NOTICE` :
- Le nom, le wordmark et les logos **ArtCraft** sont des marques de
  l'ArtCraft Team, **pas open source**, non couverts par MIT/Apache.
- Permission limitée : uniquement dans des copies du dépôt et dans l'app
  d'origine pour dire qu'elle est faite par ArtCraft. Interdit de les
  redessiner, recolorer, combiner, ou de les mettre dans le nom, le logo,
  le domaine, le store ou la pub d'un fork.
- **Action fork : retirer `docs/brand/` et toute marque ArtCraft de
  l'interface, du nom et du marketing YourCut.** Une mention factuelle
  « basé sur FilmCraft par l'ArtCraft Team » dans NOTICE/À propos reste
  l'attribution normale, sans logo ni suggestion d'approbation.

## 5. Dépendances : le vrai risque d'échelle

- FilmCraft `Cargo.lock` : **1 029 paquets** ; EffectCraft : **987**.
  Aucun `deny.toml` trouvé dans les clones : pas de contrôle automatique
  de licences des dépendances côté Craft au moment de l'audit.
- Dépendances git épinglées par révision vers les forks storytold :
  `craft-libs`, `craft-ai-integrations`, `egui`, `winit`, `cpal`,
  `winprint.rs`, et EffectCraft dépend même de `storytold/filmcraft`.
  Vérifier la licence de chaque fork (egui/winit/cpal d'origine sont
  MIT/Apache, mais le fork doit être confirmé fichier par fichier).
- Dépendances crates.io : majoritairement MIT/Apache dans l'écosystème
  Rust, mais **non prouvé paquet par paquet** dans cet audit. Avant toute
  distribution binaire : générer l'inventaire complet avec
  `cargo deny check licenses` ou `cargo about generate`, bloquer toute
  licence copyleft (GPL/AGPL/LGPL selon politique), et embarquer le
  fichier d'attributions généré dans les paquets.
- Exemples déjà documentés par Craft dans NOTICE/ATTRIBUTION :
  `winx` Apache-2.0 WITH LLVM-exception, `rustix` MIT,
  `jpeg-encoder` MIT + IJG. Bon signe de rigueur, à conserver.

## 6. Risques

1. **Copie d'interface Adobe** : les Craft sont des réimplémentations
   « clean-room » déclarées (règles dans `ATTRIBUTION.md` : aucun asset
   Adobe, licences ouvertes seulement). Le risque marque/trade-dress
   Adobe n'est pas nul et se transmet au fork : garder la discipline
   clean-room, ne jamais ajouter d'asset Adobe, et faire évoluer
   l'interface vers le style Quantum propre.
2. **Licence YourCut vs code Apache** : impossible d'interdire la vente
   du code Craft d'origine ; un tiers peut le reprendre et le vendre.
   La protection de Nlox porte sur ses ajouts et l'ensemble YourCut tel
   que licencié, à rédiger sans promettre plus que ce que le droit permet.
3. **Alpha** : code jeune, notices et dépendances bougent vite (pushs
   quotidiens). Épingler les révisions reprises, resynchroniser les
   NOTICE/ATTRIBUTION à chaque mise à jour upstream.
4. **Brevets codecs** : FilmCraft embarque ses propres codecs
   H.264/HEVC/ProRes écrits depuis les spécifications. Les licences
   MIT/Apache couvrent le code, pas les brevets des formats (H.264/HEVC
   sont brevetés) : risque distribution à évaluer avant un lancement
   public large, comme pour tout encodeur.
5. **Dépendances non auditées** : ~1 000 paquets par app, forks git
   storytold inclus. C'est le chantier licence principal avant release.

## 7. Checklist fork (à appliquer dès l'import du code)

- [ ] Garder `LICENSE-MIT`, `LICENSE-APACHE`, `NOTICE`, `ATTRIBUTION.md`
      et sidecars `.attribution` de chaque app reprise.
- [ ] Choisir Apache-2.0 pour la partie reprise, le déclarer dans NOTICE.
- [ ] Retirer `docs/brand/` et toute marque/logo ArtCraft de l'UI et du
      marketing ; icônes remplacées par Y Nova Cut.
- [ ] Ajouter au NOTICE YourCut la section d'origine Craft + modifications.
- [ ] Garder les `OFL-*.txt` des polices embarquées ; décider craft-fonts.
- [ ] `cargo deny`/`cargo about` : inventaire licences des ~1 000
      dépendances, blocage copyleft, attributions embarquées aux paquets.
- [ ] Vérifier les licences des forks git storytold (egui, winit, cpal,
      craft-libs, craft-ai-integrations, winprint.rs).
- [ ] Écran À propos / licences dans le logiciel avec toutes les notices.
- [ ] Ne jamais copier de code GPL/AGPL (Kdenlive, Blender, OpenChatCut…)
      dans ce fork : moteurs séparés uniquement.

## Non vérifié

- SoundCraft audité via API GitHub (racine, NOTICE, ATTRIBUTION), pas en
  clone complet : crates et Cargo.lock SoundCraft non comptés.
- Licences des ~1 000 dépendances crates.io non vérifiées une par une.
- Licences des forks git storytold non ouvertes fichier par fichier.
- Aucune analyse juridique professionnelle : audit technique de notices,
  pas un avis d'avocat. Relecture juridique recommandée avant distribution
  publique ou usage commercial du logiciel lui-même.
