# Licences de YourCut AI by Quantum — les 3 couches

Ce dossier explique comment les licences cohabitent dans le fork. Il ne
remplace pas les textes de licence : `../LICENSE` (code YourCut),
`../NOTICE` (notice composite) et les notices amont copiées ici au moment
de l'import du code Craft font foi. Relecture par un juriste requise avant
distribution publique.

## Couche 1 — Base Craft reprise (MIT ou Apache-2.0)

Code de FilmCraft, EffectCraft, SoundCraft et craft-libs par l'équipe
ArtCraft, modifié ou non. Double licence **MIT OU Apache-2.0 au choix du
réutilisateur** ; le projet YourCut choisit **Apache-2.0** pour la partie
reprise (clause brevets, signalement des modifications), en conservant les
deux textes.

Conséquence honnête : ces parties d'origine restent réutilisables et même
vendables par d'autres sous MIT/Apache. La licence YourCut ne peut pas les
relicencier ni retirer ces droits.

Textes copiés tels quels dans ce dossier (copies conformes, vérifiées
par `cmp` le 2026-12-21, vague 1 tâche 11) :

- `Apache-2.0.txt` (texte intégral, identique dans les 3 apps) ;
- `MIT-filmcraft.txt`, `MIT-effectcraft.txt`, `MIT-soundcraft.txt`
  (un par app : la ligne de copyright diffère) ;
- `OFL-Inter.txt`, `OFL-JetBrainsMono.txt`, `OFL-NotoSerif.txt`,
  `OFL-NotoSansSymbols2.txt`, `OFL-NotoSansSC.txt` (SIL OFL 1.1,
  un texte par police, en-tête de copyright propre à chacune ;
  Noto Sans SC SoundCraft : nom réservé « Source », ne pas renommer) ;
- `craft/filmcraft-NOTICE.txt`, `craft/effectcraft-NOTICE.txt`,
  `craft/soundcraft-NOTICE.txt`, `craft/effectcraft-sam2-NOTICE.txt`
  et `craft/*-ATTRIBUTION.md` (copies conformes des notices amont) ;
- les en-têtes de copyright/licence dans chaque fichier repris.

Reste à ajouter : `craft/craft-libs-NOTICE.txt` quand craft-libs sera
importé (aujourd'hui seulement en dépendance épinglée), et
`../THIRD-PARTY.md` généré par `cargo about` avant la première release
(jamais édité à la main).

Les noms et logos ArtCraft / FilmCraft / EffectCraft / SoundCraft sont des
marques, pas du code open source : ils sont retirés de l'interface, des
icônes et du nom du produit (logo Y Nova Cut), et ne subsistent que dans
les notices d'attribution, sans approbation implicite.

## Couche 2 — Code YourCut (licence permanente sans vente)

Code écrit pour YourCut AI by Quantum : cerveau IA, projet JSON, journal,
outils MCP `yourcut.*`, style Quantum, intégrations. Licence dans
`../LICENSE` : utilisation gratuite y compris commerciale, monétisation
des vidéos produites sans mention ni filigrane imposés, modification et
redistribution gratuite avec mention obligatoire dans le logiciel
(« Based on YourCut AI by Quantum, created by Nlox »), et **vente interdite
pour toujours**, même après modification, fork ou renommage, pour tout
produit ou service contenant ce code en tout ou en partie.

Le carve-out en tête de `../LICENSE` précise que cette interdiction vise
le code YourCut et les produits qui le contiennent ; elle ne restreint pas
les droits MIT/Apache sur les portions Craft d'origine (couche 1).

## Couche 3 — Moteurs séparés (leurs propres licences)

Blender, Natron, Ardour, OBS, FFmpeg, MLT, Kdenlive, Whisper et autres
logiciels GPL/LGPL/AGPL ou propriétaires sont appelés en **processus
séparés** uniquement : aucun code copié, aucune liaison dans le binaire
YourCut. Ils gardent leurs licences, listées dans `../THIRD-PARTY.md`
lorsqu'ils sont intégrés.

## Règles de fork

1. Ne jamais supprimer un en-tête de copyright/licence amont ; ajouter
   l'en-tête YourCut seulement sur les fichiers nouveaux ou
   substantiellement réécrits, en gardant l'attribution Craft.
2. Marquer les modifications du code Craft (Apache-2.0 §4b) dans
   `../docs/MODIFICATIONS-CRAFT.md`.
3. Retirer toute marque ArtCraft/Craft de l'interface et du produit.
4. Polices OFL : conserver les textes, ne pas vendre les polices seules.
5. Avant chaque release : audit des dépendances Rust (cargo-deny ou
   équivalent), blocage copyleft, `THIRD-PARTY.md` régénéré.
