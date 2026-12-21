# QC chapitres IA — prototype logique pure

Zone : `yourcut/catalogue/chapter_qc_sim/` (`qc.py`, `fixtures.py`,
`__main__.py`, `tests/test_chapter_qc.py`). Aucun média lu, aucun
fichier ouvert, aucune publication ni modification : la sortie est
une **proposition de revue seulement** (`applied=false`,
`published=false`, `action="proposition_revue_seulement"`).

Distinct des zones voisines : `marqueurs_chapitres_sim` déclare et
exporte des marqueurs/chapitres ; ici on **contrôle** une liste de
chapitres déjà décrite, contre des règles QC explicitement
déclarées par l'appelant. Aucune règle de plateforme n'est codée
en dur : les seuils viennent de la requête et restent **à
revalider** contre les règles réelles de chaque plateforme avant
tout usage produit.

## Entrée (`yourcut.chapter-qc/1`, schéma fermé)

- `duree_totale` : rationnel exact `{"num","den"}` (secondes),
  `0 < durée ≤ 43200`. Jamais de flottant.
- `regles` (toutes requises, aucun défaut inventé) :
  `duree_min_chapitre`, `duree_max_chapitre` (rationnels > 0,
  min ≤ max), `couverture_min` (fraction 0..1),
  `debut_zero_requis` (booléen exact), `titre_max_caracteres`
  (1..200), `nombre_min_chapitres` (1..500).
- `chapitres` : 1..500 entrées, chacune `debut` rationnel exact,
  `fin` optionnelle, et **exactement un** de `titre` (texte borné
  ≤ 200 caractères, jamais échoé) ou `titre_metriques`
  (`caracteres` requis, `mots` optionnel ≤ caracteres).

## Refus nommés (fail-closed, jamais corrigés en silence)

Champ inconnu, champ manquant, schéma invalide ; chemins
(`path`/`chemin`/`file`/`fichier`/`url`/`uri` →
`chemin_interdit`), publication automatique
(`publication_automatique_interdite`), modification automatique
(`modification_automatique_interdite`) où qu'ils apparaissent,
même à `false` ; booléens déguisés en entiers, flottants (même
`30.0`), chaînes numériques ; débuts non strictement croissants
(`ordre_invalide`, jamais retriés), début doublon y compris en
fraction non réduite (`debut_doublon`), chevauchement par fin
explicite, début/fin hors durée, `fin ≤ debut` ; titre vide, sans
texte significatif après normalisation, caractères de
contrôle/format/bidirectionnels (ZWJ/ZWNJ autorisés) ; métriques
incohérentes ; règles incohérentes ; bornes dépassées. Les
erreurs ne contiennent que des codes, indices et noms de champs —
**jamais le texte d'un titre**.

## Calculs exacts et verdict

Fins effectives : fin explicite, sinon début du chapitre suivant,
sinon durée totale. Durées, trous (avant le premier, entre fin
explicite et début suivant, après fin explicite du dernier) et
couverture sont des fractions réduites exactes — aucun arrondi.

Constats (écarts, pas des refus) : `nombre_chapitres_insuffisant`,
`premier_chapitre_pas_a_zero`, `couverture_insuffisante`,
`trou_couverture` (seulement si la couverture déclarée n'est pas
atteinte ; les trous sont toujours listés dans `trous`),
`chapitre_trop_court`, `chapitre_trop_long`, `titre_trop_long`,
`titre_espaces_bords`, `titre_doublon` (indices seulement).

Doublons de titres : normalisation **mécanique déclarée** — NFC,
`casefold`, retrait ZWJ/ZWNJ, ponctuation/symboles → espaces,
espaces réduits. Les accents ne sont pas retirés (« café » ≠
« cafe ») ; aucune analyse linguistique n'est prétendue. Avec des
titres en métriques, ce contrôle est impossible :
`controles_non_verifiables=["titres_doublons_metriques"]` et
`verdict_complet=false`, le verdict ne portant que sur les
contrôles vérifiables.

Verdict calculé : `conforme_a_revue` si aucun constat, sinon
`a_revoir`. Constats et trous listés bornés à 100, avec
`constats_total`/`trous_total` et drapeaux de troncature ; le
verdict est calculé sur la liste complète, avant troncature.
Fonction pure : idempotente, entrée jamais mutée.

## Preuves

```
cd ~/workspace/YourCut-ai
python3 -m unittest yourcut.catalogue.chapter_qc_sim.tests.test_chapter_qc -v
python3 -m py_compile yourcut/catalogue/chapter_qc_sim/*.py \
    yourcut/catalogue/chapter_qc_sim/tests/*.py
python3 -m yourcut.catalogue.chapter_qc_sim
```

## Limites / non-vérifiés

- Règles réelles des plateformes (nombre minimal de chapitres,
  durée minimale, premier chapitre à 0, longueur de titre) **non
  vérifiées** : à revalider avant tout branchement ; ce prototype
  n'applique que les règles déclarées dans la requête.
- `caracteres` compte les points de code après NFC, pas les
  graphèmes ; `mots` (texte) = jetons séparés par des espaces.
- Un titre composé uniquement d'emoji/symboles est refusé
  (`titre_sans_texte`) : choix fail-closed assumé.
- Aucun statut de la matrice 1320 n'est promu par ce prototype.
