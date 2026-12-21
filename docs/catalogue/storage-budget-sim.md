# Prototype — Contrat budget stockage projet IA (déclaratif)

Date : 2026-12-21. Zone exclusive : ce document +
`yourcut/catalogue/storage_budget_sim/` (`budget.py`, `fixtures.py`,
`__init__.py`, `__main__.py`, `tests/test_storage_budget.py`).
**Logique pure, aucun câblage produit, aucun commit/push, aucun MCP**
(le MCP Quantum unique reste la toute dernière étape), **aucune lecture
du disque, aucune suppression, aucun nettoyage**. Aucun statut de la
matrice 1320 n'est promu par ce prototype.

## Objet

Estimer le stockage d'un projet YourCut à partir de **déclarations de
l'hôte seulement** : assets, proxies, rendus, caches, sauvegardes,
budget disque et marge. Rien n'est mesuré : la confiance de toute
sortie est `declare_non_verifie`. La sortie est une **proposition de
revue humaine**, jamais appliquée ; aucun élément n'est désigné pour
suppression automatique et aucune commande de nettoyage n'est émise.
Zones voisines non dupliquées : archive projet, sauvegarde tmp, proxy
média, file rendu, export batch, reliaison médias, doublons médias.

## Contrat d'entrée (fail-closed)

Hôte — champs exacts, aucun champ inconnu :

- `budget_total_octets` : entier strict > 0, ≤ 2^63−1.
- `marge_securite_octets` : entier strict, 0 ≤ marge ≤ budget.
- `elements` : liste exacte, ≤ 2 000 entrées ; chaque entrée a
  exactement `id` (format fermé `[A-Za-z0-9][A-Za-z0-9_-]{0,63}`,
  unique, sensible à la casse, jamais un chemin), `categorie` fermée
  (`asset`, `proxy`, `rendu`, `cache`, `sauvegarde`, `autre_declare`),
  `nombre_elements` entier strict 1…10 000 000,
  `taille_unitaire_octets` entier strict ≥ 0,
  `retention_jours` entier strict 0…36 500.

Demande IA — champs exacts :

- exactement un de `horizon` fermé (`30j`, `90j`, `180j`, `365j`) ou
  `horizon_jours` entier strict 0…3 650 ;
- `politique_alerte` fermée : `strict` (seuil 7/10 du budget utile),
  `standard` (17/20), `depasse_uniquement` (1/1).

Refus nommés (`StorageBudgetRefusal.code`, aucun résultat partiel) :
`CHAMP_INCONNU`, `CHAMP_MANQUANT`, `CHEMIN_INTERDIT` (valeur ou clé
ressemblant à un chemin), `ACTION_INTERDITE` (jeton
suppression/nettoyage/delete/clean/purge/efface/remove/unlink/rmdir
dans une clé ou une valeur énumérée — volontairement strict, ex.
`cleanroom` serait refusé), `ENTIER_STRICT_REQUIS` (booléen déguisé,
flottant même `1000.0`, NaN/infini, chaîne numérique, `IntEnum`,
`None`), `TYPE_INVALIDE` (sous-classes dict/list/str refusées),
`CATEGORIE_INCONNUE` (y compris homoglyphes, sans normalisation),
`IDENTIFIANT_DUPLIQUE`, `IDENTIFIANT_INVALIDE`, `TAILLE_NEGATIVE`,
`BUDGET_NON_POSITIF`, `MARGE_SUPERIEURE_BUDGET`,
`NOMBRE_NON_POSITIF`, `NOMBRE_HORS_BORNES`, `RETENTION_HORS_BORNES`,
`HORIZON_AMBIGU`, `HORIZON_INCONNU`, `HORIZON_HORS_BORNES`,
`POLITIQUE_INCONNUE`, `TROP_ENTREES`, `DEPASSEMENT_ARITHMETIQUE`
(produit ou total déclaré > 2^63−1 octets, vérifié entrée par entrée
avant accumulation).

## Calculs (entiers et rationnels exacts, aucun flottant)

- Total par catégorie (`nombre × taille_unitaire` sommés) et total
  projet ; part du budget en rationnel réduit (`"247/500"`), par
  catégorie et globale.
- Budget utile = budget − marge ; solde signé exact ; dépassement du
  budget et dépassement du budget utile, exacts en octets.
- Seuil d'alerte comparé par multiplication croisée d'entiers
  (`total × dénominateur ≥ numérateur × budget_utile`), jamais en
  flottant : à égalité exacte, le seuil est atteint.
- Projection rétention : **hypothèse documentée de croissance nulle** —
  taille projetée = total déclaré constant, aucune croissance inventée.
  Les octets dont la rétention déclarée échoit à l'horizon
  (`retention_jours ≤ horizon`) sont rapportés à part et **non
  soustraits** : aucune suppression n'est supposée.
- Verdict calculé, jamais « safe » : `depasse_budget_declare` >
  `depasse_budget_utile_declare` > `alerte_seuil_declare` >
  `dans_budget_declare_non_verifie`.
- Avertissements bornés (≤ 50) triés par `(code, catégorie)`, avec
  `avertissements_total` et `avertissements_tronques` ; recommandations
  de revue humaine bornées (≤ 20) avec totaux équivalents. Les
  recommandations ne citent que des catégories, jamais d'identifiants
  d'éléments. Idempotence et non-mutation des entrées testées.

## Preuves (2026-12-21, depuis `~/workspace/YourCut-ai`)

- `python3 -m unittest yourcut.catalogue.storage_budget_sim.tests.test_storage_budget -v`
  → **23 tests, OK** (calculs exacts démo : total 49 400 000 000
  octets, part `247/500`, rétention échue à 90 j : 4 400 000 000
  octets / 4 120 éléments non soustraits ; refus fail-closed ;
  critic-loop : sous-classes, NaN/infini, booléen d'horizon, seuil
  `depasse_uniquement` à égalité, ids jamais cités).
- `python3 -m py_compile` sur les 5 fichiers Python → OK.
- `python3 -m yourcut.catalogue.storage_budget_sim` → JSON démo
  rejouable, verdict `dans_budget_declare_non_verifie`.

## Limites / non-vérifiés

- Déclarations jamais confrontées au disque réel (par contrat) : une
  taille déclarée fausse donne une estimation fausse, signalée
  `declare_non_verifie` mais non détectable ici.
- Les bornes d'avertissements (50) et recommandations (20) sont
  inatteignables avec les codes actuels (agrégation par catégorie) ;
  le mécanisme de troncature signalée est testé directement sur le
  helper `_borner`, pas via un cas réel.
- Taille unitaire uniforme par entrée : un hôte aux tailles hétérogènes
  doit déclarer plusieurs entrées.
- Aucun câblage produit/MCP, aucune mesure sur appareil réel, aucun
  statut matrice promu.
