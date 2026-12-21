# Prototype pur — validateur routes export (simulation)

Date : 2026-12-21. Zone exclusive de ce lot :
`yourcut/catalogue/export_route_sim/` (code + tests) et ce document.
Aucun commit/push, aucun branchement produit, aucun MCP (dernière
étape, règle Nlox). Contexte lu : `synthese-p0-p1.md` — les 7 routes
export IA restent `blocked` au P0 ; ce prototype ne les débloque pas,
il modélise le jugement d'une route avant tout encodage.

## Ce qui est livré

`validator.py`, logique pure sans E/S ni processus :
`validate_route(request, build) -> Verdict` et `enumerate_matrix()`.

- **Matrice fermée** codec vidéo × conteneur × ratio × audio :
  5 (`h264`, `hevc`, `av1`, `vp9`, `prores422hq`) × 4 (`mp4`, `mov`,
  `mkv`, `webm`) × 5 (`16:9`, `9:16`, `1:1`, `4:5`, `21:9`) × 4
  (`aac`, `opus`, `pcm24`, `none`) = **400 combinaisons**, énumérées de
  façon déterministe contre un build de référence simulé complet :
  **174 valides / 226 invalides** (mesuré, voir preuves). La table
  conteneur est une politique YourCut volontairement plus étroite que
  ce que certains muxeurs tolèrent (ex. `mp4`+`pcm24` refusé,
  `webm` = `vp9`/`av1` + `opus` seulement) ; le master ProRes est
  refusé en ratios vertical/carré par politique, pas par impossibilité
  technique — les codes de raison distinguent les deux
  (`container_*_incompatible` vs `ratio_policy_forbidden`).
- **Fail-closed** : valeur inconnue, clé en trop (dont `output_path`,
  `ffmpeg_args`, `filter`, `target_bitrate_kbps`), clé manquante, type
  ambigu (`bool`, `NaN`, `inf`, `"1920"`, `crf=23.0`, `fps=30.0`),
  dimensions impaires en chroma 4:2:0, ratio déclaré ≠ dimensions
  (comparaison exacte par fraction), fps hors {24,25,30,50,60}, durée
  hors ]0, 4 h], audio incohérent (débit/canaux/échantillonnage) :
  refus typé avec codes stables, jamais d'exception — y compris sur
  entrées hostiles non hachables (`video_codec=[]`, clés entières),
  trou trouvé par la passe critique et couvert par test.
- **Id 856, décision non tranchée** : `bitrate_mode` accepte `crf`
  **et** `cqp`, sans défaut — mode absent/inconnu (`cbr` inclus) =
  refus ; `crf` XOR `qp`, bornés 0..51 (borne politique uniforme de la
  matrice), jamais avec un débit cible. ProRes : aucun des deux
  (profil fixe), mode/qualité présents = refus. Ce prototype ne choisit
  pas entre CRF et CQP ; les deux intervalles d'estimation se recouvrent.
- **Licence encodeur vérifiée par route** : l'encodeur requis est nommé
  avec sa licence (`libx264`/`libx265` GPL-2.0+, `libsvtav1`/
  `libvpx-vp9`/`libopus` BSD-3-Clause, natifs `prores_ks`/`aac`/
  `pcm_s24le` LGPL-2.1+), et la licence du **binaire** FFmpeg résultant
  est dérivée des flags déclarés (`--enable-gpl` ⇒ GPL-2.0+,
  `+--enable-version3` ⇒ GPL-3.0+, sinon LGPL-2.1+). Licence encodeur
  ≠ licence binaire : une route AV1 sur le build de référence reste un
  binaire GPL parce que le build contient libx264/libx265.
  **`--enable-nonfree` est toujours rejeté**, sous toute variante
  (casse, espaces, sans `--`, `_`) : binaire non redistribuable.
  Flags en allowlist fermée (flag inconnu ou injecté = refus), encodeur
  absent du build ou sans son flag `--enable-*` = refus, encodeur GPL
  sans `--enable-gpl` = refus, binaire GPL sans notices ou sans sources
  correspondantes déclarées = bloqué. Brevets H.264/HEVC signalés
  (`patent_review_required`), non couverts par la licence logicielle,
  non tranchés ici.
- **Estimation taille bornée** : toujours un intervalle `(bas, haut)`
  en octets, jamais un point ni une promesse — bits/pixel de référence
  par codec à qualité 23, ×2 par −6 de qualité (plafonné), intervalle
  CQP plus large que CRF (quantizer fixe plus sensible au contenu),
  audio au débit déclaré (PCM24 calculé), surcoût conteneur 0,5–2 %.
  Monotonie qualité/durée et AV1 < H.264 à qualité égale testées.
  Exemples mesurés (60 s, 1920×1080, 30 fps, AAC 192 kbps) :
  H.264 CRF 23 → 32,4–104,3 Mo ; H.264 CQP 23 → 24,0–138,5 Mo ;
  AV1 CRF 23 → 14,3–44,3 Mo ; ProRes 422 HQ + PCM24 → 819–1 012 Mo.

## Preuves exactes (2026-12-21)

```bash
PYTHONDONTWRITEBYTECODE=1 python3 -m unittest \
  yourcut.catalogue.export_route_sim.test_export_route_sim -v
# Ran 22 tests in 0.034s — OK
# (routes valides, matrice 400 déterministe, combinaisons invalides,
#  id 856, clés/types hostiles sans crash, géométrie, audio,
#  nonfree/flags/GPL-sources/encodeur absent, estimation bornée)
```

Énumération mesurée : `matrice 400 valides 174 invalides 226`
(valides par codec : h264 45, hevc 45, av1 40, vp9 30, prores422hq 14 ;
par conteneur : mkv 88, mov 36, mp4 30, webm 20).

## Non vérifié (explicite)

- **Aucun encodage réel** : ni HEVC, ni AV1, ni VP9, ni ProRes, ni
  H.264 dans ce lot — logique pure seulement. L'export H.264 prouvé
  localement ailleurs ne valide ni cette matrice ni ces estimations ;
  les bits/pixel sont des ordres de grandeur de simulation, pas des
  mesures, et aucun muxage réel ne prouve que les 174 combinaisons
  « valides » s'écrivent effectivement dans leurs conteneurs.
- **FFmpeg installeur non vérifié** : le descripteur de build est
  *déclaré* par l'appelant ; rien ne prouve qu'un binaire épinglé
  (version + SHA binaire/sources par plateforme) existe dans
  `packaging/`, ni que ses flags réels correspondent au déclaré —
  c'est le trou P0 export §7, zone packaging, toujours ouvert.
- Licences d'encodeurs posées de connaissance générale, **non
  revérifiées sur sources officielles datées** dans ce lot ; validation
  juridique licences/brevets en attente (comme la licence YourCut).
- Décision id 856 (CRF vs CQP, et débit Mbps vs CRF du P0) toujours à
  trancher par Nlox ; ce prototype accepte les deux sans en promouvoir
  aucun, et n'est branché ni au moteur, ni à l'UI, ni au MCP.
