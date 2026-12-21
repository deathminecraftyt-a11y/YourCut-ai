# P0 — Aperçus image avant/après pour l'IA + jobs persistants

Audit et contrat, 2026-12-21. Zone exclusive : ce document et
`yourcut/catalogue/p0_apercus/` (logique pure + tests). Aucun fichier
`yourcut/mcp/` touché, aucun commit — l'intégration est à décider par le
coordinateur.

## 1. Constat d'audit (preuves dans le code)

### 1.1 Aucun aperçu image n'est renvoyé à l'IA

- `yourcut/core/read_tools.py`, section « aperçus (références seulement,
  jamais le média) » : `preview_frame` et `preview_contact_sheet` renvoient
  un `artifact_id`, un hash et des métadonnées — explicitement « jamais de
  contenu image ». Si aucun aperçu n'est stocké : `preview_unavailable`,
  car « la lecture ne rend pas d'image ».
- `plan_preview` (`yourcut/core/plan.py`) renvoie un diff JSON + `plan_hash`
  + expiry : l'approbation humaine/IA porte sur du texte, jamais sur une
  image vue.
- Conséquence : une IA de montage ne peut pas *voir* le résultat d'un plan
  (cadrage, titre, étalonnage, sous-titre) avant approbation. Elle approuve
  à l'aveugle, ou l'humain doit ouvrir l'app pour vérifier — exactement ce
  que YourCut « pensé d'abord pour les IA » doit éviter.

### 1.2 Les jobs ne sont pas persistants

- `yourcut/mcp/jobs.py` le déclare : « Les jobs sont en mémoire : un
  redémarrage du serveur les perd ». Idempotence, progression et annulation
  existent, mais seulement dans le processus.
- Conséquence : un rendu/captions/voix de plusieurs minutes disparaît au
  redémarrage du serveur MCP local ; l'IA ne peut ni suivre ni reprendre,
  et une relance aveugle risque la double génération.

## 2. Contrat — aperçu avant/après (`previews.py`)

| Règle | Détail |
|---|---|
| `asset_id` hashé | `pv_<sha256 hex>` des octets exacts : adressé par contenu, immuable, dédupliqué. Mêmes octets = même id ; octets substitués = `preview_hash_mismatch` (re-vérifié avant émission du bloc image). |
| Paire avant/après | `before` = révision de base, `after` = état proposé, même `at_ticks`, même timeline. Paire identique refusée (`preview_unchanged`) : pas d'aperçu simulé, choisir un autre instant ou le déclarer. |
| Liaison au plan | `pair_hash = sha256(projet, timeline, base_revision, plan_hash, at_ticks, before_asset_id, after_asset_id)` : impossible de montrer l'image d'un autre plan/projet/instant. |
| Image réellement renvoyée | Bloc image MCP `{type:"image", data:<base64>, mimeType, asset_id, role}` via `image_content_block()` — c'est lui qui permet à l'IA de voir. Le descripteur structuré (`PreviewPair.to_dict()`) ne contient ni octets, ni base64, ni chemin, ni URL. |
| Bornes | Liste fermée `image/png|jpeg|webp`, signature magique vérifiée contre le type déclaré, ≤ 2 Mio, ≤ 1920 px par côté. Un aperçu n'est pas un export. |
| Approbation | Porte sur `plan_hash` + `pair_hash` exacts (comparaison constante), expire en 15 min (`preview_expired`), nonce à usage unique (`approval_replayed`). Fail-closed. |

Flux cible : `plan_preview` → rendu avant/après au même instant (job
persistant §3, kind non sensible ou lié au plan) → réponse MCP contenant le
descripteur + 2 blocs image → approbation sur `pair_hash` → `apply` existant
(hash + révision, inchangé).

## 3. Contrat — jobs persistants (`jobs.py`)

| Règle | Détail |
|---|---|
| Persistance | Enregistrement JSON versionné (`schema_version: 1`), écriture atomique tmp + `os.replace` + fsync, dans un répertoire fourni par l'appelant (bundle du projet côté produit). Store corrompu = `job_store_corrupt`, jamais d'état deviné. |
| États fermés | `queued → running → succeeded\|failed\|cancelled`, `running → interrupted → queued`. Toute autre transition = `invalid_transition` ; terminaux immuables ; progression monotone 0..1 ; aucun résultat partiel publié pour failed/cancelled/interrupted. |
| Reprise | Au démarrage, `recover()` : `running` au bail expiré (heartbeat > 90 s) → `interrupted`, checkpoint conservé, `requeue()` → reprise. `queued` survit tel quel ; bail encore valide (autre processus) non touché. Tentatives plafonnées à 3 (`attempts_exhausted`), pas de boucle infinie. |
| Idempotence durable | Même clé + mêmes paramètres = même job, **même après redémarrage** ; paramètres différents = `idempotency_conflict`. Clé stockée uniquement hashée, jamais exposée. |
| Approbation | Kinds sensibles `render\|voice\|export` refusés sans `plan_hash` approuvé (`approval_required`) ; `pair_hash` d'aperçu avant/après liables au job. Fail-closed, comme l'existant, mais durable. |
| Hygiène | Params/checkpoint/result JSON bornés (64 Kio), clés de type secret et chemins absolus refusés à la création — référencer par `asset_id`. |

## 4. Preuve

`yourcut/catalogue/p0_apercus/tests/test_p0_apercus_jobs.py` — 19 tests,
logique pure (horloge injectée, répertoire temporaire, aucun rendu/thread/
réseau), verts le 2026-12-21 :

```bash
python3 -m unittest yourcut.catalogue.p0_apercus.tests.test_p0_apercus_jobs
# Ran 19 tests — OK
```

Couverts : asset_id = hash du contenu, descripteur sans octets/chemin/URL,
bloc image décodable à l'octet près, substitution refusée, paire inchangée
refusée, bornes type/taille/dimensions, `pair_hash` liant plan/projet/
instant/révision, approbation exacte/expirée/rejouée, persistance et
idempotence après redémarrage simulé, kind sensible sans plan refusé,
secrets/chemins refusés, cycle de vie + progression monotone, reprise avec
checkpoint, bail vivant non récupéré, plafond de tentatives, store corrompu
refusé.

## 5. Non vérifié / reste à intégrer (hors zone exclusive)

- **Non branché** : ni rendu réel avant/après (moteur FFmpeg/Craft), ni
  émission de blocs image par le serveur MCP, ni remplacement du
  `JobManager` en mémoire par ce store. Décision et branchement :
  coordinateur, dans `yourcut/mcp/` et `yourcut/core/`.
- Le registre anti-rejeu d'approbation est en mémoire dans `previews.py` ;
  sa persistance durable doit rejoindre le store de jobs (ou le journal du
  bundle) lors de l'intégration.
- Concurrence multi-processus sur un même store : non traitée (un serveur
  local par bundle supposé) ; verrou fichier à ajouter si ce modèle change.
- Rétention/purge des jobs terminaux et des assets d'aperçu : à définir
  (l'existant borne déjà la rétention en mémoire).
- Aucun test sur appareil réel ni avec un vrai client MCP vision : l'IA
  recevant les blocs image reste à prouver de bout en bout.
