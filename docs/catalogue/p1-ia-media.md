# P1 — IA média : traduction captions, B-roll, fond IA, upscale

Contrat des **moteurs séparés** et de leurs **licences** pour les quatre
fonctions IA média P1. Code : `yourcut/catalogue/p1_ia_media/contract.py`
(logique pure, aucune E/S, aucun modèle exécuté, aucun réseau).
Tests : `yourcut/catalogue/p1_ia_media/tests/test_p1_ia_media.py` (26 tests).

**État honnête : contrat + plans seulement.** Aucun moteur n'est branché,
aucun outil MCP n'est exposé, rien n'est prouvé sur un vrai média. Les
licences ci-dessous sont des **pistes documentées, non revérifiées**
(`licence_verified=False` dans le registre) : tant qu'une licence n'a pas
été relue sur la source officielle et datée, le moteur correspondant ne
peut être ni embarqué ni téléchargé au premier lancement — le plan se
construit, l'exécution reste bloquée (`execution_blocked`).

## Règles communes (imposées par le code, pas seulement écrites)

1. **Moteurs séparés, jamais liés.** Copyleft (GPL/AGPL/LGPL) = processus
   séparé installé par l'utilisateur uniquement ; jamais importé/linké
   dans YourCut, jamais copié, jamais embarqué. Conforme à LICENSE v1.1
   (« moteurs tiers appelés comme processus séparés… sous leurs propres
   licences »).
2. **Code et poids = deux licences distinctes**, déclarées et validées
   séparément. Piège type : NLLB-200, code permissif mais poids
   CC-BY-NC → **refusé pour des vidéos monétisées** (défaut du contrat,
   puisque YourCut autorise la monétisation). Idem pour un média B-roll
   CC-BY-NC.
3. **Cloud = BYOK + consentement par job.** Aucune clé YourCut ; le plan
   liste exactement les données qui partent (`data_sent` : texte des
   captions, requêtes de recherche, frames source, prompt). Sans
   consentement explicite, le plan est refusé.
4. **Approbation humaine avant exécution**, sur le `job_hash` exact
   (sha256 du plan canonique). Aucun chemin, URL ou secret dans un plan :
   uniquement des `asset_id` ; prompts/requêtes filtrés (URL, chemin,
   secret refusés).
5. **Provenance de sortie obligatoire** : moteur, licences code/poids,
   attribution éventuelle. Un média B-roll sans `licence_record`
   (source + licence classée + attribution si CC-BY) ne peut pas entrer
   en timeline.

Modes de distribution fermés : `bundled`, `download_first_run` (licence
affichée avant téléchargement), `separate_process`, `cloud_byok`.
Classes de licence fermées : `permissive`, `copyleft`, `cc_by`,
`cc_by_nc`, `open_rail`, `stock_terms`, `proprietary_cloud` — une
licence inconnue est une erreur, pas un passe-droit.

## 1. Traduction des captions — `plan_caption_translation`

- Entrée : `captions_asset_id` (sortie du job faster-whisper existant,
  `yourcut/captions/`), langues source/cible (`fr`, `en`, `pt-BR`…),
  source ≠ cible.
- Le moteur ne reçoit que le texte + les timecodes ; il doit rendre les
  **mêmes ids et mêmes timecodes**, texte traduit seul.
  `validate_translated_captions` le vérifie segment par segment et
  signale les segments illisibles (> 25 caractères/seconde) en
  avertissement avant approbation — une traduction plus longue est
  normale, mais l'IA doit la voir.
- Candidats : Argos Translate (code MIT, modèles à revérifier un par un),
  OPUS-MT/Marian (licence par paire de langues), LibreTranslate (AGPL →
  processus séparé auto-hébergé), LLM cloud BYOK. **NLLB écarté par
  défaut** (poids CC-BY-NC).

## 2. B-roll — `plan_broll`

- Slots non chevauchants sur la timeline, chacun en mode `query`
  (à chercher, statut `a_chercher`) ou `asset_id` choisi **avec**
  `licence_record`. La provenance est exigée au moment du choix du
  média, avant toute insertion.
- Candidats : Pexels (licence stock, commercial OK), Pixabay (licence
  contenu ; connecteur en pause côté Nlox), Openverse (CC par média :
  filtrer CC0/CC-BY, attribution obligatoire si CC-BY), génération
  vidéo cloud BYOK (droits du contenu selon conditions du fournisseur,
  à enregistrer dans le `licence_record`).

## 3. Fond IA — `plan_fond_ia`

- Trois modes fermés : `remove` (détourage → alpha, aucun fond inventé),
  `replace` (fond fourni en `background_asset_id`), `generate`
  (prompt ≤ 500 caractères + `seed` entier obligatoire, génération
  reproductible et donc approuvable).
- Candidats : rembg/U2Net en local (détourage), modèle d'inpainting
  local type Stable Diffusion (poids Open RAIL-M : restrictions d'usage
  à afficher avant téléchargement), API cloud BYOK.

## 4. Upscale — `plan_upscale`

- Facteurs fermés ×1,5 / ×2 / ×4, sortie aux dimensions paires (codecs),
  plafond 7680 px de côté. Pas de facteur libre qui produirait une
  sortie ingérable ou un job GPU sans borne.
- Candidats : Real-ESRGAN en local (code BSD-3, poids à revérifier par
  modèle photo/anime), upscale cloud BYOK.

## Ce qui reste à faire (hors zone P1, pour le coordinateur)

1. Revérifier chaque licence sur la source officielle, dater, passer
   `licence_verified=True` moteur par moteur — **un seul moteur par
   fonction d'abord** (suggestion : Argos ou OPUS-MT fr↔en, Pexels,
   rembg, Real-ESRGAN), prouvé sur un vrai média avant d'en ajouter.
2. Exécuteurs processus séparé (même patron que `yourcut/captions/`
   et `yourcut/engines/`) : binaire/modèle résolu hors plan, timeout,
   sortie en `asset_id` + provenance.
3. Branchement MCP (`yourcut.*`) avec approbation sur `job_hash`,
   aperçu avant/après P0 avant application à la timeline.
4. Affichage des licences/restrictions (Open RAIL, CC-BY) dans l'UI au
   téléchargement et à l'export (attributions B-roll dans la description).
