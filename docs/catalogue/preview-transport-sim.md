# Prototype transport d'aperçu avant/après IA — gate fail-closed (simulation)

Date : 2026-12-21. Zone exclusive : ce document +
`yourcut/catalogue/preview_transport_sim/` (`transport.py`, `demo.py`,
`__init__.py`, `tests/test_preview_transport_sim.py`). **Aucun câblage
produit, aucun commit/push, aucun MCP** : logique pure, bibliothèque
standard seule, temps injecté (secondes epoch entières), aucune E/S.

## Contexte et distinction

`preview_contract_sim` simule le descripteur d'aperçu et son gate
(références déclarées + livraison enregistrée). Ce prototype-ci simule
la couche **transport des octets** en dessous : les références y naissent
uniquement d'octets réels inspectés, voyagent en chunks adressés par
contenu, et la déclaration de livraison exige de re-présenter les octets
exacts. Les deux prototypes sont indépendants (aucun import croisé) ;
leur fusion éventuelle relève de l'intégration, pas d'ici.

## Contrat livré (`transport.py`)

- **Aucune image inventée** : `build_manifest`/`inspect_image` n'acceptent
  que des octets. `None`, vide, chaîne (chemin), dict, nombre =
  `image_absent`. Aucun placeholder, dégradé ou « aperçu indisponible »
  n'existe dans le code ; un côté manquant refuse tout le manifeste.
- **Inspection des octets, dimensions relues jamais crues** : signature
  en liste fermée PNG/JPEG/WebP (SVG/GIF/texte = `unsupported_format`),
  dimensions lues dans l'en-tête réel (IHDR, SOF0/1/2, VP8/VP8L, canvas
  VP8X confronté au chunk image — un VP8X seul n'est pas une image),
  intégrité structurelle bornée (CRC de chaque chunk PNG, IDAT+IEND
  exigés, EOI JPEG final + SOS après SOF, taille RIFF WebP exacte,
  plafonds de chunks/segments). Bornes : ≤ 2 Mio (`image_too_large`,
  vérifié avant parsing), côtés 1..1920, pixels ≤ 1920×1080
  (`dimension_out_of_bounds`), grand côté ≥ 320 px
  (`image_too_small_to_judge`).
- **Références adressées par contenu** : `asset_id = pv_<sha256(octets)>`,
  aucun chemin/URL/base64 dans le manifeste (`free_path_forbidden` à la
  lecture non fiable, clés exactes, booléens refusés, hash re-dérivé,
  objet forgé sans `__init__` re-validé par le gate).
- **Chunks adressés par contenu** : plan de chunks de 256 Kio (≤ 8 par
  image), sha256 par chunk ; `split_image`/`verify_chunk`/
  `reassemble_image` exigent l'ensemble exact des chunks (manquant, en
  trop, permuté, mauvaise taille = refus typé) et re-vérifient taille,
  sha256 global et inspection de l'image réassemblée.
- **Paire cohérente liée au plan** : avant/après même format, même
  résolution, octets différents (identiques = `preview_unchanged`) ;
  `manifest_hash` = sha256 du JSON canonique à domaine séparé
  (`yourcut.preview-transport-sim/1`) liant `plan_hash`, timecode, fps
  (liste fermée), les deux références complètes (chunks inclus),
  `created_at`/`expires_at`.
- **Expiration** : TTL 1..900 s, refus à la borne `now >= expires_at`
  (`preview_expired`), daté dans le futur au-delà de 60 s de skew
  (`preview_not_yet_valid`), horloge injectée **monotone** côté gate,
  refusals inclus (`clock_regression`) — la purge des registres à
  expiration ne peut ainsi jamais rouvrir un rejeu.
- **Gate d'approbation** (`PreviewTransportGate`) : `authorize_approval`
  refuse sans reçu si aucune livraison n'a été déclarée pour **cette
  session** (`delivery_not_declared` — le hash exact copié depuis le
  manifeste texte ne suffit pas), si `seen_manifest_hash` diverge, si
  expiré, en cas de rejeu d'`approval_id` ou du manifeste
  (`approval_replayed`), de double déclaration (`delivery_replayed`) ou
  de registre plein (`gate_saturated`, fermé, jamais d'éviction).
  `declare_delivery` exige de re-présenter les octets exacts avant **et**
  après correspondant aux références (`image_absent` /
  `delivered_image_mismatch` sinon ; déclarations refusées n'ouvrent
  rien). Livraison consommée atomiquement sous verrou à l'approbation :
  32 approbations concurrentes → exactement 1 reçu + 31 refus.

## Démo

```bash
python3 -m yourcut.catalogue.preview_transport_sim.demo
# manifeste: sha256:07a9c1d7…  avant pv_580a4b36… (607 octets)
# sans livraison déclarée -> refus: delivery_not_declared
# livraison déclarée: 1020 expire 1300 ; approbation: appr-1 à 1030
# rejeu -> refus: approval_replayed
# image après absente -> refus: image_absent
# à expires_at -> refus: preview_expired ; démo OK
```

Les PNG de la démo/des tests sont des fixtures synthétiques décodables
générées dans `demo.synthetic_png` ; les en-têtes JPEG/WebP des tests
sont minimaux (parseur seulement). Le prototype lui-même ne génère
aucune image.

## Preuves exactes

```bash
PYTHONDONTWRITEBYTECODE=1 python3 -m unittest \
  yourcut.catalogue.preview_transport_sim.tests.test_preview_transport_sim
# Ran 36 tests in 1.559s — OK
# TestConcurrency relancé 10× : 10 OK
python3 -m py_compile yourcut/catalogue/preview_transport_sim/*.py \
  yourcut/catalogue/preview_transport_sim/tests/*.py   # OK
python3 -m yourcut.catalogue.preview_transport_sim.demo  # démo OK (ci-dessus)
```

36 tests : 8 inspection (formats, troncature, CRC, VP8X seul refusé),
5 bornes octets/dimensions/pixels, 8 manifeste/parsing strict/objet
forgé, 2 chunks multi-chunks et refus, 12 gate fail-closed, 1
concurrence (threads). Passe critique intégrée : canvas VP8X seul
initialement accepté comme image (corrigé + test), gardes de longueur
avant regex, taille de mapping chunks bornée avant itération,
saturation vérifiée avant l'inspection coûteuse des octets.

## Limites assumées / non vérifié (explicite)

- **Pas de décodage pixel** : l'inspection est structurelle (en-têtes,
  CRC PNG, bornes). Un PNG à IDAT zlib invalide mais CRC correct, ou un
  JPEG à données entropiques invalides, passerait ici. Le transport réel
  devra décoder (ou faire confiance au rendu Craft qui a produit les
  octets) avant émission. Aucun rendu Craft/FFmpeg réel n'est prouvé.
- **Déclaration ≠ vision** : `declare_delivery` prouve que le transport
  détenait les octets exacts des deux côtés au moment de déclarer, pour
  cette session. Elle ne prouve ni l'émission effective vers un client
  MCP/vision, ni que le modèle a traité les pixels. Seul le code
  transport réel, après émission des blocs image, doit l'appeler ;
  aucun transport MCP n'est câblé ni vérifié ici.
- **État en mémoire** : livraisons et anti-rejeu perdus au redémarrage ;
  concurrence intra-processus seulement. Persistance = socle jobs à
  brancher à l'intégration.
- **Horloge monotone stricte** : un appel refusé avec un `now` futur
  bloque ensuite tout appel daté plus tôt (`clock_regression`,
  fail-closed assumé) ; l'appelant doit fournir un temps réel monotone.
- **Changements non visuels** (audio seul, métadonnées) : paire
  identique refusée par design ; autre gate, pas un contournement.
- Bornes (2 Mio, 320 px min, TTL 900 s, chunk 256 Kio, fps fermés)
  simulées, à valider sur rendus réels et client MCP réel avant
  branchement. MCP `yourcut.*` en toute dernière étape, hors zone.
