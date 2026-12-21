# Contrat transcription IA — prototype simulé

Zone exclusive : `yourcut/catalogue/transcription_contract_sim/`
(`contract.py`, `fixtures.py`, `__init__.py`,
`test_transcription_contract_sim.py`) + ce document.
Logique pure : aucun modèle téléchargé ou exécuté, aucun fichier média
lu, aucun réseau, aucune intégration MCP (dernière étape, hors zone),
aucun commit/push par cet agent.

## Contrat simulé

- **Asset** : `asset_id` opaque uniquement
  (`[A-Za-z0-9][A-Za-z0-9_-]{2,127}`) ; chemins et URL refusés. La
  forme dict est stricte : toute clé inconnue (`path`, `url`, …) ou
  manquante est refusée (`payload_keys`).
- **Segments** : temps en millisecondes entières (flottants, `bool`,
  NaN refusés), `0 ≤ start < end ≤ duration_ms` (durée ≤ 24 h dans la
  simulation), starts monotones, **chevauchement refusé**
  (`segment_overlap`) ; segments qui se touchent (`end == start`
  suivant) autorisés. Au moins 1 segment, max 10 000.
- **Texte** : non vide après strip (`empty_text`), une seule ligne,
  max 500 caractères, `-->` et caractères de contrôle/bidi refusés
  (ils casseraient ou détourneraient SRT/VTT).
- **Langue** : code déclaré type `fr` / `fr-BE` (`und`, `FR`,
  `français` refusés) + `language_confidence`.
- **Confiances** (langue et par segment) : nombre fini dans [0, 1] ;
  hors borne, infini, NaN et `bool` refusés avec codes distincts
  (`confidence_range`, `confidence_nan`, `confidence_type`).
- **Locuteurs** : optionnels (`None` ou jeton `[A-Za-z0-9_-]{1,64}`,
  ex. `SPEAKER_00`) ; noms avec espaces/deux-points refusés.
- **Modèle épinglé** : nom + version exacte `x.y.z`
  (`latest`, `>=1.2.3`, `1.2` refusés :
  `model_version_not_pinned`) + licence déclarée non vide (jeton
  simple type `MIT`, `Apache-2.0`). Le contrat ne vérifie pas que le
  modèle ou la licence existent réellement.
- Erreurs : `ContractError(ValueError)` avec attribut `code` stable.

## Export SRT/VTT et aller-retour

- SRT : indices `1..n`, timing `HH:MM:SS,mmm`, locuteur en préfixe
  `[SPEAKER_00] texte` (le texte commençant par un tel préfixe est
  refusé à la construction pour garder l'aller-retour non ambigu).
- WebVTT : en-tête `WEBVTT`, timing `HH:MM:SS.mmm`, locuteur en
  `<v SPEAKER_00>texte</v>`, échappement `& < >`.
- `parse_srt` / `parse_vtt` sont des parseurs **stricts du format
  exporté ici** (1 ligne de texte par cue ; NOTE/STYLE/identifiants
  VTT tiers refusés), avec revalidation monotonie/chevauchement.
- **Perte assumée** : SRT/VTT ne conservent que les cues
  (temps, texte, locuteur). Confiances, langue, modèle et `asset_id`
  ne survivent pas à l'aller-retour sous-titres ; ils vivent dans le
  contrat/`to_dict()`.

## Fixture déterministe

`fixture_transcript()` : `asset_demo_001`, 12 000 ms, `fr-BE`
(confiance 0,97), modèle fictif `sim-whisper` 1.2.3 / MIT (ne prétend
ni exister ni porter cette licence en réel), 3 segments dont 2
locuteurs, 1 sans locuteur, segments 1-2 qui se touchent, texte
exerçant l'échappement VTT (`Gain < 3 dB & voix claire.`).
Sorties dorées `EXPECTED_SRT` / `EXPECTED_VTT` dans `fixtures.py`.

## Preuves exactes (2026-12-21)

Commande (isolée, sans importer le reste du dépôt, `-B` = pas de
`__pycache__`) :

```sh
cd /tmp && PYTHONPATH="$HOME/workspace/YourCut-ai/yourcut/catalogue/transcription_contract_sim" \
  python3 -B -m unittest test_transcription_contract_sim -v
# Ran 33 tests in 0.004s — OK (EXIT=0)
```

33 tests : fixture déterministe, goldens SRT/VTT, aller-retours cues
égaux, dict aller-retour, bornes de confiance 0/1 acceptées, et
refus négatifs (chevauchement, non-monotonie, hors durée,
`end ≤ start`, temps flottant/bool/NaN, texte vide/`-->`/contrôle,
locuteur invalide, confiances hors [0,1]/NaN/infini/bool — segment
et langue —, `asset_id` chemin/URL, langue non déclarée, modèle non
épinglé/sans licence, clés dict inconnues/manquantes, SRT/VTT mal
formés, chevauchement à l'import, sous-titres vides).

Empreintes des exports de la fixture :

- SRT : 220 octets,
  sha256 `df479da1177b992bdf69fd16c70d2ba1fe2433e133873ea2abd6d9e90986b78c`,
  `roundtrip_cues_equal=True`, `srt_golden=True`
- VTT : 239 octets,
  sha256 `08ede10a182a916315872c891c4a957f47e7bbb0a37002f9fbd5f7ad58058a2b`,
  `roundtrip_cues_equal=True`, `vtt_golden=True`

Un premier lancement a échoué sur l'import direct de `fixtures.py`
(import relatif hors package) ; corrigé par import de repli, puis
33/33 verts. L'import en package
(`yourcut.catalogue.transcription_contract_sim`) est prévu par les
tests mais n'a pas été exercé dans cette preuve isolée.

## Limites de la simulation (critic-loop)

- Transcription vide (silence) refusée : décision à confirmer avant
  intégration réelle.
- Pas de timestamps mot à mot dans ce contrat (segments seulement) ;
  les captions mot à mot prouvées ailleurs devront s'y brancher ou
  l'étendre.
- Langues à sous-tag script (`zh-Hans`) et licences composées
  (`MIT OR Apache-2.0`) refusées par les regex simples actuelles.
- Texte multiligne refusé ; un vrai moteur devra découper en cues.
- Bornes 24 h / 10 000 segments / 500 caractères : garde-fous de
  simulation, pas des limites produit validées.

## Non-vérifiés

- Modèle réel faster-whisper : aucun téléchargement, aucune exécution.
- Précision de transcription, diarisation réelle, confiance réelle
  du moteur, performance, mémoire : non mesurés.
- Existence/licence réelles d'un modèle épinglé : non vérifiées.
- Compatibilité des SRT/VTT exportés avec lecteurs/éditeurs tiers :
  seul l'aller-retour avec les parseurs stricts d'ici est prouvé.
- Intégration au pipeline captions, à l'UI et au MCP Quantum :
  hors zone, MCP en toute dernière étape.
