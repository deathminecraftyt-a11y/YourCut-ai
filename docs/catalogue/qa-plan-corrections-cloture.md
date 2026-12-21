# QA adversariale — plan de corrections clôture managers

- Date : 2026-12-21. Méthode : skill `critic-loop` (passe hostile :
  exactitude, cas limites, sécurité des gestes, reprise, rollback).
- Objet : `plan-corrections-cloture-managers.md`, relu contre
  `qa-plan-cloture-managers.md` (3 P1, 9 P2) et
  `plan-cloture-managers.md` (plan initial).
- Zone exclusive : ce fichier uniquement. **Aucun renommage, aucune
  régénération, aucun archivage, aucun commit.** Vérifications en
  lecture seule et simulation mémoire (`PYTHONDONTWRITEBYTECODE=1
  python3 -B`) ; ni `queue_manager.py` ni `build_matrix.py` lancés ;
  les snippets écrivains du plan n'ont pas été exécutés contre les
  fichiers réels (syntaxe compilée par `ast.parse`, prédicats simulés).
- Verdict : **les 12 failles de la QA initiale sont traitées et la
  correspondance §10 est complète, mais le plan n'est pas encore
  exécutable tel quel** — 2 failles résiduelles P1 (manifeste cru sur
  parole à la reprise ; promesse de re-hash à chaque porte non tenue
  en G5) et des P2 d'opérationnalisation (rollback incomplet après
  G6, chemins non réservables, séquence de tests ambiguë). Aucune
  faille ne remet en cause les faits ni les hash : tous revérifiés.

## 1. Faits et snippets revérifiés (preuves, 2026-12-21)

| Affirmation du plan de corrections | Résultat QA |
|---|---|
| État inchangé : queue `142778b5…` (88/62/0), slices `c3d3b1dc…`, `queue_manager.py` `4418bcd6…`, matrice `822684af…` | ✅ 4/4 hash recalculés identiques |
| Plan 20/130/0 `ok=True`, `agents/` 150 entrées fichiers réguliers non-symlinks | ✅ reproduit en mémoire (`iterdir()`) |
| `hashes_avant`/`hashes_apres_simules` triés par nom, `r.resume()` = `{source, cible, numero, sha256}` | ✅ API réelle conforme ; manifeste §3 sérialisable tel quel |
| Validateur avant `ok=False` 20 `nom_non_padde` 150/1 320, après simulation `ok=True` 0 erreur ; champs `nb_fichiers`/`nb_lignes` | ✅ reproduit |
| Queue simulée 150/0/0, SHA `0185699b…`, `exiger_valide()`/`queue_sha256()`/`resume()` | ✅ reproduit à l'identique |
| 4 blocs Python des §3–§7 | ✅ syntaxe valide (`ast.parse`) ; non exécutés (écrivains) |
| `cp -n` cible existante : exit 0 sans copie ; `mv -n` : exit 1, source intacte ; `os.link` collision : `FileExistsError`, même inode | ✅ reproduits en `/tmp` (noter : GNU `cp` avertit « behavior of -n is non-portable » sur stderr, non mentionné) |
| Archive G0 : `tar` docs+catalogue, exclusions `__pycache__`, `grep -c agents/agent-` = 150 | ✅ simulé en flux sans écrire : 1 112 entrées, 150 rapports, 0 `__pycache__` |
| `INDEX.md` ne cite ni plan, ni QA, ni corrections, ni rapport | ✅ grep négatif confirmé |
| `docs/progress.md` existe (journal), `lsof` disponible, `managers/archive/` inexistant, `.cache/` gitignoré | ✅ vérifié ; `progress.md` est un journal de checkpoints, sans section de réservation de zones préexistante |

## 2. Failles P1 résiduelles — à corriger avant exécution

### P1-R1. Le manifeste est cru sur parole à la reprise (G2/G3/G5)

Le manifeste est la pièce maîtresse de la reprise sans session (§3–§4),
mais aucun snippet ne le valide avant de s'y fier :

- §4 ne vérifie ni `len(renommages) == 20`, ni l'unicité des
  sources/cibles, ni le format canonique (`agent-N.json` →
  `agent-NNN.json`, même numéro), ni l'absence de traversée de chemin.
  `cat / "agents" / r["source"]` avec `source = "../../managers/queue.json"`
  et le bon hash ferait `link` + `unlink` hors de `agents/`. Un
  manifeste tronqué à 19 paires passerait G2, dont le `print` affirme
  « 20 paires » en dur, sans assertion finale (ni 150 entrées, ni
  130 inchangés intacts).
- §5 compare le disque à `hashes_apres_attendus` du manifeste : si le
  manifeste a été altéré de façon cohérente, l'égalité prouve
  l'altération, pas l'état d'origine. Aucun ancrage externe n'est
  re-vérifié (tableau de `renommage-rapports.md`, `hashes_avant`
  recalculé sur les sources restantes).
- Le SHA du manifeste n'est consigné que dans le rapport de clôture
  final (§8.5) : pendant la reprise, il n'existe aucune référence de
  confiance à comparer. Et `.cache/` n'est pas dans les zones
  réservées en G0.

Correction minimale : valider le manifeste en tête de G2/G3/G5
(20 paires uniques, regex source/cible, numéro cohérent, noms sans
`/` ni `..`, cibles ∩ sources = ∅, `hashes_avant`/`apres` 150 entrées
cohérentes avec les paires), consigner son SHA dans l'entrée G0 de
`docs/progress.md` dès G1, réserver `.cache/cloture-managers-*`.

### P1-R2. « Re-hash à chaque porte » promis (§2, §10) mais non tenu en G5

§2 annonce la vraie garde : re-hash à chaque porte, tout écart arrête.
En réalité G2 ne re-hashe que les 20 sources, G4 que la queue, et le
snippet G5 (§7) ne compare ni le dict de hash des 150 rapports au
manifeste, ni le hash de `slices-150.json`, ni celui de la matrice,
ni le verdict du validateur avant `os.replace`. Fenêtre résiduelle
de même classe que P1-1, en plus étroite : reproduit en mémoire, un
contenu de rapport modifié entre G3 et G5 à ids inchangés donne
`ok=True`, 150/0/0 et **le même hash de queue** `0185699b…` — G5
écrit, seul G6 rattrape, après écriture. Correction : dans le snippet
G5, avant écriture, exiger `hashes_reels == hashes_apres_attendus`,
hash slices et matrice = manifeste, et validateur `ok=True` (ou
assumer par écrit que le gel seul couvre cette fenêtre, et retirer la
promesse §2/§10).

## 3. Failles P2 — opérationnalisation

- **P2-R1. Rollback complet incomplet après G6.** §9 inverse les 20
  et restaure la queue, mais ne dit rien des tests réels déjà mis à
  jour (§8.3), de `INDEX.md` (§8.4) ni du rapport de clôture : après
  rollback « complet », les tests réels attendent l'état canonique
  contre un catalogue restauré non paddé (rouge), et l'index annonce
  une clôture défaite. L'état cible n'est donc exact que si l'échec
  survient avant §8.3. Ajouter la restauration des tests/index (ou
  leur versionnement dans la sauvegarde G0) au rollback post-G6.
- **P2-R2. Aucune libération de zones, abandon « sans geste » faux.**
  §9 « avant G2 : rien n'a été touché » ignore l'entrée de réservation
  dans `docs/progress.md`, l'archive `.cache`, le manifeste `.cache`
  et l'éventuel `mkdir archive`. Ni succès, ni rollback, ni abandon ne
  prévoient de clore la réservation dans le journal : les zones
  restent réservées pour les agents suivants.
- **P2-R3. Chemins non réservables ou incohérents.** Le rapport de
  clôture est réservé en G0 sans chemin nommé (le plan initial
  suggérait `managers/cloture-2026-12-21.md`, non repris) ; `docs/progress.md`,
  `.cache/`, `MATRICE-1320.md`, `queue_manager.py`/`build_matrix.py`
  ne sont pas réservés alors que G6 dépend du hash matrice et que
  l'interdiction `build_matrix.py` ne lie que l'exécutant. Si le
  manifeste G1 est suffixé par horodatage (collision), les snippets
  §4/§5/§7 lisent toujours le chemin non suffixé : reprise sur le
  mauvais manifeste. `.cache/` est supposé exister en G0/G1 (pas de
  `mkdir -p`), alors qu'il peut être nettoyé entre sessions.
- **P2-R4. G5 : mode, hash écrit, ambiguïtés.** `tempfile.mkstemp`
  crée en `0600` : après `os.replace`, `queue.json` passe de `0660`
  (mesuré) à `0600`, perte du groupe en écriture, non mentionnée.
  Le hash asserté est celui de `resultat.queue_sha256()`, pas celui
  des octets `texte` effectivement écrits ni du fichier relu (G6 le
  rattrape). Un échec de `fsync` dossier **après** `os.replace` lève
  alors que la queue est déjà en place : le snippet ne dit pas que
  cet échec-là est un « après G5 » (§9), pas un G5 non fait. Un crash
  laisse un `queue.json.*.tmp` orphelin dans `managers/` sans
  procédure d'identification/nettoyage. La voie de repli
  `queue_manager.py` exige une pré-vérification « par un autre moyen »
  non nommé (si le prototype est indisponible, lequel ?) et reste non
  atomique, sans encoding explicite ni fsync.
- **P2-R5. Séquence de tests §8.3 ambiguë et mise à jour non
  spécifiée.** Le texte ordonne synthétiques → mise à jour → réels,
  mais le bloc de commandes enchaîne les deux `unittest` sans marquer
  où s'insère la mise à jour : copié-collé tel quel, les réels
  tournent avant mise à jour (rouge attendu, indiscernable d'un vrai
  échec). Les éditions exactes des 3 tests réels ne sont pas données
  (renommage : `inchanges` 130→150 et liste des 20 ; queue : refus
  20→150/0/0 direct ; validateur : tolérance **et** `glob("agent-*.json")`
  aveugle aux parasites, non aligné sur `iterdir()`). Les commandes
  n'ont ni `-B` ni `PYTHONDONTWRITEBYTECODE` : elles écrivent des
  `__pycache__` dans les zones prototypes réservées. Même remarque
  §3 : la commande des tests réels pré-renommage n'est pas réénoncée
  (le plan initial n'en cite que 2 prototypes) et le validateur
  « avant » (`ok=False`, 20 erreurs) n'a pas de snippet, seulement un
  attendu à adapter depuis §5.
- **P2-R6. Rollback shell sans garde d'enchaînement.** §9 enchaîne
  `mv -n`, `test`, `cp -n`, `sha256sum` sans `set -e` ni `&&` : si
  `mv` échoue, `cp -n` sur cible encore présente sort en exit 0
  silencieux et seul le hash final, lu par un humain, révèle que rien
  n'a été restauré. La restauration `cp` n'est ni atomique ni fsync :
  un crash pendant la copie laisse une `queue.json` tronquée que
  `cp -n` refusera ensuite d'écraser, sans étape de reprise décrite.
  Le renommage inverse (§9) n'a pas de snippet, contrairement à
  l'aller (§4).
- **P2-R7. Sauvegarde G0 sans procédure de restauration.** L'archive
  complète est obligatoire et son listing est prouvé (§1), mais
  aucune extraction gardée n'est décrite (quels chemins, refus
  d'écrasement, re-hash après extraction) — même classe de faille que
  le validateur sans commande de la QA initiale. Prise en G0, elle ne
  contient ni le manifeste G1 ni l'entrée journal : une restauration
  totale effacerait la trace de la clôture en cours. §12 reconnaît la
  restauration non testée, mais la porte G0 la présente comme la
  protection de référence.
- **P2-R8. Détails G3/G4.** §5 `read_text(encoding="utf-8")` lève
  `UnicodeDecodeError` sur un rapport non-UTF-8 au lieu de produire un
  rapport d'erreurs (arrêt correct, diagnostic pauvre). §6 fait
  `mkdir -p archive` avant le contrôle de hash : mutation même en cas
  d'arrêt G4. Le nom d'archive fige `2026-12-21` en plus de
  l'horodatage complet (faux si l'exécution glisse d'un jour) et
  choisit Europe/Paris là où l'utilisateur est en Europe/Brussels
  (même décalage, étiquette incohérente avec les routines).
- **P2-R9. Sur-affirmations §10.** « Zones complètes réservées »
  (P2-R3) et « re-hash à chaque porte » (P1-R2) décrivent l'intention,
  pas les snippets. Le reste de la correspondance est exact : P1-1,
  P1-2, P1-3, P2-1 à P2-5, P2-7 à P2-9 sont fermés par les §4–§9 tels
  qu'écrits, sous réserve des points ci-dessus.

## 4. Ce qui est bien fermé

Porte G5 avant écriture (compteurs + hash, le cœur de P1-1) ;
suppression de `build_matrix.py --check` remplacée par validateur
mémoire + hash matrice inchangé (P1-2) ; rollback préserver →
restaurer → hasher avec état cible par défaut nommé (P1-3) ;
renommage `link`+`unlink` idempotent reprenable depuis le manifeste,
re-hash par paire (P2-1) ; archive horodatée avec test d'existence et
hash après copie (P2-2) ; snippet validateur avec assertion directe
`rapport.ok` (P2-3) ; inventaire `iterdir()` total partout (P2-4) ;
manifeste persisté en création exclusive, trié par nom (P2-5) ;
sauvegarde complète obligatoire et journal nommé (P2-6, sous réserve
P2-R2/R3/R7) ; fenêtre rouge bornée et assumée (P2-7) ; encoding,
temporaire exclusif, fsync fichier + dossier, `finally` (P2-8) ;
index obligatoire et note mode git (P2-9). La checklist §11 remplace
correctement celle du plan initial, porte par porte.

## 5. Non fait / non vérifié par cette QA

Renommage, archivage, régénération, rollback réels : non exécutés
(consigne). Snippets écrivains §3–§7 non lancés contre les fichiers
réels ; seuls syntaxe, API et prédicats ont été vérifiés, et les
gestes `link`/`cp -n`/`mv -n` en `/tmp`. Restauration depuis
l'archive G0 non testée (listing en flux seulement). Comportement sur
FS insensible à la casse / sans hardlinks non testé (déjà signalé
§12 du plan). Les corrections P1-R/P2-R sont des propositions pour le
coordinateur : ce fichier ne modifie ni le plan de corrections ni le
plan initial.
