# YourCut Android — coquille WebView (APK de test)

Application Android installable de YourCut AI by Quantum : une coquille
native minimale (`org.quantum.yourcut`) qui affiche l'éditeur unifié
7 modes (Montage central, Animation, Sound, Photo & Design, VFX & 3D,
YourCut CapCut, YourCut Motion) dans une WebView, entièrement hors
ligne. Les assets web sont embarqués dans l'APK
(`app/src/main/assets/www/`, chargés en `file:///android_asset/www/`).

## Ce que fait la coquille

- Affiche l'éditeur 7 modes embarqué, bouton rond flottant de choix de
  mode inclus (c'est le code web qui le gère).
- Import de médias via le sélecteur de fichiers système Android
  (vidéo / image / audio, sélection multiple).
- Export : le code web envoie le fichier produit au pont natif
  `AndroidBridge.saveBase64`, qui l'écrit dans
  `Téléchargements/YourCut/` (MediaStore sur Android 10+, dossier
  externe de l'app avant).
- Bouton retour Android : retour dans l'historique WebView, sinon
  fermeture.

## Limites honnêtes (état au 2026-12-26)

- **WebView autonome** : tout tourne dans la page web embarquée.
  Les moteurs natifs desktop de YourCut (Montage / Effets / Audio)
  ne sont **pas branchés** dans l'APK, et le MCP Quantum unique
  n'est pas connecté depuis l'app. Les exports sont ceux que le
  navigateur intégré sait produire (WebM / PNG / WAV / JSON selon le
  mode), pas un rendu natif.
- **Non testé sur appareil réel** à ce jour : build et signature sont
  vérifiés sur la machine de build, l'installation et le comportement
  sur téléphone/tablette restent à valider par un test réel.
- **APK de test debug** : signé avec un keystore de debug jetable
  (voir plus bas), pas un keystore de production. Pas de publication
  store, pas de build release signé pour l'instant.
- **Snapshot web** : `assets/www/` est une copie versionnée de
  l'éditeur 7 modes. Elle ne se met pas à jour toute seule quand
  `yourcut/web` change : voir « Synchroniser les assets web ».
- Android 7.0 minimum (`minSdk 24`), cible Android 15 (`targetSdk 35`).

## Provenance / licences

- Code de la coquille et assets web : écrits pour YourCut, aucun code
  tiers copié, aucune dépendance Android tierce (que le SDK Android).
  L'icône vient de `assets/logo/` du dépôt.
- YourCut CapCut est une réimplémentation propre (clean-room) inspirée
  de CapCraft (`bearcraft-studios/capcraft-android`, AGPL-3.0-or-later,
  qui crédite lui-même Concat comme origine) : aucun code AGPL n'est
  copié dans YourCut. Même règle pour YourCut Motion vis-à-vis
  d'AbsentMotion.

## Builder l'APK

Prérequis : JDK 17, Android SDK (plateforme 35, build-tools 35),
Gradle 8.14.6 installé (plugin Android 8.7.3 déclaré dans
`build.gradle`). Le jar binaire du wrapper Gradle n'est pas versionné
(aucun binaire dans le dépôt) : `gradle wrapper` le régénère si besoin.

```sh
cd android
gradle assembleDebug
# APK produit : app/build/outputs/apk/debug/app-debug.apk
```

Sur la machine Muse actuelle (Java sans accès réseau direct), le build
utilise la toolchain locale hors ligne :

```sh
source ~/workspace/android-toolchain/env.sh
export YOURCUT_DEBUG_KEYSTORE_PASSWORD='<mot-de-passe-jetable>'
gradle -I ~/workspace/android-toolchain/local-maven-init.gradle \
  assembleDebug --offline
```

Vérifications après build :

```sh
apksigner verify --verbose --print-certs app/build/outputs/apk/debug/app-debug.apk
zipalign -c -v 4 app/build/outputs/apk/debug/app-debug.apk
aapt2 dump badging app/build/outputs/apk/debug/app-debug.apk | head -5
sha256sum app/build/outputs/apk/debug/app-debug.apk
```

L'APK produit n'est **pas versionné** (`*.apk` dans `.gitignore`) :
il se distribue en pièce jointe ou lien de test, avec son SHA-256.

## Signature de test stable (keystore hors Git)

Par défaut, Gradle signe l'APK debug avec le keystore debug de la
machine : chaque machine produit une signature différente, et Android
refuse de mettre à jour une app installée si la signature change
(il faut désinstaller d'abord).

Pour garder la même signature d'un build de test à l'autre, on utilise
un keystore de debug local `android/yourcut-debug.keystore`, **jamais
versionné** (couvert par les `.gitignore`). S'il est présent,
`app/build.gradle` signe avec lui ; le mot de passe jetable est lu
dans la variable d'environnement `YOURCUT_DEBUG_KEYSTORE_PASSWORD`,
jamais écrit dans le dépôt.

Générer ce keystore sur une nouvelle machine (mot de passe jetable de
votre choix, alias `yourcut`) :

```sh
cd android
keytool -genkeypair -keystore yourcut-debug.keystore -alias yourcut \
  -keyalg RSA -keysize 2048 -validity 3650 \
  -dname "CN=YourCut Debug, O=Quantum, C=BE"
export YOURCUT_DEBUG_KEYSTORE_PASSWORD='<le-mot-de-passe-choisi>'
gradle assembleDebug
```

Attention : un keystore régénéré = une signature différente de l'APK
de test déjà installé sur un appareil. Il faudra désinstaller
l'ancienne version avant d'installer la nouvelle. Ce keystore ne doit
servir qu'aux tests : le jour d'une vraie distribution, il faudra un
keystore de production séparé, sauvegardé hors dépôt.

## Synchroniser les assets web

Quand `yourcut/web` contient l'éditeur unifié 7 modes intégré
(`index.html` + `core.js` + `app.js`), rafraîchir le snapshot embarqué :

```sh
cd android
./sync-web-assets.sh --yes      # source par défaut : ../yourcut/web
# ou : ./sync-web-assets.sh --yes <autre-dossier-source>
```

Le script copie la source dans `app/src/main/assets/www/` en excluant
`service-worker.js`, `tests/`, `README.md`, `vercel.json`,
`.vercelignore`, `icons/*.png` et `icons/generate_icons.py` (icônes
PWA/apple-touch inutiles dans l'APK, l'icône SVG suffit ; les PNG
binaires ne passent pas dans le push snapshot GitHub UTF-8, donc le
snapshot versionné est exactement celui de l'APK). `icons/icon.svg`
est aussi copié en `www/icon.svg` (ancien chemin du snapshot 0.2.0,
le push snapshot ne sait pas supprimer de fichier). Le `--yes` explicite est obligatoire et le script
**refuse** une source sans `core.js`/`app.js` (par exemple l'ancienne
PWA de consultation) pour ne pas écraser le snapshot 7 modes par
erreur, notamment pendant qu'un autre chantier modifie `yourcut/web`. Après synchro : bumper
`versionCode`/`versionName` dans `app/build.gradle`, rebuilder,
revérifier signature et SHA-256.

## Installer sur un appareil

1. Transférer l'APK sur le téléphone/la tablette (lien de test,
   câble, etc.).
2. Ouvrir le fichier APK et autoriser l'installation depuis cette
   source si Android le demande.
3. Si une version signée différemment est déjà installée, la
   désinstaller d'abord (les exports déjà dans
   `Téléchargements/YourCut/` ne sont pas touchés).

## Versions de test livrées

| Version | versionCode | Contenu |
|---|---|---|
| 0.1.0-test | 1 | Première coquille WebView 7 modes (candidat, hors dépôt) |
| 0.2.0-test | 2 | Même coquille intégrée au dépôt (`android/`), icône YourCut, signature de test stable hors Git |
| 0.3.0-test | 3 | Snapshot web synchronisé depuis `yourcut/web` de `main` 36bde79 (éditeur complet : `editor.js`, catalogues JSON, icônes SVG ; avant, le snapshot embarqué était l'ancien candidat réduit), lecture `file://` des catalogues JSON activée dans la WebView, même keystore de test que la 0.2.0 (mise à jour sans désinstaller) |
| 0.4.0-test | 4 | Snapshot web synchronisé depuis `yourcut/web` de `main` e4f6e0f (tranche CapCut clean-room + Motion : cues sous-titres éditables export SRT/VTT, filtres chaud/froid rendus, chroma key, masque, sticker animé, keyframes Motion par segment + scrub), même keystore de test que la 0.2.0/0.3.0 (mise à jour sans désinstaller) |
