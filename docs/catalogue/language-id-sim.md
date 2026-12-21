# Contrat identification de langue IA — prototype simulé

Zone exclusive : `yourcut/catalogue/language_id_sim/`
(`contract.py`, `fixtures.py`, `__init__.py`, `__main__.py`,
`test_language_id_sim.py`) + ce document.
Logique pure et déclarative : l'hôte déclare des segments et des
candidats langue déjà décrits ; le prototype applique un seuil et une
marge exacts et propose un routage. Aucun média réel lu ou analysé,
aucune langue réellement détectée, aucune identification de locuteur
ou de personne, aucun réseau, aucun branchement MCP/produit (le MCP
Quantum unique reste la toute dernière étape, hors zone), aucun
commit/push par cet agent. Aucun statut de matrice n'est promu par ce
prototype.

## Entrée déclarée par l'hôte (forme exacte, fail-closed)

`proposer_identification_langue(demande)` — toute clé inconnue ou
manquante est refusée (`champ_inconnu_ou_manquant`), sans résultat
partiel. Clés d'identité/biométrie (`speaker`, `locuteur`,
`voiceprint`, …) et de chemin/URL (`path`, `url`, …) refusées
nommément où qu'elles apparaissent
(`champ_identite_interdit`, `champ_chemin_interdit`).

- **Asset** : `asset_id` opaque uniquement
  (`[A-Za-z0-9][A-Za-z0-9_-]{2,127}`) ; `duree_ms` (≤ 24 h simulées)
  et/ou `longueur_texte_caracteres` (≤ 10 000 000) déclarées, requises
  dès qu'un segment du type correspondant existe
  (`borne_asset_manquante`), signalées si inutilisées.
- **Segments** (1 à 2 000) : `segment_id` opaque unique,
  `type_segment` fermé (`audio` en ms, `texte` en caractères),
  `debut`/`fin` entiers exacts `0 ≤ debut < fin ≤ borne déclarée`.
  Le contenu (texte ou audio) n'est **pas** accepté : seules les
  bornes déclarées. Chevauchement ou bornes dupliquées dans un même
  type refusés (`segments_chevauchants`) ; adjacence autorisée ;
  audio et texte ne se chevauchent pas entre types (unités
  différentes). `script_declare` optionnel, liste fermée
  (`Arab`, `Cyrl`, `Deva`, `Grek`, `Hang`, `Hans`, `Hant`, `Hebr`,
  `Hira`, `Jpan`, `Kana`, `Latn`, `Thai`).
- **Candidats** (1 à 16 par segment, langues uniques) : `langue` +
  `score` rationnel exact `{"numerateur", "denominateur"}` dans
  [0, 1], dénominateur ≤ 1 000 000. Flottants et booléens déguisés en
  nombres refusés pour toute décision (`flottant_ambigu_refuse`,
  `entier_exact_attendu`).
- **Langues** : liste fermée de 29 codes — `ar`, `de`, `el`, `en`,
  `en-GB`, `en-US`, `es`, `fa`, `fr`, `fr-BE`, `fr-CA`, `fr-FR`,
  `he`, `hi`, `it`, `ja`, `ko`, `nl`, `nl-BE`, `pl`, `pt`, `pt-BR`,
  `ru`, `th`, `tr`, `uk`, `ur`, `zh-Hans`, `zh-Hant`. Codes exacts,
  aucune normalisation silencieuse (`FR`, `fr_be`, `fr-CH` refusés,
  `langue_hors_liste`) ; `auto`/`und`/`unknown`/`inconnu` refusés
  (`langue_interdite`) : l'indéterminé est un état calculé, jamais
  une entrée. Les variantes régionales ne sont jamais fusionnées
  avec leur base (`fr` ≠ `fr-BE`, avertissement si concurrentes).
- **Modèle** optionnel : si référencé, `nom` sans chemin, `version`
  exacte `x.y.z` (`latest` refusé), `sha256` 64 hex minuscules,
  `licence_code` **et** `licence_poids` déclarées (`unknown`
  refusé). Rien n'est vérifié réellement : écho
  `verification: declare_non_verifie`. Modèle absent accepté mais
  signalé, jamais inventé.
- **Politique IA fermée**, aucun défaut implicite :
  `type_scores` (`probabilites` | `scores_non_normalises`),
  `candidats_exhaustifs` (booléen strict, seulement avec des
  probabilités), `seuil_confiance` rationnel dans (0, 1],
  `marge_minimale` rationnelle dans [0, 1), `politique_mixte`
  (`signaler_sans_forcer` | `retenir_si_marge_satisfaite` |
  `refuser_demande`), `politique_agregat` (`aucun` |
  `proportions_par_segment` | `proportions_ponderees`),
  `langue_attendue` et `langue_cible` optionnelles (liste fermée).
- **Sommes** : probabilités par segment ≤ 1, exactement 1 si
  exhaustives (`probabilites_somme_incoherente`).

## Décision déterministe

Par segment, candidats triés (score décroissant, code croissant à
égalité — le tri ne tranche jamais une égalité) :

- langue **retenue** seulement si score de tête ≥ seuil **et** écart
  au concurrent ≥ marge **et** pas d'égalité en tête ;
- si probabilités non exhaustives, la **masse non déclarée**
  (`1 − somme`) est un concurrent pour la marge : on ne retient pas
  une langue battue ou talonnée par l'inconnu
  (`masse_non_declaree_concurrente`) ;
- sinon **indéterminé** honnête avec raisons fermées
  (`seuil_non_atteint`, `marge_insuffisante`, `egalite_en_tete`,
  `mixte_sans_forcer`, `masse_non_declaree_concurrente`) ;
- segment **mixte** (≥ 2 candidats au seuil) : signalé sans forcer
  une langue unique par défaut ; rétention possible seulement sous
  la politique explicite `retenir_si_marge_satisfaite` ;
  `refuser_demande` refuse toute la demande sans partiel ;
- script déclaré incompatible avec le candidat de tête :
  avertissement + routage revue humaine, décision inchangée ;
- écart avec `langue_attendue` : avertissement, jamais de forçage.

**Agrégat projet** seulement si politique explicite ≠ `aucun` :
proportions exactes (rationnels réduits) par langue retenue +
`indetermine`, somme exactement 1 ; en pondéré, par type de segment
(ms et caractères jamais mélangés dans un dénominateur).

## Sortie : proposition seulement

`statut: proposition_seulement`, `execution: aucune`,
`confiance: declare_non_verifie`. Routage proposé fermé par segment
et en résumé global : `transcription` (audio retenu), `traduction`
(texte retenu ≠ `langue_cible`), `conserver_sans_traduction`,
`revue_humaine` (indéterminé, mixte non forcé ou script
incompatible). Jamais exécuté, aucun texte inventé, aucun segment
supprimé (tous les segments d'entrée sont dans la sortie, dans
l'ordre d'entrée). Avertissements à codes fermés, tronqués à 32 avec
`avertissements_total` réel et `avertissements_tronques`. Entrée JSON
≤ 1 000 000 octets, imbrication bornée. Idempotent et sans mutation
de l'entrée ; sortie JSON-sérialisable, rationnels en objets
`numerateur`/`denominateur` réduits.

## Preuves

Depuis la racine du dépôt :

```bash
python3 -m py_compile yourcut/catalogue/language_id_sim/*.py
python3 -m unittest yourcut.catalogue.language_id_sim.test_language_id_sim -v
python3 -m yourcut.catalogue.language_id_sim
```

Résultats et failles critic-loop corrigées : voir le rapport de
l'agent (tests rejouables ci-dessus).

## Limites / non-vérifiés explicites

- Aucun média réel, aucun modèle exécuté : les scores sont déclarés
  par l'hôte et non vérifiés ; ce prototype ne prouve aucune qualité
  de détection de langue.
- Langues couvertes limitées aux 29 codes ci-dessus ; toute extension
  exige une décision explicite (variantes régionales comprises) et
  une table script/langue relue.
- Aucun branchement produit/MCP, aucune transcription ni traduction
  exécutée : le routage est une proposition pour l'hôte.
- Licences et SHA du modèle sont déclarés, pas vérifiés ; la
  compatibilité script/langue est déclarative et simplifiée
  (translittérations légitimes routées en revue humaine).
