# Checkpoint vague catalogue — final (lecture seule)

Instantané : **2026-12-21 15:59 CET** (Europe/Brussels), dépôt `~/workspace/YourCut-ai`.
Méthode : comptages `ls`/`find`/`grep`/`git status` uniquement, aucun test relancé,
aucun commit. Seule écriture de cette tâche : ce fichier.
⚠️ Vague encore active pendant le comptage : `docs/catalogue/*.md` est passé de
46 (15:58) à 48 (15:59) et `yourcut/catalogue/` de 167 à 169 dossiers.
Les chiffres ci-dessous sont donc datés, pas définitifs. Ce fichier lui-même
porte le total docs à 49 après écriture.

## docs/catalogue/*.md : 48 avant ce checkpoint

Plus récents (mtime convertie CET) :
- 15:59 `registre-outils-prototype.md`
- 15:58 `attribution-craft-libs.md` (7 029 o)
- 15:57 `sauvegarde-restauration.md`, `decisions-nlox-v2.md`,
  `validateur-matrice.md`, `g0-baseline.md`
- 15:56 `plan-licence-suite.md`, `sauvegarde-archive.md`, `plan-tests-ci.md`
- 15:55 `decisions-nlox.md`, `qa-prouvees-ia.md`, `plan-normalisation.md`,
  `manifest-sauvegarde.md`, `plan-registre-outils.md`
- Plus ancien : `catalogue-fonctionnalites-1320.md` (14:37 CET) ;
  `MATRICE-1320.md` 475 250 o (15:47 CET).

Intégrations présentes (aucune absente) :
`integration-a.md` 12 942 o (15:48), **`integration-b.md` 15 301 o (15:49)**,
`integration-c.md` 14 143 o (15:51), **`integration-d.md` 16 161 o (15:50)**,
**`integration-e.md` 14 190 o (15:49)**, `integration-f.md` 13 889 o (15:49),
`integration-g-securite.md` 32 280 o (15:54).

## Documents agents : aucun manquant

`docs/catalogue/agents/` : **150 fichiers `.json`, numéros 1–150 complets,
0 manquant, 0 doublon** (vérifié par extraction des numéros).
Seule irrégularité de nommage : 20 fichiers non paddés sur 3 chiffres
(`agent-18.json`, `agent-22.json`, `agent-43/44/45.json`, `agent-51.json`,
`agent-55.json`, `agent-63.json`, `agent-86…93.json`, `agent-95.json`,
`agent-97/98/99.json`) contre 130 au format `agent-NNN.json`.

## yourcut/catalogue/ : 169 dossiers, 957 fichiers

- **150 prototypes `agent_001`…`agent_150`** : 853 fichiers, 380 `.py`.
- **8 dossiers `p0_*`** (apercus, approbation, captions_voix, export, mcp,
  mlt, templates, voix) : 38 fichiers, 26 `.py`.
- **6 dossiers `p1_*`** (audio, connexion, couleur, ia_media, interface,
  licence) : 47 fichiers, 31 `.py`.
- 5 autres : `ci_gate`, `g1_processus`, `registre_outils`,
  `renommage_rapports`, `validateur_matrice` (les 2 derniers-nés pendant
  le comptage : `g1_processus`, `renommage_rapports`).
- Total `.py` : 448 ; fichiers de test `test_*.py`/`*_test.py` : 169 ;
  occurrences `def test_` : **1 449** (agents 1 043, p0 184, p1 148,
  autres 74). Comptage statique, pas une exécution.

## Tests annoncés dans les docs (non relancés ici)

- `synthese-p0-p1.md` : **311 tests verts annoncés** (184 P0 + 127 P1,
  « Ran 311 tests in 14.388s — OK »). Écart à noter : le comptage statique
  actuel donne 184 `def test_` en p0 (conforme) mais **148 en p1**,
  soit +21 depuis la synthèse — ajouts postérieurs probables, à re-prouver.
- Détail p0 annoncé : aperçus/jobs 19, approbation/auth 16, captions/voix 26,
  consentement voix 27, deux chemins MCP 24, export 15, MLT 35.
- Détail p1 annoncé : audio 26, connexion 29, IA média 26, licence 21
  (couleur et interface : pas de total annoncé retrouvé par grep).
- `g0-baseline.md` : 102 tests (24/16/35/27). `validateur-matrice.md` : 23.
- `qa-prouvees-ia.md` / `decisions-nlox-v2.md` : 52 tests lecture/opérations OK,
  mais `test_agent_loop` : 12 tests, **3 échecs** `approval_unverified`
  (fail-closed) — échec annoncé, non masqué.
- `plan-tests-ci.md` : 437 fichiers Python catalogue annoncés au moment de sa
  rédaction ; comptage actuel 448, cohérent avec une vague encore active.

## Git (15:59 CET)

- Branche `main` = `origin/main`, HEAD `1709a71`
  « CI partie par partie: 9 builds parallèles checkpoints… [skip ci] ».
- `git status --porcelain` : **257 entrées = 211 modifiés (` M`) +
  46 non suivis (`??`)**, aucun staged.
- `docs/catalogue/` et `yourcut/catalogue/` sont chacun **une seule entrée
  non suivie** (dossiers entiers jamais committés) : tout le travail de la
  vague catalogue est hors git à cet instantané.
- Aucun commit fait par cette tâche.

## Non vérifié (evidence-based-completion)

- Aucun test relancé : les « verts » ci-dessus sont les annonces des docs,
  pas une preuve fraîche. L'écart p1 127 annoncés / 148 comptés reste à trancher
  par une exécution.
- Contenu et qualité des 48 docs et 169 dossiers non audités (comptage seul).
- Chiffres mouvants : la vague écrivait encore pendant ce checkpoint
  (+2 docs, +2 dossiers, +1 fichier en ~1 minute).
- Rien vérifié sur appareil réel ni en CI distante.
