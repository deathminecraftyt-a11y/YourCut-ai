# Contrat restauration dialogue audio — prototype pur (non branché)

Date : 2026-12-21. Zone exclusive : `yourcut/catalogue/dialogue_restore_sim/`
(code + tests) et ce document. Aucun commit, aucun push, aucun branchement
moteur/UI/MCP (le MCP reste la dernière étape). Contexte catalogue 1320 :
lignes 521-527 (réduction bruit, dé-clic, fond, résonances, nettoyage
dialogue, amélioration voix) et 652 — le moteur FFmpeg existant
(`yourcut/engines/ffmpeg/dialogue.py`, lu en lecture seule) n'est pas
exposé en outil typé ; ce prototype fixe le **contrat** qu'un tel outil
devra satisfaire, il ne remplace pas le moteur.

## Ce qui est livré

Logique pure, bibliothèque standard uniquement, aucune E/S :

- `contract.py` — types, bornes, validation, erreurs typées
  (`DialogueRestoreError` avec `code` stable), hash canonique SHA-256.
- `restore.py` — DSP simulé déterministe (passe-haut unipolaire, retrait
  ronflement par projection sinusoïdale fondamentale + harmoniques
  impaires, dé-clic par écart à la médiane locale, atténuation bruit par
  gain de trame piloté par la fenêtre bruit mesurée, dereverb grossier
  par soustraction retardée, plafond de crête par gain statique
  rapporté), mesure avant/après, aperçu obligatoire, application liée.

## Contrat

### Paramètres typés bornés, aucun clamp silencieux

`DialogueRestoreParams` (gelé, validé à la construction et en
`from_dict` à champs exacts) :

| Paramètre | Unité | Bornes |
|---|---|---|
| `strength` (force globale) | ratio | [0, 1] |
| `denoise_db` | dB | [0, 24] |
| `declick_strength` | ratio | [0, 1] |
| `highpass_hz` | Hz | [20, 150] |
| `hum_hz` | Hz | 0, 50 ou 60 |
| `hum_harmonics` | — | [1, 5] entier |
| `dereverb_strength` | ratio | [0, 1] |
| `ceiling_dbfs` | dBFS | [−12, 0] |
| `preserve_voice` | bool | garde perte voix |

Force hors bornes, NaN, infini, booléen ou texte ⇒ refus typé
(`hors_bornes` / `valeur_non_finie` / `type_invalide`), jamais clampé.
`strength` borne réellement l'effet : chaque étage est mélangé
`(1−force)·entrée + force·traité` ; seul le plafond de crête reste
toujours actif (gain statique rapporté dans l'aperçu, jamais un
écrêtage échantillon par échantillon silencieux). Force 0 sans
dépassement de plafond ⇒ aperçu `is_noop`, application refusée
(`restauration_sans_effet`) plutôt que créer un dérivé inutile.

### asset_id seulement, jamais destructif

`RestoreRequest(source_asset_id, output_asset_id, model, params,
noise_window, voice_window)` : identifiants
`[A-Za-z0-9][A-Za-z0-9._-]{0,127}`, jamais un chemin ni une URL (`..`
refusé) ; `from_dict` refuse tout champ supplémentaire (`path`, `url`,
`filter`…). `output_asset_id == source_asset_id` ⇒
`ecrasement_original_refuse`. L'entrée est copiée défensivement et
jamais mutée ; l'aperçu porte `original_hash` et `derived_hash`
(SHA-256 canonique asset + fréquence + float64 exacts) ;
`apply_restore` revérifie le hash de l'original avant/après et ne rend
que le nouvel asset dérivé (`original_preserved`).

### Modèle à licence déclarée, inconnue = refus

`ModelDescriptor(model_id, licence_spdx, engine_kind)` obligatoire,
sans défaut : licence absente/vide/inconnue/propriétaire ⇒
`licence_modele_inconnue` ; GPL/AGPL ⇒ `licence_moteur_separe_requis`
(moteur séparé, politique YourCut) ; admises en processus, en SPDX
exact : MIT, Apache-2.0, BSD-2-Clause, BSD-3-Clause, ISC. La
déclaration n'est pas une preuve (voir non-vérifiés).

### Aperçu mesure avant/après obligatoire

`preview_restore(...)` mesure avant/après sans livrer le signal traité :
RMS et crête dBFS, offset DC, RMS fenêtre bruit, RMS fenêtre voix, SNR
(voix − bruit), RMS ronflement (projection Goertzel), unités explicites
dans `to_dict()`, niveau sous le plancher −90 dB ⇒ `None` + drapeau
`is_silent`, jamais de faux nombre. Deltas : `noise_reduction_db`,
`voice_change_db`, `hum_reduction_db`, `snr_gain_db`, `peak_change_db`,
plus `clicks_fixed`, `ceiling_gain_db`, avertissements. Fenêtres bruit
et voix non chevauchantes et dans le signal, sinon refus.
`apply_restore(preview, ...)` refuse sans aperçu (`apercu_manquant`) et
**recalcule l'aperçu complet** : paramètre retouché, signal différent
ou aperçu forgé (statistiques ou `preview_id` mensongers) ⇒
`apercu_incoherent`. Avec `preserve_voice`, une perte voix mesurée
< −3 dB refuse l'application (`perte_voix_excessive`) ; la désactiver
est un choix explicite du paramètre.

Bornes d'entrée : 1–2 canaux de même longueur, fréquence entière
8 000–192 000 Hz, 256–480 000 échantillons/canal (prototype pur :
l'appelant découpe), échantillons finis |x| ≤ 4,0.

## Mesures de référence (signal synthétique déterministe)

2 s mono 16 kHz : ronflement 50 Hz (0,05), bruit uniforme ±0,02
(graine fixe), voix simulée sinus 200 Hz (0,4) dès 0,5 s, 5 clics
+0,9. Paramètres par défaut (force 0,7). Valeurs exactes de
l'exécution des tests :

| Mesure | Avant | Après | Delta |
|---|---|---|---|
| RMS fenêtre bruit | −27,74 dBFS | −44,76 dBFS | réduction 17,02 dB |
| RMS fenêtre voix | −10,89 dBFS | −11,59 dBFS | −0,70 dB |
| SNR voix/bruit | 16,85 dB | 33,18 dB | +16,33 dB |
| RMS ronflement 50 Hz | −29,05 dBFS | −45,20 dBFS | réduction 16,15 dB |
| Crête | −0,58 dBFS | −6,64 dBFS | −6,06 dB (clics retirés) |
| Clics corrigés | — | 5/5 | plafond non déclenché (0 dB) |

Ces chiffres prouvent le contrat sur ce signal construit, pas une
qualité de restauration : le gain anti-bruit simulé exploite la fenêtre
bruit déclarée et le ronflement est stationnaire par construction.

## Preuve

```bash
PYTHONDONTWRITEBYTECODE=1 python3 -m unittest \
  yourcut.catalogue.dialogue_restore_sim.tests.test_dialogue_restore_sim
# Ran 14 tests — OK
```

14 tests : aperçu/appliqué/hash original préservé/entrée non mutée,
déterminisme, stéréo, silence sans faux nombre, aller-retour dict ;
refus négatifs : force hors bornes/NaN/infini/booléen/texte, autres
paramètres bornés, licence modèle inconnue/absente/propriétaire et
GPL/AGPL, asset_id chemin/URL/traversal, écrasement original, champs
`path`/`filter`/unités forgées/NaN sérialisé, échantillon NaN/|x|>4,
canaux inégaux, fréquence non entière/hors bornes, fenêtres
chevauchantes/hors signal, aperçu absent/forgé/retouché/signal
différent, force nulle sans effet, perte voix excessive (et sa
désactivation explicite). Passe critique avant livraison : le bloc
`units` de `from_dict` était ignoré sans revérification — corrigé
(accepté seulement exact) avec test négatif.

## Non vérifié / reste exact

- **Moteur réel** : aucun. Ni le FFmpeg existant (`afftdn`, `adeclick`,
  notches) ni un modèle IA (type DeepFilterNet) n'ont été exécutés ni
  comparés à cette simulation ; le dereverb simulé est une soustraction
  retardée grossière, sans rapport prouvé avec une réverbération
  réelle ; le retrait de ronflement par projection suppose un
  ronflement stationnaire et peut retirer une harmonique de voix à
  150/250 Hz — non mesuré sur voix réelle.
- **Écoute réelle** : aucune. Intelligibilité, artefacts musicaux du
  gain de trame, pompage, voix réelle bruitée : non entendus, non
  mesurés. Les chiffres synthétiques du README moteur (−8,55 dB bruit,
  clic −22,93 dB) ne sont pas reproduits ici.
- **Licence modèle réelle** : le contrat refuse l'inconnu, mais rien ne
  vérifie que la licence déclarée est celle du modèle effectivement
  chargé, ni ses poids/données d'entraînement ; cette vérification
  appartient à la zone moteur/licence avant tout branchement.
- **Branchement** : aucun outil MCP, aucune UI, aucune approbation
  réelle consommant `preview_id`, aucune persistance d'asset dérivé ;
  l'exposition `yourcut.audio.dialogue_clean` (et variantes 521-527)
  reste à faire par les zones concernées, MCP en dernier.
