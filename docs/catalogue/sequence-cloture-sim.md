# Séquence clôture+normalisation — prototype pur simulé

Zone exclusive : `yourcut/catalogue/sequence_cloture_sim/` (code + tests)
et ce document. Aucun commit, aucun push, aucun branchement produit/MCP.
Source lue en lecture seule :
`docs/catalogue/checkpoint-consolidation-2026-12-21.md` (§4, ordre
coordonné). Skills appliqués : `evidence-based-completion`,
`critic-loop`.

## Ce que simule le prototype

Machine à états en logique pure (aucun disque, réseau, git ni horloge
réelle ; temps = entier logique fourni par l'appelant) sur l'ordre du
checkpoint §4 :

**gel → sauvegarde → clôture → normalisation → sécurité → branchement →
release → MCP → Short**

- **Preuve par porte** : hash SHA-256 canonique (JSON trié, séparateurs
  fixes, flottants refusés) liant étape, hash de la preuve précédente,
  arbre avant/après déclarés, éléments de preuve, émission, expiration.
  Saut d'étape (`SAUT_ETAPE`), rejeu d'étape/preuve (`REJEU_*`), chaîne
  rompue (`CHAINE_ROMPUE`) : refusés, état inchangé.
- **Preuves requises par porte** reprises du checkpoint §4 (clôture :
  statuts honnêtes, `INDEX.md` régénéré, supersessions, journal v3,
  relecteur distinct, compteurs recomptés ; normalisation : renommage
  `ai_tool`, alias non exposés, anti-doublon matrice, règle
  flottants/hash, ordre couleur, migration `asset_id`… ; idem autres
  étapes). Absente ou non vraie : `PREUVE_INCOMPLETE`.
- **Décisions P0** : le gel exige `decision_p0_1/p0_7/p0_9` déclarées ;
  `en_attente` ou absent = `DECISION_MANQUANTE` (fail-closed). La
  machine ne tranche rien à la place de Nlox.
- **Preuve périmée** : expirée, fenêtre trop longue (> `age_max`,
  défaut 3600 s logiques), émission non monotone → `PREUVE_PERIMEE` ;
  émission future → `PREUVE_FUTURE`.
- **Arbre bougé** : l'arbre courant présenté doit égaler l'arbre
  « après » de la preuve précédente (initial pour le gel, qui ne doit
  pas modifier l'arbre) → sinon `ARBRE_BOUGE`. Une étape ne change
  l'arbre que vers l'état qu'elle déclare.
- **Rollback par étape** : LIFO strict, hash exact exigé, restaure
  l'arbre attendu « avant » ; la preuve défaite reste interdite de
  rejeu, re-franchir exige une preuve nouvelle.
- **Journal sans secret** : type, étape, motif, hash, *noms* de clés —
  jamais de valeurs. Clé évoquant un secret → `SECRET_INTERDIT`, et ni
  valeur, ni nom de clé, ni hash de cette preuve ne sont journalisés.
- `verifier_chaine()` re-contrôle hors machine une chaîne exportée
  (ordre, liaison hash, continuité d'arbre, valeurs requises) :
  contrôle d'intégrité, pas de vérité.

## Preuves exactes (exécutées dans cette tâche)

- `python3 -m unittest yourcut.catalogue.sequence_cloture_sim.test_sequence_cloture_sim`
  → **28 tests, OK** (0,074 s ; Python 3.12.3 ; pytest absent de la
  machine, non utilisé). Couverture : chemin nominal gel→Short,
  ordre clôture→normalisation, journal sans valeurs, et tests négatifs
  saut/rejeu/chaîne rompue/arbre bougé (dont entre clôture et
  normalisation)/gel modifiant l'arbre/format invalide/périmée/fenêtre
  trop longue/future/non monotone/décision en attente/preuve absente/
  fausse/secret/flottant/après Short, rollback LIFO/hash/ vide/rejeu
  après rollback, altération et désordre de chaîne exportée. Chaque
  refus testé vérifie l'état strictement inchangé.
- Sonde adversariale hors suite (critic-loop) : `1` au lieu de `True`
  → `PREUVE_INCOMPLETE` ; décision booléenne → `DECISION_MANQUANTE` ;
  horodatage booléen → `HORODATAGE_INVALIDE` ; arbre `None` →
  `ARBRE_INVALIDE` ; état intact après les 4 refus.

## Non-vérifiés explicites

- **Exécution réelle coordonnée non vérifiée** : aucun gel, sauvegarde,
  push, clôture, normalisation, branchement, release, MCP ni Short
  réels n'ont été exercés ; les hashes d'arbre et éléments de preuve
  des tests sont fabriqués, leur vérité n'est pas contrôlée.
- Aucune signature cryptographique des preuves (hash d'intégrité
  seulement, pas d'authenticité d'émetteur — relève de P0-3).
- Mono-thread, en mémoire : concurrence, persistance du journal et
  reprise après crash non simulées.
- Les décisions P0 restent en attente de Nlox ; le prototype refuse
  seulement d'avancer sans déclaration, il ne préjuge aucun choix.
