# Contrat QC clics/pops/coupures audio IA — prototype pur (non branché)

Date : 2026-12-21. Zone exclusive : `yourcut/catalogue/audio_click_qc_sim/`
(code + tests) et ce document. Aucun commit, aucun push, aucun
branchement moteur/UI/MCP (MCP Quantum unique, en toute dernière étape
seulement). Statuts de la matrice 1320 inchangés, aucun statut promu.

Objet : QC **déclaratif** d'événements déjà mesurés par segments —
clics, pops, coupures. Aucune analyse d'audio réel (aucun échantillon,
aucune E/S), aucune réparation ni suppression automatique : la sortie
est un rapport + des **propositions de revue humaine**, jamais appliquées
(`applied=False`, `appliquee=False`, `automatique=False`).
`provenance="declaree_non_verifiee"` : valider la forme et recalculer ne
prouve pas que les mesures déclarées correspondent à un audio réel.

## Entrée (champs exacts, fail-closed)

```json
{
  "schema_version": 1,
  "asset_id": "prise_1",
  "duration_s": 60,
  "window_s": 10,
  "segments": [{"segment_id": "seg_1", "start_s": 0, "end_s": 60}],
  "events": [{"event_id": "ev_1", "type": "clic", "start_s": "3/2",
              "duration_s": "1/100", "amplitude": "9/10"}]
}
```

- Rationnels exacts seulement : entier JSON ou chaîne canonique réduite
  (`"3/4"`, `"12"`). Flottants (`0.5`), décimaux en chaîne, fractions non
  réduites (`"2/4"`), espaces/`+`/zéros de tête/`-0`, booléens déguisés
  (`true` pour `1`) : refus nommés. Longueur ≤ 24 caractères,
  numérateur/dénominateur ≤ 10¹² (anti-DoS rationnel).
- `asset_id`/`segment_id`/`event_id` : `[A-Za-z0-9][A-Za-z0-9_-]{0,63}`,
  donc aucun chemin libre. Aucun champ texte libre. Toute clé de
  correction/chemin (`auto_fix`, `supprimer`, `path`, `url`, …), même
  cachée en profondeur : refus `correction_ou_chemin_interdit`.
- Champ inconnu/manquant, à tout niveau : refus nommé.

## Bornes

| Élément | Bornes |
|---|---|
| durée asset | (0, 86 400] s |
| fenêtre de densité déclarée | [1/10, 60] s, ≤ durée |
| segments mesurés | 1..256, ordonnés, sans chevauchement, non vides, dans la durée |
| événements | 0..1 000, ordonnés par début, sans chevauchement (adjacents autorisés mais signalés), ids et signatures (type+début) uniques, entièrement dans la durée **et dans un seul segment mesuré** |
| `clic` | durée (0, 1/20] s |
| `pop` | durée (0, 1/2] s |
| `coupure` | durée [1/100, 10] s |
| amplitude | (0, 1] — crête déclarée pour clic/pop, **profondeur** de chute pour coupure (1 = coupure totale) |

Hors bornes = refus, jamais de clamp ni de troncature d'entrée.

## Calculs exacts (`Fraction`, sortie en chaînes canoniques)

- Par type : compte, durée totale, amplitude max. Totaux et couverture
  des segments mesurés (durée + ratio).
- Densité : pire fenêtre `[début d'événement, début+fenêtre)` comptée
  aux débuts d'événements (borne de fin exclue), densité exacte en
  événements/seconde ; égalité → fenêtre la plus tôt.
- Pire événement : amplitude, puis durée, puis le plus tôt, puis id.
- Verdict à **seuils fixes du contrat** (non déclarables, pour empêcher
  un verdict « acheté » en élargissant fenêtre/seuils) :
  `non_conforme` si amplitude ≥ 19/20, coupure ≥ 5 s, densité > 2/s ou
  durée d'événements > 1/20 de l'asset ; sinon `indetermine` si
  couverture mesurée < 1/2 (on ne conclut pas sur du non-mesuré) ;
  sinon `a_revoir` si amplitude ≥ 4/5, coupure ≥ 1 s, densité > 1/2/s,
  durée d'événements > 1/100, ou couverture partielle ; sinon
  `conforme` (couverture complète exigée).
- Avertissements bornés à 20 et propositions de revue bornées à 50,
  avec totaux et drapeaux `*_truncated` : la troncature est signalée,
  jamais silencieuse.
- Idempotence et non-mutation testées ; `validate_report_dict` relit un
  rapport par recalcul exact à types stricts (`1.0`, `0` pour `False`,
  verdict ou `applied` forgés : refusés).

## Critic-loop (failles cherchées, corrigées/testées)

1. Relecture de rapport : le scan anti-booléen refusait les booléens
   légitimes de sortie, et `==` confond `1.0`/`1`/`True` → égalité
   typée stricte + tests de falsification.
2. Rationnel entier en chaîne sans borne et `-0` accepté → bornes et
   regex canonique corrigées, testées.
3. Verdict achetable via seuils/fenêtre déclarés → seuils fixes,
   fenêtre plafonnée à 60 s, densité normalisée par seconde.
4. « Conforme » sur couverture partielle → `indetermine` sous 1/2,
   `a_revoir` sinon ; événement dans un trou de mesure ou à cheval sur
   deux segments → refus.
5. Limites assumées : comptage de fenêtre aux débuts d'événements (un
   événement long traversant la fin de fenêtre compte à son début) ;
   amplitude de coupure = profondeur déclarée, sémantique à confirmer
   avec le futur moteur ; seuils de verdict arbitraires de prototype,
   à calibrer sur mesures réelles avant tout branchement.

## Preuves (2026-12-21, depuis `~/workspace/YourCut-ai`)

- `python3 -m unittest yourcut.catalogue.audio_click_qc_sim.tests.test_audio_click_qc_sim -v`
  → 21 tests, OK.
- `python3 -m py_compile` sur les 4 fichiers Python → OK.
- `python3 -m yourcut.catalogue.audio_click_qc_sim` → rapport JSON de
  démonstration (mesures fictives, verdict `non_conforme`).
- Aucune E/S dans le code : vérifié par grep (`open`, socket,
  subprocess, ffmpeg absents).

Non vérifiés : audio réel, moteur de détection, calibration des seuils,
UI, appareil réel, intégration MCP (dernière étape, hors périmètre).
