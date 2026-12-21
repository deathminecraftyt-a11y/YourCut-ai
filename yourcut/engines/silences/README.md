# Auto-editor silences — proposition de coupes YourCut

Détecte les silences d'un asset via ffmpeg `silencedetect` (processus
séparé, jamais lié) et **propose** des coupes à approuver. Ce moteur
n'applique **jamais** une coupe : aucune méthode d'application, aucun
fichier écrit, source intacte. L'application relève d'un plan approuvé
(`yourcut.core.plan`) qui consomme les propositions validées par l'humain.

## Contrat typé

```python
from yourcut.engines.silences import SilencesEngine, SilenceJob, SilenceParams

engine = SilencesEngine(assets_root, registry)  # registry: asset_id -> relatif
report = engine.run(SilenceJob(asset_id))        # asset_id opaque, jamais un chemin
print(report.to_json())
```

Paramètres bornés (`SilenceParams`, défauts alignés sur les presets QA) :
`noise_db=-50` (seuil de silence), `min_silence_s=0.8`,
`margin_s=0.12` (respiration conservée de chaque côté de la parole),
`min_cut_s=0.3` (en dessous, pas de proposition).

## Rapport JSON (`yourcut.silences.report/1`)

- `asset_id`, `duration_s`, `params` — aucun chemin dans le rapport.
- `silences[]` : `start_s/end_s`, `start_ms/end_ms`, `duration_s`,
  `position` (`leading|internal|trailing|full`).
- `proposals[]` : `proposal_id` (`cut_001`…), `kind=remove_silence`,
  timecodes s + ms, silence d'origine, `reason_fr`, et statut figé
  `pending_approval`, `applied=false`, `requires_approval=true`
  (toute tentative de pré-approuver lève `ValueError`).
- `keep_segments[]` : ce qui resterait si tout est approuvé.
- `summary` : comptes, `removed_s`, `estimated_duration_after_s`.
- `approval: {required: true, applied: false, status: pending_approval}`,
  `warnings`, `unverified` (écoute humaine, silences intentionnels).

Cas limites : silence de début/fin coupé dès 0 / jusqu'à la fin (marge
côté parole seulement) ; piste entièrement silencieuse ou sans piste
audio → aucune coupe, avertissement explicite ; silence trop court après
marge → pas de proposition, avertissement.

Confinement : registre `asset_id` sous `assets_root`, évasion refusée,
`-protocol_whitelist file`, erreurs sans chemin source recopié.

## Tests synthétiques

`python3 -m unittest discover -s yourcut/engines/silences/tests`
depuis la racine du dépôt (signaux sine/silence générés par ffmpeg,
sautés proprement si ffmpeg est absent).

## Application timeline (2026-12-21)

`apply_approved_silences(state, clip_id, report,
approved_proposal_ids=[...])` (`timeline.py`) calcule le lot
atomique ripple (split/remove/trim/move, clips suivants de la piste
décalés) des seules propositions explicitement approuvées, à
soumettre au plan approuvé. Aucun id / id inconnu / asset différent
= refus fail-closed. Retourne aussi `segment_map` (plages source
conservées par clip) : le catalogue d'opérations v1 n'a pas de
`source_in_ms`, le rendu doit la consommer.
