# Registre des fonctionnalités YourCut (7 modes)

Registre durable unique demandé par Mahmoudi le 2026-12-26 :
chaque fonctionnalité codée de YourCut y est enregistrée au moment
où elle est ajoutée, avec toutes ses informations, pour que le MCP
Quantum unique puisse l'exposer à l'IA directement depuis ce
registre.

- `features.json` — le registre (schéma
  `yourcut.feature-registry/1`). Chaque entrée : `id`, `mode`,
  `description_fr`, `code_paths` (chemins existants dans le repo),
  `parameters` (nom, type, valeurs permises, défaut, requis,
  description FR), `cli_command` + `cli_status`, `mcp_tool` +
  `mcp_status`, `web_command`, `status` honnête, `proof` datée
  (test + résultat observé), `licence_provenance`, `export`.
- `cli_manifest.json` — manifeste CLI/MCP généré depuis le
  registre par `generate_cli_manifest.py` (ne pas éditer à la
  main ; `--check` vérifie qu'il est à jour).
- `tests/test_registry_coherence.py` — test de cohérence : il
  échoue si un outil codé dans `yourcut/web/core.js` ou
  `yourcut/mcp/modes_tools.py` n'a pas d'entrée, si un champ
  obligatoire manque, si un chemin enregistré n'existe pas, ou si
  les paramètres du registre divergent des schémas MCP réels.

```sh
python3 -m unittest yourcut.registry.tests.test_registry_coherence
python3 yourcut/registry/generate_cli_manifest.py --check
```

## Architecture rappelée

- Un seul logiciel, 7 modes : Montage (central connecté),
  Animation, Sound, Photo & Design, VFX & 3D, YourCut CapCut,
  YourCut Motion. Bouton rond flottant déplaçable pour changer de
  mode.
- Pas de mode IA/MCP : le MCP Quantum unique couvre tout YourCut.
  Pas de mode Export : l'export est dans chaque mode.
- Les modes spécialisés créent/éditent des éléments, puis
  l'utilisateur revient au Montage pour les utiliser comme clips
  du même projet.
- Noms MCP du repo : plats canoniques
  `yourcut.<objet>[_<qualificatif>]_<verbe>` (registre gelé
  `yourcut/mcp/registry.py`, plafond relevé de 120 à 130 le
  2026-12-26 pour les 10 outils des 7 modes, budget
  `hors_modes`). Les commandes web `yourcut/web/core.js` gardent
  leurs noms à points (`yourcut.clip.add`…) ; la correspondance
  exacte est dans `web_command` / `mcp_tool` de chaque entrée.
  `project_unified_get` et `template_unified_list` sont distincts
  de `project_get` / `template_list` existants (bundles et
  catalogue Craft) : le projet unifié 7 modes est un magasin
  local séparé (`.yourcut-unified-project.json`).
- CLI : générée du registre gelé comme les autres outils
  (`yourcut <groupe> <action> --args '{}'`, catalogue
  `yourcut catalog`), plus le manifeste ci-dessus.

## Licences et provenance

- **YourCut CapCut — référence CapCraft**
  (`bearcraft-studios/capcraft-android`, réimplémentation open
  source de CapCut Android, Kotlin + Rust, bêta v0.0.4,
  **AGPL-3.0-or-later** ; CapCraft crédite lui-même
  `jub0t/Concat` comme origine). Même contrainte que pour tout
  code AGPL : **ne pas lire/copier son code dans Craft/YourCut**
  (règles `craft/soundcraft/AGENTS.md`). YourCut CapCut est une
  réimplémentation propre **clean-room** depuis les
  fonctionnalités/comportements publics, sauf module/processus
  séparé clairement AGPL, juridiquement propre, décidé et
  documenté dans ce registre. Aucun code CapCraft ni Concat n'a
  été lu ni copié dans ce lot.
- **Risque nom « CapCut »** : marque tierce. Nom interne de mode
  pour l'instant ; avant publication, choisir un nom public
  propre ou valider l'usage descriptif.
- **YourCut Motion — AbsentMotion** (Apache-2.0) : reprise
  possible avec NOTICE/attribution et marquage des modifications.
  Aucun code copié dans ce lot, concepts seulement.
- **Bases Craft** (`craft/filmcraft`, `craft/effectcraft`,
  `craft/soundcraft`) : code présent dans le repo, pas encore
  intégrées comme modes unifiés utilisables — distinction à
  garder : code présent ≠ intégré unifié ≠ utilisable par
  Mahmoudi.

## Statuts honnêtes

`codee_prouvee` (appel réel réussi, preuve datée),
`codee_non_prouvee`, `placeholder`, `non_integree`, `bloquee`
(raison dans `proof`). Mettre à jour l'entrée existante quand une
fonctionnalité change, jamais de doublon.
