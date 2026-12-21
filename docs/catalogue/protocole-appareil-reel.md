# Protocole de test sur appareil réel — YourCut AI by Quantum

Date : 2026-12-21. Périmètre : Android téléphone, tablette Android,
Windows, macOS et Linux. Ce document est un **protocole à exécuter**,
pas une preuve que ces tests ont déjà eu lieu.

## 1. Règle de preuve

Un test n'est « réussi » que si le rapport contient une preuve réelle :
capture ou courte vidéo d'écran, fichier exporté lisible, mesure datée,
message d'erreur exact ou journal expurgé. Un build vert, un émulateur,
une capture Linux en VM ou une simulation ne prouvent pas le
comportement sur l'appareil réel de Nlox.

Verdicts autorisés, un par ligne de test :

- **RÉUSSI** : action exercée sur l'appareil réel et preuve jointe.
- **ÉCHOUÉ** : action exercée, résultat différent de l'attendu, preuve
  jointe.
- **BLOQUÉ** : artefact absent, empreinte non vérifiable, compte non
  disponible, permission refusée par le système, moteur manquant ou
  autre obstacle nommé. Un blocage n'est jamais transformé en réussite.
- **NON TESTÉ** : ligne non exécutée. Dire pourquoi si elle était prévue.

État connu au moment de rédiger ce protocole, d'après les sources
locales du dépôt relues le 2026-12-21 :

- Linux x86_64 : tarball v0.1.0-test installé et lancé en VM Ubuntu
  24.04/Xvfb ; **pas encore prouvé sur un Linux physique avec écran,
  GPU, audio et clics réels**.
- macOS arm64 : DMG non signé produit ; lancement sur Mac réel **non
  vérifié**.
- Windows x86_64 : MSI non signé rapporté construit côté coordinateur,
  mais asset et empreinte SHA256 **non retrouvés dans les sources
  locales relues** ; installation Windows réelle **non vérifiée**.
- Android téléphone/tablette : interface réelle **non prouvée** et aucun
  APK/AAB de test n'est identifié dans les sources relues. Tant que le
  coordinateur ne fournit pas un artefact Android nommé, versionné et
  accompagné de son empreinte, le verdict Android est **BLOQUÉ — pas
  d'artefact à tester**, pas « probablement compatible ».

## 2. Sécurité et secrets — arrêt immédiat

Ne jamais demander, saisir dans un rapport, photographier ou envoyer :

- mot de passe, code SMS/e-mail, code d'authentification à deux
  facteurs, clé API, jeton, cookie, QR d'appairage complet, phrase de
  récupération ;
- adresse e-mail complète si elle n'est pas nécessaire au diagnostic,
  numéro de téléphone, adresse postale, identifiant d'appareil, numéro
  de série, IMEI, adresse MAC/IP publique ;
- contenu personnel d'un projet. Utiliser uniquement les médias de test
  synthétiques ou libres décrits au §4.

Si YourCut ou une page de connexion demande un secret dans un endroit
inattendu, un paiement, l'installation d'un certificat, la désactivation
définitive d'une protection système ou une permission sans rapport avec
le montage : **arrêter**, capturer l'écran après masquage des données
personnelles, noter l'étape exacte et rapporter **BLOQUÉ/ÉCHOUÉ**.
La connexion à un compte, si elle est testée, se fait uniquement par
Nlox lui-même sur la page officielle Quantum ouverte par l'application ;
le testeur ne dicte ni ne recopie aucun secret.

Autres arrêts immédiats :

- empreinte SHA256 différente de celle fournie par le coordinateur ;
- artefact reçu d'une source autre que celle annoncée par le
  coordinateur ;
- demande d'effacer des données, de formater, de rooter/jailbreaker ou
  de contourner une protection ;
- perte ou modification d'un fichier personnel ;
- chauffe anormale, batterie qui gonfle, odeur, écran qui clignote de
  façon matérielle ou redémarrages répétés de l'appareil ;
- export qui écrase un fichier existant sans avertissement.

## 3. Identification obligatoire avant de commencer

Le coordinateur remplit cette fiche avant d'envoyer quoi que ce soit à
Nlox. Un champ inconnu reste « inconnu » ; il ne doit pas être deviné.

| Champ | Valeur à fournir |
|---|---|
| Date et heure du test (Europe/Brussels) | |
| Plateforme et architecture | Android arm64 / Windows x86_64 / macOS arm64 ou Intel / Linux x86_64 ou autre |
| Nom exact de l'artefact | |
| Version affichée attendue | |
| Commit ou identifiant de build | |
| Source officielle de téléchargement | |
| Taille attendue de l'artefact | |
| SHA256 attendu | |
| Signé ou non signé | |
| Moteurs externes requis et versions attendues | |
| Projet/médias de test fournis | |
| Mode testé | local seul, compte seul, ou les deux |
| Limites connues annoncées avant le test | |

Sur l'appareil, noter seulement les informations non sensibles :

- modèle commercial de l'appareil, par exemple « tablette Android » et
  sa taille d'écran approximative ; pas de numéro de série ;
- version du système d'exploitation ;
- RAM et stockage libre approximatifs si l'appareil les affiche ;
- orientation et taille d'affichage utilisées ;
- présence d'un clavier, d'une souris, d'un stylet ou d'écouteurs ;
- niveau de batterie au début et à la fin, appareil branché ou non ;
- connexion utilisée : Wi-Fi, données mobiles ou mode avion.

## 4. Kit de test sans données personnelles

Le coordinateur fournit un petit kit identique pour toutes les
plateformes, avec empreintes SHA256. Le kit ne contient aucune voix,
visage ou média personnel de Nlox.

Contenu minimal recommandé :

1. `test-vertical-1080x1920.mp4` : 15 à 30 s, 30 images/s, mire de
   couleurs, compteur de secondes visible, bip sonore synchronisé au
   changement de seconde.
2. `test-horizontal-1920x1080.mp4` : 15 à 30 s, même principe.
3. `test-voix.wav` : phrase synthétique ou enregistrement libre de
   droits, niveau constant, début et fin nets.
4. `test-musique.wav` : boucle libre de droits, niveau différent de la
   voix pour vérifier le ducking ou le réglage manuel.
5. `test-image.png` : image avec texte fin, transparence si supportée,
   coins marqués pour voir un recadrage involontaire.
6. `test-sous-titres.srt` : au moins 4 sous-titres courts, dont un avec
   accents français et un sur deux lignes.
7. Un fichier volontairement invalide, par exemple un texte renommé en
   `.mp4`, pour vérifier le message d'erreur sans crash.
8. Si le format projet est disponible : un projet de référence
   `protocole-appareil-reel` ouvrable sans média manquant.

Avant le test, copier le kit dans un dossier neuf. Ne jamais tester sur
l'unique copie d'un projet important. Garder les originaux intacts :
l'import ne doit ni les déplacer, ni les renommer, ni les modifier.

## 5. Matrice minimale d'appareils

Chaque plateforme reçoit son propre rapport. Ne pas fusionner les
verdicts : « réussi sur Linux » ne dit rien de Windows ou d'Android.

| Cible | Installation à tester | Points spécifiques |
|---|---|---|
| Téléphone Android de Nlox | Artefact fourni par le coordinateur uniquement | portrait/paysage, tactile, permissions médias, arrière-plan, reprise |
| Tablette Android de Nlox | Même artefact si compatible, sinon artefact tablette nommé | grand écran, paysage, clavier/stylet si disponibles, fenêtrage |
| Windows | MSI ou artefact nommé par le coordinateur | SmartScreen si non signé, raccourcis, désinstallation, association de fichiers si annoncée |
| macOS | DMG ou artefact nommé par le coordinateur | Gatekeeper si non signé, Apple Silicon/Intel, permissions fichiers/micro |
| Linux physique | Tarball/paquet nommé par le coordinateur | session X11/Wayland, GPU/audio réels, dépendances, lanceur |

Si Nlox n'a pas accès à une plateforme, écrire **NON TESTÉ — appareil
non disponible**. Ne pas demander d'acheter, d'emprunter un compte ou de
partager un appareil personnel pour compléter la matrice.

## 6. Préparation

1. Brancher l'appareil ou partir avec une batterie suffisante ; noter le
   niveau.
2. Vérifier qu'il reste assez de stockage pour l'installation, le kit,
   les caches et au moins deux exports. Noter l'espace libre approximatif.
3. Fermer les applications lourdes non nécessaires. Ne pas désactiver
   l'antivirus, Gatekeeper, SmartScreen ou Play Protect de façon
   permanente.
4. Régler l'heure automatique si elle ne l'est pas ; les journaux et
   certificats en dépendent.
5. Préparer un dossier de preuves nommé par exemple
   `yourcut-test-AAAA-MM-JJ-plateforme/` avec sous-dossiers
   `captures/`, `exports/`, `journaux-expurges/` et le rapport.
6. Activer l'enregistrement d'écran seulement si Nlox est d'accord et si
   aucune notification personnelle ne peut apparaître. Sinon, captures
   ponctuelles après masquage.
7. Noter l'état initial : YourCut absent, ancienne version présente, ou
   déjà installé. Une mise à jour et une première installation sont deux
   tests différents.

## 7. Installation et intégrité

### 7.1 Vérifier l'empreinte avant d'exécuter

Comparer l'empreinte calculée sur l'appareil de test avec celle fournie
par le coordinateur. Si elles diffèrent : ne pas installer, garder le
nom du fichier, sa taille et les deux empreintes, verdict **BLOQUÉ**.

- Linux, dans le dossier de téléchargement : `sha256sum <fichier>`.
- macOS, dans le dossier de téléchargement : `shasum -a 256 <fichier>`.
- Windows PowerShell :
  `Get-FileHash .\<fichier> -Algorithm SHA256`.
- Android : ne pas installer une application inconnue de calcul
  d'empreinte pour ce test. Si l'outil déjà présent sur l'appareil ne
  permet pas de vérifier le SHA256, le coordinateur doit fournir une
  autre preuve d'intégrité vérifiable avant installation ; sinon
  verdict **BLOQUÉ — intégrité non vérifiable sur l'appareil**.

### 7.2 Installer

Noter pour chaque plateforme : heure de début, heure de fin, écrans
d'avertissement exacts, permissions demandées, choix faits, espace
occupé si affiché, succès ou message d'erreur complet.

- **Android/tablette** : installer uniquement l'artefact fourni.
  Noter si le système demande d'autoriser l'installation depuis cette
  source, si Play Protect avertit, et si l'application apparaît avec le
  bon nom et le bon logo. Ne pas accorder « accès à tous les fichiers »,
  contacts, SMS, localisation ou microphone si l'étape ne les exige pas.
- **Windows** : lancer le MSI seulement après vérification SHA256.
  Si SmartScreen apparaît pour un MSI non signé annoncé comme tel,
  capturer le texte, puis utiliser « Informations complémentaires » /
  « Exécuter quand même » uniquement si l'empreinte correspond.
  Vérifier menu Démarrer, raccourci bureau si proposé, entrée de
  désinstallation et version affichée.
- **macOS** : ouvrir le DMG seulement après vérification SHA256.
  Si Gatekeeper bloque un DMG non signé annoncé comme tel, capturer le
  message ; passer par Réglages Système > Confidentialité et sécurité >
  « Ouvrir quand même » uniquement si l'empreinte correspond. Noter si
  l'application se lance depuis Applications et si elle demande
  l'accès aux dossiers, au micro ou à l'enregistrement d'écran.
- **Linux physique** : suivre uniquement les instructions fournies avec
  l'artefact. Noter distribution, version, session X11 ou Wayland,
  bibliothèques manquantes éventuelles, création du lanceur et droits
  demandés. Une demande `sudo` inattendue est un blocage à expliquer,
  pas un réflexe.

Critère de réussite : installation terminée sans contournement non
annoncé, application identifiable, version conforme à la fiche du §3,
aucune permission excessive accordée.

### 7.3 Désinstallation et réinstallation

À faire seulement après les tests principaux, ou sur une copie de
projet sans importance :

1. Exporter ou copier le projet de test hors de l'application.
2. Désinstaller par la voie normale du système.
3. Vérifier ce qui reste : raccourcis, dossiers, caches, projets.
   Noter précisément, sans effacer manuellement des dossiers système.
4. Réinstaller le même artefact vérifié.
5. Rouvrir le projet de test copié et vérifier médias, timeline et
   export court.

Critère : la désinstallation ne supprime pas les médias originaux ni
les exports hors application ; la réinstallation ne crée pas un compte,
une permission ou une perte de projet surprise. Si des données restent,
le rapport dit lesquelles et si l'interface l'avait annoncé.

## 8. Premier lancement — local d'abord, compte ensuite

### 8.1 Lancement à froid

1. Redémarrer l'appareil si c'est raisonnable, ou au minimum fermer
   complètement YourCut.
2. Chronométrer du toucher/clic sur l'icône jusqu'à l'écran utilisable.
   Faire trois lancements à froid si possible et noter les trois temps,
   pas seulement le meilleur.
3. Capturer le premier écran : nom, logo, langue, thème clair/sombre,
   boutons visibles, texte coupé ou chevauché.
4. Vérifier qu'aucun écran blanc/noir persistant, aucune boucle de
   chargement et aucun crash ne survient. Noter le temps avant de
   déclarer un blocage ; ne pas toucher partout au hasard.

### 8.2 Mode local sans compte

Le montage local de base doit être testé **avant** toute connexion.

1. Choisir « continuer sans compte », « local » ou l'équivalent si
   proposé. Si aucun mode local n'existe, le noter comme résultat, pas
   comme une faute de manipulation.
2. Créer un projet neuf nommé `protocole-appareil-reel`.
3. Fermer puis rouvrir l'application ; le projet doit être retrouvé ou
   son emplacement clairement indiqué.
4. Couper le réseau (mode avion sur Android/tablette, Wi-Fi coupé sur
   ordinateur si acceptable) et rouvrir le projet : import local,
   lecture et export court doivent rester possibles si le mode local
   est annoncé hors ligne. Toute fonction cloud indisponible doit le
   dire proprement, sans perte du projet.
5. Rétablir le réseau après ce sous-test.

Critère : aucun compte, aucun paiement et aucune clé API ne sont exigés
pour créer, rouvrir et exporter le projet local de test, sauf si le
coordinateur a annoncé explicitement le contraire avant le test.

### 8.3 Compte Quantum, seulement si annoncé prêt

Ne tester le compte que si le coordinateur déclare la connexion réelle
prête pour cet artefact. Le branchement au MCP Quantum unique ne doit
pas être supposé disponible dans une alpha.

1. Depuis YourCut, ouvrir la connexion. Vérifier que la page ouverte est
   bien la page officielle attendue et que l'application explique les
   autorisations demandées en français clair.
2. Nlox saisit lui-même ses identifiants sur cette page. Aucun secret
   n'est dicté, capturé ou écrit dans le rapport.
3. Après connexion, capturer seulement l'état « connecté » et le nom
   d'affichage si nécessaire, en masquant l'adresse e-mail.
4. Fermer et rouvrir YourCut : l'état de session doit être cohérent.
5. Tester la déconnexion. Après déconnexion, le projet local doit rester
   ouvrable et aucune action cloud ne doit continuer en silence.
6. Si une approbation d'action IA est proposée, vérifier qu'elle montre
   l'action exacte, l'appareil concerné et un refus aussi facile que
   l'acceptation. Refuser une première demande de test : rien ne doit
   être appliqué. N'accepter qu'un plan de test réversible et annoncé.

Critère : pas de page ressemblante, pas de secret demandé par YourCut
lui-même hors page officielle, scopes compréhensibles, déconnexion
effective, mode local toujours utilisable.

## 9. Import des médias

Importer un par un, puis en sélection multiple si l'interface le permet :

1. Vidéo verticale, vidéo horizontale, voix, musique, image,
   sous-titres.
2. Pour chaque média : nom affiché, durée, résolution ou fréquence
   d'échantillonnage si affichées, miniature, forme d'onde audio,
   lecture dans l'aperçu.
3. Vérifier que les originaux du kit sont inchangés après import :
   même nom, même taille, toujours au même endroit. Le coordinateur
   peut comparer les empreintes du kit avant/après si les fichiers sont
   récupérables.
4. Importer le fichier invalide : message clair, pas de crash, projet
   toujours utilisable.
5. Refuser une permission média/microphone si elle est demandée, puis
   réessayer : l'application doit expliquer la conséquence et proposer
   un réglage, pas boucler.
6. Sur Android/tablette, tester l'import depuis le sélecteur système.
   Sur ordinateur, tester glisser-déposer et sélecteur de fichiers si
   les deux sont annoncés.
7. Fermer/rouvrir le projet : aucun média « manquant » si les fichiers
   n'ont pas bougé. Si un média est déplacé volontairement dans une
   copie du kit, le message de reliaison doit être compréhensible.

Critère : tous les médias valides sont lisibles avec métadonnées
cohérentes ; le fichier invalide est refusé proprement ; aucun original
n'est modifié.

## 10. Montage de référence

Faire le même montage simple sur chaque plateforme. L'objectif n'est pas
de juger le goût, mais de prouver les gestes de base sur l'appareil réel.

1. Créer une timeline verticale 1080×1920, 30 images/s si le choix est
   proposé.
2. Placer la vidéo verticale, couper au moins deux segments, supprimer
   un segment, annuler, rétablir.
3. Ajouter la vidéo horizontale ou l'image sur une piste supérieure ;
   vérifier recadrage/letterbox et zones sûres.
4. Ajouter voix et musique sur des pistes séparées ; régler les volumes,
   appliquer un fondu d'entrée et de sortie, vérifier les vu-mètres.
5. Ajouter un titre français avec accents, par exemple
   « Test YourCut — été », puis le déplacer et changer sa taille.
6. Importer ou saisir les sous-titres ; vérifier accents, deux lignes,
   synchronisation approximative et lisibilité sur petit écran.
7. Ajouter une transition simple et un effet ou filtre annoncé comme
   disponible. Si l'effet est absent, noter **NON TESTÉ/BLOQUÉ**, ne pas
   le remplacer silencieusement par autre chose.
8. Lire la timeline en entier : image, son, sous-titres, compteur et
   bips doivent rester synchronisés de façon perceptible.
9. Sauvegarder, fermer, rouvrir : coupes, pistes, titre, volumes et
   sous-titres doivent être identiques.
10. Tester l'annulation après réouverture si elle est annoncée comme
    persistante ; sinon noter la limite affichée ou constatée.

Gestes à exercer selon la plateforme : toucher, glisser, pincement pour
zoomer la timeline, défilement horizontal, rotation portrait/paysage sur
Android/tablette ; clic, molette, raccourcis clavier, redimensionnement
de fenêtre et plein écran sur ordinateur. Noter tout contrôle trop
petit, texte tronqué, chevauchement ou geste qui déclenche autre chose.

Critère : montage terminé sans crash ni perte, projet rouvert identique,
lecture synchronisée, titre et sous-titres français corrects.

## 11. Export et contrôle du fichier produit

Exporter au moins :

1. **Vertical** : MP4 1080×1920, 30 images/s, durée du montage de
   référence, audio inclus.
2. **Horizontal ou réduit** : MP4 1280×720 si le preset existe, pour
   vérifier un second preset sans imposer un long rendu.
3. Si les sous-titres incrustés et/ou un fichier de sous-titres séparé
   sont annoncés, exporter une variante de chaque type annoncé.

Pour chaque export noter : preset exact, destination choisie, heure de
début/fin, durée du rendu, progression affichée, possibilité d'annuler,
message final, nom et taille du fichier, espace libre après export.

Contrôles après export :

- ouvrir le fichier dans le lecteur par défaut de l'appareil, hors de
  YourCut ;
- vérifier début, milieu et fin : image non noire, titre lisible,
  sous-titres présents si incrustés, aucun filigrane non annoncé ;
- écouter au casque ou haut-parleur : voix intelligible, musique au
  niveau prévu, bips synchronisés avec le compteur, pas de saturation
  évidente ;
- vérifier durée et résolution affichées par le lecteur ou les
  propriétés du fichier ;
- partager ou copier l'export vers le dossier de preuves sans le
  réencoder ;
- si le coordinateur dispose d'outils d'analyse, il vérifie ensuite
  codec, résolution, images/s, durée, pistes audio et niveaux avec un
  outil type ffprobe ; ce contrôle côté coordinateur complète, mais ne
  remplace pas, la lecture réelle sur l'appareil.

Cas limites d'export, un seul à la fois et sur le projet de test :

- annuler un export en cours : aucun fichier final trompeur ne doit
  rester présenté comme terminé ;
- exporter vers un nom déjà existant : avertissement avant écrasement ;
- mettre l'application en arrière-plan pendant un export court sur
  Android/tablette, puis revenir : progression ou échec expliqué, pas
  de perte du projet ;
- verrouiller puis déverrouiller l'écran pendant la lecture ou un
  export court, si Nlox l'accepte ;
- stockage presque plein : seulement si cela peut être simulé sans
  risquer les données de Nlox ; sinon **NON TESTÉ — risque pour les
  données**, jamais remplir volontairement son appareil personnel.

Critère : fichier final lisible hors YourCut, paramètres conformes au
preset, audio/vidéo synchronisés, annulation et écrasement sûrs.

## 12. Performance et stabilité mesurées

Ne pas promettre un seuil universel sans connaître l'appareil : mesurer,
comparer les plateformes à kit égal, et signaler tout comportement qui
empêche de monter.

Mesures minimales :

| Mesure | Méthode | À rapporter |
|---|---|---|
| Lancement à froid | 3 chronométrages, §8.1 | les 3 temps et l'état réseau |
| Ouverture du projet | du toucher/clic à timeline utilisable | temps, médias manquants éventuels |
| Lecture timeline | lecture complète du montage | saccades, images figées, son coupé, désynchronisation |
| Défilement/zoom timeline | aller-retour complet, zoom min/max | fluidité perçue, contrôles perdus, texte illisible |
| Import | kit complet | temps approximatif, miniatures/formes d'onde prêtes ou non |
| Export vertical | §11 | durée média, durée rendu, ratio rendu/durée, taille fichier |
| Batterie et chaleur | début/fin, appareil branché ou non | pourcentage, chaleur perçue, baisse de luminosité ou ralentissement |
| Mémoire/stockage | réglages système si accessibles | taille app, cache, exports ; aucune donnée d'autres apps |
| Stabilité | toute la session | crashes, gels > 5 s, redémarrages, messages exacts |

Répéter le lancement et une lecture courte après l'export : une
application qui devient inutilisable après un rendu n'a pas passé le
test, même si le fichier exporté est correct.

Signaux d'échec : crash reproductible, perte de projet, audio décalé de
façon audible, export illisible, interface figée sans message,
surchauffe, consommation qui vide anormalement la batterie pendant le
court protocole, ou obligation de tuer l'application pour continuer.

## 13. Accessibilité et lisibilité

Tester ce qui est réellement disponible sur l'appareil ; ne pas
installer d'outil d'accessibilité inconnu pour le protocole.

1. **Taille du texte système** : augmenter la taille de police d'un cran
   si Nlox l'accepte, rouvrir YourCut, vérifier menus, boutons et
   timeline ; remettre le réglage initial après le test.
2. **Zoom/affichage** : zoom système ou fenêtre réduite sur ordinateur ;
   aucun contrôle essentiel ne doit disparaître sans défilement clair.
3. **Contraste et thèmes** : thème clair et sombre si proposés, fond
   personnalisable si annoncé ; texte lisible sur fond translucide,
   états sélectionné/désactivé distinguables autrement que par la seule
   couleur.
4. **Cibles tactiles** : sur Android/tablette, les contrôles principaux
   doivent être touchables sans viser au pixel ; signaler toute cible
   manifestement inférieure à environ 44×44 px CSS/points ou collée à
   une action destructive.
5. **Clavier** : sur ordinateur et tablette avec clavier, parcourir les
   écrans principaux avec Tab/Maj+Tab, Entrée/Espace et Échap ; le focus
   doit être visible, sans piège, et les modales doivent se fermer au
   clavier.
6. **Lecteur d'écran** : TalkBack sur Android, VoiceOver sur macOS,
   Narrateur sur Windows ou Orca sur Linux, seulement si déjà disponible
   et si Nlox sait l'arrêter. Vérifier nom et rôle des boutons
   principaux, ordre de lecture du premier écran, annonce des erreurs
   d'import/export. Noter les boutons annoncés « bouton » sans nom.
7. **Mouvement réduit** : activer le réglage système correspondant si
   disponible ; les animations non essentielles doivent diminuer ou
   disparaître.
8. **Sous-titres et audio** : sous-titres lisibles, taille réglable si
   annoncée, aucun contenu essentiel transmis uniquement par le son.
9. **Orientation et fenêtrage** : rotation Android/tablette, écran
   partagé si proposé, fenêtre ordinateur réduite puis maximisée ;
   aucun état de montage perdu.

Critère : parcours principal faisable sans souris sur ordinateur, sans
geste de précision excessive sur tactile, textes lisibles aux réglages
testés, erreurs annoncées et pas seulement colorées en rouge.

## 14. Passe critique — ce qui ferait échouer Nlox chez lui

Avant de conclure, relire le rapport en auditeur hostile et vérifier
explicitement ces cas. Chaque cas est **RÉUSSI**, **ÉCHOUÉ**, **BLOQUÉ**
ou **NON TESTÉ** ; aucun ne disparaît du rapport.

- Premier lancement sans réseau et sans compte.
- Permission médias refusée, puis accordée plus tard dans les réglages.
- Fichier invalide, média déplacé, projet rouvert après redémarrage.
- Rotation ou redimensionnement pendant la lecture.
- Application mise en arrière-plan pendant import, lecture et export.
- Annulation d'export et export vers un nom existant.
- Titre et sous-titres avec accents, texte long, deux lignes.
- Thème clair et sombre, police système agrandie, focus clavier.
- Déconnexion du compte puis réouverture du projet local.
- Désinstallation sans perte des originaux et des exports externes.
- Artefact non signé : avertissement compris, pas de contournement
  permanent des protections.
- Version affichée différente de la fiche, noms internes hérités,
  langue inattendue : rapportés tels quels, pas maquillés.

Question finale obligatoire : « Qu'est-ce qui ferait échouer ceci chez
Nlox, sur son appareil réel, avec ses gestes et son réseau ? » La
réponse tient en trois lignes maximum dans le rapport, avec la prochaine
action concrète pour chaque risque restant.

## 15. Preuves à rapporter

Le rapport remis au coordinateur contient :

1. La fiche d'identification du §3, remplie sans secret.
2. Le tableau des verdicts par section : installation, premier
   lancement local, compte si testé, import, montage, export,
   performance, accessibilité, désinstallation/réinstallation.
3. Captures nommées dans l'ordre, par exemple
   `01-installation-avertissement.png`,
   `02-premier-ecran-local.png`, `03-import-kit.png`,
   `04-timeline-reference.png`, `05-export-termine.png`,
   `06-lecture-hors-yourcut.png`. Masquer notifications, e-mails,
   noms de fichiers personnels et tout secret avant envoi.
4. Le ou les exports de test, non réencodés, avec nom, taille, durée et
   résolution constatées.
5. Les mesures du §12, y compris les mauvais temps et les échecs.
6. Les messages d'erreur exacts, copiés ou photographiés après
   masquage, avec l'étape qui les a provoqués.
7. Les journaux seulement s'ils sont proposés par l'application ou le
   système sans manipulation risquée, relus et expurgés de tout secret,
   chemin personnel sensible et identifiant d'appareil.
8. La liste explicite des **NON TESTÉ** et **BLOQUÉ**, avec raison et
   prochaine action.
9. La réponse à la question finale du §14.

Ne pas envoyer : mot de passe, code, clé, jeton, QR complet, capture de
notifications personnelles, projet personnel, sauvegarde complète de
l'appareil, identifiant matériel.

### Modèle de rapport à copier

```md
# Rapport appareil réel — <plateforme> — <date>

- Artefact exact / version / build :
- SHA256 attendu / calculé / verdict :
- Appareil (modèle commercial) / OS / RAM / stockage libre :
- Réseau / batterie début-fin / branché :
- Mode : local / compte / les deux
- Limites annoncées avant test :

| Section | Verdict | Preuve | Temps ou mesure | Écart constaté |
|---|---|---|---|---|
| Installation |  |  |  |  |
| Premier lancement local |  |  |  |  |
| Compte (si testé) |  |  |  |  |
| Import |  |  |  |  |
| Montage de référence |  |  |  |  |
| Export + lecture hors YourCut |  |  |  |  |
| Performance/stabilité |  |  |  |  |
| Accessibilité |  |  |  |  |
| Désinstallation/réinstallation |  |  |  |  |

## Échecs et blocages
- Étape exacte :
- Résultat attendu :
- Résultat obtenu :
- Message exact :
- Reproductible : oui/non, combien de fois :
- Preuve jointe :

## Non testé, explicitement
-

## Ce qui ferait encore échouer Nlox chez lui
1.
2.
3.

## Prochaine action concrète
-
```

## 16. Critère global de passage

Une plateforme n'est déclarée **prête pour un essai réel par Nlox** que
si, sur cette plateforme précise :

- l'artefact est identifié et son empreinte vérifiée avant exécution ;
- installation, premier lancement local, import du kit, montage de
  référence et export lisible hors YourCut sont **RÉUSSIS** avec
  preuves ;
- aucun crash, aucune perte de projet, aucun original modifié et aucun
  secret demandé hors page officielle n'ont été constatés ;
- les avertissements de signature et permissions sont compris et
  documentés ;
- les limites restantes sont écrites dans le rapport, y compris compte,
  moteurs externes, accessibilité et performances non prouvés.

Si une seule de ces conditions manque, le verdict global est
**PAS ENCORE PROUVÉ SUR CET APPAREIL**, avec la liste des blocages.
Ce protocole ne vaut ni publication, ni déploiement MCP, ni promesse de
compatibilité : il produit la preuve qui permettra de décider.
