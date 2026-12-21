# Prototype pur — contrat proxy média mobile (simulation)

Date : 2026-12-21. Zone exclusive de ce lot :
`yourcut/catalogue/proxy_media_sim/` (code + tests) et ce document.
Aucun commit/push, aucun branchement produit, aucun MCP (dernière
étape, règle Nlox). Logique pure mémoire : aucun transcodage, aucun
fichier média, aucun chemin — le contrat que le produit devra brancher
plus tard, mobile d'abord.

## Ce qui est livré

`sim.py` : `RegistreProxy` avec `creer_proxy(demande)`,
`estimer(demande)`, `resoudre_clip(clip, source, proxy_id=None)`,
tous fail-closed (refus typé à code stable, jamais d'exception sur
entrée IA hostile : types ambigus `bool`/`float`/`str`, clés entières,
valeurs non hachables, entiers géants).

- **Proxy lié à l'asset par empreinte** : un `Proxy` porte
  `(asset_id, asset_sha256, asset_version, largeur, hauteur, fps,
  duree_images_original)` et un `proxy_id` déterministe dérivé par
  SHA-256 de ces champs (même demande → même id, création idempotente).
  Aucun champ chemin n'existe dans le modèle.
- **Demande fermée, chemin libre refusé** : exactement
  `{asset_id, asset_sha256, preset}` ou `{asset_id, asset_sha256,
  largeur, hauteur, fps_num, fps_den}`. Toute clé de chemin
  (`path`, `chemin`, `proxy_path`, `output_path`, `url`, `ffmpeg_args`,
  …) → `chemin_libre_interdit` ; toute autre clé en trop/manquante →
  `cle_inconnue_ou_manquante`. Idem côté bascule : `source` fermée
  `{proxy, original}`, un libellé type `/tmp/proxy.mp4` ou un
  `proxy_id` type chemin → `chemin_libre_interdit`.
- **Résolution/fps bornés mobile** : presets `mobile_360/540/720`
  (petit côté cible, ratio préservé, dimensions paires, jamais
  d'upscale — un original 640×360 donne le même proxy pour les trois
  presets). Custom borné : grand côté ≤ 1280, petit côté 90..720,
  ≤ 921 600 pixels, pair, ratio à 1 % près, pas d'upscale
  (`resolution_hors_bornes`, `resolution_impaire`,
  `ratio_non_preserve`, `upscale_interdit`). FPS proxy ≤ 30, ≥ 10
  (sauf original plus lent), et `fps_original / fps_proxy` entier
  1..4 (`fps_hors_bornes`, `fps_ratio_non_entier`) : 60→30, 50→25,
  59,94 (60000/1001)→30000/1001. Le ratio entier garantit que chaque
  image proxy tombe sur une image originale exacte.
- **Bascule sans perte IDs/temps** : le clip reste exprimé en images
  de la base de temps originale (`entree_image`, `sortie_image`,
  `debut_timeline_image`) ; `resoudre_clip` ne change que
  `source/proxy_id/largeur/hauteur/fps`. Testé : identité timeline
  strictement égale proxy vs original et aller-retour stable. Si
  plusieurs proxies courants coexistent sans `proxy_id` explicite →
  `proxy_ambigu`, jamais un choix silencieux (trou de la passe
  critique, corrigé + testé).
- **Périmé / divergent refusés** : remplacer l'original (version+1,
  nouvelle empreinte) rend l'ancien proxy `proxy_perime` en résolution
  proxy, l'original restant résoluble et la régénération débloquant la
  bascule. Même version mais empreinte différente (altération) →
  `hash_divergent`, à la création comme à la résolution. Proxy de
  durée/géométrie incohérente avec l'original malgré hash/version
  égaux → `proxy_incoherent`. Même une fixture hôte ne peut pas créer
  un proxy hors bornes (8K, 60 fps, impair : `ValueError` au
  constructeur).
- **Estimation taille bornée** : toujours un intervalle `(bas, haut)`
  en octets, jamais un point — 0,04–0,12 bit/pixel/image H.264 +
  audio 64–96 kbps + 2 % conteneur en borne haute, arithmétique
  `Fraction` exacte, monotone en résolution. `estimer` applique les
  mêmes refus que `creer_proxy`.
- **Fixtures déterministes** (`fixtures()`) : UHD 3840×2160@60 (60 s),
  vertical 1080×1920@30 (30 s), NTSC 1920×1080@60000/1001, petit
  640×360@24 (10 s) ; empreintes dérivées d'étiquettes, ids stables
  d'une exécution à l'autre (testé).

## Preuves exactes (2026-12-21)

```bash
PYTHONDONTWRITEBYTECODE=1 python3 -m unittest \
  yourcut.catalogue.proxy_media_sim.test_proxy_media_sim -v
# Ran 23 tests in 0.005s — OK
# (création liée hash, vertical/NTSC/sans-upscale, idempotence,
#  custom, hash divergent/invalide, chemin libre, entrées hostiles,
#  bornes résolution/fps, bascule sans perte, proxy absent/périmé/
#  divergent/incohérent/ambigu, estimation, passe critique)
```

Mesures déterministes (fixtures × presets, exécutées) :

| asset | preset | proxy | fps | estimation |
|---|---|---|---|---|
| asset_uhd_60 (60 s) | mobile_360 | 640×360 | 30 | 2,55–7,08 Mo |
| asset_uhd_60 | mobile_540 | 960×540 | 30 | 5,15–15,01 Mo |
| asset_uhd_60 | mobile_720 | 1280×720 | 30 | 8,77–26,12 Mo |
| asset_vertical_30 (30 s) | mobile_720 | 720×1280 | 30 | 4,39–13,06 Mo |
| asset_ntsc_5994 | mobile_720 | 1280×720 | 30000/1001 | 8,77–26,09 Mo |
| asset_petit_24 (10 s) | mobile_720 | 640×360 (sans upscale) | 24 | 0,36–0,97 Mo |

Passe critique (critic-loop) : 4 trous reproduits avant correction —
choix silencieux entre plusieurs proxies, fixture proxy 8K/60
résoluble, `clip_id` type chemin accepté, entiers géants non bornés —
chacun corrigé et couvert par `TestPasseCritique`.

## Non vérifiés / limites assumées

- **Transcodage réel non vérifié** : aucun encodeur n'est appelé ; les
  bornes bits/pixel sont des hypothèses de contrat, pas des mesures
  sur contenu réel. La taille réelle d'un proxy H.264/HEVC/AV1 mobile
  reste à mesurer au branchement.
- **Appareil réel non vérifié** : fluidité de lecture 720p30, mémoire,
  chauffe et stockage sur le téléphone/tablette de Nlox non testés ;
  le plafond 1280×720@30 est un choix de contrat prudent, pas un
  résultat d'appareil.
- **Aucun branchement produit** : pas de stockage confiné réel, pas
  d'invalidation sur ré-import réel, pas d'UI de bascule, pas de MCP
  (dernière étape). Vidéo seulement : audio/image refusés
  (`type_media_sans_proxy`). Un original plus petit que 90 px de petit
  côté n'a pas de proxy (refus borné, original utilisable).
- La prévisualisation d'une image impaire en ratio fps 2 tombe entre
  deux images proxy (arrondi d'affichage) ; le temps timeline, lui,
  reste exact en images originales — c'est le contrat, à confirmer
  visuellement au branchement.
