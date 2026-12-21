# Checklist d'application du catalogue YourCut — ordre d'exécution

Date : 2026-12-21. **Checklist seule, rien n'est appliqué par ce fichier.**
Aucun renommage, aucune régénération, aucun commit/push/MCP n'ont été faits
pour le produire. Zone exclusive de cette tâche : ce fichier.

Sources : `decisions-nlox-v3.md`, `checkpoint-consolidation-2026-12-21.md`,
`plan-normalisation.md`, `plan-cloture-managers.md` (les 4 présents) ;
compléments pour les étapes que ces 4 ne détaillent pas :
`plan-correction-statuts.md` (étape 5), `normalisation-imports-v2.md` et
`plan-tests-ci.md` (étapes 7–9). Skills : `evidence-based-completion`,
`critic-loop`.

Ordre imposé, non négociable sans replan :
**gel → sauvegarde → renommage 20 rapports → queue → rétrogradations
statuts → ai_tool/spec → imports → tests → CI → commit par lots.**

Règles transverses :

- Une étape ne démarre que si la preuve de l'étape précédente est capturée
  (sortie réelle, hash, compteur relu sur disque). Un compteur cité des
  sources est périssable : l'arbre bougeait encore au checkpoint
  (+37 dossiers, +38 `.md` en ~6 min) — **re-mesurer à chaque porte**.
- ⛔ = décision bloquante de Nlox : sans elle, l'étape concernée ne
  démarre pas (défaut fail-closed). Aucune décision ci-dessous n'est prise.
- Jamais `git add -A` (centaines de fichiers hors catalogue modifiés/non
  suivis). Staging nominatif par lot, `git diff --cached --stat` relu.
- `docs/catalogue/` et `yourcut/catalogue/` sont non suivis par git :
  avant le premier commit, git ne protège rien ; manifeste + archive
  font foi. Ne jamais lancer `queue_manager.py`/`build_matrix.py`
  « pour voir » : ils écrivent (`queue.json`, `MATRICE-1320.md`).

## Étape 1 — Gel

- [ ] Réserver dans le journal partagé : `docs/catalogue/agents/`,
  `docs/catalogue/managers/`, `docs/catalogue/slices-150.json`,
  `yourcut/catalogue/` ; confirmer qu'aucun agent n'y écrit.
- [ ] ⛔ **P0-1** (sauvegarde), **P0-7** (registre + gel des noms +
  définition du compteur : cœur 72 exact recommandé, noms hérités gelés
  7 vs 15 à harmoniser, cible maturité ~103), **P0-9** (compteur IA)
  tranchées par Nlox, dans cet ordre. Sans P0-1 : aucun codage dans
  l'arbre (R0), lecture/prototype seulement.
- [ ] Manifeste régénéré sur l'arbre gelé (chemin → SHA-256, taille)
  pour les 150 rapports + 149 `spec.json` ; compteurs git re-mesurés
  (HEAD, modifiés, non suivis, ignorés classés).
- **Preuve attendue** : journal de réservation, réponses P0-1/P0-7/P0-9
  écrites, manifeste daté + son SHA-256, compteurs frais (pas ceux du
  checkpoint de 16:33).
- **Rollback** : rien n'a été modifié ; lever le gel et la réservation.

## Étape 2 — Sauvegarde

- [ ] Archive tar des deux dossiers catalogue + SHA-256 de l'archive,
  vérifiée par relecture ; copie hors VM si P0-1 = A (filet privé
  chiffré `gpg`, clé détenue par Nlox hors VM et hors chat).
- [ ] Inventaire des ignorés par classe avec verdict (régénérable
  justifié / archive privée / abandon signé) ; patch orphelin et
  `.cache/` en archive privée, jamais committés tels quels ;
  neutralisation des chemins `/home/…/` et e-mails avant gel.
- [ ] ⛔ **P1-8** (à régler ici, avant tout commit docs) : captures PNG
  hors dépôt (manifeste + SHA + archive privée) recommandé, ou git-lfs.
- [ ] Restauration prouvée en projection (extraire dans un dossier
  temporaire, comparer au manifeste).
- **Preuve attendue** : hash d'archive, verdicts d'ignorés écrits,
  restauration comparée hash par hash. Le manifeste seul n'est pas une
  sauvegarde : il vérifie une copie, il ne la reconstruit pas.
- **Rollback** : supprimer l'archive/projection ; l'arbre est intact.
- ⚠️ **Tension à trancher au gel** : P0-1 = A exige « commits découpés +
  push vérifié » dès la sauvegarde, alors que cette checklist place les
  commits en étape 10. Si Nlox confirme P0-1 = A strict, le lot 1 de
  l'étape 10 remonte ici (commit + push de l'état gelé, avant tout
  renommage) et l'étape 10 ne garde que les lots de transformation.
  Ne pas décider seul : marquer le choix dans le journal.

## Étape 3 — Renommage des 20 rapports

- [ ] Baseline : `cd docs/catalogue/agents && sha256sum *.json |
  LC_ALL=C sort` conservée ; plan prototype `planifier_renommage`
  exigé `ok=True`, 20 renommages / 130 inchangés / 0 erreur,
  `hashes_identiques` vrai. Plan périmé (hash bougé) = re-planifier,
  jamais forcer.
- [ ] Tests réels **avant** renommage (ils assertent l'état
  pré-renommage) : `YOURCUT_CATALOGUE_REEL=1 python3 -m unittest
  yourcut.catalogue.renommage_rapports.test_renommage_rapports
  yourcut.catalogue.queue_alignement.test_queue_alignement`.
- [ ] Renommer exactement, contenu inchangé (`mv`, pas `git mv` :
  fichiers non suivis), zéro collision vérifiée :
  `agent-18→018, 22→022, 43→043, 44→044, 45→045, 51→051, 55→055,
  63→063, 86→086, 87→087, 88→088, 89→089, 90→090, 91→091, 92→092,
  93→093, 95→095, 97→097, 98→098, 99→099` (`.json`, dans
  `docs/catalogue/agents/`).
- [ ] Mettre à jour les 133 occurrences `created_files` auto-référentes
  dans les 20 rapports ; **ne pas** réécrire les 34 mentions externes
  (rapports datés = instantanés historiques).
- **Preuve attendue** : 150 noms `^agent-[0-9]{3}\.json$`, numéros
  1–150 une fois chacun ; SHA-256 des 20 = baseline (avant l'étape
  `created_files`, dont le diff est limité à ces chaînes) ;
  `verifier_apres` vert ; validateur matrice `ok=True` 150/150,
  1 320/1 320.
- **Rollback** : renommage inverse des 20 (cible → source), restauration
  des `created_files` depuis l'archive étape 2, re-vérification des
  hash contre la baseline.

## Étape 4 — Queue managers

- [ ] Archiver d'abord la queue périmée, jamais l'écraser sans trace :
  re-mesurer `sha256sum docs/catalogue/managers/queue.json` (attendu
  au plan : `142778b5…`, 88 done / 62 missing / 0 invalid — si
  différent, arrêter et re-mesurer) ; copie `cp -n` vers
  `docs/catalogue/managers/archive/queue-2026-12-21-perimee-88-62-0.json`,
  hash de la copie = hash de l'original.
- [ ] Régénérer par la voie fail-closed (`queue_alignement.
  regenerer_queue` + `exiger_valide()`, écriture atomique `os.replace`,
  aucun `.tmp` restant). Repli `queue_manager.py` seulement si le
  prototype est indisponible, contrôles alors un par un.
- **Preuve attendue** : compteurs **relus sur le fichier écrit** :
  150 done / 0 missing / 0 invalid, 10 managers × 15 done,
  `next_task="audit qualité"` partout, union des `done` = 1–150 sans
  doublon ; hash attendu `0185699b…` si rapports/slices inchangés et
  sérialisation identique, sinon écart expliqué ligne par ligne ;
  idempotence (2e régénération en mémoire, diff vide) ; hash de
  `slices-150.json` inchangé.
- **Rollback** : restaurer la queue depuis l'archive (copie + hash
  `142778b5…`), conserver la queue fautive en `queue-echec-<heure>.json`
  pour diagnostic, ne jamais écraser l'archive.

## Étape 5 — Rétrogradations de statuts (P0-9)

- [ ] ⛔ **P0-9** tranchée (A recommandé : 7 rétrogradations +
  2 renommages, compteur 23 → 16 provisoires dont 6 à re-prouver ;
  B strict : compteur 9–11). Sans décision : ne pas appliquer, et ne
  pas annoncer les 23.
- [ ] Geler les fichiers JSON touchés + `MATRICE-1320.md` ; relire les
  valeurs courantes par `id` (pas par ligne) ; si un `status`/`ai_tool`
  ciblé a déjà changé, s'arrêter et re-valider.
- [ ] Appliquer en un lot atomique : ids 73, 528, 553, 819 →
  `codee_non_prouvee` ; ids 771, 772, 773 → `moteur_separe` ; pour
  chacun, `evidence` **appendue** (preuve moteur conservée) et
  `next_action` remplacée par la preuve manquante exacte.
- [ ] Renommages d'outils associés : `project_open` → `project_get`,
  `media_missing_report` → `qa_report` ; `ai_tool` fantômes (ids 2, 74,
  tables B/D/E) vers les noms canoniques gelés P0-7, avant tout autre
  changement de statut ; alias jamais exposés au MCP.
- [ ] Régénérer `MATRICE-1320.md` et `INDEX.md` ; compteurs attendus :
  `disponible_prouvee_ia` 23→16, `codee_non_prouvee` 850→854,
  `moteur_separe` 79→82, total 1 320 inchangé.
- [ ] Re-prouver les 6 provisoires (ids 135–139, 585) dès que
  `test_agent_loop` repasse au vert (rapporté : 3 échecs
  `approval_unverified` sur 12) ; sinon les rétrograder à leur tour.
- **Preuve attendue** : diff limité aux 9 entrées + matrice/index,
  compteurs relus sur disque = tableau ci-dessus, sortie
  `test_agent_loop` jointe (verte ou échecs nommés).
- **Rollback** : restaurer les JSON + matrice depuis l'archive étape 2
  (ou `git checkout` si déjà commités), re-vérifier les compteurs 23/850/79.

## Étape 6 — Normalisation `ai_tool` / `spec.json`

- [ ] ⛔ Micro-décisions avant `--apply` : alias
  `yourcut.animation.2d/3d → animation_2d/3d` (ids 342, 343 +
  `agent_039/spec.json`) ; `bitrate_mode=crf|cqp` (id 856, humain,
  pas le script) ; enrichir les 1 320 lignes (recommandé) ou les 96
  seules ; `__init__.py` pour `agent_045`.
- [ ] Dry-run du script de migration (idempotent, `--apply` explicite) :
  96 lignes `ai_tool` non canoniques (31 composites, 29 annotations,
  23 paramètres, 11 slash, 2 segments numériques) décomposées en
  `ai_tool` + `ai_tools[]` + `ai_tool_params` + `ai_tool_note` +
  `ai_tool_raw` verbatim ; échec si cible existante, alias co-présents,
  id dupliqué/absent, valeur non décomposable.
- [ ] `spec.json` : 88 variantes de schéma → enveloppe canonique
  `schema_version: 1`, clés inconnues préservées dans `extra{}` (aucune
  clé supprimée, co-présence d'alias = échec, pas d'écrasement) ;
  `tools` dict (4 fichiers) → liste ; `features[]` → `tools[]` ;
  libellés français `name` → `label_fr`. `p1_connexion/spec.json` et
  `p0_*`/`p1_*` hors périmètre.
- [ ] Créer `yourcut/catalogue/agent_045/spec.json` reconstruit (slice 45
  + rapport `agent-045` + en-tête `text_overlays.py`),
  `"reconstructed": true`, paramètres non inventés.
- [ ] Écriture fichier par fichier : temporaire même dossier, validation
  JSON + schéma, `os.replace` atomique, journal par fichier.
- **Preuve attendue** : 150 rapports paddés + 150 spec ; ids 1–1320
  uniques, `ids_par_agent` inchangés ; chaque `ai_tool_raw` = valeur
  d'origine du manifeste ; multiset des tokens `yourcut.*` préservé
  (hors alias 2d/3d validé et consigné) ; 1 320 `ai_tool` canoniques
  (regex `^yourcut\.[a-z][a-z0-9_]*(\.[a-z][a-z0-9_]*)*$`) ; pour
  chaque spec, union(clés canoniques, `extra`) ⊇ clés d'origine,
  valeurs `extra` verbatim ; reconstruction inverse testée ;
  diff de `MATRICE-1320.md` limité aux 96 cellules `ai_tool`.
- **Rollback** : restaurer depuis l'archive étape 2, revérifier les
  SHA-256 du manifeste-avant ; ne rien laisser à moitié migré.
- ⚠️ Ordre interne : les renommages d'outils de l'étape 5 doivent être
  dans le manifeste-avant de cette étape, sinon le contrôle
  `ai_tool_raw` les signalera comme écarts. Re-générer le manifeste
  entre les étapes 5 et 6.

## Étape 7 — Imports / packages

- [ ] Re-planifier sur l'arbre gelé (chiffres des sources, à re-mesurer :
  105 imports bare dans 99 fichiers, 76 `__init__.py` manquants,
  actions `create_init`/`rewrite_import`/`remove_sys_path`/
  `trim_unused_import`/`remove_fallback`/`fix_docstring`).
- [ ] `prepare()` du prototype v2 : exiger 0 refus, simulation résidu
  bare/hacks/parse = 0, rollback simulé écarts = 0, importabilité
  virtuelle propre (tous les `test_*.py` importés en loader seul,
  0 bloqué) ; contrôle négatif sur arbre brut = échec attendu.
- [ ] `application_refusals()` immédiatement avant d'écrire ; tout
  écart d'arbre (même hors plan, gate strict assumé) → abandon,
  retour au gel et re-planification. Assouplir le gate = décision
  explicite, pas un défaut.
- [ ] Écrire fichier par fichier en re-vérifiant le hash du manifeste
  avant chaque écriture (fenêtre TOCTOU) ; créer les `__init__.py`
  seulement s'ils sont toujours absents.
- **Preuve attendue** : re-manifeste + re-plan vide (idempotence),
  loader réel `discover -s yourcut/catalogue -t .` propre, 0 import
  bare restant.
- **Rollback** : entrées planifiées gardées par hash (`restore_file`,
  `delete_created` seulement si le hash est encore celui du contenu
  créé) ; ne jamais écraser un fichier qui a encore bougé, le signaler.

## Étape 8 — Tests

- [ ] Mettre à jour les tests réels pré-renommage (étape 3) vers le
  nouvel état attendu (0 renommage, queue 150/150 directe) ou retirer
  le mode réel — après renommage ils échouent par conception ; ne pas
  déclarer « tests verts » en omettant ce mode. Zones des prototypes
  à réserver pour ce geste.
- [ ] Suite complète locale + tri des échecs (étape 4 de
  `plan-tests-ci.md`) ; tests directs manquants ajoutés (ids 135, 138,
  139, 819) ; validateur matrice + queue + `build_matrix.py --check`
  cohérents (même verdict 150/150, 1 320/1 320).
- [ ] Compteur d'outils recompté sur `tools/list` réel et comparé à la
  ligne gelée P0-7 (formule écrite, jamais un chiffre nu ; « 82 »
  interdit sans formule).
- **Preuve attendue** : sorties de test réelles jointes (commande,
  nombre de cas, échecs nommés), pas un comptage statique de
  `def test_`. Lister explicitement le non-vérifié (appareil réel,
  binaire release, MCP live : hors de cette checklist).
- **Rollback** : aucun état produit modifié ; un échec renvoie à
  l'étape fautive (5, 6 ou 7) avec cause racine, pas de re-tentative
  identique.

## Étape 9 — CI

- [ ] Ajouter le step CI `unittest discover` (dans `check`, après le
  step Python existant, `plan-tests-ci.md` §3 étape 5) **seulement
  après** l'étape 8 verte en local — jamais l'inverse.
- [ ] Ajouter le validateur (regex noms + schéma + ids) en CI ou
  pré-commit : sans lui, les prochains agents recréeront 88 variantes
  (cause racine = absence de schéma imposé).
- [ ] Vérifier les minutes GitHub Actions disponibles avant de pousser
  (dépôt public : illimité ; ne pas supposer, le constater sur le run).
- **Preuve attendue** : URL du run CI vert sur le commit poussé,
  jobs nommés ; un CI vert est un indice, pas la preuve produit
  (surface réelle = hors périmètre ici).
- **Rollback** : retirer le step CI dans un commit séparé ; le code et
  les données restent valides sans lui.

## Étape 10 — Commit par lots (+ push vérifié)

Un lot = un commit, staging nominatif, `git diff --cached --stat` relu
avant chaque commit, push après chaque lot ou en fin de série selon
P0-1 (voir tension étape 2) ; sortie d'étape 0 = push final vérifié
incluant registre, renommages et licences.

- [ ] **Lot 1 — état gelé/docs** : décisions, checkpoint, plans,
  checklist, `INDEX.md` ; captures exclues (P1-8), patch orphelin
  jamais tel quel.
- [ ] **Lot 2 — rapports + queue** : `docs/catalogue/agents/` (150 noms
  canoniques), `docs/catalogue/managers/` (queue 150/150 + archive
  périmée), `slices-150.json`, prototypes renommage/queue + tests mis
  à jour.
- [ ] **Lot 3 — statuts** : JSON rétrogradés (étape 5),
  `MATRICE-1320.md`, `INDEX.md` régénérés.
- [ ] **Lot 4 — ai_tool/spec** : rapports enrichis, 150 `spec.json`
  canoniques, manifeste-avant/après + journal de migration.
- [ ] **Lot 5 — imports** : réécritures + `__init__.py` créés.
- [ ] **Lot 6 — CI** : workflows + validateur.
- [ ] ⛔ Décision explicite de suivre ou non les deux dossiers
  catalogue dans git (ils sont non suivis ; la migration ne le décide
  pas seule) — sans suivi, les lots 2–5 n'existent pas.
- **Preuve attendue** : hash de chaque commit, `git status` propre sur
  les zones catalogue, push vérifié sur le remote (`git ls-remote` /
  page du dépôt), run CI vert sur le dernier commit.
- **Rollback** : `git revert` du lot fautif (jamais de push forcé sans
  approbation explicite de Nlox) ; les lots précédents restent valides,
  chaque lot étant autonome et prouvé avant le suivant.

## Décisions bloquantes — récapitulatif

| Décision | Bloque | Sans décision |
|---|---|---|
| ⛔ P0-1 sauvegarde (+ tension commits étape 2/10) | étapes 1–2, tout codage | lecture/prototype seulement, risque de perte VM ouvert |
| ⛔ P0-7 registre/gel/compteur (72 exact ? noms hérités 7 ou 15 ?) | étapes 1, 5 (renommages), 8 (recompte) | aucun outil enregistré, doublons en croissance |
| ⛔ P0-9 compteur IA (A : 16 provisoires / B : 9–11) | étape 5 | ne pas annoncer les 23 |
| ⛔ P1-8 binaires git/captures/patch orphelin | étapes 2, 10 lot 1 | historique gonflé ou commit bloqué |
| ⛔ Micro : alias `animation_2d/3d`, `bitrate_mode` id 856, 1320 vs 96, `__init__` agent_045 | étape 6 | migration non lançable en `--apply` |
| ⛔ Suivi git des dossiers catalogue | étape 10 lots 2–5 | sauvegarde = archive seule |
| P0-2/P0-3/P0-4/P0-5/P0-6/P0-8, P1-1…P1-11 (hors P1-8) | lots produit ultérieurs | hors périmètre de cette checklist ; MCP `yourcut.*` = toute dernière étape, après tout ceci |

## Non vérifié / limites de cette checklist

- Lecture documentaire des sources nommées ; aucun code, test, binaire,
  serveur ou appareil exercé pour la produire ; aucun fichier autre
  que celui-ci touché, aucun commit/push.
- Tous les chiffres (hash queue, 96 lignes, 105 imports, compteurs git)
  sont ceux des sources au 2026-12-21 et périssables : re-mesurer à
  chaque porte sur l'arbre gelé.
- Passe critique appliquée : tension P0-1 vs étape 10 signalée (étape 2),
  manifeste à régénérer entre étapes 5 et 6, tests réels qui échouent
  par conception après renommage, gate imports strict vs arbre en
  mouvement, CI après tests locaux jamais l'inverse. Reste ouvert :
  vérité sémantique des `evidence`/statuts et existence réelle des
  1 091 outils canoniques distincts dans un registre — hors périmètre,
  chantier suivant.
