# P0 — Pipeline export unique : preset → moteur → QA → MCP (+ FFmpeg installeur)

Date : 2026-12-21. Zone de ce lot : ce document +
`yourcut/catalogue/p0_export/` (logique pure + tests). Aucune modification
de `yourcut/export/` ni de `packaging/` : les corrections qu'ils doivent
porter sont listées en §8 comme tâches de leurs zones.

## 1. Problème constaté (preuves dans le dépôt)

Trois catalogues d'export coexistent sans contrat commun :

| Catalogue | Fichier | Contenu |
|---|---|---|
| Livraison (7) | `yourcut/export/presets.py` | `yourcut-youtube-1080p/4k`, `yourcut-shorts/tiktok/reels`, `yourcut-master-prores`, `yourcut-apercu-rapide` ; fps=`sequence`, débit Mbps, audio 320/192/96 kbps ou PCM 24-bit, −14 LUFS, QA obligatoire, aucun filigrane |
| Moteur FFmpeg (11) | `yourcut/engines/ffmpeg/presets.py` | `shorts-1080x1920`, `youtube-1080p/4k`, HEVC/AV1, `proxy-540p`, `audio-wav` ; **fps figé 30**, qualité **CRF**, audio 192/256/96 kbps |
| QA (2) | `yourcut/qa/presets/*.json` | `shorts-1080x1920-30` (fps 30 forcé), `podcast-audio` |

Écarts bloquants, encodés tels quels dans `p0_export.ROUTES` (aucune
route n'est déclarée « ready » aujourd'hui, test à l'appui) :

1. **fps** : la livraison promet le fps de la séquence, le moteur et le
   preset QA Shorts forcent 30 → une séquence 25/50/60 fps serait
   convertie en silence.
2. **Débit vs CRF** : 16/45/12/10/8 Mbps promis, CRF 18 livré ; audio
   YouTube 320 kbps promis, 192/256 livrés.
3. **Presets moteur absents** : TikTok (10 Mbps), Reels (8 Mbps),
   Master ProRes 422 HQ + PCM 24-bit, aperçu scale 0.5 (≠ `proxy-540p`
   fixe 960×540). Réutiliser le preset Shorts pour TikTok/Reels
   changerait le débit en silence : interdit.
4. **Presets QA absents** pour 6 des 7 routes.
5. **MCP** : `yourcut.render_create` existe dans les scopes
   (`yourcut/mcp/scopes.py`, write + approbation renforcée) mais le
   serveur le refuse encore comme non branché (`yourcut/mcp/server.py`) ;
   `yourcut.export_interchange` est un autre geste (OTIO/EDL/FCPXML),
   pas un rendu média.

## 2. Contrat unique (le seul chemin, UI = CLI = MCP)

```
demande typée fermée
  {delivery_preset_id, source_asset_id, project_id, revision,
   sequence_fps, output_name}        # jamais chemin/filtre/commande
→ preset_resolve   route du tableau §3 ; route blocked = refus typé
→ engine_render    processus FFmpeg séparé, preset moteur fermé,
                   dossier de job isolé, échec = aucun partiel
→ qa_analyze       obligatoire : probe (conteneur/dims/codecs/fps
                   séquence), LUFS/true-peak, noir/gel/silence,
                   zones sûres si preset vertical, SHA-256, unverified
→ sha_manifest     manifeste figé (§5), plan_hash du plan approuvé
→ publish_gate     publication = geste séparé, approuvé sur le
                   output_sha256 exact (export/publish.py), jamais
                   automatique après un rendu
```

Implémentation de référence (logique pure, sans E/S) :
`yourcut/catalogue/p0_export/pipeline.py` — `plan_export()`,
`transition()`, `qa_gate()`, `verify_manifest()`,
`ffmpeg_installer_gate()`. L'hôte (UI/CLI/serveur MCP) exécute les
étapes ; il ne réinvente ni les ids, ni les seuils, ni les états.

États du job (uniques) : `queued → rendering → qa → done |
done_with_warnings | failed | cancelled`. `done` exige QA `pass`,
`done_with_warnings` exige QA `warn` acquittée ; QA `fail` ⇒ `failed`,
fichier non publiable et partiel supprimé. Progression et annulation
coopérative entre étapes, comme `yourcut/pipeline`.

## 3. Table des routes (source de vérité : le preset de livraison)

| Livraison | Moteur | QA | Statut 2026-12-21 |
|---|---|---|---|
| yourcut-youtube-1080p | youtube-1080p | qa_spec dérivée | blocked (fps) + warn débit/audio |
| yourcut-youtube-4k | youtube-4k | qa_spec dérivée | blocked (fps) + warn débit/audio |
| yourcut-shorts | shorts-1080x1920 | shorts-1080x1920-30 | blocked (fps moteur + QA) |
| yourcut-tiktok | — | qa_spec dérivée | blocked (preset moteur absent) |
| yourcut-reels | — | qa_spec dérivée | blocked (preset moteur absent) |
| yourcut-master-prores | — | qa_spec dérivée | blocked (preset moteur absent) |
| yourcut-apercu-rapide | — (≠ proxy-540p) | qa_spec dérivée | blocked (scale vs fixe) |

La `qa_spec` dérivée (conteneur, dimensions, fps=`sequence`, familles
de codecs, 48 kHz, cible LUFS/TP, zones sûres, SHA + `unverified`
obligatoires) est le cahier des charges des presets QA versionnés à
matérialiser par la zone `qa/` ; en attendant, la QA reçoit la spec du
plan, pas un id inventé.

Décision à trancher par Nlox (zone export/engines) : aligner le moteur
sur la promesse (débit Mbps + audio 320) **ou** réécrire la promesse en
CRF — mais un seul des deux doit rester écrit. Idem fps : le moteur doit
recevoir `sequence_fps` du plan (paramètre borné typé, pas un filtre
libre) au lieu du 30 figé.

## 4. Exposition MCP (dernière étape, jamais un 2e MCP)

- Un seul outil de rendu : **`yourcut.render_create`** (scope write,
  approbation renforcée déjà déclarés). Entrée = la demande typée du
  §2 ; sortie = `job_id` + `plan_hash` + statut de route ; suivi par
  `yourcut.job_status`, annulation par `yourcut.job_cancel`.
- Le plan approuvé contient preset livraison + moteur + qa_spec +
  SHA d'entrée : approuver « un export » sans ces champs est refusé.
- `yourcut.export_interchange` reste l'échange OTIO/EDL/FCPXML ; la
  publication plateforme reste hors MCP de rendu (porte §2).
- Aucun outil `ffmpeg_raw`/`shell`/filtre libre, conformément au moteur
  existant. Déploiement dans le MCP Quantum unique seulement en toute
  dernière étape, quand le pipeline local est prouvé (règle Nlox).

## 5. SHA-256 et manifeste

Champs obligatoires du manifeste figé à la fin du job :
`input_sha256`, `output_sha256`, `output_size_bytes`,
`delivery_preset_version`, `engine_preset_version`,
`qa_report_sha256`, `ffmpeg_version`, `ffmpeg_build_sha256`.
`verify_manifest()` revérifie format 64 hex, taille > 0 et égale, et
égalité octet pour octet du hash de sortie avec le fichier réel :
tout fichier modifié après QA/approbation devient non publiable.
Le `plan_hash` (SHA-256 canonique du plan) lie l'approbation humaine
au preset, à la révision du projet et au fps de séquence exacts.

## 6. QA (porte, pas rapport décoratif)

- Rapport : `status` pass/warn/fail, `file_sha256`, liste
  `unverified` **présente même vide**, checks en français avec
  timecodes (existant `yourcut/qa/analyze.py`).
- Seuils loudness : cible du preset (−14 LUFS plateformes, aucune
  normalisation pour Master/Aperçu), tolérance ±1 LU, échec au-delà
  de ±2 LU, true peak ≤ −1 dBTP (spec dérivée §3).
- `qa_gate()` : fail ⇒ non publiable ; warn ⇒ publiable seulement
  après acquittement explicite ; rapport sans SHA ou sans
  `unverified` ⇒ refus typé.
- Non vérifié à ce jour : seuils sur contenu réel, zones sûres sur
  l'appareil de Nlox, images début/milieu/fin jointes au rapport.

## 7. FFmpeg dans l'installeur : licences, épinglage, repli

Faits (build local constaté : FFmpeg 9.1 `--enable-gpl`, libx264,
libx265) et règles encodées dans `ffmpeg_installer_gate()` :

- FFmpeg de base est **LGPL-2.1+** ; `--enable-gpl` ou un encodeur GPL
  (`libx264`, `libx265`, `libxvid`) bascule **tout le binaire en
  GPL-2.0+** (GPL-3.0+ avec `--enable-version3`). Nos presets H.264/
  HEVC exigent libx264/libx265 ⇒ un binaire embarqué utile sera GPL.
- **`--enable-nonfree` : interdit** — binaire non redistribuable.
- Embarquer un FFmpeg GPL est possible mais oblige : processus séparé
  (jamais lié ni copié dans YourCut — déjà la règle du moteur),
  **sources correspondantes exactes** offertes avec l'installeur,
  textes de licence + notices dans l'installeur et `THIRD-PARTY.md`,
  et les droits GPL de l'utilisateur sur FFmpeg restent entiers (la
  licence source-available YourCut ne couvre pas FFmpeg).
- **Épinglage obligatoire avant distribution comme avant exécution** :
  version exacte + `binary_sha256` + `source_archive_sha256` par
  plateforme (linux-x86_64/arm64, windows-x86_64, macos-arm64/x86_64),
  vérifiés à l'installation et au premier lancement ; aucun
  téléchargement « latest » en silence.
- **Brevets** : H.264/HEVC ne sont pas couverts par la licence
  logicielle ; distribution commerciale à valider juridiquement
  (même vigilance que la licence YourCut).
- Repli honnête si aucun binaire épinglé n'est embarqué : détecter le
  FFmpeg système (version + buildconf journalisés dans le manifeste),
  sinon refuser l'export avec un message clair proposant
  l'installation — jamais d'échec silencieux ni de binaire récupéré
  sans SHA.
- État actuel : `packaging/` ne mentionne pas FFmpeg (vérifié par
  grep le 2026-12-21) ; l'installeur livré dépend donc du FFmpeg
  système sans le dire. C'est le trou P0 à fermer par la zone
  packaging/ (§8), pas par ce lot.

## 8. Tâches des autres zones (non faites ici)

- `engines/ffmpeg` : `sequence_fps` borné dans le job, presets
  TikTok/Reels/ProRes/aperçu-scale, alignement débit/audio (§3).
- `qa/` : presets QA versionnés pour les 6 routes manquantes depuis
  les `qa_spec` dérivées ; fps QA = séquence, plus 30 forcé.
- `export/` : trancher débit Mbps vs CRF dans les 7 presets.
- `mcp/` : brancher `render_create` sur ce contrat (job + plan_hash).
- `packaging/` : embarquer le FFmpeg épinglé par plateforme ou
  déclarer la dépendance système ; licences/sources/notices (§7).
- Critère de sortie P0 : les 7 routes `ready` (tests de ce lot mis à
  jour), un export réel par route avec QA + manifeste vérifiés, puis
  seulement exposition MCP.

## 9. Preuves de ce lot

```bash
python3 -m unittest yourcut.catalogue.p0_export.test_p0_export -v
# 15 tests, logique pure : routes fermées, aucune route "ready" en
# silence, demande typée (clés chemin/filtre refusées), machine à
# états, porte QA, manifeste SHA, porte licence installeur
# (GPL/LGPL/nonfree/épinglage). Résultat 2026-12-21 : OK.
```

Non vérifié : aucun encodage réel dans ce lot (logique pure), aucun
installeur construit, validation juridique licences/brevets en attente,
branchement MCP non fait (dernière étape).
