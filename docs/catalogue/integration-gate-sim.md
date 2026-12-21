# Porte d'intégration réelle — prototype fail-closed en logique pure

Zone exclusive : `yourcut/catalogue/integration_gate_sim/` (code, tests,
démo) et ce document. Aucun commit, aucun push, aucun branchement
produit/MCP. Contexte lu en lecture seule :
`docs/catalogue/decisions-nlox-v3.md` (décisions P0 en attente) et
`docs/catalogue/sequence-cloture-sim.md` (ordre gel → … → release → MCP
→ Short). Skills appliqués : `evidence-based-completion`, `critic-loop`,
`vibe-coding-security-audit` (points pertinents : aucun secret accepté ni
recopié, validation stricte des entrées, refus par défaut).

## Ce que calcule le prototype

`evaluer_etat(etat)` prend un état **déclaré** par l'appelant — le
prototype ne lit ni le dépôt, ni le disque, ni le réseau, ni l'horloge —
et retourne un verdict JSON : prochaine étape autorisée, autorisations
des trois étapes finales, refus explicites avec la liste exacte des
manquants, bloquants motivés, incohérences. Chaque verdict porte
l'étiquette `etat_declare_non_verifie_par_le_prototype` : aucune entrée
n'est une donnée réelle prouvée, et aucune valeur d'entrée n'est
recopiée dans la sortie (noms et codes de motif seulement).

Prérequis, dans l'ordre (le premier manquant = prochaine étape
autorisée, aucun saut) :

1. `decisions_p0_immediates` — P0-1, P0-7, P0-9 chacune `prise`
   (sous-dictionnaire exact exigé ; `en_attente`, absente ou
   surnuméraire bloque, même si le statut global dit `prouve`) ;
2. `sauvegarde_hors_vm` — `hors_vm` doit valoir exactement `True`
   (`1`, `"oui"`, absent : bloqué — une sauvegarde restée dans la VM
   n'est pas une sauvegarde) ;
3. `gel_registre_noms` ; 4. `branchement_integration` (hors MCP) ;
5. `tests_complets` ; 6. `notices_licences` ;
7. `agent_loop_approbation` ; 8. `preuves_release` (release candidate).

Étapes finales, ordre obligatoire : **release publique → MCP Quantum
unique → Short officiel** (le MCP est la dernière étape d'intégration,
le Short vient après). Une étape finale n'est autorisée que si tous les
prérequis et les étapes finales antérieures sont franchis ; sinon elle
figure dans `refus_explicites` avec ses manquants exacts.

## Règles fail-closed

- Seul `statut == "prouve"` **avec** référence de preuve non vide
  (≤ 200 caractères, sans caractère de contrôle) franchit un
  prérequis. `declare` (affirmé sans preuve), `en_attente`, `absent`,
  `echoue`, statut inconnu/booléen/entier, entrée mal typée : bloqué.
- Clé inconnue (faute de frappe probable) au niveau état ou entrée :
  tout est refusé / l'entrée est bloquée, jamais ignorée en silence.
- Clé évoquant un secret (`secret`, `token`, `password`, `api_key`…)
  : refus, et ni le nom de la clé ni sa valeur ne sortent du verdict.
- Incohérence : une étape finale déclarée faite alors qu'un prérequis
  ou une étape antérieure manque (ex. MCP déclaré sans tests, Short
  sans MCP) → prochaine étape =
  `corriger_incoherence_avant_toute_etape_finale`, tout refusé. La
  porte ne « rattrape » jamais une déclaration incohérente en silence.
- Entrée jamais mutée, verdict déterministe.

## Preuves exactes (exécutées dans cette tâche)

- `python3 -m unittest yourcut.catalogue.integration_gate_sim.test_integration_gate_sim`
  → **27 tests, OK** (0,007 s ; Python 3.12.3). Couverture : chemin
  nominal complet release → MCP → Short, chaque prérequis manquant
  bloquant les trois finales, `declare` sans preuve, référence absente/
  vide/trop longue/multiligne, décision en attente/incomplète,
  sauvegarde pas hors VM (`False`/`None`/`1`/`"oui"`), agent_loop non
  prouvé, premier manquant sans saut, état non-dict, entrée mal typée,
  statut booléen/inconnu, clés inconnues, clés sensibles sans écho,
  trois incohérences d'ordre, étiquette, non-mutation, déterminisme,
  non-recopie des valeurs.
- Démo rejouable : `python3 -m yourcut.catalogue.integration_gate_sim.demo`
  → 6 scénarios fictifs étiquetés (état vide → décisions ; décisions +
  sauvegarde → gel ; tout sauf agent_loop → agent_loop ; tout prouvé →
  release seule autorisée, MCP/Short refusés ; release faite → MCP
  autorisé ; MCP sans tests → incohérence).
- Sonde adversariale hors suite (critic-loop) : décision surnuméraire,
  clé non-chaîne, décision booléenne → bloqués ; référence multiligne
  initialement acceptée → corrigée (caractères de contrôle refusés) et
  couverte par test ; `grep` : aucun import d'I/O dans `gate.py`.

## Limites et non-vérifiés explicites

- **Rien de réel n'est vérifié** : décisions, sauvegarde, gel, tests,
  notices, agent_loop et preuves release réels n'ont pas été contrôlés ;
  les références de preuve des tests/démo sont fictives (`fictif:*`).
  La porte juge la *déclaration*, pas sa vérité — brancher de vraies
  preuves (hash, sorties de CI, appareil réel) reste le travail
  d'intégration, hors de ce prototype.
- Une étape finale déclarée `prouve` sans référence n'est pas comptée
  faite : la porte autorise alors de la (re)faire. Sens sûr, mais à
  connaître avant tout branchement.
- Pas de fraîcheur/expiration des preuves, pas de signature, pas de
  concurrence ni de persistance : mono-appel, en mémoire. La chaîne de
  preuves datée relève de `sequence_cloture_sim`, complémentaire.
- Les décisions P0 restent en attente de Nlox ; la porte refuse
  d'avancer sans déclaration complète, elle ne préjuge aucun choix.
  Aucun déploiement MCP, aucune release, aucun Short n'ont été faits
  ni autorisés par cette tâche.
