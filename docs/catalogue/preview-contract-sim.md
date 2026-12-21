# Prototype contrat d'aperçu avant/après IA — gate fail-closed (simulation)

Date : 2026-12-21. Zone exclusive : ce document +
`yourcut/catalogue/preview_contract_sim/` (`contract.py`, `__init__.py`,
`tests/test_preview_contract_sim.py`). **Aucun câblage produit, aucun
commit/push** : logique pure, bibliothèque standard seule, temps injecté
(secondes epoch entières), aucune E/S.

## Contexte

Synthèse P0/P1 (`synthese-p0-p1.md`, section aperçus/jobs) : le produit
ne renvoie à l'IA que des références d'aperçu, « jamais d'image
renvoyée à l'IA » ; `p0_apercus/previews.py` définit déjà une paire
avant/après liée au `plan_hash`, mais rien ne **refuse** une approbation
présentée sans image. Ce prototype simule ce gate manquant, distinct du
P0 : références bornées + livraison serveur exigée + usage unique.

Passe critique intégrée : le `preview_hash` est lisible dans le
descripteur texte, donc le présenter ne prouve pas la vision (hash
copiable). L'autorité est donc côté serveur : le transport enregistre
l'émission des blocs image (`record_delivery`, par session) et
`authorize` exige cette livraison, consommée à l'approbation.

## Contrat livré (`contract.py`)

- **Référence image bornée** (`ImageRef`, gelée, validée à la
  construction) : `asset_id = pv_<sha256 hex>` adressé par contenu,
  cohérent avec le champ `sha256` ; aucun chemin libre, URL ou
  identifiant arbitraire (`free_path_forbidden`). Format en liste
  fermée (`image/png|jpeg|webp`, pas de SVG/GIF), `size_bytes`
  1..2 Mio, côtés 1..1920 px, pixels ≤ 1920×1080, grand côté ≥ 320 px
  (en dessous, rien à juger), `timecode_ticks` entier ≥ 0. Booléens,
  flottants et chaînes numériques refusés partout.
- **Paire cohérente** (`PreviewContract`) : avant/après même
  `timecode_ticks`, même résolution, même format, `asset_id`
  différents (paire identique = `preview_unchanged` : aucun changement
  visible à juger à cet instant). `fps` en liste fermée (24000/1001,
  24, 25, 30000/1001, 30, 50, 60000/1001, 60), TTL 1..900 s.
- **Liaison au plan** : `preview_hash = sha256:` du JSON canonique
  (clés triées, domaine séparé `yourcut.preview-contract-sim/1`) de
  `plan_hash`, des deux références complètes, du fps, de
  `created_at`/`expires_at`. Altérer un champ (plan, asset substitué,
  dimension, expiration…) casse le hash. Lecture non fiable stricte
  (`contract_from_dict`) : clés exactes, clés `path/url/data/base64/…`
  refusées explicitement, version exacte, hash re-dérivé. Un objet
  forgé sans `__init__` (`object.__new__`) est re-validé par le gate.
- **Gate fail-closed** (`PreviewGate.authorize`) : refus typé, aucun
  reçu, si aperçu absent (`preview_absent`), `seen_preview_hash`
  absent/divergent, aucune livraison serveur pour la session
  (`preview_absent` — hash copié insuffisant), plan attendu divergent
  (`preview_hash_mismatch`), plan remplacé depuis le rendu même non
  expiré (`stale_plan`, l'hôte appelle `expect_plan` à chaque nouveau
  plan), aperçu expiré à la borne `now >= expires_at`
  (`preview_expired`), daté dans le futur au-delà de 60 s de skew
  (`preview_not_yet_valid`), rejeu d'`approval_id` ou du même aperçu
  (`approval_replayed`), registre anti-rejeu plein (`gate_saturated` :
  fermé, jamais d'éviction qui rouvrirait le rejeu).
- **Livraison serveur** (`record_delivery`) : appelée par le transport
  au moment d'émettre les blocs image avant+après vers une session ;
  refuse un contrat expiré, forgé ou d'un plan déjà remplacé. La
  livraison est consommée par l'approbation réussie.
- **Concurrence simulée** : contrôle-et-consommation atomiques sous
  verrou. 32 approbations simultanées de la même paire → exactement
  1 reçu + 31 `approval_replayed` ; course approbation/remplacement de
  plan (50 itérations) → reçu sur l'ancien plan **ou** `stale_plan`,
  jamais d'autre issue. Reçu liant `approval_id`, `plan_hash`,
  `preview_hash`, les deux `asset_id`, timecode et instant.

## Preuves exactes

```bash
PYTHONDONTWRITEBYTECODE=1 python3 -m unittest \
  yourcut.catalogue.preview_contract_sim.tests.test_preview_contract_sim
# Ran 40 tests in 0.463s — OK
# TestConcurrency relancé 20× : 20 OK
python3 -m py_compile yourcut/catalogue/preview_contract_sim/*.py \
  yourcut/catalogue/preview_contract_sim/tests/*.py   # OK
```

40 tests : 4 positifs (aller-retour, bornes max/portrait, descripteur
sans chemin/URL/base64, gel), 13 gate fail-closed (absent, hash copié
sans livraison, livraison autre session, expiré à la borne, plan
remplacé, rejeu, saturation, objet forgé…), 5 altération/parsing,
6 bornes de référence, 8 cohérence de paire, 2 concurrence (threads).

## Limites assumées / non vérifié (explicite)

- **Aucun rendu réel Craft/FFmpeg** : les `asset_id` des tests sont des
  hash de graines synthétiques ; rien ne prouve qu'avant/après rendus
  au même timecode existent, ni que les dimensions/tailles déclarées
  correspondent à de vrais octets (pas de vérification de signature
  magique ici — elle existe dans `p0_apercus`, à brancher côté
  transport avant émission).
- **Aucun transport MCP** : `record_delivery` simule l'enregistrement
  d'émission ; l'émission réelle de blocs image vers un client vision,
  et le fait que le modèle traite effectivement les pixels, restent
  **non vérifiés**. Le gate prouve l'émission serveur, pas la vision.
- **État en mémoire** : livraisons et anti-rejeu perdus au redémarrage
  (persistance = store de jobs P0, socle commun à brancher) ;
  concurrence intra-processus seulement, pas multi-processus.
- **Changements non visuels** (audio seul, métadonnées) : paire
  identique refusée par design ; ils relèvent d'un autre gate, pas
  d'un contournement de celui-ci.
- Bornes (2 Mio, 320 px min, TTL 900 s, fps fermés) simulées, à
  valider sur rendus réels et client MCP réel avant branchement.
  Intégration : étape 4 de la synthèse (socle jobs + aperçus), MCP
  `yourcut.*` en toute dernière étape.
