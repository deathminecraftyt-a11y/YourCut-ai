# Tâche 12 — Spécification du patch MCP Quantum unique (préparé, NON appliqué, NON déployé)

> Décision Nlox : YourCut entre dans le MCP Quantum unique **en toute
> dernière étape, quand tout est fini et prouvé**. Ce document prépare
> le patch exact à appliquer ce jour-là. Rien ici n'est live : aucun
> outil `yourcut.*`, aucun scope `quantum:yourcut:*` n'existe sur
> `https://quantum-mcp-nlox.vercel.app/mcp` (89 outils, guide v1.16.0
> au 2026-12-21, connecteur `custom.quantum-mcp`).
>
> Source de vérité des outils : `yourcut-mcp-manifest.json` (généré
> par `generer-manifest.py` depuis le serveur local réel + registre
> gelé + table des scopes, fail-closed sur tout écart). **Régénérer le
> manifeste le jour du déploiement** : les totaux ci-dessous sont ceux
> du 2026-12-21 et bougeront quand les canoniques seront branchés
> (tâche 6).

## État préparé au 2026-12-21 (prouvé localement)

| Surface | Nombre | Détail |
|---|---|---|
| Outils exposés par le patch | 41 | 32 branchés + 6 déclarés non branchés (refus typé `write_not_available`) + 3 service relais (`status`, `device_status`, `pairing_start`) |
| Lecture / écriture | 18 / 23 | scopes `quantum:yourcut:read` / `quantum:yourcut:write` (write inclut read, `quantum:full` inclut yourcut) |
| Canoniques non exposés | 34 | cœur gelé 72 ; restent CLI locale (`not_registered_yet`) tant qu'ils ne sont pas branchés — jamais annoncés dans `tools/list` |
| CLI | 41 commandes | `quantum yourcut <commande>` dérivées du registre par `cli-bridge` (voir §3) |

⚠️ État transitoire constaté le 2026-12-21 ~18:52 CET pendant la
préparation : le registre a basculé 8 canoniques en `branche`
(`template_list`, `render_estimate_size/time`, `export_preview`,
`preset_list`, `qa_check`, `qa_file_check`, `qa_catalog_list` —
branchement tâche 6 en cours par un autre agent) sans que le serveur
local ni `scopes.TOOL_SCOPES` les exposent encore. Le générateur
refuse alors de régénérer (fail-closed, preuve dans le checkpoint) :
le manifeste commité reste l'instantané cohérent 32+6+3. Régénérer
dès que serveur+scopes+registre sont de nouveau alignés ; les totaux
deviendront 40 branchés + 6 refus typés + 3 service = 49, canoniques
non exposés 26.

Ancien patch préparé (12 outils curatés, base 61→84 outils,
`docs/mcp-quantum-yourcut-preparation.patch`, branche
`yourcut-rebase-96`) : **périmé** — base dépassée (89 outils live) et
surface incomplète (ni les 38 enregistrés, ni le CLI complet). Il
reste utile comme référence du relais appareil (`yourcut-device.js` :
appairage code/QR 10 min, jeton hashé, file de commandes, pause/arrêt,
résultats expurgés), à rebaser, pas à appliquer tel quel.

## 1. Scopes et consentement (serveur MCP)

- Ajouter à `SCOPES` + `SCOPE_LABELS` (`server/src/tools.js`) :
  `quantum:yourcut:read` (« YourCut AI — lire vos projets de
  montage »), `quantum:yourcut:write` (« YourCut AI — modifier et
  rendre vos projets de montage ») — libellés déjà figés côté YourCut
  (`yourcut/mcp/scopes.py`, `CONSENT_LABELS_FR`).
- Même page d'auth unique, écran Tout accepter / Tout refuser /
  Choisir par service ; jamais au-delà des scopes demandés.
- `tools/list` filtré par scopes : sans le scope, l'outil n'est ni
  listé ni appelable. `plan_preview` en scope **write** malgré
  `readOnlyHint=true` (précédent `chat.message_draft`).
- **Scope ≠ approbation** : même `quantum:full` ne vaut jamais
  approbation d'écriture (voir §4).

## 2. Outils `yourcut.*` (serveur MCP)

- Générer les entrées `TOOLS` depuis le manifeste (nom, description,
  `inputSchema`, `outputSchema`, annotations, scope) — pas de copie
  manuelle : un script de génération côté MCP lit le manifeste commité
  dans YourCut, et un test de parité échoue si `tools/list` ≠ manifeste.
- Dispatch générique vers le relais appareil : action = nom sans
  préfixe (`project_list`, `clip_split`, …), arguments validés contre
  l'`inputSchema` côté serveur **et** revalidés côté backend local
  (défense en profondeur, allowlist fermée, aucun chemin/URL/shell,
  IDs opaques bornés).
- **Pas d'outil `yourcut.plan_apply` inventé** : l'ancien patch en
  avait un, le registre réel n'en a pas. Les écritures sont les outils
  réels (`clip_split`, `timeline_apply_operations`, …) appelés avec
  `plan_id`/`plan_hash`/`expected_revision`/`idempotency_key` après
  `plan_preview` + approbation locale exacte.
- Sans appareil lié : `device_not_linked` typé, jamais de projet,
  timeline ou rendu inventé. Appareil en pause/arrêt : aucune commande
  délivrée ni acceptée.

## 3. CLI complète via `cli.catalog` / `cli.run`

- Ajouter `yourcut: "YourCut AI by Quantum"` à `CLI_PROJECTS`
  (`server/src/cli-bridge.js`) et `"yourcut"` à l'enum `project` de
  `cli.catalog` (`server/src/tools.js`). C'est tout : le catalogue et
  le dispatch dérivent du registre `TOOLS`, donc les 41 commandes
  `quantum yourcut …` du manifeste apparaissent, filtrées par scopes.
- `cli.run` re-contrôle le scope cible et les approbations de l'outil
  cible ; aucun shell, aucun subprocess, récursion `cli.*` interdite
  (garde-fous existants, inchangés).
- Parité CLI locale ↔ MCP : mêmes noms d'outils, mêmes scopes ; la CLI
  locale garde en plus les 34 canoniques en `not_registered_yet`
  (honnête, hors MCP) et la commande `approve` (humaine, jamais MCP).
- Mettre à jour `docs/11-cli-quantum.md` (retirer « YourCut n'est pas
  ajouté ») le jour du déploiement seulement.

## 4. Approbation et relais local (côté YourCut) — LE reste principal

État réel au 2026-12-21 (`yourcut/mcp/relay.py`,
`relay_service.py`) : le relais n'exécute que **7 lectures +
`plan_preview`** ; `plan_apply` est refusé
(`local_approval_required`) et tout le reste rend
`unsupported_action`. Avant déploiement, il faut :

1. Étendre `CAPABILITIES`/`LocalExecutor` aux 38 outils enregistrés
   (action = nom sans préfixe), en réutilisant `McpServer.handle`
   (même validation, mêmes refus typés que le MCP local/CLI).
2. Écritures distantes : commande mise en attente sur l'appareil,
   approbation humaine locale sur le contenu exact + hash (interface
   YourCut ou `yourcut approve`), puis exécution unique idempotente ;
   expiration honnête si non approuvée. Approbation renforcée distincte
   pour import/rendu/voix/export/création (table `TOOL_APPROVAL`).
3. Appairage réel prouvé bout en bout : `pairing_start` → code/QR →
   confirmation dans YourCut → jeton appareil au coffre système
   (jamais en clair, jamais journalisé) → poll → résultat expurgé
   (secrets masqués, chemins locaux retirés, taille bornée).
4. Révocation : appareil révoqué = tombstone serveur + jeton local
   effacé ; pause/arrêt respectés des deux côtés.

## 5. Guide IA obligatoire

- Ajouter le chapitre `docs/guide-ia-obligatoire/06-yourcut-montage.md`
  côté MCP (source : `docs/guide-ia/06-yourcut-montage.md` de YourCut,
  à resynchroniser sur le manifeste : 41 exemples, 1 par outil exposé,
  placeholders non exécutables).
- Bump de version du guide + exemples = nombre d'outils total
  (89 + 41 = 130 au 2026-12-21, à recalculer au déploiement) ; test de
  parité guide ↔ `tools/list` = ∅, comme les lots précédents.
- `ecosystem.services`/`ecosystem.parity` : ajouter YourCut seulement
  le jour du déploiement, avec l'état réel (appareil lié ou non).

## 6. Allowlist connecteur Muse

- Ajouter les 41 outils à l'allowlist `bin/client.py` du connecteur
  `custom.quantum-mcp` + test + `CONNECTOR.md`, **dans le même lot**
  que le déploiement serveur (jamais avant : un outil autorisé côté
  client mais absent du serveur, ou l'inverse, casse la parité).

## 7. Ordre de déploiement (dernière étape seulement)

1. Tâches 1–11 prouvées (dont relais complet §4 et appareil réel).
2. Régénérer le manifeste, rebaser le patch sur le `main` MCP du jour,
   tests serveur complets verts en local.
3. Push + déploiement Vercel, puis retest live préparé
   (`retest-list-tools.py` : `ecosystem.guide` d'abord, puis
   `list-tools`, parité guide, scopes, `cli.catalog {project:yourcut}`,
   un `cli.run` lecture, refus sans scope, `device_not_linked` honnête
   sans appareil).
4. Seulement après preuve live : annoncer YourCut dans le MCP, puis
   Short officiel (tâche 13).

## Non vérifié / bloqué au 2026-12-21

- Patch **non appliqué ni testé** sur le `main` MCP actuel : le fetch
  du dépôt MCP a échoué à un contrôle de risque d'exécution dans cette
  session (contenu non checkouté, non exécuté). À faire par l'agent
  principal après accord de Nlox, ou en repartant du clone local
  existant.
- Relais local incomplet (§4), aucun appareil YourCut lié, aucune
  preuve live `yourcut.*` — par conception, jusqu'à la dernière étape.
- 6 outils déclarés non branchés et 34 canoniques : dépendent des
  tâches 5–7, pas de celle-ci.
