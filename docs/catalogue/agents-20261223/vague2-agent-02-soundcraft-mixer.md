# Vague 2 — Agent 02 : SoundCraft mixer / automation / inserts (validation typée)

Date : 2026-12-23. Base HEAD `3564f4c`. Aucun push, aucun secret, aucun achat.
Fichiers partagés non touchés (`registry*`, `scopes.py`, `server.py`,
manifeste, `PROGRESS*`, `soundcraft_tools.py` — les modifications de ces
fichiers présentes dans l'arbre sont celles d'autres agents en parallèle).
Skill lu : `video-sound-design` (crête ≤ −1 dBFS, ducking voix ≈ −10 dB,
mesurer faute d'écouter). Rapport source : `agent-02-soundcraft-mixer-inserts.md`.

## Livré (disjoint, non branché)

- `yourcut/mcp/soundcraft_mixer_ops.py` — validation typée fail-closed +
  traduction vers les commandes moteur réelles (`mix.*` / `automation.*`
  de `craft/soundcraft/crates/engine/src/cmd/mix.rs`). Aucun processus
  lancé, aucune importation des fichiers partagés.
- `yourcut/mcp/tests/test_soundcraft_mixer_ops.py` — 14 tests pur Python.

### Contrat implémenté

- **Allowlist fermée de plugins** (zone EQ/comp/de-esser/reverb/delay/limiter) :
  `eq_7band` (23 params), `eq_1band`, `compressor`, `de_esser`,
  `room_reverb`, `plate_reverb`, `mod_delay`, `maximizer`, alias MCP
  `limiter` → `maximizer`. Tout autre id (plugin libre, CLAP/VST, chemin,
  casse différente) refusé `invalid_argument`, jamais transmis.
- **Params bornés** = bornes moteur `ParamInfo` relues dans
  `crates/dsp/src/plugins/{eq,dynamics,reverb,modulation}.rs`, resserrées
  selon le rapport §3 : gains EQ ±18 dB (moteur ±24), input/output ±12,
  Q pics 0,3..10 / shelves 0,3..2, pentes choix 6/12/18/24 dB/oct
  (→ index moteur), compressor threshold −48..0, ratio 1..20, attack
  0,1..300 ms, release 10..1000 ms, makeup 0..24, mix 0..100 %,
  lookahead 0..10 ms ; de-esser freq 3000..12000 Hz, range 0..20 dB ;
  reverbs decay 0,1..10 s, pre_delay 0..250 ms, damping 1000..20000 Hz,
  low_cut 20..1000 Hz ; delay time 1..2000 ms, feedback ±90 % (moteur
  ±99) ; maximizer threshold −24..0, **ceiling −12..−0,3 dB**, release
  1..1000 ms. Hors bornes = refus, jamais de clamp silencieux.
- **Refus explicites** : `de_esser.listen=true`, `compressor.limiter=true`
  (route limiter/maximizer), NaN/infini, booléen à la place d'un nombre,
  paramètre/champ inconnu, slot hors 0..9, bascule bypass implicite,
  `insert_move` même slot, bus vide/contrôle, ducking même piste.
- **Strip** : volume −60..+12 dB, trim −24..+24, pan −1..1 (index 0/1
  optionnel, sinon symétrique L/R comme `soundcraft_tools`), mute/solo/
  solo_safe/phase_invert booléens stricts, `automation_mode` énuméré
  (`off|read|touch|latch|touch/latch|write|trim`, ids du spec moteur).
- **Sends** : create/update/delete, level −60..+6 dB, pan −1..1, mute,
  pre_fader booléens stricts.
- **Automation bornée par lane** (trou P0 n°2 du rapport fermé côté
  validation) : lane typée structurée uniquement (`volume` −60..+12,
  `pan` −1..1, `mute` 0/1, `send_level` −60..+6 / `send_pan` /
  `send_mute` par slot, `plugin` + slot + `plugin_id` allowlisté +
  `param` du catalogue → bornes du param ; choix/pentes non
  automatisables refusés). Chaîne libre `plugin:a:<id>` refusée. Points
  en lot 1..512, `at_samples` strictement croissants ; `write_range` et
  `clear` bornés idem ; `automation.ducking` amount 0..24 dB, attack
  1..1000 ms, release 10..5000 ms, merge_gap 0..5000 ms (défauts moteur
  10/100/400/250 si absents). Aucun sidechain externe promis (le moteur
  n'en a pas : ducking = automation écrite).
- **Warnings non bloquants** : reverb/delay en insert mix > 50 %
  (préférer send), reverb low_cut < 150 Hz, cumul gains EQ positifs
  > 12 dB, ceiling maximizer > −1 dB (cible crête du skill).
- `plugin_catalog()` lecture : ids + params + bornes + alias, pour
  l'outil de lecture à brancher.

## Preuve (sortie réelle, 2026-12-23)

```
$ python3 -m unittest yourcut.mcp.tests.test_soundcraft_mixer_ops -v
...
Ran 14 tests in 0.014s
OK
```

Couverture : bornes aux limites et hors limites de chaque plugin,
plugin libre refusé (8 formes), `listen=true` / `compressor.limiter=true`
refusés, automation volume +200 dB refusée, lane plugin hors bornes
refusée, traductions exactes vérifiées commande par commande
(`mix.insert`, `mix.insert_params`, `mix.send_level`,
`automation.set_point` `plugin:c:threshold`, `automation.ducking`, …).

## Intégration requise (agent intégrateur, fichiers partagés)

1. Brancher dans `soundcraft_tools.py`/`registry_tools.py` : pour
   `insert_create`/`insert_update`/`send_*`/`automation_set`/`track_mix`,
   passer par `translate_mixer_operation` au lieu de la validation forme
   actuelle (plugin libre `_str`, params non bornés `_params_obj`,
   automation `value` −144..1000, volume/send −144..+12). Conserver
   approbation du plan exact + scopes write existants ; remonter
   `warnings` dans l'aperçu.
2. `insert_update` exige désormais `plugin_id` (bornes) : l'intégrateur
   doit vérifier qu'il correspond au plugin réellement dans le slot
   (lecture session) ou le résoudre lui-même depuis l'état — sinon une
   IA pourrait déclarer un autre plugin que celui du slot (les bornes
   appliquées seraient celles du plugin déclaré ; le moteur refuse les
   params inconnus du vrai plugin, mais pas un param homonyme hors
   bornes resserrées).
3. Exposer `plugin_catalog()` en lecture (scope read) ; ajouter les
   kinds `strip_update` étendu (trim/solo_safe/phase/automation_mode),
   `insert_bypass/move`, `send_delete`, `automation_write_range/clear/
   ducking` au manifeste/guide si retenus.
4. Tests moteur à ajouter côté intégration (rapport §4) : aller-retour
   session réelle + relecture, preuves audio mesurées (EQ, réduction
   comp, ceiling, queue reverb, échos delay, ducking −10 dB ±1).

## Non vérifiés (explicites)

- Aucune exécution moteur dans ce lot : traduction validée en pur
  Python uniquement ; aller-retour `soundcraft-cli`, rendu et mesures
  audio non faits ici.
- Représentation moteur des toggles/choix supposée numérique 0/1 et
  index (cohérent avec `insert_params` numérique) : à confirmer par
  l'aller-retour moteur de l'intégrateur.
- Lanes `send_<a-j>_pan` / `send_<a-j>_mute` : variantes `AutoParam`
  présentes dans le moteur (`current_value`), mais chaîne d'id exacte
  non relue dans `AutoParam::parse` — à confirmer avant branchement ;
  `send_<a-j>_level` et `plugin:<a-j>:<param>` sont dans le spec moteur.
- État des fichiers partagés modifiés en parallèle par d'autres agents :
  non évalué. Aucun commit/push effectué par cet agent.
