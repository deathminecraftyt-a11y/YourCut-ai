# Voix traduction / doublage IA — prototype simulé

Prototype pur, zone exclusive : `yourcut/catalogue/voice_translate_sim/`
(`contract.py`, `test_contract.py`, `__init__.py`) + ce document.
Aucun câblage produit, **aucune synthèse réelle, aucune traduction
réelle, aucun audio**, aucun secret, aucun MCP, aucun commit/push.
Catalogue 1320 : id 607 `yourcut.voice_translate` (traduction vocale,
`a_creer`) et id 608 `yourcut.ai_dubbing_create` (doublage automatique,
`moteur_separe`) — aucune chaîne STT→MT→TTS alignée n'existe ; ce
contrat fige ce que le futur moteur séparé devra respecter.
Conventions reprises en lecture seule des prototypes voisins
`voice_consent_v3_sim` (consentement v3) et `captions_translate_sim`
(langues fermées, aperçu hashé, licences) sans les modifier ni les
importer.

## Contrat simulé

- **Deux modes vocaux fermés** : `preserve_original` (voix d'origine
  préservée/clonée) et `synthetic_stock` (voix générique de catalogue,
  aucun clonage). Tout autre mode refuse (`voice_mode_unknown`).
- **Consentement voix v3, un par locuteur** (`preserve_original`) :
  claim `yourcut.voice-consent/3` lié compte `qacct_…` + locuteur +
  voix `voice_…` + usages + fenêtre `[granted_at, expires_at)` ≤ 366 j
  + version/empreinte du texte (version `3.x` exigée, v2 refusée).
  Couverture exacte des locuteurs : locuteur sans consentement,
  consentement pour un locuteur absent, doublon de locuteur, ou même
  voix clonée pour deux locuteurs = refus. Usages fermés
  `preview_internal` / `publication_noncommercial` /
  `publication_commercial` ; le commercial n'est jamais implicite
  (`usage_not_covered_commercial` distingué). Aucun champ de preuve ou
  secret n'est admis dans le claim (champ inconnu = refus, jamais
  recopié dans le résultat).
- **Double vérification** : contrôles locaux fail-closed **plus**
  vérificateur injecté autoritatif (authenticité, révocation, preuve
  d'identité, registre des textes) qui doit répondre `True` strict —
  absent, en exception ou truthy = refus. Appelé à l'aperçu **et à
  l'application** : une révocation entre les deux bloque. Il n'est
  jamais appelé sur une entrée structurellement invalide ni sur un
  aperçu altéré (pas d'oracle).
- **Mode stock sans consentement** : `consents` doit être vide, chaque
  locuteur mappé vers une voix `stock_…` présente dans un registre
  injecté et compatible avec la langue cible ; registre absent =
  refus. Une voix `voice_…` (clonée) dans ce mode refuse.
- **Langue fermée** : source et cible dans
  `{ar, de, en, es, fr, it, ja, ko, nl, pt, zh}`, codes exacts sans
  normalisation (`EN`, `en-US`, `english` refusés), cible ≠ source,
  direction `rtl` pour `ar`.
- **Candidat injecté aligné 1-1** : la traduction arrive de
  l'extérieur ; ni réordonnancement, ni ajout/retrait, ni retiming,
  ni changement de locuteur. Segments monotones sans chevauchement
  (400 ms–7 s, piste ≤ 1 h, ≤ 600 segments, ≤ 16 locuteurs),
  placeholders `{nom}` et nombres préservés, texte NFC sans caractère
  de contrôle ni override bidi.
- **Licences des 3 étages** STT/MT/TTS : allowlist SPDX permissive
  (MIT, Apache-2.0, BSD-2/3, CC-BY-4.0 avec attribution) ;
  CC-BY-NC, GPL/AGPL, propriétaire ou inconnu refusés ici (moteur
  séparé après décision explicite). Usage commercial ⇒
  `commercial_use=true` exigé sur les trois étages.
- **Aperçu obligatoire** : diff source→cible par segment, estimation
  de durée parlée (heuristique ms/caractère par langue, **signalement
  seulement** : `timing_overflow_risk` / `timing_underfill`, jamais un
  refus), bindings de consentement, modèles, TTL 15 min, hash SHA-256
  à domaine séparé sur JSON canonique.
- **Application = plan, pas d'audio** : seul l'aperçu exact approuvé
  par son hash s'applique ; altération, hash différent, aperçu expiré
  (borne incluse) ou aperçu fabriqué à hash auto-cohérent mais contenu
  invalide (revalidation complète) refusent. Le plan porte
  `synthesis="not_executed"` et `audio=None`.
- **Fail-closed partout** : schéma strict, types stricts (booléen ou
  float là où un int est attendu = refus, valeurs non-hashables
  incluses), aucun résultat partiel (`ok=False`, sortie `None`).

## Preuves

```bash
cd ~/workspace/YourCut-ai
PYTHONDONTWRITEBYTECODE=1 python3 -m unittest \
  yourcut.catalogue.voice_translate_sim.test_contract
# Ran 39 tests in 0.009s — OK
```

39 tests, dont les négatifs : consentement v2/texte 2.x, locuteur sans
consentement, consentement en trop, voix partagée entre locuteurs,
rejeu inter-comptes, expiration à la borne, commercial non couvert,
vérificateur absent/en exception/truthy, champ secret dans le claim,
révocation entre aperçu et application, voix stock inconnue/mauvaise
langue/registre absent, variantes de langue, candidat réordonné/
retimé/locuteur changé/ajouté/retiré, placeholder et nombre perdus,
bidi, licences NC/copyleft, attribution CC-BY manquante, aperçu
altéré/expiré/fabriqué.

Passe critique (critic-loop) après la première version verte :
fuzz de 300 sondes de types hostiles (chaque champ de requête, de
candidat et d'aperçu × `None`/int/float/bool/liste/dict/bytes/objet)
→ **0 crash**, refus propres uniquement ; durcissements ajoutés et
testés : version de texte `3.x` exigée localement, cohérence
stats/flags/estimation/direction revérifiée à l'application.

## Non vérifié / hors périmètre (explicite)

- **Aucun moteur réel** : STT, MT, TTS/doublage, alignement labial,
  séparation voix/musique, mixage et loudness du doublage ne sont ni
  branchés ni testés ; l'estimation ms/caractère est une heuristique
  de simulation, pas une mesure de débit vocal réel.
- **Consentement réel** : émission/vérification de la preuve
  d'identité, registre des textes v3, fraîcheur des révocations,
  persistance durable et valeur juridique restent au chantier
  consentement v3 / serveur Quantum ; ici le vérificateur est un faux
  injecté et le claim n'est qu'une liaison déclarative contrôlée.
- **Voix stock réelles** : aucun catalogue de voix génériques ni
  licences associées vérifiés ; le registre est injecté par l'appelant.
- **Qualité de traduction** : fidélité, registre, noms propres et
  adaptation au créneau temporel réel (vitesse TTS, pauses) non
  évalués ; seuls placeholders/nombres/alignement sont contrôlés.
- Intégration timeline/export, UI d'aperçu, jobs et MCP `yourcut.*`
  (dernière étape) : non concernés.
