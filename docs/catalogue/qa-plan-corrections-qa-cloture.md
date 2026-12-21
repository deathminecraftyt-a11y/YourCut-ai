# QA adversariale — plan de corrections QA clôture managers

- Date : 2026-12-21. Méthode : skill `critic-loop` (passe hostile :
  exactitude, cas limites, sécurité des gestes, reprise, rollback).
- Objet : `plan-corrections-qa-cloture.md`, relu contre
  `qa-plan-corrections-cloture.md` (2 P1 résiduelles, P2-R1..P2-R9) et
  `plan-corrections-cloture-managers.md` (plan corrigé, portes G0–G6).
- Zone exclusive : ce fichier uniquement. **Aucun renommage, aucune
  régénération, aucun archivage, aucun commit.** Vérifications en
  lecture seule et simulation mémoire (`PYTHONDONTWRITEBYTECODE=1
  python3 -B`) ; ni `queue_manager.py` ni `build_matrix.py` lancés ;
  les snippets écrivains du plan n'ont pas été exécutés contre les
  fichiers réels (syntaxe `ast.parse`/`bash -n`, prédicats simulés,
  gestes shell reproduits en `/tmp` seulement).
- Verdict : **le cœur des deux P1-R est fermé** (manifeste validé et
  ancré §2, re-hash complet G5 §4 — tous deux prouvés en simulation),
  **mais le plan n'est pas encore exécutable tel quel** : 3 failles
  P1 de seconde passe (édition de test exacte qui produit un rouge
  garanti, porte G4 dont le contrôle de hash reste humain et
  n'arrête pas le script, restauration/rollback post-G6 encore en
  prose sans geste sûr) et des P2 d'opérationnalisation. Aucune
  faille ne remet en cause les faits ni les hash : tous revérifiés.

## 1. Faits et snippets revérifiés (preuves, 2026-12-21)

| Affirmation du plan | Résultat QA |
|---|---|
| Hash queue `142778b5…`, slices `c3d3b1dc…`, matrice `822684af…` ; 150 entrées, 20 non paddés (liste §1) ; `queue.json` mode `0660` ; `managers/archive/` inexistant ; `.cache/` présent ; `INDEX.md` sans mention clôture | ✅ tous recalculés/mesurés identiques |
| Préambule §2 : manifeste valide accepté ; 19 paires, source `../../managers/queue.json`, clé en trop, `numero` booléen, `renommages` en dict, SHA journal périmé, placeholder non rempli | ✅ valide accepté, 7/7 mutations refusées (simulation mémoire, manifeste reconstruit depuis le disque) |
| G5 §4 : queue simulée 150/0/0, SHA `0185699b…`, hash des octets `json.dumps(indent=1)` = `queue_sha256()` ; validateur après simulation `ok=True` 150/1 320 ; avant `ok=False`, exactement 20 `nom_non_padde` | ✅ reproduit à l'identique |
| 4 blocs Python, 4 blocs bash du plan | ✅ syntaxe valide (`ast.parse`, `bash -n`) ; non exécutés (écrivains) |
| Tests réels relus : noms des 3 tests, `YOURCUT_CATALOGUE_REEL=1`, tolérance validateur, `glob("agent-*.json")`, `simuler_renommage`/`verifier_apres` couverts par les synthétiques | ✅ conforme §6, sauf le type de `plan.renommages` (P1-S1) |
| `test ! -e` sur symlink cassé : vrai ; `cp -n` dessus : exit 1, rien copié ; `cp -n` cible existante : exit 0 silencieux | ✅ reproduits en `/tmp` |
| Symlinks dans `docs/catalogue` + `yourcut/catalogue` : 0 aujourd'hui ; `INDEX.md` : instantané 54 documents alors que `docs/catalogue/*.md` en compte 126 | ✅ mesuré (voir P2-S4) |

## 2. Failles P1 de seconde passe — à corriger avant exécution

### P1-S1. L'édition « exacte » du test renommage produit un rouge garanti

§6 bloc 2 prescrit `plan.renommages == []`. Or `PlanRenommage.renommages`
est un `Tuple[Renommage, ...]` : reproduit en mémoire sur l'inventaire
canonique simulé, `plan.ok` vrai, 150 inchangés, et
`plan.renommages == []` vaut **False** (`() == []`), `== ()` vaut True.
Copiée telle quelle, l'édition fait échouer le bloc 3 après une clôture
parfaite — exactement le « rouge indiscernable d'un vrai échec » que
P2-R5 devait éliminer, déplacé du copié-collé de commandes vers
l'édition elle-même. Correction : `plan.renommages == ()` (ou
`len(...) == 0`), et relire les deux autres éditions au même niveau de
type : `rapport.erreurs == ()` est correct (tuple vérifié), l'édition
queue ne compare que des compteurs. Au passage, les docstrings/
commentaires des 3 tests (« écart connu = 20 noms non paddés »,
« refus nommé des 20 ») ne sont pas dans les éditions : après clôture
ils décriront l'état inverse de celui testé.

### P1-S2. G4 : le « contrôle avant mutation » n'arrête pas le script

§5 inverse l'ordre (hash avant `mkdir`, P2-R8), mais le contrôle reste
un `sha256sum` suivi d'un commentaire « si différent : ARRÊT ». Copié-
collé, le bloc enchaîne `mkdir -p`, `cp -n` et archive une queue
quelconque sous le nom `queue-<jour>-perimee-88-62-0-…` même si son
hash diffère de `142778b5…` ; le second `sha256sum` d'archive est
aussi purement humain. Même classe que P2-R6 (rollback sans garde),
sur la porte qui fabrique la matière du rollback : l'archive
mensongère n'est rattrapée qu'en G5 (assertion `QUEUE_PERIMEE`, avant
écriture — pas de perte) ou au rollback §7 (hash d'archive asserté,
mais alors la queue fautive est déjà préservée et `queue.json` absent
le temps de trouver une autre source). Correction : assertion
programmée des deux hash (`test "$(sha256sum … | cut -d' ' -f1)" = …`
sous `set -eu`), avant `mkdir` pour le premier. Même remarque pour le
`grep -c` « attendu : 150 » de la sauvegarde G0 héritée et le
`sha256sum "$echec"` du rollback §7 : affichés, jamais assertés.

### P1-S3. Restauration G0 et rollback post-G6 : le geste sûr n'est toujours pas écrit

P2-R1 et P2-R7 sont déclarés fermés (§9), mais leurs gestes restent en
prose, là où le plan écrit des snippets pour G5 et la queue :

- §6 bloc 2 (copies avant-g6) : aucun snippet — création « exclusive »
  du dossier, copie des 5 fichiers, hash consignés au journal sont
  décrits, pas codés. §7 étape 3 (restaurer tests/index) : « même geste
  atomique par fichier » sans snippet, sans mode préservé (le
  `mkstemp` en `0600` de P2-R4 reviendrait sur les tests et
  `INDEX.md`), sans re-hash codé des copies contre le journal.
- Le rapport de clôture copié au bloc 2 « s'il existe déjà » n'est
  jamais restauré : §7 le renomme `…-annule-…`, donc un rapport
  préexistant écrasé en G6 est perdu alors que sa copie existe.
  Incohérent avec le `test ! -e` de réservation §3, qui suppose qu'il
  n'existe pas : trancher (interdit préexistant, ou restauration).
- Ordre §7 après G6 : tests/index restaurés (état non paddé attendu)
  **avant** le renommage inverse (étape 4) ; un crash entre les deux
  laisse un hybride rouge sans marqueur de reprise — l'intention de
  rollback n'est journalisée qu'à la libération finale. Journaliser
  l'état cible avant l'étape 1, comme G1 journalise le manifeste.
- §8 extraction d'essai : aucune commande. Un `tar` extrait sans
  garde dans `.cache/…-restauration-essai-…/` fait confiance aux
  membres de l'archive (chemins `../`, absolus, symlinks/hardlinks
  suivis par les membres suivants) ; l'archive est auto-produite et
  l'arbre compte 0 symlink aujourd'hui, mais `docs/catalogue/*.md`
  n'est pas réservé (P2-S4) et le hash de l'archive G0 n'est consigné
  nulle part d'obligatoire avant l'extraction. La suppression du
  dossier d'essai (« supprimé ou conservé ») n'a pas non plus de geste
  sûr (récursif sur un arbre extrait = risque symlink). Correction :
  lister et valider les membres avant extraction (préfixe attendu,
  aucun `..`, aucun lien), extraction `--no-same-owner
  --no-same-permissions`, hash d'archive consigné au journal en G0,
  suppression bornée au dossier d'essai vérifié non-symlink.

## 3. Failles P2 — opérationnalisation

- **P2-S1. Le chemin du manifeste garde un défaut.** §2 affirme que
  les snippets « ne lisent plus jamais un chemin par défaut », mais le
  préambule contient toujours
  `CHEMIN_MANIFESTE = pathlib.Path(".cache/cloture-managers-manifeste.json")`
  et seul le SHA est asserté non-placeholder. Si le manifeste réel est
  suffixé (collision G1) et que l'exécutant ne remplit que le SHA, la
  reprise lit le mauvais fichier et s'arrête sur mismatch de SHA :
  sûr, mais bloqué, et le message accuse le manifeste au lieu du
  chemin. Placeholder aussi pour le chemin, ou assertion du motif
  `.cache/cloture-managers-*` et de l'existence en fichier régulier
  non-symlink (idem manifeste, queue, slices, matrice, archive G4 :
  aucun contrôle de type, `read_bytes` suit les symlinks ; le
  renommage inverse §7 conclut sur `hashes == hashes_avant` qu'un
  symlink au bon contenu passerait, là où G5 exige régulier
  non-symlink).
- **P2-S2. `fchmod` après `fsync`, métadonnées perdues.** §4 et §7
  font `fsync` puis `fchmod` : le mode n'est pas garanti durable
  après crash (inverser). `os.replace` remplace aussi propriétaire,
  ACL et xattrs par ceux du temporaire — seul le mode est préservé,
  non dit. La restauration §7 fige `0o660` au lieu du mode mesuré.
  `mode_avant` est relu avant la longue validation G5, pas juste
  avant écriture (gel supposé).
- **P2-S3. Bloc 3 contradictoire et validateur « avant » sans
  snippet.** §6 présente le bloc 3 comme « après bloc 2 uniquement »
  puis le réénonce pour le pré-renommage G1 : le commentaire copié en
  G1 dit l'inverse de ce qu'on fait. Le validateur « avant »
  (`ok=False`, 20 erreurs) reste une prose (« snippet §5 du plan,
  assertion inversée ») sans code : même classe que P2-R5, en plus
  petit. Les assertions finales G2 et le décodage gardé G3 sont aussi
  en prose, pas en snippet — §9 « ne décrit que les snippets » est
  donc encore une sur-affirmation (P2-R9 non entièrement fermé).
- **P2-S4. Réservation consultative, plans non gelés, index déjà
  périmé.** La réservation §3 est une entrée dans `docs/progress.md`
  partagé : pas de prise atomique (deux exécutants peuvent réserver
  en parallèle), pas d'expiration ni de reprise d'une réservation
  orpheline après crash, et les fichiers du plan/QA eux-mêmes ainsi
  que `docs/catalogue/*.md` ne sont pas réservés — les constantes et
  instructions peuvent bouger pendant l'exécution sans qu'aucun hash
  ne les ancre. `INDEX.md` à mettre à jour en G6 est un instantané
  compté (54 documents, lignes par fichier) alors que le dossier en
  compte 126 : le contenu exact de la mise à jour (quelles entrées —
  plan/QA de corrections inclus ? —, recompte des totaux) n'est pas
  spécifié, et il périmera dès qu'un autre agent écrira un `.md`.
  Même flou pour le rapport de clôture : chemin nommé et `test ! -e`
  en G0, mais écriture non exclusive en G6 (course entre G0 et G6) et
  contenu renvoyé au plan précédent sans porte de complétude.
- **P2-S5. Détails de reprise.** Temporaire orphelin §4 : suppression
  après identification sans re-vérification du nom/hash au moment du
  geste (TOCTOU borné par le gel, non dit). Rollback §7 : si
  `queue.json` est déjà absent (crash après préservation), le bloc
  `mv` échoue sous `set -e` sans branche de reprise décrite ; si
  c'est un dossier, `mv` réussit puis `sha256sum` échoue après
  mutation. §5 : `jour` et `horodatage` sont deux appels `date`
  (minuit franchi entre les deux = nom incohérent), et `test ! -e`
  laisse passer un symlink cassé (reproduit §1 : `cp -n` échoue
  ensuite, arrêt sûr mais diagnostic trompeur). §2 : constantes
  légitimement changées = « mise à jour des trois plans » — lesquels,
  et le manifeste/journal déjà ancrés doivent repartir de G0, pas
  seulement les constantes être éditées.

## 4. Ce qui est bien fermé

P1-R1 dans son cœur : schéma strict, forme canonique exacte des 20
paires, ancres externes (20 numéros, 3 hash constants), SHA du
manifeste au journal dès G1, placeholder qui arrête — 7 mutations
refusées en simulation. P1-R2 : G5 re-hashe les 150 rapports, slices,
matrice et exige le validateur avant écriture ; hash des octets
écrits asserté ; repli `queue_manager.py` retiré. P2-R2/R3 :
libération à toute sortie, zones exhaustives nommées, rapport daté,
`mkdir -p .cache`, Europe/Brussels. P2-R4 : mode préservé (sous
réserve P2-S2), fsync post-`replace` classé « après G5 », orphelin
identifié avant suppression. P2-R5 : 3 blocs séparés par STOP, `-B`
partout (sous réserve P1-S1/P2-S3). P2-R6 : rollback `set -eu`,
restauration atomique de la queue, snippet inverse reprenable
(same-inode inclus). P2-R8 : décodage nommé, date dynamique.
Checklist §10 fidèle aux portes, sauf idempotence G6 héritée en prose
du plan précédent.

## 5. Non fait / non vérifié par cette QA

Renommage, archivage, régénération, rollback, restauration réels :
non exécutés (consigne). Snippets écrivains (§4, §7) non lancés
contre les fichiers réels ; seuls syntaxe, prédicats, mutations du
manifeste et gestes `cp -n`/`test` en `/tmp` ont été vérifiés.
Extraction tar d'essai non exécutée. Comportement sur FS insensible
à la casse / sans hardlinks non testé (inchangé). Les corrections
P1-S/P2-S sont des propositions pour le coordinateur : ce fichier ne
modifie ni le plan de corrections QA, ni le plan de corrections, ni
le plan initial.
