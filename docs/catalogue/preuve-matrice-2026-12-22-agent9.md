# Preuve catalogue 1320 — agent 9/20, 2026-12-22

Skill : evidence-based-completion. Zone exclusive : `docs/catalogue/`.
Base : HEAD `1c945eb`, arbre de travail partagé avec les autres agents
(modifications parallèles hors zone, notamment `yourcut/mcp/`).

## Critère de promotion (strict)

`disponible_prouvee_ia` seulement si la fonctionnalité a été exercée
**de bout en bout via l'outil MCP** (plan_preview → approbation → apply →
relecture du bundle) par un test **relancé le 2026-12-22**. Un test core
seul, un schéma seul ou un refus seul ne promeut pas.

## Tests réellement exécutés le 2026-12-22

| Commande | Résultat |
|---|---|
| `python3 -m unittest discover -s yourcut/core/tests -t .` | **359 tests OK** (55,8 s) |
| `test_transition_keyframe_text + test_clip_speed_set + test_transitions_titres_keyframes + test_read_tools` | **45 tests OK** (15,1 s) |
| `test_agent_loop + test_asset_import` | 21 tests, **1 échec** (voir ci-dessous) |
| `test_jobs_render_export` | **7 tests OK** (91,1 s, rendu ffmpeg réel) |
| `discover -s yourcut/mcp/tests` (suite complète) | **incomplète** : timeout 900 s sous contention des 20 agents, 6 `F` visibles avant coupure, détail non imprimé — à relancer hors contention |

## Échec reproductible trouvé (hors zone, à corriger par le propriétaire MCP)

`test_agent_loop.AgentLoopTest.test_read_only_server_creates_no_inbox` :
un serveur en scope lecture seule crée quand même `.yourcut-mcp/`
(assertion ligne 356). Reproduit seul le 2026-12-22 (0,098 s, FAILED).
Non corrigé ici : zone exclusive catalogue, et `yourcut/mcp/agent_loop.py`
est en cours de modification par un autre agent.

## Promotions appliquées : 10 → 29 prouvées IA (19 lignes)

Script reproductible et idempotent :
[`preuve-prioritaires-2026-12-22.py`](preuve-prioritaires-2026-12-22.py)
(totaux recalculés depuis les lignes, jamais à la main ; double exécution
vérifiée, diff = 19 lignes + 2 totaux).

Lignes promues : 38 journal, 43 import images, 127 timeline classique,
136/137 couper/diviser, 192 vitesse, 200 transitions, 289/344 images
clés, 386 titres, 418 modèles de titres, 494 volume (gain), 585 durée
sous-titres, 657 QA IA, 667 historique IA, 820 ratio 9:16,
1007 API projets, 1008 API import, 1010 automatisation rendus.

Nouveaux totaux : **29 prouvées IA, 875 codées non prouvées, 282 à
créer, 82 moteur séparé, 52 matériel/cloud/licence = 1320**.

## Refus de promotion (honnêteté — preuves partielles seulement)

- 41/44 import vidéo/audio : seul l'import **image PNG** est prouvé.
- 805/807/810 export 1080p/4K/8K : seul un rendu **180×320** preset
  `yourcut-shorts` est prouvé ; idem 804/812-818/872/873/877.
- 432-448 couleur (saturation, courbes, roues…) : `color_update` ne
  prouve qu'une **intensité générique** (test de rejeu), pas chaque réglage.
- 239 flou gaussien et effets nommés : effet générique `blur`/`zoom`
  sans rendu visuel prouvé.
- 26 undo/redo « illimités » : undo/redo prouvés, pas le caractère illimité.
- 135 déplacer / 138-140 rogner : core + refus MCP seulement, pas de
  succès MCP de bout en bout relancé.
- 375 titres animés, 346/347 interpolation, 875 annulation de rendu :
  aucun test de succès trouvé.
- 819/821-824 autres ratios : seul 1080×1920 (9:16) créé en test.

## Non vérifié (explicitement)

- Rendu **visuel** des transitions/titres/keyframes (pixels), appareil
  réel, UI navigateur, MCP déployé (local seulement, dernière étape).
- Suite MCP complète verte : timeout sous contention + 6 échecs non
  identifiés + l'échec lecture-seule ci-dessus.
- Les 875 codées restantes : aucun échantillon supplémentaire promu
  sans test de bout en bout.
- Travail parallèle en cours hors zone (`publish_tools`, `job_priority`,
  `title_render`, `keyframe_render` non commités au moment du rapport) :
  non compté dans la matrice tant que non commité et prouvé.

## Prochaine action concrète

1. Propriétaire MCP : corriger l'inbox en lecture seule, relancer la
   suite MCP complète hors contention, identifier les 6 `F`.
2. Ajouter des tests de bout en bout ciblés (import vidéo/audio, rendu
   1080p, clip_move/clip_trim succès, job_cancel) puis relancer le
   script de promotion étendu — chaque promotion exige son test vert.
