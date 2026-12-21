# QC d'intégrité de timeline IA — prototype de contrat (déclaratif)

Prototype logique pure : `yourcut/catalogue/timeline_qc_sim/`
(`contract.py`, `test_contract.py`, `__main__.py` rejouable).
Aucun branchement moteur/MCP/produit, aucun commit implicite,
aucun statut de matrice promu par ce document.

## Idée

Une IA soumet une timeline **déjà décrite par l'hôte** (pistes, clips,
assets opaques, durées) et une politique fermée. Le prototype calcule
l'intégrité structurelle déclarée : couverture par piste, trous,
chevauchements, clips orphelins déclarés, assets inutilisés, durée
totale et verdict calculé. Il ne lit aucun projet réel, aucun média,
aucun chemin, et ne répare, ne supprime et n'applique rien : la
sortie est une **proposition de revue seulement**, confiance
`declared_unverified` (« déclaré non vérifié »).

## Entrée (schéma fermé, fail-closed)

`{"schema": "yourcut.timeline-qc/1", "timeline_duration", "assets",
"tracks", "policy"}` — aucun champ libre, aucun texte libre.

- **Durées exactes** : rationnels `{"num", "den"}` uniquement
  (dénominateur > 0, bornés) ; flottants (même `10.0`, `NaN`,
  `Infinity`) et booléens déguisés en nombres refusés. Timeline
  0 < durée ≤ 24 h.
- **Assets** (≤ 512) : `asset_id` opaque unique
  (`[A-Za-z0-9][A-Za-z0-9_-]{0,63}` ; `/`, `\`, `:`, `..`, espaces
  refusés — jamais un chemin), `duration` rationnelle > 0.
- **Pistes** (1 à 32) : `track_id` opaque unique, `kind` fermé
  (`video`, `audio`, `subtitle`, `overlay`), `clips` ≤ 256/piste et
  ≤ 1 024 au total. Piste vide autorisée (trou plein constaté).
- **Clips** : `clip_id` opaque unique globalement, `start` ≥ 0,
  `duration` > 0, fin ≤ durée timeline, `source_offset` optionnel
  ≥ 0 avec `source_offset + duration` ≤ durée de l'asset.
  `asset_id` chaîne inconnue = référence inconnue refusée ;
  `asset_id: null` = **clip orphelin déclaré** (constat selon
  politique, pas un refus silencieux ni une réparation).
- **Politique fermée obligatoire** : `gap`, `overlap`,
  `orphan_clip` ∈ `forbid` / `warn` / `allow` ;
  `min_gap_duration` optionnel (trou signalé seulement si
  **strictement** supérieur au seuil) ; `max_findings` optionnel
  (1–500, défaut 200).
- **Refus nommés, aucun résultat partiel** : champ inconnu/manquant,
  doublons (asset/piste/clip/clé JSON), références inconnues, clips
  hors durée timeline ou asset, valeurs hors bornes, JSON > 256 Kio,
  imbrication > 16. Clés de chemin/URL (`path`, `url`…), de
  réparation automatique (`auto_fix`, `delete`, `trim`…) et de
  verdict revendiqué (`verdict`, `safe`…) refusées avec leurs codes
  propres : un verdict déclaré n'est jamais cru.

## Calculs exacts (rationnels, jamais de flottant)

- **Couverture par piste** : union des intervalles (un
  chevauchement ne compte qu'une fois), durée couverte et ratio
  exacts, compteurs de trous/chevauchements et durées totales.
- **Trous** : complément de l'union dans `[0, durée timeline]`,
  bords inclus (début/fin de piste et piste vide compris).
- **Chevauchements** : segments maximaux où ≥ 2 clips coexistent,
  avec les `clip_ids` exacts du segment ; l'adjacence exacte
  (fin = début suivant) n'est pas un chevauchement.
- **Orphelins déclarés** listés par piste ; **assets inutilisés**
  (déclarés, jamais référencés) toujours en avertissement.
- Sévérité dérivée de la politique : `forbid` → `high`
  (chevauchement interdit → `critical`), `warn` → `medium`,
  `allow` → `info` (constat listé, sans effet sur le verdict).

## Sortie (proposition seulement)

- `verdict` **calculé** : `fail_on_declared_data` si un constat
  `forbid` existe, sinon `warnings_on_declared_data` si un constat
  ≥ `medium`, sinon `no_issue_on_declared_data` — jamais « safe » :
  l'absence de constat ne prouve que la cohérence des valeurs
  déclarées, non vérifiées.
- Constats triés par sévérité décroissante puis type/piste/position
  **avant** troncature (une troncature ne masque pas un constat
  grave et ne change pas le verdict, calculé sur le total).
  Compteurs par type/sévérité **totaux et retournés séparés** ;
  `findings_truncated` / `recommendations_truncated` signalés.
- Recommandations de revue bornées (≤ 50, `review_gap`,
  `review_overlap`…), jamais appliquées : `applied`/`auto_repair`
  toujours `False`, `auto_delete_clip_ids` toujours vide.
- Déterministe, idempotent, entrée jamais mutée.

## Limites assumées

- Aucune vérité média : durées, assets et positions sont crus tels
  que déclarés ; un hôte qui ment obtient un verdict sur ses
  mensonges, d'où `declared_unverified`.
- Pas de transitions, effets, keyframes, vitesse, audio réel ni
  synchronisation A/V : intégrité structurelle seulement.
- Un asset inutilisé avertit même si toutes les politiques sont
  `allow` (choix documenté : signal d'hygiène, jamais un échec).
- Prototype non branché : ni moteur, ni MCP, ni produit ; le MCP
  Quantum unique reste la toute dernière étape, hors périmètre ici.

## Preuves

```bash
cd ~/workspace/YourCut-ai
python3 -m unittest yourcut.catalogue.timeline_qc_sim.test_contract -v
python3 -m py_compile yourcut/catalogue/timeline_qc_sim/*.py
python3 -m yourcut.catalogue.timeline_qc_sim
```
