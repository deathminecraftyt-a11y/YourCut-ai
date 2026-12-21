# Contrat détection de redondances de script IA — prototype logique pure

> Prototype non câblé (`yourcut/catalogue/script_redundancy_sim/`), aucun
> code produit ne l'importe, aucun MCP, aucun statut de matrice promu.
> Analyse **déclarative** d'un script déjà segmenté par l'hôte :
> répétitions exactes/proches déclarées, segments et phrases trop longs,
> densité d'information déclarée. Aucune analyse linguistique réelle
> n'est prétendue ; confiance **« déclaré non vérifié »**
> (`declared_unverified`).

## Pourquoi une empreinte déclarée plutôt que le texte brut

Le texte brut n'est **pas accepté** (`text`, `raw_text`, `transcript` →
refus `raw_text_not_accepted`, valeur jamais renvoyée en écho). Une
empreinte normalisée déclarée par l'hôte (hexadécimal minuscule,
16–128 caractères, sans préfixe) suffit à détecter l'égalité exacte
sans exposer le contenu du script à ce contrat, sans fuite dans les
erreurs ou les journaux, et sans prétendre normaliser une langue que le
prototype ne connaît pas. La normalisation (casse, ponctuation,
accents…) et le calcul d'empreinte restent la responsabilité de l'hôte ;
une empreinte mal déclarée produit un résultat faux mais borné, jamais
une action. Les répétitions proches passent par des similarités par
paires déclarées par l'hôte, en **permille entier** (0–1000) : aucun
flottant ambigu, seuil exact et reproductible.

## Entrées (hôte seulement, formes fermées)

Requête : exactement `segments`, `similarities`, `policy`.

- **Segment** : `id` opaque (`[A-Za-z0-9][A-Za-z0-9_-]{0,63}`, toute
  valeur ressemblant à un chemin refusée), `order` entier strictement
  croissant, `word_count` exact (1–5000), `role` fermé (`intro`,
  `body`, `transition`, `recap`, `conclusion`, `call_to_action`,
  `quote`, `other`), `longest_sentence_words` (≤ `word_count`),
  `information_units` déclarées (0 ≤ unités ≤ mots) ; optionnels :
  `duration_ms` (validée, **non utilisée** dans le verdict — le pacing
  est une autre zone) et `fingerprint` normalisée. 1–200 segments,
  identifiants uniques.
- **Similarité** : `{a, b, similarity_permille}`, forme canonique
  obligatoire (`a` avant `b` dans l'ordre des segments), paire dans la
  fenêtre de comparaison, au plus 5000 paires. Paire dupliquée →
  `duplicate_similarity_pair` ; même paire, valeurs différentes
  (asymétrie/incohérence) → `conflicting_similarity_pair` ; forme
  inversée → `non_canonical_pair_order` ; hors fenêtre →
  `similarity_outside_window` ; segment inconnu, auto-paire : refus
  nommés. Empreintes identiques avec similarité déclarée ≠ 1000 →
  `fingerprint_similarity_conflict` (vérifié avant toute exemption).
- **Politique IA fermée** : `similarity_threshold_permille` (100–1000,
  borne incluse), `comparison_window` (1–50 positions),
  `max_segment_words`, `max_sentence_words` (≤ max segment, sinon
  `policy_incoherent`), `max_information_density_permille` (100–1000),
  `exempt_roles` (sous-ensemble sans doublon des rôles fermés).

Refus fail-closed, **sans résultat partiel et sans écho des valeurs ni
des noms de champs rejetés** : champ inconnu, chemin/URL, demande de
réécriture automatique (`auto_rewrite_forbidden`), de suppression
(`auto_delete_forbidden`) ou d'application (`auto_apply_forbidden`),
booléen déguisé en entier, flottant même intégral, chaîne numérique,
entier hors bornes, ordre non monotone, rôle inconnu, empreinte non
normalisée (majuscules/espaces), chaînes géantes bornées avant
balayage.

## Détection déterministe

- **Paire de redondance** : dans la fenêtre, similarité déclarée ≥ seuil,
  ou empreintes identiques (exact, 1000 ‰). La fenêtre gouverne aussi
  l'exact : un rappel lointain hors fenêtre n'est pas signalé (choix de
  politique). Si l'un des rôles est exempté (récapitulatif, citation…),
  la paire est comptée dans `exempt_pairs_skipped`, pas alertée.
  L'exemption ne masque **ni** longueur **ni** densité.
- **Groupes en liaison complète** : un segment ne rejoint un groupe que
  relié (≥ seuil) à *chaque* membre actuel — A-B et B-C sans A-C ne
  fusionnent jamais A, B, C (pas d'enchaînement trompeur). Glouton
  déterministe dans l'ordre des segments, pas optimal en théorie ;
  chaque arête reste visible comme alerte de paire, rien n'est perdu.
  Sévérité du groupe = maillon le plus faible.
- **Longueur** : `word_count > max_segment_words`,
  `longest_sentence_words > max_sentence_words`.
- **Densité** : `information_units × 1000 > max_density × word_count`
  (produits croisés entiers exacts ; le permille rapporté est un
  plancher, suffixé `_floor`).
- **Sévérité** calculée : similarité ≥ 980 ‰ `high`, ≥ 900 `medium`,
  sinon `low` ; longueur/densité ≥ 2× la limite `high`, ≥ 1,5×
  `medium`, sinon `low`.
- **Couverture** rapportée : segments sans empreinte, paires possibles
  dans la fenêtre, paires comparées (similarité déclarée ou empreinte
  identique, hors exemptées), paires exemptées sautées.

## Sortie : proposition seulement

`status: proposal_only`, `applied/auto_rewrite/auto_delete: false`,
`segments_designated_for_deletion: []`. Verdict `review_required` ou
`no_alert_on_declared_data` — **jamais « safe »** : l'absence d'alerte
ne vaut que sur les données déclarées, dans la fenêtre, au seuil
choisi, avec la couverture rapportée. Alertes bornées (100) et groupes
bornés (50), troncatures signalées avec totaux et nombre omis ;
compteurs par motif toujours complets. Recommandations de revue
humaine codées (`human_review_*`). Toute coupe future exige, hors
prototype : **plan exact + aperçu + approbation humaine**
(`future_cut_requires`). Idempotent, entrée jamais mutée.

## Preuves

Depuis `~/workspace/YourCut-ai` :

```
python3 -m unittest yourcut.catalogue.script_redundancy_sim.tests.test_script_redundancy -v
python3 -m py_compile yourcut/catalogue/script_redundancy_sim/*.py yourcut/catalogue/script_redundancy_sim/tests/*.py
python3 -m yourcut.catalogue.script_redundancy_sim
```

Résultats exacts consignés dans le rapport de mission. Critic-loop
adversariale appliquée : chaînes géantes bornées avant balayage,
troncature des groupes testée, répétition exacte hors fenêtre testée,
nom de champ inconnu jamais renvoyé en écho, densité par produits
croisés (pas le plancher), couverture explicite pour empêcher un faux
« aucun problème ».

## Limites / non-vérifiés

- Aucune vérité linguistique : empreintes, similarités, unités
  d'information et longueurs de phrase sont déclarées par l'hôte et non
  vérifiées ; une déclaration fausse donne un résultat faux borné.
- Le glouton de groupes est déterministe mais pas optimal ; les alertes
  de paires restent la source exhaustive des arêtes au seuil.
- Répétitions hors fenêtre et paires non déclarées (empreintes
  différentes, aucune similarité) sont invisibles par construction.
- Non câblé : pas d'interface, pas de MCP (un seul MCP Quantum, à la
  toute fin seulement), pas de média réel, pas de test sur appareil.
