# Prototype `media_dedupe_sim` — contrat détection doublons médias IA

Date : 2026-12-21. Zone exclusive : `yourcut/catalogue/media_dedupe_sim/`
(`sim.py`, `test_media_dedupe_sim.py`, `__init__.py`, `__main__.py`)
+ ce document. **Prototype logique pure, fixtures mémoire seulement :
aucun fichier lu/écrit par le prototype, aucun code existant modifié,
aucun branchement MCP, aucun commit/push.**

Contexte catalogue 1320 (matrice lue en lecture seule) : id 86
« Détection des fichiers dupliqués » `codee_non_prouvee`
(`yourcut.asset_duplicates`, dédup même projet+sha256+kind à l'import,
aucun outil IA listant les doublons), id 1200 « Détection des médias
identiques » `codee_non_prouvee` (`yourcut.media_duplicates_list`,
rapport inter-projets/volumes + empreinte perceptuelle optionnelle,
action fusion approuvée). Ce prototype simule le contrat de
**détection lecture seule** à brancher ; **il ne re-promouvoit aucun
de ces ids** et ne simule ni fusion ni suppression.

## Principe : hash déclarés, jamais vérifiés ici

L'hôte (simulé) enregistre chaque média sous `asset_id` opaque avec
`kind` fermé (`video`/`audio`/`image`), SHA-256 **déclaré** (64 hex
minuscules), taille déclarée > 0, état `actif`/`revoque` et,
optionnellement, empreinte perceptuelle **déclarée** : algorithme fermé
(`phash64`/`dhash64`/`ahash64`) + 16 hex minuscules (64 bits), les deux
ensemble ou aucun. Le prototype ne lit aucun fichier et ne calcule
aucune empreinte : il groupe des déclarations. Chaque groupe porte donc
`confiance: exact_declare_non_verifie` ou
`perceptuel_declare_non_verifie` — jamais « vérifié ».

Ré-enregistrement à l'identique : idempotent (`False`). Même
`asset_id` avec une déclaration différente, registre plein, déclaration
invalide (hash majuscule/court, taille 0 ou booléenne, algo inconnu,
phash sans algo, état inconnu…) : `ValueError` côté hôte, jamais
d'écrasement silencieux.

## Demande IA fermée, lecture seule

```json
{"mode": "exact_et_perceptuel", "seuil_hamming": 4,
 "kind": "video", "limite_groupes": 100, "limite_par_groupe": 50}
```

`mode` ∈ {`exact`, `perceptuel`, `exact_et_perceptuel`} requis ;
`seuil_hamming` requis dès qu'un mode perceptuel est demandé, interdit
en mode `exact` pur (`champ_superflu`) ; `kind` et limites optionnels.
L'IA ne fournit ni chemin, ni liste de médias, ni hash : ce sont des
données hôte. Refus fail-closed, dans cet ordre, sans aucun groupe
partiel : non-objet/clé non-texte → `entree_invalide` ; champ de
suppression/fusion (`supprimer`, `delete`, `fusionner`, `merge`,
`garder`, `suppression_automatique`, … — même à `false`) →
`suppression_interdite` ; champ de chemin → `chemin_libre_interdit` ;
donnée hôte (`sha256`, `phash`, `medias`, `asset_id`, …) →
`donnees_hote_interdites` ; champ inconnu → `champ_inconnu` (jamais
renvoyé en écho) ; `mode`/`seuil_hamming` absent → `champ_manquant` ;
mode/kind hors ensembles fermés (null explicite compris) →
`mode_invalide`/`kind_invalide` ; seuil non entier strict (booléen,
flottant, texte refusés) ou négatif → `seuil_invalide`, seuil > 16 →
`seuil_excessif` ; limite < 1 ou non entière → `limite_invalide`,
au-delà des plafonds (1 000 groupes, 200 membres/groupe) →
`limite_excessive`.

## Groupement

- **Exact** : même `kind` + même SHA-256 déclaré, ≥ 2 membres actifs.
  Incohérences déclarées = anomalie + groupe exclu, jamais un doublon
  « probable » présenté comme exact : même hash partagé entre kinds
  différents → `hash_partage_kinds_differents:<12 hex>` (signalée même
  sans groupe, sur l'ensemble examiné après filtre `kind`) ; tailles
  déclarées différentes pour un même hash →
  `taille_incoherente_meme_hash:<kind>:<12 hex>`.
- **Perceptuel** : même `kind` + même algorithme uniquement (jamais de
  comparaison inter-algorithmes ni inter-kinds), distance de Hamming
  ≤ seuil déclaré. Groupement **liaison complète déterministe** (graine
  = plus petit `asset_id` restant, un candidat ne rejoint que s'il est
  à distance ≤ seuil de **tous** les membres) : pas d'enchaînement
  A~B~C où A et C sont loin — `distance_max` du groupe est toujours
  ≤ seuil. Un groupe perceptuel n'est jamais présenté comme exact,
  même à distance 0 (`sha256: null`). Médias sans phash exclus et
  comptés (`medias_sans_phash`, avertissement `aucun_phash_declare`
  si aucun) ; population perceptuelle > borne (défaut 2 000) → refus
  entier `trop_de_medias_perceptuel`, aucun échantillonnage silencieux
  (restreindre par `kind` ou mode exact seul).
- **Combiné** : un ensemble déjà rapporté en exact n'est pas re-rapporté
  en perceptuel (déduplication sur ensembles complets, avant
  troncature d'affichage) ; un sur-ensemble perceptuel est conservé
  avec avertissement `groupe_perceptuel_inclut_doublons_exacts`.
- **Bornes d'affichage** : groupes triés taille réelle décroissante,
  puis exact avant perceptuel, `kind`, premier membre ; `limite_groupes`
  (défaut 100) et `limite_par_groupe` (défaut 50) plafonnent la sortie,
  troncature toujours signalée (`tronque_groupes`, `tronque` par groupe,
  `groupes_total` et `taille_reelle` conservés). Registre borné
  (défaut 10 000 médias, plafonds durs dans `BornesDedupe`).
- Médias `revoque` exclus et comptés (`medias_exclus_revoques`) ;
  registre vide ou aucun doublon = rapport honnête
  `rapport_lecture_seule` avec groupes vides, rien de fabriqué.
  Analyse sans mutation, répétable à l'identique.

## Aucune suppression automatique

Chaque groupe et chaque rapport portent `suppression_automatique:
false` ; chaque groupe porte `action: aucune_lecture_seule`,
`membre_designe_suppression: null` (aucun membre désigné à supprimer
**ni à conserver**) et `recommandation: revue_humaine_uniquement`.
Il n'existe aucune API de suppression, fusion ou marquage dans le
prototype ; une éventuelle fusion future (id 1200) reste une action
séparée, approuvée, hors de ce contrat.

## Preuves exécutées (2026-12-21)

Depuis la racine du dépôt :

```text
$ python3 -m unittest yourcut.catalogue.media_dedupe_sim.test_media_dedupe_sim -v
Ran 28 tests in 0.004s
OK
$ python3 -m py_compile yourcut/catalogue/media_dedupe_sim/*.py   # OK
$ python3 -m yourcut.catalogue.media_dedupe_sim                   # exit 0
```

La preuve rejouable affiche un rapport combiné (groupe perceptuel de 3
`distance_max: 2` incluant la paire exacte rapportée séparément,
avertissement `groupe_perceptuel_inclut_doublons_exacts`,
`medias_sans_phash: 1`) puis le refus `suppression_interdite` d'une
demande `{"mode": "exact", "supprimer": true}`. Les 28 tests couvrent :
paire exacte/singleton, absence de suppression et de chemin dans le
JSON sérialisé, anomalies inter-kinds et taille incohérente, révoqués,
filtre `kind`, seuil perceptuel (dedans/dehors), anti-enchaînement
liaison complète, algos/kinds jamais croisés, sans-phash, seuil 0
restant perceptuel, déduplication exact/perceptuel y compris tronquée,
sur-ensemble, troncatures groupes/membres, refus population
perceptuelle, registre vide, non-mutation/idempotence, 26 cas de refus
de demande en `subTest`, déclarations hôte invalides, conflit
d'`asset_id`, registre plein, bornes invalides, `main()`.

Un échec réel a été corrigé pendant le développement : le test
anti-enchaînement supposait une graine A alors que le tri
alphabétique des `asset_id` semait sur B ; fixtures renommées
`asset_aaa/bbb/ccc` pour un cas lisible, comportement inchangé.

## Critic-loop (passes adversariales)

- **Sécurité** : aucun champ IA inconnu renvoyé en écho (`detail` ne
  contient que des noms de champs connus du contrat) ; aucun chemin ni
  nom dans les fixtures, les rapports ou le JSON (testé) ; booléens
  refusés partout où un entier est attendu.
- **Exactitude** : liaison complète ⇒ diamètre du groupe ≤ seuil ;
  déduplication exact/perceptuel sur ensembles complets (un premier
  jet comparait les membres tronqués, corrigé + testé) ; anomalie
  inter-kinds signalée même sans groupe (corrigé + testé) ;
  avertissement « inclut doublons exacts » seulement pour les groupes
  perceptuels effectivement rapportés.
- **Performance** : exact en O(n) par dictionnaire ; perceptuel borné
  à 2 000 médias par défaut (plafond dur 5 000), comparaisons de
  Hamming bornées par construction, refus explicite au-delà.

## Limites assumées et non-vérifiés

- **Non-vérifié** : aucun branchement au registre réel
  (`yourcut/core/assets.py`), aucun outil MCP (`yourcut.asset_duplicates`
  / `yourcut.media_duplicates_list` restent `codee_non_prouvee`),
  aucune empreinte calculée sur de vrais fichiers, aucun test sur
  appareil réel, inter-projets/volumes (id 1200) non simulés.
- Les étiquettes d'algorithme (`phash64`…) ne figent ni implémentation
  ni paramètres ni version : deux phash « phash64 » de versions
  différentes ne seraient pas comparables. À versionner
  (ex. `phash64_v1`) avant tout branchement.
- Sémantique du phash vidéo/audio non définie (quelle image ? quel
  segment ?) : c'est à l'hôte de la fixer ; le prototype groupe des
  déclarations sans la connaître. Durée/résolution non prises en
  compte : des quasi-doublons de durées différentes peuvent se grouper
  en perceptuel — d'où revue humaine uniquement.
- Le groupement liaison complète glouton dépend de l'ordre des
  `asset_id` : partition déterministe mais pas optimale ; une paire
  proche peut finir dans deux groupes différents. Assumé pour un
  rapport de revue, pas pour une action automatique (il n'y en a pas).
- L'anomalie inter-kinds ne voit que l'ensemble examiné : un filtre
  `kind=video` masque un même hash déclaré en audio.
