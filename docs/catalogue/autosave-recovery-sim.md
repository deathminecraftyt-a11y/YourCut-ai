# Contrat autosave / récupération crash projet — prototype pur (non branché)

Date : 2026-12-21. Zone exclusive : `yourcut/catalogue/autosave_recovery_sim/`
(code + tests) et ce document. Aucun commit, aucun push, aucun branchement
moteur/UI/MCP (le MCP reste la dernière étape). Contexte catalogue 1320 :
lignes 4 (enregistrement automatique), 5 (sauvegarde en arrière-plan),
6 (restauration après fermeture inattendue) et 1000 (reprise après
plantage) — toutes `codee_non_prouvee` dans `MATRICE-1320.md` ; les
moteurs existants (FilmCraft `autosave.rs`, `yourcut/core/journal.py`,
`snapshots.py`, recovery OPFS) n'ont pas été touchés ni exécutés ici.
Ce prototype fixe le **contrat** qu'une exposition IA devra satisfaire.

## Ce qui est livré

Bibliothèque standard uniquement. `contract.py` est pur (aucune E/S) ;
`store.py` est une simulation fichier **confinée au répertoire
temporaire système** ; `tests/test_autosave_recovery_sim.py` (17 tests).

- `contract.py` — types gelés validés, bornes, erreurs typées
  (`AutosaveRecoveryError` avec `code` stable), hash canonique,
  décisions/plans purs : `should_autosave`, `plan_recovery`,
  `plan_retention`.
- `store.py` — `AutosaveStore` : snapshots en enveloppe JSON exacte
  (payload base64), écriture partiel `O_EXCL` + `fsync` + renommage
  sans écrasement + `fsync` répertoire, verrou écrivain unique
  (`flock` non bloquant), scan post-crash lecture seule
  (`scan_root`), récupération en copie distincte, élagage appliqué.

## Contrat

### Snapshots hashés

`compute_snapshot_hash` = SHA-256 sur domaine
`yourcut.autosave.snapshot.v1`, `project_id`, génération, génération
parente, horodatage logique, raison (`autosave` / `manuel` /
`avant_operation_risquee`), taille et payload. Le hash lie donc les
métadonnées **au** payload : transplanter un payload, retoucher une
métadonnée ou un octet casse la vérification (`hash_mismatch`). Au
scan, chaque enveloppe est revérifiée intégralement (champs exacts,
schéma, projet, génération = nom de fichier, base64 strict, taille,
hash) ; toute défaillance classe le candidat corrompu avec un code,
sans faire échouer le scan. Payload borné [1, 8 Mio] (prototype),
`project_id`/nom de copie `[A-Za-z0-9][A-Za-z0-9._-]{0,127}`, jamais un
chemin (`..` refusé).

### Génération monotone

Strictement croissante, jamais réutilisée. À l'ouverture, le magasin
repart au-dessus du maximum vu au scan — y compris snapshots
corrompus, partiels d'écriture interrompue et liens symboliques
(générations **brûlées**). Une tentative d'écriture qui échoue brûle
aussi sa génération ; un refus de validation avant écriture, non.
Horloge logique fournie par l'appelant, non décroissante
(`horloge_non_monotone` sinon). Génération bornée à 999 999 999 999
(12 chiffres, format du nom de fichier) pour que le scan relise
toujours ce qui a été écrit. Écrivain unique par `flock` : un second
magasin est refusé (`verrou_occupe`) ; `simulate_crash()` libère le
verrou sans nettoyage, comme la mort d'un processus.

### Récupération sans écrasement

`plan_recovery(candidats, last_saved_generation, last_saved_hash?)`
est pur et ne choisit jamais en silence :

| Statut | Sens |
|---|---|
| `recuperable` | valide plus récent que la dernière sauvegarde ; confirmation requise, trous et corrompus plus récents rapportés |
| `a_jour` | hash du plus récent valide = hash sauvegardé |
| `conflit_generation` | même génération que la sauvegarde, hash différent (fork/corruption) |
| `obsolete` | plus récent valide plus vieux que la sauvegarde : aucun retour arrière silencieux |
| `aucun_candidat_valide` | rien de récupérable, corrompus listés |

Un corrompu plus récent est sauté au profit du valide antérieur, et
rapporté (`skipped_corrupt_generations`), jamais restauré.
`AutosaveStore.recover(...)` exige `confirmed is True`, produit une
**copie distincte** sous `recovered/<nom>` créée par `os.link`
(échoue si la cible existe : `ecrasement_refuse`), revérifie le hash
avant copie et relit la copie après ; les snapshots ne sont jamais
modifiés et le projet courant n'est jamais touché (il n'existe pas
dans la simulation). `overwrite_allowed` vaut toujours `False`.

### Bornes de rétention

`RetentionPolicy` validée sans clamp : `max_snapshots` [1, 100],
`max_total_bytes` [1 Kio, 512 Mio] (octets de payload, hors enveloppe),
`max_age_s` [60 s, 30 j] ou `None`, `min_keep` [1, 10] ≤
`max_snapshots`. `AutosavePolicy.interval_s` [5, 3600] s.
`plan_retention` est pur et déterministe (plus récent d'abord ;
élagage par âge, puis nombre, puis octets, raison par génération).
Protégés, jamais élagués : la plus récente génération valide
(candidat de récupération), la génération épinglée (typiquement la
dernière sauvegarde explicite) et les `min_keep` plus récents. Si les
protégés dépassent à eux seuls les bornes, le plan rapporte
`over_budget=True` au lieu de détruire un protégé. À l'application,
seuls les valides du plan sont supprimés ; les corrompus ne sont
jamais supprimés automatiquement (diagnostic), ce qui peut laisser
le disque au-dessus du budget — rapporté, pas masqué.

### Déclenchement autosave

`should_autosave(policy, now, last_autosave_at, dirty_since)` pur :
`propre`, `premier_autosave`, `intervalle_ecoule`,
`intervalle_non_ecoule`, `deja_capture` (modification antérieure au
dernier autosave : pas de redéclenchement même intervalle écoulé —
bug trouvé et corrigé en passe critique, avec test). Horodatage dans
le futur refusé.

### Simulation tmp seulement

`assert_tmp_root` refuse toute racine relative, hors
`tempfile.gettempdir()` (après résolution, donc un lien symbolique
parent pointant dehors est refusé), égale à tmp lui-même, ou en lien
symbolique ; les sous-répertoires du magasin en lien symbolique sont
refusés, un snapshot en lien symbolique est classé corrompu. Lecture
d'enveloppe bornée en taille avant chargement. Écritures bouclées
(`os.write` partiel géré), staging de récupération unique (un reste
de crash ne bloque pas la reprise).

## Preuves (exécutées le 2026-12-21, Python 3.12.3)

```bash
PYTHONDONTWRITEBYTECODE=1 python3 -m unittest \
  yourcut.catalogue.autosave_recovery_sim.tests.test_autosave_recovery_sim
# Ran 17 tests in 0.172s — OK
```

17 tests : hash lié à chaque métadonnée et au payload ; bornes sans
clamp (intervalle, rétention, booléen/float refusés, champ `path`
refusé en `from_dict`) ; déclenchement dont `deja_capture` ; statuts
de récupération (récupérable/à jour/conflit/obsolète/aucun valide,
corrompu sauté + trou rapporté, doublon refusé) ; rétention
nombre/octets/âge/épinglé/`over_budget` ; monotone et réouverture ;
crash partiel (génération brûlée, partiel ignoré et rapporté) ;
corrompu sauté et brûlé ; récupération confirmée sans écrasement
(cible existante refusée, snapshots inchangés au hash, traversals
refusés) ; obsolète refusée sans créer de copie ; hors-tmp refusé
(workspace et relatif) ; verrou écrivain unique puis réouverture
après crash simulé ; horloge en recul et payload invalide refusés
sans brûler de génération ; élagage appliqué protégeant candidat et
épinglé ; fichier inconnu rapporté/ignoré ; payload 2 Mio aller-retour
et copie ; snapshot lien symbolique classé corrompu. Passe critique
avant livraison : bug `deja_capture`, écritures `os.write` partielles,
lecture d'enveloppe non bornée, staging de récupération en collision
après crash et génération au-delà du format de nom — corrigés avec
tests.

## Non vérifié / reste exact

- **Crash réel** : aucun. `simulate_crash`/`simulate_partial_write`
  modélisent la mort du processus et l'écriture tronquée ; aucun
  `kill -9`, aucune coupure d'alimentation, aucune durabilité
  `fsync` sur disque réel n'ont été prouvés.
- **Plateformes** : `flock`/`fsync` répertoire sont POSIX ; Windows
  (verrouillage, renommage, liens) non vérifié. La création par
  `os.link` suppose un même système de fichiers tmp.
- **Moteurs existants** : FilmCraft `autosave.rs`, journal/snapshots
  Python et recovery OPFS non exécutés ni comparés ; la conformité de
  leur format à ce contrat (hash lié, monotone après corruption,
  statuts) reste à auditer par leurs zones.
- **Échelle réelle** : payload ≤ 8 Mio en base64 dans une enveloppe
  JSON — inadapté tel quel à un gros projet ; compression, blobs
  partagés par hash, sauvegarde incrémentale et chiffrement au repos
  hors prototype.
- **Concurrence réelle** : écrivain unique par verrou ; deux
  processus/onglets, horloge système qui recule, disque plein en
  pleine écriture et TOCTOU sur les chemins tmp non exercés.
- **Branchement** : aucun outil MCP (`yourcut.project_autosave_configure`,
  `project_background_save_status`, `project_recover`,
  `project_recovery_status` restent à exposer par les zones
  concernées, MCP en dernier), aucune UI de confirmation, aucune
  politique de rétention par défaut validée par Nlox.
