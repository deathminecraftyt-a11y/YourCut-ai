# Agent 11/15 — Rendu / export (render_batch_create, presets, interchange, voix)

Date : 2026-12-23 · Lecture seule, aucun code modifié, aucun push.
Méthode : skill `root-cause-debugger` (reproduire → hypothèses classées →
éliminer → cause racine → preuve). HEAD `2c08953` ; arbre de travail
sale (autres agents en cours, dont SoundCraft +6 outils) : les chiffres
« WIP » ci-dessous datent de l'audit et bougeront.

## Verdict en une phrase

La prémisse « `render_create` / `export_interchange` / `voice_generate`
absents du MCP » est **fausse en local** : les 14 outils de la zone sont
exposés en lecture+écriture et la CLI a la parité complète. L'absence
apparente a trois causes racines identifiées (scope lecture seule,
statut registre trompeur, provisionnement/déploiement), détaillées §2.
Les vrais manques fonctionnels sont ailleurs : presets utilisateur
inutilisables au rendu, doublon voix, batch sans rollback (§3–§6).

## 1. Reproduction (surface réelle locale)

`list_tools` du serveur MCP local (`yourcut/cli/main.py`, même
`tools/list` que le serveur) :

| Scopes accordés | Outils visibles | Outils de la zone visibles |
|---|---|---|
| `quantum:yourcut:read` seul | 38 | 5 (`render_status`, `preset_list`, `render_estimate_size/time`, `export_preview`) |
| read + `quantum:yourcut:write` | 83 (WIP ; 77 au HEAD) | **14/14** |
| `quantum:full` | 83 | 14/14 |

Les 14 : `render_create`, `render_batch_create`, `render_status`,
`render_estimate_size`, `render_estimate_time`, `export_preview`,
`export_interchange`, `interchange_import`, `preset_list`,
`preset_create`, `preset_delete`, `template_render_create`,
`voice_generate`, `voice_synthesize`.

Manifeste MCP Quantum (`docs/mcp-quantum/manifeste.json`) : 77 outils
au HEAD, 83 en WIP, les 14 présents dans les deux cas.
`registry.valider_registre()` et `valider_serveur_reel()` : `[]`.
Relais appareil : `relay.CAPABILITIES = TOOL_SCOPES` (aucune allowlist
réduite) ; `relay_service.LocalExecutor` route les 14 vers le serveur
local. CLI : `command_catalog()` = 83 entrées, dont `render create`,
`render batch_create`, `export interchange`, `export preview`,
`preset list/create/delete`, `interchange import`, `voice generate`,
`voice synthesize`.

Tests exécutés (preuves) :
`test_jobs_render_export` 15/15 OK (37,9 s, rendus FFmpeg réels) ;
`docs/mcp-quantum/test_manifeste.py` 8/8 OK. `pytest` absent de la
machine, `unittest` utilisé.

## 2. Cause racine de l'« absence » apparente — hypothèses éliminées

1. **Outils non codés / non branchés** — éliminée : specs dans
   `server.py` (`WRITE_TOOL_SPECS`, l. 593–645) et `registry_tools.py`,
   dispatch réel (`jobs_render.RenderEngine`, `export/interchange.py`,
   `adapters_media`), `_NOT_WIRED = {}` (server.py l. 824).
2. **Filtre par scope (cause racine n°1, prouvée)** : `tools/list` est
   filtré (`scopes.py`) ; en lecture seule — défaut CLI
   (`_parse_scopes`, défaut `SCOPE_READ`) — les 9 écritures de la zone
   sont invisibles **et** inappelables. Un client connecté en read, ou
   un consentement « Choisir » limité à la lecture, voit exactement
   l'absence décrite.
3. **Statut registre trompeur (cause racine n°2, prouvée)** :
   `voice_generate`, `render_create`, `export_interchange` sont gelés
   `declare_non_branche` (`registry.py` l. 131–134, « statut gelé
   historique ») alors qu'ils sont routés et testés. Conséquences :
   `compteur().branche_reel = 80` ≠ 83 exposés ; `valider_matrice`
   refuse toute ligne `disponible_prouvee_ia` citant ces 3 outils
   (`prouvee_sur_vendue`) ; tout consommateur qui filtre sur
   `statut == "branche"` (guide, catalogue, déploiement) les fait
   disparaître. La CLI le dit elle-même : « statut en retard sur le
   réel » (`cli/main.py`, `skill_markdown`).
4. **Approbation renforcée prise pour une absence** : les 9 écritures
   sont `APPROVAL_ENHANCED` (`scopes.py`) : premier appel =
   `approval_required` + demande déposée, exécution seulement au
   réappel avec `approval_request_id` + même `idempotency_key`. Un
   client qui attend une exécution directe conclut « ça ne marche
   pas », alors que le flux est nominal.
5. **Déploiement / appareil (non vérifié ici)** : le manifeste local
   (77 au HEAD) et le MCP Quantum déployé peuvent diverger, et un
   appareil YourCut hors ligne rend les outils listés mais
   inappelables via le relais. À vérifier côté parent : `tools/list`
   live du MCP déployé avec scope write + état de l'appareil appairé.
   Cet audit ne prouve rien sur le déployé.

## 3. `render_batch_create`

Présent et branché (`registry_tools.py` l. 522, `BRANCHES_CANONIQUES`),
scope write, approbation renforcée unique pour le lot exact, 1–8
items, doublons d'items refusés, chaque item validé par
`validate_render_params` avant approbation, jobs persistants suivis
par `job_status`/`job_cancel`, idempotence par suffixe `:index`.

Manques constatés :
- **Pas de rollback partiel** : `execute_write` démarre les jobs en
  boucle (`registry_tools.py` l. 1980) ; si `render_starter` échoue
  au k-ième item, les k−1 jobs déjà démarrés ne sont ni annulés ni
  rapportés dans l'erreur. Aucun test d'échec partiel trouvé.
- **Asymétrie avec `render_create`** : pas de `priority` ni de
  `memory_budget_mb` par item (le rendu unitaire les a), donc un lot
  de 8 rendus 4K part sans budget mémoire déclarable — risque OOM
  déjà vécu sur les rendus segmentés.
- Presets utilisateur exclus (voir §4).

## 4. Presets

Catalogue fermé de 7 (`yourcut/export/presets.py`) : youtube-1080p,
youtube-4k, shorts, tiktok, reels, master-prores, apercu-rapide ;
`fps_policy=sequence`, QA obligatoire, aucun filigrane.
`preset_list` (read) les expose + les presets utilisateur du store.

**Impasse fonctionnelle (déclarée honnêtement dans la spec, mais
impasse quand même)** : `preset_create`/`preset_delete` créent des
presets `user-*` utilisables **seulement** par
`render_estimate_size/time`. `render_create`, `render_batch_create`
(enum `RENDER_PRESET_IDS`) et `export_preview` (enum `_PRESET_IDS`)
les refusent : on peut créer un preset, l'estimer, jamais rendre
avec. C'est le plus gros manque réel de la zone.

Incohérence d'enum : le rendu accepte 11 ids (7 + 4 alias historiques
`shorts-1080x1920`, `youtube-1080p`, `youtube-4k`, `proxy-540p`,
`jobs_render.py` l. 126), `export_preview` seulement les 7 canoniques
— un alias valide au rendu est refusé à l'aperçu.

## 5. Interchange

- **Export présent** : `export_interchange` OTIO/EDL/FCPXML/SRT/VTT,
  rapport de pertes obligatoire, artefact bundle id+hash, jamais de
  chemin/contenu (`jobs_render.py`, `export/interchange.py`).
- **Import présent mais non appliqué** : `interchange_import`
  OTIO/EDL/FCPXML (parseurs bornés, fichier confiné à la racine)
  produit un artefact timeline JSON avec pertes, mais
  `applied_to_project_timeline: False` — aucun chemin outillé pour
  appliquer cette timeline au projet (pas d'opération core
  correspondante repérée). L'import est donc une impasse symétrique
  des presets utilisateur.
- Pas d'import SRT/VTT (export seulement).
- Non prouvé (dit dans la docstring) : ouverture dans
  Premiere/Resolve/Final Cut, round-trip export→import.

## 6. Voix

**Doublon** : deux outils Kokoro prédéfini, aucun clonage des deux
côtés, approbation renforcée des deux côtés :
- `voice_generate` (base, `declare_non_branche`) via
  `adapters_media`, catalogue voix complet validé côté serveur,
  résultat `output_file` (nom seul) — pas un artefact bundle id+hash
  comme le reste de la zone ;
- `voice_synthesize` (H, `branche`) via `registry_tools`, enum fermé
  de 4 voix (`ff_siwis`, `af_heart`, `am_michael`, `am_adam`), WAV
  publié dans le bundle avec mesures.

**Fonctionnellement absent sans provisionnement hôte** : les deux
exigent les poids Kokoro de l'utilisateur
(`YOURCUT_KOKORO_MODEL_DIR`, + `YOURCUT_KOKORO_PYTHON` pour
synthesize) ; sans lui, refus typé `write_not_available` /
`engine_unavailable` avant approbation — comportement honnête, mais
sur un appareil/cloud non provisionné la voix n'existe pas en
pratique. Note server.py : le canal d'approbation hors-ligne reste
fermé à `voice_generate` (`approval_scope_closed`) tant
qu'`agent_loop` ne distingue pas Kokoro du clonage.

## 7. Recommandations (par priorité, aucun code fait ici)

1. **Corriger le statut des 3** `declare_non_branche` → `branche`
   (ou documenter pourquoi le gel l'interdit) : c'est la cause
   racine la plus probable d'une disparition côté guide/déploiement,
   et elle bloque le compteur honnête de la matrice.
2. **Vérifier le déployé** : `tools/list` live du MCP Quantum unique
   en scope write + appareil en ligne ; si les 14 y sont, clore la
   prémisse « absents » comme un effet scope/appareil.
3. **Brancher les presets `user-*` au rendu** (résolution store dans
   `validate_render_params` + enums ouverts bornés) ou retirer
   `preset_create` de la surface tant qu'il ne sert qu'à estimer ;
   aligner l'enum `export_preview` sur les 11 ids du rendu.
4. **Batch** : compensation en cas d'échec partiel (annuler ou
   rapporter les jobs démarrés) + `priority`/`memory_budget_mb` par
   item + test d'échec au k-ième item.
5. **Interchange** : chemin d'application de l'import (opération
   core en plan approuvé) et test round-trip OTIO export→import ;
   import SRT/VTT si la parité est voulue.
6. **Voix** : trancher le doublon (garder `voice_synthesize`,
   artefact bundle, et déprécier `voice_generate`, ou l'inverse avec
   alignement artefact) ; provisionner Kokoro sur l'appareil cible
   ou annoncer la voix comme non disponible dans le guide.

## Non vérifié

MCP Quantum déployé (tools/list live, scopes du compte), appareil
YourCut réel appairé/en ligne, provisionnement Kokoro réel,
round-trip interchange dans Premiere/Resolve/Final Cut, échec
partiel de batch en conditions réelles, rendu avec preset
utilisateur (refusé par construction, lu dans le code, non exécuté).
