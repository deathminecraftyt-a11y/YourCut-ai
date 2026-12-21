# Distribution et stores — YourCut AI by Quantum

> **Agent licence 5/5, 2026-12-21. Rapport de préparation, pas un avis
> juridique définitif.** Aucun commit, aucune release et aucun installeur
> n'ont été touchés pour ce document. Les formulations ci-dessous sont des
> propositions à valider (juriste pour le droit, Nlox pour le produit)
> avant publication. Ce document complète `docs/licence-relecture.md`
> (marque, couches de licence, portes stores) sans le répéter : ici,
> uniquement ce que la **distribution** doit afficher et prouver.

## 0. Périmètre lu et limites

Lu en texte : `packaging/README.md`, `packaging/identity.json`,
`packaging/linux/` (metainfo, nfpm), `packaging/flatpak/*.yml`,
`packaging/windows/yourcut.wxs`, `packaging/macos/Info.plist.in`,
`README.md`, `LICENSE`, `NOTICE`, `LICENSES/README.md`,
`docs/release-test-notes.md`, `docs/licence-relecture.md`.

Non vérifié ici : contenu réel des artefacts publiés, écran À propos
rendu dans l'app, scripts de build (lus ni exécutés), règles stores à la
date de soumission, registres de marques. Tout écart « à corriger »
ci-dessous est un écart **dans les fichiers lus**, à confirmer sur
l'artefact réel avant de le déclarer corrigé.

## 1. Mentions obligatoires — matrice par surface

Source des obligations : `LICENSE` §2 (crédit dans le logiciel pour toute
version modifiée et redistribuée), `NOTICE` (crédit + base Craft Apache-2.0
choisie dans MIT OU Apache-2.0, marques ArtCraft non utilisées comme
branding), Apache-2.0 §4 (texte de licence, NOTICE amont, modifications
signalées), OFL (texte par police). Le crédit exact, **en anglais tel
qu'écrit dans `LICENSE`**, est :

> Based on YourCut AI by Quantum, created by Nlox
> https://github.com/deathminecraftyt-a11y/YourCut-ai

Ne pas le traduire dans les surfaces légales : une traduction française
peut l'accompagner, jamais le remplacer, tant que `LICENSE` fait foi en
anglais (question langue/juridiction déjà ouverte dans la relecture).

| Surface | Doit contenir | État lu |
|---|---|---|
| Écran À propos (chaque module Montage/Effets/Audio) | Nom, version + commit, crédit exact + lien, « gratuit, vente interdite », accès hors-ligne aux textes `LICENSE`, `NOTICE`, `LICENSES/`, `THIRD-PARTY`, base Craft attribuée sans logo ArtCraft | **Non vérifié** (rendu non lu) |
| README dépôt | Alpha honnête, source-available (jamais « open source » seul), crédit, vente interdite, vidéos monétisables sans filigrane/crédit, base Craft MIT/Apache | Présent et bon ; écarts §2.2 |
| NOTICE embarqué | Crédit, interdiction de vente, base Craft, modifications indiquées | Présent à la racine ; embarquement inégal (§3) |
| Installeur (page licence / fichier livré) | `LICENSE` + `NOTICE` + `LICENSES/` + `THIRD-PARTY` installés et retrouvables après installation | Linux tarball : oui selon `packaging/README.md` ; MSI/Flatpak : **incomplet** (§3) |
| Notes de release | Alpha, non signé par plateforme, SHA256, source officielle unique, résumé licence en 4 lignes, limites connues | Modèle bon mais à placeholders ; résumé licence absent (§2.3) |
| Fiche store / AppStream | Nom exact, éditeur cohérent, licence déclarée sans surpromesse, captures réelles, confidentialité, support | Metainfo à corriger (§3.1) ; aucun store préparé |
| Vidéos exportées | **Rien** : aucun filigrane, aucun crédit imposé (`LICENSE` §1) | À ne jamais « corriger » par erreur |

Point d'attention rédactionnel : `LICENSE` §2 n'impose le crédit qu'aux
versions **modifiées et redistribuées**, alors que `NOTICE` le formule
plus largement. Pour la distribution officielle, afficher le crédit
partout quand même (c'est l'identité du produit) ; pour les forks, c'est
la formulation de `LICENSE` qui sera opposée — faire aligner les deux
textes par le juriste plutôt que d'élargir `NOTICE` en silence.

## 2. Textes à corriger — propositions prêtes à coller

### 2.1 Écran À propos (texte proposé, FR + crédit exact)

```text
YourCut AI by Quantum — version <X.Y.Z> (alpha, build <commit court>)
Créé par Nlox · Projet Quantum

Based on YourCut AI by Quantum, created by Nlox
https://github.com/deathminecraftyt-a11y/YourCut-ai

Logiciel gratuit, y compris pour un usage commercial. Vos vidéos vous
appartiennent : monétisation libre, aucun filigrane, aucun crédit imposé
dans les vidéos exportées. La vente du logiciel est interdite pour
toujours, même modifié ou renommé. Voir la licence complète.

Base technique : FilmCraft, EffectCraft et SoundCraft (ArtCraft Team),
modifiés pour YourCut, sous MIT ou Apache-2.0 au choix (YourCut choisit
Apache-2.0). Modifications listées dans MODIFICATIONS-CRAFT. Les noms
ArtCraft/Craft appartiennent à leurs titulaires ; aucune approbation
n'est impliquée. Moteurs externes éventuels (FFmpeg, MLT, Blender…) :
processus séparés, chacun sous sa propre licence.

[Licence YourCut] [NOTICE] [Licences tierces] [Code source]
```

Conditions : les quatre boutons ouvrent des textes **embarqués**
(fonctionnent hors-ligne, pas seulement un lien GitHub), présents dans
les trois modules, et la version/commit affichés sont ceux du binaire
réel. Ajouter, si vrai et seulement si vrai : « Aucune télémétrie » /
politique de confidentialité — ne jamais l'affirmer sans preuve.

### 2.2 README — écarts à corriger

Le README lu est globalement exemplaire (alpha honnête, pas de capture
maquette, source-available qualifié). À corriger ou revérifier :

1. **Aucune section téléchargement** : dès qu'une pré-release de test
   existe, ajouter le bloc §2.4 (non signé + SHA256 + source officielle)
   ou dire explicitement « aucun binaire public, sources seulement ».
   L'état intermédiaire actuel (« installeurs en cours », roadmap
   distribution) devient faux dès le premier asset publié.
2. **Affirmations datées à re-prouver avant chaque release** : « aucune
   capture dans ce README » (des captures existent dans `docs/captures/`),
   « écritures IA non branchées », « moteurs non prouvés ». Chaque phrase
   d'état doit porter sa date ou être revérifiée au moment de publier.
3. **Licence déclarée** : ajouter la ligne SPDX utilisée par le
   packaging (`LicenseRef-YourCut-Permanent-No-Sale AND Apache-2.0`) avec
   la réserve §3.5 : elle ne couvre ni MIT (choix alternatif Craft), ni
   OFL, ni les dépendances tierces — le README doit le dire pour ne pas
   laisser croire à une licence binaire complète.
4. **Attribution finale** : présente et conforme ; garder le crédit
   anglais exact + lien, ne pas le franciser.

### 2.3 Notes de release — ajouts au modèle existant

`docs/release-test-notes.md` est un bon modèle (non signé par plateforme,
SHA256, limites honnêtes, checklist). Manques à combler dans le texte
publié, pas seulement dans la checklist interne :

1. **Résumé licence en tête des notes** (proposition) :

```text
Licence : YourCut est source-available et gratuit, y compris
commercialement ; vos vidéos sont monétisables sans filigrane ni crédit
imposé. Vendre le logiciel est interdit pour toujours, même modifié ou
renommé. Base FilmCraft/EffectCraft/SoundCraft (ArtCraft) modifiée,
sous MIT ou Apache-2.0 ; notices complètes dans l'archive (LICENSE,
NOTICE, LICENSES/) et dans le dépôt.
```

2. **Collision de noms `SHA256SUMS`** : trois artefacts produisent chacun
   un fichier du même nom ; téléversés tels quels sur une même GitHub
   Release, ils se collisionnent ou s'écrasent. Nommer par plateforme
   (`SHA256SUMS-linux.txt`, `-windows.txt`, `-macos.txt`) **ou** publier
   un seul fichier consolidé — et aligner les commandes de vérification
   sur le nom réel. Même remarque pour `NON-SIGNE.txt` (deux plateformes).
3. **`NON-SIGNE.txt` aussi pour Linux** (ou phrase équivalente dans le
   tarball) : l'absence de signature y est réelle aussi.
4. **Configuration requise** par plateforme (OS minimum, architecture,
   espace disque, moteurs externes requis ou non) et **désinstallation /
   données restantes** : absents du modèle.
5. **Confidentialité/réseau** : dire ce que le binaire fait ou ne fait
   pas (télémétrie, appels réseau, MCP local stdio sans port) — seulement
   des faits prouvés sur ce build.
6. **Avertissements SmartScreen/Gatekeeper** : déjà prudents (« uniquement
   si l'empreinte correspond », source officielle unique) ; garder cet
   ordre — vérifier d'abord, contourner ensuite — et revérifier les
   libellés/chemins à chaque version d'OS citée. Ne jamais écrire
   « cliquez Exécuter quand même » sans la condition d'empreinte.
7. **Aucun placeholder `<…>` ne doit survivre** à la publication :
   version, commit complet, URL du run, empreintes, lancement réel ou
   « non vérifié ». C'est déjà la règle du modèle ; la transformer en
   contrôle bloquant (recherche de `<` dans le texte final).

### 2.4 Bloc téléchargement README / site (proposition)

```text
## Télécharger (alpha de test, non signée)

Les binaires de test sont publiés uniquement sur les Releases du dépôt
officiel : https://github.com/deathminecraftyt-a11y/YourCut-ai/releases
Ils ne sont signés sur aucune plateforme (pas d'Authenticode Windows, pas
de notarisation macOS, tarball Linux non signé) : Windows SmartScreen et
macOS Gatekeeper avertiront au premier lancement. Avant d'installer,
vérifiez l'empreinte SHA256 publiée dans les notes de la release ; si
elle ne correspond pas, n'installez pas. Ne téléchargez YourCut nulle
part ailleurs : toute copie vendue ou hébergée par un tiers n'est pas
autorisée par la licence.
```

Dernière phrase à faire valider : la redistribution **gratuite** est
autorisée par `LICENSE` §1, donc « hébergée par un tiers » n'est pas
interdit en soi ; la formulation défendable vise la vente et
l'usurpation d'identité officielle, pas tout miroir gratuit.

## 3. Packaging — écarts par canal (fichiers lus)

### 3.1 Linux AppStream (`*.metainfo.xml.in`)

- `<summary>Montage vidéo complet piloté par IA</summary>` surpromet pour
  une alpha dont le README dit l'inverse : passer à une formulation
  alpha (« Studio de montage alpha piloté par IA ») et aligner la
  description (elle annonce sous-titres/export sans réserve).
- Aucune `<screenshot>` : les stores AppStream (Flathub, GNOME Software)
  l'exigent en pratique ; n'ajouter que de vraies captures du build
  distribué, datées.
- `<content_rating type="oars-1.1"/>` vide : à remplir honnêtement ou à
  retirer selon les exigences du canal visé.
- `<provides>` ne déclare que `yourcut-montage` : Effets/Audio absents
  alors que le produit en compte trois — décider si l'app distribuée est
  un lanceur unique ou trois apps, et le refléter partout (Flatpak et
  MSI ne livrent aussi que Montage, voir ci-dessous).
- `<metadata_license>CC0-1.0</metadata_license>` : engage les métadonnées
  (textes, futures captures) en CC0 ; à assumer explicitement par Nlox
  ou à changer, surtout si des captures de marque y entrent.
- Développeur affiché « Quantum » sans créateur Nlox : cohérence à
  trancher avec le titulaire de licence et le futur compte store
  (relecture §1.3 point 7).

### 3.2 Flatpak (`packaging/flatpak/*.yml`)

- **Aucune licence installée** : le manifeste n'installe ni `LICENSE`, ni
  `NOTICE`, ni `LICENSES/`, ni `THIRD-PARTY` dans `/app/share/doc` ou
  équivalent. Bloquant pour Flathub comme pour la licence elle-même.
- Ne livre que `yourcut-montage` (+ CLI) : Effets/Audio absents sans que
  la fiche le dise.
- `finish-args` accorde `--filesystem=xdg-videos/music/pictures`, alors
  que `packaging/README.md` annonce « sans accès aux dossiers » :
  corriger l'un des deux ; pour Flathub, justifier chaque permission et
  préférer les portails (file chooser) à l'accès dossiers.
- Source `type: dir path: ../stage` (binaires pré-construits) : vérifier
  la politique du canal visé (Flathub attend en principe une construction
  depuis les sources ; un dépôt auto-hébergé a d'autres règles et
  d'autres coûts de confiance). Ne pas promettre « bientôt sur Flathub »
  avant cette vérification.
- Runtime `24.08` épinglé : prévoir la montée de version et son test.

### 3.3 Windows WiX (`packaging/windows/yourcut.wxs`)

- Ne livre que Montage + CLI + `NOTICE` : ni `LICENSE`, ni `LICENSES/`,
  ni `THIRD-PARTY`, ni Effets/Audio. L'utilisateur installé ne peut pas
  lire la licence complète hors-ligne.
- `WixUI_InstallDir` sans page licence : ajouter une page d'acceptation
  affichant au minimum le résumé §2.3 point 1 + renvoi au texte complet
  installé, ou documenter pourquoi non (question juriste : l'acceptation
  par clic change-t-elle l'opposabilité de l'interdiction de vente ?).
- `Manufacturer="Quantum"`, description sans « alpha » ni « non signé » :
  l'installeur lui-même ne peut pas avertir avant SmartScreen, mais les
  propriétés ARP (`ARPURLINFOABOUT` présent ; support/update absents) et
  le nom d'asset (`-non-signe`) doivent porter l'information.
- `UpgradeCode` propre et dossier `Quantum/YourCut` : conformes à la
  règle anti-réutilisation amont ; les figer définitivement (tout
  changement casse les mises à jour).

### 3.4 macOS (`packaging/macos/Info.plist.in`)

- Pas de `NSHumanReadableCopyright` : ajouter le copyright + crédit
  (visible dans « Lire les informations » et l'À propos système).
- L'UTI exportée revendique aussi l'extension `fcproj` (format amont)
  avec `LSHandlerRank=Owner`, alors que `identity.json` classe les
  anciens formats en « import seulement » : revendiquer la propriété
  d'un format tiers est l'inverse de la règle de marque du projet ;
  retirer `fcproj` des types exportés ou le déclarer en type importé.
- Exécutable unique `YourCut` vs trois modules : même décision qu'en
  §3.1 à refléter ici.
- Aucune description d'usage (caméra/micro/fichiers) : à ajouter le jour
  où une fonction les demande, sinon rejet/plantage silencieux en
  distribution signée ; à lister dès maintenant dans la checklist.
- Signature/notarisation absentes : le DMG de test doit contenir un
  `LISEZ-MOI` reprenant non-signé + SHA256 + crédit, pas seulement un
  `NON-SIGNE.txt` à côté de l'asset.

### 3.5 Licence déclarée dans les métadonnées

`LicenseRef-YourCut-Permanent-No-Sale AND Apache-2.0` (identity.json,
metainfo, nfpm) est incomplet comme description du binaire : il omet
l'alternative MIT de la base Craft, les OFL des polices, les exceptions
MPL-2.0/CDLA signalées dans `THIRD-PARTY.md` et les dépendances
transitives. Pistes à faire valider, sans trancher ici : expression SPDX
complète régénérée par l'outil d'inventaire à chaque release, ou champ
« licence personnalisée » pointant le texte intégral quand le canal le
permet. Ne jamais déclarer une licence plus permissive que la réalité
(risque d'allégation trompeuse symétrique du « open source » seul).

### 3.6 nfpm deb/rpm (`packaging/linux/nfpm.yaml`)

- `maintainer: Quantum` sans adresse : les dépôts deb/rpm attendent un
  mainteneur identifiable ; cohérence titulaire/éditeur à trancher.
- Description affirmant « Inclut les CLI headless et le serveur MCP
  local » : à prouver sur le contenu réel du paquet (le `contents` en
  arbre `${STAGE}/usr/share/` ne permet pas, à la lecture, de confirmer
  la présence des licences dans `/usr/share/doc/yourcut/`).
- Même réserve licence qu'en §3.5.

## 4. Non signé et SHA256 — procédure de distribution

État assumé et déjà bien documenté dans le modèle de release : aucun
certificat Authenticode, aucune notarisation Apple, tarball non signé.
Règles à tenir tant que c'est le cas :

1. **Le mot « non signé » partout où l'utilisateur décide** : titre de
   release, nom d'asset (`-non-signe`, déjà fait), bloc téléchargement,
   `NON-SIGNE.txt`/`LISEZ-MOI` dans chaque archive, fiche store le cas
   échéant. Jamais seulement dans une checklist interne.
2. **Empreinte après gel, jamais avant** : SHA256 calculé sur l'asset
   final téléversé ; toute reconstruction, même à code identique,
   invalide l'empreinte publiée. Publier empreinte + taille + commit +
   URL du run ensemble.
3. **Deux endroits, un seul fichier source de vérité** : fichier
   d'empreintes en asset (noms uniques par plateforme, §2.3) et copie
   dans les notes ; les deux générés depuis la même sortie, jamais
   retapés à la main.
4. **Limite honnête du SHA256** : il prouve l'intégrité par rapport à la
   page qui le publie, pas l'identité de l'éditeur — un compte GitHub
   compromis publierait asset et empreinte cohérents. Le dire en une
   phrase dans les notes ; envisager plus tard signature des empreintes
   ou attestations de provenance CI, et à terme certificats de signature
   (coût et identité du titulaire à arbitrer par Nlox, aucun achat sans
   son accord).
5. **Vérification post-publication** : re-télécharger chaque asset
   depuis la page publique et revérifier l'empreinte (déjà dans la
   checklist du modèle) ; archiver la preuve datée.
6. **Commandes de vérification testées** sur chaque OS avec les noms de
   fichiers réels (`sha256sum -c`, `shasum -a 256 -c`, `Get-FileHash`),
   y compris le cas « fichier d'empreintes dans un autre dossier ».
7. **Canal unique annoncé** : tant que les binaires ne sont pas signés,
   ne pas multiplier les miroirs officiels ; chaque canal ajouté est une
   surface d'usurpation à surveiller.

## 5. Checklist avant stores

Reprend les portes de `docs/licence-relecture.md` §4 en les rendant
opérationnelles par canal. Aucune case ne se coche sur déclaration :
preuve datée (capture, rapport, lien) ou case ouverte.

### Porte A — bloquante, avant tout store

- [ ] Nom : avis juriste ou risque accepté par écrit par Nlox pour le nom
      exact soumis (signaux YouCut/YourCut/CapCut : relecture §2).
- [ ] Titulaire, éditeur affiché et compte développeur cohérents
      (Nlox / Quantum / structure) sur tous les canaux.
- [ ] `app_id`, UpgradeCode, extensions `.yourcut*` figés en connaissance
      de cause : après publication, en changer = nouvelle app.
- [ ] Inventaire licences du binaire prouvé (cargo deny/about complet,
      pas seulement l'inventaire) et `THIRD-PARTY` embarqué partout (§3).
- [ ] Écran À propos conforme §2.1, prouvé par capture du build soumis.
- [ ] Prix gratuit partout, aucun IAP/don/publicité tant que le juriste
      n'a pas tranché leur compatibilité avec l'interdiction de vente.
- [ ] Politique de confidentialité publiée (même « aucune donnée
      collectée », si prouvé) et URL de support fonctionnelle.

### Porte B — par canal (relire les règles à la date de soumission)

- [ ] **Flathub / AppStream** : metainfo corrigée (§3.1), licences
      installées (§3.2), permissions justifiées/portails, politique de
      construction depuis les sources vérifiée, captures réelles.
- [ ] **Microsoft Store** : identité d'éditeur, signature via le store ou
      MSIX signé, champ licence personnalisée, classification d'âge,
      aucune marque tierce dans titre/mots-clés/captures.
- [ ] **Mac App Store** : compte développeur payant (accord Nlox),
      sandbox/entitlements, descriptions d'usage, EULA par défaut Apple
      vs licence maison (question juriste), nom disponible.
- [ ] **Google Play / App Store mobile** : seulement si une app mobile
      réelle existe ; politiques propriété intellectuelle et IA
      générative relues, section sécurité des données / étiquettes de
      confidentialité, risque de confusion YouCut maximal sur ce canal.
- [ ] **Snap / dépôts deb-rpm / site Quantum** : règles de nom et de
      licence du canal, mainteneur identifiable, canal de mise à jour
      propre (jamais celui de l'amont).
- [ ] **GitHub Releases** (canal actuel) : procédure §4 tenue, résumé
      licence §2.3, aucun placeholder, pré-release marquée comme telle.

### Porte C — après publication

- [ ] Surveillance du nom et procédure de réponse à plainte de marque
      (qui répond, délais, preuves de droits prêtes).
- [ ] Plan de renommage testé : formats `.yourcut` lisibles, redirections,
      migration d'`app_id` assumée comme nouvelle app si imposée.
- [ ] Chaque sync amont Craft : notices, marques et `MODIFICATIONS-CRAFT`
      revérifiés avant la release suivante.
- [ ] Révision de ce document à chaque changement de nom, licence, canal
      ou modèle économique.

## 6. Séquence recommandée (processus, pas droit)

1. Corriger les embarquements de licences (Flatpak, MSI, DMG) et la
   metainfo avant toute nouvelle pré-release présentée au public.
2. Publier les binaires de test uniquement via GitHub Releases, avec la
   procédure §4 et les textes §2 ; aucun store avant la porte A.
3. Faire trancher nom + titulaire + EULA stores par le juriste pendant
   que le renommage coûte encore peu.
4. N'annoncer un store que lorsque sa porte B est cochée avec preuves.

## 7. Non vérifié

Aucun artefact réel inspecté, aucun écran À propos rendu, aucun script
exécuté, aucune règle store relue à date, aucun registre de marques
consulté pour ce document. Les écarts §3 sont des écarts de fichiers de
packaging ; un script de staging peut déjà compenser certains d'entre
eux dans l'artefact final — à prouver artefact par artefact avant de
fermer chaque point.
