# Prototype — Contrat journal undo rejouable

Date : 2026-12-21. Zone exclusive : ce document +
`yourcut/catalogue/journal_undo_sim/` (`journal.py`, `__init__.py`,
`tests/test_journal_undo.py`). **Logique pure, aucun câblage produit,
aucun commit/push.** Skills : `evidence-based-completion` (preuves
ci-dessous, non-vérifié explicite), `critic-loop` (passe
adversariale : altérations avec hash recalculé, concurrence, limite
de queue prouvée par test).

## Problème

Le noyau IA (vague 3) exige un journal rejouable/undo : toute
modification approuvée (plan+hash) doit pouvoir être défaite/refaite
de façon déterministe, rejouée après redémarrage depuis un snapshot
avec le même hash d'état, et auditée après compaction — sans jamais
journaliser de secret. Ce prototype simule ce contrat avant
branchement ; l'état simulé est une timeline minimale (clips :
`clip.add/remove/trim/move`), le contrat porte sur le journal.

## Contrat simulé

- **Entrées hash chaînées** : journal append-only, `seq` contigu dès
  1, `prev_entry_hash` (genesis séparé par domaine pour la première),
  `entry_hash = sha256(JSON canonique sans le hash)` — clés triées,
  séparateurs fixes, UTF-8, **flottants refusés** (non canoniques).
  Aucune horloge murale ni aléa : même séquence ⇒ entrées identiques
  bit à bit (horloge logique = `seq`). Chaque `apply` exige
  `actor_id`, `plan_id`, `plan_hash` (`sha256:<64 hex>`, approbation
  plan+hash) et porte `pre_state_hash`/`post_state_hash` recroisés
  au rejeu, ainsi que les opérations inverses calculées (recroisées
  aussi : `inverse_mismatch`).
- **Undo/redo déterministes et journalisés** : `undo`/`redo` sont des
  entrées append-only ciblant le sommet de pile uniquement
  (`undo_out_of_order` sinon, `nothing_to_undo/redo` si vide),
  portant les opérations inverses/directes exactes de la cible et
  recopiant son `plan_id`/`plan_hash` (audit : quel plan approuvé
  est défait). Un undo forgé même avec hash recalculé est refusé
  (`undo_ops_mismatch`). Nouvel `apply` après undo : pile redo vidée
  (redo refusé) mais **rien n'est tronqué** — la branche invalidée
  reste auditable. Undo d'une entrée multi-opérations restaure le
  hash d'état exact d'avant.
- **Rejeu depuis snapshot = même état hash** : snapshot = état +
  piles undo/redo + opérations des entrées encore undo/redo-ables +
  `head_hash`, le tout hashé et recroisé (`state_hash` vs état,
  piles disjointes, clés exactes). Rejeu snapshot + suffixe ==
  rejeu complet (état, hash d'état, head, piles), undo à travers la
  frontière du snapshot compris. Snapshot altéré, même avec
  `snapshot_hash` recalculé : refus `malformed_snapshot`.
- **Refus altération / ordre cassé** : payload altéré →
  `entry_hash_mismatch` ; altéré + hash recalculé au milieu →
  `chain_broken` à l'entrée suivante ; en queue →
  `state_hash_mismatch`/`inverse_mismatch` selon le champ ;
  entrées échangées ou manquantes → `seq_gap`, doublon →
  `seq_out_of_order`, clés en trop/manquantes → `malformed_entry`.
- **Refus secret dans le journal** : scan récursif des clés
  (`token`, `secret`, `password`, `api_key`, `credential`,
  `authorization`, `idempotency_key` brute…) et de motifs de valeurs
  (`Bearer …`, `sk-…`, `ghp_…`, `github_pat_…`, PEM, `AKIA…`), à
  l'écriture **et** au rejeu (entrée forgée + rehash refusée).
  Empreintes `*_hash` admises. Les refus ne rééchoent jamais la
  valeur fournie (prouvé par test).
- **Compaction sans perte d'audit** : `compact(entries, up_to_seq)`
  revérifie intégralement le préfixe (on ne compacte jamais un
  journal invalide) puis remplace les payloads par une ancre :
  stub d'audit par entrée (`seq`, `kind`, acteur, `plan_id`/
  `plan_hash`, `target_seq`, `entry_hash`, `prev_entry_hash`, hash
  d'état avant/après), **racine Merkle sur le contenu complet des
  stubs**, état à la coupure, et opérations des seules entrées
  encore undo/redo-ables. `replay_compacted` revérifie chaîne des
  stubs, continuité des hash d'état et racine Merkle : stub altéré
  (acteur forgé) refusé même avec `anchor_hash` recalculé
  (`merkle_mismatch`). Rejeu ancre + suffixe == rejeu complet, undo
  à travers la coupure compris.
- **Concurrence simulée** : append en compare-and-swap sur
  `expected_head` — deux écrivains partis du même head, le second
  est refusé `head_conflict` et doit relire ; verrou interne pour
  les threads d'un processus ; suffixe divergent (fork) rejoué sur
  snapshot étranger ou concaténé : refus. L'écriture passe par le
  même chemin de validation que le rejeu (candidat validé sur
  copies avant commit) : écriture et relecture ne peuvent pas
  diverger.

## Branchement produit proposé (hors périmètre)

1. Porter le format d'entrée (chaîne, `pre/post_state_hash`,
   inverses, piles) dans le journal produit du noyau IA ; les
   opérations timeline réelles remplacent les 4 ops simulées, avec
   leurs inverses calculées côté serveur.
2. **Ancrer/signer `head_hash` à l'extérieur du journal** (voir
   limite de queue ci-dessous) — p. ex. dans l'enregistrement
   d'approbation ou une signature périodique ; idem pour
   `anchor_hash`/`merkle_root` après compaction.
3. WAL réel : écriture atomique + fsync avant acquittement,
   récupération sur écriture partielle en queue, verrou
   inter-processus ; le CAS `expected_head` devient la garde
   multi-écrivains.
4. Validation incrémentale à l'append (le prototype copie
   cursor+lookup à chaque append, O(n)) et bornes produit réelles
   (ops/entrée, taille d'état, profondeur d'undo conservée).
5. MCP en dernier, comme décidé : aucun outil exposé par ce
   prototype.

## Preuves

```
python3 -m unittest discover -s yourcut/catalogue/journal_undo_sim/tests -v
→ Ran 33 tests in 3.009s — OK
python3 -m py_compile journal.py __init__.py tests/test_journal_undo.py
→ OK
```

Couverture : chaîne depuis genesis et continuité des hash d'état ;
déterminisme (deux journaux, entrées identiques) ; aller-retour
JSON export/rejeu ; undo/redo aller-retour avec hash d'état exact,
multi-opérations, piles vides, redo invalidé sans troncature ;
altérations (payload, milieu/queue avec hash recalculé, inverse
forgé, undo hors ordre et undo aux ops forgées avec rehash) ;
ordre cassé (échange, trou, doublon, clés libres, flottant) ;
secrets (clé, valeur en label, entrée forgée au rejeu, jamais
rééchoés ; `*_hash` admis) ; snapshot (égalité rejeu complet,
undo trans-frontière, altérations avec/sans rehash, suffixe
incohérent) ; compaction (égalité rejeu, stubs d'audit sans
payload, undo trans-coupure, ancre altérée avec/sans rehash,
coupure invalide, journal invalide refusé à la compaction) ;
concurrence (CAS head périmé, fork divergent, 8 threads × 25
appends CAS-retry = 200 entrées, `seq` contigu, chaîne revérifiée,
aucune perte) ; entrées invalides (op inconnue, clip dupliqué/
inconnu, bool-comme-int, float, bornes, 1001 ops, `plan_hash`/
acteur invalides) ; isolation (aucun import produit, garde par
test sur la source).

## Non vérifié / limites

- **WAL produit réel non vérifié** : aucune E/S dans le prototype —
  fsync, crash en cours d'écriture, écriture partielle en queue,
  multi-processus, verrou fichier : tout reste à prouver au
  branchement. La concurrence prouvée est simulée (CAS + threads
  d'un processus).
- **Limite de queue prouvée par test** : une chaîne de hash seule
  ne protège pas la dernière entrée — altérer son `actor_id` et
  recalculer son hash passe le rejeu (le `head_hash` change, mais
  rien dans le journal ne le contredit). Sans ancrage/signature
  externe du head (point 2 du branchement), l'intégrité est
  relative, pas absolue. Même remarque pour snapshot/ancre pris
  isolément : ils sont des entrées de confiance tant que leur hash
  n'est pas ancré.
- État simulé minimal (clips, pas de chevauchement de piste
  contrôlé, pas d'effets/transitions/audio) : les inverses des
  opérations produit réelles restent à définir et prouver.
- Scan secret par clés + motifs de valeurs connus : un secret au
  format inconnu dans un label légitime n'est pas détecté ; les
  paramètres produit typés/bornés restent la première garde.
- Performance prototype : append en O(n) (copie cursor+lookup pour
  valider par le chemin de rejeu) — la suite threads (200 appends)
  domine les ~3 s ; à rendre incrémental au branchement.
- Bornes prototype (1000 ops/entrée, 64 pistes, label 200) à
  aligner sur les plafonds produit réels.
- Aucun branchement : code produit inchangé, aucun outil MCP,
  aucun commit/push.
