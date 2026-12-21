# Prototype — Garde accessibilité interface simulée

Date : 2026-12-21. Zone exclusive : ce document +
`yourcut/catalogue/accessibilite_gate_sim/` (`gate.py`, `fixtures.py`,
`__init__.py`, `tests/test_accessibilite_gate.py`).
**Simulation logique pure, aucun câblage produit, aucun commit/push,
aucune capture GUI** : grep vérifié, 0 référence à
`accessibilite_gate_sim` hors de sa zone. Le MCP reste la dernière
étape ; rien ici ne le touche.

## Objet

Valider un modèle UI **déclaratif** (éléments, rôles, labels, tailles,
couleurs, animations déclarées) avant que la vraie interface Quantum
(bleu royal, mobile d'abord) ne soit branchée. La garde ne mesure
rien : elle contrôle la cohérence des déclarations. Les mesures
réelles (rendu, lecteur d'écran) restent à prouver sur la GUI.

## Règles contrôlées

1. **Focus clavier** : ordre Tab simulé déterministe (tabindex positifs
   d'abord, puis ordre déclaré) ; piège détecté si la traversée boucle
   avant d'avoir visité tous les contrôles tabbables — y compris une
   boucle sur tout l'écran sans sortie (`FOCUS_TRAP_CYCLE`) ; saut
   explicite `focus_next` par-dessus un contrôle =
   `UNREACHABLE_BY_KEYBOARD` ; cible `focus_next` inconnue ou non
   tabbable = `FOCUS_NEXT_INVALID` ; modale `traps_focus` sans sortie
   clavier déclarée = `FOCUS_TRAP_MODAL` ; interactif visible non
   focusable = `NOT_FOCUSABLE` ; focusable masqué = `FOCUSABLE_HIDDEN` ;
   `tab_index=-1` toléré uniquement dans un groupe roving déclaré
   comptant exactement un tabbable (`ROVING_GROUP_INVALID` sinon) ;
   tabindex positif = avertissement `POSITIVE_TAB_INDEX`. Les éléments
   désactivés sont hors ordre Tab.
2. **Labels lecteur d'écran** : nom accessible non vide pour tout
   contrôle interactif visible (`MISSING_LABEL`), **unique** après
   normalisation casse/espaces (`DUPLICATE_LABEL` — règle stricte
   voulue par la tâche : deux « Supprimer » de lignes différentes
   devront porter leur contexte, ex. « Supprimer la piste 2 ») ;
   labels génériques (« Bouton », « Cliquez ici »…) en avertissement
   `GENERIC_LABEL`.
3. **Icône seule** : tout contrôle `icon_only` sans nom accessible =
   `ICON_WITHOUT_NAME` (code dédié, prioritaire sur `MISSING_LABEL`).
4. **Cibles tactiles** : ≥ 44×44 px pour tout interactif visible
   (Apple HIG / WCAG 2.5.5, plus strict que le AA 2.5.8 à 24 px) ;
   taille non déclarée = `TOUCH_TARGET_UNDECLARED` (fail-closed,
   jamais devinée).
5. **Contraste AA** (luminance relative WCAG, sans arrondi de
   complaisance : 4,496:1 échoue) : ≥ 4,5:1 texte normal, ≥ 3:1 texte
   large (≥ 18 pt ou ≥ 14 pt gras, WCAG 1.4.3), ≥ 3:1 icônes seules
   (WCAG 1.4.11) ; couleurs `#RGB`/`#RRGGBB` uniquement, alpha refusée
   (pas de composition devinée) ; couleurs non déclarées =
   `CONTRAST_UNDECLARED` ; composants désactivés exemptés (WCAG).
6. **Reduced-motion** : toute animation non essentielle de durée > 0
   sans variante `prefers-reduced-motion` déclarée =
   `REDUCED_MOTION_IGNORED`, infinie ou non ; animation essentielle
   infinie (spinner) tolérée avec avertissement.

Frontière erreurs/violations : modèle structurellement invalide
(types, booléen passé comme nombre, NaN/infini, tailles négatives,
rôle inconnu, couleur illisible, > 5 000 éléments) → `ValueError`/
`TypeError` à la construction. Modèle valide mais inaccessible →
`GateReport(passed=False, violations, warnings, focus_order,
min_contrast_ratio, min_touch_px)`, violations triées de façon
déterministe (code, élément, détail).

## Fixtures déterministes (`fixtures.py`)

- `quantum_editor_screen()` : éditeur mobile Quantum (bleu royal
  `#1D4ED8`, cibles 48 px, onglets en roving tabindex, animation avec
  variante réduite) — doit passer.
- `broken_screen()` : une violation par famille — doit échouer avec
  exactement 6 codes.

## Preuves (exécution réelle, 2026-12-21)

```
$ python3 -m unittest yourcut.catalogue.accessibilite_gate_sim.tests.test_accessibilite_gate
Ran 31 tests in 0.174s
OK
```

31 tests : fixtures (passage, 6 codes de l'écran cassé, déterminisme),
contraste (valeurs connues noir/blanc = 21:1, bornes AA `#767676`
passe / `#777777` échoue, symétrie, alpha refusée, seuil texte large
18 pt / 14 pt gras, exemption désactivé, non-déclaré fail-closed),
labels/icônes (vide, blanc, doublon normalisé, générique en
avertissement, masqué ignoré), cibles (borne 44 exacte, 43,9 refusé,
non déclarée), reduced-motion (sans variante, infinie, essentielle),
focus (ordre + tabindex positif, piège partiel et total, saut =
injoignable, cible invalide, modale sans Échap, non-focusable,
focusable masqué, -1 sans roving, roving 0/2 tabbables, désactivé
hors Tab), refus structurels (doublon d'id, écran vide, NaN/infini/
booléen/négatif, rôle inconnu, écran surdimensionné).

Sortie de démonstration sur les fixtures :

```
editeur-mobile-quantum passed= True focus= ('btn-lecture', 'btn-couper',
  'btn-annuler', 'curseur-volume', 'onglet-video')
  min_contrast= 6.7 min_touch= 44.0
ecran-casse-demo passed= False ... min_contrast= 2.54 min_touch= 32.0
  V CONTRAST_AA_FAIL btn-export-a - contraste 2.54:1 < 4.5:1 ...
  V DUPLICATE_LABEL btn-export-b ...
  V FOCUS_TRAP_CYCLE btn-mystere - ... (4/5 visités)
  V ICON_WITHOUT_NAME btn-mystere ...
  V REDUCED_MOTION_IGNORED btn-boucle ...
  V TOUCH_TARGET_TOO_SMALL btn-mystere - cible 32x32px < 44px
royal/blanc = 6.7   (#1D4ED8 sur #FFFFFF, ≥ AA texte normal)
```

Passe critique (critic-loop) : un faux positif trouvé et corrigé avec
test de non-régression — les contrôles désactivés étaient soumis au
contraste alors que WCAG 1.4.3 exempte les composants inactifs.

## Non vérifiés (explicitement)

- **GUI réelle** : aucune capture, aucun rendu ; les tailles/couleurs
  sont des déclarations du modèle, pas des mesures. Le branchement
  devra extraire le modèle depuis la vraie interface (DOM/arbre
  d'accessibilité) et re-prouver chaque valeur.
- **Lecteur d'écran réel** (TalkBack/VoiceOver/NVDA) : non testé ;
  l'unicité et la présence des labels ne garantissent ni l'ordre
  d'annonce ni la qualité des noms.
- **Clavier réel** : la traversée est simulée sur le graphe déclaré ;
  les gestionnaires d'événements réels (flèches du roving, Échap des
  modales) ne sont pas exercés.
- **Translucidité Quantum** : le bleu royal translucide sur fond
  variable n'est pas modélisé — l'alpha est refusée fail-closed ; le
  contraste réel sur fond translucide devra être mesuré sur rendu.
- Zoom 200 %/reflow, espacement du texte, taille de police système
  Android, daltonisme : hors périmètre de ce prototype.
- Aucun commit/push effectué ; intégration et branchement produit
  restent à décider par le coordinateur.
