# Prototype — Contrat floutage visages/plaques vie privée IA

Date : 2026-12-21. Zone exclusive : ce document +
`yourcut/catalogue/face_privacy_sim/` (`contract.py`, `fixtures.py`,
`__init__.py`, `tests/test_face_privacy_sim.py`).
**Simulation logique pure, aucun câblage produit, aucun commit/push** :
grep vérifié, 0 référence à `face_privacy_sim` hors de sa zone. Le MCP
reste la dernière étape ; rien ici ne le touche.

Contexte matrice 1320 : la détection des visages (ligne 624,
`yourcut.ai_detect_faces`) est classée `moteur_separe` et le suivi de
visage (ligne 305) `a_creer`. Ce prototype ne fait ni l'un ni l'autre :
il définit le **contrat de sécurité** qu'un futur moteur devra
respecter avant tout floutage — régions déclarées, jamais détectées ici.

## Principe : aucune détection, aucune identité, refus par défaut

- **Aucune détection réelle, aucune reconnaissance faciale, aucune
  OCR** : le module ne lit aucune image, ne charge aucun modèle. Les
  régions sont *déclarées* (`manual_declaration` ou
  `declared_external` avec provenance obligatoire) ; une source
  `automatic_detection` est refusée structurellement.
- **Aucune identité transportée** : le parseur dict refuse net les clés
  `identity`, `name`, `person_id`, `embedding`, `biometric`, `face_id`,
  `plate_text`, `ocr_text`, `age`, `gender`, `ethnicity`… ainsi que
  toute clé inconnue ou manquante (fail-closed, rien n'est deviné).
- **Jamais d'autorisation partielle** : `evaluate(plan)` retourne
  `allowed=True` si et seulement si zéro refus. Modèle structurellement
  invalide (types, booléen comme nombre, NaN/infini, boîte hors cadre,
  doublons, bornes dépassées) → `ValueError`/`TypeError` ; modèle
  valide mais non sûr → `Decision(allowed=False, refusals triés)`.

## Règles contrôlées

1. **Régions bornées** : boîtes normalisées dans [0,1]², jamais rognées
   en silence si elles dépassent le cadre ; côté ≥ 0,01
   (`REGION_TOO_SMALL`) ; intervalle de frames dans le clip
   (`REGION_BEYOND_CLIP`) ; ≤ 256 régions, ≤ 10 000 keyframes/région ;
   provenance non vide (`PROVENANCE_MISSING`) ; zéro région déclarée =
   refus (`NO_REGIONS_DECLARED` : l'absence de déclaration ne prouve
   pas l'absence de visage/plaque).
2. **Suivi déclaré** : keyframes strictement croissants, premier =
   `start_frame` et dernier = `end_frame` (`TRACKING_EDGE_UNCOVERED`) ;
   écart ≤ 1 s entre keyframes (`TRACKING_GAP_TOO_LARGE` : suivi perdu
   possible) ; saut de centre > 0,35 entre keyframes refusé
   (`TRACKING_JUMP_SUSPECT`, keyframes plus denses requis).
   `region_box_at` interpole linéairement, élargit de la marge, et
   retourne `None` hors keyframes — jamais d'extrapolation ni de clamp.
3. **Effet irréversible et suffisant** : `blur`/`pixelate`/`black_box`
   uniquement ; force normalisée ≥ 0,60 (`EFFECT_TOO_WEAK`) ; marge
   d'expansion ≥ 10 % du côté (`MARGIN_TOO_SMALL`) ; boîte au bord du
   cadre = avertissement `EDGE_MARGIN_CLIPPED` (marge rognée, pas un
   blocage).
4. **Consentement** : absent/révoqué/expiré/scope `privacy_blur`
   manquant → refus (`CONSENT_*`) ; expiration comparée à la
   `evaluation_date` *déclarée* du plan (jamais l'horloge :
   déterminisme) ; mineur déclaré sur un visage → rôle `guardian`
   obligatoire (`CONSENT_GUARDIAN_REQUIRED`).
5. **Complétude attestée** : sans détection réelle, rien ne garantit
   que toutes les personnes/plaques sont déclarées ; l'attestation
   humaine explicite est donc obligatoire
   (`COMPLETENESS_NOT_ATTESTED`).
6. **Aperçu obligatoire lié à l'empreinte** : reçu d'aperçu humain
   requis (`PREVIEW_MISSING`), relecteur nommé, toutes régions
   confirmées, frames d'aperçu couvrant les bornes de chaque région
   avec densité ≤ 2 s (`PREVIEW_COVERAGE_INSUFFICIENT`). Le reçu est
   lié au SHA-256 canonique du plan (hors aperçu et date d'évaluation) :
   toute modification du plan après l'aperçu → `PREVIEW_STALE`, nouvel
   aperçu requis.

## Fixtures déterministes (`fixtures.py`)

- `valid_plan()` : visage + plaque déclarés fictifs, suivi dense,
  consentement valide, attestation, aperçu couvrant — doit passer.
- `broken_plan()` : une violation par famille — refusé avec exactement
  11 codes (complétude, consentement ×4, effet, marge, aperçu,
  provenance, suivi ×2).

## Preuves (exécution réelle, 2026-12-21)

```
$ python3 -m unittest yourcut.catalogue.face_privacy_sim.tests.test_face_privacy_sim
.............................
Ran 29 tests in 0.010s
OK
valid allowed= True fingerprint= eb1eb3a0dad13ce7… refusals= ()
broken allowed= False codes= ['COMPLETENESS_NOT_ATTESTED', 'CONSENT_EXPIRED',
  'CONSENT_GUARDIAN_REQUIRED', 'CONSENT_REVOKED', 'CONSENT_SCOPE_MISSING',
  'EFFECT_TOO_WEAK', 'MARGIN_TOO_SMALL', 'PREVIEW_MISSING',
  'PROVENANCE_MISSING', 'TRACKING_EDGE_UNCOVERED', 'TRACKING_GAP_TOO_LARGE']
```

29 tests : fixtures (passage, 11 codes, déterminisme), fail-closed
(zéro région, complétude, consentement absent/expiré/révoqué/scope,
jour d'expiration inclus, mineur→guardian, seuils effet/marge aux
bornes exactes, hors clip, trop petit, provenance), suivi (bord non
couvert, écart à la limite 30 ok / 31 refusé à 30 fps, saut suspect,
interpolation, `None` hors keyframes, avertissement bord), aperçu
(absent, périmé après changement, date d'évaluation sans effet, non
confirmé, relecteur vide, couverture bornes + densité), structurel
(boîtes hors cadre/NaN/infini/booléen, source détection refusée,
doublons, keyframes non triés/vides, bornes plan), parseur dict
(roundtrip, clés d'identité interdites à tous les niveaux, inconnues
et manquantes refusées).

Passe critique (critic-loop) : un défaut trouvé et corrigé avec test de
non-régression — `region_box_at` clampait silencieusement la boîte sur
les frames de bord non couvertes par un keyframe ; il retourne
maintenant `None` hors keyframes (fail-closed géométrique aussi).

## Non vérifiés (explicitement)

- **Aucune détection/suivi réels** : ni visage, ni plaque, ni modèle,
  ni image. Le futur moteur (matrice ligne 624, processus séparé,
  licence à vérifier) devra produire des boîtes déclarées avec
  provenance et re-prouver couverture sur clips réels.
- **Aucun rendu de floutage** : la force normalisée ≥ 0,60 est un
  seuil de contrat abstrait ; le mapping vers rayon de flou/taille de
  pixel réels et l'irréversibilité visuelle restent à prouver sur
  rendu, y compris reflets, profils, occlusions et sorties de cadre.
- **Reçu d'aperçu forgeable en logique pure** : `make_preview_receipt`
  déclare frames + confirmation sans voir d'image. Dans le produit,
  seul un vrai aperçu rendu devra émettre ce reçu ; ce prototype ne
  prouve pas qu'un humain a regardé quoi que ce soit.
- **Consentement non authentifié** : rôle et dates sont déclarés, pas
  vérifiés (aucune identité transportée, par conception) ; la valeur
  juridique et l'authentification restent hors périmètre.
- **Complétude non garantie** : une personne/plaque non déclarée et
  non vue à l'aperçu passerait ; l'attestation + l'aperçu réduisent le
  risque sans l'éliminer. Ne jamais présenter ce contrat comme une
  garantie d'anonymisation.
- Aucun commit/push effectué ; intégration, branchement produit et
  exposition MCP (dernière étape) restent à décider par le
  coordinateur.
