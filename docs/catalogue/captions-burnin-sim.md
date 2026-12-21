# Captions burn-in — prototype pur « contrat » (simulation)

Date : 2026-12-21. Zone exclusive : `yourcut/catalogue/captions_burnin_sim/`
(`contract.py`, `formats.py`, `jobs.py`, tests) + ce document. Aucun
commit/push, aucun moteur touché, aucun MCP. Lu en entrée :
`synthese-p0-p1.md` et `p0-captions-voix.md` (zone sûre Shorts reprise
telle quelle). Contexte : faster-whisper mot à mot prouvé localement,
burn-in **non branché bout en bout** — ce lot fige le contrat que le
branchement devra respecter, il ne grave rien.

## Verdict

Contrat simulé complet et testé en logique pure : segments mot à mot
validés, zone sûre 1080×1920, style Quantum à contraste **mesuré**,
aller-retour SRT/ASS sans perte (périmètre exact ci-dessous), job
burn-in idempotent à **aperçu obligatoire**, langue/RTL signalés.
**49 tests verts**, voisin `p0_captions_voix` relancé 26/26 sans
régression. Aucun rendu FFmpeg/Craft réel : voir « Non vérifié ».

## 1. Segments mot à mot (`contract.validate_track`)

Piste canonique `yourcut.captions-burnin-sim/1` : `language`,
`direction`, `frame` exactement 1080×1920, `cues[]` de mots
`{text, start_ms, end_ms}`. Rapport `{ok, errors[], flags[], stats}` :
erreurs = refus fail-closed, flags = signalements jamais silencieux.

- Temps entiers ms **multiples de 10 ms** (`time_not_quantized_10ms`) :
  l'ASS ne porte que des centisecondes, cette quantification explicite
  est la condition de l'aller-retour sans perte. Floats/booléens/chaînes
  refusés (`cue_time_not_int_ms`).
- Monotonie stricte : chevauchements mot/cue refusés
  (`word_overlap_or_unordered`, `cue_overlap_or_unordered`), durées
  positives, mot ≥ 80 ms, cue ≤ 4 s, ≤ 4 mots/cue, bornes du cue ==
  bornes des mots (`cue_bounds_not_word_bounds`).
- Mots d'un cue **contigus** (`word_gap_in_cue_split_cue`) : un trou
  est une frontière de cue ; le normaliseur amont (sortie
  faster-whisper) étend la fin de mot jusqu'au début suivant.
- Anti-injection : accolades, antislash, `-->`, contrôles et espaces
  internes refusés (`word_forbidden_chars`) — un mot ne peut pas
  injecter de balise ASS/SRT. Texte NFC obligatoire
  (`word_text_not_nfc`), casse déjà affichée (pas de transformation
  silencieuse ; `text_not_uppercase` signalé si le style l'exige).
- Bornes Shorts : piste ≤ 180 s (erreur), > 60 s signalé
  (`long_for_shorts_over_60s`), CPS > 21 signalé (`high_cps`).

## 2. Zone sûre Shorts 1080×1920 (`validate_style`, `layout_cue`)

Constantes alignées P0 captions/voix : haut ≥ 8 % (154 px), bas ≤ 75 %
(1440 px, UI Shorts), côtés ≥ 16 % (173 px, boutons), encre ≤ 68 %
(734 px) **au pic du pop** (≤ 1,10), police 44–64 px (défaut 61 ≈
3,2 % de la hauteur, **taille max 64**). Marges du style en px
canoniques : un style ne peut pas sortir de la zone sûre
(`margin_side_below_safe_zone`, `margin_v_below/above_safe_zone`).
Encre estimée par classe de caractère, contour inclus ; trop large =
`caption_too_wide_resplit` (re-découper, jamais rapetisser sous le
plancher de lisibilité). L'estimation n'est pas une métrique de police
réelle : non vérifié sur rendu.

## 3. Style Quantum, contraste mesuré (`measured_contrast`)

Défaut : texte `#FFFFFF`, mot actif `#DBEAFE`, plaque bleu royal
`#1D4ED8` à 92 % d'opacité, contour `#0B1F4B`. Contraste WCAG calculé
après composition de la plaque translucide sur fond vidéo **noir et
blanc**, pire cas retenu, seuil AA 4,5 pour texte **et** surlignage :

| Élément | sur noir | sur blanc | pire cas |
|---|---|---|---|
| texte `#FFFFFF` | 7,50 | 5,71 | **5,71** |
| actif `#DBEAFE` | 6,15 | 4,68 | **4,68** |

Mesuré et épinglé par test. Contre-exemples refusés
(`contrast_below_wcag_aa`) : plaque `#3B82F6` à 50 % (pire cas 1,95),
à 75 % (3,26), texte de la couleur de la plaque. Couleurs en forme
canonique majuscule (aller-retour exact).

## 4. SRT/ASS aller-retour sans perte (`formats.py`)

Périmètre exact, sans sur-promesse :

- **ASS** (`export_ass`/`parse_ass`) : le fichier seul reconstruit
  piste + style à l'identique — karaoké `\k` centisecondes par mot,
  `PrimaryColour` = mot actif, `SecondaryColour` = mot à venir,
  plaque = `BackColour` (BorderStyle 3, Alignment 2, PlayRes
  1080×1920), langue/direction/casse/pop en commentaires `; YourCut-*`.
  Alpha en % entier : aller-retour prouvé pour 92/100 (50/75 refusés
  au contraste, pas à l'encodage).
- **SRT karaoké** (défaut) : balises `{\kNN}` par mot, texte et
  timings exacts ; la langue n'existe pas en SRT, fournie au parseur
  (`language_supplied_by_caller`), style non porté
  (`style_not_carried_by_srt`) — signalés, pas cachés.
- **SRT plain** (`preserve_words=False`) : perte **déclarée**
  (`word_timings_dropped` à l'export, `word_timings_absent` au parse,
  piste `None`) — jamais un aller-retour faussement « sans perte ».
- Parseurs stricts : indices séquentiels, somme des durées mot ==
  durée du cue (`karaoke_duration_mismatch`), PlayRes et schéma
  vérifiés, BOM toléré, aucune réparation silencieuse.

Exemple réel produit par le code :

```srt
1
00:00:00,000 --> 00:00:00,900
{\k40}BONJOUR {\k25}TOUT {\k25}LE
```

```ass
Style: QuantumCaptions,Inter,61,&H00FEEADB,&H00FFFFFF,&H004B1F0B,&H14D84E1D,-1,0,0,0,100,100,0,0,3,3,0,2,173,173,500,1
Dialogue: 0,0:00:00.00,0:00:00.90,QuantumCaptions,,0,0,0,,{\k40}BONJOUR {\k25}TOUT {\k25}LE
```

## 5. Job burn-in idempotent, aperçu obligatoire (`jobs.BurnInSim`)

Aucun chemin de création sans aperçu, par construction de l'API :

1. `request_preview(track, style, video_asset_id)` — validation
   fail-closed, aperçu lié au `payload_hash` SHA-256 exact (piste +
   style + asset), boîtes zone sûre par cue, contraste mesuré, flags
   et accusés requis. Même payload = même aperçu. Le payload est figé
   (copie profonde) : muter la piste après l'aperçu ne change pas le
   job, et le hash est re-vérifié avant exécution (`payload_tampered`).
2. `confirm_burnin(preview_id, idempotency_key, ack_flags)` — même
   clé + même payload = même job (rejeu sans effet) ; même clé +
   payload différent = `idempotency_conflict` ; aperçu déjà confirmé
   sous une autre clé = `preview_already_confirmed` (pas de double
   gravure) ; aperçu absent/inconnu = refus.
3. `run_burnin(job_id, executor)` — l'exécuteur ne reçoit que ids,
   hash et le payload figé (jamais de chemin) et doit rendre un id
   d'asset. Rejouer un job `done` retourne le même `output_asset_id`,
   `render_count` reste à 1. Échec = `failed` + code, `retry_burnin`
   explicite obligatoire, jamais de nouveau job silencieux.

## 6. Langue / RTL signalés

Langue `^[a-z]{2,3}(-[A-Z]{2})?$` (sinon refus), direction dérivée
(ar, ckb, dv, fa, he, ps, sd, ur, yi = RTL) et exigée cohérente
(`direction_mismatch_or_missing`). RTL ⇒ flags `rtl_language`,
`rtl_requires_bidi_shaping`, `ass_rtl_rendering_unverified`, dont deux
à **accusé explicite** avant gravure (`flag_ack_required`).
Script incohérent avec la langue et texte mixte LTR/RTL signalés
(`script_language_mismatch`, `mixed_direction_text`), eux aussi à
accusé. Aucun de ces cas ne passe en silence.

## Preuves exactes

```bash
PYTHONDONTWRITEBYTECODE=1 python3 -m unittest \
  yourcut.catalogue.captions_burnin_sim.test_captions_burnin_sim
# Ran 49 tests in 0.196s — OK
PYTHONDONTWRITEBYTECODE=1 python3 -m unittest \
  yourcut.catalogue.p0_captions_voix.test_pipeline
# Ran 26 tests — OK (non-régression voisin, lecture seule)
```

Couverture : validation mot à mot (chevauchements, trous, monotonie,
quantification, injection, NFC, bornes), zone sûre et taille max,
contraste mesuré épinglé + refus, aller-retour ASS/SRT exact
(`assertEqual` sur dicts complets, RTL et virgule inclus), SRT plain
perte déclarée, fichiers trafiqués refusés, aperçu obligatoire,
idempotence (rejeu, conflit, double confirmation), échec + retry,
exécuteur ids-seulement, accusé RTL. Passe critique adversariale :
7 failles trouvées et corrigées avec tests de régression
(`TestCriticLoopRegressions`) — `preview_id` non-chaîne (crash),
`ack_flags` en chaîne (accusé contourné par sous-chaîne), style
invalide dans `validate_track` (crash), BOM, NFD, payload non figé,
alpha silencieusement sauté dans un test.

## Non vérifié (explicite)

- **Rendu réel absent** : aucun FFmpeg `subtitles`/libass, aucun
  Craft, aucune frame gravée produite ni regardée ; le pop, le
  karaoké `\k`, la plaque BorderStyle 3 et le bidi RTL en libass sont
  des hypothèses de format, pas des preuves visuelles.
- Métriques de police réelles (encre estimée par heuristique),
  lisibilité sur appareil, zone sûre face à l'UI Shorts actuelle.
- Branchement : normaliseur faster-whisper → ce contrat (contiguïté,
  quantification 10 ms), socle jobs persistant P0 aperçus (ici store
  mémoire), approbation signée, exposition MCP — **en dernier**,
  selon la règle Nlox. Le SRT karaoké `{\k}` n'est pas lu par tous
  les lecteurs (d'où le mode plain déclaré).
- Choix à trancher à l'intégration : 180 s vs 60 s, 4 mots/cue,
  seuil CPS, police embarquée et sa licence.
