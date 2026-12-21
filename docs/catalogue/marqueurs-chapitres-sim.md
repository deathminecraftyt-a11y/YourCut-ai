# Contrat marqueurs / chapitres — prototype pur (sim)

Zone exclusive : `yourcut/catalogue/marqueurs_chapitres_sim/`
(`contract.py`, `fixtures.py`, `test_contract.py`, `__init__.py`) et ce
document. Aucun commit/push, aucun branchement MCP (dernier), aucun
moteur, aucun média, aucune plateforme contactée.

Contexte catalogue 1320 : lignes 167–171 (marqueurs, colorés, avec
commentaires, de chapitre, de synchronisation) et 909 (génération de
chapitres). Ce prototype définit le **contrat typé en amont** :
collection de marqueurs/chapitres validée et export texte local. Il ne
remplace ni ne branche l'existant (`markers.*` FilmCraft,
`agent_020/markers_navigation.py`, `agent_104` `generate_chapters`) ;
l'intégration reste à faire et à prouver.

## Contrat

Schéma fermé `yourcut.marqueurs-chapitres/1` :
`{schema, asset_id, duration, markers}`. `asset_id` opaque seulement
(aucun chemin/URL, clés inconnues refusées à tous les niveaux).
Chaque marqueur : clés exactement
`{id, kind, start, end, title, color, comment}`.

- **Temps rationnels monotones** : chaque temps est
  `{"num": int, "den": int}` (secondes = num/den), jamais un flottant
  (1.0 refusé), ni booléen, ni chaîne. Sortie réduite canonique
  (260/4 → 65/1) : un doublon déguisé en fraction non réduite est
  détecté. Dénominateur 1…1 000 000, durée (0, 43 200] s. La liste
  doit arriver triée par (début, chapitre avant marqueur au même
  temps) ; elle n'est jamais retriée en silence.
- **Types** : `chapter` | `marker`. Couleur fermée optionnelle
  (`red orange yellow green blue purple pink gray` ou null),
  commentaire optionnel (null ou texte borné ; chaîne vide refusée,
  utiliser null).
- **Titres bornés NFC** : 1…100 caractères après normalisation NFC
  (NFD accepté et normalisé), commentaire ≤ 500. Espaces de bord,
  caractères de contrôle (dont `\n`/`\r`) et contrôles
  bidirectionnels refusés — un titre ne peut pas injecter une fausse
  ligne de chapitre dans l'export. ZWJ/ZWNJ autorisés (emoji
  composés). Titres de chapitres en double : autorisés (décision
  assumée, aucune plateforme vérifiée ne les interdit ici).
- **Refus** (codes stables, `MarkerChapterContractError.code`) :
  temps négatif (`time_negative`), début ≥ durée, fin > durée,
  intervalle vide/négatif (`range_invalid`), doublon d'`id`
  (`duplicate_id`), doublon (type, début) après réduction
  (`duplicate_time`), non-monotone (`not_monotone`), chevauchement
  au sein d'un même type (`overlap` ; adjacence fin == début suivant
  autorisée ; un marqueur peut recouvrir un chapitre, un chapitre et
  un marqueur au même temps sont autorisés). Un chapitre sans fin
  explicite court jusqu'au chapitre suivant ou la durée
  (`effective_end`) ; fin explicite plus courte = trou assumé,
  fin explicite débordant sur le chapitre suivant = refus.
  Plafond 1 000 entrées.
- **Export chapitres texte** `export_chapters(request, profile)` :
  lignes `MM:SS Titre` (`H:MM:SS` dès 1 h), seconde plancher exacte
  du rationnel. Deux chapitres sur la même seconde exportée =
  `export_duplicate_timestamp` (refus, pas de fusion). Aucun
  chapitre = `no_chapters`. Profil `generic` sans autre règle ;
  profil `youtube` = règles **simulées** (premier chapitre à 0
  exactement, ≥ 3 chapitres, ≥ 10 s chacun, dernier inclus jusqu'à
  sa fin effective).
- **Jamais de publication automatique** : l'export est local
  (`status: local_export_only`, `published: false`,
  `requires_approved_plan: true`, `export_id` = SHA-256 canonique du
  contenu). `publish_chapters(export, approved_plan)` refuse sans
  plan `yourcut.approved-plan/1` approuvé visant exactement cet
  `export_id` + `asset_id` ; export modifié = `export_tampered` ;
  export forgé avec id recalculé = revalidation complète du contenu
  (titres, monotonie, seconde exportée, bornes de durée, ids, règles
  du profil) puis refus si incohérent. Même avec plan approuvé,
  retour simulé seulement : `published: false`, aucune plateforme
  appelée.

## Preuves exactes (2026-12-21, machine locale)

```
$ python3 -m unittest yourcut.catalogue.marqueurs_chapitres_sim.test_contract
............................
Ran 28 tests in 0.010s
OK
$ python3 -m py_compile …/contract.py …/fixtures.py …/test_contract.py
COMPILE_OK
```

Fixture (200 s ; chapitres 0 / 260/4 / 130 s ; marqueur synchro à
65 s ; marqueur intervalle [150,160) commenté), export `youtube` :

```
00:00 Intro
01:05 Milieu
02:10 Fin
exp_a62a70eeea37d679c5fb41889a1409f0 False local_export_only
publish sans plan refuse: plan_not_approved
```

Tests négatifs couverts : schéma/clés inconnues (dont `path`/`url`),
`asset_id` chemin/URL, temps négatif (début et durée), dénominateur
0/négatif/démesuré, flottant, booléen, chaîne, entier 2^64, durée
0 et > 12 h (borne 43 200 acceptée), début == durée, fin > durée,
intervalle vide/inversé, doublons id et (type, temps) dont 1/2 vs
2/4, non-monotone (dont marqueur avant chapitre au même temps),
chevauchements (intervalles, chapitre débordant, point dans
intervalle), titres vide/101 caractères/espaces de bord/`\n`/`\r`/
bidi/non-chaîne (borne 100 et NFD→NFC acceptés, ZWJ accepté),
kind/couleur/commentaire/id invalides, 1 001 marqueurs, profil
inconnu, même seconde exportée (65,2 s vs 65,8 s), règles youtube
simulées (3 refus + passage en générique), publication sans plan /
plan non approuvé / plan visant un autre export ou asset, export
altéré, export forgé à id recalculé (texte injecté, fin > durée).

Passe critique (critic-loop) appliquée : refus initial de toute la
catégorie Cf corrigé (cassait ZWJ/ZWNJ ; seuls les contrôles bidi
sont refusés) et revalidation d'export forgé renforcée (durée,
ids uniques, seconde exportée, règles du profil), avec tests de
non-régression.

## Non vérifiés / limites assumées

- **Plateformes réelles non vérifiées** : règles `youtube`
  (0:00, ≥ 3, ≥ 10 s) reprises comme hypothèses simulées du
  catalogue (ligne 909), jamais testées sur YouTube ni aucune autre
  plateforme ; formats d'horodatage acceptés ailleurs (Vimeo,
  chapitres MP4/ffprobe, Podcasting 2.0) non vérifiés.
- Aucun branchement : ni FilmCraft `markers.*`, ni timeline réelle,
  ni `agent_104`, ni MCP (dernier, hors zone), ni UI. Le passage
  rationnel → temps moteur (frames, timecode drop-frame) n'est pas
  défini ici.
- Bornes (100/500 caractères, 1 000 entrées, dénominateur 10^6,
  12 h) : choix de prototype, pas des limites plateforme mesurées ;
  longueur comptée en caractères NFC, pas en octets ni en
  graphèmes.
- L'approbation de plan est un objet simulé : aucune signature,
  aucune identité d'approbateur, aucun journal — à brancher sur le
  système d'approbation réel avant tout usage.
- Aucun test sur appareil réel ni dans l'app ; logique pure Python
  3.12 locale seulement.
