# Prototype pur — validateur interchange timeline (simulation)

Date : 2026-12-21. Zone exclusive de ce lot :
`yourcut/catalogue/interchange_sim/` (code + tests) et ce document.
Aucun commit/push, aucun branchement produit, aucun MCP (dernière
étape, règle Nlox).

## Ce qui est livré

`validator.py`, logique pure sans E/S ni processus :
`export_master`, `import_interchange`, `roundtrip`, `canonical_master`,
`dumps_canonical`, plus trois fixtures déterministes
(`fixture_simple`, `fixture_with_losses`, `fixture_ntsc`).

Contrat simulé :

- **Format maître JSON YourCut versionné** : `format: "yourcut-master"`,
  `version: 1` (entier exact ; `1.0` et `true` refusés), `fps`,
  `assets` (id, kind video/audio, uri, durée), `tracks` (id, kind, nom,
  clips : id, `asset_id`, `timeline_start`, `source_in`, `duration`,
  effets id/type/params).
- **Modèle interchange simplifié** : `yourcut-interchange-sim` v1, même
  structure plus `declared_losses`. Inspiré des concepts
  d'OpenTimelineIO (Apache-2.0, interchange seulement) mais **ce n'est
  ni OTIO, ni EDL, ni FCPXML, ni AAF** : aucun format réel n'est lu ni
  écrit, aucune bibliothèque tierce n'est utilisée (stdlib seule).
- **Temps rationnels exacts** : chaînes `"num/den"` (ou entier de
  secondes) parsées en `fractions.Fraction`, forme canonique réduite
  `"num/den"` toujours dénominateur présent (`"8/2"` → `"4/1"`,
  `"50/2"` fps → `"25/1"`). Flottants refusés partout (temps, fps,
  paramètres d'effet, version) : `4.0`, `0.8`, `25.0` = refus typé.
  Fixture NTSC `30000/1001` fps : début du 2e clip = 90 images =
  `3003/1000` s exact, sans aucun flottant.
- **IDs stables** : pattern `[A-Za-z0-9][A-Za-z0-9._-]{0,127}`, uniques
  globalement (assets, pistes, clips, effets confondus), préservés
  verbatim dans l'aller-retour, ordre des pistes/clips/effets préservé.
  Des clips désordonnés ou qui se chevauchent sont refusés, jamais
  réordonnés en silence.
- **Pertes déclarées explicitement, jamais silencieuses** : seuls
  `opacity` (vidéo, 0..1), `volume_gain` (audio, 0..4), `fade_in` /
  `fade_out` (durée ≤ clip, somme des deux ≤ clip) sont représentables.
  Tout autre type d'effet — connu (`gaussian_blur`, `color_lut`,
  `speed_ramp`…) ou inconnu/futur — est retiré du document interchange
  et listé dans `Result.losses` **et** embarqué dans le document
  (`declared_losses` : `clip_id`, `effect_id`, `effect_type`, raison),
  dans l'ordre de traversée. L'import relit ces pertes et les rend ;
  une perte déclarée incohérente (clip inconnu, effet en fait
  représentable, effet aussi présent dans le document) est refusée.
  Les paramètres de l'effet perdu ne sont pas recopiés (contenu
  arbitraire) mais son identité complète l'est.
- **Clé inconnue = refus, pas perte silencieuse** : une `transition`
  non modélisée, un champ en trop, un paramètre d'effet en trop sont
  refusés (`unknown_key`). Ce prototype ne jette pas ce qu'il ne
  connaît pas.
- **Refus typés fail-closed, jamais d'exception** (y compris entrées
  hostiles non hachables : `kind=[]`, `asset_id=[]`, clés entières) :
  - timecode négatif (`timeline_start`, `source_in`, `duration`,
    durée d'asset, durée de fade) et durée nulle ;
  - fps incohérent : nul/négatif/flottant/`"25/0"`/> 240, et
    **frontières de clip non alignées sur la grille d'images**
    (`duration: "1/30"` à 25 fps refusé) ;
  - référence d'asset absente (`asset_id` inconnu, `null`, asset
    supprimé), asset audio sur piste vidéo et inverse, plage source
    au-delà de la durée de l'asset ;
  - IDs dupliqués/invalides, format inconnu, version non supportée,
    effet représentable incohérent (opacité > 1, opacité sur audio,
    fade plus long que le clip, même type représentable en double sur
    un clip), bornes anti-DoS (rationnels ≤ 18 chiffres, temps ≤ 24 h,
    ≤ 10 000 items déclarés inclus).
- **Aller-retour prouvé** : `roundtrip` n'est `ok` que si le maître
  réimporté égale le maître canonique, c'est-à-dire l'original modulo
  exactement les pertes déclarées, et si les pertes relues à l'import
  égalent celles de l'export. Timeline vide et asset inutilisé sont
  acceptés et préservés.

## Preuves exactes (2026-12-21)

```bash
PYTHONDONTWRITEBYTECODE=1 python3 -m unittest \
  yourcut.catalogue.interchange_sim.test_interchange_sim -v
# Ran 23 tests — OK
# (aller-retour sans perte identique, IDs stables/ordre/déterminisme,
#  rationnels canoniques, NTSC exact, timeline vide, asset inutilisé,
#  pertes listées + embarquées + relues, effet inconnu déclaré,
#  clé inconnue refusée, timecode négatif, fps incohérent + alignement,
#  référence asset absente, IDs dupliqués/invalides, chevauchement,
#  source hors asset, effets incohérents, fades cumulés, format/
#  version/clés/types hostiles sans crash, import interchange refusé :
#  effet non représentable, declared_losses incohérentes)
```

Sortie mesurée des fixtures :

```
simple ok= True pertes= [] raisons= ()
pertes ok= True pertes= [('fx-flou', 'gaussian_blur'),
  ('fx-lut', 'color_lut'), ('fx-rampe', 'speed_ramp')] raisons= ()
ntsc ok= True pertes= [] raisons= ()
declared_losses embarquees: 3
import pertes relues egales: True
```

Passe critique adversariale (trous trouvés par sondage, corrigés,
couverts par tests) : `version: 1.0` acceptée par égalité Python,
fades cumulés dépassant le clip, même effet représentable en double
sur un clip, fin de timeline au-delà de la borne 24 h,
`declared_losses` hors borne anti-DoS, clés non-chaînes dans les
paramètres d'un effet perdu, valeurs non hachables (`kind=[]`…) qui
auraient levé `TypeError` au lieu d'un refus typé.

## Limites assumées du modèle simulé

- Les clips audio sont soumis à la même grille d'images que la vidéo ;
  un vrai interchange alignerait l'audio à l'échantillon.
- Pas de transitions, marqueurs, métadonnées libres, pistes imbriquées,
  timecode drop-frame, ni références média relatives/absolues résolues :
  l'`uri` d'asset est opaque et préservée telle quelle — l'intégrateur
  devra la valider avant toute ouverture de fichier.
- Une seconde génération export→import→export ne ré-émet pas les
  pertes d'origine (les effets ont déjà disparu du maître réimporté) ;
  seul le document interchange de première génération les porte.
- Bornes politiques du prototype (fps ≤ 240, temps ≤ 24 h,
  10 000 items) : à re-trancher avant intégration FilmCraft.

## Non vérifié

- **OTIO / FCPXML / EDL / AAF réels** : aucun fichier de ces formats
  produit, lu ou validé ; aucune bibliothèque OpenTimelineIO exercée.
- **Autres logiciels** (Premiere, DaVinci Resolve, Final Cut, Avid) :
  aucun aller-retour réel, aucune compatibilité démontrée.
- Intégration FilmCraft, catalogue 1320 (aucun statut modifié par ce
  lot), rendu, médias réels, appareil réel : non exercés.
- Ce prototype ne prouve que le contrat simulé ci-dessus, en logique
  pure, sur fixtures déterministes.
