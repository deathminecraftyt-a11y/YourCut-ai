# Contrôle de continuité IA — prototype de contrat (déclaratif)

Prototype logique pure : `yourcut/catalogue/continuity_check_sim/`
(`contract.py`, `test_contract.py`, `__main__.py` rejouable).
Aucun branchement moteur/MCP/produit, aucun commit implicite,
aucun statut de matrice promu par ce document.

## Idée

Une IA demande un contrôle de continuité **entre plans déjà décrits
par l'hôte**. Le prototype ne lit aucun média, n'analyse aucun
pixel, n'identifie aucune personne et ne corrige rien : toutes les
valeurs sont **déclarées par l'hôte** et la sortie porte la
confiance `declared_unverified` (« déclaré non vérifié »). Les
personnages ne sont désignés que par des rôles opaques (`role_id`),
les accessoires/tenues par des identifiants opaques.

## Entrée (schéma fermé, fail-closed)

`{"schema": "yourcut.continuity-check/1", "shots": [...], "rules": {...}}`

- **Plans** (1 à 200, ordonnés, monotones, sans chevauchement ;
  adjacence et trous autorisés) : `shot_id`/`scene_id` opaques
  uniques (aucun chemin : `/`, `\`, `:`, `..` refusés), `start_s` et
  `duration_s` rationnels exacts `{"num", "den"}`, `gaze_direction`
  et `movement_direction` fermées, `camera_axis_side` fermé,
  `color_temperature_k` rationnelle (1 000–12 000 K), `luminance`
  rationnelle (0–1), `characters` (≤ 8 : `role_id`, `wardrobe_id`
  opaque ou `null`, `prop_ids` ≤ 16), `continuity_events` (≤ 32),
  `label` optionnel borné (≤ 80 caractères, NFC, sans contrôle).
- **Règles** : `enabled` fermé et sans doublon parmi
  `direction_inversion`, `camera_axis_jump`, `light_color_shift`,
  `prop_wardrobe_change`, `short_cut`. Seuils rationnels exacts
  bornés, **obligatoires si la règle est activée, refusés sinon**
  (`temperature_delta_k_max`, `luminance_delta_max`,
  `min_shot_duration_s`) ; `max_alerts` optionnel (1–200).
- **Refus nommés, aucun résultat partiel** : champ inconnu/manquant,
  booléen déguisé en nombre, flottant (même `1.0`, `NaN`), plans
  chevauchants/non monotones, identifiants dupliqués ou ressemblant
  à un chemin, valeurs hors bornes, entrée JSON > 256 Kio. Clés
  d'identité/biométrie (`face_id`, `person_name`…), de chemin/URL,
  de correction automatique (`auto_fix`, `delete_shot`…) et de
  verdict revendiqué (`safe`, `verdict`…) refusées avec leurs codes
  propres : un verdict « safe » déclaré n'est jamais cru.
- **Événements déclarés** (`prop_appears`, `prop_disappears`,
  `wardrobe_changed` ; pour une tenue, `item_id` = nouvelle tenue,
  ou ancienne si la nouvelle est `null`) : ils n'excusent que le
  changement exact visé (rôle + objet + sens). Un événement sans
  changement correspondant, ou posé sur le premier plan / après un
  changement de scène, est refusé — pas d'excuse en blanc.

## Contrôles (paires adjacentes, même scène déclarée seulement)

Un changement de scène déclaré coupe tous les contrôles, y compris
la durée courte du premier plan de la nouvelle scène.

| Règle | Déclenchement | Sévérité |
|---|---|---|
| `direction_inversion` | regard ou mouvement gauche↔droite (`center`/`up`/`down`/`static`/`none` jamais) | `medium` |
| `camera_axis_jump` | axe caméra déclaré gauche↔droite (`on_axis`/`none` neutres) | `high` |
| `light_color_shift` | écart température ou luminance **strictement** au-delà du seuil (égalité tolérée), une alerte par mesure | `medium`/`high` (≥ 2× seuil)/`critical` (≥ 4×), rationnels exacts |
| `prop_wardrobe_change` | accessoire apparu/disparu ou tenue changée, rôle présent dans les deux plans, sans événement déclaré | accessoire `medium`, tenue `high` |
| `short_cut` | durée du plan d'arrivée strictement sous le minimum (égalité tolérée) | `medium`/`high` (≤ min/2)/`critical` (≤ min/4) |

## Sortie (proposition seulement)

- `status` : `alerts_found` ou `no_alerts_on_declared_data` — jamais
  « safe » : l'absence d'alerte ne prouve pas la continuité réelle,
  seules les règles activées ont été contrôlées sur des valeurs non
  vérifiées.
- Alertes triées par sévérité décroissante puis position/règle/
  détail (avant troncature, pour ne pas masquer une alerte grave),
  chacune citant les deux plans, la scène, la règle, les valeurs
  déclarées canoniques et la sévérité calculée.
- Compteurs par règle/sévérité **totaux et retournés séparés** ;
  troncatures (`alerts_truncated`, `recommendations_truncated`)
  signalées avec les totaux réels.
- Recommandations de revue humaine bornées (≤ 50), jamais
  appliquées ; `applied`/`auto_correction` toujours `False`,
  `auto_delete_shot_ids` toujours vide. Toute correction future
  exigerait plan exact + aperçu + approbation humaine.
- Idempotence et non-mutation des entrées.

## Limites assumées (non vérifié)

- Aucun pixel réel : si l'hôte déclare des valeurs fausses, les
  alertes le sont aussi. Règles et seuils provisoires, à valider sur
  de vrais montages avant tout branchement.
- Direction regard/mouvement déclarée au niveau du plan, pas par
  personnage ; un rôle absent d'un des deux plans n'est pas signalé
  (cadrage possible) ; seule l'adjacence est contrôlée (une scène
  qui revient plus tard n'est pas comparée à sa précédente venue) ;
  le premier plan d'une scène n'est pas signalé pour durée courte.
- Aucun branchement MCP/produit : le MCP Quantum unique reste la
  toute dernière étape, quand tout sera fini et prouvé.

## Preuves

```bash
cd ~/workspace/YourCut-ai
python3 -m unittest yourcut.catalogue.continuity_check_sim.test_contract -v
python3 -m py_compile yourcut/catalogue/continuity_check_sim/*.py
python3 -m yourcut.catalogue.continuity_check_sim
```
