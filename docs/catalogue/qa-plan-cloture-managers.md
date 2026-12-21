# QA adversariale — plan de clôture managers (`plan-cloture-managers.md`)

- Date : 2026-12-21 16:09 CET. Méthode : skill `critic-loop` (passe
  hostile : exactitude, cas limites, sécurité des gestes, rollback).
- Zone exclusive : ce fichier uniquement. **Aucun renommage, aucune
  régénération, aucun archivage, aucun commit.** Tout a été vérifié en
  lecture seule et en simulation mémoire ; `queue_manager.py` et
  `build_matrix.py` n'ont **pas** été exécutés (ils écrivent).
- Verdict : **plan sain dans ses faits, mais pas encore exécutable tel
  quel** — 3 failles P1 à corriger avant le geste coordonné (G5 qui
  laisse passer une queue 149/150, `--check` inexistant qui écrit,
  rollback qui peut détruire la pièce de diagnostic), plus des portes
  non opérationnalisées (G2 absente, validateur sans commande, archive
  sans `mkdir`). Aucune faille ne remet en cause le diagnostic
  150/150 ni les hash annoncés : tous revérifiés ci-dessous.

## 1. Faits du plan revérifiés (preuves, 2026-12-21)

| Affirmation du plan | Résultat QA |
|---|---|
| 150 rapports, 20 non paddés (18, 22, 43/44/45, 51, 55, 63, 86–93, 95, 97/98/99) | ✅ exact, aucun autre fichier dans `agents/` |
| Hash des 20 = tableau `renommage-rapports.md` | ✅ 20/20 recalculés identiques, 20 cibles absentes |
| `queue.json` 88/62/0, SHA `142778b5…` | ✅ exact (zones `[1,15]…[136,150]`, managers 7/9/10 très en retard : queue antérieure à l'arrivée des rapports, pas seulement aux 20 noms) |
| `slices-150.json` SHA `c3d3b1dc…`, `queue_manager.py` SHA `4418bcd6…` | ✅ exacts ; `queue_manager.py` ne cherche bien que `agent-{n:03d}.json` |
| Archive `.cache/…tar.gz` SHA `e490e2d6…`, 15:56 CET, sans le plan | ✅ exacte (963 entrées, contient `agent-18.json` et `managers/queue.json`, pas `plan-cloture-managers.md` créé après) |
| HEAD `1709a71`, `docs/catalogue/` + `yourcut/catalogue/` non suivis | ✅ exact (`??` des deux dossiers) |
| Simulation : plan 20/130/0 `ok`, `verifier_apres` ok | ✅ reproduit en mémoire |
| Queue simulée 150/0/0, 10×15, `audit qualité` partout, SHA `0185699b…` (indent=1, sans newline, 3 104 octets), idempotente | ✅ reproduit à l'identique, 2 régénérations mémoire = même hash |
| Avant renommage, `regenerer_queue` refuse : 20 erreurs `nom_non_padde`, `queue=None` | ✅ reproduit |
| Validateur matrice : avant `ok=False` (20 `nom_non_padde`, 150 fichiers, 1 320 lignes), après simulation `ok=True` 0 erreur | ✅ reproduit via `valider_catalogue` en mémoire |
| Slices : 150 agents, 1 320 ids uniques 1–1320 | ✅ exact |
| Tests synthétiques des 2 prototypes | ✅ 34 tests, OK (2 réels ignorés sans la variable) |
| Tests réels `YOURCUT_CATALOGUE_REEL=1` (2 prototypes) | ✅ 34 tests OK, hash `queue.json` inchangé avant/après |
| Tests validateur en mode réel | ✅ 23 tests OK (mais voir P2-3 : ils passent aussi avant renommage) |
| Aucune référence opérationnelle aux anciens noms dans le code | ✅ grep `*.py/*.sh/*.yml/*.toml/*.json` hors `agents/` : seuls les tests/prototypes citent `agent-18.json` comme fixture — rien à mettre à jour, comme dit le plan |

## 2. Failles P1 — à corriger avant exécution

### P1-1. Porte G5 insuffisante : `ok=True` n'implique pas 150/0/0

`regenerer_queue` distingue *refus* (ambiguïté) et *états légitimes*
(manquant/invalide) : un rapport absent ou illisible donne `ok=True`
avec une queue produite. Reproduit en mémoire sur l'inventaire simulé
renommé : 1 rapport retiré → `ok=True, 149/1/0` ; 1 rapport corrompu →
`ok=True, 149/0/1`. Le snippet de l'étape 5 écrit donc une queue
dégradée dès qu'un fichier bouge entre G3 et G5, et G5 (« `ok=True`,
aucune erreur, écriture atomique ») la laisse passer ; seul G6 la
rattrape, après écriture. Correction minimale : avant `os.replace`,
exiger compteurs 150/0/0 **et** hash du texte = `0185699b…` (ou écart
déjà expliqué), sinon ne rien écrire. Même remarque pour la voie de
repli `queue_manager.py`, qui écrit avant d'afficher ses compteurs.

### P1-2. Étape 6.6 : `build_matrix.py --check` n'existe pas et écrit

Le plan propose « `build_matrix.py --check` … si disponible ». Le
script actuel n'a aucun parsing d'arguments (`sys` ne sert qu'à
`sys.exit`) : `--check` serait ignoré et `MATRICE-1320.md` réécrit
inconditionnellement (hash actuel `822684af…`, probablement réécrit à
l'identique si les données n'ont pas bougé, mais c'est une écriture
hors zone réservée, et un écrasement silencieux si elles ont bougé).
`plan-build-matrix.md` §5.4 décrit `--check` comme critère *futur* du
durcissement, pas comme un outil disponible. Correction : retirer
cette vérification du plan de clôture, ou la remplacer par le
validateur en mémoire (P2-3) ; ne jamais lancer `build_matrix.py`
pendant la clôture.

### P1-3. Rollback post-régénération : ordre qui détruit la preuve

« Restaurer la queue depuis l'archive (copie…), conserver … la queue
fautive renommée en `queue-echec-<heure>.json` » : lu dans l'ordre
écrit, la copie écrase la queue fautive avant son renommage — le
diagnostic est perdu. Imposer l'ordre inverse, avec refus de collision
des deux côtés : 1) `mv -n queue.json queue-echec-<heure>.json`,
2) `cp -n archive/… queue.json`, 3) `sha256sum` = `142778b5…`.
Préciser aussi l'état cible du rollback : restaurer la queue 88/62 en
laissant les noms canoniques crée un état hybride (queue périmée sur
catalogue renommé) qui n'est ni l'avant ni l'après ; le plan doit dire
si le rollback G5/G6 inclut le renommage inverse des 20 ou assume
l'hybride en le nommant dans le rapport.

## 3. Failles P2 — portes et gestes à opérationnaliser

- **P2-1. Pas de porte G2, et renommage non atomique.** L'étape 2 (le
  geste irréversible en apparence) n'a ni commande ni gate ; la
  checklist saute de G1 à G3. Un crash après k<20 renommages laisse un
  état mixte que le rollback (« renommage inverse des 20 ») ne décrit
  pas : inverser une cible jamais créée échoue, et rien ne dit comment
  reprendre. Ajouter : commande exacte par fichier avec refus de
  collision au moment du geste (`mv -n` vérifié : exit 1 et source
  intacte si la cible existe ; `os.rename`/`os.replace` écraseraient),
  re-hash de chaque source juste avant son renommage (le `plan_perime`
  du prototype ne protège que la simulation), et procédure de reprise
  idempotente paire par paire (source seule → renommer ; cible seule
  avec bon hash → déjà fait ; les deux → arrêt).
- **P2-2. Étape 4 : archive sans `mkdir`, `cp -n` silencieux.**
  `docs/catalogue/managers/archive/` n'existe pas : le `cp -n` proposé
  échoue (reproduit : exit 1, « No such file or directory »). Et si la
  cible existe déjà, GNU `cp -n` sort en **exit 0** sans rien copier
  (reproduit) : seul le hash de l'étape 4.3 rattrape le cas où
  l'archive préexistante diffère. Ajouter `mkdir -p …/archive` et un
  test d'existence explicite avant copie. Le format du suffixe
  « heure » en cas de collision n'est pas spécifié (fuseau ?).
- **P2-3. G3 « validateur vert » sans commande, et test réel trompeur.**
  Le plan ne donne ni module ni snippet pour le validateur. Le test
  réel du validateur (`test_catalogue_reel`) tolère ≤20 erreurs
  `nom_non_padde` : il est vert avant comme après renommage, donc ne
  prouve pas `ok=True`. Donner le snippet `valider_catalogue(...)`
  avec assertion `rapport.ok` (vérifié ici : avant `ok=False`/20
  erreurs, après simulation `ok=True`/0), et l'ajouter aux tests de
  l'étape 6.5, qui ne cite que les 2 prototypes.
- **P2-4. Inventaire `glob("*.json")` plus faible que les tests.** Le
  snippet étape 5 et le manifeste étape 1 ne voient que `*.json` : un
  fichier parasite (`agent-018.json.tmp`, `.md`, sous-dossier) dans
  `agents/` passerait invisible, alors que les tests réels des
  prototypes utilisent `iterdir()` (tout le dossier). Aligner :
  inventaire = tout `iterdir()`, exiger exactement 150 entrées
  fichiers, comme l'étape 3.1 le prétend sans le moyen.
- **P2-5. Manifeste et inventaire « avant » non persistés.** L'étape 1
  conserve le manifeste « dans le rapport de clôture (étape 7) » et
  `verifier_apres` suppose l'inventaire avant en mémoire : si
  l'exécutant change de session entre G1 et G3, il ne reste que le
  repli tableau+manifeste — à condition que le manifeste ait survécu.
  Écrire le manifeste (trié par nom, pas par hash : `sha256sum *.json |
  sort` trie sur le hash, pénible à comparer « aux noms près ») dans un
  fichier hors zone modifiée dès G1, avec son propre SHA dans le
  rapport. Même remarque pour le plan sérialisé (`plan.resume()`).
- **P2-6. G0 : gel et sauvegarde invérifiables en l'état.** « Journal
  partagé » sans chemin, « aucun processus n'écrit » sans commande de
  contrôle, et l'option « au minimum copier queue + manifeste »
  contredit la porte (« sauvegarde fraîche hashée ») : cette option
  minimale ne sauvegarde pas les 150 rapports, donc pas de restauration
  de contenu si G3 révèle une permutation/corruption (le rollback
  renommage inverse ne répare pas un contenu). Nommer le journal,
  la commande de gel, et rendre la sauvegarde complète obligatoire
  (procédure `sauvegarde-archive.md`, ~1,2 Mio, coût négligeable).
  Réserver aussi, dès G0, les zones touchées plus tard : prototypes
  (mise à jour des tests réels), rapport de clôture, `INDEX.md`.
- **P2-7. Séquence de mise à jour des tests réels.** Après renommage,
  les tests réels échouent par conception jusqu'à leur mise à jour ;
  avant, la version mise à jour échouerait. Le plan dit « dans le même
  geste coordonné » sans ordre : préciser que la fenêtre rouge est
  assumée, bornée, et qu'aucun « tests verts » n'est déclaré dedans.
  Détail d'exactitude : le test réel queue n'assert pas le hash
  `142778b5…`, seulement hash avant = hash après dans le test ; son
  échec post-clôture viendra de l'assertion « 20 refus », pas du hash.
- **P2-8. Snippet étape 5 : durabilité et collisions.** `write_text`
  sans `encoding="utf-8"` (dépend de la locale ; `queue_manager.py` a
  le même défaut, le hash attendu suppose UTF-8), pas de `fsync`
  fichier+dossier (atomicité ≠ durabilité après crash), `queue.json.tmp`
  au nom prévisible écrasé sans contrôle s'il préexiste, pas de
  nettoyage du `.tmp` si une exception survient entre écriture et
  `os.replace`. Ajouter encoding explicite, refus si `.tmp` existe,
  `try/finally`, fsync — ou assumer ces limites par écrit.
- **P2-9. Étape 7 / INDEX.** `INDEX.md` ne cite pas les anciens
  compteurs, mais ne cite pas non plus `plan-cloture-managers.md`
  (absent de l'index, vérifié) : la mise à jour d'index est donc à
  faire dans tous les cas, pas « si elle cite ». Le commit sélectif
  proposé est correct (`__pycache__` est bien gitignoré, vérifié) ;
  préciser que l'archive `chmod a-w` éventuelle se committe en mode
  normal (git ne retient que le bit exécutable).

## 4. Ce qui est déjà bien fermé dans le plan

Fail-closed des prototypes réellement démontré (refus total, jamais de
queue partielle) ; hash attendu conditionnel avec écart à expliquer
plutôt qu'à ignorer ; archivage avant régénération avec re-mesure du
hash et arrêt si différent ; écriture atomique même dossier ;
idempotence et relecture sur disque à G6 ; avertissement explicite sur
les tests réels qui échoueront par conception ; pas de `git add -A` ;
références historiques aux anciens noms laissées intactes. La cause
racine (contenu 150/150, seuls les noms et la queue périmée bloquent)
est confirmée par toutes les mesures ci-dessus.

## 5. Non fait / non vérifié par cette QA

Renommage, archivage, régénération, rollback réels : non exécutés
(consigne). `build_matrix.py`/`queue_manager.py` non lancés (écriture).
Comportement sur système de fichiers insensible à la casse
(macOS/Windows) non testé — les 20 renommages y sont sans collision de
casse, mais `mv -n` et `cp -n` y ont des sémantiques à re-vérifier si
l'exécutant n'est pas sur cette VM Linux. Restauration depuis
l'archive `.cache` non testée (listing et hash seulement, comme
`sauvegarde-archive.md`). Les corrections P1/P2 sont des propositions
pour le coordinateur : ce fichier ne modifie pas le plan.
