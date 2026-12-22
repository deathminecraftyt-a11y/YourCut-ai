# QA section Ressources — YourCut web (2026-12-22)

Section « Ressources clips, musique et sons » ajoutée à la PWA
(`yourcut/web/`, style Quantum bleu royal translucide) et déployée en
production : https://yourcut-web-nlox.vercel.app/#ressources
(déploiement `dpl_Hrz61Am1GMCQCnWAmAmUzTGo6gTd`, état READY vérifié,
catalogue et vue relus sur l'URL live).

## Contenu
- Catalogue local `resources-catalogue.json`
  (`yourcut.resources-catalogue/1`, 16 sources) : licence, attribution,
  limites, plateformes et statut par source, d'après
  `RESSOURCES-LIBRES-DROITS-CORRIGEES.md`. Filtres Clips/Musique/SFX/Images.
- Import direct gratuit sans clé : Openverse (musique/SFX, images) et
  Wikimedia Commons (clips, audio, images), filtre CC0/domaine public
  par défaut ou CC0+CC BY avec crédit automatique. Garde-fous :
  NC, ND, SA, Restricted et licence inconnue refusés (affichés,
  bouton d'import désactivé).
- Preuve par asset (`yourcut.asset-proof/1`) conservée sur l'appareil :
  source, URL page + fichier, auteur, licence exacte, crédit, date,
  hash SHA-256 du fichier téléchargé ; export JSON, bloc crédits à
  copier, retrait/effacement. Échec de téléchargement direct (CORS) :
  preuve sans hash + fichier ouvert, jamais de faux succès.
- Manuel sinon : ouverture du site + formulaire de preuve (source,
  titre, URL https, auteur, licence, crédit ; CC BY sans crédit refusé).
- Pixabay affiché « En pause — non connectable », bouton désactivé,
  absent du formulaire manuel. Aucun achat, aucune clé demandée/stockée.
- Service worker v10, catalogue pré-caché (hors-ligne).

## Preuves
- Tests : Python `test_web` 38/38 OK ; Node `test_app_js` +
  `test_service_worker` 46/46 OK (dont 4 tests ressources : catalogue,
  garde-fous, normalisation Openverse/Wikimedia, preuve manuelle).
- Captures Chromium local : téléphone 390 et bureau 1280, clair et
  sombre (4 captures) + résultats Openverse/Wikimedia bureau clair.
  16 cartes, 0 débordement horizontal, 0 erreur console, Pixabay
  désactivé, absent du manuel (voir `resultats.json`).
- Parcours exercé : recherche Openverse « whoosh » (2 résultats dont
  1 NC refusé), import du CC0 avec téléchargement
  `deep-whoosh-1.mp3` et preuve SHA-256 enregistrée ; recherche
  Wikimedia clips (domaine public importable, CC BY-SA refusé) ;
  preuve manuelle Pexels ajoutée.
- API live vérifiées le jour même (forme des réponses et licences) :
  Openverse `api.openverse.org/v1/audio/?q=whoosh&license=cc0`
  (CC0 1.0, auteur, URL fichier/page) et Wikimedia Commons
  `imageinfo+extmetadata` (LicenseShortName/Artist, ex. CC BY-SA 3.0
  correctement refusé par le garde-fou).

## Limites honnêtes
- Le navigateur de la VM ne peut pas joindre les API externes
  (`ERR_TUNNEL_CONNECTION_FAILED`) : le parcours recherche/import a été
  exercé avec des réponses interceptées au format réel vérifié live,
  pas en direct depuis cette machine. À confirmer sur l'appareil de
  Nlox depuis l'URL déployée (CORS Openverse/Wikimedia documenté `*`).
- Preuves stockées en `localStorage` de la PWA (cet appareil) en
  attendant le branchement au registre de preuve du projet YourCut
  (agents catalogue/preuve parallèles) ; l'export JSON fait le pont.
- Aucun commit/push : dépôt partagé avec de nombreux agents en cours,
  changements laissés dans l'arbre de travail.
