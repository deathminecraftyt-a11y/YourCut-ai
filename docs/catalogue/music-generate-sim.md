# Génération musique IA — contrat prototype pur fail-closed (simulation)

Date : 2026-12-21. Zone exclusive :
`yourcut/catalogue/music_generate_sim/` + ce document.
Aucun commit/push, aucune génération réelle, aucun modèle téléchargé,
aucun outil MCP exposé (MCP = dernière étape, règle Nlox).
Matrice 1320 : n° 602 « Génération de musique »
(`yourcut.music_generate`, `codee_non_prouvee`).

## Verdict

**Le contrat borne la demande, exige licence modèle vérifiée et
divulgation IA, produit un aperçu de métadonnées, et ne génère
jamais d'audio.** Après approbation concordante, l'enregistrement
reste `simulated_not_generated` avec `asset_id: null` et
`audio_bytes: null`. Aucun import I/O/réseau dans le module
(vérifié par grep, voir Preuve).

## Modèle

Demande `yourcut.music-generate/1`, clés exactes partout (toute clé
inconnue — `api_key`, `audio_path`, `reference_track` — est refusée) :

- **Prompt borné** : 3 à 500 caractères normalisés (borne brute
  anti-abus avant traitement), aucun caractère de contrôle/invisible
  (catégories Unicode Cc/Cf/Cs), aucune URL, aucun secret apparent.
  Imitation d'artiste identifiable et matériel sous droits :
  déclarations `imitates_identifiable_artist` et
  `uses_copyrighted_material` exactement `False` exigées,
  `rights_basis: original_prompt_only`, plus motifs textuels évidents
  refusés (« in the style of », « dans le style de », « paroles de
  la chanson »…) comparés désaccentués. Heuristique, pas une preuve.
- **Voix refusée** : `vocals` doit valoir `"none"` — une voix
  synthétique relève d'un contrat de consentement séparé.
- **Durée bornée exacte** : rationnel `{"num","den"}` (aucun float)
  dans [1, 180] s, variations 1 à 4, total ≤ 600 s. Genre, humeurs
  (1–4), instruments (1–8), structure, tonalité, format
  (`wav|flac|mp3`), fréquence et canaux en ensembles fermés ; tempo
  rationnel optionnel [40, 240] BPM ; seed optionnel borné sans
  débordement sur les variations.
- **Licence modèle** : `model_id`/`version` épinglés (jamais
  `latest`/`1.x`), `weights_sha256` épinglé (64 hex, pas que des
  zéros), `licence_verified` exactement `True`, `verified_on` non
  future, `source_url` https sans identifiants,
  `commercial_video_use: allowed` exigé **dans tous les cas** (une
  vidéo YourCut peut être monétisée plus tard). NC/NonCommercial
  refusés même si `monetized_video: false` ; ND/SA refusés en
  attente de revue ; copyleft (GPL/AGPL/LGPL, variantes `GPLv3`
  incluses) seulement en `local_separate_process` ; cloud seulement
  avec consentement explicite d'envoi du prompt (et incohérence
  refusée dans l'autre sens). Attribution CC-BY cohérente exigée.
- **Divulgation IA obligatoire** : étiquette, affichage dans la
  vidéo et tag métadonnées (`ai-generated-music`) exactement `True`,
  texte de 10 à 200 caractères mentionnant explicitement la
  génération IA (« générée par IA », « AI-generated »…) — un texte
  vague type « musique libre de droits » est refusé.

## Aperçu et simulation

`propose_music_generation(request, today=...)` retourne
`applied: False`, `generated: False`, un aperçu `metadata_only`
(`audio_available: False`) : segments de structure dont la somme
rationnelle vaut exactement la durée (`loop`,
`intro_main_outro` = 1/8+3/4+1/8, `verse_chorus` = 4×1/4), seeds par
variation, taille PCM exacte pour WAV 16 bits (30 s, 44 100 Hz,
stéréo → 5 292 044 octets en-tête incluse) et `null` pour
flac/mp3 (débit non déclaré, pas inventé), résumé licence et aperçu
de divulgation. `proposal_id` = SHA-256 du contenu normalisé
(détection d'altération, pas une signature).

`simulate_music_generation(proposal, plan)` revalide la proposition
entière (toute altération aperçu/licence/divulgation/id = refus),
exige plan `approved` concordant, approbateur nommé et trois accusés
exactement `True` (divulgation, licence, simulation seulement), puis
retourne l'enregistrement simulé avec `disclosure_record` et
`licence_record` à embarquer plus tard dans l'asset réel.

## Preuve exacte

```bash
cd ~/workspace/YourCut-ai
PYTHONDONTWRITEBYTECODE=1 python3 -m unittest \
  yourcut.catalogue.music_generate_sim.tests.test_music_generate_sim
# Ran 18 tests in 0.021s — OK
grep -rnE "import (os|sys|subprocess|socket|urllib|requests)|open\(" \
  yourcut/catalogue/music_generate_sim/
# aucun import I/O/réseau
```

18 tests, majoritairement négatifs : aperçu exact (segments,
octets, seeds, déterminisme, entrée non mutée) ; prompt
bornes/invisible/imitation/paroles/secret/URL ; déclarations non
booléennes ; voix refusée ; durée/variations/tempo/seed bornes
incluses et exclues, float refusé ; ensembles fermés et doublons ;
clés inconnues à tous niveaux ; licence non vérifiée/truthy, NC
(même non monétisé, variante `NCSA`), ND, copyleft embarqué et
`GPLv3`, version flottante, hash non épinglé, date future/invalide,
source http/avec identifiants, homoglyphe ; attribution incohérente ;
cloud sans/avec consentement incohérent ; divulgation manquante,
non affichée, sans tag, texte vague ; plan discordant/rejeté/sans
accusés/claim `generated` ; proposition altérée (4 mutations).

Passe critic-loop : trois contournements trouvés et corrigés avec
tests (licence `LicenseRef-NCSA` et `GPLv3` non détectées, seed
débordant sur les variations, texte brut géant traité avant borne).

## Limites assumées

- La garde vérifie la **cohérence** d'une déclaration de licence,
  pas sa vérité : une entrée qui ment (`verified=True` sur une
  licence rebaptisée, source https non officielle, hash d'un autre
  artefact) passe si elle est cohérente. La fiche licence datée sur
  source officielle reste un processus humain/juriste en amont.
- Le filtrage prompt est une heuristique de motifs évidents :
  « style of X » sans « in the », un nom d'artiste seul, une
  négation de divulgation (« pas de musique IA ») ou des paroles
  collées sans motif déclencheur passent. Ce n'est ni un détecteur
  de droits ni un avis juridique.
- `will_be_shown_in_video`, `metadata_tag` et les accusés du plan
  sont des assertions de l'appelant, pas des preuves UI/export.
- ND/SA et NC peuvent sur-refuser des cas licites ; choix
  fail-closed en attente de revue, à lever modèle par modèle.
- Aucune qualité musicale n'est évaluée : structure et durée sont
  déclarées, rien n'est écouté ni mesuré (LUFS, boucle propre).

## Non vérifié (explicite)

- **Aucun modèle de musique réel** : licence, poids, qualité,
  coût, latence, GPU/cloud — rien n'est choisi ni affirmé ; la
  fixture `sim-music` (example.invalid) ne décrit aucun moteur.
- Valeur juridique : compatibilité NC/ND/SA/copyleft et obligations
  de divulgation IA (plateformes, AI Act) avec la licence
  source-available de YourCut — juriste requis.
- Aucun branchement produit : pas d'exécuteur, pas d'UI, pas de
  pose sur timeline, pas d'export, pas de MCP, aucun audio réel.
  L'écoute et le verdict de Nlox sur un vrai rendu restent à venir
  après choix du moteur.

## Intégration ultérieure (hors lot)

Choisir un moteur (local séparé ou cloud BYOK) avec fiche licence
datée, brancher `propose_*` avant tout job et `simulate_*` remplacé
par l'exécuteur approuvé, embarquer `disclosure_record` +
`licence_record` dans l'asset, afficher la divulgation à l'export,
mesurer LUFS et faire écouter à Nlox avant de passer le n° 602 en
prouvé.
