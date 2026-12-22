# Checkpoint QA/intégration YourCut — 2026-12-22 ~01:00 CET

Zone lecture seule + docs uniquement : aucun code produit touché,
aucun commit/push par cette tâche. HEAD = `46fbae1` = `origin/main`
(0 ahead / 0 behind au début de l'audit).

## CI (preuves `gh run list`, 2026-12-21 23:50 UTC)

| Run | Workflow | SHA | État |
|---|---|---|---|
| 50929175596 | Secrets (gitleaks) | `46fbae1` | **failure** — étape « Scan de l'arbre (redacted, bloquant) » |
| 50929175533 | CI YourCut | `46fbae1` | **pending** (pas encore démarré) |
| 50928725052 | Secrets (gitleaks) | `9947f0f` | success (allowlist 20 faux positifs) |
| 50922447392 | CI YourCut | `c06e837` | in_progress : check rapide Python success, FilmCraft in_progress, **SoundCraft failure, EffectCraft failure** |
| 50922447457 | Licences (cargo-deny) | `c06e837` | success |
| 50922447302 | Packaging YourCut | `c06e837` | success |
| 50809869740 | Release test | `1709a71` | success (MSI Windows prouvé) |

Lecture honnête : le gitleaks vert de `9947f0f` est **re-cassé au HEAD**
`46fbae1` (nouveau contenu docs/wave20 à allowlister ou corriger —
cause exacte non lue ici, logs redacted). La CI 3 apps n'est pas
verte sur les derniers SHA : SoundCraft/EffectCraft en échec sur
`c06e837`, run HEAD encore pending. Ne pas annoncer « CI verte ».

## Tests zones (revérifiés localement, `PYTHONDONTWRITEBYTECODE=1`)

- `yourcut/cli/tests` : 10 OK
- `yourcut/communaute/tests` : 16 OK
- `yourcut/pipeline/tests` : 13 OK
- `yourcut/qa/tests` : 28 OK (92 s)
- `yourcut/export/tests` : 13 OK
- `yourcut/connexion/tests` : 100 OK
- `yourcut/mcp/tests/test_registry` sur HEAD extrait en `/tmp`
  (git archive, arbre propre) : **12 OK**
- Inventaire : 470 fichiers `test_*.py`, 8 497 `def test_` sous
  `yourcut/` (dont catalogue prototypes 7 154 tests, 0 import
  produit, commit `ba572ad` — non branchés, ne pas compter comme
  fonctionnalités livrées).

⚠️ Dérive concurrente pendant l'audit : l'arbre est passé de 19 à
32 entrées (13 fichiers modifiés par d'autres agents : connexion,
core/operations, mcp/registry_tools, web, release-notes…). Sur cet
arbre en cours, `test_registry` échoue transitoirement
(`KeyError: 'keyframe_property'` dans `server.py:_operation_schema`,
zone transitions/titres/keyframes en chantier). HEAD commité, lui,
passe. Intégrer cette zone seulement quand son agent aura fini +
tests registry/server verts.

## Captures non commitées (19 fichiers, ~6 Mo)

- `docs/captures-finales-2026-12-21/` : 14 PNG (bureau 1280×800 +
  téléphone 390×844, clair/sombre, Projets/Montage/Modèles/À propos)
  + `captures.cjs` + `resultats.json` **committés eux** : 27 checks
  ok (fr, identité YourCut, 0 débordement, thème persistant,
  0 erreur console/page/HTTP). PNG seuls non suivis (4,5 Mo).
- `docs/captures/ui-appairage-2026-12-21/` : 4 PNG (1440×900 +
  390×844, clair/sombre) ; `RAPPORT.md` + `captures.mjs` committés.
  Prouve l'UI appairage locale fail-closed, **pas** l'appairage réel
  (serveur non déployé).
- `docs/mcp-quantum-yourcut-staged.patch` (188 Ko, 2 580 lignes) :
  patch MCP préparé (73 outils, guide v1.7.0, ch. 06 YourCut),
  **non appliqué, non déployé** — conforme à la décision Nlox.

Décision à prendre à l'intégration : committer les PNG (preuve
visuelle, +6 Mo dans le dépôt public) ou les garder en local et ne
committer que scripts+résultats (déjà fait). Recommandation : PNG
finaux seulement après captures sur build intégré final, sinon
ils vieillissent.

## Ordre d'intégration recommandé (reste)

1. **Geler la dérive** : finir/zone par zone les 13 fichiers modifiés
   en cours (connexion, core keyframes, mcp registry_tools, web,
   release-notes), tests de chaque zone verts avant commit.
2. **Gitleaks HEAD** : corriger/allowlister le nouveau finding de
   `46fbae1`, Secrets verte sur le SHA final.
3. **CI 3 apps verte** sur le SHA final (SoundCraft/EffectCraft
   échecs `c06e837` à diagnostiquer, run HEAD pending à attendre).
4. **Canoniques restants** : 19/34 branchés (`clip_speed_set`
   `16ab453`), 15 à brancher bout en bout + montage complet IA
   prouvé via CLI/MCP local, aperçus avant/après.
5. **Connexion Quantum** : bloquée côté serveur (pas de scope
   `quantum:yourcut:*`, `/whoami` 404, pas de client_id officiel —
   audit `46fbae1`) ; client codé fail-closed (100 tests OK) mais
   non câblé dans l'UI. Fermeture = serveur d'abord, **sur feu vert
   Nlox seulement** (étape MCP).
6. **Release** : corriger les notes placeholders P0 de
   v0.1.0-test, release complète SHA256 après CI verte.
7. **Captures finales** sur build intégré (clair/sombre,
   téléphone/tablette/bureau) + appareil réel Nlox.
8. **Licence/marque** : relecture, risque « YourCut » documenté.
9. **EN DERNIER** : déployer `yourcut.*` + CLI complet dans le MCP
   Quantum unique (patch staged prêt), guide, retest live.
10. **APRÈS MCP** : Short officiel QA complète, publication test.

## Non vérifié ici

Cause exacte du gitleaks HEAD · échecs Rust SoundCraft/EffectCraft ·
GUI natives sur appareil réel · appairage/connexion réels ·
rendu MLT bout en bout sur HEAD · verdict Nlox.

## Mise à jour intégration (2026-12-22, après checkpoint ci-dessus)

- `KeyError: 'keyframe_property'` réparé : `server._LOGICAL_SCHEMAS`
  couvre les 7 nouveaux types logiques core (transition_kind,
  direction, keyframe_property, keyframe_value, interpolation,
  position, template_id), enums depuis `core.operations`.
- Branchés en plan approuvé (état documentaire, bundle porté par
  `agent_loop` derive/merge, `value` keyframe en `value_milli`
  dans `write_path`/`craft_plan_mapping`) :
  `yourcut.transition_set`, `yourcut.keyframe_set` (base) et
  `yourcut.text_update` (canonique, **29/34**, 5 restants :
  job_priority_set + 4 publish). Rendu local : transitions/titres/
  keyframes **pas encore appliqués visuellement** (déclaré dans les
  descriptions d'outils, pas un faux succès).
- Compteurs : serveur 68 outils listés en scope write (30 read +
  38 write), registre branche_reel 65 (35 base + 29 canoniques +
  music_analyze), declare_non_branche 3, canonique_non_enregistre 5.
- Preuves locales : core/tests 359 OK ; registry+scopes+
  registry_tools 82 OK ; server+agent_loop+write_path+
  craft_plan_mapping+clip_speed_set 89 OK ;
  test_transition_keyframe_text 5 OK (plan→approbation CLI→apply→
  bundle→rejeu pour les 3 outils) ; connexion 100 OK ; web
  test_web 35 OK + node 42 OK ; release-notes 19 contrôles OK.
- Aucun commit/push, aucun déploiement MCP Quantum (dernière étape,
  décision Nlox inchangée).
- Gitleaks local 8.30.1 (binaire épinglé CI, SHA256 vérifié) :
  cause du run Secrets rouge sur `46fbae1` identifiée = 1 finding
  `generic-api-key` sur la fausse clé de test séquentielle de
  `yourcut/catalogue/agent_122/test_security.py:29` (fixture
  redact_secrets, aucun secret réel). Allowlist étroite exacte
  ajoutée à `.gitleaks.toml` après triage. Re-scan arbre commité
  HEAD (97,85 Mo) : **no leaks found** ; re-scan surface modifiée/
  non suivie (34 fichiers) : **no leaks found**. Scan du dossier
  de travail complet non terminé localement (craft/ local 33 Go
  non suivi, absent du checkout CI) : arrêté après ~12 min sans
  verdict, remplacé par les deux scans ci-dessus.
