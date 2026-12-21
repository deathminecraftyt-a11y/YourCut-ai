# Événements audio déclarés — contrat de sortie IA (prototype)

Prototype logique pure YourCut AI by Quantum, zone
`yourcut/catalogue/audio_event_sim/`. Aucun statut de la matrice 1320
n'est promu par ce document.

## Périmètre strict

Ce prototype ne détecte rien : aucun fichier lu, aucun audio réel,
aucun moteur. Il définit uniquement le contrat déclaratif par lequel
un futur moteur séparé (ou une simulation) transmet des événements
**déjà détectés**, et par lequel une IA demande une sélection fermée
de ces événements. La sortie est une **proposition de revue**, jamais
une action : aucun marqueur appliqué, aucune coupe, aucun segment
désigné pour suppression automatique.

Hors périmètre (zones déjà couvertes ailleurs, non dupliquées) :
analyse audio générale, scènes/silences, beat-sync, diarisation,
transcription, émotions, séparation de stems, restauration dialogue.
Ici : pas d'émotion, pas d'identité, pas de transcription, pas de
chemin, pas de secret.

Vocabulaire fermé des types d'événements :

`applaudissements`, `rires_collectifs`, `musique`, `parole`,
`silence`, `alarme_sonnerie_declaree`.

## Représentation exacte

Tous les temps (secondes) et confiances sont des rationnels canoniques
`{"num": int, "den": int}` : `den > 0`, fraction réduite, zéro écrit
`0/1`, `|num| ≤ 10^9`, `den ≤ 10^6`. Flottants et booléens déguisés
en entiers sont refusés. Aucun arrondi n'a lieu dans tout le contrat.

## Entrée hôte (seule source)

Objet exact, aucun champ inconnu ou interdit
(`chemin`, `identite`, `emotion`, `transcription`, `locuteur`,
`supprimer`, `secret`, … → refus `champ_interdit`) :

| Champ | Contrat |
|---|---|
| `asset_id` | identifiant opaque `[A-Za-z0-9_-]{1,64}` (aucun séparateur de chemin) |
| `duree` | rationnel, `0 < duree ≤ 86400` s |
| `candidats` | liste de 0 à 500 candidats |
| `modele` | `null`, ou objet exact ci-dessous |

Candidat exact : `id` opaque unique, `type` du vocabulaire fermé,
`debut`/`fin` rationnels avec `0 ≤ debut < fin ≤ duree`,
`confiance` rationnelle dans `[0, 1]`, `origine` explicite
`simulee` ou `declaree`. Doublon d'`id` ou doublon exact
(type/début/fin/confiance/origine) : refus nommé.

Modèle référencé (déclaré, jamais vérifié par ce prototype) : objet
exact `identifiant` opaque, `version`, `sha256` (64 hex minuscules),
`licence_code` et `licence_poids` (identifiants type SPDX, ASCII sans
espace). Un modèle partiel est refusé. La confiance de chaque
événement reste étiquetée `declaree_non_verifiee` dans la sortie.

## Demande IA fermée

Objet exact, tous champs requis :

| Champ | Contrat |
|---|---|
| `types_inclus` | liste non vide, sans doublon, sous-ensemble du vocabulaire fermé |
| `confiance_minimale` | rationnel dans `[0, 1]` (borne inclusive) |
| `duree_min_par_evenement` / `duree_max_par_evenement` | rationnels, `0 ≤ min ≤ max`, `max ≤ 86400` (bornes inclusives) |
| `politique_chevauchements` | `signaler`, `refuser` ou `resoudre_confiance` |
| `fusion` | `null` (aucune fusion) ou `{"ecart_max": rationnel ∈ [0, 86400]}` |
| `limite_resultats` | entier dans `[1, 500]` (booléen refusé) |

Tout écart au contrat lève `RefusContrat` avec un `code` nommé
(ex. `evenement_hors_duree`, `confiance_hors_bornes`,
`candidat_doublon_exact`, `champ_interdit`) et **aucun résultat
partiel** n'est produit.

## Traitement déterministe

Ordre documenté : validation → filtres → fusion (si demandée) →
chevauchements → tri → troncature d'affichage.

1. **Filtres comptés par motif.** Chaque candidat écarté compte une
   fois, premier motif dans cet ordre : `type_non_inclus`,
   `confiance_insuffisante`, `duree_trop_courte`,
   `duree_trop_longue`.
2. **Fusion seulement si explicitement demandée**, même type
   uniquement, quand l'écart entre événements (triés) est
   `≤ ecart_max` ; fusion transitive (une chaîne A–B–C fusionne en
   entier). L'événement fusionné couvre `[min debut, max fin]`, sa
   confiance est le **minimum exact** des sources, ses `sources` et
   `origines` sont listées, son id `fusion:N` ne peut pas entrer en
   collision avec un id candidat (le `:` y est interdit). Si la durée
   fusionnée dépasse `duree_max_par_evenement`, avertissement
   `fusion_depasse_duree_max` (pas de perte silencieuse, pas de
   re-filtrage caché).
3. **Chevauchements** : deux événements se chevauchent si leurs
   intervalles se recouvrent strictement (des bornes qui se touchent
   ne comptent pas). Politiques :
   - `signaler` : tout est conservé, paires listées (100 max,
     `total_paires` exact, `tronque` signalé) ;
   - `refuser` : refus `chevauchement_refuse`, aucun partiel ;
   - `resoudre_confiance` : glouton déterministe par confiance
     décroissante (puis début/fin/type/id) ; les écartés sont listés
     (`ids_ecartes_chevauchement`, total exact, tronqué à 100).
     Aucune optimalité de couverture n'est revendiquée.
4. **Couverture exacte** recalculée par type inclus (union des
   intervalles, sans double compte) et au total, avec ratio exact
   sur la durée de l'asset. Elle porte sur l'ensemble retenu
   **avant** troncature d'affichage, pour que les totaux restent
   justes ; la troncature est signalée (`omis_troncature`,
   avertissement `resultats_tronques`).

Avertissements bornés (code, total exact, 20 exemples max, drapeau
`tronque`) : `chevauchements_signales`,
`evenements_ecartes_chevauchement`, `fusion_depasse_duree_max`,
`confiance_nulle_retenue`, `resultats_tronques`,
`origine_declaree_sans_modele`,
`modele_reference_sans_origine_declaree`.

Le traitement est idempotent, ne mute ni l'entrée hôte ni la demande,
et le résultat est indépendant de l'ordre des candidats.

## Sortie : proposition seulement

`statut: "proposition_non_appliquee"`, événements retenus triés
(début, fin, type, id) avec confiance `declaree_non_verifiee`,
compteurs complets, couverture, avertissements, marqueurs proposés
(`applique: false`, uniquement pour les événements retournés),
aperçu de manifeste (`rendu: false`, `applique: false`, total et
troncature signalés), recommandations de revue fermées, et
`suppression_automatique: false`. Une insertion future exigerait
`plan_exact` + `apercu` + `approbation_humaine` : ce prototype ne
l'autorise pas (`insertion_future.autorisee: false`).

## Preuves

Depuis `~/workspace/YourCut-ai` :

```bash
python3 -m unittest yourcut.catalogue.audio_event_sim.tests.test_audio_event_sim -v
python3 -m py_compile yourcut/catalogue/audio_event_sim/contrat.py \
  yourcut/catalogue/audio_event_sim/__init__.py \
  yourcut/catalogue/audio_event_sim/__main__.py \
  yourcut/catalogue/audio_event_sim/tests/test_audio_event_sim.py
python3 -m yourcut.catalogue.audio_event_sim   # démo simulée rejouable
```

## Limites et non-vérifiés

- Aucun moteur de détection, aucun audio, aucune précision mesurée :
  la confiance et le modèle sont déclarés, jamais vérifiés.
- Licences du modèle seulement déclarées au format SPDX ; aucune
  vérification juridique ni de correspondance SHA/poids.
- Résolution de chevauchements gloutonne, non optimale.
- Bornes choisies pour un prototype (500 candidats, 24 h) ; à
  revalider avant tout branchement produit ou MCP (dernière étape,
  hors de cette zone).
