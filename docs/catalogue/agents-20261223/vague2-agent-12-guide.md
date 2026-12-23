# Vague 2 — Agent 12 : guide MCP régénéré depuis le vrai `tools/list` (2026-12-23)

Lecture seule stricte : aucune écriture MCP, aucun push, aucun fichier
partagé/dépôt distant modifié. Seul ce rapport est créé. Méthode :
skill `critic-loop`, rapport agent-14 relu, connecteur
`custom.quantum-mcp/CONNECTOR.md` relu, `ecosystem.guide` appelé en
premier, puis `tools/list`, puis sondes lecture seule uniquement
(2026-12-23 ~02:52–02:57 CET, via le client du connecteur).

## Verdict

Le P0 principal de l'agent-14 est **résolu en live** : le serveur sert
désormais guide **v1.24.0 / 197 outils / 90 `yourcut.*`**, aligné sur le
connecteur et son allowlist. La parité guide ↔ `tools/list` régénérée
ci-dessous est **exacte au niveau des ensembles** (pas seulement des
compteurs). Restent : compteurs lecture/écriture périmés dans
`CONNECTOR.md`, statut de déploiement périmé dans le manifeste local,
et les trous erreurs/pagination de l'agent-14 toujours ouverts dans le
guide live (`truncated` et `job_not_found` : 0 occurrence).

## 1. Guide live : version et compteurs régénérés depuis `tools/list`

`ecosystem.guide` = **v1.24.0**, 197 exemples, 35 clés `erreurs`.
`ecosystem.status` confirme `guide_version: 1.24.0` (services ok, sauf
Trustpilot `expected_blocked`). `tools/list` = **197 outils**, 0 doublon,
`outputSchema` 197/197, **104 `readOnlyHint=true` / 93 `false`**.

| Préfixe | Total | Lecture | Écriture |
|---|---:|---:|---:|
| yourcut | 90 | 43 | 47 |
| search | 39 | 19 | 20 |
| wiki | 32 | 18 | 14 |
| chat | 22 | 12 | 10 |
| ecosystem | 5 | 5 | 0 |
| hub | 4 | 3 | 1 |
| releases | 3 | 3 | 0 |
| cli | 2 | 1 | 1 |
| **Total** | **197** | **104** | **93** |

Empreintes des ensembles triés (sha256 tronqué, noms joints par `\n`) —
la régénération est reproductible et les trois surfaces coïncident :

- `tools/list` (197) = `b5e999277be491f6`
- guide `commandes` (197 = 7 écosystème+cli, 22 chat, 32 wiki,
  39 search, 7 hub/releases, 90 yourcut) = `b5e999277be491f6`
- guide `exemples[].outil` (197, 0 doublon) = `b5e999277be491f6`
- `yourcut.*` live (90) = `3386423fd1d45726`

## 2. Parité guide ↔ `tools/list` (yourcut inclus)

- Diff symétrique exemples ↔ tools/list : **∅** ; commandes ↔
  tools/list : **∅** ; sous-ensemble yourcut : 90/90 des deux côtés.
- Exemples : aucun argument inconnu, aucun requis manquant, vérifié
  contre chaque `inputSchema` (197/197).
- Références du guide absentes de tools/list : uniquement les préfixes
  `chat|wiki|search|yourcut.community_` (cités comme non branchés pour
  YourCut) et `search.apk` (nom de fichier) — aucun outil fantôme.
  Contrairement à v1.23.0, `voice_generate`/`render_create`/
  `export_interchange` sont maintenant de vrais outils exposés.
- `ecosystem.parity` : `disponible_mcp` = 22+32+39+7+90+7 = **197**,
  cohérent. `cli.catalog` : total dispatchable **195** (= 197 − les
  2 `cli.*`, récursion interdite), `skipped_invalid: 0`.
- Allowlist du client connecteur (`bin/client.py`) : 197 noms, diff
  avec tools/list = ∅. `CONNECTOR.md` cite les 197 outils (+
  `wiki.session_assertion`, action du pont Chat, pas un outil MCP).
- **P1 — compteurs du connecteur périmés** : les en-têtes de
  `CONNECTOR.md` annoncent encore « Lecture 101 / Écriture 87 »
  (somme 188, l'ancienne surface v1.23.0) alors que le live donne
  **104/93** et que ses propres sous-compteurs YourCut (43/47) sont
  justes. À corriger dans le même lot que tout bump (règle du guide).

## 3. Écart 83 local vs 90 live : expliqué, ensembles prouvés

Ce n'est pas une dérive, ce sont deux périmètres différents — prouvé
par égalité d'ensembles, pas par les seuls nombres :

- **83 dispatch** (montage, ce dépôt) = manifeste local
  `docs/mcp-quantum/manifeste.json` (`tools_exposed: 83`, 38 read /
  45 write, approbations 42 `none` / 16 `plan` / 25 `enhanced`) =
  `yourcut.capabilities` live (`tools_read` 38 + `tools_write` 45,
  `approval_levels` 83, mêmes niveaux outil par outil). Empreinte
  commune : `7024a9cb58a6ee6b`. Diff manifeste ↔ capabilities : ∅.
- **90 exposés** = 83 dispatch + **7 méta relais** côté serveur MCP,
  hors manifeste : `yourcut.status`, `yourcut.capabilities`,
  `yourcut.device_status`, `yourcut.pairing_start`,
  `yourcut.pairing_status`, `yourcut.device_revoke`,
  `yourcut.command_status` (5 lecture / 2 écriture → 43/47 au total).
  `yourcut.*` live − manifeste = exactement ces 7 ; manifeste − live = ∅.
- Le guide live l'explique (`etat_reel` et workflow YourCut : « 7 méta
  + 83 montage branchés »), et les docs locales récentes aussi
  (`docs/mcp-quantum/README.md`, `ERREURS-PAGINATION.md`).
- **P1 — le manifeste se contredit encore** : `deployment.status:
  "not_deployed"`, `feature_flag_default: false`, guide chapter « à
  régénérer avant tout déploiement », alors que la surface est live
  (guide v1.24.0). `errors_contract` ne couvre toujours que 4 codes.
  À régénérer par le mainteneur du manifeste (non touché ici).
- **P2 — `yourcut.status`** répond `wired_tools: 83`,
  `excluded_not_wired: []`, note « les 83 outils branchés dispatchent »
  sans jamais donner le total exposé 90 : exact pour le dispatch,
  trompeur seul. Ajouter `exposed_tools: 90` / `meta_tools: 7` ou
  renvoyer explicitement à `tools/list` dans la note.

## 4. Sondes lecture seule : erreurs et pagination

Appareil YourCut lié au moment des sondes (`device_linked: true`,
2 appareils vus par `yourcut.device_status` ; dispatch réel prouvé par
les réponses ci-dessous, identité des appareils non relevée).

| Sonde | Résultat |
|---|---|
| `ecosystem.services/status/parity` | OK ; status guide 1.24.0 |
| `ecosystem.whoami` | 1er appel HTTP 504 (client, non rejoué), retry OK, identité via pont Chat — transitoire, à surveiller |
| `yourcut.status/device_status` | OK, lié, `wired_tools: 83` |
| `yourcut.job_list{limit:5}` | OK : jobs=[], total=0, limit=5, truncated=false, kinds=[qa_report, render] |
| `yourcut.project_list{limit:2}` | OK : 1 projet, total=1, truncated=false |
| `yourcut.template_list{limit:2}` | OK : 2/6, **truncated=true** |
| `yourcut.effect_catalog{limit:2}` | OK : 2/22, truncated=true |
| `yourcut.audio_plugin_list{}` | OK : 32 plugins SoundCraft, total=32 |
| `yourcut.audio_command_list{limit:2}` | OK : 2/524 commandes moteur, truncated=true, 20 opérations typées |
| `hub.skills_list` offset 0 / 100000 | OK : total=723 exact, returned 2 puis 0 |
| `wiki.search{limit:2}` | OK : total=3, sort=relevance |
| `yourcut.job_status{job_id inexistant}` | `isError` structuré : `{code: job_not_found, retryable: false, details: {approval_level: none}}` |
| `yourcut.job_list{limit:0}` | Erreur JSON-RPC **masquée par le client** : « MCP returned a JSON-RPC error; the operation was not replayed », sans le détail promis par le guide |
| `yourcut.pairing_status{}` (requis manquant, sonde volontaire) | Même masquage client — le champ fautif (`pairing_id`) est invisible pour l'IA |

### Erreurs — trous confirmés en v1.24.0 (inchangés depuis agent-14)

- **P1** `job_not_found` (émis en réel ci-dessus) toujours **absent des
  35 clés `erreurs`** du guide ; idem les codes YourCut relevés par
  l'agent-14 (`job_not_queued`, `job_interrupted`, `render_failed`,
  `engine_refusal`, `connector_unavailable`). Registre d'erreurs unique
  généré + test anti-dérive toujours à faire.
- **P1** Arguments invalides : le guide promet `-32602 « Invalid
  arguments: … »`, mais le client connecteur écrase le message (2
  preuves ci-dessus). L'IA ne sait pas quel champ corriger. Le client
  doit relayer code+message ; idéalement le serveur rend aussi
  `{error:{code:"invalid_arguments", details:{field}}}`.
- Positif : le format structuré `{code, message, retryable, details}`
  est réel et stable ; le guide documente `details.approval_request_id`
  pour YourCut (7 occurrences), mais pas le format général avec
  `details` (1 occurrence) — aligner.

### Pagination — honnête, mais guide et schémas en retard

- **P1** `truncated` : **0 occurrence dans le guide live**, alors que
  c'est le signal réel des listes YourCut (prouvé : template/effect/
  audio_command à `truncated=true`). Une IA guidée par `total` seul
  peut croire avoir tout vu.
- **P1** `outputSchema` sous-déclarés, prouvés par les sondes :
  `job_list` ne déclare que l'enveloppe {status, command_id, device_id,
  device_linked, note} alors que la réponse porte jobs/total/limit/
  truncated/kinds ; `template_list` déclare total sans limit/truncated
  (pourtant renvoyés) ; `audio_command_list` renvoie truncated sans le
  déclarer (total sous le nom `engine_commands_total`). 26/90 yourcut.*
  n'ont que l'enveloppe en sortie, 84/90 `required=[status]` seul.
  `additionalProperties: true` rend ça légal, pas utilisable.
- Aucun curseur/offset YourCut : `limit` seul (défauts/bornes déclarés :
  listes 50 [1,200], catalogues 100 [1,200], history 50 [1,500],
  captions_get 200 [1,1000], audio_waveform 2000). Au-delà du max,
  `job_list`/`project_list` n'ont aucun filtre pour resserrer.
  Exceptions serveur prouvées : `hub.skills_list` limit/offset,
  `search.live_events` since_seq (schéma ; non sondé ici).
- Jobs : `job_start.kind` toujours sans enum (pattern libre), états
  queued/running/… non énumérés dans les schémas ; kinds découverts
  seulement via `job_list.kinds`. Workflow de polling à documenter.

## Critic-loop : ce qui ferait échouer une IA guidée par ce guide

1. Elle lit `CONNECTOR.md` (101/87) ou le manifeste (`not_deployed`)
   et sous-promet la surface — ou lit `yourcut.status` (83) et croit
   7 outils absents. Trois compteurs, trois vérités partielles.
2. Elle liste des templates/effets, voit `total`, ignore `truncated`
   (absent du guide et parfois du schéma) et présente une liste
   partielle comme complète.
3. Elle reçoit `job_not_found` ou une erreur d'arguments masquée et ne
   peut décider ni retry ni correction de champ.
4. Rien ne prouve que le guide est *généré* depuis le registre : la
   parité est exacte aujourd'hui (empreintes ci-dessus), mais sans
   test de parité bloquant en CI côté serveur MCP, la dérive v1.23/v1.24
   de l'agent-14 se reproduira au prochain bump. Le dépôt MCP distant
   n'a pas été inspecté ni modifié (hors périmètre de cette vague).

## Non vérifié (honnête)

- Aucune écriture MCP testée (interdite) : approbations plan/enhanced,
  `approval_required` réel, `insufficient_scope` (scope complet ici),
  élicitation.
- Pagination au-delà des max `limit` non testée (listes réelles petites :
  0 job, 1 projet, 6 templates, 22 effets, 524 commandes moteur).
- Génération du guide côté serveur (code du dépôt MCP distant) non
  inspectée ; seule la parité de la surface servie est prouvée.
- `search.live_events` since_seq non sondé (aucun appareil Search
  supposé) ; whoami 504 vu une fois, cause non établie.
