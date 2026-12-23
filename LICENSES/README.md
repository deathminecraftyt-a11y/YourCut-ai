# Licences de YourCut AI by Quantum — les 3 couches

Ce dossier explique comment les licences cohabitent dans le fork. Il ne
remplace pas les textes de licence : `../LICENSE` (code YourCut),
`../NOTICE` (notice composite) et les notices amont copiées ici au moment
de l'import du code Craft font foi. Relecture par un juriste requise avant
distribution publique.

## Couche 1 — Base Craft reprise (MIT ou Apache-2.0)

Code **d'origine** de FilmCraft, EffectCraft, SoundCraft et craft-libs par
l'équipe ArtCraft. Double licence **MIT OU Apache-2.0 au choix du
réutilisateur** ; le projet YourCut choisit **Apache-2.0** pour la partie
reprise (clause brevets, signalement des modifications), en conservant les
deux textes. Ce choix ne retire pas l'option MIT sur le code Craft
d'origine pour qui le réutilise.

Les modifications et ajouts de Nlox / Quantum, y compris ceux faits dans
des fichiers Craft, ne sont **pas** en couche 1 : ce sont du matériel
YourCut, en couche 2 ci-dessous.

Conséquence honnête : ces parties d'origine restent réutilisables et même
vendables par d'autres sous MIT/Apache, à condition de n'y inclure aucun
matériel YourCut. La licence YourCut ne peut pas les relicencier ni
retirer ces droits.

Textes copiés tels quels dans ce dossier (copies conformes, vérifiées
par `cmp` le 2026-12-21, vague 1 tâche 11) :

> Les fichiers `craft/*-ATTRIBUTION.md` de ce dossier sont des copies
> figées des notices amont au moment de l'import : ne pas les écraser
> avec les attributions courantes. Celles-ci vivent dans
> `../craft/*/ATTRIBUTION.md` et peuvent différer volontairement
> (icônes YourCut, modèles ajoutés) : une divergence entre les deux
> n'est pas une erreur, c'est l'historique. Les modèles
> téléchargeables sont notifiés dans `../THIRD-PARTY.md`
> § Modèles IA, qui part dans le bundle avec ce dossier.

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

**Notices craft-libs copiées le 2026-12-21 (trou fermé dans le
dépôt).** craft-libs est utilisé en dépendances git épinglées par les
trois apps : l'inventaire `../THIRD-PARTY.md` (généré le 2026-12-21 par
`scripts/licences.sh --inventory-only` depuis les `Cargo.lock`) compte
110 crates craft-libs au lock de FilmCraft, 82 pour EffectCraft et 55
pour SoundCraft, à trois révisions épinglées différentes. Pour chaque
app, les documents amont `ATTRIBUTION.md`, `NOTICE` et `LICENSE-MIT` de
la révision épinglée sont copiés tels quels dans `craft/` (copie par
app/révision, vérifiée par `cmp` source ↔ destination 9/9 le
2026-12-21, voir `../docs/catalogue/rapport-copie-notices.md`) :

| App | Révision craft-libs épinglée | Fichiers copiés (taille, sha256) |
|---|---|---|
| FilmCraft | `52b9746cbc2f5e2952f63bedda247643cd0614fa` | `craft/craft-libs-ATTRIBUTION-filmcraft-52b9746.md` (54 345 o, `07f8e3bf19f68eafdc0f993776ff22354ad7122a8fc80c720dc601681f2dcd33`)<br>`craft/craft-libs-NOTICE-filmcraft-52b9746.txt` (46 793 o, `03c6852f95c141ac5f28fb1e70a652c164642b182c8f10676efc950876258f54`)<br>`craft/craft-libs-MIT-filmcraft-52b9746.txt` (1 102 o, `2f42c0cafc8ad394d91373fe1f342aee5453850b151a51405c68cae9ada86d26`) |
| EffectCraft | `a754ce614e68eaa6f767c8ede383085666f89264` | `craft/craft-libs-ATTRIBUTION-effectcraft-a754ce6.md` (53 810 o, `4165837a07d49d9df12fd90bf2851a168b980b1599a61a1f5e763bd36f09c20e`)<br>`craft/craft-libs-NOTICE-effectcraft-a754ce6.txt` (46 793 o, `03c6852f95c141ac5f28fb1e70a652c164642b182c8f10676efc950876258f54`)<br>`craft/craft-libs-MIT-effectcraft-a754ce6.txt` (1 102 o, `2f42c0cafc8ad394d91373fe1f342aee5453850b151a51405c68cae9ada86d26`) |
| SoundCraft | `abe14c9628064da59e386335f6ae2a4ecc97b016` | `craft/craft-libs-ATTRIBUTION-soundcraft-abe14c9.md` (53 810 o, `4165837a07d49d9df12fd90bf2851a168b980b1599a61a1f5e763bd36f09c20e`)<br>`craft/craft-libs-NOTICE-soundcraft-abe14c9.txt` (46 793 o, `03c6852f95c141ac5f28fb1e70a652c164642b182c8f10676efc950876258f54`)<br>`craft/craft-libs-MIT-soundcraft-abe14c9.txt` (1 102 o, `2f42c0cafc8ad394d91373fe1f342aee5453850b151a51405c68cae9ada86d26`) |

Le `LICENSE-APACHE` des trois révisions n'est pas dupliqué : son
contenu (10 174 o, sha256
`0d542e0c8804e39aa7f37eb00da5a762149dc682d7829451287e11b938e94594`) est
déjà présent à l'identique dans `Apache-2.0.txt` ci-dessus, qui sert
donc de texte Apache pour les trois apps/révisions. À chaque bump de
révision craft-libs, recopier les documents de la nouvelle révision,
retirer les anciens de la même app et re-contrôler ce hash Apache (si
il diverge, la non-duplication est rouverte).

Présence dans le dépôt ne prouve pas l'embarquement dans un
installeur/bundle livré : celui-ci reste à vérifier par canal sur
artefact réel (listing + sha256 des fichiers extraits) avant toute
distribution.

**Notices transitives MPL/CDLA et forks git copiées le 2026-12-21
(tâche 9d, détail et hash dans
`../docs/plan-concret/tache-09d-notices.md`).** Dans `transitives/` :
textes MPL-2.0 tels que livrés par `symphonia*` 0.6.1,
`option-ext` 0.2.0 et `colored` 2.2.0 (SoundCraft), texte
CDLA-Permissive-2.0 de `webpki-roots` 1.0.12 / `webpki-root-certs`
1.0.9 (les versions webpki au lock sont CDLA seulement, pas MPL —
exception MPL retirée des trois `deny.toml` le 2026-12-22, contrôle
fail-closed si une version future change), et les licences des forks
git storytold épinglés : egui
(MIT + Apache-2.0 + polices embarquées Hack/Noto Emoji/Ubuntu/
egui-icons/emoji-icon-font), cpal et winit (Apache-2.0),
craft-ai-integrations (MIT ; son Apache est identique à
`Apache-2.0.txt` ci-dessus), winprint (BSD-3-Clause) et
craft-winprint-gdi (MIT ; Apache identique aussi). Le fork
filmcraft d'EffectCraft était déjà couvert à l'identique par
`craft/filmcraft-*` et `MIT-filmcraft.txt` (hash vérifiés).
Réserves : `webpki-root-certs` 1.0.11 (EffectCraft/SoundCraft)
n'existe pas dans le cache cargo local ; licence CDLA-Permissive-2.0
confirmée par les métadonnées Fedora du paquet 1.0.11 le 2026-12-22,
mais son texte reste à vérifier contre le checksum du lock avant de
le déclarer couvert par copie ; les
crates `symphonia*` 0.5.5 ne livrent aucun fichier LICENSE (seul
`license = "MPL-2.0"` dans leur Cargo.toml), le texte MPL copié
depuis 0.6.1 sert de texte de licence pour elles aussi.

`../THIRD-PARTY.md` existe donc déjà, mais en **inventaire seul** : il
liste noms, versions et sources des paquets, sans prouver leurs
licences. Tant qu'une exécution complète de `scripts/licences.sh`
(`cargo deny`) n'a pas réussi sur les trois apps, l'état honnête reste
« licences transitives non vérifiées paquet par paquet ».

Les noms et logos ArtCraft / FilmCraft / EffectCraft / SoundCraft sont des
marques, pas du code open source : ils sont retirés de l'interface, des
icônes et du nom du produit (logo Y Nova Cut), et ne subsistent que dans
les notices d'attribution, sans approbation implicite.

## Couche 2 — Code YourCut (licence permanente sans vente)

Matériel créé pour YourCut AI by Quantum : code (cerveau IA, projet JSON,
journal, outils MCP `yourcut.*`, style Quantum, intégrations),
documentation, templates et assets originaux, y compris les
modifications faites dans des fichiers Craft. Licence dans `../LICENSE`
(v1.1, 2026-12-21) : utilisation gratuite y compris commerciale,
monétisation des vidéos produites sans mention ni filigrane imposés dans
les vidéos, modification et redistribution gratuite (source ou binaire,
hébergement gratuit compris) avec mention obligatoire dans le logiciel
— « Based on YourCut AI by Quantum, created by Nlox », en au moins un
lieu raisonnablement visible, pour toute copie redistribuée ou mise à
disposition, modifiée ou non — et **vente interdite pour toujours**,
même après modification, fork ou renommage, pour tout produit ou service
contenant ou incorporant ce matériel en tout ou en partie.

Métadonnées Cargo alignées le 2026-12-21 : les 3 workspaces déclarent
`license = "LicenseRef-YourCut-Permanent-No-Sale AND (MIT OR Apache-2.0)"`
et `publish = false` (opt-in `publish.workspace = true` dans chaque
crate membre), repository = dépôt YourCut, descriptions sans marque
Craft. `cargo-deny` ignore ces crates privés (`[licenses.private]`
dans chaque `deny.toml`) et ne contrôle que les dépendances externes.
Contrôle statique : `packaging/validate.py` (porte CI rapide).

Le carve-out en tête de `../LICENSE` précise que cette interdiction vise
le matériel YourCut et les produits qui le contiennent ou l'incorporent ;
elle ne restreint pas les droits MIT/Apache sur les portions Craft
d'origine (couche 1).

## Couche 3 — Moteurs séparés (leurs propres licences)

Blender, Natron, Ardour, OBS, FFmpeg, MLT, Kdenlive, modèles de
reconnaissance vocale et autres logiciels GPL/LGPL/AGPL ou propriétaires
ne sont pas couverts par la licence YourCut, qui n'accorde aucun droit
sur eux. Lorsqu'ils sont appelés en **processus séparés**, distribués à
côté ou téléchargés au premier lancement, ils gardent leurs propres
licences, listées dans `../THIRD-PARTY.md` et ce dossier ; même règle
pour les polices, poids de modèles et autres assets tiers.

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
