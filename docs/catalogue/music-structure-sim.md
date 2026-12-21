# Structure musicale déclarative IA — prototype pur

Zone : `yourcut/catalogue/music_structure_sim/` (`contract.py`,
`__init__.py`, `__main__.py`, `tests/`). Logique pure, aucun
branchement moteur, aucun MCP, aucun statut de matrice promu.

## Périmètre (et non-périmètre)

Le prototype raisonne uniquement sur une structure musicale **déjà
décrite par l'hôte** : sections `intro / couplet / refrain / pont /
outro`, bornes exactes, énergie et confiance déclarées, tempo et
tonalité déclarés optionnels, licence déclarée.

Il ne fait **pas** : analyse d'audio réel, lecture de fichier ou de
chemin, détection de structure, identification d'œuvre ou d'artiste,
coupe appliquée, suppression de section. Il ne duplique pas les zones
voisines (analyse audio générale, beat-sync, génération
musique/effets, séparation stems, événements audio, marqueurs/
chapitres). Toute confiance est marquée `declare_non_verifie`.

## Contrat fail-closed

Schémas versionnés : `yourcut.music-structure.host/1` (entrée hôte),
`yourcut.music-structure.request/1` (demande IA),
`yourcut.music-structure.proposal/1` (sortie). Clés inconnues
refusées partout ; les champs dangereux sont refusés **nommément**
avant le refus générique : `auto_cut`/`apply` →
`auto_cut_forbidden`, `delete_sections` → `auto_delete_forbidden`,
`artist`/`title`/`identify_work` → `identification_forbidden`,
`path`/`audio_path`/`url` → `path_forbidden`, `secret`/`token` →
`secret_forbidden`.

Exactitude : rationnels exacts `{"num", "den"}` canoniques (réduits,
dénominateur > 0) ou entiers exacts ; flottants refusés
(`float_not_exact`), booléens déguisés refusés (`bool_not_number`),
aucun float en sortie.

Entrée hôte : `asset_id` opaque (regex stricte, aucun chemin),
`duration` ∈ (0, 4 h], `licence` requise dans l'ensemble fermé
`libre / domaine_public / sous_licence / inconnue`, `tempo_bpm`
optionnel ∈ [20, 300], `key` optionnelle parmi 24 tonalités fermées
(`do_majeur` … `si_mineur`), 1 à 64 sections ordonnées, non
chevauchantes, dans la durée, ids uniques, énergie et confiance
rationnelles dans [0, 1]. Chevauchement, inversion, hors-durée,
doublon, désordre : refus nommés, aucun résultat partiel.

Demande IA : `usage` fermé (`montage_court / fond /
coupe_candidate`), `target_duration` optionnelle exacte,
`preferred_types` fermés sans doublon, `edge_margin` (écart minimal
aux bords) ∈ [0, durée/2], `max_candidates` ∈ [1, 32] (défaut 16).

## Calculs déterministes

- **Manifeste** : sections écho canonique, durée couverte, ratio de
  couverture, trous (tête/milieu/queue, listés avec totaux et
  troncature signalée), durée et nombre par type (5 types toujours).
- **Points de coupe candidats** : aux frontières déclarées
  uniquement (début/fin de section, hors 0 et durée ; une frontière
  partagée = un seul candidat ; autour d'un trou, deux candidats à un
  seul côté). Exclusion si plus près qu'`edge_margin` d'un bord
  (comptée dans `excluded_edge`, `boundaries_total` = total avant
  marge). Score recalculé et décomposé en sortie :
  `1/2·confiance_moyenne + 3/10·poids_type_moyen + 1/5·delta_énergie`
  (poids : refrain 1, pont 4/5, couplet 3/5, intro/outro 1/2), donc
  toujours dans [0, 1]. Tri score décroissant puis temps croissant,
  troncature à `max_candidates` avec `total/returned/truncated`.
- **Sélection bornée** : classement déterministe (types préférés
  d'abord ; puis énergie décroissante en `montage_court`, croissante
  en `fond`, confiance en `coupe_candidate` ; puis confiance, début,
  id). Avec durée cible : glouton qui n'ajoute une section que si le
  total reste ≤ cible — jamais de dépassement silencieux ; écart
  (`shortfall`), sections non retenues et cible supérieure à la durée
  sont signalés en avertissements. Sortie en ordre chronologique
  avec rang. « Non retenue » ne signifie jamais « à supprimer ».
- **Avertissements triés** (structure/licence déclarées non
  vérifiées toujours présentes, licence inconnue, trous, couverture
  partielle, confiance faible < 1/2, sections < 1 s, types préférés
  absents, candidats exclus/tronqués, cible non atteinte…) et
  **recommandations de revue bornées** (≤ 8, priorisées).

Sortie : `statut: proposition_seulement`, `applied: false`,
`auto_cut: false`, chaque candidat `applied: false`,
`etape_suivante: plan_exact_apercu_approbation_humaine_requis`. Une
coupe future exigerait plan exact + aperçu + approbation humaine,
hors prototype. Idempotence et non-mutation des entrées testées.

## Preuves

Depuis `~/workspace/YourCut-ai` :

```bash
python3 -m unittest yourcut.catalogue.music_structure_sim.tests.test_music_structure_sim -v
python3 -m py_compile yourcut/catalogue/music_structure_sim/contract.py yourcut/catalogue/music_structure_sim/__init__.py yourcut/catalogue/music_structure_sim/__main__.py yourcut/catalogue/music_structure_sim/tests/test_music_structure_sim.py
python3 -m yourcut.catalogue.music_structure_sim
```

## Limites assumées / non vérifiés

- La structure, l'énergie, la confiance, le tempo, la tonalité et la
  licence sont déclarés par l'hôte : le prototype ne peut pas vérifier
  qu'ils correspondent à l'audio réel (aucun audio lu, par design).
- Licence `inconnue` : la proposition est émise avec avertissement et
  revue prioritaire, car rien n'est appliqué ; le blocage éventuel
  appartient à l'étape d'approbation humaine future.
- Sélection gloutonne : une section préférée trop grande pour la
  cible peut être écartée au profit de sections plus petites ; c'est
  signalé, pas optimal au sens combinatoire.
- Poids de type et coefficients du score : choix de prototype
  documentés, non calibrés sur de la musique réelle.
- Aucun branchement produit/MCP, aucune promotion de statut matrice.
