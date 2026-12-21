# Voix YourCut — Kokoro prédéfinie, Pocket clonage sous consentement

Contrat typé seulement (`VoiceJob`), aucun chemin libre pour l'IA :
les assets passent par un registre confiné, la sortie atterrit dans un
dossier de job isolé (supprimé en cas d'échec, aucun partiel accepté),
et la synthèse est déléguée à un *runner* injecté par l'hôte
(processus séparé / dépendance optionnelle).

## Deux moteurs, deux contrats disjoints

- **Kokoro** — voix **prédéfinies** du catalogue fermé `catalog.py`
  (`ff_siwis` fr, `af_heart`/`am_michael`/`am_adam` en ; langue du job
  = langue de la voix). Un job Kokoro ne peut porter ni audio de
  référence, ni profil cloné, ni document de consentement : le
  clonage par Kokoro est structurellement impossible.
- **Pocket TTS** — clonage depuis un enregistrement de référence
  (WAV 3–120 s, asset confiné), **uniquement** avec un consentement
  JSON complet (ci-dessous), validé **avant** que le runner puisse
  être atteint. Consentement absent/incomplet/expiré/révoqué/hors
  portée = blocage `ConsentError` (code stable), zéro audio produit.
  Pas de repli silencieux vers une autre voix.

## Consentement JSON complet (`yourcut.voice-consent/1`)

Schéma documentaire : `consent.schema.json` ; le validateur
`consent.py` fait foi. Aucun champ manquant, aucun champ inconnu,
clés dupliquées refusées. Champs : `schema`, `consent_id`,
`subject_id`, `signed_name`, `voice_profile_id`,
`reference_audio_sha256` (lie le consentement à **cet**
enregistrement exact — un autre fichier, même de la même personne,
est refusé), `purposes` (`narration|dialogue|podcast|accessibility`),
`languages`, `commercial_use`, `granted_at`, `expires_at`
(consentement perpétuel refusé, validité max 5 ans, fuseau horaire
obligatoire), `status` (`granted`), `revoked_at` (`null`),
`statement_version` (1), et `attestations` toutes à `true` :
propriétaire de la voix ou autorisé par lui, compréhension du
clonage synthétique, reconnaissance de l'obligation de divulgation
« voix IA ». Le job doit en plus être dans la portée (profil,
enregistrement, finalité, langue, usage commercial) et dans la
fenêtre de validité. Les erreurs n'échoent jamais les données
personnelles ; le résultat ne porte que `consent_id` comme provenance.

## Aucun poids bundlé

YourCut ne distribue et ne télécharge **aucun** poids Kokoro/Pocket
(`weights_bundled=False`, garde au démarrage si un fichier de poids
apparaît dans le package, dossier modèle refusé s'il est dans le
package). L'hôte fournit un répertoire externe avec les poids obtenus
par l'utilisateur sous leur licence amont (Kokoro : `kokoro-v1.0.onnx`
+ `voices-v1.0.bin` attendus ; Pocket : le runner hôte résout ses
poids dans le répertoire fourni). Sans poids configurés ou sans
runner : erreur explicite, rien n'est généré ni téléchargé.

## Texte et sortie

Texte ≤ 10 000 caractères, découpé en blocs ≤ 2 500 (skill voix off),
comptage de caractères exposé dans plan/résultat. Sortie WAV vérifiée
(durée > 0, taux d'échantillonnage, SHA-256). Cible −16 LUFS portée
par le résultat mais **mesurée à l'étape mixage/QA**, pas ici ;
qualité de synthèse non écoutée (`unverified` du résultat).

## Tests (aucune génération réelle requise)

Runner factice injecté : consentement refusé ⇒ runner jamais appelé
et aucun fichier ; consentement accepté ⇒ audio factice vérifié.

```bash
python3 -m unittest discover -s yourcut/engines/voice/tests
```
