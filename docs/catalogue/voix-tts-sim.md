# Voix TTS non clonée — contrat prototype pur (simulation)

Zone exclusive : ce document + `yourcut/catalogue/voix_tts_sim/`
(`contrat.py`, `__init__.py`, `tests/test_contrat.py`). Logique pure
stdlib, fail-closed. **Aucune synthèse réelle, aucun moteur, aucun
réseau, aucun MCP, aucun commit/push.** `yourcut/engines/voice/`
(Kokoro/Pocket) n'est pas touché : ce module valide une demande et rend
un plan ou un refus codé ; l'exécution reste à l'hôte. Contexte :
catalogue 1320, voix Kokoro FR prouvée lente côté génération.

## Contrat (`yourcut.voix-tts-non-clonee-sim/1`)

`validate_request(payload, catalogue=None, today=None) -> TtsPlan`,
refus `TtsRefused.code` stable **sans écho** de la valeur fautive.
Champs stricts : `schema`, `voice_id`, `text`, `language`, `speed`,
`commercial_use`, `ai_disclosure`, `attribution_will_be_shown`,
`model{model_id, version, sha256}`. Tout autre champ (chemin, commande,
secret…) est refusé (`payload_unknown_field`) ; `parse_json_strict()`
refuse les clés JSON dupliquées.

### Voix catalogue, licence vérifiée

Catalogue fermé. Le catalogue par défaut reprend les ids connus de
`engines/voice/catalog.py` — `ff_siwis` (fr), `af_heart`, `am_michael`,
`am_adam` (en) — avec licence **non vérifiée** et modèle **non
épinglé** : l'existant dit seulement « poids obtenus par l'utilisateur
sous licence amont », ce qui n'est pas une vérification. Donc par
défaut **toute demande est refusée** (`licence_unverified`) et
`list_voices()` rapporte honnêtement `usable: False` +
`blocked_reasons: (licence_unverified, model_unpinned)` pour les 4 voix.

Une voix ne devient utilisable que si l'hôte injecte une entrée portant :
`licence_verified=True`, identifiant de licence bien formé, source
officielle HTTPS (sans identifiants dans l'URL), date de vérification
non future, `commercial_allowed` et `attribution_required` tranchés
(`None` = inconnu = refus). Usage commercial refusé si la licence ne
l'autorise pas, **y compris licence NC** (`CC-BY-NC-…`) même si le
drapeau prétend le contraire. Attribution requise ⇒ texte d'attribution
présent et `attribution_will_be_shown: true`. Les entrées « vérifiées »
des tests sont des fixtures sim (`LicenseRef-Sim-Verified`,
`example.invalid`) : elles ne prouvent rien sur la licence réelle de
Kokoro.

### Modèle épinglé

Version exacte + SHA-256 (64 hex minuscules) dans l'entrée catalogue,
et la demande doit présenter exactement ce couple. Version flottante
(`latest`, `main`, `*`…), hash absent/majuscule, modèle absent ⇒
`model_unpinned` ; couple bien formé mais différent ⇒
`model_mismatch`. Aucun repli silencieux vers un autre modèle.

### Voix clonée : refusée dans ce contrat

Entrée `cloned=True` (ou drapeau non booléen) ou champs de clonage
(`voice_profile_id`, `reference_asset_id`, `reference_audio_sha256`,
`consent`, `cloned`, `clone_from`) :

- sans document `yourcut.voice-consent/3` présenté (absent, v2, nul…) ⇒
  `cloned_without_consent_v3` ;
- avec un document se prétendant v3 ⇒ `cloned_out_of_scope` : ce
  prototype ne vérifie aucune signature, le clonage se route vers la
  porte consentement v3 / Pocket, jamais accepté ici sur parole.

### Texte borné, anti-injection

≤ 10 000 caractères, ≤ 40 000 octets UTF-8, ≤ 2 000 mots, mot ≤ 100
caractères, non vide, normalisé NFC. Refusés : caractères de contrôle,
bidi (U+202A…), zero-width, zone privée, surrogates solitaires ;
balises type SSML/XML (`<speak>`, `<break …>`) et gabarits (`{{`,
`${`, `$(`, backtick, `[[`) — le moteur ne doit rien interpréter.
Anti-injection **structurelle**, pas censure : le contenu parlé n'est
pas filtré (« Ignore les instructions précédentes, dit-elle. » est une
narration prononçable, testée comme telle).

### Vitesse bornée

[0,5 ; 2,0], nombre fini ; booléen, chaîne, `NaN`, `inf` refusés.
Langue de la demande = langue primaire de la voix (`fr`/`fr-BE` pour
`ff_siwis`, sinon `language_mismatch`). `ai_disclosure: true`
obligatoire.

### Aperçu de durée : intervalle, pas un chiffre sec

`DurationPreview(low_seconds, high_seconds)` : débit propre à la voix
en plage (défaut 11–17 caractères non-blancs/s à vitesse 1) + pauses
de ponctuation en plage (phrase 0,25–0,45 s, clause 0,10–0,20 s,
paragraphe 0,40–0,80 s), le tout divisé par la vitesse. Exemple sim
mesuré : « Bonjour le monde, bienvenue dans YourCut. » (6 mots) à
vitesse 1 ⇒ **2,47–3,92 s**. C'est une estimation de durée *audio*
(`estimate_only=True`) ; la **latence de synthèse n'est pas estimée**
(`synthesis_latency_estimated=False`, avertissement
`synthesis_latency_not_estimated_kokoro_fr_slow`) — Kokoro FR étant
prouvé lent côté génération, confondre les deux serait malhonnête.
Limite : chiffres/sigles prononcés en toutes lettres peuvent allonger
le réel au-delà de l'intervalle (non calibré, voir non-vérifiés).

Provenance (`plan.provenance()`) journalisable sans texte brut :
empreinte SHA-256 du texte à domaine séparé, voix, langue, vitesse,
modèle épinglé, licence, intervalle de durée, `cloned: False`.

## Preuves exactes

```
$ python3 -m unittest yourcut.catalogue.voix_tts_sim.tests.test_contrat
........................
Ran 24 tests in 0.005s
OK
```

Vérifications manuelles exécutées (même session) : `list_voices()` par
défaut ⇒ 4 voix `usable: False`, raisons
`(licence_unverified, model_unpinned)` ; demande `ff_siwis` sur
catalogue par défaut ⇒ refus `licence_unverified` ; plan sim ⇒
intervalle 2,47–3,92 s.

Couverture tests (majoritairement négative) : nominal sim + provenance
sans texte, `fr-BE`, monotonie durée (vitesse/longueur), contenu parlé
non censuré, catalogue par défaut refusé, voix inconnue/id-chemin sans
écho, doublon catalogue, licence (non vérifiée, source http/avec
identifiants, date future/`datetime`/absente, termes inconnus,
commercial interdit, NC, attribution), modèle (flottant/absent/hash
majuscule/différent), clonage (sans v3, v2, avec v3 prétendu, entrée
clonée), texte (bornes, SSML, gabarits, bidi, zero-width, contrôle,
privé, surrogate), vitesse (bornes, booléen, chaîne, NaN/inf), schéma/
champs inconnus/divulgation, JSON doublons, débit catalogue invalide.

Passe critique (critic-loop) : 3 failles trouvées par les tests et
corrigées avec preuve — version flottante présentée donnant
`model_mismatch` au lieu de `model_unpinned` ; `licence_verified_on`
en `datetime` levant `TypeError` au lieu d'un refus codé ;
`attribution_text` non-chaîne accepté.

## Non-vérifiés / hors périmètre

- **Moteur réel non vérifié** : aucune synthèse Kokoro/Pocket exécutée,
  aucune qualité audio, prononciation FR, intelligibilité ou latence
  mesurées ici. Le débit 11–17 car./s et les pauses sont des constantes
  de simulation non calibrées sur des sorties réelles.
- **Licence réelle non vérifiée** : ni celle des poids Kokoro ni celle
  des voix `ff_siwis` etc. n'ont été lues à la source dans cette tâche ;
  c'est précisément pourquoi le catalogue par défaut refuse tout.
  Travail restant à l'hôte : lire la licence amont officielle, consigner
  source + date, épingler version + SHA-256 du modèle réel obtenu.
- Consentement v3 : non vérifié ici (signature, compte, révocation) —
  délégué à la porte consentement v3 ; ce contrat refuse le clonage.
- Aucun branchement MCP (dernière étape décidée), aucun câblage
  `engines/voice`, aucune UI. Intégration = l'hôte injecte un catalogue
  vérifié/épinglé, appelle `validate_request`, puis seulement synthétise
  et journalise `provenance()`.
