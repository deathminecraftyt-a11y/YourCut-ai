# Tâche 11b — Hygiène intégration : .gitignore + inventaire prototypes (2026-12-21 ~19:50 CET)

Aucun commit, aucun push. Seuls fichiers touchés : `.gitignore` + ce checkpoint.
Arbre préservé (rien supprimé, `.tmp-tests/` toujours sur disque).

## 1. .gitignore — protections ajoutées (junk sûr seulement)

Ajouté en fin de `.gitignore` :
- `.tmp-tests/` — sorties de tests agents (24 fichiers : 10 `agent-connection.json`,
  4 `*.pid`, 3 `.ecproj` jetables, 4 PNG, 3 `.py` d'édition ponctuelle).
- Caches d'outils : `.pytest_cache/`, `.mypy_cache/`, `.ruff_cache/`, `.coverage`,
  `htmlcov/`, `*.pyo` (complète `__pycache__/` + `*.pyc` déjà présents).
- Temporaires éditeur/processus : `*.pid`, `*.tmp`, `*.temp`, `*.swp`, `*.swo`, `*~`.
- `docs/captures/ui-connexion-2026-12-21/*.png` — **étroit volontairement** :
  `docs/captures/` entier n'est PAS ignoré car 6 PNG suivis utiles y vivent
  (`pwa-390.png`, `gui-montage-1280.png`, …) et `RAPPORT.md` + `captures.mjs`
  du dossier daté doivent rester versionnables. Aligné décision P0-1/P1-8
  (captures de preuve hors dépôt).

Preuves :
- Avant ajout : 0 fichier suivi ne correspond à aucun de ces motifs
  (vérifié par motif sur les 4 533 fichiers suivis) → aucun code utile masqué.
- `git check-ignore -v` confirme : `.gitignore:62:.tmp-tests/` sur
  `agent-connection.json` et `edit_pack.py` ; `.gitignore:55` sur le PNG daté.
- `git ls-files --others --exclude-standard docs/captures/` ne montre plus que
  `RAPPORT.md` + `captures.mjs` (les 8 PNG de preuve sont masqués, pas supprimés).
- Non fait (accord requis) : suppression locale de `.tmp-tests/`.

## 2. Inventaire des 4 zones (mesuré ~19:50 CET, agents parallèles actifs)

Dérive en direct : catalogue = 1 460 (audit tâche 11) → 1 463 (mesure détaillée
ci-dessous) → 1 466 quelques minutes après (lot `tache07_media_index`, tâche 7).
Re-mesurer avant tout `git add`. Aucune des 4 zones n'a de fichier suivi (0 tracked).

| Zone | Non suivis | Taille | Composition | Réf. code produit | Réf. docs |
|---|---|---|---|---|---|
| `yourcut/catalogue/` | 1 463 | 11,8 Mo | 375 sous-dossiers, 1 296 .py (378 `test_*.py`), 151 .json, 16 .md, 392 `__init__.py` | **0** | 459 |
| `yourcut/pipeline/` | 6 | 49 Ko | README, `__init__`, `engine.py` 21 Ko, `types.py` 12 Ko, test 12 Ko | **0** | 7 (+1 spec catalogue) |
| `yourcut/quantum_connection/` | 5 | 64 Ko | README, `__init__`, `contract.py` 39 Ko, test 21 Ko | **0** | 8 |
| `yourcut/wave20/` | 5 | 23 Ko | `10-live-view-ui/` : README, index.html, css, js, test .mjs | **0** | 1 |

Méthode refs : grep `yourcut.<zone>` + `yourcut/<zone>/` sur tous les fichiers
texte suivis + non suivis (hors zone elle-même, hors `.tmp-tests/`, hors
`docs/plan-concret/`) ; classement par préfixe. Résultat : **aucune zone n'est
importée/référencée par le code produit** (core/mcp/web/cli/engines/craft/scripts) —
uniquement par la documentation catalogue. Isolation confirmée, pas supposée.

Imports sortants (de la zone vers le produit) :
- catalogue : **aucun** `yourcut.*` hors lui-même (272 fichiers s'importent en
  absolu `yourcut.catalogue…`, 396 en relatif) → prototypes 100 % autonomes.
- pipeline : `yourcut.engines` ×9, `yourcut.core` ×2 → branché sur les moteurs
  réels, c'est du code produit candidat (README : contrat `PipelineJobs`,
  réponse P0-2/P1-3/4/5), simplement pas encore appelé.
- quantum_connection : `yourcut.mcp` ×2 → contrat local pur (README : aucun
  réseau, préparation MCP-dernier), pas encore appelé.
- wave20 : aucun (JS autonome, README : « isolée, non publiée, à intégrer plus
  tard par le coordinateur » ; 0 occurrence `live-view`/`LiveView` dans `yourcut/web/`).

## 3. Doublons (preuves hash + noms)

- SHA-256 exact, fichiers > 200 o : **0 groupe** dans chaque zone, **0 groupe**
  entre les 4 zones et le reste de `yourcut/` (.py suivis + non suivis).
- Catalogue, structure : les 375 sous-dossiers ont tous un test ; 302 ont un
  `__init__.py` ; 151 ont un JSON (150 `spec.json` = les 150 agents + 1
  `golden96.json`) ; 174 dossiers `*_sim`/`*_gate`, 150 `agent_NNN` ; motifs
  répétés mais contenus distincts (`contract.py` ×89, `fixtures.py` ×42,
  `gate.py` ×16, `sim.py` ×13 — noms génériques, pas des copies) ;
  113 fichiers vides = tous des `__init__.py`.
- `quantum_connection` vs `yourcut/connexion/` : **pas un doublon** — 30 defs
  vs 38 defs, **0 nom commun** ; connexion = accueil/UI, quantum_connection =
  contrat d'appairage/consentement/révocation. Canonique : les deux, rôles distincts.
- `pipeline` vs reste produit : seuls noms communs `_int`/`_num` (helpers triviaux).

## 4. Scan noms secrets (noms seulement, aucune valeur lue)

Motif sur noms de fichiers non suivis + modifiés
(`secret|token|password|credential|.env|.pem|.key|api-key|…`) : **8 hits** —
7 dans `.tmp-tests/` (maintenant ignoré : `secret.png` de test, dossiers
`*token*`, `agent-connection.json`) et `yourcut/catalogue/agent_117/theme_tokens.py`
(tokens de design, nom bénin). Aucun nom secret dans le code produit.
Scan de contenu toujours à faire avant push (gitleaks ou équivalent, tâche 11).

## 5. Recommandation par dossier

| Dossier | Décision recommandée | Justification |
|---|---|---|
| `.tmp-tests/` | **Exclusion** (gitignore fait) + suppression locale après accord | Junk de test prouvé, risque n°1 d'un `git add -A` |
| `yourcut/catalogue/` | **Tri obligatoire, jamais en bloc** | Mélange prototypes isolés (agent_150, sim/gate, 0 import produit) et lots réels prouvés qui y atterrissent (ex. `tache07_media_index`, 8 tests OK). Lots réels → commit séparé par lot avec ses tests. Prototypes → commit séparé unique étiqueté « prototypes non branchés » si Nlox veut les conserver dans l'historique, sinon archive hors dépôt puis exclusion. Exclure en bloc perdrait du travail réel ; committer en bloc noierait le produit sous 1 463 fichiers non branchés |
| `yourcut/pipeline/` | **Commit séparé produit** (avec branchement ou étiquette « non branché ») | Code réel sur moteurs réels, testé, aucun doublon ; ne pas exclure |
| `yourcut/quantum_connection/` | **Commit séparé « préparation »** | Contrat pur, rôle distinct de `connexion/`, cohérent MCP-en-dernier ; ne pas exclure, ne pas fusionner |
| `yourcut/wave20/` | **Commit séparé prototype UI** ou tri vers `web/` par le coordinateur | Isolé et assumé comme tel dans son README ; ne pas mélanger au commit web |
| `docs/captures/ui-connexion-2026-12-21/` | PNG **exclus** (gitignore étroit fait), `RAPPORT.md`/`captures.mjs` **commit docs** | Preuve hors dépôt (P0-1), rapport et script régénérables versionnables |

Règle d'intégration inchangée (tâche 11) : `git add <zone>` explicite, jamais
`git add -A` ; `.gitignore` en premier commit de la série.

## Non vérifié
- Contenu/qualité des 375 prototypes catalogue (inventaire structurel seulement,
  leurs 378 tests non relancés ici).
- Scan secrets de contenu (noms seulement, par consigne).
- Comptes exacts au moment d'un futur commit (dérive multi-agents mesurée).
