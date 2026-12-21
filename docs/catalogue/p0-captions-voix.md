# P0 — Captions burn-in + voix : runner bout en bout IA

Zone : ce document + `yourcut/catalogue/p0_captions_voix/` (logique pure
stdlib, tests unitaires). **Aucun moteur touché** : `yourcut/captions/`
(faster-whisper), `yourcut/engines/voice/` (Kokoro/Pocket + consentement
signé) et `yourcut/engines/ffmpeg/` (ducking/loudnorm) restent les
autorités d'exécution ; ce module définit le contrat que l'IA remplit,
les gates qui bloquent, et le plan ordonné que l'hôte exécute.

Principe : l'IA ne fournit que des **ids d'assets** — jamais un chemin,
jamais une commande shell, jamais un secret. L'hôte résout les ids dans
son registre confiné, exécute chaque étape, et tout échec arrête le job
sans partiel publié.

## Contrat de job (`yourcut.p0-captions-voix/1`)

Validation stricte par `validate_job()` : champ inconnu refusé, id avec
chemin (`../`, `/`) refusé, incohérence mode/voix refusée, erreurs
`JobError` à code stable sans écho de la valeur fautive.

| Champ | Règle |
|---|---|
| `mode` | `voice_then_captions_burn_in` \| `captions_burn_in` (audio existant) \| `voice_only` |
| `language` | `fr`, `fr-BE`… ; doit être dans la portée du consentement si clonage |
| `purpose` | `narration` \| `dialogue` \| `podcast` \| `accessibility` (défaut `narration`) |
| `commercial_use` | booléen ; exige `commercial_use: true` dans le consentement si clonage |
| `text` xor `script_asset_id` | ≤ 10 000 caractères, sans caractères de contrôle ; requis dès qu'il y a synthèse |
| `video_asset_id` | requis en burn-in, interdit en `voice_only` |
| `audio_asset_id` | requis en `captions_burn_in`, interdit sinon (l'audio vient de la synthèse) |
| `frame` | défaut 1080×1920@30 ; burn-in vertical obligatoire (Shorts) |
| `style` | défauts skill captions (ci-dessous) ; impossible de sortir de la zone sûre par le style |
| `ai_disclosure` | **`true` obligatoire dès qu'une voix synthétique est produite** |

### Voix : deux contrats disjoints

- **Kokoro** (`engine: kokoro`) : voix prédéfinies du catalogue fermé
  (`ff_siwis`, `af_heart`, `am_michael`, `am_adam`). Un job Kokoro portant
  `voice_profile_id`, `reference_asset_id`, `reference_audio_sha256` ou
  `consent` est refusé (`cloning_forbidden`) : le clonage par Kokoro est
  structurellement impossible, pas seulement déconseillé.
- **Pocket** (`engine: pocket`) : clonage, exige `voice_profile_id`,
  `reference_asset_id`, `reference_audio_sha256` (hex minuscule) et un
  document de consentement. Sans consentement : `consent_required`,
  zéro audio, aucun repli silencieux vers une autre voix.

Exemple (clonage + burn-in) :

```json
{
  "schema": "yourcut.p0-captions-voix/1",
  "job_id": "short-001",
  "mode": "voice_then_captions_burn_in",
  "language": "fr",
  "purpose": "narration",
  "commercial_use": true,
  "text": "Bonjour le monde.",
  "video_asset_id": "vid1",
  "voice": {
    "engine": "pocket",
    "voice_profile_id": "profil1",
    "reference_asset_id": "ref1",
    "reference_audio_sha256": "<sha256 de l'enregistrement exact>",
    "consent": { "...": "document yourcut.voice-consent/2 signé" }
  },
  "ai_disclosure": true
}
```

## Consentement (porte avant synthèse)

`consent_gate(job, now)` est fail-closed et s'exécute **avant** que le
runner de synthèse puisse être atteint (étape `consent_gate` du plan,
approbation humaine requise). Elle vérifie forme et portée :

- schéma `yourcut.voice-consent/2` uniquement — un document legacy `/1`
  non signé n'autorise **jamais** le clonage
  (`consent_unauthenticated`, re-signature v2 requise) ;
- `status: granted`, `revoked_at: null`, fenêtre `granted_at` ≤ now <
  `expires_at` (fuseau obligatoire) ;
- portée exacte : même `voice_profile_id`, même
  `reference_audio_sha256` (le consentement est lié à **cet**
  enregistrement, pas à la personne en général), `purpose` et langue du
  job dans les listes consenties, usage commercial consenti si demandé ;
- les 3 attestations à `true` (propriétaire/autorisé, compréhension du
  clonage synthétique, divulgation « voix IA ») ;
- bloc `signature` présent (`ed25519` préféré ou `hmac-sha256`,
  `signer_id`, `key_id`).

Limite assumée et explicite : la **vérification cryptographique** de la
signature, le magasin de confiance, les révocations hôte et la validité
max 5 ans restent l'autorité de `yourcut/engines/voice/consent.py` ;
`consent_gate` ne la remplace pas, elle empêche un job hors portée
d'atteindre le moteur. La provenance retournée ne contient aucune donnée
personnelle (pas de `signed_name`). Kokoro/`none` : aucun consentement
requis ni accepté.

## Zone sûre captions (Shorts)

Mêmes constantes que `yourcut/captions/captions_job.py` et la skill
`captions`, appliquées par `caption_layout()` / `captions_qa()` :

- majuscules, 2-3 mots, ponctuation conservée, jamais à cheval sur
  phrase/virgule/pause, jamais finir sur un mot de liaison (découpage :
  moteur captions) ;
- centre des capitales à **71,5 %** de la hauteur, police **3,2 %** ;
- encre (contour + ombre inclus) **≤ 68 %** de la largeur **au pic du
  pop 1,06** — caption centrée, donc bord droit ≤ 84 % : les 16 % de
  droite des boutons Shorts restent libres ;
- haut ≥ **8 %**, bas ≤ **75 %** (25 % du bas réservés à l'UI Shorts) ;
- caption trop large : réduction de police bornée à **−25 %** ; au-delà,
  blocage `caption_too_wide_resplit` (re-découper, ne pas rapetisser) ;
- QA piste : **zéro warning zone sûre, zéro chevauchement**, timings
  positifs croissants — sinon pas de burn-in.

`ass_document()` génère le fichier ASS du burn-in (PlayRes = frame,
marges déduites de l'ancre et de la zone sûre) et **refuse** une piste
hors QA. Le texte est échappé (`{`, `}`, `\`, sauts de ligne) : une
caption ne peut pas injecter de balise de style ASS.
`burn_in_argv()` donne l'argv FFmpeg (liste, jamais une chaîne shell) en
placeholders d'ids ; l'hôte substitue les chemins confinés, en échappant
le chemin ASS pour le filtergraph (`subtitles={ass}:original_size=…`).

## QA LUFS

`lufs_qa()` — fail-closed : mesure absente = échec
(`loudness_unmeasurable`), jamais un passage silencieux.

| Étape | Cible | Tolérance | True peak |
|---|---|---|---|
| Voix synthétisée | **−16 LUFS** | ±1 | ≤ −1 dBTP |
| Mix final (ducking + loudnorm 2 passes mesuré) | **−14 LUFS** | ±1 | ≤ −1 dBTP |

Aligné sur `engines/ffmpeg` (dialogue −16, ducking final −14/−1 dBTP).
Le verdict expose `gain_needed_db` et `limiter_required` (le gain
linéaire vers la cible ferait dépasser le true peak ⇒ loudnorm/limiteur
côté hôte, pas un simple gain).

## Plan runner bout en bout IA

`runner_plan(job)` — étapes ordonnées, gates explicites,
`on_failure: stop` partout, approbation humaine sur le consentement et
la livraison finale :

1. `validate_job` — schéma, ids seulement.
2. `consent_gate` (Pocket uniquement, approbation) — consentement v2
   signé, portée, non expiré, signature vérifiée par le moteur voix.
3. `synthesize_voice` — Kokoro ou Pocket selon le contrat.
4. `voice_lufs_qa` — −16 LUFS ±1, TP ≤ −1.
5. `transcribe_align` — faster-whisper + alignement script (ratio ≥ 0,55).
6. `chunk_captions` — 2-3 mots, quantification frames, zéro chevauchement.
7. `safe_zone_qa` — zéro warning, encre ≤ 68 % au pic du pop.
8. `render_ass` — texte échappé.
9. `burn_in` — FFmpeg `subtitles`, argv à placeholders.
10. `mix_loudnorm` — ducking + loudnorm 2 passes mesuré.
11. `final_qa` — −14 LUFS ±1, TP ≤ −1, captions gravées visibles,
    divulgation IA présente.
12. `deliver_video` (approbation) — enregistrement de l'asset final.

Modes courts : `captions_burn_in` saute 2-4 (audio existant) ;
`voice_only` s'arrête après `voice_lufs_qa` → `deliver_audio`.
Machine à états `transition()` : `queued → validating → synthesizing →
transcribing → captioning → burning → mixing → qa → delivering → done` ;
`blocked` (consentement refusé) et `failed` sont terminaux — un job
bloqué ne peut pas repartir en synthèse.

`publication_verdict()` agrège consentement, divulgation, zone sûre et
LUFS voix/final : `ready_to_publish` seulement si **tout** passe, avec
les codes de blocage stables sinon.

## Tests

```bash
python3 -m unittest yourcut.catalogue.p0_captions_voix.test_pipeline
# 26 tests, logique pure, aucun moteur ni fichier requis
```

Couvert : contrat (champs inconnus, ids-chemins, Kokoro ne clone pas,
Pocket sans consentement/divulgation refusé, style prisonnier de la zone
sûre), consentement (v1 refusé, expiré/révoqué/non signé, portée
profil/hash/finalité/langue/commercial, attestations), zone sûre
(nominal, réduction bornée, re-découpage, chevauchement), LUFS (cibles
voix/final, hors cible, true peak, non mesurable fail-closed), plan
(ordre, variantes Kokoro/voice_only), ASS (échappement, refus piste
invalide), argv sans shell, transitions, verdict de publication.

## Non-vérifié / hors zone

- Aucune synthèse, transcription ni gravure réelle exécutée ici : ce
  module est le contrat + les gates ; la preuve bout en bout sur médias
  réels appartient à l'intégration hôte/MCP qui branche les moteurs.
- Vérification de signature du consentement : déléguée à
  `engines/voice/consent.py` (non touché), à appeler à l'étape
  `consent_gate` avant synthèse.
- Rendu visuel des captions gravées (police Inter, pop animé 5 frames)
  et écoute voix : QA appareil/œil humain, hors logique pure.
