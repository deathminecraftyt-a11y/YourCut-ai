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

## Consentement JSON signé (`yourcut.voice-consent/2`)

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
`statement_version` (1), `attestations` toutes à `true`
(propriétaire de la voix ou autorisé par lui, compréhension du
clonage synthétique, reconnaissance de l'obligation de divulgation
« voix IA »), et le bloc `signature`. Le nom déclaré seul ne prouve
rien : la signature couvre le JSON canonique de tous les autres
champs (séparation de domaine) ; toute modification après signature
(portée, dates, profil, hash de référence…) invalide le document.

- **`ed25519`** (préféré) : le sujet de la voix (ou son signataire
  autorisé) garde la graine privée ; YourCut ne détient que la clé
  publique, dans le magasin de confiance fourni par l'hôte
  (`VoiceEngine(consent_trust=ConsentTrust(signers=(TrustedSigner…)))`).
  Vérification RFC 8032 en bibliothèque standard pure (aucune
  dépendance `cryptography`/PyNaCl dans ce dépôt), vecteurs de test
  RFC vérifiés. Limite : la signature Python pure n'est pas durcie
  contre les canaux auxiliaires — `sign_consent` avec une graine
  Ed25519 se fait côté signataire, jamais sur l'hôte YourCut ; la
  vérification ne touche que des données publiques.
- **`hmac-sha256`** (repli) : MAC symétrique, clé ≥ 32 octets gardée
  au coffre de l'hôte. Limites : tout détenteur de la clé peut
  forger un consentement (pas de non-répudiation, signataire =
  vérificateur) ; cela prouve seulement une émission par un flux
  détenant la clé du coffre, pas la signature personnelle du sujet.

Fail-closed : sans magasin de confiance, clé inconnue/révoquée/
expirée, algorithme ou signataire différent de celui épinglé pour le
`key_id`, clé liée à un autre `subject_id`, `signed_at` hors fenêtre
de validité ou futur, consentement expiré/révoqué (statut signé ou
listes hôte `revoked_consent_ids`/`revoked_key_ids`) = blocage avant
le runner. Le job doit en plus être dans la portée (profil,
enregistrement, finalité, langue, usage commercial) et dans la
fenêtre de validité. Provenance sans donnée personnelle :
`ConsentRecord.provenance()` (`signer_id`, `key_id`, `algorithm`,
`signed_at`, hash du document et de la charge signée). Les erreurs
n'échoent jamais les données personnelles.

**Migration v1** : un document `yourcut.voice-consent/1` (sans
signature) se lit encore, marqué `authenticated=False`/`legacy=True`
(lecture seule, inspection/migration), mais n'autorise **jamais** le
clonage (`consent_unauthenticated`). Migrer = le signataire re-signe
le contenu en v2 (`sign_consent`) après ré-attestation ; aucun
upgrade automatique.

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

## Consentement v3 + runner Kokoro réel (2026-12-21)

- Schéma `yourcut.voice-consent/3` : v2 + liaison `engine="pocket"`,
  bloc `disclosure` signé (`required=true`, hash du texte de
  divulgation « voix IA » reconnu), `statement_version=2`,
  attestation `understands_revocation`, **Ed25519 seul** (repli HMAC
  refusé en v3, à la signature comme à la vérification ; domaine de
  signature séparé par version, un v2 ré-étiqueté v3 ne vérifie pas).
- `ConsentTrust(min_version=3)` épingle le produit en v3 : tout
  document v2 est refusé (`consent_version_too_old`, fail-closed).
  Sans épinglage, v2 reste accepté ; v1 ne autorise jamais.
- Runner réel : `make_kokoro_runner(python_bin)` exécute le sidecar
  `kokoro_worker.py` (mode isolé `-I`) dans le venv dédié de l'hôte
  (kokoro-onnx, poids externes jamais bundlés/téléchargés), WAV PCM
  atomique. Pocket demandé à ce runner = refus fail-closed (aucun
  runner Pocket provisionné, aucun repli silencieux), après
  validation du consentement par le moteur.
- Adaptateur MCP `yourcut/mcp/adapters_media.py` : `voice_generate`
  = Kokoro uniquement ; le clonage Pocket n'est pas un outil MCP
  (consentement fourni par l'hôte, jamais par l'IA).
