# Agent 14/15 — Guide MCP + manifeste + erreurs/pagination/jobs (2026-12-23)

Lecture seule. Aucun code modifié, aucun push, aucune écriture MCP.
Méthode : skill `critic-loop` (passe adversariale), doc connecteur relue,
`ecosystem.guide` appelé en premier, puis `tools/list`, puis sondes
lecture seule uniquement. Dépôts locaux sales (autres agents en cours) :
constats locaux datés de l'état vu, pas d'un commit propre.

## Preuves live (2026-12-23 ~02:23 CET)

- `ecosystem.guide` = **v1.23.0**, 188 exemples.
- `tools/list` = **188 outils** (yourcut 81, search 39, wiki 32, chat 22,
  ecosystem 5, hub 4, releases 3, cli 2), 101 `readOnlyHint=true`,
  `outputSchema` 188/188.
- Parité guide ↔ tools/list : **exacte** — exemples 188/188 sans doublon,
  `commandes` 188 (7+22+32+39+7+81), diff symétrique ∅, aucun exemple
  avec argument inconnu ou requis manquant. Références du guide absentes
  de tools/list = uniquement les 3 exclus honnêtes
  (`yourcut.voice_generate/render_create/export_interchange`, cités comme
  non branchés) + préfixes `*.community_`.
- Sondes lecture : `yourcut.job_list{limit:5}` OK (appareil lié,
  jobs=[], total=0, truncated=false, kinds qa_report/render) ;
  `yourcut.job_status{job_id inexistant}` = isError structuré ;
  `yourcut.status` OK ; `hub.skills_list` offset 0 et 100000 OK
  (total=723, returned 2 puis 0) ; `wiki.search{limit:2}` total=3 ;
  `yourcut.job_list{limit:0}` = erreur JSON-RPC (message client générique).

## P0 — incohérences de version/surface (à corriger avant de promettre)

1. **Connecteur en avance sur le live** : `CONNECTOR.md` annonce guide
   **v1.24.0, 197 outils, 90 yourcut.*** (allowlist 197) alors que le
   serveur live sert **v1.23.0, 188, 81**. Le guide lui-même exige
   « bump GUIDE_VERSION dans le même lot que docs et connecteur, jamais
   l'un sans les autres » : la règle est violée côté doc. Une IA qui lit
   le connecteur promettra 9 outils yourcut absents (SoundCraft DAW,
   voice_generate, render_create, export_interchange…).
   → Soit déployer v1.24.0, soit redescendre le connecteur à v1.23.0/188.
2. **Trois comptes YourCut incompatibles** : tools/list expose **81**
   yourcut.* ; `yourcut.status` répond `wired_tools: 83,
   excluded_not_wired: []` (« les 83 outils branchés dispatchent ») ;
   le manifeste local déclare **83 tools_exposed**. 83 = 74 montage +
   9 ? ; 81 = 7 méta + 74 montage. Le statut compte donc les outils
   montage du manifeste sans les 7 méta, mais le dit comme total
   dispatchable — faux pour une IA qui compare à tools/list.
   → Un seul compteur, défini : `exposed = len(tools/list yourcut.*)`,
   plus éventuellement `wired_montage` nommé comme tel.
3. **Manifeste périmé dans son statut** : `manifeste.json` (régénéré,
   `--check` OK, 83 outils, sha256:8ca28a74…) dit
   `deployment.status: "not_deployed"`, `feature_flag_default: false`,
   guide chapter « à régénérer avant tout déploiement » — alors que
   YourCut est live. Et son périmètre ≠ live : manifeste seul =
   audio_session_*/audio_bounce_create/audio_plugin_list/
   audio_command_list + voice_generate/render_create/export_interchange
   (9) ; live seul = les 7 méta (status/capabilities/device_*/
   pairing_*/command_status). Le manifeste ne décrit donc ni la surface
   exposée ni les méta du relais.
   → Ajouter au manifeste les 7 méta (source serveur MCP) ou un champ
   explicite `meta_tools_hors_manifeste`, passer status=deployed avec
   version de guide, et un test de parité manifeste ↔ tools/list live
   (ou snapshot versionné) dans le même lot que chaque bump.

## P1 — format d'erreur : presque unique, trous réels

- Format observé (bon) : `isError:true` +
  `structuredContent.error = {code, message, retryable, details}`.
  Ex. réel : `job_not_found`, retryable=false, details.approval_level.
- **Codes émis non documentés dans le guide** : `job_not_found` absent
  des 35 clés `erreurs` du guide ; idem, côté code YourCut,
  `job_not_queued`, `job_interrupted`, `render_failed`,
  `engine_refusal`, `connector_unavailable` (grep `yourcut/mcp/`).
  Le `errors_contract` du manifeste ne couvre que 4 codes
  (approval_required, insufficient_scope, tool_not_available,
  yourcut_not_linked). Une IA ne peut pas décider retry/stop sur un
  code inconnu autrement qu'au message libre.
  → Registre d'erreurs unique généré : chaque code émis (serveur MCP +
  appareil YourCut) avec `retryable`, `hint`, action IA ; test qui
  échoue si un code du code source n'est pas au registre/guide.
- **Erreurs de protocole hors format** : arguments invalides
  (limit=0) = JSON-RPC -32602, et le client connecteur l'écrase en
  « MCP returned a JSON-RPC error; the operation was not replayed »
  sans le détail « Invalid arguments: … » promis par le guide.
  L'IA ne sait pas quel champ corriger.
  → Le client doit relayer code+message JSON-RPC ; idéalement le
  serveur rend aussi ces erreurs en `{error:{code:"invalid_arguments",
  details:{field,…}}}`.
- `details` présent en réel mais le guide annonce
  `{error:{code,message,retryable}}` : aligner le guide (details/hint
  optionnels) pour que les IA lisent `approval_request_id` etc.

## P1 — pagination/curseurs : honnête mais incomplète côté YourCut

- Guide correct et prouvé : pas d'offset/cursor serveur, `limit`+`total`,
  exceptions `search.live_events` (since_seq→last_seq) et
  `hub.skills_list` (limit/offset, prouvé offset 100000 → returned=0,
  total exact). Défauts/bornes déclarés dans inputSchema (vérifié :
  job_list 50 [1,200], wiki.search 20 [1,100], live_events 100 [1,300]).
- **YourCut : `truncated` jamais mentionné dans le guide** (0 occurrence)
  alors que c'est le signal réel des listes yourcut (prouvé job_list :
  total/limit/truncated). Une IA guidée par `total` seul peut croire
  avoir tout vu.
- **outputSchema sous-déclarés** : `yourcut.job_list` ne déclare que
  {status, command_id, device_id, device_linked, note} alors que la
  réponse réelle porte jobs/total/limit/truncated/kinds/… ;
  `lut_list`, `publish_list`, `template_list` déclarent total sans
  truncated ni limit. 75/81 yourcut.* n'ont que `status` en required.
  `additionalProperties:true` rend ça légal, pas utile : le guide dit
  « n'invente aucun champ absent » du schéma, donc jobs/total sont
  formellement illisibles pour une IA stricte.
  → Déclarer jobs/total/limit/truncated (+ item schema) dans chaque
  liste ; required = champs toujours présents (prouvés par sonde).
- Aucun curseur YourCut : au-delà de limit max 200, impossible de
  parcourir >200 assets/jobs/projets. Le guide dit « resserrer la
  requête » mais asset_list/job_list n'ont pas de filtre pour resserrer.
  → Curseur opaque `cursor`/`next_cursor` (ou offset) sur les listes
  yourcut, ou filtres réels ; documenter dans le guide.

## P2 — jobs : contrat d'état non exposé

- Outils : job_start (kind+idempotency_key requis, priority),
  job_status/job_cancel/job_priority_set (job_id), job_list (limit),
  render_status (project_id requis + render_id/limit) — ce dernier
  mélange statut unitaire et liste, à clarifier dans le guide.
- États réels côté code : queued|running|succeeded|failed|cancelled
  (+ failed/job_interrupted après arrêt, jamais relancé seul) — **non
  énumérés** dans l'outputSchema live (status libre) ni dans le guide.
  Kinds découverts seulement via job_list.kinds (qa_report, render)
  avec approval_level ; `kind` de job_start sans enum dans le schéma
  vu. Une IA ne peut ni poller proprement (quand arrêter ?) ni choisir
  un kind sans sonde préalable.
  → Enum status + kinds dans les schémas, workflow guide « poll
  job_status jusqu'à état terminal, backoff, job_interrupted =
  relancer seulement sur demande », erreurs job_* au registre (P1).
- Positif : idempotency_key requis sur job_start, approval_level par
  kind exposé, persistent_store/store_warning_fr honnêtes dans job_list.

## Guide régénéré depuis tools/list : état

- Aujourd'hui le guide live est **cohérent** avec tools/list (parité
  exacte prouvée ci-dessus) mais rien ne prouve qu'il est *généré* :
  le dépôt local quantum-mcp est ancien (HEAD v1.6.0, arbre sale avec
  yourcut-device.js non commité) — impossible d'auditer localement la
  génération v1.23.0. Le test `guide-parity.test.js` local est donc
  hors d'âge par rapport au live.
  → Resync du dépôt sur le déployé, génération du guide (commandes +
  exemples) depuis le registre d'outils, test de parité en CI bloquant
  tout bump sans guide/connecteur/manifeste alignés (la règle existe
  déjà dans `mise_a_jour`, il manque la machine qui l'impose — la
  dérive v1.24.0/197 du connecteur en est la preuve).

## Non vérifié (honnête)

- Aucune écriture testée (interdite ici) : job_start/cancel/priority,
  approval_required réel, insufficient_scope réel (scope complet ici).
- Pagination >200 éléments non testée (0 job, listes vides/petites).
- Dépôt quantum-mcp déployé non inspecté (local ≠ live) ; manifeste lu
  dans l'état sale du 2026-12-23, `--check` vert à cet instant.
