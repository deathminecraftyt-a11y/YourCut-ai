# Contrat colorisation IA — prototype pur (`colorize_sim`)

Ligne 648 de la matrice 1320 (« Colorisation de vidéos en noir et
blanc », statut `moteur_separe`, outil visé `yourcut.ai.colorize_bw`).
Ce prototype est de la **logique pure** : aucun modèle réel, aucun
poids téléchargé ou lu, aucun média lu, aucun outil MCP exposé, aucun
rendu. Il définit ce qu'une IA doit fournir et prouver avant qu'un
moteur de colorisation en processus séparé soit branché.

Code : `yourcut/catalogue/colorize_sim/contract.py`
Tests : `yourcut/catalogue/colorize_sim/test_contract.py`

## Flux en deux temps (fail-closed)

1. `create_preview(request)` — valide tout, calcule les statistiques
   de sortie sur un échantillon synthétique borné fourni par
   l'appelant (`[luma, chroma_u, chroma_v]` par pixel, max
   256×256 et 16 384 pixels), enregistre un aperçu à usage unique
   (max 64 en attente, thread-safe).
2. `build_apply_plan(request)` — exige `preview_id` connu et
   `preview_reviewed is True`, identité strictement identique à
   l'aperçu (asset, frames, déclarations source, modèle+licence,
   paramètres ; licence re-jugée). Dès la revue déclarée, l'aperçu
   est consommé, que l'application réussisse ou soit refusée. Sans
   aperçu : refus. Le résultat est un **plan**
   (`model_executed: False`, `render_executed: False`,
   `human_approval_required: True`), jamais un rendu.

Clés fermées partout, aucun défaut implicite : clé manquante ou
inconnue = refus. Normalisation (arrondi 6 décimales) avant bornes et
calcul : ce qui est prévisualisé est exactement ce qui serait appliqué.

## Licence du modèle

Allowlist SPDX permissive uniquement : `Apache-2.0`, `MIT`,
`BSD-2-Clause`, `BSD-3-Clause`, `ISC`, `CC0-1.0`. GPL/AGPL,
non-commercial (fréquent chez les modèles de colorisation de
recherche), propriétaire et inconnu sont refusés. Exigés aussi :
`licence_verified is True`, `commercial_output_allowed is True`
(monétisation des vidéos YourCut), poids épinglés par SHA-256 hex
64 minuscule (jamais « latest »), `weights_bundled is False`
(poids hors dépôt), `execution_mode = "separate_process_local"`
(cloud refusé : le média ne part pas), attribution bornée si la
licence l'exige (et `null` sinon). Le SHA-256 est une déclaration
épinglée : ce prototype ne lit aucun poids, la confrontation au
fichier réel appartient au moteur séparé.

## Source et éthique

Déclarations obligatoires, toutes fail-closed :
`source_grayscale_confirmed`, `source_rights_confirmed` (droits sur
l'archive), `interpretation_acknowledged` (les couleurs produites
sont une interprétation du modèle, pas les couleurs historiques
réelles — avertissement `colors_are_interpretation_not_history`
systématique), et `source_mean_saturation` mesurée déclarée dans
[0, 1], épinglée dans l'identité de l'aperçu. **Limite assumée** :
ce prototype ne lit aucun média, il ne peut pas vérifier cette
mesure ni les déclarations ; c'est la QA sur clip réel qui devra le
faire. Paramètres éthiques obligatoires : `preserve_luma is True`
(la colorisation ajoute de la chroma, elle ne réécrit pas la luma de
l'original) et `disclosure_label is True` (sortie étiquetée
« colorisé par IA », jamais présentée comme les couleurs d'origine).

## Paramètres bornés

| Paramètre | Bornes |
|---|---|
| `strength` | [0.1, 1.0] |
| `saturation` | [0, 1.5] |
| `temperature` | [-0.2, 0.2] |
| `era_hint` | `unknown`, `pre_1920`, `1920s_1940s`, `1950s_1970s`, `modern` |
| `output_colorspace` | `rec709`, `srgb` |
| `preserve_luma`, `disclosure_label` | `true` uniquement |

Frames : entiers dans [0, 10 000 000], plage ≤ 1 000 000.
Booléens refusés comme nombres, NaN/Inf refusés, entiers énormes
refusés proprement (pas de crash).

## Modèle de référence (simplifié, documenté)

Sur la chroma **déclarée** par l'appelant (prédiction supposée du
futur moteur) :

- `u' = clip(u * strength * saturation - temperature * 0.05)`
- `v' = clip(v * strength * saturation + temperature * 0.10)`
- clip dans [-0.5, 0.5], luma inchangée par construction
  (`max_luma_error = 0.0` par définition ici, **pas une mesure** ;
  le moteur réel devra la mesurer).
- Hors-gamut estimé par conversion YCbCr → RGB BT.709
  (R = Y + 1.5748·Cr, G = Y − 0.1873·Cb − 0.4681·Cr,
  B = Y + 1.8556·Cb), avant tout écrêtage RGB.
- `saturation = 0` avec `temperature ≠ 0` laisse une teinte chaude/
  froide : c'est le comportement documenté, pas un bug.
- Aucune sémantique (peau, ciel, végétation), aucune cohérence
  temporelle : un aperçu multi-frames émet
  `temporal_coherence_unverified`.

Statistiques d'aperçu : `mean_chroma`, `max_chroma`,
`clipped_fraction`, `out_of_gamut_fraction`, `crushed_fraction`
(luma ≤ 0.01 ou ≥ 0.99), `mean_luma`, `max_luma_error`,
`pixel_count`, plus `sample_sha256` de l'échantillon.

## Gates d'application (statistiques brutes, dans cet ordre)

1. `source_already_color` — saturation source déclarée > 0.05 :
   déjà en couleur, coloriser détruirait l'original.
2. `output_still_gray` — chroma moyenne < 0.01 : rien n'est fait.
3. `output_garish` — chroma moyenne > 0.45 : saturation criarde.
4. `source_crushed` — noirs/blancs bouchés > 90 % : presque aucun
   détail à coloriser (jugé avant l'écrêtage : toute chroma à luma
   0/1 sort du gamut, le diagnostic utile est la source).
5. `chroma_clipped` — chroma écrêtée > 20 % des pixels.
6. `out_of_gamut` — hors-gamut RGB > 20 % des pixels.

Avertissements d'aperçu (non bloquants) : source déjà en couleur,
sortie encore grise, chroma élevée, hors-gamut présent, source
majoritairement bouchée, époque inconnue, cohérence temporelle non
vérifiée, interprétation non historique, attribution à afficher.

## Limites assumées / non-vérifiés

- Aucun modèle de colorisation réel choisi, aucune licence réelle
  vérifiée, aucun poids confronté à son SHA-256.
- Déclarations source (N&B, saturation, droits) non vérifiables en
  logique pure ; échantillon synthétique, pas un clip réel.
- Cohérence temporelle, qualité sémantique (peau/ciel), flicker :
  non prouvés, relèvent du moteur séparé et d'une QA sur clip réel.
- `preview_id` séquentiel + préfixe de hash : registre en mémoire
  d'une seule instance, pas un jeton d'authentification ; ne pas
  l'exposer tel quel en MCP.
- Aucune intégration noyau/MCP (le MCP vient en dernier), aucun
  commit/push dans cette tâche.

## Preuves

```
python3 -m unittest yourcut.catalogue.colorize_sim.test_contract -v
Ran 25 tests in 0.032s — OK
```

Couverture : chemin aperçu→plan, allowlist et gates licence,
déclarations source, bornes paramètres (dont booléen/NaN/Inf/entier
énorme), validation échantillon, les six gates d'application,
fail-closed (sans aperçu, non revu, usage unique, dérive
paramètres/licence consommant l'aperçu, plafond d'aperçus), frames.
