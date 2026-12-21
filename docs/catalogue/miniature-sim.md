# Prototype — Contrat miniature / thumbnail IA simulé

Date : 2026-12-21. Zone exclusive : ce document +
`yourcut/catalogue/miniature_sim/` (`contract.py`, `fixtures.py`,
`__init__.py`, `tests/test_miniature.py`).
**Simulation logique pure, aucun câblage produit, aucun commit/push** :
pas de génération d'image, pas de rendu, pas d'accès fichier/réseau,
pas de plateforme. Le MCP reste la dernière étape ; rien ici ne le
touche.

## Objet

Valider une proposition de miniature *déclarative* (image référencée,
blocs de texte, couleurs, licence, origine) avant qu'un vrai moteur de
rendu/génération et de vraies plateformes ne soient branchés. Le
contrat contrôle la cohérence des déclarations et recalcule ce qui
peut l'être ; il ne prouve ni le rendu, ni la licence réelle, ni
l'acceptation par une plateforme.

## Règles contrôlées

1. **Texte borné** : ≤ 3 blocs, ≤ 40 caractères/bloc, ≤ 60 caractères
   et ≤ 8 mots au total, ≤ 3 lignes/bloc, texte non vide ; police entre
   8 % et 45 % de la hauteur du canevas ; encombrement *estimé*
   (0,62 × corps par caractère, 1,2 × corps par ligne) devant tenir
   dans la bbox (`TEXT_OVERFLOWS_BBOX_ESTIMATE` — estimation, pas un
   rendu) ; caractères de contrôle/bidi/invisibles refusés
   (`DECEPTIVE_CHARACTERS`) ; tout-capitales en avertissement.
2. **Contraste mesuré** : ratio WCAG *recalculé* depuis la couleur du
   texte et la couleur de fond échantillonnée déclarée, avec ≥ 100
   échantillons exigés (`CONTRAST_UNMEASURED` sinon) ; seuil strict
   4,5:1 sans arrondi de complaisance (`CONTRAST_INSUFFICIENT`,
   ex. `#777777` sur blanc ≈ 4,48:1 échoue) ; un ratio déclaré qui
   contredit le recalcul de plus de 0,05 est refusé
   (`CONTRAST_DECLARED_MISMATCH`) — le déclaré n'est jamais cru seul.
   Couleurs `#RGB`/`#RRGGBB` uniquement, alpha refusée.
3. **Zone sûre** : chaque bbox entièrement dans la marge de 5 % sur
   chaque bord (`TEXT_OUTSIDE_SAFE_ZONE`), hors zones réservées
   déclarées type badge de durée (`TEXT_IN_RESERVED_ZONE`), sans
   chevauchement entre blocs (`TEXT_BLOCKS_OVERLAP`).
4. **`asset_id` seulement** : image de fond, preuve de licence et
   aperçu référencés par identifiant opaque `[A-Za-z0-9_-]` ≤ 128.
   Chemin, URL, `data:`, nom de fichier avec extension = erreur
   structurelle. Aucun octet d'image n'entre dans le contrat.
5. **Refus de principe** : texte trompeur déclaré
   (`MISLEADING_TEXT_DECLARED`) ; licence d'image inconnue/non
   reconnue — `None`, vide, `unknown`, `proprietary`, `cc_by_nc`… —
   (`IMAGE_LICENSE_UNKNOWN`, licences admises : `own_work`, `cc0`,
   `cc_by`, `cc_by_sa`, `licensed_stock`,
   `ai_generated_terms_accepted`) ; licence sans `asset_id` de preuve
   (`LICENSE_EVIDENCE_MISSING`) ; CC-BY(-SA) sans attribution
   (`LICENSE_ATTRIBUTION_MISSING`) ; origine inconnue
   (`IMAGE_ORIGIN_UNKNOWN`) ; image IA sans divulgation déclarée
   (`AI_DISCLOSURE_MISSING`).
6. **Aperçu obligatoire, jamais de publication automatique** : une
   proposition conforme n'aboutit qu'à `PREVIEW_REQUIRED`.
   `confirm_preview(...)` exige confirmation humaine + `preview_asset_id`
   opaque + empreinte SHA-256 du contenu exact prévisualisé, et
   **ré-évalue** la proposition (un rapport forgé ou périmé ne suffit
   pas) ; résultat maximal `APPROVED_FOR_MANUAL_USE`.
   `request_auto_publish=True` est un refus
   (`AUTO_PUBLISH_FORBIDDEN`), `auto_publish` vaut toujours `False`,
   et aucune fonction publish/upload/post n'est exportée (testé).

Frontière erreurs/violations : modèle structurellement invalide
(types, booléen comme nombre, NaN/infini, couleur illisible/alpha,
`asset_id` chemin/URL, `block_id` en double, canevas hors
[320–3840]×[180–3840]) → `ValueError`/`TypeError`. Modèle valide mais
non conforme → `MiniatureReport(passed=False, status="BLOCKED", …)`,
violations triées de façon déterministe (code, sujet, détail).

## Fixtures déterministes (`fixtures.py`)

- `valid_proposal()` : 1280×720, « Il danse enfin ! » blanc sur fond
  échantillonné `#1D4ED8` (contraste recalculé 6,70:1), zone sûre,
  licence `own_work` prouvée, origine IA divulguée, zone réservée
  badge → `PREVIEW_REQUIRED`.
- `broken_proposal()` : texte trompeur déclaré + publication auto
  demandée + licence inconnue + IA non divulguée + contraste faible +
  hors zone sûre + texte trop long → `BLOCKED` avec 9 codes :
  `AI_DISCLOSURE_MISSING`, `AUTO_PUBLISH_FORBIDDEN`,
  `CONTRAST_INSUFFICIENT`, `IMAGE_LICENSE_UNKNOWN`,
  `MISLEADING_TEXT_DECLARED`, `TEXT_OUTSIDE_SAFE_ZONE`,
  `TEXT_OVERFLOWS_BBOX_ESTIMATE`, `TEXT_TOO_LONG_BLOCK`,
  `TOO_MANY_WORDS`.

## Preuves (exécution réelle, 2026-12-21)

```
$ python3 -m unittest yourcut.catalogue.miniature_sim.tests.test_miniature
........................................
Ran 40 tests in 0.007s
OK
valid  PREVIEW_REQUIRED min_contrast 6.7 auto False
broken BLOCKED [9 codes ci-dessus]
white/#1D4ED8 6.7
```

Tests majoritairement négatifs : chaque refus ci-dessus, aperçu sans
humain / périmé / empreinte fausse / sur proposition bloquée / rapport
forgé / drapeau auto-publication basculé après évaluation, `asset_id`
chemin-URL-fichier-`data:`, alpha, booléen-comme-nombre, NaN.

Passe critique (critic-loop) : la première version faisait confiance
au rapport passé à `confirm_preview` — un rapport forgé
`passed=True` sur proposition cassée, ou `request_auto_publish`
basculé après évaluation, auraient été approuvés. Corrigé par
ré-évaluation systématique + empreinte étendue (ratio déclaré et
drapeau auto-publication inclus), avec 2 tests de non-régression.

## Non vérifiés (explicitement)

- **Rendu réel** : aucune image générée/rendue, aucune police réelle
  mesurée ; l'encombrement est une estimation (émojis et glyphes
  larges sous-estimés possibles), la lisibilité en très petit format
  n'est pas prouvée.
- **Échantillonnage du fond** : la couleur échantillonnée et son
  nombre d'échantillons sont des déclarations de l'appelant ; un fond
  en dégradé/photo peut cacher une zone locale à faible contraste —
  le contrat suppose un échantillon représentatif/pire cas, non
  vérifié ici.
- **Licence et divulgation réelles** : déclarations contrôlées en
  forme seulement ; aucune preuve lue, aucun registre consulté.
- **Plateformes réelles** : aucune règle YouTube/autre vérifiée
  (dimensions, poids, zones d'interface, politique miniature
  trompeuse, étiquetage IA) ; la zone réservée est déclarée par
  l'appelant, pas mesurée sur une plateforme.
- **Texte trompeur non déclaré** : seul le trompeur *déclaré* (et les
  caractères trompeurs) est refusé ; aucun jugement sémantique
  clickbait n'est prétendu.
- Aucun câblage produit, aucun MCP, aucun commit/push.
