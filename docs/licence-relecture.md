# Relecture licence et marque — YourCut AI by Quantum

> **Tâche 50, vague 5 — document de préparation, pas un avis juridique.**
> Aucune conclusion juridique définitive n'est tirée ici. Ce document
> recense des faits vérifiés dans le dépôt, des signaux publics datés,
> des questions ouvertes et des checklists pour un juriste et pour les
> stores. La décision finale (garder le nom, déposer une marque,
> publier sur un store) appartient à Nlox après avis professionnel.

Date de relecture : 2026-12-21.

## 0. Preuves et périmètre (evidence-based-completion)

### Lu dans le dépôt (preuves internes)

- `LICENSE` — « YourCut AI by Quantum License », version 1.0, 2026-12-20,
  avec carve-out Craft en tête et interdiction de vente (§3).
- `NOTICE` — notice composite : crédit YourCut obligatoire + base Craft
  sous Apache-2.0 choisie dans MIT OR Apache-2.0, marques ArtCraft
  non utilisées comme branding.
- `LICENSES/README.md` — les 3 couches (Craft MIT/Apache, code YourCut
  sans vente, moteurs séparés), copies de textes vérifiées par `cmp`
  le 2026-12-21 (vague 1 tâche 11, rapporté dans le fichier).
- `README.md` — présentation « source-available », vente interdite,
  crédit obligatoire dans le logiciel, aucun filigrane imposé.
- `docs/OBJECTIFS.md` — décision Craft d'abord, moteurs GPL/AGPL en
  processus séparés, risque de marque YourCut/YouCut déjà noté comme
  « accepté pour le projet, à réévaluer avant store ».
- `docs/MODIFICATIONS-CRAFT.md` — modifications Apache-2.0 §4b listées
  par lot, identité et style Quantum.
- `docs/AUDIT-CRAFT-SYNTHESE.md` — licences MIT OU Apache-2.0, marques
  ArtCraft exclues, ~1 000 dépendances par app à auditer, clause 3
  inopposable aux parties Apache/MIT (point déjà corrigé par le
  carve-out, à confirmer par un juriste).
- `packaging/identity.json` — `app_id`
  `io.github.deathminecraftyt_a11y.YourCut`, licence déclarée
  `LicenseRef-YourCut-Permanent-No-Sale AND Apache-2.0`, modules
  Montage/Effets/Audio, extensions `.yourcut*`.
- `docs/BILAN-RESTE-A-FAIRE.md` — tâche 50 = cette relecture ;
  tâches liées : 44 (cargo deny/about), 45 (installeurs), 46 (release).

### Signaux publics consultés le 2026-12-21 (recherche web, pas un registre officiel)

Ces résultats sont des indices à faire vérifier sur les registres
officiels (EUIPO, BOIP/Benelux, USPTO, OMPI), pas des preuves de droit :

1. **YouCut** est une application de montage vidéo établie sur Google
   Play (« YouCut - Video Editor & Maker », développeur
   SHANTANU PTE. LIMITED, 8,46 M d'avis affichés dans un résultat,
   mise à jour 9 nov. 2026) :
   <https://play.google.com/store/apps/details?id=com.camerasideas.trimmer&hl=en-gb&gl=pg>
2. Un document d'opposition USPTO (TTAB, déposé le 24/06/2026) cite
   la marque **YOUCUT** (forme stylisée), enregistrement US
   n° 6108062, classe 9 (logiciel d'édition audio/vidéo), titulaire
   Shantanu Pte. Limited, première utilisation 20/11/2019, et montre
   ce titulaire s'opposant à une marque tierce « YouOut » pour risque
   de confusion dans le même secteur :
   <https://ttabvue.uspto.gov/ttabvue/ttabvue-91308322-OPP-1.pdf>
3. Une app nommée exactement **« YourCut: MP3 & Video Editor »**
   existe déjà sur l'App Store (fournisseur Hoang Le minh, version 1.7
   datée 29 août dans le résultat) :
   <https://apps.apple.com/in/app/yourcut-mp3-video-editor/id6785911471>
4. **CAPCUT** est enregistré notamment comme marque de l'Union
   européenne n° 018255581 (classes 9, 41, 42) selon une décision
   OMPI D2022-3693, qui le décrit comme largement connu :
   <https://www.wipo.int/amc/en/domains/decisions/pdf/2022/d2022-3693.pdf>
5. Politique Google Play (propriété intellectuelle) : interdiction
   d'utiliser la marque d'autrui d'une manière susceptible de créer
   une confusion, suspension possible, plainte de marque par le
   titulaire ; documentation écrite d'autorisation à fournir en
   avance si un droit tiers est utilisé :
   <https://support.google.com/googleplay/android-developer/answer/9888072?hl=en-GB>
6. Les lignes directrices Apple 5.2.1 (rapportées par des sources
   secondaires consultées, à revérifier sur la page officielle Apple
   avant soumission) interdisent marques/copycat sans permission et
   exigent que l'app soit soumise par le titulaire ou licencié des
   droits.

### Non vérifié (explicitement)

- Aucune recherche d'antériorité officielle EUIPO/BOIP/USPTO/OMPI,
  aucune recherche phonétique/similitude par un professionnel.
- Statut, territoire, classes et renouvellements exacts des marques
  citées ; existence d'enregistrements « YourCut » ou « Quantum »
  dans les classes 9/41/42 en UE/Benelux.
- Disponibilité des noms de domaine, handles sociaux, noms de
  paquets (Flatpak, Snap, Microsoft Store, etc.).
- Conformité réelle de chaque fichier du fork (en-têtes, notices
  transitives) : tâche 44 (cargo deny/about) pas encore prouvée ici.
- Aucun store n'a été testé, aucun juriste consulté à ce stade.

## 1. Licence source-available YourCut vs Apache-2.0 Craft

### 1.1 Les 3 couches, telles qu'écrites aujourd'hui

| Couche | Contenu | Licence affichée | Vente par un tiers |
|---|---|---|---|
| 1. Base Craft | FilmCraft, EffectCraft, SoundCraft, craft-libs (ArtCraft Team), modifiés ou non | MIT **ou** Apache-2.0 au choix ; YourCut choisit Apache-2.0 | Les portions d'origine restent réutilisables, y compris commercialement, sous MIT/Apache — la licence YourCut ne peut pas retirer ces droits (dit honnêtement dans `LICENSES/README.md`) |
| 2. Code YourCut | Cerveau IA, projet JSON, journal, outils MCP `yourcut.*`, style Quantum, intégrations | Licence maison v1.0 : usage gratuit même commercial, vidéos monétisables sans crédit ni filigrane, modification et redistribution gratuite avec crédit dans le logiciel, **vente interdite pour toujours** même après fork/renommage | Interdite pour tout produit/service contenant ce code en tout ou partie (§3), sous réserve de la validité et de la portée de cette clause (question juriste) |
| 3. Moteurs séparés | Kdenlive/MLT, FFmpeg, Natron, Blender, Ardour, OBS, Whisper, etc. | Leurs licences propres (GPL/LGPL/AGPL ou autres), processus séparés, aucun code copié ni lié dans le binaire | Selon chaque licence ; la distribution groupée (installeur tout-en-un) change l'analyse — à faire valider moteur par moteur |

### 1.2 Ce que « source-available » veut dire ici, et ses effets pratiques

- Ce n'est **pas** une licence open source au sens OSI : la clause
  anti-vente restreint un usage commercial du logiciel lui-même.
  Ne jamais présenter YourCut comme « open source » sans qualifier :
  dire « source-available, gratuit, vente interdite » comme le fait
  déjà le README. Un juriste doit confirmer la formulation publique
  (risque d'allégation trompeuse si « open source » est utilisé seul).
- GitHub et les stores affichent des champs de licence pensés pour
  SPDX : `LicenseRef-YourCut-Permanent-No-Sale AND Apache-2.0`
  (déjà dans `packaging/identity.json`) est la piste actuelle ;
  vérifier comment chaque store/plateforme l'affiche et si un champ
  « licence personnalisée » avec texte complet est exigé.
- Les contributeurs externes : sans CLA ou DCO, un contributeur
  garde ses droits sur son apport ; la licence maison ne dit rien
  des contributions entrantes. À trancher avant d'accepter du code
  tiers (voir checklist juriste).

### 1.3 Tensions et zones grises à soumettre au juriste

Aucune n'est tranchée ici ; ce sont des questions, pas des réponses.

1. **Frontière couche 1 / couche 2 dans les fichiers mixtes.**
   Un fichier Craft modifié (identité, thème, ducking…) contient les
   deux couches. Le carve-out de tête de `LICENSE` dit que §3 vise le
   code YourCut et les produits qui le contiennent, sans restreindre
   MIT/Apache sur les portions Craft. Reste à valider : un tiers
   peut-il extraire les parties Craft d'un fichier mixte et les
   vendre sous Apache ? Comment marquer concrètement, fichier par
   fichier, ce qui est YourCut (en-têtes, `MODIFICATIONS-CRAFT.md`
   par lot suffit-il au regard d'Apache §4b « prominent notices ») ?
2. **Portée de §3 « tout produit ou service qui contient ce code ».**
   Hébergement payant, support payant, SaaS, formation, dons,
   publicité dans l'app, achats intégrés, « pay what you want »,
   frais de store : lesquels sont « vente » au sens du texte ?
   Le texte vise déjà location, abonnement, accès payant, hébergement
   et support « dont la valeur vient du logiciel », et exclut les
   vidéos produites et les prestations de montage réalisées avec
   l'outil. Les cas limites (don volontaire, sponsoring, modèle
   freemium d'un fork) ne sont pas écrits.
3. **Redistribution gratuite vs canaux payants par défaut.**
   Certains stores facturent le compte développeur ou prennent une
   commission même sur une app gratuite ; d'autres imposent leurs
   propres conditions de licence à l'utilisateur final (EULA Apple
   par défaut, par exemple). Compatibilité à vérifier canal par canal.
4. **Crédit obligatoire et clause marque (§2).** Le crédit
   « Based on YourCut AI by Quantum, created by Nlox » dans README,
   NOTICE, notices et écran À propos, interdiction d'impliquer une
   approbation Quantum, interdiction d'utiliser « YourCut AI » et
   « Quantum » comme marque d'une version modifiée sans permission
   écrite : portée et opposabilité à valider, surtout combinées à
   Apache §6 (aucun droit de marque accordé sur les marques du
   concédant, sauf usage descriptif raisonnable de l'origine).
5. **Terminaison et permanence (§4).** « Droits maintenus tant que
   les conditions sont respectées, fin immédiate en cas de
   violation » : pas de délai de régularisation, pas de clause de
   survie, pas de mention d'irrévocabilité pour les versions déjà
   publiées au-delà de cette phrase. Un juriste doit dire si c'est
   tenable et souhaitable (comparer Apache §3 brevets, absent ici).
6. **Brevets.** La licence maison ne contient ni concession ni
   clause de représailles brevet (contrairement à Apache-2.0 §3 pour
   la couche 1). Choix à confirmer en connaissance de cause.
7. **Titulaire et capacité.** « Copyright (c) 2026 Nlox / Quantum » :
   qui est le titulaire (personne physique, nom commercial,
   structure) ? Cohérence entre titulaire, compte développeur des
   stores, nom d'éditeur affiché (« Quantum » dans identity.json) et
   bénéficiaire d'un éventuel dépôt de marque. Droits moraux
   (Belgique/UE) et droit de la consommation si des utilisateurs
   paient un jour un service autour (même gratuit, mentions légales,
   RGPD si télémétrie/compte MCP).
8. **Droit applicable, langue, versioning.** Aucune juridiction,
   aucune langue faisant foi (texte en anglais, projet francophone),
   aucune règle de changement de licence pour les versions futures.
   À compléter ou à assumer explicitement.
9. **Garantie (§5).** « As is » sans garantie : limites légales
   éventuelles en UE/Belgique pour un logiciel distribué au public,
   même gratuit.
10. **Moteurs GPL/AGPL en processus séparés.** Le principe est posé
    partout (OBJECTIFS, LICENSES/README couche 3). Restent à valider
    par moteur : simple appel de processus vs liaison, scripts
    distribués (Blender bpy, Natron), installeur qui embarque le
    moteur, offre de code source correspondante, marques des moteurs
    dans l'interface et le marketing. Remotion (propriétaire,
    gratuit seulement pour petites équipes selon OBJECTIFS) doit
    rester optionnel et signalé.
11. **Polices OFL et assets.** Textes OFL copiés, nom réservé
    « Source » pour Noto Sans SC signalé dans LICENSES/README ;
    vérifier icônes, templates motion, sons/musiques de démo et
    tout asset tiers avec la même rigueur (inventaire + licence par
    asset) avant release.
12. **Dépendances transitives.** ~1 000 crates par app selon l'audit ;
    `THIRD-PARTY.md` par `cargo about` et blocage copyleft
    (tâche 44) sont des prérequis de distribution, pas des options.
    `craft/craft-libs-NOTICE.txt` manque encore tant que craft-libs
    n'est qu'une dépendance épinglée (noté dans LICENSES/README).

## 2. Risques de marque — « YourCut AI by Quantum »

### 2.1 Faits qui créent le risque (signaux du 2026-12-21, §0)

- **YouCut** : même secteur exact (montage vidéo grand public),
  nom phonétiquement et visuellement très proche de « YourCut »
  (une lettre), présence massive sur Google Play, marque US
  enregistrée classe 9 citée dans une opposition récente où le
  titulaire défend activement son signe contre « YouOut ». Cela ne
  prouve pas une contrefaçon de YourCut, mais c'est le signal le
  plus fort : antériorité, même public, même fonction, titulaire
  vigilant.
- **YourCut** déjà utilisé comme nom d'app de montage sur l'App
  Store par un tiers : risque de confusion dans les résultats de
  recherche des stores et d'indisponibilité du nom exact sur Apple,
  indépendamment du droit des marques.
- **CapCut** : marque UE enregistrée, notoriété élevée dans le
  montage mobile ; « *Cut » est un élément commun du secteur
  (CapCut, YouCut…), ce qui peut à la fois banaliser le suffixe et
  augmenter la confusion globale des noms en « Cut ». Seul un
  professionnel peut pondérer distinctivité et risque.
- **« AI »** est descriptif : il n'ajoute probablement pas de
  distinctivité propre. **« Quantum »** est un mot courant du
  secteur tech ; son usage comme marque ombrelle (Quantum AI,
  Wiki-AI, Quantum Search, YourCut) mérite sa propre recherche
  d'antériorité classes 9/41/42 avant tout dépôt ou investissement.
- **ArtCraft / FilmCraft / EffectCraft / SoundCraft** : marques des
  auteurs amont. Apache-2.0 §6 n'accorde aucun droit sur leurs noms
  hors description raisonnable de l'origine et reproduction du
  NOTICE. Le dépôt applique déjà la bonne ligne (retrait de
  l'interface et du branding, attribution factuelle dans NOTICE) ;
  à maintenir dans stores, captures, mots-clés et communication
  (ne pas se présenter comme « FilmCraft » ni laisser croire à une
  approbation ArtCraft). Même vigilance pour Adobe (Premiere Pro,
  After Effects, Pro Tools) : la copie d'interface des Craft est un
  risque déjà noté dans OBJECTIFS (« aucune action publique connue
  au 2026-12-21 ») ; ne pas aggraver par le marketing (« clone de
  Premiere », logos, icônes similaires).
- **Logo Y Nova Cut** : originalité à documenter (fichiers sources,
  date de création, pas de reprise d'un logo existant) ; recherche
  d'images similaires avant dépôt éventuel.
- **Identifiants techniques déjà engagés** : `app_id` GitHub-derived,
  extensions `.yourcut*`, binaires `yourcut-*`, dépôt
  `deathminecraftyt-a11y/YourCut-ai`. Un renommage tardif coûtera
  plus cher (migration d'`app_id` = nouvelle app sur les stores,
  perte des avis/notes, rupture des liens). C'est l'argument
  principal pour trancher le nom **avant** la première soumission
  store et avant toute campagne publique.

### 2.2 Scénarios (sans conclusion)

| Scénario | Déclencheur possible | Conséquence pratique |
|---|---|---|
| Aucune réaction | Usage gratuit, niche desktop/MCP, pas de store mobile grand public | Le nom survit, mais le risque reste latent et croît avec la visibilité |
| Plainte store (YouCut/YourCut tiers) | Soumission Google Play / App Store sous « YourCut » | Rejet, suspension ou renommage forcé, perte de la fiche et des avis ; procédure d'appel avec preuves de droits |
| Mise en demeure / opposition | Dépôt de marque « YourCut », campagne publique, domaine | Renommage sous contrainte, coûts, délais ; plus le produit est installé, plus c'est cher |
| Confusion utilisateurs | Recherches « yourcut » → app tierce, avis/support mal dirigés | Perte de trafic, réputation, support pollué, même sans litige |

### 2.3 Options à décider avec le juriste (pas tranchées ici)

1. Garder « YourCut AI by Quantum » en connaissance du risque
   (déjà l'état « accepté pour le projet » dans OBJECTIFS), avec
   différenciation renforcée : toujours la forme complète avec
   « by Quantum », logo distinct, aucun mot-clé « youcut/capcut »
   dans les fiches stores, mention de non-affiliation si conseillée.
2. Renommer avant les stores vers un nom recherché et disponible
   (antériorité + domaine + handles + stores vérifiés), en gardant
   « YourCut » comme nom de code interne transitoire.
3. Nom hybride : marque principale nouvelle et distinctive,
   « YourCut » seulement en descriptif secondaire, si le juriste le
   juge défendable.
4. Déposer une marque (Benelux/UE d'abord ?) sur le nom retenu et/ou
   « Quantum » dans les classes utiles, après recherche
   d'antériorité — coût et territoire à arbitrer, aucun achat sans
   accord explicite de Nlox.

Critères d'un éventuel nouveau nom : distinctif (pas seulement
descriptif + « Cut »), prononçable FR/EN, disponible en domaine et
stores, sans homophonie avec un acteur du montage, cohérent avec
l'écosystème Quantum, vérifié avant annonce publique.

## 3. Checklist juriste (à préparer avant le rendez-vous)

### Documents à fournir

- [ ] `LICENSE`, `NOTICE`, `LICENSES/README.md`, `README.md`,
  `docs/OBJECTIFS.md`, `docs/MODIFICATIONS-CRAFT.md`, ce document.
- [ ] Liste des couches et exemples de fichiers mixtes Craft/YourCut.
- [ ] Liste des moteurs séparés envisagés et mode d'intégration
  (appel, script, embarqué ou non) par moteur.
- [ ] Canaux de distribution visés (GitHub, site, stores desktop/
  mobile, MCP hébergé) et modèle économique exact (gratuit, dons,
  services, aucun paiement ?).
- [ ] Noms et logos candidats, territoires visés (Belgique, UE,
  monde), classes envisagées (9, 41, 42 à confirmer).
- [ ] Statut du titulaire (personne/structure), nom d'éditeur visé.

### Questions à poser (reprendre §1.3 et §2 en les numérotant)

- [ ] Validité et portée de la clause anti-vente §3, y compris
  hébergement/support/dons/IAP/publicité et forks renommés.
- [ ] Frontière Apache/licence maison dans les fichiers mixtes ;
  marquage suffisant (§4b, notices, en-têtes).
- [ ] Crédit obligatoire, clause marque §2, terminaison §4,
  brevets, garantie, droit applicable/langue, versioning.
- [ ] Contributions externes : CLA, DCO ou rien ; licence des
  templates/plugins tiers (`plugins/index.json` existe déjà).
- [ ] Recherche d'antériorité YourCut/YouCut/CapCut/Quantum
  (EUIPO, BOIP, USPTO, OMPI) et avis de risque écrit.
- [ ] Stratégie dépôt de marque : où, quoi (mot/logo), classes,
  budget, délais, surveillance.
- [ ] Interface type Adobe héritée des Craft : risque propre et
  mesures d'atténuation (noms d'effets, icônes, raccourcis,
  marketing comparatif).
- [ ] Mentions légales, RGPD/télémétrie, conditions d'usage du MCP
  hébergé, responsabilité des contenus générés par IA.
- [ ] Plan de renommage d'urgence : ce qu'il faut préserver
  (exports, formats `.yourcut`, redirections) si un store ou un
  titulaire impose un changement.

## 4. Checklist stores et distribution

À exécuter **avant** la première soumission, dans cet ordre ; chaque
case exige une preuve datée (capture, rapport, lien), pas une
déclaration.

### Porte 0 — décision nom (bloquante)

- [ ] Avis juriste reçu ou risque explicitement accepté par écrit
  par Nlox pour le nom exact soumis.
- [ ] Recherche du nom exact et des variantes proches sur chaque
  store visé (résultats datés archivés) ; aucun mot-clé tiers
  (YouCut, CapCut, Premiere…) dans titre, sous-titre, mots-clés,
  captures.
- [ ] Domaine, handles et `app_id` définitifs cohérents avec le nom
  retenu (un changement d'`app_id` après publication = nouvelle app).

### Porte 1 — licences du binaire distribué

- [ ] Tâche 44 prouvée : cargo deny/about en CI, `THIRD-PARTY.md`
  régénéré, blocage copyleft, rapport archivé par release.
- [ ] NOTICE composite + textes MIT/Apache/OFL embarqués dans
  l'installeur et accessibles dans l'app (écran À propos / licences),
  crédit YourCut présent, modifications Craft indiquées.
- [ ] Aucune marque ArtCraft/Adobe dans interface, icônes, captures,
  fiche store ; attribution factuelle uniquement.
- [ ] Moteurs séparés : pour chaque moteur embarqué ou téléchargé,
  licence, offre de sources si requise, marque respectée ;
  FFmpeg vérifié sans `--enable-nonfree` (déjà exigé dans OBJECTIFS).
- [ ] Assets (polices, icônes, templates, sons de démo) inventoriés
  avec licence par asset ; polices OFL non vendues seules, noms
  réservés respectés.

### Porte 2 — fiche et conformité store (par canal)

- [ ] Google Play : politique propriété intellectuelle relue à la
  date de soumission, titre ≤ limite en vigueur, aucune confusion
  avec YouCut, documentation de droits prête en cas de plainte,
  politique de confidentialité, section sécurité des données.
- [ ] Apple App Store : guideline 5.2 relue sur la page officielle,
  nom disponible, droits documentés, EULA (défaut ou personnalisé
  compatible avec la licence maison — question juriste), compte
  développeur au nom du titulaire/licencié.
- [ ] Microsoft Store / Flathub / Snap / autres : règles de nom,
  champ licence (SPDX `LicenseRef-… AND Apache-2.0` accepté ?),
  politique de marques du canal.
- [ ] GitHub Releases / site Quantum : licence affichée sans dire
  « open source » seul, SHA256, notes de version, lien NOTICE,
  canal de signalement d'atteinte aux droits.
- [ ] Prix : app gratuite partout si la clause anti-vente doit
  rester cohérente ; tout IAP/don/publicité validé par le juriste
  avant activation.

### Porte 3 — après publication

- [ ] Surveillance du nom (alertes stores/registres), procédure de
  réponse à une plainte de marque (qui répond, délais, preuves
  prêtes), plan de renommage testé sur les formats de projet.
- [ ] Sync upstream Craft (tâche 47) : nouvelles notices/marques
  amont revérifiées à chaque import, `MODIFICATIONS-CRAFT.md` à jour.
- [ ] Révision de ce document à chaque changement de nom, de
  licence, de canal ou de modèle économique.

## 5. Recommandation de séquence (processus, pas droit)

1. Ne pas soumettre aux stores mobiles sous « YourCut » avant la
   porte 0 ; les releases GitHub de test déjà autorisées par Nlox
   restent le canal à faible exposition relative.
2. Faire la recherche d'antériorité et l'avis juriste pendant que le
   produit est encore renommable à bas coût (avant `app_id` public,
   domaine et campagne).
3. Prouver la tâche 44 (licences transitives) avant toute release
   présentée comme publique.
4. Garder la formulation honnête actuelle : source-available,
   gratuit, vente interdite, base Craft MIT/Apache attribuée,
   moteurs séparés sous leurs licences.

## 6. Non vérifié et limites de cette relecture

- Aucun avis juridique, aucune recherche officielle d'antériorité,
  aucun contact avec les titulaires cités, aucun test de soumission
  store n'ont été faits pour ce document.
- Les signaux web du §0 datent du 2026-12-21 et peuvent être
  incomplets ou périmés ; les registres officiels font foi.
- L'état du code (en-têtes par fichier, notices embarquées, écran
  À propos) n'a pas été audité fichier par fichier ici ; seules les
  pièces listées au §0 ont été lues.

## 7. Complément T10a — relecture du 2026-12-21 (02:32 CET)

> Ajouté après relecture du présent document (404 lignes avant cet ajout)
> et vérification ponctuelle de `LICENSE` (v1.0, 2026-12-20, carve-out
> Craft et §3 anti-vente confirmés en tête de fichier) et de
> `THIRD-PARTY.md`. Toujours **aucune conclusion juridique** : faits
> datés et questions seulement. Aucun commit dans cette tâche.

### 7.1 Faits nouveaux depuis la rédaction (§0–§6)

- `THIRD-PARTY.md` existe désormais (2 842 lignes, généré le 2026-12-21
  par `scripts/licences.sh --inventory-only` depuis les `Cargo.lock`
  des 3 apps). Son en-tête dit honnêtement ce qu'il ne prouve pas :
  le lock donne noms/versions/sources, **pas les licences** ; la preuve
  reste `cargo deny check licenses sources` en mode complet.
- `scripts/licences.sh` et un `deny.toml` par app existent
  (`craft/filmcraft/`, `craft/effectcraft/`, `craft/soundcraft/` —
  présence vérifiée, contenu non audité ici).
- Exceptions non permissives déjà documentées dans `THIRD-PARTY.md` :
  crates MPL-2.0 tolérées nommément (`symphonia*`, `option-ext`,
  `webpki-roots`, `webpki-root-certs`, ces dernières aussi
  CDLA-Permissive-2.0 selon version), jamais en allow-list globale.
- Hors Cargo.lock, signalés dans `THIRD-PARTY.md` : polices OFL-1.1 et
  polices embarquées egui, portage SAM 2 Apache-2.0 (poids de modèle
  non inclus), moteurs externes en processus séparés.
- Conséquence pour §4 porte 1 : la case « tâche 44 prouvée » reste
  **non cochée** tant qu'une exécution complète de `scripts/licences.sh`
  (pas `--inventory-only`) n'a pas réussi sur les 3 apps avec rapport
  archivé. L'inventaire seul ne la coche pas.

### 7.2 Questions juriste supplémentaires (absentes de §1.3/§3)

- [ ] **Poids de modèles IA** (SAM 2, Whisper, futurs modèles de
  captions/effets) : licence des poids distincte du code, redistribution
  dans l'installeur vs téléchargement au premier lancement, usage
  commercial des sorties, mentions à afficher dans l'app.
- [ ] **Codecs et brevets** : export H.264/HEVC/AAC via FFmpeg —
  question des licences de brevets (pools) selon le mode de
  distribution (gratuit, stores, installeur embarquant FFmpeg),
  à faire trancher sans préjuger de la réponse.
- [ ] **Assets livrés avec l'app** : templates, presets, sons/musiques
  de démo, catalogues, exemples de shorts — inventaire par asset avec
  source et licence (y compris assets générés par IA : conditions du
  générateur, droits sur les sorties), avant toute release publique.
- [ ] **Collaboration / cloud / MCP hébergé** : si des projets
  utilisateurs transitent par un serveur Quantum, CGU, hébergement de
  contenus tiers, procédure de retrait sur notification, RGPD
  (responsable/sous-traitant), conservation des journaux MCP.
- [ ] **Déclarations stores liées à l'IA** : étiquetage de contenu
  généré, classification d'âge, politique « IA générative » de Google
  Play / Apple en vigueur à la soumission, en plus de la propriété
  intellectuelle déjà listée en porte 2.
- [ ] **Exceptions MPL-2.0/CDLA** (§7.1) : obligations concrètes en cas
  de modification de ces crates et de distribution du binaire ;
  faut-il les remplacer à terme ?
- [ ] **Nom d'éditeur et titulaire** : cohérence entre « Copyright (c)
  2026 Nlox / Quantum » (`LICENSE`), compte développeur des stores et
  bénéficiaire d'un éventuel dépôt de marque (prolonge §1.3 point 7).

### 7.3 Pièces à ajouter au dossier juriste (§3)

- [ ] `THIRD-PARTY.md` + les 3 `deny.toml` + sortie datée d'une
  exécution complète de `scripts/licences.sh` (à produire, cf. §7.1).
- [ ] Inventaire des poids de modèles et assets livrés (§7.2), avec
  licence par élément.
- [ ] Captures de l'écran À propos / licences tel que servi dans l'app
  (crédit §2, notices Craft, OFL) — preuve du rendu réel, pas du code.

### 7.4 Non vérifié dans ce complément

- Contenu des `deny.toml`, exécution complète de `scripts/licences.sh`,
  écran À propos réel, inventaires modèles/assets : non vérifiés ici.
- Aucun registre officiel de marques consulté ; §0 reste des signaux.
