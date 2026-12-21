# Plan licence suite P1 — actions coordinateur ordonnées

Source : `docs/catalogue/p1-licence.md` (mesures du 2026-12-21) +
`yourcut/catalogue/p1_licence/inventaire-notices.md` (1 361 crates
externes uniques : 893 avec texte, 398 sans texte dans le crate, 3
choix permissifs à documenter, 67 sources absentes locales, 0
copyleft imposé parmi les sources retrouvées).
`packaging/STORES-CHECKLIST.md` (portes A/B/C) est la checklist de
référence ; ce plan ordonne le travail qui la débloque côté licence.

**Périmètre de ce document** : plan seulement. Aucune écriture dans
`packaging/` ni `LICENSES/`, aucun commit, **aucun avis juridique**
(la relecture juriste reste une porte, §8). Chaque étape nomme son
propriétaire, ses dépendances et la **preuve** qui la clôt : une case
ne se coche que sur sortie réelle datée (hash, listing, log CI),
jamais sur déclaration — règle déjà écrite en tête de la checklist
stores.

## Ordre d'ensemble et dépendances

```text
0 Gel/resync ──► 1 Copie craft-libs/forks ──► 2 Choix permissifs
      │                    │                        │
      │                    ▼                        ▼
      └────────────► 3 67 absentes + cargo-deny vert (CI)
                               │
                               ▼
                    4 cargo about (118 + 398) ──► bundle mis à jour
                               │
              5 Stage nfpm ────┤
                               ▼
                    6 Preuve artefact par canal (5 canaux)
                               │
                    7 Metainfo store (décision Nlox)
                               ▼
                    8 Checklist stores : portes A → B → C
```

Les étapes 1, 2, 5, 7 peuvent avancer en parallèle (zones
différentes) ; 3 conditionne 4 (générer des notices sur un lock
incomplet figerait des trous), 4+5 conditionnent 6, 6+7 conditionnent
la porte B. Un seul écrivain à la fois sur `LICENSES/` et un seul sur
`packaging/` (arbre de travail déjà très modifié par d'autres
équipes le 2026-12-21 : `LICENSE`, `NOTICE`, `LICENSES/README.md`,
`THIRD-PARTY.md`, workflows — resync avant tout, ne pas écraser).

## 0. Préalables (coordinateur, avant tout)

1. Resync GitHub + état de l'arbre : lister les modifications non
   commitées touchant `LICENSE`, `NOTICE`, `LICENSES/`,
   `THIRD-PARTY.md`, `packaging/`, `.github/workflows/licences.yml`
   et attribuer chaque zone à un seul écrivain pour la durée du plan.
2. Geler la référence de mesure : sha256 des 3 `craft/*/Cargo.lock`
   au départ ; toute régénération (étapes 3-4) se compare à ce gel,
   et un changement de lock en cours de plan relance 3→4→6.
3. Décider où vivent les preuves (suggestion : dossier daté par
   release, hors dépôt ou `docs/licence/preuves/<date>/`) : logs
   cargo-deny, listings d'artefacts, hash. Sans lieu décidé, les
   preuves se perdent entre agents.

Preuve de clôture : liste zones/écrivains + 3 hash de lock consignés.

## 1. Copie LICENSES/craft — craft-libs et forks (hash vérifiés)

Propriétaire : coordinateur (zone `LICENSES/` + `NOTICE`).
Dépendance : étape 0. Bloque : porte A « notices des forks ».

Sources déjà présentes dans le cache Cargo local, **re-vérifiées le
2026-12-21** aux 3 révisions épinglées (filmcraft `52b9746`,
effectcraft `a754ce6`, soundcraft `abe14c9`) :

| Fichier amont | sha256 (identique aux 3 rév.) | Destination proposée |
|---|---|---|
| `craft-libs/NOTICE` (46 793 o) | `03c6852f95c141ac5f28fb1e70a652c164642b182c8f10676efc950876258f54` | `LICENSES/craft/craft-libs-NOTICE.txt` |
| `craft-libs/LICENSE-MIT` | `2f42c0cafc8ad394d91373fe1f342aee5453850b151a51405c68cae9ada86d26` | `LICENSES/MIT-craft-libs.txt` (ligne de copyright propre, ≠ `MIT-filmcraft.txt` `d2d8416f…`) |
| `craft-libs/LICENSE-APACHE` | `0d542e0c8804e39aa7f37eb00da5a762149dc682d7829451287e11b938e94594` | déjà présent : identique à `LICENSES/Apache-2.0.txt`, ne pas dupliquer, le noter |

Actions ordonnées :

1. Copier **tels quels** NOTICE + LICENSE-MIT depuis un checkout
   épinglé (ex. `~/.cargo/git/checkouts/craft-libs-*/52b9746/`), puis
   `sha256sum` des copies = tableau ci-dessus ; `cmp` avec la source.
   Ne rien rédiger ni « nettoyer » dans ces textes.
2. **ATTRIBUTION.md craft-libs : décision explicite requise.** Il
   existe en amont (54 345 o à `52b9746`) mais **diffère entre
   révisions** (`07f8e3bf…` filmcraft vs `4165837a…`
   effectcraft/soundcraft) : copier une seule version serait faux
   pour deux apps. Options coordinateur : 3 copies suffixées par
   révision, ou copie de la révision la plus récente + note des
   écarts. Même question, plus petite, pour `filmcraft` git épinglé
   (`0b5bcb0`, NOTICE/ATTRIBUTION racine présents dans le cache).
3. **`licenses/` amont craft-libs** (dwg, gruvbox, jpeg-encoder,
   nord, one-dark, pdf-*, prc-rs, solarized, tokyo-night — liste
   identique aux 3 révisions) : décider copie intégrale dans
   `LICENSES/craft/craft-libs-licenses/` ou tri documenté par
   matériel réellement embarqué. Attention au pont DWG `acadrust`
   MPL-2.0 cité par la NOTICE : **absent des 3 locks vérifié le
   2026-12-21** (non embarqué) ; si une feature l'active un jour,
   exception deny.toml + notice deviennent obligatoires avant build.
4. **Forks storytold** (notices racine présentes dans le cache,
   absentes de `LICENSES/`) : egui (3 rév. : `327a96f`, `c455004`,
   `dab3e05` — LICENSE-APACHE + LICENSE-MIT), cpal `46a1628`
   (LICENSE), winit (`3fd7ae6`, `60d49be` — LICENSE), winprint.rs
   `08c5460` (LICENSE.md), craft-ai-integrations `d94a359`
   (LICENSE-APACHE + LICENSE-MIT). Pour chacun : vérifier si le
   texte est déjà couvert par une copie existante (hash), sinon
   copier sous `LICENSES/craft/<fork>-…` ; les 32 crates egui + 13
   filmcraft « sans texte » de l'inventaire relèvent de ces racines.
5. Fermer le « trou connu » : mettre à jour `LICENSES/README.md`
   (§ couche 1) et `NOTICE` (paragraphe « Known gap… craft-libs »)
   pour décrire ce qui est désormais reproduit, avec révisions et
   hash ; retirer toute phrase devenue fausse, ne pas laisser les
   deux versions coexister.
6. Régénérer les attributions `LICENSES/craft/*-ATTRIBUTION.md` si
   l'outillage existant le prévoit, et vérifier l'égalité avec les
   fichiers vivants (case porte A).

Preuve de clôture : `sha256sum LICENSES/craft/craft-libs-NOTICE.txt
LICENSES/MIT-craft-libs.txt` = tableau, diff `LICENSES/README.md` +
`NOTICE` sans « trou connu » craft-libs, décision ATTRIBUTION et
`licenses/` écrite (même si « reporté, raison : … »).

## 2. Choix permissifs et exceptions à documenter

Propriétaire : coordinateur (zone `THIRD-PARTY.md` régénéré et/ou
`craft/*/deny.toml`). Peut précéder 3-4 ; à faire avant 4 pour que
la configuration `cargo about` (§4) reflète les mêmes choix.

1. `r-efi` 5.3.0 et 6.0.0 (`MIT OR Apache-2.0 OR LGPL-2.1-or-later`)
   et `self_cell` 1.3.0 (`Apache-2.0 OR GPL-2.0-only`) : écrire noir
   sur blanc la branche permissive retenue (MIT/Apache pour r-efi,
   Apache-2.0 pour self_cell) là où un auditeur la lira —
   en-tête de `THIRD-PARTY.md` via `scripts/licences.sh` (le fichier
   est généré : modifier le générateur, pas le fichier) et/ou
   commentaire dans les `deny.toml` concernés. Vérifié le
   2026-12-21 : aucune mention de `r-efi`/`self_cell` dans les
   `deny.toml` actuels.
2. Revalider les 31 exceptions MPL-2.0 nommées (symphonia 0.5.5 et
   0.6.1, `option-ext`, `colored` 2.2.0) app par app : chaque
   exception de chaque `deny.toml` correspond à un crate présent
   dans le lock de cette app, et réciproquement. Noter le cas
   `webpki-roots`/`webpki-root-certs` (CDLA-Permissive-2.0 déclaré,
   exception MPL en réserve) : garder ou retirer l'exception, mais
   le décider et l'écrire.
3. Ne pas relâcher une allow-list pour passer au vert (règle déjà
   dans l'en-tête du workflow licences) : tout nouvel écart = crate
   retiré, exception nommée justifiée, ou blocage assumé.

Preuve de clôture : grep des 3 crates dans le `THIRD-PARTY.md`
régénéré montrant la branche choisie ; tableau exceptions × apps
sans orphelin ni manquant.

## 3. Les 67 sources absentes + cargo-deny vert

Propriétaire : coordinateur/CI. Dépendance : 0 (locks gelés).
Bloque : 4 et porte A « cargo deny vert daté ».

Constat : 67 crates `source_absente_locale` (surtout Windows/autres
plateformes et dev : `windows-*`, `objc2*`, `wasm-bindgen-test*`,
`tokio` 1.53.1…) non téléchargées sur cette machine ; **cargo est
absent du PATH local** (vérifié le 2026-12-21), donc ni `cargo fetch`
ni `cargo deny` ni `cargo about` ne tournent ici en l'état.

1. Choisir la surface d'exécution : CI GitHub (le workflow
   `.github/workflows/licences.yml` existe : matrice 3 apps,
   `cargo install cargo-deny --locked`, garde deny.toml, `cargo deny
   check licenses sources`) ou machine avec toolchain Rust épinglée.
   Attention quota : les minutes Actions des dépôts **privés** du
   compte étaient épuisées au 2026-12-20 (reset 2027-01-01, voir
   mémoire projet) — vérifier le statut du dépôt/quota avant de
   promettre un run CI, sinon exécution locale sur machine équipée.
2. Récupérer **toutes** les sources des 3 locks, toutes cibles :
   `cargo fetch` par app (ou `--target` explicites) de façon à
   couvrir les 67 ; ne pas se contenter des cibles de l'hôte.
3. Lancer `scripts/licences.sh` complet (pas `--inventory-only`) :
   cargo-deny vert sur filmcraft, effectcraft, soundcraft.
   Archiver : commit, versions cargo/cargo-deny, sortie complète,
   date — c'est la preuve porte A, pas le badge.
4. Régénérer l'inventaire P1 sur le cache complété :
   `python3 -m yourcut.catalogue.p1_licence.collect --repo .
   --markdown yourcut/catalogue/p1_licence/inventaire-notices.md`
   puis relire le tableau des statuts. Objectif : `source_absente_
   locale` = 0, ou liste résiduelle justifiée crate par crate
   (jamais devinée). Tout nouveau statut copyleft/inconnu apparu
   dans les 67 rouvre l'étape 2 avant de continuer.
5. Tests de non-régression de la zone P1 :
   `python3 -m unittest yourcut.catalogue.p1_licence.test_licence`
   (21 tests) après régénération.

Preuve de clôture : log cargo-deny vert × 3 archivé + inventaire
régénéré daté avec le nouveau compte des 67.

## 4. cargo about — les 118, et le sort des 398

Propriétaire : coordinateur (nouvelle config + scripts) puis
propriétaires packaging pour l'embarquement. Dépendances : 2 et 3.
Bloque : porte A « notices par crate transitive embarquées ».

Précision de périmètre : les **118** (116 crates.io + `asio-sys` cpal
+ 1 craft-ai-integrations) sont les crates sans aucun fichier
licence dans leur dossier — le cas typique que `cargo about` résout
en générant le texte depuis l'expression SPDX + copyrights. Mais le
total sans texte dans le crate est **398** : les 280 autres
(235 craft-libs + 32 egui + 13 filmcraft) relèvent des racines
amont traitées à l'étape 1. Décision coordinateur à écrire avant de
générer : le fichier de notices embarqué couvre-t-il les 1 361
crates (recommandé : un seul artefact complet, pas de tri manuel)
ou seulement les sans-texte ? Un tri partiel devra prouver qu'aucun
crate n'est tombé entre les deux systèmes.

1. Installer `cargo-about` version épinglée (`cargo install
   cargo-about --locked --version <x.y.z>`), noter la version dans
   la preuve ; même surface d'exécution qu'à l'étape 3.
2. Écrire la configuration : aucun `about.toml`/`about.hbs`
   n'existe aujourd'hui (vérifié le 2026-12-21, racine et apps).
   Décider : un fichier par app (3 générations, alignées sur les
   3 binaires) ou un fichier fusionné ; template lisible hors-ligne
   (texte ou HTML autonome, pas de ressource réseau) ; clarifications
   pour les crates à expression ambiguë en reprenant les choix de
   l'étape 2 (`r-efi`, `self_cell`) et les exceptions MPL-2.0.
3. Générer, puis **contrôler par comptage**, pas à l'œil : nombre de
   crates dans la sortie vs inventaire P1 régénéré (étape 3) ;
   extraction de la liste des 118 depuis l'inventaire et vérification
   que chacun a un texte généré ; sondage des 31 MPL-2.0 (texte
   MPL présent) et des 3 choix permissifs (branche retenue seule).
4. Choisir l'emplacement embarqué et l'ajouter au **bundle unique**
   (`LICENSE + NOTICE + THIRD-PARTY.md + LICENSES/` + fichier
   about, ou about dans `LICENSES/`) : mettre à jour en conséquence
   `scripts/licences.sh` (régénération), `packaging/validate.py`
   (refus si absent), les scripts d'installeurs des 5 canaux et la
   checklist stores — chaque canal par son propriétaire de zone.
5. Régénération à chaque changement de lock : brancher dans le
   workflow licences ou le script de release, avec échec bruyant si
   un crate n'a ni texte ni clarification (fail-closed, comme
   l'inventaire P1).

Preuve de clôture : fichier(s) about générés datés + rapport de
comptage (118/118, 31/31, 3/3) + `validate.py` refusant un bundle
sans le fichier (test négatif montré).

## 5. nfpm deb/rpm — du contrat au stage réel

Propriétaire : packaging (zone `packaging/linux/` + script de
stage). Dépendance : 4 pour le contenu final du bundle (le script
peut être écrit avant, prouvé après). Bloque : porte B Snap/deb/rpm.

Constat : `packaging/linux/nfpm.yaml` est un manifeste seul
(`contrat_seulement`) : layout `${STAGE}/usr/bin/` (6 binaires) +
`${STAGE}/usr/share/doc/yourcut/{LICENSE,NOTICE,THIRD-PARTY.md,
LICENSES/}` exigé en commentaire, **aucun script de stage**, et
`maintainer: Quantum` sans adresse assumé en commentaire.

1. Écrire le script de stage (modèle : `scripts/stage-linux-
   tarball.sh`, déjà testé avec faux binaires) : remplit `${STAGE}`,
   exporte `VERSION`/`NFPM_ARCH`, copie le bundle complet (étape 4
   incluse), **refuse** de packager si `usr/share/doc/yourcut/` est
   absent/incomplet ou contient un symlink — même garde que le
   tarball.
2. Trancher le mainteneur identifiable (nom + adresse) : décision
   Nlox/identité éditeur (porte A), plusieurs canaux deb/rpm
   l'exigent ; tant qu'elle n'est pas prise, deb/rpm restent hors
   promesse publique même si le stage marche.
3. Cohérence licence du manifeste : le champ `license:` de
   `nfpm.yaml` porte la même expression résumée que la metainfo —
   toute décision de l'étape 7 s'y applique aussi (et à
   `packaging/identity.json`).
4. Construire un vrai `.deb` et un vrai `.rpm` de test (nfpm
   épinglé), même avec binaires factices étiquetés comme tels pour
   le test de layout, puis avec les binaires réels à la release.

Preuve de clôture : script de stage + test négatif (bundle retiré →
refus) + listings `dpkg-deb -c` / `rpm -qlp` montrant binaires et
`/usr/share/doc/yourcut/` complet (voir §6).

## 6. Preuve artefact par canal (à chaque release)

Propriétaire : coordinateur release. Dépendances : 4 et 5.
Principe (skill preuves) : présent dans un script ≠ présent dans
l'installeur publié. Pour **chaque** canal, archiver le listing réel
de l'artefact **publié** (re-téléchargé, sha256 vérifié), daté, avec
version + commit, montrant le bundle complet lisible hors-ligne :

| Canal | Artefact | Listing à archiver | Chemin bundle attendu |
|---|---|---|---|
| Linux tarball | `.tar.*` release | `tar -tf` | `share/doc/yourcut/` |
| Flatpak | bundle/manifeste buildé | `flatpak build-export` + `ls` du `/app` ou listing du bundle | `/app/share/doc/yourcut/` |
| Linux deb/rpm | `.deb` + `.rpm` | `dpkg-deb -c`, `rpm -qlp` | `/usr/share/doc/yourcut/` |
| macOS DMG | `.dmg` | montage + `find YourCut.app/Contents/Resources` | `Contents/Resources/` |
| Windows MSI | `.msi` | extraction admin (`msiexec /a`) + `dir /s` ou listing WiX | dossier d'installation |

1. Vérifier dans chaque listing : `LICENSE`, `NOTICE`,
   `THIRD-PARTY.md`, `LICENSES/` entier (dont craft-libs étape 1),
   fichier about (étape 4), crédit exact « Based on YourCut AI by
   Quantum, created by Nlox » présent dans les textes embarqués.
2. Ouvrir un artefact par canal et lire les notices hors-ligne
   (pas seulement le listing) ; capture ou extraction d'un fichier
   à l'appui.
3. Brancher l'audit action-vs-commentaire : décider si
   `audit_installers` (zone P1) entre dans `packaging/validate.py`
   ou en CI — décision coordinateur, `packaging/` hors zone P1.
   `validate.py` refuse déjà un script sans bundle ; l'ajout
   distinguerait mention en commentaire et vraie copie.
4. GitHub Releases (canal actuel) : pré-release alpha non signée,
   résumé licence en tête des notes, aucun placeholder `<…>`,
   empreintes par plateforme, listing de chaque asset archivé
   (porte B). Les notes de la release de test v0.1.0-test encore au
   modèle sont à corriger avant tout partage (décision Nlox en
   attente, mémoire projet).

Preuve de clôture : 5 listings datés + sha256 des artefacts publiés
+ contrôle bundle coché canal par canal. Tout canal sans artefact
réel reste « non prouvé », écrit comme tel.

## 7. Metainfo store — décisions avant soumission

Propriétaire : Nlox (décision) + packaging (écriture). Dépendance :
aucune technique ; bloque porte A (2 cases) et porte B Flathub.

État audité P1 : 0 erreur, 4 avertissements assumés ; alpha, vente
interdite, crédit, base MIT-ou-Apache + OFL + moteurs séparés
divulgués en description. Restent deux décisions, pas des bugs :

1. **`project_license`** = `LicenseRef-YourCut-Permanent-No-Sale AND
   Apache-2.0` : résumé qui omet l'alternative MIT, les OFL-1.1 et
   les exceptions MPL-2.0 (divulgués en description + notices
   embarquées + commentaire XML). Options : garder le résumé en
   l'assumant canal par canal, ou ajouter au minimum `AND OFL-1.1
   AND MPL-2.0` si un store l'exige. Ne jamais déclarer plus
   permissif que la réalité. Appliquer la décision aux 3 endroits
   cohérents : metainfo, `packaging/identity.json`, `nfpm.yaml`.
2. **`metadata_license` CC0-1.0** : ne couvre que les métadonnées,
   pas le logiciel ni les captures — Nlox assume ou change avant
   store.
3. Compléter pour le canal visé : captures réelles datées du build
   distribué (aucune maquette), `content_rating` OARS honnête,
   validation par l'outil du canal (`appstreamcli validate` ou
   équivalent Flathub) sur le fichier rendu, permissions Flatpak
   justifiées (portails plutôt que `--filesystem=xdg-*`), politique
   de construction depuis les sources du canal vs stage de binaires
   pré-construits actuel.

Preuve de clôture : décision écrite datée pour les 2 points +
sortie de validation AppStream du canal + rendu de la fiche relu.

## 8. Checklist stores — les 3 portes, dans l'ordre

Référence : `packaging/STORES-CHECKLIST.md`. Ce plan ne coche
aucune case ; il dit qui peut cocher quoi, avec quelle preuve.

- **Porte A (bloquante, avant tout store)** — débloquée par les
  étapes 1 (notices forks), 2-3 (cargo-deny vert, exceptions), 4
  (notices par crate), 6 (bundle prouvé par artefact), 7 (metainfo,
  CC0, expression licence). Restent hors licence mais bloquants :
  nom (avis juriste ou risque accepté par écrit par Nlox —
  confusion YouCut/CapCut), titulaire/éditeur/compte développeur
  cohérents + mainteneur deb/rpm (§5.2), `app_id`/UpgradeCode/
  extensions figés, environnement Python sous-titres (PyAV/FFmpeg),
  écran À propos prouvé par capture dans les 3 modules, captures
  réelles, `content_rating`, prix gratuit et compatibilité
  IAP/don/pub avec l'interdiction de vente (juriste), politique de
  confidentialité + URL support, signature ou « non signé » assumé
  partout + SHA256 après gel vérifié après re-téléchargement.
- **Porte B (par canal, règles relues à la date de soumission)** —
  Flathub/AppStream (§7.3), Snap/deb/rpm (§5-6), Microsoft Store
  (identité éditeur, signature/MSIX, licence personnalisée,
  classification d'âge), Mac App Store (compte développeur payant =
  accord Nlox, sandbox, EULA vs licence maison), mobile seulement
  si app réelle, GitHub Releases (§6.4). Aucun canal ne se soumet
  sur la preuve d'un autre.
- **Porte C (après publication)** — surveillance du nom et procédure
  de plainte marque, plan de renommage testé (formats `.yourcut`
  lisibles, `app_id` = nouvelle app si imposé), chaque sync amont
  re-vérifie notices/marques/attributions/`MODIFICATIONS-CRAFT` et
  régénère `THIRD-PARTY.md` à chaque changement de lock (relance
  étapes 3-4-6), révision de la checklist à chaque changement de
  nom/licence/canal/modèle économique.

Règle de cochage : preuve datée archivée (§0.3) ou case ouverte ;
l'état « prouvé sur scripts » du 2026-12-21 ne vaut pas artefact.

## Bloquants et non-vérifié (au 2026-12-21)

- **cargo absent du PATH local** : étapes 3-4 impossibles sur cette
  machine en l'état ; surface CI ou machine équipée à choisir, quota
  Actions privé à vérifier avant de compter sur la CI.
- **Décisions Nlox en attente** : ATTRIBUTION craft-libs multi-
  révisions et `licenses/` amont (§1), mainteneur deb/rpm (§5),
  `project_license` résumé et CC0 (§7), notes release v0.1.0-test
  (§6.4), compte développeur Mac payant (porte B).
- **Juriste** : nom, licence maison vs stores, IAP/don/pub — aucune
  étape de ce plan ne remplace cet avis ; ce document n'en est pas un.
- **Non prouvé à ce jour** : aucun artefact réel listé (tarball de
  release, Flatpak, deb/rpm, DMG, MSI), aucun store contacté, aucune
  règle store relue à date, écran À propos non rendu, cargo-deny
  jamais vert archivé, notices par paquet non générées.
- **Risque d'écrasement** : arbre de travail très modifié par
  plusieurs équipes ; sans l'étape 0, les copies de l'étape 1 et les
  régénérations 3-4 peuvent entrer en collision avec du travail non
  commité sur les mêmes fichiers.
