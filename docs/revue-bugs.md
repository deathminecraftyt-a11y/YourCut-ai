# YourCut — Revue adversariale du rapport QA Linux (critic-loop)

Date : 2026-12-21. Objet : `docs/captures-linux/RAPPORT-QA-LINUX.md`
(release v0.1.0-test, tarball `99f7d0c3…`) relu en auditeur hostile,
chaque bug confronté au code de `main` (HEAD `c1b67d3`) et aux captures.
Aucun code modifié, aucun commit : ceci est la liste des corrections
manquantes, priorisée, avec le test d'acceptation qui prouvera chacune.

## Verdict global

Le rapport prouve l'installation et les CLI, mais il **sous-diagnostique**
ses propres bugs (causes racines absentes), en **sur-déclare deux**
(n°5 langue, n°6 nom de projet : non prouvés / par conception) et
**manque les écarts les plus visibles sur ses propres captures**
(double barre de menus Montage, onglets tronqués, liens Discord
trompeurs, fenêtre Effets plus grande que l'écran). Tester la release
du matin sans dire que `main` a bougé depuis rend aussi la liste
partiellement périmée à la lecture.

## Les 9 bugs du rapport, rejugés

### 1. Thème clair Montage — CONFIRMÉ, mais mal diagnostiqué (P0)
Ce n'est pas « non persisté en headless ». Il y a **deux sources de
vérité** : la préférence `appearance.appearanceMode` et le *suite theme
store* (`craft/filmcraft/crates/ui-egui/src/appearance.rs` : les vieilles
prefs ne sont lues qu'**une fois**, comme graine d'un store vide ;
`follow_mode_pref` ne réagit qu'à un changement **après** le démarrage,
dans la GUI). Donc : éditer `preferences.json` après un premier
lancement ne peut rien changer (comportement du code, pas un hasard),
et un `prefs.set` headless écrit une valeur que la GUI n'honorera pas.
Le thème clair existe pourtant (`quantum-royal.json`, variantes
light/dark complètes) : c'est le câblage qui est cassé, pas le thème.
**Correction manquante** : une seule source — `prefs.set
appearance.appearanceMode` doit écrire dans le suite store (ou la pref
doit disparaître de l'API et des réglages), et l'aller-retour
headless → GUI doit être testé. Même question pour Effets/Audio,
non testés en clair.
*Acceptation* : `prefs.set light` en CLI, relancer la GUI, capture
claire différente du sombre (hash ≠), puis retour sombre prouvé.

### 2. Noms/versions internes — CONFIRMÉ, plus grave qu'annoncé (P0)
Les versions affichées sont celles des `Cargo.toml` amont
(filmcraft 0.21.1, effectcraft 0.27.1, soundcraft 0.21.0) : aucun
mécanisme ne les remplace par la version YourCut du packaging
(`scripts/stage-linux-tarball.sh` ne substitue que README/metainfo).
L'utilisateur ne peut donc **jamais** dire quelle version YourCut il
utilise, et un rapport de bug citera « 0.27.1 ». S'ajoutent, vus dans
le code et absents du rapport : le message d'erreur de démarrage
Effets qui envoie vers `github.com/storytold/effectcraft/issues`
(`craft/effectcraft/apps/effectcraft/src/main.rs:770`), le lien de doc
CLI Montage vers `storytold/filmcraft`, les variables
`EFFECTCRAFT_*`/`FILMCRAFT_*` dans les messages, l'extension projet
`.fcproj` (mime + « Untitled.fcproj » sur la capture 08), le dossier
de prefs `~/.local/share/filmcraft/`, la démo « EFFECTCRAFT »
(capture 07) et « FilmCraft – Demo Project ».
**Correction manquante** : injecter la version YourCut à la compilation
(env de build) dans les 3 apps + CLI, balayage des chaînes visibles
(noms, URLs, extensions, dossiers) avec liste blanche explicite de ce
qui reste amont (attribution licence dans À propos, pas dans l'usage).
*Acceptation* : `--version` des 6 binaires = version de la release ;
grep des chaînes amont dans les binaires livrés = liste blanche seule.

### 3. `yourcut-effets --help` → unknown option — CONFIRMÉ (P1)
`parse_args` (`craft/effectcraft/apps/effectcraft/src/main.rs:276`)
gère `--version` mais ni `--help` ni `-h`. C'est le premier réflexe
d'un utilisateur Linux et d'une IA : exit 1 sans usage est un échec
d'accueil. À vérifier aussi sur les 3 CLI (le rapport ne dit pas
lesquels répondent à quoi).
**Correction manquante** : `--help`/`-h` (usage, exit 0) sur les
6 binaires, testé en CI.
*Acceptation* : matrice 6 binaires × `--help`/`-h`/`--version`,
exit 0 et nom YourCut partout.

### 4. Titre tronqué à 640 px — CONFIRMÉ, cause racine trouvée (P1)
`graphics.newText` : `size` par défaut **100 px absolus**, position au
centre, quel que soit le format de séquence
(`craft/filmcraft/crates/engine/src/graphics.rs:1027`). Sur du
640×360 (et pire : un Short 1080×1920 ou du 720p), le titre déborde
par construction. Ce n'est pas un bug d'affichage, c'est un défaut
inadapté — et l'export le grave dans la vidéo sans avertissement.
**Correction manquante** : taille par défaut relative à la hauteur de
séquence (ex. ~9 % de H), et/ou avertissement quand le texte sort du
cadre. Même audit pour `graphics.newShape` (400×200 absolus).
*Acceptation* : titre par défaut entièrement dans le cadre en
640×360, 1280×720, 1080×1920, captures à l'appui.

### 5. UI en anglais — NON PROUVÉ tel quel (P1, retest obligatoire)
La machine QA a une locale vide/POSIX (`LANG=` non défini) et le défaut
est `interfaceLanguage: "system"` : l'anglais est alors le comportement
**attendu**, pas un bug. Le français existe : catalogue `fr.tsv`
(4 450 lignes) et langue offerte par défaut dans Montage
(`i18n.rs` : EN + FR hors feature), catalogue FR aussi côté Effets.
Le vrai inconnu, non testé : `LANG=fr_BE.UTF-8` donne-t-il une UI
française complète dans les 3 apps ? Audio est le suspect (pas de
catalogue fr visible dans `craft/soundcraft/crates/ui-egui/src/i18n/`).
**Correction manquante** : d'abord le retest en locale FR (captures
3 apps), puis combler les trous réels (probablement Audio + chaînes
non traduites), pas « traduire l'UI » en bloc.
*Acceptation* : captures FR des 3 apps en locale fr_BE, liste des
chaînes restées anglaises.

### 6. « QA-Linux » devenu « qa » — PAR CONCEPTION probable (P2)
`--save-as qa.fcproj` nomme le projet d'après le fichier : c'est le
comportement habituel des éditeurs. Le rapport ne dit pas quel nom il
attendait ni où « QA-Linux » avait été saisi. À trancher comme choix
produit, pas comme bug — sauf si le nom saisi à la création est écrasé
sans prévenir, ce qui reste à démontrer.
*Acceptation* : scénario écrit (créer nommé X, save-as Y, nom affiché
attendu) puis test.

### 7. Fenêtre Effets non maximisée + Discord — CONFIRMÉ, sous-estimé (P1)
La taille par défaut Effets est **1680×1020**
(`craft/effectcraft/apps/effectcraft/src/window.rs:26`) : plus grande
que l'écran QA 1600×1000, et que la plupart des portables (1366×768,
1536×864). Le repli produit la fenêtre décalée à bordures noires de la
capture 04. Sur l'appareil réel de Nlox, premier lancement = fenêtre
qui dépasse. Et le bouton « Discord » ne mène pas à un Discord :
`DISCORD` pointe vers le dépôt GitHub
(`crates/engine/src/home/links.rs`) — libellé trompeur, idem
« YourCut community ». Soit un vrai Discord existe, soit le bouton
s'appelle GitHub/Communauté.
**Correction manquante** : taille par défaut ≤ zone utile de l'écran
(maximisée au premier lancement sur petit écran), libellés de liens
honnêtes, vérification des 4 liens de l'accueil (ils pointent tous
vers le même dépôt).
*Acceptation* : premier lancement 1366×768 et 1600×1000 sans bordure
noire ni dépassement ; chaque lien cliqué mène où son libellé dit.

### 8. Warnings doublons + check de mise à jour — CONFIRMÉ, à creuser (P1)
Définitions dupliquées `edit.*` au lancement (Montage, Audio) : le
rapport les note sans dire si les raccourcis/menu fonctionnent quand
même — un doublon peut signifier commande morte ou double exécution
(annuler deux fois ?). Le check de mise à jour échoue « limite GitHub
atteinte » sur les 3 apps **au démarrage** : chaque lancement consomme
du quota API non authentifié et échoue en silence ou en bruit.
**Correction manquante** : zéro warning au lancement (test CI qui
capture stderr), check de MAJ désactivable, espacé (pas à chaque
lancement), et muet en cas d'échec réseau/quota.
*Acceptation* : lancement des 3 apps, stderr vide ; MAJ coupée par
réglage prouvée ; échec réseau sans message bloquant.

### 9. Notes de release au modèle — CONFIRMÉ, déjà en chantier (P0 avant partage)
`<version>`, `<sha>`, « rien n'est publié » sur une release publiée :
inacceptable à partager. Un générateur existe déjà
(`scripts/release-notes.py` + `scripts/test-release-notes.sh`, qui cite
ce défaut) : la correction manquante est de **régénérer les notes de
v0.1.0-test** (ou la prochaine) avec les vrais SHA et de vérifier la
page publique, pas d'écrire un nouvel outil.
*Acceptation* : page release relue, aucun `<…>`, SHA conformes aux assets.

## Bugs manqués par le rapport (vus sur ses captures / dans le code)

- **Double barre de menus Montage** (captures 01, 08) : « Import / Edit
  / Export » puis « File / Edit / Clip / Sequence… » — deux « Edit »,
  hiérarchie incompréhensible pour un débutant. P1.
- **Onglets tronqués** à 1600 px : « Proj… Me… Effe… Mar… Hist… »,
  « Audio M… » ; étiquette timeline « :00:00 » coupée à gauche,
  double étiquette « A1 », clip titre rouge bordeaux hors palette
  royale. Le rapport dit « sombre bleu royal » sans noter ces écarts. P2.
- **Accueil Montage vide** (capture 08) : aucun écran d'accueil
  (contrairement à Effets), juste « (no clips) / (no sequences) » et un
  bouton démo. Premier lancement Montage = page blanche technique. P1.
- **Audio hors charte** (capture 05) : verts/jaunes/rouges saturés,
  texte minuscule, piste « Verb » coupée en bas, « <ALL> » brut.
  Le style royal translucide n'y est pas. P2 (cohérence des 3 apps).
- **Installation** : README tarball en commandes manuelles, `~/.local/bin`
  absent du PATH non signalé à l'installation, `.desktop` en
  `Exec=yourcut-montage` (dépend du PATH) ; aucun test du lanceur
  graphique ni de la désinstallation. Pour le public visé, c'est le
  premier mur. P1.
- **697 Mo extraits** pour 3 apps : jamais questionné (poids des
  binaires, doublons de libs entre apps). P2.
- **Sécurité/robustesse non abordées** : ouverture d'un projet corrompu,
  média manquant, export vers dossier non inscriptible, deuxième
  lancement (verrou projet), fermeture avec modifications non sauvées.
  Aucun cas d'erreur testé. P1 pour la prochaine QA.

## Faiblesses de méthode du rapport (à corriger dans la prochaine QA)

1. **Cible périmée** : release du matin testée alors que `main` a reçu
   des correctifs depuis ; le rapport doit nommer le commit testé et
   revérifier chaque bug sur `main` avant de le lister.
2. **Captures 01/02/03 identiques** comptées comme 3 preuves : une
   seule capture + le hash suffit ; les renommer ECHEC ne crée pas
   d'évidence supplémentaire.
3. **Locale non consignée** → bug n°5 invalide en l'état (voir ci-dessus).
4. **SHA256SUMS partiellement vérifié** (2 lignes sur 3 non
   téléchargées) présenté dans « Installation prouvée » sans réserve
   en tête.
5. **Aucune interaction** (clics/clavier) : « GUI prouvés » signifie
   « fenêtre affichée », pas « utilisable ». Le rapport le dit en
   « Non vérifié », mais le titre de section sur-vend.
6. **Aucun test négatif** ni cas limite (projet corrompu, disque plein,
   média absent, très long projet, accents/emoji dans les titres —
   public français : « Été à Bruxelles 🎬 » doit être un cas de test).

## Ordre de correction recommandé

1. **P0** : notes de release réelles (n°9) ; version YourCut affichée
   partout + balayage chaînes amont (n°2) ; source unique du thème
   clair/sombre (n°1).
2. **P1** : `--help` 6 binaires (n°3) ; titre par défaut relatif
   (n°4) ; retest FR puis trous Audio (n°5) ; fenêtre Effets + libellés
   liens (n°7) ; warnings zéro + MAJ discrète (n°8) ; double menu et
   accueil Montage ; installation sans PATH ; cas d'erreur QA.
3. **P2** : nom de projet (n°6, décision produit) ; onglets tronqués,
   charte Audio, poids 697 Mo.

Chaque correction n'est « faite » qu'avec son test d'acceptation
ci-dessus exécuté sur l'artefact livré (pas seulement sur `main`),
capture ou sortie réelle à l'appui.
