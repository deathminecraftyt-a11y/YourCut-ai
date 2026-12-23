# Vague 2 — Agent 11 : sécurité (tests négatifs exécutés)

Date : 2026-12-23 · Base : rapport agent-09
(`agent-09-securite-mcp.md`, lecture seule) + skill
`vibe-coding-security-audit`. Zones partagées **non touchées**
(`yourcut/mcp/server.py`, `yourcut/mcp/soundcraft_tools.py`,
`yourcut/engines/music/analyze.py` modifiés par des agents parallèles).
Aucun secret lu, aucun push. Livrables disjoints :

- `yourcut/mcp/tests/test_securite_vague2.py` (nouveau, 29 tests)
- ce rapport

## Preuve d'exécution

```
python3 -m unittest yourcut.mcp.tests.test_securite_vague2
Ran 29 tests in 0.338s — OK

python3 -m unittest yourcut.engines.music.tests.test_music_analyze_securite \
    yourcut.mcp.tests.test_guard yourcut.mcp.test_scopes
Ran 65 tests in 3.776s — OK
```

(pytest absent de l'environnement ; unittest stdlib utilisé.)

## P1 music_analyze : déjà corrigé par l'agent parallèle ✅

Vérifié dans le code en cours + par exécution, pas seulement lu :

- `yourcut/engines/music/analyze.py:59-60` importe
  `reject_nested_manifest` et `run_bounded` ; `:197` refus manifest
  avant ffmpeg (`_guard_media_file`, symlink aussi refusé) ;
  `:210` et `:248` `-protocol_whitelist file` avant `-i` dans
  `_decode` **et** `_loudness` ; `:220`/`:254` `run_bounded` avec caps
  stdout/stderr streamés ; `-t` systématique borné à
  `MAX_DURATION_S=600` (`:208`, `:246`).
- Test du parallèle présent et vert :
  `yourcut/engines/music/tests/test_music_analyze_securite.py`
  (manifests déguisés, faux ffmpeg argv/env, flood, timeout, WAV réel).
- Re-prouvé ici indépendamment (`TestMusicAnalyzeP1`) : HLS/ffconcat/
  playlist déguisés refusés avec code `music_manifest_refused` alors
  que le binaire ffmpeg passé est inexistant — donc refus **avant**
  tout spawn ; symlink → `music_not_found` ; durée 0/négative/10000/inf
  refusée.
- Réserve P3 (fichier partagé, non corrigé ici) : `_loudness`
  (`analyze.py:234-275`) attrape `except Exception` autour de tout le
  corps, y compris le `MusicAnalyzeError` de `_guard_media_file` —
  contrairement à son docstring (« un refus de confinement se
  propage »). Sans impact sur `analyze_music` (qui appelle `_decode`
  d'abord, refusant), mais un appel direct à `_loudness` sur manifest
  rendrait des LUFS `None` au lieu de refuser. À aligner par l'agent
  analyze : re-lever `MusicAnalyzeError` avant le `except Exception`.

## Plugin tiers SoundCraft : déjà fermé par le parallèle ✅

Le P2 agent-09 (« identifiants libres délégués au moteur ») est corrigé
dans le code en cours : `_require_plugin`
(`soundcraft_tools.py:673-688`) exige l'appartenance au catalogue
built-in réel du moteur (`_plugins_cached`), distingue instrument vs
effet ; appliqué à `insert_create` (`:814-816`), `track_create.instrument`
(`:737-738`) et `process_apply` hors `_PROCESS_PARAMS` (`:987-994`,
paramètres bornés par le catalogue). `track_input` limité à
`none` + bus existants au pré-vol (`:747-759`), `send_create.bus`
existant exigé (`:855-863`), champs inconnus refusés par opération
(`_ALLOWED_FIELDS`/`_check_fields`).

Prouvé ici par exécution avec catalogue mocké (aucun moteur lancé,
`TestPluginTiers`) : `plugin_id` = `../../evil`, chemin VST,
`vst3:third_party`, `clap:evil`, inconnu, injection `; rm -rf` refusés ;
instrument en insert refusé ; `process` libre (`../../x`, `shell`,
inconnu) refusé, `normalize` borné accepté et hors bornes refusé ;
champ `path` inconnu refusé ; input micro/MIDI et bus inconnu refusés
au pré-vol. **Non prouvé** : catalogue réel du moteur Rust (32 built-in)
— le mock prouve la logique de refus, pas le contenu du catalogue.

## Allowlist / approbation exacte / shell-chemin libre ✅ exécutés

- Allowlist (`TestAllowlistScopes`, scopes.py/guard.py purs) : outil
  inconnu/brut refusé même `quantum:full` ; read ne peut ni écrire ni
  `plan_preview` ; scope ≠ approbation (full garde plan/enhanced,
  `scope_grants_approval=False`) ; scopes forgés (admin, joker, casse,
  service inconnu, chaîne unique) refusés sans interprétation ;
  `tools/list` : rétrogradation write→read masquée, inconnu/brut
  masqués même en full ; consentement jamais au-delà du demandé.
- Approbation exacte (`TestApprobationExacte`, approval.py) : assertion
  Ed25519 acceptée à l'identique, refusée pour **chaque** déviation
  (hash, plan, projet, outil, niveau, acteur, cible, scope, approbateur),
  jeton altéré/autre clé/illisible refusé, expiration
  (`approval_expired`), TTL > 600 s refusé à l'émission, scopes
  publication/clonage fermés, auto-approbation refusée des deux côtés,
  rejeu `jti` refusé et durable après « redémarrage » (nouvelle
  instance `DurableJtiStore`).
- Shell/chemin libre (`TestShellCheminLibre`) : noms bruts pliés
  (casse, camelCase, séparateurs, préfixes de service) refusés ;
  clés brutes imbriquées (`command`, `shell`, `script_path`,
  `exec_command`) refusées à toute profondeur, scan borné fail-closed
  au-delà de la profondeur 32 ; valeur texte « shell » et
  `script_asset_id` légitimes non bloqués ; grep exécuté : aucun
  `shell=True`/`os.system`/`os.popen` dans `yourcut/mcp/*.py` ni
  `yourcut/engines/music/*.py`.

## Quotas : partiellement prouvés, trou P2 confirmé ⚠️

Prouvés par exécution (`TestQuotasJobs`, jobs.py) : params > 64 Kio
refusés, kind sensible (`enhanced`) refusé via `job_start` direct
(`plan_approval_required`), kind inconnu et argument brut refusés,
plafond de jobs actifs (`job_limit_exceeded`, défaut 16), conflit
d'idempotence refusé sans relance. Constantes relues : plans en
attente ≤ 64 et inbox ≤ 1 Mio (`agent_loop.py:154-156`).

**Toujours absent** (P2 agent-09 inchangé, grep du 2026-12-23) :
aucun rate-limit/quota de débit sur les lectures coûteuses
(`music_analyze`, previews, QA, `asset_scene_list`) dans
`server.py`/`registry_tools.py`/`relay*.py` — seul le pairing du relais
est rate-limité (`relay.py:123`). Non corrigé ici : le correctif vit
dans `server.py`/`registry_tools.py` (partagés). Proposition inchangée :
budget par session ou passage par le JobManager déjà plafonné.

## Restant connu (non corrigé, zones partagées ou décision)

| # | Point | État au 2026-12-23 |
|---|---|---|
| P2 | Lanceur SoundCraft : `capture_output` cap après coup, `HOME`/`TMPDIR` hérités filtrés mais non confinés, pas de kill de groupe | Inchangé (`soundcraft_tools.py:191-195`), chez l'agent soundcraft |
| P2 | Probe `asset_import.py` sans whitelist/manifest | Inchangé (grep négatif), hors zone |
| P2 | Relais scope write par défaut | Inchangé (`relay_daemon.py:223`), décision Nlox |
| P3 | `_validate_args` ignore les clés inconnues malgré `additionalProperties:false` | Inchangé (`server.py:932-935`, partagé) ; clés brutes restent bloquées par guard + `_FORBIDDEN_ARG_KEYS` en écriture |
| P3 | `_loudness` avale le refus manifest en appel direct | Nouveau, voir P1 ci-dessus |
| P3 | `/health` cloud expose device_id | Non revérifié ici |

## Non vérifié (explicite)

- Catalogue plugins réel du moteur Rust et confinement couche 2 moteur.
- Serveur MCP distant Quantum (auth/rate-limit) et déploiement cloud.
- Historique Git secrets (gitleaks) non relancé ; aucun secret lu.
- Les fichiers partagés bougeaient pendant l'écriture : re-lancer
  `test_securite_vague2` après leurs commits (les tests plugin
  dépendent de `_translate`/`_plugins_cached`, les tests music du code
  d'erreur `music_manifest_refused`).

## Correction hors partagé

Aucune correction de code nécessaire hors zones partagées : les deux
failles actionnables (P1 music, P2 plugin) étaient déjà corrigées par
les agents parallèles ; ce lot ajoute la preuve négative exécutée et
signale les restes ci-dessus. Ne pas déclarer « sécurisé » : vérifié
= allowlist, approbation exacte, shell/chemin libre, plugin tiers,
manifest music, quotas jobs — le 2026-12-23, sur l'arbre en cours.
