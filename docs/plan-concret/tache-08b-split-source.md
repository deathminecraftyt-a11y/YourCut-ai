# Tâche 8b — Bug `clip.split` / `source_in_ticks` corrigé à la racine

Date : 2026-12-21. Suite de la tâche 8
(`tache-08-montage-ia.md`, blocage « Offset source après split »).
Aucun commit/push, rien publié, aucun réseau.

Reproduire la preuve rendu : `python3 scripts/qa-split-source-in.py`
(sortie `.cache/tache08b-split-source/`, code retour 0 si OK).
Tests : `python3 -m unittest yourcut.mcp.tests.test_split_source_in -v`
(13 tests).

## Verdict en une phrase

`source_in_ms` est désormais porté de bout en bout — état noyau,
opérations, pont bundle MCP, moteurs silences/scènes — et le rendu
MCP re-prouvé ne rejoue plus le début du plan coupé (frames
rouge/vert/bleu mesurées, QA moteur pass).

## Reproduction (avant correctif)

Bundle avec `clip_a` à 2000 ms timeline, durée 4000 ms,
`source_in_ticks` = 500 ms, split à 4000 ms :

- `derive_state` perdait déjà l'offset : clip dérivé sans
  `source_in_ms` ;
- état après split : `clip_a2` sans offset ;
- merge bundle : `clip_a2.source_in_ticks = 0` au lieu de
  2500 ms (500 parent + 2000 de coupe) → rendu = replay du début.

## Cause racine

Trois pertes en chaîne : (1) le catalogue `core.operations` et
l'état documentaire ne portaient aucun point d'entrée source ;
(2) `derive_state` (pont MCP) ignorait `source_in_ticks` du bundle ;
(3) `_merge_state_into_doc` initialisait `source_in_ticks = 0` pour
tout nouveau clip. Le rendu (`jobs_render`) lisait correctement
`source_in_ticks` — il rendait fidèlement une timeline fausse.

## Correctif (zones touchées)

| Fichier | Changement |
|---|---|
| `yourcut/core/operations.py` | État clip : `source_in_ms`. `clip.add`/`clip.trim` acceptent `source_in_ms` optionnel (validé `ms`) ; `clip.split` calcule le segment droit = offset parent + décalage de coupe ; `_validate_state` borne le champ. Absence (état journalisé avant) = 0. |
| `yourcut/mcp/agent_loop.py` | `derive_state` lit `source_in_ticks` → `source_in_ms` exact (non aligné ms = refus, comme les autres temps) ; merge écrit `source_in_ticks` depuis l'état au lieu de 0. Clip `speed != 1` refusé honnêtement (`write_not_available`) : l'état ne porte pas la vitesse, l'offset d'un split serait faux — avant, le nouveau clip repartait silencieusement à `speed = 1`. |
| `yourcut/mcp/server.py` | Outil `yourcut.clip_trim` expose `source_in_ms` (schéma + reconstruction d'opération) ; description `clip_split` à jour. Le schéma `timeline_apply_operations` est généré du catalogue : `clip.add`/`clip.trim` y exposent le champ automatiquement. |
| `yourcut/mcp/write_path.py` | Migration journal : le rejeu accepte le `proposed_state_hash` legacy calculé sans `source_in_ms` (projection privée du champ), tout le reste de l'état reste lié par le hash. Sans cela, tout journal d'avant le correctif devenait `journal_inconsistent` au redémarrage. |
| `yourcut/engines/_timeline_ops.py` (+ wrappers silences/scènes, `adapters_media`) | Même famille de bug : le trim de tête (coupe de bord début) avance maintenant `source_in_ms` ; `source_offset_ms=None` lit l'offset de l'état, un offset explicite différent de l'état est refusé. Limite `unverified` « catalogue sans source_in_ms » retirée : le lot appliqué rend les plages de `segment_map`. |
| `scripts/qa-montage-ia.py` | Note/blocage `clip.split source_in` mis à jour (devenus faux au rerun). |
| `scripts/qa-split-source-in.py` | Nouvelle preuve rendu dédiée (ci-dessous). |
| `yourcut/mcp/tests/test_split_source_in.py` | 13 tests de non-régression. |

Sémantique `clip.trim` conservée : `start_ms`/`duration_ms`
déplacent les bords timeline sans toucher la source
(repositionnement) ; un trim de tête qui doit avancer dans le média
passe `source_in_ms` explicitement. Aucun appelant existant ne
change de comportement.

## Preuve rendu MCP (sans replay)

`scripts/qa-split-source-in.py` : source synthétique locale 6 s
(rouge 0–2 s, vert 2–4 s, bleu 4–6 s, sinus 440 Hz), bundle amorcé
dans `.cache` (import MCP toujours refusé, tâche 8), serveur MCP
stdio réel, plan `clip.split` à 2000 ms puis 4000 ms approuvé par la
CLI réelle (hash exact), `render_create` approuvé, job suivi jusqu'à
`succeeded`.

- Bundle après plan (révision 2) : `source_in_ms` =
  `clip_a` 0, `clip_a2` 2000, `clip_a3` 4000 — exact.
- Rendu `.cache/tache08b-split-source/rendu-mcp.mp4` : 6,0 s,
  540×960, 30 i/s, h264/aac 48 kHz stéréo, QA moteur **pass**
  (-13,95 LUFS, cible -14,0), warnings `[]`, 155 670 octets,
  SHA-256 `c414524fd5f88bdace397e79a4ad65619cc7c2620f3f1af8e15342959160d7d8`,
  job `job_f16ae1961a9d41d9806d6aa0`.
- Couleur dominante mesurée (moyenne frame 1×1) : 1 s rouge
  (255,0,2), 3 s vert (1,194,1), 5 s bleu (2,1,255). Avant le
  correctif : 3 s rouge et 5 s vert (replay du début).
- Preuves machine : `.cache/tache08b-split-source/preuves.json`
  (SHA-256 `e2dff4a806c2c9c78087830f50d1b6981547c753e6b45bfbef94aa3b6a45f86b`)
  et `journal-mcp.json` (requêtes/réponses MCP brutes).

## Tests de non-régression

- Nouveau `test_split_source_in` : **13/13 OK** — split noyau
  (offset parent + coupe, double split, undo/redo, état legacy sans
  champ), `clip.add` défaut 0 / `source_in_ms`, trim de tête,
  valeurs invalides refusées, aller-retour derive/merge exact,
  refus `speed != 1` et source non alignée ms, schéma `clip_trim`,
  **rejeu d'un journal legacy** (hash proposé sans le champ,
  chaîne recalculée comme l'ancien code → redémarrage OK,
  `source_in_ms` reconstruit), moteurs silences/scènes (chaque
  segment appliqué = `segment_map` source/timeline exact,
  offset explicite discordant refusé).
- Suites voisines relancées : `test_operations` +
  silences/scènes timeline (24 OK), `test_write_path` +
  `test_adapters_media` (31 OK), `test_agent_loop` +
  `test_server` (39 OK, 271 s sous charge parallèle),
  `test_jobs_render_export` + `test_craft_plan_mapping` +
  `test_registry_tools` + `test_agent_loop_security` (62 tests,
  1 erreur de nettoyage tmpdir `Directory not empty: 'root'` sous
  charge parallèle ; le test fautif relancé isolé : OK en 4,1 s —
  flake d'environnement, pas lié au correctif).

## Non vérifié / limites restantes (dites, pas cachées)

- `speed != 1` : refusé à l'écriture MCP tant que l'état ne porte
  pas la vitesse (avant : corruption silencieuse du segment droit).
  Porter la vitesse rationnelle dans l'état = chantier séparé.
- Bundle déjà corrompu par l'ancien bug (segment droit à
  `source_in_ticks = 0` alors que le journal reconstruit l'offset
  correct) : `_sync` refuse `bundle_diverged` plutôt que d'écraser —
  réconciliation manuelle, pas de réparation silencieuse.
- `yourcut/pipeline` note encore « clip.add ne porte pas
  source_in » (keep-segments en données typées) : le catalogue le
  porte maintenant, brancher le pipeline = autre zone.
- Rendu Craft (FilmCraft) de la timeline et appareil réel de Nlox :
  toujours non vérifiés (inchangé depuis la tâche 8).
