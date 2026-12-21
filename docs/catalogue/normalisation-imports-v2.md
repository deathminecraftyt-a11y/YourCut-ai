# Normalisation imports v2 — application sûre (dry-run, prototype)

> Statut : **prototype dry-run non appliqué**. Aucun fichier du catalogue
> modifié, aucune CI touchée, aucun commit.
> Zone : `yourcut/catalogue/normalisation_imports_v2/` + ce document.
> Références : `docs/catalogue/plan-tests-ci.md` (§2 convention, §3 ordre
> d'exécution, §4 collisions), `docs/catalogue/normalisation-imports-prototype.md`
> (v1 : plan AST + simulation mémoire, réutilisée telle quelle).

## Ce que la v2 ajoute à la v1

La v1 planifie et simule. La v2 (`normalisation_imports_v2/application.py`)
ajoute les quatre garanties qui manquaient avant d'appliquer un jour :

| Garantie | Mécanisme |
|---|---|
| **Manifeste hash** | SHA-256 de chaque fichier `.py` + liste des dossiers sous la racine (hors outils `normalisation_imports{,_v2}` et `__pycache__`), empreinte d'arbre unique. Périmètre = exactement ce dont le plan dépend ; les non-Python (`spec.json`…) sont hors manifeste pour ne pas refuser à faux quand une zone parallèle y écrit. Les textes sont capturés dans la même passe que les hash (instantané). |
| **Refus si l'arbre a changé** | `prepare()` : manifeste → plan v1 → simulation → re-vérification. `application_refusals()` re-hache au moment de l'appel. Tout écart (modifié/ajouté/supprimé, dossier ajouté/supprimé) refuse l'application : re-planifier, jamais appliquer un plan périmé. |
| **Rollback planifié + simulé** | Une entrée par écriture : `restore_file` (hash attendu après application, hash + texte d'origine) et `delete_created` pour les `__init__.py` créés (suppression seulement si le hash est toujours celui du contenu créé). `simulate_rollback()` applique l'inverse à l'état simulé et prouve le retour exact aux hash du manifeste. |
| **Importabilité simulée** | Sous-processus Python isolé, finder mémoire servant l'arbre **virtuel** (instantané du manifeste + modifications simulées + `__init__.py` créés) sous les noms qualifiés. Dossier sans `__init__.py` virtuel = non importable (package régulier, pas de namespace PEP 420 qui masquerait le problème) ; import bare d'un module du catalogue bloqué ; aucun chemin réel du catalogue dans `sys.path` ; `__file__` = chemin réel post-application (cas `agent_095`, `p1_interface` qui le lisent à l'import) ; bytecode coupé. Chaque `test_*.py` est importé, ses cas comptés (loader seul, aucun test exécuté) : c'est la preuve de l'étape 3 du plan §3, obtenue **avant** application. Avec `prepared=None` (arbre brut), la même preuve échoue : contrôle négatif. |

## Plan d'application sûr (futur applicateur, hors prototype)

1. **Geler** l'arbre (plan §3 étape 0) : aucune zone parallèle n'écrit
   dans `yourcut/catalogue/` pendant la fenêtre. Mesure ci-dessous :
   sans gel, le gate refuse — c'est son rôle.
2. `prepare()` puis exiger : 0 refus v1, simulation résidu
   bare/hacks/parse = 0, rollback simulé écarts = 0, importabilité
   virtuelle propre (tous modules importés, 0 bloqué).
3. `application_refusals()` immédiatement avant d'écrire ; tout écart
   → abandon, retour à 1 (re-planifier sur le nouvel arbre).
4. Écrire fichier par fichier en re-vérifiant, juste avant chaque
   écriture, le hash du manifeste (fenêtre TOCTOU) ; créer les
   `__init__.py` seulement s'ils sont toujours absents. Au premier
   écart ou erreur : **rollback** avec les entrées planifiées (chacune
   gardée par son hash attendu — ne jamais écraser un fichier qui a
   encore bougé, le signaler).
5. Après écriture : re-manifeste, re-plan (doit être vide :
   idempotence), loader réel `discover -s yourcut/catalogue -t .`
   (étape 3), suite complète + tri (étape 4), step CI seulement
   ensuite (étape 5), staging chirurgical (étape 6). Jamais l'inverse.

Choix assumé : gate **strict** (tout changement d'arbre refuse, même
hors des 99 fichiers du plan). Un gate restreint aux fichiers du plan
laisserait passer de nouveaux dossiers à imports bare créés pendant la
fenêtre, qui réintroduiraient le problème après normalisation. Le prix
est le gel de l'étape 1 ; l'assouplir est une décision à prendre
explicitement, pas un défaut à corriger en silence.

## CLI et codes de sortie

```bash
# Depuis la racine du dépôt, lecture seule, aucun test exécuté :
python3 -m yourcut.catalogue.normalisation_imports_v2
python3 -m yourcut.catalogue.normalisation_imports_v2 --json
python3 -m yourcut.catalogue.normalisation_imports_v2 --no-importability
```

Sortie : `0` applicable et arbre inchangé du début à la fin, `1`
refus/résidu/arbre changé/échec d'import simulé, `2` racine invalide.

## Mesure réelle (lecture seule, 2026-12-21 ~16:30 CET, 2 runs)

Arbre en mouvement continu (zones parallèles : 513 → 547 fichiers `.py`,
197 → 206 dossiers entre les runs). Les bloqueurs de normalisation sont
stables et identiques au plan §1.1 et à la v1 :

```text
imports bare        : 105 dans 99 fichier(s)   (104 rewrite + 1 fallback agent_091)
actions             : create_init 76, rewrite_import 104, remove_sys_path 5,
                      trim_unused_import 6, remove_fallback 1, fix_docstring 2
__init__.py manquant: 76   (74 du plan + 2 dossiers récents de zones parallèles)
simulation mémoire  : 99 fichiers modifiés, 76 __init__ créés,
                      résidu bare=0 hacks=0 parse=0
rollback simulé     : 99 fichiers restaurés, 76 __init__ supprimés, écarts=0
importabilité virt. : 196/196 puis 197/197 modules de test importés,
                      2101 puis 2117 cas comptés (loader seul),
                      bloqués sans __init__=0, échecs=0
APPLICATION REFUSÉE : arbre changé pendant la fenêtre (~20-40 s) —
                      ajouts/modifications de zones parallèles hors
                      périmètre agents (nouveaux dossiers *_v2/*_sim/*_gate)
```

Lecture : le plan, la simulation, le rollback et l'importabilité sont
propres sur l'instantané mesuré ; seul le gate d'arbre refuse, parce
que le catalogue bouge en continu. L'application réelle exige le gel
(étape 1 ci-dessus) — ou une décision explicite d'assouplir le gate.

Deux causes racines trouvées et corrigées pendant la mesure (tests de
non-régression ajoutés) : (a) le loader virtuel ne posait pas
`__file__` → `NameError` sur `agent_095`/`p1_interface` ; (b) la preuve
relisait le disque après le plan → incohérence quand l'arbre bougeait
entre les deux ; elle porte maintenant sur l'instantané du manifeste,
et c'est le gate — pas la preuve — qui refuse.

## Preuves (tests du prototype)

`yourcut/catalogue/normalisation_imports_v2/test_application.py` —
fixtures synthétiques, aucun fichier du vrai catalogue modifié :

```bash
PYTHONDONTWRITEBYTECODE=1 python3 -m unittest \
  yourcut.catalogue.normalisation_imports_v2.test_application -v
# Ran 14 tests — OK (skipped=1 : mesure réelle, opt-in)

YOURCUT_CATALOGUE_REEL=1 PYTHONDONTWRITEBYTECODE=1 \
  python3 -m unittest \
  yourcut.catalogue.normalisation_imports_v2.test_application.TestRealCatalogue -v
# ≥105 bare / ≥99 fichiers / ≥74 __init__ / ≥5 hacks, simulation +
# rollback + importabilité propres, ≥1300 cas. (Non lancé ici : le
# gate d'arbre y est volontairement hors assertions, l'arbre bouge ;
# la mesure CLI ci-dessus est la preuve réelle du jour.)
```

Couvert : manifeste déterministe et diff (modifié/ajouté/supprimé/
dossier), non-Python hors manifeste, racine invalide, prepare complet
sans écriture (hash avant/après), rollback simulé revenant au
manifeste, refus après modification et après ajout post-prepare,
importabilité virtuelle propre sans toucher le disque, contrôle
négatif arbre brut (bloqués + échecs), homonymes résolus par nom
qualifié, module lisant `__file__` à l'import, instantané cohérent
malgré ajout/modification disque post-prepare (preuve propre, gate
refusé).

## Limites / non vérifié

- L'importabilité virtuelle prouve l'import des modules de test et de
  leurs dépendances, pas que les tests passent (plan §3 étape 4, après
  application), ni l'import des sources non couvertes par un test.
- Un module qui lirait un fichier voisin à l'import via `__file__`
  lirait le vrai fichier (lecture seule) : fidèle au post-application,
  mais ce n'est plus 100 % virtuel pour ces lectures-là.
- Fenêtre de mesure ~20-40 s sur cette VM ; sans gel, le gate refusera
  presque toujours tant que des zones parallèles écrivent.
- Non appliqué, non branché en CI, aucun commit : l'ordre du plan §3
  reste la référence.
