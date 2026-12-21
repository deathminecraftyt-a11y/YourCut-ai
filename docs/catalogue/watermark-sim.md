# Filigrane — prototype pur « contrat opt-in » (simulation)

Date : 2026-12-21. Zone exclusive : `yourcut/catalogue/watermark_sim/`
(`__init__.py`, `contract.py`, `test_watermark_sim.py`) + ce document.
Aucun commit/push, aucun moteur touché, aucun MCP (en dernier, règle
Nlox), aucun rendu réel. Contexte matrice 1320 : #884 « Export avec
filigrane » (`a_creer`, overlay opt-in utilisateur jamais imposé),
#885 « Export sans filigrane » (défaut prouvé côté presets,
`yourcut/export/presets.py` force `watermark=False`). Licence YourCut :
rien d'imposé dans les vidéos — ce lot fige le contrat que le futur
overlay devra respecter, il ne dessine rien.

## Verdict

Contrat simulé complet et testé en logique pure : **aucun filigrane
par défaut**, opt-in utilisateur explicite seul licite (l'IA propose,
l'utilisateur consent), position/taille/opacité bornées en entiers,
aperçu obligatoire lié à l'empreinte du payload figé, confirmation
idempotente, refus fail-closed. **35 tests verts**, voisin
`yourcut.export.tests.test_export` relancé 13/13 sans régression
(lecture seule). Aucun overlay FFmpeg/Craft réel : voir « Non vérifié ».

## 1. Jamais imposé, jamais par défaut (`validate_request`)

Schéma `yourcut.watermark-sim/1` : `video_asset_id`, `frame`
(`width` 144–7680, `height` 144–4320, `duration_ms`), `watermark`.

- `watermark: null` ou exactement `{"enabled": false}` ⇒ mode `none`,
  licite, flag `no_watermark_default`. Désactivé **avec** des champs
  en plus = ambigu ⇒ refus
  (`watermark_disabled_with_extra_fields_ambiguous`).
- Filigrane actif : `origin` doit valoir `user_opt_in` (tout le reste,
  `yourcut_default`/`preset`/`ai`, refusé), `imposed` doit valoir
  exactement `false`, `consent` doit être
  `{"explicit": true, "actor": "user"}`. `proposed_by: "ai"` est
  permis mais signalé (`ai_proposed_user_consent_required`) : l'IA ne
  consent jamais à la place de l'utilisateur.
- **Marque YourCut/Quantum/Nlox refusée** dans le texte et dans
  l'`asset_id`, même obfusquée : normalisation accents, casse,
  séparateurs, leet (`Y0UR-CUT`) et homoglyphes cyrilliques/grecs
  (`YоurCut` avec о cyrillique). Ce prototype refuse la marque même
  « volontaire » pour garder la règle vérifiable en logique pure ;
  rouvrir ce point exigerait une décision explicite à l'intégration.
- Source fermée : `user_text` (≤ 64 car., NFC, aucun contrôle, aucun
  caractère d'injection `{ } \ < > / | " ' \``) ou `user_asset`
  (`asset_id` + attestations `user_owned: true` et
  `contains_yourcut_branding: false` obligatoires). Le contenu visuel
  d'un asset n'est **pas** inspecté : flag
  `asset_content_not_inspected_attestation_only`, pas de fausse preuve.

## 2. Position / opacité bornées (entiers uniquement)

Aucun flottant accepté (float, booléen, chaîne, NaN, infini refusés :
`placement_opacity_pct_not_int`…) — pas d'arrondi silencieux.

| Paramètre | Bornes | Signalement à accusé |
|---|---|---|
| `anchor` | 9 positions (`top_left`…`bottom_right`, `center`) | `center` ⇒ `center_occlusion` |
| `margin_x_pct` / `margin_y_pct` | 2–25 % | — |
| `width_pct` | 5–40 % de la largeur | > 25 % ⇒ `large_watermark_over_25pct_width` |
| `opacity_pct` | **5–85 %** | > 60 % ⇒ `high_opacity_over_60pct` ; < 10 % ⇒ `low_opacity_under_10pct` |
| `aspect_ratio_milli` | 250–8000 (l/h × 1000) | — |
| `rotation_deg` | −30…30 | ≠ 0 ⇒ `rotated_watermark_bbox_not_computed` |
| `timing` | dans la durée, ≥ 500 ms | pleine durée ⇒ `watermark_full_duration` |

Boîte pixel déterministe (`compute_box`, arithmétique entière) :
refus si hors cadre, hauteur > 40 % du cadre ou surface > 20 %.
Exemple épinglé par test, cadre 1080×1920, `bottom_right`, marges
3 %/3 %, largeur 18 %, aspect 4,0 ⇒ boîte `{x:854, y:1815, w:194,
h:48}`. Champs inconnus ou manquants partout = refus fail-closed
(`*_unknown_field`, `*_missing_field`) ; un champ `path` est refusé
comme les autres — le contrat ne transporte aucun chemin de fichier.

## 3. Aperçu obligatoire, confirmation idempotente (`WatermarkSim`)

Aucun chemin de création de job sans aperçu, par construction de l'API :

1. `request_preview(payload)` — validation fail-closed, payload figé
   (copie profonde), aperçu lié au `payload_hash` SHA-256 canonique,
   boîte calculée, flags et accusés requis. Même payload = même
   aperçu ; collision d'identifiant tronqué détectée
   (`preview_id_collision`). Payload invalide ⇒ aucun aperçu.
   Le mode `none` passe par le même aperçu (l'absence de filigrane
   est elle aussi confirmée, pas supposée).
2. `confirm(preview_id, idempotency_key, ack_flags)` — accusés en
   liste exacte (une chaîne ne vaut pas liste, pas de contournement
   par sous-chaîne ; doublons et accusés inconnus refusés ; le rejeu
   idempotent re-vérifie les accusés). Même clé + même aperçu = même
   job ; même clé + autre aperçu = `idempotency_conflict` ; aperçu
   déjà confirmé sous une autre clé = `preview_already_confirmed`.
3. `run(job_id, executor)` — l'exécuteur injecté ne reçoit que ids,
   hash, mode, boîte et copie du payload figé (jamais de chemin), et
   doit rendre un `asset_id` (un chemin est refusé :
   `executor_output_not_asset_id`). Hash re-vérifié avant exécution
   (`payload_tampered`, non réessayable). Rejouer un job `done`
   retourne le même `output_asset_id`, `render_count` reste à 1.
   Échec = `failed` + code, `retry` explicite obligatoire, jamais de
   nouveau job silencieux. Muter le payload après l'aperçu ne change
   pas le job (prouvé par test : opacité figée à 55 %).

## Preuves exactes

```bash
PYTHONDONTWRITEBYTECODE=1 python3 -m unittest \
  yourcut.catalogue.watermark_sim.test_watermark_sim
# Ran 35 tests in 0.006s — OK
PYTHONDONTWRITEBYTECODE=1 python3 -m unittest \
  yourcut.export.tests.test_export
# Ran 13 tests in 0.014s — OK (non-régression voisin, lecture seule)
```

Couverture : défaut `none` (null, désactivé exact, désactivé ambigu),
imposé/origine/consentement refusés, marque refusée (directe,
obfusquée, homoglyphes), attestations asset, bornes opacité/position/
taille/rotation/timing, refus float/bool/NaN, géométrie épinglée,
boîte trop grande, flags à accusé, injection texte/NFD, champs
inconnus, aperçu obligatoire, payload figé, idempotence (rejeu,
conflit, double confirmation, rejeu sans accusé), échec + retry,
sortie exécuteur chemin refusée, ids non-chaînes sans crash.
Passe critique adversariale : 3 failles trouvées et corrigées avec
tests de régression — homoglyphes cyrilliques contournant
l'anti-marque, collision possible d'`preview_id` tronqué, rejeu
idempotent sans re-vérification des accusés.

## Non vérifié (explicite)

- **Rendu réel absent** : aucun overlay FFmpeg/Craft, aucune frame
  produite ni regardée ; lisibilité d'une opacité de 5–85 % sur vidéo
  réelle, boîte après rotation (signalée, non calculée), zone sûre
  face aux UI Shorts/TikTok : hypothèses, pas des preuves visuelles.
- Contenu visuel d'un `user_asset` : attestation seulement, aucune
  inspection d'image ; un asset contenant une marque malgré
  l'attestation passerait ce contrat.
- Authenticité du consentement : `actor: "user"` est déclaratif en
  logique pure ; l'intégration devra le lier à l'approbation signée /
  au socle jobs persistant P0 aperçus (ici store mémoire), puis
  exposer en MCP **en dernier**, selon la règle Nlox.
- Choix à trancher à l'intégration : marque volontairement choisie
  par l'utilisateur (refusée ici), bornes exactes d'opacité/taille,
  texte libre vs asset seul, filigrane de divulgation IA éventuel
  (hors périmètre : ce contrat ne crée aucune mention imposée).
