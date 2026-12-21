# Diarisation locuteurs IA — prototype pur « contrat » (simulation)

Date : 2026-12-21. Zone exclusive : `yourcut/catalogue/speaker_diarization_sim/`
(`contract.py`, `fixtures.py`, `__init__.py`, tests) + ce document.
Aucun commit/push, aucun moteur touché, aucun MCP (dernier, comme prévu).
Catalogue 1320 : fonctionnalités **561** (séparation des intervenants) et
**562** (changements de locuteur) côté logique ; la **560**
(identification des locuteurs) reste `moteur_separe` et est
**explicitement exclue** de ce contrat — voir §2.

## Verdict

Contrat simulé complet et testé en logique pure : demande bornée avec
consentement déclaré, segments monotones sans chevauchement, locuteurs
**anonymes bornés** `SPEAKER_00`…`SPEAKER_15` en ordre canonique,
aucune identification vocale acceptée, SRT/VTT toujours étiquetés avec
aller-retour exact sur les cues, statistiques/changements/fusion
adjacente déterministes. **41 tests unittest verts** (commande §6),
voisin `transcription_contract_sim` relancé 33/33 sans régression.
Aucun modèle réel, aucun audio lu : voir « Non vérifié ».

## 1. Demande bornée (`DiarizationRequest`)

`asset_id` opaque (ni chemin ni URL), `duration_ms` entier dans
(0, 24 h], `min_speakers`/`max_speakers` entiers dans [1, 16] avec
min ≤ max, et **`consent_basis` obligatoire sans défaut**, une de
`self_recorded`, `participants_consented`, `public_broadcast` : la voix
reste sensible même anonymisée, la base doit être déclarée, pas supposée.
`check_result_against_request` refuse asset/durée différents et un
nombre de locuteurs hors bornes demandées
(`speaker_count_out_of_request_bounds`).

## 2. Anonyme borné, aucune identification vocale

- Étiquette unique forme acceptée : `SPEAKER_nn`, nn ∈ 00…15
  (`MAX_SPEAKERS = 16`). Nom, identifiant de personne, casse différente,
  `SPEAKER_16` : refusés (`speaker_not_anonymous_label`).
- **Ordre canonique** : première apparition `SPEAKER_00`, puis `01`, …
  sans trou ni locuteur fantôme (`speaker_order_not_canonical`).
  `canonicalize_segments` renumérote une sortie moteur aux étiquettes
  anonymes quelconques par première apparition — il n'accepte lui-même
  que des `SPEAKER_nn`, ce n'est pas une porte d'entrée pour des noms.
- Payload dict strict (schéma `yourcut.speaker-diarization-sim/1`,
  clés exactes à chaque niveau). Les clés d'identification
  (`voiceprint`, `embedding`, `speaker_name`, `person_id`, `identity`,
  `biometric`, …) sont refusées nommément : `identity_forbidden`.
  Exception assumée et testée : `engine.name` est le nom du moteur
  déclaré, pas d'une personne ; ses clés exactes ferment la forme.
- `scope: "single_asset"` obligatoire : `SPEAKER_00` d'un asset ne
  désigne rien dans un autre ; aucune API de correspondance
  étiquette → personne ni entre assets n'existe dans le module.
- `simulated: true` obligatoire (`not_simulated` sinon, `1` refusé) :
  ce prototype ne peut pas se faire passer pour une sortie de moteur
  réel. Le moteur déclaré (`EnginePin` nom/version exacte/licence) est
  épinglé en forme seulement, existence non vérifiée.

## 3. Segments monotones (`SpeakerSegment`, `DiarizationResult`)

Millisecondes entières (float/bool/chaîne refusés), débuts strictement
monotones, **aucun chevauchement** (`segment_overlap`), segments qui se
touchent autorisés, fin ≤ durée de l'asset, durée ≥ 100 ms
(anti-rebond, borne incluse testée), ≤ 20 000 segments, confiance
finie dans [0, 1] (NaN/∞ refusés). Conséquence assumée : la **parole
simultanée** de deux locuteurs est hors périmètre v1 — refusée
explicitement, jamais approximée en silence ; un futur moteur qui la
produit devra passer par une v2 du contrat, pas par un contournement.

Texte optionnel par segment (`None` = diarisation seule, chaîne vide
refusée pour lever l'ambiguïté) : ≤ 500 caractères, NFC obligatoire,
`-->`, contrôles/bidi et préfixe `[SPEAKER_nn]` refusés (anti-injection
SRT/VTT et anti-usurpation d'étiquette).

## 4. SRT/VTT étiquetés, aller-retour exact sur les cues

- SRT : `[SPEAKER_00] texte`, ou `[SPEAKER_00]` seul sans texte.
- VTT : `<v SPEAKER_00>texte</v>`, texte échappé (`& < >`), vide si
  diarisation seule. Entité littérale `&lt;` dans le texte : aller-retour
  prouvé par test.
- Parseurs **stricts du format exporté ici** (pas des parseurs
  SRT/WebVTT généraux) : indices 1..n, en-tête `WEBVTT` exact, une
  ligne par cue, étiquette anonyme **obligatoire** sur chaque cue
  (`[Alice]` et `<v Alice>` refusés), monotonie et ordre canonique
  revérifiés à la lecture. NOTE/STYLE/identifiants de cue tiers refusés.
- Périmètre exact de l'aller-retour : `(start_ms, end_ms, speaker,
  text)`. Confiances, moteur, portée, consentement et `simulated` sont
  **perdus** dans SRT/VTT : un fichier exporté ne prouve ni la
  simulation ni l'anonymat d'origine, seul le dict canonique le porte.

## 5. Logique dérivée déterministe

- `stats()` : par locuteur, nombre de segments, `speech_ms`,
  `share_of_speech` (somme des parts = 1, testé).
- `coverage()` : parole / non-parole / durée (le non-parole inclut
  silences internes et marges, ce n'est pas une détection de silence).
- `changes()` : changements de locuteur entre segments consécutifs
  (fonctionnalité 562 côté logique), horodatés au début du nouveau segment.
- `merge_adjacent(max_gap_ms)` : fusion même locuteur si trou ≤ borne
  (0…2 000 ms, défaut 300), confiance moyenne pondérée par la durée,
  textes joints par une espace (un seul présent : conservé, timing
  élargi) ; texte joint > 500 caractères = refus fail-closed
  (`text_too_long`, testé). L'original n'est jamais modifié.

Fixture : 2 locuteurs, 4 segments, segment sans texte, échappement VTT,
segments qui se touchent ; exports SRT/VTT épinglés caractère pour
caractère dans `fixtures.py`. Statistiques fixture : SPEAKER_00
6 700 ms (72,0 % de la parole), SPEAKER_01 2 600 ms, couverture
9 300/12 000 ms, changements à 2 400 et 5 500 ms.

## 6. Preuves exactes

```
$ python3 -m unittest yourcut.catalogue.speaker_diarization_sim.test_speaker_diarization_sim
Ran 41 tests in 0.006s — OK
$ python3 -m unittest yourcut.catalogue.transcription_contract_sim.test_transcription_contract_sim
Ran 33 tests — OK (voisin, aucune régression)
$ python3 -m py_compile yourcut/catalogue/speaker_diarization_sim/*.py
py_compile_ok
$ git status --porcelain -- yourcut/catalogue/speaker_diarization_sim docs/catalogue/speaker-diarization-sim.md
?? yourcut/catalogue/speaker_diarization_sim/   (+ ce document, non suivi)
```

Passe critique (critic-loop) : un défaut réel trouvé et corrigé —
`engine.name` était refusé par le filtre anti-identité, rendant
l'aller-retour dict impossible (1 échec sur 37 au premier run) ;
correction ciblée + test de non-régression dédié, puis 41/41.
Angles vérifiés ensuite : entités VTT littérales, fusion au-delà de la
limite de texte, segment finissant exactement à la durée, bornes
16 locuteurs / 100 ms / gap de fusion incluses et exclues.

## Non vérifié

- Aucun moteur de diarisation réel choisi, téléchargé ou exécuté ;
  licence/poids/qualité d'un moteur libre restent à vérifier (matrice
  560 : moteur séparé, consentement voix) avant tout branchement.
- Aucun audio réel : précision des frontières, parole simultanée,
  bruit/musique, plus de 16 voix, langues — rien n'est prouvé.
- Consentement : la base est **déclarée**, pas vérifiée ; aucun lien
  avec le gate consentement voix existant n'est branché ici.
- SRT/VTT tiers (multi-lignes, NOTE/STYLE, cues sans étiquette) :
  refusés par design, import général non couvert.
- Aucune intégration UI/timeline/MCP, aucune piste par intervenant
  créée dans un projet réel ; seuils (100 ms, 16 locuteurs, gap
  300 ms) sont des choix de simulation à confirmer sur dialogue réel.
