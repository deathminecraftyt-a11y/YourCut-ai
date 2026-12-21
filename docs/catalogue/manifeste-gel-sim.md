# Manifeste de gel — prototype logique pure

Zone : `yourcut/catalogue/manifeste_gel_sim/` (`manifeste.py`, `__init__.py`,
`__main__.py`, `test_manifeste_gel_sim.py`). Aucun commit/push/MCP, aucun
scan réel : ce prototype ne lit aucun fichier, ne lance pas git, n'écrit
rien. Il valide et compare des **déclarations**. À ne pas confondre avec
`gel_reservation_sim`, qui scanne un arbre /tmp et gère réservation +
manifestes A–D : ici, seule la logique du manifeste lui-même.

## Ce que fait le prototype

- **Entrée déclarée** (`Entree`) : chemin relatif, classe git, taille et
  SHA-256 déclarés par l'appelant, `ancien_chemin` pour les renommages.
- **Classes git** : `suivi_propre`, `suivi_modifie`, `indexe`,
  `nouveau_non_suivi`, `ignore`, `supprime`, `renomme`, `conflit`.
  Cohérence imposée : `supprime` ⇔ taille/hash absents ; `renomme` ⇔
  `ancien_chemin` présent et différent ; les autres classes exigent
  taille entière ≥ 0 et SHA-256 de 64 hex (majuscules normalisées).
- **Chemins relatifs canoniques seulement** : refus des absolus POSIX,
  Windows (`C:/`, UNC), `~`, URLs, `..`, `.`, `//`, antislashs, contrôles,
  espaces de bord, noms réservés Windows, chemins commençant par `-`.
  Seule normalisation : Unicode NFC. Doublons refusés, casse incluse
  (`Module.py`/`module.py`), ainsi que les collisions ancien/nouveau
  chemin.
- **Refus secrets** : `.env*`, `*.env`, `.netrc`, clés privées
  (`id_rsa*`, `*.pem`, `*.key`, `*.p12`…), `credentials`, dossiers
  `.ssh/.aws/.gnupg/.kube/secrets/…`, noms contenant `secret`,
  `password`, `api_key`, `access_token`…, fichier `token.*` — quelle que
  soit la classe, y compris `ignore` et `ancien_chemin`. Un manifeste de
  gel ne nomme jamais un secret.
- **Empreinte déterministe** (`empreinte()`) : SHA-256 d'une
  sérialisation canonique (tri par chemin, JSON compact, préfixe de
  domaine `yourcut-manifeste-gel-v1`) des entrées **du gel**. Les
  `ignore` en sont exclus : le bruit d'artefacts ne change pas
  l'identité du gel. Ordre de construction indifférent ; tout champ de
  gel (chemin, classe, taille, hash, ancien chemin, suppression) la
  change.
- **Verdict des ignorés** (`juger_ignore`, repris dans `verdict()`) :
  `benin` pour les artefacts régénérables connus (`__pycache__`,
  `node_modules`, `dist`, `build`, `*.pyc`, `*.log`, `.DS_Store`…),
  `a_verifier` sinon (source/doc/config ignorés : le gel les perdrait).
- **Verdict global** : `bloque` (conflit, manifeste vide, que des
  ignorés), `pret_avec_reserves` (nouveaux non suivis, ignorés à
  vérifier — motifs nommés), sinon `pret`.
- **Comparaison** (`comparer`) : ajoutés/retirés/modifiés (champs
  nommés : classe/taille/sha256/ancien_chemin)/inchangés pour le gel,
  écarts d'ignorés rapportés séparément, statut `identique` /
  `gel_identique_ignores_differents` / `different`, renommages
  probables quand taille+hash apparient un retiré et un ajouté de façon
  unique des deux côtés (sinon on ne devine pas). Un chemin basculant
  gel↔ignoré compte des deux côtés.
- **Sérialisation stricte** (`to_dict`/`from_dict`) : version entière
  exacte, clés inconnues refusées, empreinte déclarée revérifiée au
  rechargement (altération détectée).

## Démo et preuves

```bash
python3 -m yourcut.catalogue.manifeste_gel_sim
python3 -m unittest yourcut.catalogue.manifeste_gel_sim.test_manifeste_gel_sim
```

La démo construit deux manifestes déclarés en mémoire, affiche verdicts,
empreintes, comparaison et quatre refus (absolu, `.env`, `..`, `id_rsa`).

## Limites (assumées, à traiter avant tout branchement réel)

1. **Déclaré ≠ vrai** : taille/hash/classes viennent de l'appelant. Rien
   ne prouve qu'ils décrivent l'arbre réel ; le scan qui les produira
   (lecture, hashage, statut git, course scan/modification) est un autre
   chantier — `gel_reservation_sim` montre la forme côté /tmp.
2. **Secrets : heuristique par nom seulement.** Faux positifs assumés
   (`docs/secretariat.md`, `src/password_strength.py` refusés) et faux
   négatifs possibles (`config/prod.json` contenant une clé passe). Elle
   ne remplace ni un scan de contenu ni `.gitignore` ; elle empêche
   seulement le manifeste de transporter les noms évidents.
3. **Ignorés « bénins » : liste fermée et discutable.** `dist/` ou
   `build/` peuvent contenir du travail manuel chez certains projets ;
   le verdict `benin` est un avis, pas une preuve de régénérabilité.
   Symétriquement, un ignoré `a_verifier` peut être un choix assumé :
   réserve, pas blocage.
4. **Pas de mode/type** : bit exécutable, symlink, sous-module, fichier
   vide vs absent hors `supprime` ne sont pas représentés ; deux arbres
   différant là-dessus ont la même empreinte.
5. **Casse** : doublons refusés à la casse près dans un manifeste, mais
   entre deux manifestes `a.py` → `A.py` apparaît comme retiré+ajouté
   (renommage probable si contenu identique), pas comme changement de
   casse nommé.
6. **Renommage probable ≠ renommage** : deux fichiers de même contenu
   peuvent produire un appariement trompeur ; l'appariement exige
   l'unicité des deux côtés, mais reste une inférence, jamais utilisée
   pour le verdict.
7. **Pas de métadonnées** : ni auteur, ni date, ni branche/commit de
   référence, ni signature. L'empreinte identifie un contenu déclaré,
   pas une provenance ; un gel réel devra lier ces informations hors
   empreinte ou versionner le domaine.
8. **Échelle non testée** : logique en mémoire, tri et comparaison en
   O(n log n) ; aucun test sur des dizaines de milliers d'entrées ni
   sur des chemins très longs.
