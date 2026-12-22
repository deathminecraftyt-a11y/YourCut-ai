# QA section Effets sonores — YourCut (2026-12-22)

Section « Effets sonores » (vue PWA `#sfx`, nav « Sons ») + backend
`yourcut/stock/sfx.py`, déployée en production :
https://yourcut-web-nlox.vercel.app/#sfx
(catalogue `sfx-catalogue.json` relu sur l'URL live après
redéploiement de ce lot ; voir le rapport de livraison pour l'ID
de déploiement).

## Contenu

- **Connectable en direct, gratuit sans clé** : seule
  **Freesound CC0 via Openverse** (`source=freesound`, CC0/domaine
  public par défaut, CC BY seulement sur accord explicite avec
  crédit généré ; NC/ND/SA/Restricted/inconnue et provenance
  autre que Freesound refusés, relus par asset avant
  téléchargement). L'API Freesound directe n'est pas branchée.
- **Verdicts des audits SFX du 2026-12-22**, consignés au
  catalogue backend + UI (25 sources, 1 seul bouton actif,
  24 désactivés, 0 lien dans les cartes) :
  - **SoundKit CC0** (dépôt `soundza/soundkit`) : sélection à
    embarquer fichier par fichier, preuve complète par fichier
    exigée (`validate_soundkit_proof`, fail-closed : licence
    CC0-1.0 exacte, commit épinglé, SHA-256…). **Aucun fichier
    embarqué dans ce lot** : le contenu récupéré n'a pas passé le
    contrôle de sécurité d'exécution, donc rien n'en a été copié
    dans YourCut et aucun script tiers n'a été exécuté.
  - **Packs optionnels au catalogue** (non embarqués, non
    connectables) : Wyzowl SFX Kit (320 sons CC0), Kenney UI
    Audio (CC0), plinkfx (sons CC0, code MIT), Meta Oculus Audio
    Pack (CC BY 4.0, opt-in avec crédit).
  - **Moteurs** : Mirli (ex-Soundbox) externe optionnel seulement,
    allowlist de modèles commerciaux, NC bloqués ; OpenShot
    (GPL) moteur séparé, jamais lié.
  - **BYOK, pas le cœur, aucun achat** : Lots of Sounds (API
    payante), API Soundza (clé BYOK, jamais bundlée, licence
    Soundza ≠ CC0 du dépôt).
  - **Refusés** : `arnofaure/free-sfx` (licence contradictoire
    anti-vente, zip mort), MaterialFoundry (licences par fichier
    non garanties), `fiehrfly` et `muses` (non identifiés).
    Topics GitHub : découverte seulement.
  - Restent à auditer : Wikimedia audio, Mixkit, Videvo,
    bibliothèque YouTube, Uppbeat, LaSonothèque, ElevenLabs SFX,
    Voicy. **Pixabay : en pause** (décision Nlox 2026-12-15).
- Recherche directe + presets (whoosh/pop/impact/riser/
  notification/click/boom/swoosh), écoute audio, import + preuve
  (hash SHA-256, registre commun Ressources ; backend : dépôt
  confiné, `python -m yourcut.stock sfx sources|search|import`).
- Catalogue PWA `sfx-catalogue.json` = miroir exact du catalogue
  backend (parité testée), y compris `integration_soundkit`
  (`fichiers_embarques: 0`). Service worker v12, catalogue
  pré-caché. Aucun achat, aucune clé, aucun script tiers.

## Preuves

- Tests : backend stock+SFX 37/37 (shim pytest local, fixtures au
  format réel Openverse, dépôt confiné réel, verdicts 2026-12-22
  et `validate_soundkit_proof` fail-closed) ; PWA Python
  `test_web` 41/41 ; Node `test_app_js` + `test_service_worker`
  48/48.
- Captures Chromium local : téléphone 390 et bureau 1280, clair
  et sombre (4 captures régénérées pour ce lot). 25 cartes,
  1 seul bouton actif (« Rechercher ici »), 24 désactivés,
  0 lien dans les cartes, 0 débordement horizontal, 0 erreur
  console, 10 étiquettes de verdict distinctes (voir
  `resultats.json`).
- Parcours recherche/import exercé au lot précédent avec des
  réponses interceptées au format réel Openverse/Freesound
  (preset « whoosh » : NC et provenance Jamendo refusés, import
  CC0 avec preuve SHA-256) ; inchangé dans ce lot.

## Limites honnêtes

- **SoundKit : aucun son embarqué.** L'intégration sélective CC0
  est prête côté catalogue et preuve par fichier, mais
  l'embarquement effectif attend une récupération qui passe le
  contrôle de sécurité ; ne pas présenter SoundKit comme
  intégré tant que `fichiers_embarques` vaut 0.
- Le navigateur de la VM ne joint pas les API externes : la
  recherche/import en direct reste à confirmer sur l'appareil de
  Nlox depuis l'URL déployée (CORS Openverse documenté `*`).
- Preuves PWA en `localStorage` (cet appareil), comme
  Ressources ; l'export JSON fait le pont vers le registre de
  preuve du projet.
