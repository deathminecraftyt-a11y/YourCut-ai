# Prototype `media_relink_sim` — contrat reliaison médias manquants par hash

Date : 2026-12-21. Zone exclusive : `yourcut/catalogue/media_relink_sim/`
(`sim.py`, `test_media_relink_sim.py`, `__init__.py`, `__main__.py`)
+ ce document. **Prototype logique pure, fixtures mémoire seulement :
aucun fichier lu/écrit, aucun code existant modifié, aucun branchement
MCP, aucun commit/push.**

Contexte catalogue 1320 (matrice lue en lecture seule) : id 75
« Relier des médias manquants » `codee_non_prouvee`
(`yourcut.media_relink`, stockage referenced non implémenté), id 110
médias hors ligne (reliaison confinée par `asset_id`, jamais chemin
libre, approbation renforcée), id 1205 relocalisation par empreinte
exacte, ambiguïté refusée. Ce prototype simule le contrat à brancher ;
**il ne re-promouvoit aucun de ces ids**.

## Contrat simulé

L'IA ne fournit **jamais de chemin libre** : uniquement un objet fermé

```json
{"asset_id": "asset_clip_un", "sha256": "<64 hex minuscules>",
 "candidat_id": "cand_zone_deux"}
```

`candidat_id` est optionnel et opaque (`cand_…`) : il ne sert qu'à
trancher une ambiguïté entre candidats renvoyés par une proposition.
Tout champ de chemin (`path`, `chemin`, `url`, `filename`,
`ancien_chemin`, `nouveau_chemin`, `dossier`, …) →
`chemin_libre_interdit` ; champ inconnu → `champ_inconnu` ; champ
requis absent → `champ_manquant`. `asset_id`/`candidat_id` ressemblant
à un chemin (`/`, `\`, `..`, `~`, lecteur `C:`) →
`chemin_libre_interdit` ; formats stables en `fullmatch` (un `\n`
final est refusé) ; `candidat_id: null` explicite refusé. `sha256`
canonique : 64 hex minuscules, sinon `hash_invalide`.

Côté hôte (simulé, jamais exposé à l'IA) : les assets du projet sont
enregistrés avec leur empreinte attendue et leur état initial
(`manquant` ou `en_ligne`) ; les candidats trouvés dans une zone
approuvée sont déposés sous `candidat_id` opaque avec contenu fixture,
nom interne et drapeaux de confinement. L'empreinte réelle de chaque
candidat est calculée **une fois au dépôt** (index par hash : une
reliaison ne re-hache pas tout le dépôt). Aucun rapport, état ou
journal ne contient de chemin ni de nom interne (testé par
sérialisation JSON).

### Décision de reliaison (fail-closed, dans cet ordre)

1. Demande fermée validée (ci-dessus).
2. `asset_id` absent du projet → `asset_inconnu` ; hash demandé ≠
   empreinte enregistrée → `hash_incoherent` (jamais de reliaison
   « au plus proche » vers un autre contenu).
3. Asset `en_ligne` → `asset_deja_en_ligne`. Asset déjà `relie` :
   même candidat (ou aucun précisé) → `deduplique/deja_relie`,
   idempotent, aucune entrée de journal ajoutée ; autre candidat →
   `deja_relie_autre_candidat` (undo d'abord).
4. Candidats dont l'empreinte réelle égale l'empreinte attendue,
   partagés entre confinés valides et rejetés. Rejet de confinement :
   lien symbolique → `lien_symbolique_interdit` ; résolution hors
   racine approuvée → `hors_racine_confinee` ; nom interne non
   confiné (traversée, absolu, lecteur, NUL/contrôle, > 255,
   espace/point final, noms réservés Windows) → `traversee_chemin` ;
   taille zéro → `media_vide` ; taille > plafond (défaut 512 Mio,
   injectable, plafond exact accepté) → `taille_excessive` ; taille
   déclarée ≠ réelle → `taille_incoherente`. Un candidat non-octets
   n'a pas d'empreinte calculable : il ne correspond à aucun asset
   et n'est signalé que s'il est explicitement choisi
   (`entree_invalide`), jamais en bruit de fond.
5. Sans `candidat_id` : aucun candidat valide et aucun rejeté →
   rapport honnête `toujours_manquant` (rien fabriqué, journal
   inchangé) ; seuls des candidats rejetés correspondent → refus
   explicite avec leur code et leurs `candidat_id` (jamais d'usage
   silencieux d'un symlink) ; **plusieurs candidats valides de même
   empreinte → `ambigu/ambiguite_refusee`, sans mutation**, liste
   triée des `candidat_id` opaques ; exactement un → reliaison.
   Un candidat rejeté n'empêche pas un candidat valide unique, mais
   produit un avertissement `candidat_rejete:<id>:<code>` consigné
   dans le résultat.
6. Avec `candidat_id` explicite : absent du dépôt →
   `candidat_inconnu` ; empreinte différente →
   `candidat_hash_incoherent` ; rejeté de confinement → son code de
   rejet, même si un autre candidat valide existe ; valide →
   reliaison (résout l'ambiguïté).
7. Un même candidat peut relier plusieurs assets de même empreinte
   (contenu référencé en double) : il n'est pas consommé, chaque
   reliaison est journalisée séparément.

`proposer(demande)` est le dry-run du même contrat : même décision,
statut `proposition/proposition_unique` si reliaison possible,
**aucune mutation, aucune entrée de journal**.
`rapport_manquants()` liste les assets `manquant` (`asset_id` + hash
seulement, ordre stable). `etat(asset_id)` distingue `manquant`,
`en_ligne`, `relie` (avec `candidat_id` et `seq_reliaison`),
`asset_inconnu`, `asset_id_invalide`, sans rien inventer.

### Journal et undo

Journal **append-only**, entrées gelées, séquence logique `seq`
(strictement croissante, aucun horodatage fabriqué) :
`{seq, type: reliaison|annulation, asset_id, sha256, candidat_id,
etat_avant, etat_apres, seq_annulee}`. Aucun chemin, aucun nom interne.

`annuler({asset_id, seq})` (objet fermé, mêmes refus de chemin) ne
vise qu'une reliaison précise : `seq` non entière positive/booléenne
→ `seq_invalide` ; inconnue → `seq_inconnue` ; entrée d'annulation →
`undo_non_reliaison` ; autre asset → `undo_asset_incoherent` ; déjà
annulée → `deja_annulee` ; état courant ne correspondant plus à
cette reliaison → `undo_etat_incoherent`. Undo réussi : l'asset
redevient `manquant`, une entrée `annulation` est **ajoutée**
(l'historique n'est jamais effacé), une re-reliaison redevient
possible avec un nouveau `seq`. Le retrait hôte d'un candidat
(`retirer_candidat`) ne réécrit pas en silence un état `relie` et
n'empêche pas l'undo ; après undo, sans candidat, la reliaison
rapporte honnêtement `toujours_manquant`.

## Preuves exécutées (2026-12-21)

```
$ PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=. python3 -m yourcut.catalogue.media_relink_sim
proposition: proposition/proposition_unique candidat=cand_zone_un journal=0
reliaison: relie/relie candidat=cand_zone_un seq=1
dedup: deduplique/deja_relie
toujours manquant: toujours_manquant/toujours_manquant
chemin libre: refuse/chemin_libre_interdit
undo: annule/annule seq=2 etat=manquant
ambiguite: ambigu/ambiguite_refusee candidats=['cand_zone_deux', 'cand_zone_un']
selection explicite: relie/relie candidat=cand_zone_deux seq=3
journal: 1:reliaison:asset_clip_demo->cand_zone_un, 2:annulation:asset_clip_demo->cand_zone_un, 3:reliaison:asset_clip_demo->cand_zone_deux
aucun fichier lu/ecrit, aucun chemin/nom interne expose
demo_exit=0

$ PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=. python3 -m unittest \
    yourcut.catalogue.media_relink_sim.test_media_relink_sim
.............................
Ran 29 tests in 0.003s
OK
```

Les 29 tests couvrent : reliaison unique + journal + état ;
proposition sans mutation ni journal ; idempotence `deja_relie` ;
autre candidat après reliaison refusé ; `toujours_manquant` honnête
et rapport des manquants trié ; candidat partagé par deux assets de
même hash ; ambiguïté refusée sans mutation (liste triée) et
sélection explicite qui la résout ; candidat choisi inconnu / hash
incohérent / rejeté malgré un valide ; confinement candidats
(symlink seul refusé explicitement, hors racine, traversée dont noms
réservés Windows, candidat rejeté + valide avec avertissement,
taille excessive/plafond exact/incohérente/vide, contenu non-octets
sans bruit de fond) ; demande fermée (champs de chemin,
`asset_id`/`candidat_id` chemin, champ inconnu/manquant, non-objet,
ids et hash non canoniques dont `\n` final et `candidat_id: null`,
asset inconnu, hash incohérent, asset en ligne) ; journal/undo
(restauration `manquant`, historique conservé, re-reliaison, refus
`seq_invalide/inconnue`, double undo, undo d'annulation, asset
incohérent, ancienne reliaison après nouvelle, undo après retrait du
candidat) ; erreurs hôte (doublons, hash/état invalides, plafond de
candidats, bornes invalides) ; aucun chemin/nom interne exposé
(sérialisation JSON) ; pureté (aucun accès système dans le source du
prototype, vérifié par test).

Passe critique (`critic-loop`) : deux corrections avant livraison —
un candidat non-octets polluait les refus d'assets sans rapport
(désormais signalé seulement s'il est explicitement choisi) ; le
re-hash de tout le dépôt à chaque reliaison remplacé par un index
d'empreintes calculées au dépôt. Durcissement ajouté à la même
passe : `candidat_id: null` explicite refusé.

## Non-vérifiés / limites assumées

- **Aucun disque réel** : balayage de zone approuvée, résolution de
  chemins, détection symlink, lecture/hash de fichiers réels,
  persistance du registre et du journal sont simulés par des fixtures
  et drapeaux hôte. Rien ne prouve le comportement sur disque
  (Windows/macOS/Linux), les races TOCTOU entre balayage et
  reliaison, ni un média réellement déplacé (preuve exigée par les
  ids 75/1205 au branchement).
- **Approbation non simulée** : l'id 110 exige une approbation
  renforcée avant reliaison ; ce prototype ne modélise ni plan
  approuvé ni carte d'approbation. De même, la sélection explicite
  d'un `candidat_id` par l'IA suppose au branchement des ids opaques
  **non prédictibles, liés au projet/session** (sinon énumération
  possible) et une autorisation de choisir entre copies de même
  contenu situées à des endroits différents (droits/emplacement non
  distingués par le hash).
- **Contenu identique ≠ même média au sens produit** : l'empreinte
  exacte garantit les mêmes octets (collision SHA-256 supposée
  négligeable, non traitée), pas la provenance, la licence ni les
  métadonnées externes ; aucun probe média n'est rejoué après
  reliaison (inutile si les octets sont identiques, à confirmer au
  branchement si le stockage referenced ajoute des métadonnées).
- **Concurrence non traitée** : registre mémoire mono-thread, aucune
  transaction ni verrouillage simulés ; le journal logique n'a pas
  d'horodatage réel (à brancher sur l'horloge hôte, jamais inventé
  par l'IA).
- Bornes par défaut (512 Mio, 10 000 candidats) : choix de contrat
  du prototype, à valider produit avant branchement.
- Aucun branchement : `yourcut.media_relink` reste non branché, les
  ids 75/110/1205 restent dans leur statut actuel ; re-promotion
  seulement après stockage referenced + outil approuvé + test e2e
  média déplacé réel, MCP en dernière étape.
