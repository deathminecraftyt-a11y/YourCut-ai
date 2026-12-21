# YourCut — QA appareil réel : protocole tablette / téléphone de Nlox

> **Objet** : prouver (ou infirmer) l'interface web tablette/téléphone
> (tâche 43, `yourcut/web/`, PWA statique en lecture seule) sur les
> **vrais appareils de Nlox**, pas sur un émulateur ni une capture locale.
> Méthode : skill `evidence-based-completion` — une case ne se coche
> qu'avec une preuve (capture, vidéo courte, ou constat daté). Tests
> verts et build vert sont des indices, pas des preuves d'appareil réel.

## État à la rédaction (2026-12-21, honnête)

- **Aucun test sur appareil réel n'a encore été fait.** La tâche 43
  reste 🟡/🟠 tant que ce protocole n'a pas été exécuté et rapporté.
- Base locale au moment de l'écriture : HEAD `ee6a4e8`, tests web
  `python3 yourcut/web/tests/test_web.py` = **17 tests OK**,
  `node --test yourcut/web/tests/test_app_js.mjs` = **4 tests OK**.
- ⚠️ Au même moment, `manifest.webmanifest`, `service-worker.js` et les
  icônes PNG de `yourcut/web/` étaient **modifiés/non commités** (autre
  agent en cours). **Ne pas tester un état mouvant** : avant la session
  appareil, figer un commit, noter son SHA complet et l'URL servie, et
  tester uniquement cet état-là.
- Périmètre réel de la PWA : consultation **lecture seule** de 4 projets
  démo (`demo-projects.json`), timeline avec lecture **simulée**,
  6 modèles motion, à propos. Ce n'est **pas** l'app de montage
  bureau : aucun montage, aucun compte, aucun backend, aucune donnée
  envoyée. Ne jamais annoncer plus que ça après ce test.

## Règles de preuve (non négociables)

1. Chaque ligne du rapport final porte un verdict : **✅ prouvé**
   (preuve jointe), **❌ échec** (capture du problème jointe), ou
   **⚠️ non testé** (dit explicitement, jamais passé sous silence).
2. Preuve minimale par écran clé : **capture d'écran de l'appareil**
   (pas de photo d'écran floue si la capture système marche).
   Pour lecture/rotation/gestes : **vidéo d'écran de 5–15 s**.
3. Nommer les preuves : `AAAA-MM-JJ_<appareil>_<vue>_<orientation>_<ok|bug>.png`
   (ex. `2026-12-21_tablette_timeline_paysage_ok.png`).
4. Avant de partager une capture : vérifier qu'aucune notification,
   aucun message, aucun code, aucune info perso n'y figure. Recadrer
   ou refaire sinon.
5. Un échec ne se « corrige » pas dans le rapport : on le note, on
   corrige le code, puis on **reteste sur l'appareil** avant de cocher.

## 0. Préparation (avant de toucher l'appareil)

- [ ] Commit figé noté : SHA complet `<à remplir>` + date/heure de la session.
- [ ] URL de test notée : `<URL HTTPS de test>` (voir encadré ci-dessous).
- [ ] Valeur `CACHE_NAME` du `service-worker.js` servi relevée
      (`yourcut-web-v2` à la rédaction, peut avoir changé).
- [ ] Appareils identifiés dans le rapport :
      - Tablette : **SM-X115, Android 16** (réglages en anglais),
        navigateur + version : `<à remplir>`.
      - Téléphone : modèle `<à remplir>`, Android `<à remplir>`,
        navigateur + version : `<à remplir>`.
- [ ] Rotation automatique activée, luminosité normale, batterie > 30 %
      ou appareil branché, taille de police système par défaut
      (le test « grande police » vient en §10).
- [ ] Ancienne version éventuelle de la PWA désinstallée et données du
      site effacées dans le navigateur, pour tester une première visite
      propre (sinon le cache peut masquer un bug — ou un correctif).

> **HTTPS ou rien pour l'installation et le hors-ligne.** Un service
> worker et l'installation PWA exigent un contexte sécurisé
> (`localhost` ou HTTPS). Servir en HTTP sur le réseau local
> (`python3 -m http.server 8000 --bind 0.0.0.0` puis
> `http://<IP-locale>:8000` depuis l'appareil, même Wi-Fi) ne prouve
> que le **rendu et les interactions** : installation et hors-ligne y
> sont **impossibles à prouver** et doivent rester ⚠️. Pour les §8–§9,
> il faut l'URL HTTPS de test publiée. Attention sur la tablette :
> un VPN actif (Tailscale permanent) peut fausser l'accès à une IP
> locale — en cas d'échec de chargement en LAN, le noter avant de
> conclure à un bug de la page.

## 1. Premier chargement — téléphone portrait

- [ ] La page charge sans écran blanc durable ni message d'erreur ;
      les **4 projets démo** s'affichent (« Short — visite de la
      ville », « Tutoriel — monter avec une IA », « Short — danse
      synchronisée », « Documentaire — atelier d'animation »).
- [ ] Barre de navigation **du bas**, 4 destinations libellées et
      lisibles : Projets, Timeline, Modèles, À propos.
- [ ] Grille projets en **1 colonne**, aucun défilement horizontal,
      aucun texte coupé ou superposé, badge « Sans backend » visible.
- [ ] Style bleu royal translucide présent (pas un fond blanc/noir uni
      de secours), logo visible dans la barre du haut.
- [ ] Preuve : capture portrait de la vue Projets.

## 2. Recherche et filtres — téléphone

- [ ] Recherche « ville » → **1 seul** projet ; effacer → les 4 reviennent.
- [ ] Filtre « Shorts 9:16 » → 2 projets ; « Longs 16:9 » → 2 ;
      « Brouillons » → 2 ; « Tous » → 4.
- [ ] Recherche sans résultat (ex. « zzzz ») → message d'état vide +
      bouton « Réinitialiser » fonctionnel.
- [ ] Clavier virtuel ouvert : le champ de recherche et les résultats
      restent visibles/utilisables, la barre du bas ne recouvre pas le
      contenu de façon bloquante.
- [ ] Preuve : capture d'un filtre actif + capture de l'état vide.

## 3. Timeline et lecture simulée

- [ ] Ouvrir un projet depuis la grille → vue Timeline du **bon**
      projet : aperçu, pistes, liste de clips, détails remplis.
- [ ] Bouton lecture : le timecode avance, le clip courant se met à
      jour ; pause : tout s'arrête ; reprise : ça repart au même endroit.
- [ ] Curseur de position (scrub) déplaçable au doigt, sans à-coups
      bloquants ; aller en fin de timeline : la lecture s'arrête proprement.
- [ ] Projet Short : aperçu vertical 9:16 ; projet Long : aperçu 16:9.
- [ ] Badge « Lecture seule » visible ; aucun bouton ne promet une
      modification impossible.
- [ ] Preuve : vidéo courte lecture + scrub, capture timeline Short.

## 4. Modèles et À propos

- [ ] Vue Modèles : les **6 modèles motion** s'affichent, aucun trou,
      aucun débordement.
- [ ] Vue À propos : texte responsive/accessibilité lisible, crédit
      « Based on YourCut AI by Quantum, created by Nlox » présent.
- [ ] Preuve : capture de chaque vue (un des deux appareils suffit
      pour À propos, les deux pour Modèles si la grille diffère).

## 5. Thème clair / sombre

- [ ] Bascule thème dans la barre du haut : clair → sombre → clair,
      lisible dans les deux (texte, cartes, navigation, timeline).
- [ ] Fermer complètement l'app/onglet, rouvrir : le thème choisi est
      **conservé** (persistance locale `yourcut-theme`).
- [ ] Thème système sombre + premier lancement (données effacées) :
      l'app démarre en sombre.
- [ ] Preuve : capture sombre téléphone + capture sombre tablette.

## 6. Rotation et redimensionnement

- [ ] Téléphone portrait → paysage → portrait, sur Projets **et**
      Timeline : pas de crash, pas d'écran noir, l'état est conservé
      (vue, projet ouvert, recherche, thème, position de lecture ou
      pause propre — noter le comportement réel).
- [ ] Rotation **pendant** la lecture simulée : noter si elle continue,
      se met en pause, ou casse (❌ si crash/écran noir).
- [ ] Tablette portrait : rail de navigation latéral, grille
      **2 colonnes** (classe 600–839 px).
- [ ] Tablette paysage : drawer permanent avec sections, grille
      **3 colonnes**, timeline côte à côte (classe ≥ 840 px).
- [ ] Multi-fenêtre / écran partagé tablette : réduire puis élargir la
      fenêtre franchit les seuils 600/840 px sans casse ni contenu perdu.
- [ ] Zones sûres : rien de coupé par l'encoche/la barre de gestes,
      en portrait comme en paysage, sur les deux appareils.
- [ ] Preuves : captures tablette portrait + paysage (Projets),
      capture timeline paysage, vidéo de rotation téléphone.

## 7. Gestes et robustesse Android

- [ ] Geste/bouton Retour Android : comportement noté dans le
      navigateur puis en PWA installée (retour vue précédente, sortie
      de l'app, ou rien — l'important est que ce soit constaté, pas supposé).
- [ ] App en arrière-plan pendant la lecture, reprise après 1 min :
      pas de crash, état cohérent.
- [ ] Taps rapides répétés sur la navigation et lecture/pause :
      pas de double-vue, pas de blocage.
- [ ] Défilement long (Projets, clips) : fluide, pas de saccades
      majeures ni de fond qui « saute » (noter honnêtement le ressenti
      sur la SM-X115, appareil modeste).
- [ ] 10 minutes d'usage continu : pas de chauffe anormale ni de
      fermeture par le système (constat, pas mesure de laboratoire).

## 8. Installation PWA (HTTPS uniquement)

- [ ] Bouton « Installer » proposé dans la page, ou installation via le
      menu du navigateur ; noter **lequel** a fonctionné, sur quel appareil.
- [ ] Icône sur l'écran d'accueil : logo Y Nova Cut net, **non rogné**
      (icône maskable), nom « YourCut » sous l'icône.
- [ ] Lancement depuis l'icône : mode standalone (pas de barre d'URL),
      fond de démarrage cohérent (bleu très foncé `#0b1222`), les
      4 projets chargent.
- [ ] Désinstallation puis réinstallation : repart propre, thème par
      défaut système.
- [ ] Si l'installation n'est **pas** proposée : ❌ avec capture et
      navigateur/version — ne pas conclure « ça marchera chez les autres ».
- [ ] Preuves : capture écran d'accueil (icône seule recadrée si besoin),
      capture de l'app installée ouverte.

## 9. Hors-ligne et mise à jour (HTTPS uniquement)

- [ ] Première visite en ligne complète (ouvrir les 4 vues), puis
      **mode avion** : relancer la PWA installée → Projets, Timeline,
      Modèles, À propos fonctionnent hors-ligne.
- [ ] Même test hors-ligne dans le navigateur (onglet rechargé en mode avion).
- [ ] Coupure/rétablissement du réseau pendant l'usage : message
      hors-ligne/en ligne affiché (snackbar), pas de crash.
- [ ] **Mise à jour** : après un nouveau déploiement avec `CACHE_NAME`
      incrémenté, rouvrir l'app en ligne → la nouvelle version est
      récupérée (vérifier un changement visible convenu à l'avance),
      pas l'ancienne figée indéfiniment. Noter combien de relances
      ont été nécessaires.
- [ ] Preuve : capture mode avion avec l'app ouverte et fonctionnelle
      (icône avion visible dans la barre système si possible).

## 10. Accessibilité tactile (rapide, réel)

- [ ] Toutes les cibles tactiles facilement atteignables au pouce
      (≥ 48 px annoncés) : navigation, chips, lecture, curseur.
- [ ] Grande taille de police système (réglage Android) : rien de
      coupé ni superposé de façon bloquante ; noter les débordements.
- [ ] Zoom navigateur 200 % (si le navigateur le permet) : contenu
      toujours utilisable.
- [ ] « Réduire les animations » système activé : l'app reste
      utilisable, pas d'animation indispensable à la compréhension.
- [ ] Lisibilité en pleine luminosité (extérieur ou lampe forte) :
      contraste suffisant en clair comme en sombre.
- [ ] Optionnel : TalkBack sur la navigation et le bouton lecture —
      libellés annoncés compréhensibles. ⚠️ si non testé, le dire.

## 11. Si Muse pilote la tablette (ADB) au lieu de Nlox

Uniquement sous les **règles strictes tablette v1.0** acceptées par
Nlox : tâche précise demandée et **annoncée avant de commencer**,
aucune surveillance ni action de fond, aucune lecture de messages/
photos/fichiers/mots de passe, aucun envoi/achat/publication, ciblage
par hiérarchie UI (jamais par coordonnées), journal et rapport avec
preuves, coupure par Nlox respectée sans contournement. Le téléphone
reste testé par Nlox lui-même sauf demande explicite contraire.
Wireless debugging peut se désactiver et son port tourner : un échec
de connexion ADB est un constat d'infrastructure, pas un échec de la PWA.

## 12. Critères de verdict pour la tâche 43

La tâche 43 ne passe ✅ que si **tout** ceci est prouvé par captures/
vidéos datées, sur le commit figé :

1. Téléphone portrait + paysage : §1–§5 sans ❌ bloquant.
2. Tablette portrait + paysage : §6 (rail, drawer, grilles, timeline).
3. Installation PWA (§8) **et** hors-ligne (§9) sur au moins un
   appareil, en HTTPS.
4. Aucun crash, écran noir, ou contenu inaccessible dans §6–§7.

Sinon : 🟡 avec la liste exacte des ❌/⚠️ — en particulier, un test
en HTTP local seul laisse §8–§9 en ⚠️ et la tâche en 🟡, même si tout
le reste est parfait. Un ❌ bloquant (crash, vue inaccessible,
installation impossible en HTTPS, hors-ligne cassé) bloque l'annonce
« interface tablette/téléphone fonctionnelle » jusqu'à correction +
retest appareil.

## 13. Modèle de rapport à renvoyer (copier-coller)

```text
YourCut QA appareil réel — <date> <heure>
Commit testé : <SHA complet>   URL : <URL>   CACHE_NAME : <valeur>
Tablette : SM-X115 Android 16, navigateur <nom + version>
Téléphone : <modèle> Android <version>, navigateur <nom + version>

§1 Chargement téléphone : ✅/❌/⚠️ + <capture>
§2 Recherche/filtres : ✅/❌/⚠️ + <capture>
§3 Timeline/lecture : ✅/❌/⚠️ + <vidéo>
§4 Modèles/À propos : ✅/❌/⚠️ + <capture>
§5 Thème : ✅/❌/⚠️ + <captures>
§6 Rotation/tablette : ✅/❌/⚠️ + <captures/vidéo>
§7 Gestes/robustesse : ✅/❌/⚠️ + <constat>
§8 Installation PWA : ✅/❌/⚠️ + <capture> (⚠️ si HTTP local seulement)
§9 Hors-ligne/mise à jour : ✅/❌/⚠️ + <capture mode avion>
§10 Accessibilité : ✅/❌/⚠️ + <constat>

Bugs vus (un par ligne, avec capture) :
- <...>
Non testé (explicite) :
- <...>
Verdict Nlox : <utilisable / pas encore, en une phrase>
```

## Non vérifié à la rédaction de ce protocole

Tout ce qui précède est un **protocole**, pas un résultat : aucun
appareil réel n'a été testé, aucune capture d'appareil n'existe,
l'installation PWA et le hors-ligne en HTTPS ne sont pas prouvés, le
rendu du verre dépoli bleu royal sur la SM-X115 n'a pas été vu, et
les performances tactiles réelles sont inconnues. Les seuls faits
établis sont locaux : HEAD `ee6a4e8`, 17 tests web + 4 tests JS verts
le 2026-12-21, avec des modifications web non commitées en cours par
un autre agent au même moment.
