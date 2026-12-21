# Sous-titres traduction IA — prototype pur « contrat » (simulation)

Date : 2026-12-21. Zone exclusive : `yourcut/catalogue/captions_translate_sim/`
(`contract.py`, `__init__.py`, tests) + ce document. Aucun commit/push,
aucun moteur touché, aucun MCP (dernier, comme décidé). Catalogue 1320 :
id **572 « Traduction automatique »** (`yourcut.captions_translate`,
statut `a_creer` — aucun moteur de traduction n'existe dans le dépôt).
Ce lot fige le contrat que le futur moteur séparé devra respecter ;
**aucun modèle réel** n'est branché, téléchargé ni appelé : la sortie
traduite arrive comme *candidat injecté* (un faux dans les tests).

## Verdict

Contrat simulé complet et testé en logique pure : segments monotones
alignés 1-1 sans retiming, langue cible **fermée**, gate **licence
modèle** fail-closed, **aperçu obligatoire** hashé avant application,
refus totaux sans résultat partiel. **35 tests verts** (commande et
sortie ci-dessous), voisin `captions_burnin_sim` relancé 49/49 sans
régression. Aucune traduction réelle : voir « Non vérifié ».

## 1. Segments monotones (`validate_request`)

Demande canonique `yourcut.captions-translate-sim/1` :
`source_language`, `target_language`, `model`, `segments[]`
(`{id, start_ms, end_ms, text}`). Rapport `{ok, errors[], flags[],
stats}` ; erreurs = refus fail-closed, flags = signalements.

- Monotonie : ids uniques (`segment_id_duplicate`), `end > start`,
  segment suivant `start >= end` précédent — trou et contact exact
  permis, chevauchement et désordre refusés
  (`segments_not_monotone`). Bornes : 400 ms ≤ segment ≤ 7 s,
  ≤ 600 segments, piste ≤ 1 h (au-delà : découper en jobs).
- Types stricts : booléen/float/chaîne là où un int ms est attendu =
  refus (`segment_time_not_int_ms`). Schéma strict partout : champ
  inconnu ou manquant = refus, jamais ignoré.
- Texte : NFC obligatoire, vide refusé, ≤ 160 caractères, aucun
  caractère de contrôle ni override bidi (U+202A–202E, U+2066–2069 :
  injection d'affichage), pas d'espace en bordure (pas de
  transformation silencieuse).

## 2. Langue cible fermée

Liste close exacte : `ar de en es fr it ja ko nl pt zh`. Aucune forme
libre : `EN`, `en-US`, `english`, code inconnu = refus
(`target_language_not_allowed`), **sans normalisation silencieuse**.
Source fermée aussi, cible ≠ source (`target_equals_source`).
Élargir la liste = décision explicite après QA lecture/RTL/script de
la nouvelle langue, pas un champ libre. Direction dérivée (`ar` →
`rtl`), jamais déclarée par l'appelant. Script cible incohérent
(ex. cible `ja`, texte latin) = flag `target_script_mismatch`, pas un
refus : un nom propre reste légitime.

## 3. Licence modèle (`_validate_model`)

Allowlist SPDX permissive seulement : `MIT`, `Apache-2.0`,
`BSD-2-Clause`, `BSD-3-Clause`, `CC-BY-4.0` (attribution exigée :
`licence_attribution_required`). Refusés par construction, même code
`licence_not_allowed` : non-commercial (ex. `CC-BY-NC-4.0`, cas NLLB —
incompatible avec la monétisation des vidéos YourCut), copyleft
GPL/AGPL (un tel moteur n'irait qu'en processus séparé après décision
explicite, jamais par défaut), propriétaire, licence absente ou
inconnue. `commercial_use` doit valoir exactement `true`.
`licence_source` (référence de preuve, jamais fetchée ici) et
`model_id` au charset restreint (`../evil` refusé) sont obligatoires.
Le contrat ne **prouve** pas la licence d'un modèle réel : il refuse
toute déclaration hors allowlist ; la vérification documentaire du
modèle choisi reste à faire au branchement (voir « Non vérifié »).
Piste matrice : Argos Translate est MIT (candidat conforme en
principe), NLLB est CC-BY-NC (refusé par ce gate) — à re-vérifier sur
les sources au moment du choix, rien n'a été téléchargé ici.

## 4. Aperçu obligatoire (`build_preview` → `apply_preview`)

- Le candidat du futur moteur (`{segments: [{id, start_ms, end_ms,
  text}]}`) doit être aligné **1-1** : même nombre, mêmes ids, même
  ordre, **timings inchangés à la milliseconde**
  (`candidate_timing_changed`). Aucune réparation silencieuse.
- Préservation du sens dur : placeholders `{nom}` et nombres de la
  source présents en **multiset exact** dans la cible
  (`placeholder_lost`, `number_lost`) — « 3 » satisfait par « 13 » est
  refusé (faille trouvée en critic-loop, corrigée, test de
  non-régression). Conséquence assumée : un reformatage de nombre
  localisé (1,5 → 1.5) est refusé en v1 ; l'assouplir sera une
  décision explicite avec règles par langue.
- Flags qualité, jamais silencieux : `high_cps` (> 21 car/s),
  `text_expansion_high` (> ×1,6), `target_script_mismatch`,
  `target_equals_source_text` (segment non traduit signalé).
- L'aperçu contient le diff source→cible par segment, langue,
  direction, modèle, licence, attribution, stats, et un
  `preview_hash` SHA-256 du JSON canonique (déterministe : même
  entrée, même hash, testé).
- `apply_preview(preview, approved_hash)` n'applique que l'aperçu
  approuvé par son hash exact : hash absent/faux = refus
  (`preview_not_approved`), aperçu modifié après approbation = refus
  (`preview_hash_mismatch_tampered`). Défense en profondeur : la piste
  cible, la langue, la direction, la licence/attribution et la
  cohérence diff↔segments sont **re-validées** à l'application — un
  aperçu forgé avec hash cohérent mais contenu incohérent est refusé
  (faille critic-loop corrigée + test). Sortie = copie profonde,
  aucune mutation de l'aperçu.

## 5. Preuves exactes

```
$ python3 -m unittest yourcut.catalogue.captions_translate_sim.test_captions_translate_sim
...................................
----------------------------------------------------------------------
Ran 35 tests in 0.005s
OK
$ python3 -m unittest yourcut.catalogue.captions_burnin_sim.test_captions_burnin_sim
Ran 49 tests in 0.012s — OK   (voisin, non-régression)
$ python3 -m py_compile contract.py __init__.py test_*.py  -> COMPILE_OK
grep imports réseau/I-O dans contract.py -> aucun (hashlib/json/re/
unicodedata/copy/collections seulement)
```

Couverture : monotonie (contact, trou, chevauchement, désordre, id
dupliqué, types bool/float/str, bornes), langues fermées (formes
libres refusées, 11 langues acceptées, cible=source), licences
(permissives OK ; NC/GPL/AGPL/propriétaire/inconnue refusées ;
commercial_use strict ; attribution CC-BY ; source obligatoire),
aperçu (diff, hash déterministe, RTL ar, script mismatch, compte/id/
timing candidat, placeholder/nombre perdus, texte vide/bidi, CPS et
expansion signalés, aucun partiel), application (hash approuvé, sans
approbation, aperçu trafiqué, copie profonde, aperçu malformé) et
3 régressions critic-loop (nombre en sous-chaîne, non-traduit,
hash forgé cohérent).

## Non vérifié (explicitement)

- **Aucun modèle réel** : ni Argos, ni NLLB, ni aucun moteur installé,
  téléchargé ou exécuté ; qualité de traduction FR→EN ou autre non
  mesurée. Le candidat des tests est un faux écrit à la main.
- **Licences réelles non vérifiées sur source** : le gate valide la
  déclaration, pas la vérité documentaire d'un modèle précis.
- Aucun branchement : pas d'outil MCP `yourcut.captions_translate`
  (MCP en dernier), pas d'UI, pas de piste cible dans un bundle réel,
  pas d'export SRT/VTT de la piste traduite, pas de job confiné.
- Rendu RTL réel (arabe) non capturé ; CPS/expansion sont des
  seuils de contrat, pas une QA de lecture sur appareil.
- Traduction manuelle (id 573) et titres (id 424) hors périmètre.

## Prochaine action (branchement, hors ce lot)

Choisir un moteur libre séparé conforme au gate (licence vérifiée sur
source, ex. Argos MIT à confirmer), job confiné produisant le
candidat, aperçu approuvé par l'utilisateur/IA, piste cible par
langue dans le bundle, QA timings/lecture sur vidéo réelle, puis —
en toute dernière étape — exposition MCP.
