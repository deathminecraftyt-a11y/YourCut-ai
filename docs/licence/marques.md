# Marques et nom — YourCut AI by Quantum

> **Agent 3/5 (marques/nom), 2026-12-21. Document de préparation, pas un
> avis juridique définitif.** Aucune conclusion de contrefaçon ou de
> disponibilité n'est tirée ici : seuls des faits vérifiés dans le dépôt,
> des signaux publics datés et des actions à décider (avec un juriste /
> conseil en marques pour la partie droit) sont recensés. Aucun commit
> dans cette tâche ; ce fichier est la seule zone écrite.

Complète `docs/licence-relecture.md` (§2 marques, §4 porte 0) par un grep
frais des interfaces et du packaging, le 2026-12-21.

## 0. Méthode et preuves

- Grep sur les fichiers suivis par git (`git grep -I -i`), motifs :
  `artcraft`, `filmcraft`, `effectcraft`, `soundcraft`,
  `storyteller|storytold`, `adobe`, `premiere`, `after effects`,
  `photoshop`, `audition`, `youcut` (hors `yourcut`), `capcut`.
- Lecture ciblée : `packaging/identity.json`, `packaging/validate.py`,
  `packaging/README.md`, `LICENSE`, `NOTICE`, `README.md`,
  `docs/MODIFICATIONS-CRAFT.md`, `docs/OBJECTIFS.md`,
  `docs/licence-relecture.md`, `build.rs`/`main.rs` des 3 apps Craft,
  menus/About, titres web/manifests, icônes (hash).
- `python3 packaging/validate.py` exécuté le 2026-12-21 : **OK**
  (« aucune marque amont visible » dans le périmètre du script, cf. §3.1).
- Recherche web le 2026-12-21 (signaux, pas registres officiels) : §2.
- Non vérifié : registres EUIPO/BOIP/USPTO/OMPI, rendu réel des écrans
  (captures), binaires compilés (chaînes embarquées), domaines/handles,
  disponibilité du nom sur chaque store. Voir §6.

## 1. Le nom « YourCut AI by Quantum »

### 1.1 Ce qui est engagé aujourd'hui

- Produit : **YourCut AI by Quantum**, éditeur « Quantum », créateur
  Nlox (`packaging/identity.json`, README, LICENSE, NOTICE).
- Identifiants déjà figés dans le packaging : `app_id`
  `io.github.deathminecraftyt_a11y.YourCut` (+ `.Montage/.Effets/.Audio`),
  binaires `yourcut-montage/effets/audio` (+ `-cli`), extensions
  `.yourcut`, `.yourcut-effets`, `.yourcut-audio`, MIME
  `application/x-yourcut-*`, UpgradeCode Windows propre, dépôt GitHub
  `deathminecraftyt-a11y/YourCut-ai`, logo « Y Nova Cut » blanc sur noir
  (`assets/logo/`).
- Titre store : « YourCut AI by Quantum » fait 21 caractères, sous la
  limite de 30 caractères rapportée pour Apple (guideline 2.3.7) et
  Google Play (politique Metadata) — la longueur n'est pas le problème,
  la proximité avec des noms existants l'est (§2).
- Décision déjà tracée : `docs/OBJECTIFS.md` l.208-209 — « risque de
  marque YourCut/YouCut accepté pour le projet, à réévaluer avant store
  ou commercialisation du logiciel ». Ce rapport est cette réévaluation
  préparatoire ; la décision reste à Nlox.
- Clause marque interne : `LICENSE` §2 interdit aux versions modifiées
  d'utiliser « YourCut AI » et « Quantum » comme marque sans permission
  écrite et d'impliquer une approbation Quantum. Cela protège le nom
  vis-à-vis des forks, mais ne crée aucun droit vis-à-vis des tiers
  antérieurs (YouCut, YourCut tiers) et suppose que Nlox détient
  lui-même les droits sur ces signes — à confirmer (§5).

### 1.2 Distinctivité (constat, pas avis)

- « YourCut » est descriptif/suggestif pour un logiciel de coupe vidéo
  (« your cut »), « AI » est descriptif, « Cut » est un élément commun du
  secteur (CapCut, YouCut…). La forme complète avec « by Quantum » et le
  logo Y Nova Cut différencient visuellement, mais l'élément dominant
  perçu risque de rester « YourCut ».
- « Quantum » est un mot courant du secteur tech, utilisé comme marque
  ombrelle (Quantum AI, Wiki-AI, Quantum Search, YourCut) : il mérite sa
  propre recherche d'antériorité avant tout dépôt ou campagne, faute de
  quoi un problème sur « Quantum » contaminerait tout l'écosystème.
- Conséquence pratique : même sans litige, la trouvabilité est faible
  (recherches « yourcut » → app tierce App Store ; « youcut » → acteur
  massif Google Play) et le support/les avis risquent d'être mal dirigés.

## 2. Risque YouCut / YourCut existants (signaux publics du 2026-12-21)

Signaux à faire vérifier sur les registres officiels ; ils ne prouvent
pas une contrefaçon, mais ils établissent antériorité, même secteur et
titulaire actif — les trois ingrédients d'un risque de confusion.

1. **YouCut — acteur majeur, même fonction exacte.** « YouCut - Video
   Editor & Maker » sur Google Play, développeur SHANTANU PTE. LIMITED,
   100 M+ téléchargements, ~8,5 M d'avis, mise à jour 9 nov. 2026 :
   <https://play.google.com/store/apps/details?id=com.camerasideas.trimmer&hl=fr>
   Différence avec « YourCut » : une seule lettre (« r »), prononciation
   quasi identique en anglais, même public (montage vidéo grand public,
   gratuit, sans filigrane — arguments aussi mis en avant par YourCut).
2. **Marque YOUCUT défendue activement.** Signal déjà recensé dans
   `docs/licence-relecture.md` §0 : opposition USPTO (TTAB, 24/06/2026)
   citant l'enregistrement US n° 6108062, classe 9 (logiciel d'édition
   audio/vidéo), titulaire Shantanu Pte. Limited, première utilisation
   20/11/2019, opposé à une marque tierce « YouOut » pour risque de
   confusion dans le même secteur. Un titulaire qui s'oppose à « YouOut »
   regardera vraisemblablement « YourCut » de près si le produit devient
   visible sur les stores mobiles.
3. **« YourCut » exact déjà pris sur l'App Store.** « YourCut : Éditeur
   MP3 et Vidéo » (fournisseur Hoang Le minh, version 1.7 du 29 août,
   achats intégrés), fonction montage audio/vidéo/photo :
   <https://apps.apple.com/ci/app/yourcut-%C3%A9diteur-mp3-et-vid%C3%A9o/id6785911471>
   Indépendamment du droit des marques : nom exact indisponible/confus
   dans la recherche Apple, et un tiers peut se plaindre d'une fiche
   « YourCut AI… » comme copie de son nom (guidelines 4.1/5.2.1, §4).
4. **CapCut — suffixe banalisé mais notoriété élevée.** Marque UE
   n° 018255581 (classes 9/41/42) selon le signal OMPI déjà cité dans
   `docs/licence-relecture.md` §0. « *Cut » seul est probablement faible,
   mais l'accumulation CapCut/YouCut/YourCut dans le même rayon augmente
   la confusion globale et affaiblit la distinctivité du nom retenu.
5. **Dans le dépôt**, `youcut` (hors `yourcut`) et `capcut` n'apparaissent
   que dans `docs/` (16 et 10 lignes, analyses de risque) : aucun usage
   marketing, aucun mot-clé store préparé avec ces marques. À garder
   ainsi (§5).

Scénarios (repris et précisés depuis `docs/licence-relecture.md` §2.2) :

| Scénario | Déclencheur | Conséquence pratique |
|---|---|---|
| Aucune réaction | Gratuit, niche desktop/MCP, pas de store mobile grand public | Nom conservé, risque latent croissant avec la visibilité |
| Plainte store | Soumission Google Play / App Store sous « YourCut » | Rejet, suspension ou renommage forcé, perte fiche/avis |
| Mise en demeure / opposition | Dépôt de marque « YourCut », campagne publique, domaine | Renommage sous contrainte ; coût croissant avec la base installée |
| Confusion utilisateurs | Recherches « yourcut/youcut » | Trafic, avis et support mal dirigés, même sans litige |

## 3. Marques ArtCraft / Adobe : retirées ? — réponse nuancée

**Non, pas complètement.** Le packaging racine et l'identité visible
principale sont propres, les icônes ont été remplacées en contenu, mais
des restes visibles subsistent dans les apps Craft (CLI, métadonnées
Windows, web, AppImage, démos). Dire « marques ArtCraft retirées »
(`docs/MODIFICATIONS-CRAFT.md` l.5) est donc **exagéré en l'état** et ne
doit pas être répété tel quel dans une fiche store ou un dossier juriste
avant le nettoyage du §5.

### 3.1 Propre (prouvé le 2026-12-21)

- **Packaging racine** (`packaging/`) : `validate.py` interdit
  `filmcraft|effectcraft|soundcraft|artcraft|storyteller|getartcraft|
  learning machines` dans `packaging/` + `scripts/*.sh` (hors noms
  internes `ci_binary` et extensions legacy d'import, expurgés avant
  scan) et vérifie produit/éditeur/app_id/binaires/MIME/desktop/
  AppStream/Flatpak/nfpm/plist/WiX. Exécution du 2026-12-21 : OK.
  Seules mentions : `ci_binary` internes (`identity.json`, jamais nom
  visible, renommés au staging) et le motif de contrôle lui-même.
- **Attribution légale** : `LICENSE`/`NOTICE`/`README.md` citent
  FilmCraft/EffectCraft/SoundCraft/ArtCraft de façon factuelle (base
  MIT/Apache, import du 2026-12-21) et `NOTICE` précise que les noms et
  logos ArtCraft sont des marques de leurs propriétaires, non utilisées
  comme branding YourCut. C'est l'usage descriptif attendu (Apache-2.0
  §6 : aucun droit de marque accordé hors description raisonnable de
  l'origine et reproduction du NOTICE) — à **conserver**, pas à retirer.
- **Menus About** : « About YourCut AI by Quantum » (Montage),
  « About YourCut AI — Effets... » (Effets), « About YourCut Audio »
  (Audio) dans les menus des 3 apps.
- **Icônes** : contenu remplacé par Y Nova Cut — ex. le PNG hicolor
  256 de Montage a le même hash MD5 que `assets/logo/yourcut-logo-256.png`
  (`2960fd90752156dac70618faa0e2654d`), le SVG porte le titre YourCut et
  l'attribution indique le remplacement de l'icône Craft amont. Restent
  les **noms de fichiers** legacy (`filmcraft.svg`,
  `ai.storyteller.filmcraft.png`, etc.) : invisibles pour l'utilisateur,
  mais à renommer un jour pour éviter toute fuite dans un installeur.
- **`yourcut/` + `assets/`** : aucune marque ArtCraft/Adobe en branding ;
  seules mentions Adobe/Premiere = 1 + 2 lignes techniques (refus des
  fichiers `.mogrt`, interchange non prouvé dans Premiere/Resolve).

### 3.2 Restes visibles ou semi-visibles (grep du 2026-12-21)

Volumes bruts (lignes, fichiers suivis) — l'essentiel est du code
interne, des docs et de l'attribution, **pas** de l'interface :
ArtCraft 643, FilmCraft 15 220, EffectCraft 16 904, SoundCraft 5 415,
storyteller/storytold 1 353, Adobe 315, Premiere 580, After Effects
~1 773, Photoshop/Audition/Illustrator 249. Chaînes entre guillemets
contenant Film/Effect/Sound/ArtCraft dans `craft/*/apps` + `crates` :
241 (film), 564 (effect), 49 (sound) — toutes ne sont pas affichées,
mais les exemples ci-dessous le sont ou peuvent l'être :

1. **Métadonnées Windows** : `build.rs` Montage et Effets posent encore
   `ProductName "FilmCraft"/"EffectCraft"` (+ Nightly),
   `FileDescription "FilmCraft video editor"` etc. et
   `LegalCopyright "Copyright (c) the FilmCraft contributors…"` ;
   Audio est déjà passé à `ProductName "YourCut Audio"`. Visible dans
   les propriétés du .exe, l'installeur, les listes de programmes.
2. **AppImage / desktop généré** : Effets écrit un `.desktop`
   `Name=EffectCraft`, `Icon=ai.storyteller.effectcraft` et attend
   `/opt/EffectCraft.AppImage` (`craft/effectcraft/apps/effectcraft/src/appimage.rs`) ;
   Montage a un équivalent dev (`dev_icon.rs`, `Name=FilmCraft`).
   Les `APP_ID` internes restent `ai.storyteller.*` (profils, chemins) :
   invisibles en usage normal, visibles en cas d'erreur, de chemin
   affiché ou d'inspection du paquet — et contraires à la règle
   `packaging/README.md` « ne jamais réutiliser un APP_ID amont » si un
   canal les expose.
3. **Web** : `<title>FilmCraft</title>`, `<title>EffectCraft</title>`,
   manifest PWA `name/short_name "EffectCraft"`, messages
   « FilmCraft/EffectCraft failed to start ». Le web est hors build par
   défaut (`docs/MODIFICATIONS-CRAFT.md`), mais tout déploiement web
   publierait ces marques en titre.
4. **CLI et messages** : aides et erreurs des CLI parlent encore de
   « EffectCraft headless CLI », « ArtCraft Launcher's Settings »,
   « FilmCraft's Settings › AI Integrations », « EffectCraft {} … commands »,
   variables `EFFECTCRAFT_*`. Les binaires visibles sont renommés
   `yourcut-*` au packaging, mais leur texte d'aide ne l'est pas.
5. **Audio** : `APP_NAME = "SoundCraft"`, `SoundCraftData`, chemins
   `Programs/ArtCraft/SoundCraft`, `/Applications/SoundCraft.app`,
   chaînes i18n « An open-source digital audio workstation from the
   ArtCraft team » / « Updated by ArtCraft Launcher » (traduites, donc
   affichables selon l'écran).
6. **Packaging Craft interne** : `craft/*/packaging/` (Flatpak
   `ai.storyteller.*.yml`, etc.) et dossiers `craft/*/assets/app-icon/`
   subsistent dans le dépôt. Non utilisés par le packaging racine, mais
   un build ou un tarball qui les embarquerait réintroduirait les
   marques amont ; à exclure explicitement des artefacts ou à supprimer.
7. **Démos PWA** : `yourcut/web/demo-projects.json` affiche
   `engine: "FilmCraft + FFmpeg"`, `"FilmCraft + EffectCraft"`,
   `"FilmCraft + SoundCraft"` — visible si la PWA montre le champ moteur.

### 3.3 Adobe (Premiere / After Effects / Photoshop / Audition)

- Aucun branding Adobe dans le packaging, le README ou l'identité ;
  dans `yourcut/` + `packaging/`, quasi rien (cf. §3.1).
- Dans `craft/`, les mentions sont massivement **descriptives de
  compatibilité** : import/export `.aep`/`.prproj`/PSD, rapports de
  pertes d'export (« After Effects keeps whole numbers »), scripting
  « After Effects-style », noms d'effets After Effects, menu
  « Adobe After Effects Project... », « Photoshop Layers... ».
  Nommer le format/logiciel cible pour décrire une interopérabilité est
  un usage référentiel courant ; le risque n'est pas le mot, c'est
  l'impression d'affiliation ou d'approbation.
- Risques réels à gérer, par ordre :
  1. **Marketing** : ne jamais dire « clone de Premiere/After Effects »,
     ne pas utiliser logos/icônes Adobe, ne pas mettre
     Premiere/After Effects/Photoshop en mots-clés, titre ou captures
     de fiche store.
  2. **Interface héritée** : les Craft reproduisent des arbres de menus
     et conventions type Adobe (déjà noté dans `docs/OBJECTIFS.md` /
     `docs/licence-relecture.md` : aucune action publique connue au
     2026-12-21). Le style Quantum et les noms Montage/Effets/Audio
     éloignent l'ensemble ; noms d'effets, icônes et raccourcis
     identiques restent le point à faire évaluer par un juriste si le
     produit devient grand public.
  3. **Libellés visibles** : « Adobe After Effects Project... » et
     « After Effects-style scripting » sont défendables comme
     descriptifs, mais un libellé neutre (« Projet After Effects (.aep)
     — format tiers » + mention de non-affiliation dans l'About/fiche)
     réduirait l'ambiguïté. Décision produit/juriste, pas tranchée ici.
- Même vigilance, moindre volume, pour les autres marques citées en
  compatibilité (Resolve/DaVinci, Pro Tools, Final Cut) : descriptif
  uniquement, jamais en argument de fiche store.

## 4. Risques stores (par canal)

Règles rapportées le 2026-12-21 (à relire sur les pages officielles à la
soumission) : Google Play interdit l'usage de la marque d'autrui d'une
manière susceptible de créer une confusion, suspension possible, plainte
du titulaire, documentation d'autorisation à fournir en avance si un
droit tiers est utilisé
(<https://support.google.com/googleplay/android-developer/answer/9888072?hl=fr>) ;
Apple, guidelines 2.3.7 (nom unique, pas de bourrage de marques, 30
caractères), 4.1 (pas d'icône/marque/nom d'un autre développeur sans
accord, copycat), 5.2.1 (contenu protégé seulement avec permission, pas
de nom/métadonnées trompeurs ou imitant une autre app, soumission par le
titulaire/licencié).

| Canal | Risque principal pour « YourCut » | Niveau relatif |
|---|---|---|
| Google Play | Plainte YouCut (même rayon, titulaire actif, 100 M+ installs) ; confusion de recherche | **Élevé** — ne pas soumettre avant porte 0 (§5) |
| App Store (iOS/macOS) | « YourCut » exact déjà présent (tiers) + copycat 4.1/5.2.1 ; nom possiblement refusé ou contesté | **Élevé** |
| Microsoft Store | Nom/marque contestables, métadonnées ProductName encore Film/EffectCraft dans les .exe | Moyen, aggravé par §3.2-1 |
| Flathub / Snap / AppImage | Règles de nom du canal, app_id GitHub-derived, restes `ai.storyteller.*` si packaging Craft embarqué | Moyen-faible si packaging racine seul |
| GitHub Releases / site Quantum | Pas de revue store ; risque marque classique seulement, exposition limitée en alpha | Faible relatif — canal actuel acceptable en connaissance de cause |
| MCP Quantum hébergé | Le nom devient un service public (classes 41/42) ; confusion et responsabilité accrues | Moyen, croît avec la publicité du service |

Points transverses : titre/sous-titre/mots-clés/captures sans aucune
marque tierce (YouCut, CapCut, Premiere, After Effects, FilmCraft…) ;
compte développeur au nom du titulaire réel des droits ; prix gratuit
cohérent avec la clause anti-vente (tout IAP/don/publicité = question
juriste préalable, cf. `docs/licence-relecture.md`) ; un changement
d'`app_id`/bundle après publication = nouvelle app (perte avis/notes) —
d'où l'ordre : décider le nom **avant** la première soumission.

## 5. Actions avant lancement (ordre recommandé)

### P0 — bloquant avant tout store mobile / campagne publique

- [ ] **Décision nom explicite de Nlox**, après avis : (a) garder
      « YourCut AI by Quantum » en acceptant le risque par écrit,
      (b) renommer avant les stores (YourCut = nom de code transitoire),
      (c) hybride : marque principale distinctive nouvelle, « YourCut »
      en descriptif secondaire seulement si un juriste le juge défendable.
- [ ] **Recherche d'antériorité professionnelle** : YourCut / YouCut /
      CapCut / Quantum, EUIPO + BOIP (Benelux) + USPTO + OMPI, classes
      9/41/42 à confirmer, recherche phonétique/similitude, avis écrit.
      Aucun achat/dépôt sans accord explicite de Nlox.
- [ ] **Nettoyer les restes visibles ArtCraft** (§3.2) : ProductName/
      FileDescription/LegalCopyright Montage+Effets, AppImage/desktop
      générés, titres web + manifest, aides/messages CLI, `APP_NAME`
      Audio et chaînes i18n « ArtCraft team/Launcher », champ `engine`
      des démos. Étendre `packaging/validate.py` (ou un scan CI dédié)
      aux chaînes visibles de `craft/*/apps` pour empêcher la rechute,
      en gardant l'attribution NOTICE/README intacte.
- [ ] **Corriger la formulation** « marques ArtCraft retirées » dans
      `docs/MODIFICATIONS-CRAFT.md` tant que le point précédent n'est
      pas prouvé par grep + captures.
- [ ] **Figer l'identité du canal** une fois le nom décidé : app_id/
      bundle, domaine, handles, nom d'éditeur, titulaire des droits
      (personne/structure) cohérents partout ; vérifier la disponibilité
      du nom exact et des variantes sur chaque store visé (preuves datées).

### P1 — avant release publique (desktop inclus)

- [ ] Renommer ou exclure des artefacts : `craft/*/packaging/`,
      fichiers d'icônes aux noms legacy, `ai.storyteller.*` résiduels
      (profils/chemins) ; prouver par inspection d'un installeur réel
      (chaînes, propriétés .exe, .desktop, About) — pas seulement le code.
- [ ] Captures réelles des 3 apps (titres de fenêtre, About, aides CLI,
      installeurs) relues pour marques tierces ; aucune capture de fiche
      store montrant Film/Effect/SoundCraft, Adobe ou un logo tiers.
- [ ] Fiche store : titre complet « YourCut AI by Quantum » si le nom est
      gardé (jamais « YourCut » seul), logo Y Nova Cut, aucun mot-clé
      tiers, mention de non-affiliation si conseillée, documentation de
      droits prête en cas de plainte (création du logo datée, sources,
      décisions, ce rapport).
- [ ] Logo : documenter l'originalité Y Nova Cut (sources, date,
      auteur) et faire une recherche d'images similaires avant dépôt.
- [ ] Si dépôt de marque : territoire (Benelux/UE d'abord ?), signe
      (mot et/ou logo), classes, budget et surveillance — après
      antériorité, jamais avant.
- [ ] Plan de renommage d'urgence : formats `.yourcut*` lisibles après
      renommage, redirections GitHub/site, migration app_id assumée
      comme nouvelle app si imposée.
- [ ] À chaque sync upstream Craft : revérifier notices et marques
      amont réintroduites (le grep de ce rapport comme test de non-régression).

### À ne pas faire

- Ne pas soumettre Google Play / App Store sous « YourCut » avant la
  décision P0 ; ne pas déposer « YourCut » en marque avant antériorité
  (un dépôt attire l'opposition du titulaire YouCut).
- Ne pas utiliser YouCut/CapCut/Premiere/After Effects/FilmCraft en
  mots-clés, titre, sous-titre, captures ou publicité comparative.
- Ne pas retirer l'attribution Craft de `NOTICE`/`LICENSES/` au nom du
  « nettoyage des marques » : c'est une obligation de licence, pas du
  branding.
- Ne pas présenter le produit comme affilié/approuvé par ArtCraft,
  Adobe, YouCut ou CapCut, ni comme « clone » d'un logiciel tiers.

## 6. Non vérifié et limites

- Aucun avis juridique, aucune recherche officielle d'antériorité,
  aucun contact avec les titulaires cités, aucun test de soumission
  store n'ont été faits pour ce rapport.
- Les signaux web du §2/§4 datent du 2026-12-21, viennent de résultats
  de recherche et de `docs/licence-relecture.md` ; les registres
  officiels et les pages de politiques des stores font foi.
- Le grep couvre le texte suivi par git, pas les binaires compilés ni
  le rendu réel : des marques peuvent subsister dans des chaînes
  générées, des assets binaires ou des écrans non capturés. La preuve
  finale = installeur réel inspecté + captures, avant lancement.
- Statut exact (territoire, classes, renouvellements) des marques
  YOUCUT/CAPCUT et existence d'enregistrements « YourCut »/« Quantum »
  en UE/Benelux : non vérifiés ici.
