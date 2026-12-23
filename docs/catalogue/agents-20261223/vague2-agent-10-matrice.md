# Vague 2 — Agent 10 : matrice 1320 recomptee vs registre 83 + modules vague2

Date : 2026-12-23. Base HEAD `3564f4c`. Skill : `evidence-based-completion`.
Matrice et code partagé NON modifiés, aucun push. Écrits seulement ce
rapport + `vague2_matrice_audit.py` (disjoint, lecture seule, exécuté
exit 0 ; sortie JSON complète rejouable :
`python3 docs/catalogue/agents-20261223/vague2_matrice_audit.py`).

## Recompte (script exécuté, pas recopié)

- Matrice : 1320 lignes, ids 1–1320 uniques, 30 sections.
  **33 `disponible_prouvee_ia` / 871 `codee_non_prouvee` / 282 `a_creer`
  / 82 `moteur_separe` / 52 `materiel_cloud_licence`** — identique aux
  totaux affichés en tête de `MATRICE-1320.md` et au rapport agent-08.
- Registre actuel (`registry.compteur()` + manifeste, concordants) :
  **83 branchés** (38 base + 34 canoniques + 11 hors cœur),
  `declare_non_branche: 0`, cœur 72, plafond 120, `tools_exposed: 83`.
- `registry.valider_matrice()` sur les 1320 lignes du `.md` :
  **`ok=True`, 0 erreur** (agent-08, HEAD `2c08953` : `ok=False`,
  1 erreur). Références : `branche: 142`, `alias: 8`,
  `candidat_hors_coeur: 4`, `propose_hors_registre: 1198`
  (1104 noms distincts hors registre).
- Croisement par classe (cite ≥1 outil branché / aucun) :
  prouvées 33/0 ; codées **88**/783 ; à créer 7/275 ;
  moteur séparé 2/80 ; matériel/cloud/licence 2/50.
- 33 prouvées = 22 outils distincts (inchangé vs agent-08).

## Ce qui a réellement changé depuis agent-08 (preuves citées)

1. **Id 1010 régularisée, pas rétrogradée.** Agent-08 : `render_create`
   était `declare_non_branche` → `prouvee_sur_vendue:id=1010`. Commit
   `3564f4c` « voice/render/export branches (83/83 dispatch) » passe
   `voice_generate`/`render_create`/`export_interchange` en `branche`
   (registry.py `_BASE_WRITE_BRANCHES`, `_BASE_DECLARE_NON_BRANCHES=[]`).
   Preuve matrice id 1010 : « Exec 2026-12-22: test_jobs_render_export
   OK 7/7 (rendu ffmpeg reel 180x320…) ; 1080p/4K NON prouves ».
   Maintien en prouvée justifié au périmètre cité, rien de plus.
2. **Quick-wins codées : 62 → 88 lignes** citent désormais ≥1 outil
   branché (effet mécanique du passage 74→83 branchés, surtout
   `render_create` cité 64 fois dans la matrice). Liste complète des
   88 ids dans la sortie du script (`codee_citant_branche_ids`).
   Ce n'est PAS 26 promotions : aucune de ces lignes n'a de preuve
   d'exécution par ligne consignée ici.
3. **47 outils branchés jamais cités** dans la colonne outil (script :
   `outils_branches_jamais_cites`), dont les 6 `audio_*` SoundCraft
   (`audio_session_get/create/update`, `audio_plugin_list`,
   `audio_command_list`, `audio_bounce_create` : 0 occurrence
   `audio_session`/`audio_bounce`/`audio_command` dans la matrice) et
   `publish_*` (7), `qa_*` hors `qa_report`, `effect_add/update`,
   `preview_*`, `preset_*`, `template_*`. La matrice ne décrit donc
   pas encore la surface DAW branchée le 2026-12-23.

## Modules vague2 non branchés : 0 reclassement justifié

Vérifié par le script (`refs_hors_module_et_tests: []` pour les 5) :
`soundcraft_session_ops.py` (1126 l., 6 tests), `soundcraft_mixer_ops.py`
(689 l., 14 tests), `soundcraft_midi_ops.py` (887 l., 7 tests),
`soundcraft_bounce_qa.py` (434 l., 16 tests),
`filmcraft_timeline_ops.py` (336 l., 14 tests) — aucun n'est importé
par `server.py`/`registry*`/`soundcraft_tools.py`. Rapports vague2
01/02/03/04/05 concordants : « disjoint, non branché, à brancher par
l'intégrateur ». Tests de traduction/validation ≠ preuve IA bout en
bout (evidence-based-completion) : **aucune ligne promue, aucune
`a_creer`→`codee` sur cette seule base**. Les lignes audio concernées
(ex. 499 mixage multicanal, 544 mixage final, 547/841 stems) sont déjà
`codee_non_prouvee` ; elles le restent jusqu'à branchement + exécution
via l'outil MCP/CLI + relecture du résultat.

## Reclassements examinés et refusés (preuve citée, pas d'invention)

Les 7 `a_creer` citant un outil branché restent `a_creer` — l'outil
existe, la fonctionnalité non, preuve matrice à l'appui :
49 SVG / 51 Illustrator (« svg absent de STILL_EXTENSIONS… aucun
decodeur » malgré `asset_import`) ; 806 1440p / 808 5K / 809 6K
(« aucun preset… » malgré `render_create`) ; 825 VFR (« probe ne lit
que avg_frame_rate, jamais r_frame_rate » malgré `asset_probe`) ;
1159 sync A/V (« aucune mesure offset/dérive A/V dans le dépôt »
malgré `qa_report`). **Total reclassements proposés : 0.**
Seule correction de texte (pas de classe) recommandée au coordinateur :
mentions périmées restantes — « MCP non déployé » ids 1, 135, 138,
139, 140 (+ « déploiement MCP final » id 1010) et `_NOT_WIRED` en
preuve ids 44, 203, 353, 354, 355, 803, 805, 807, 824, 851, 872, 889,
1009, 1135, 1315, 1316 (16, contre 18 chez agent-08).

## Reste honnête (non vérifié / bloquant)

- **Divergence JSON↔MD toujours ouverte** : `docs/catalogue/agents/
  agent-*.json` = 10/860/316/82/52 (script), et c'est cette source que
  lit `test_registry.py::lignes_matrice()` (`prouvees_ia == 10` verrouillé
  en test). Le `.md` (33 prouvées) n'est validé par aucun test commité ;
  mon script le fait en lecture seule, pas en CI.
- **1198 références proposées hors registre / 1104 noms** : le nettoyage
  noms (alias, `_plan`, à points, enum-outil) décrit par agent-08 reste
  entièrement à faire ; `valider_matrice.ok=True` ne le couvre pas
  (il ne sanctionne que les prouvées sur-vendues et les doublons).
- 783 codées ne citent aucun outil branché ; 88 quick-wins à prouver
  ligne par ligne (batteries par famille du Lot 1 agent-08), aucune
  rejouée ici.
- Manifeste : `tools_exposed: 83` mais `deployment.status:
  "not_deployed"` — incohérent avec le MCP Quantum live rapporté
  (guide v1.24.0, 90 `yourcut.*`) ; **non revérifié par appel live ici**,
  écart 83 (dépôt) vs 90 (live rapporté) à trancher par l'agent MCP.
- Branchement des 5 modules vague2, QA UI 390 px, appareil réel,
  écritures audio live : hors périmètre, non prouvés.
- Arbre sale (agents parallèles : `server.py`, `soundcraft_tools.py`,
  CLI…) : le croisement vaut pour la matrice + registre à HEAD
  `3564f4c` ; `registry.py` et `MATRICE-1320.md` propres dans
  `git status` au moment de l'exécution.
