# Association Windows `.yourcut` — prototype logique pure (P1-A, 2026-12-21)

Suite P1-A du plan `plan-corrections-packaging-windows.md`, après le
brouillon licence FR P1-B. **Dry-run en mémoire uniquement** : aucun
MSI construit, aucun Windows réel, aucun fichier `packaging/` modifié,
aucun câblage dans `packaging/validate.py` ni dans le MCP (YourCut ne
rejoindra le MCP Quantum unique qu'en toute dernière étape).

Code + tests : `yourcut/catalogue/windows_assoc_sim/`
(`assoc.py`, `__init__.py`, `test_windows_assoc_sim.py`).

## Constat reproduit (statique, pas comportemental)

`packaging/windows/yourcut.wxs` (lu en lecture seule) déclare
`ProgId YourCut.Project` + `Extension yourcut`
(`application/x-yourcut-project`) **sans aucun `Verb`** et sans icône
ProgId (retirée après WIX0094) : statiquement, le double-clic n'a pas
de `shell\open\command`. Le test
`test_current_defect_reproduced_statically` injecte ce fragment actuel
et prouve que `validate_wix_fragment` le refuse. Ce n'est **pas** une
reproduction sur Windows réel (sélecteur d'app ? erreur ? rien ? —
à constater en P1-F).

## Ce que le prototype génère

`generate_association(spec, scope=…)` — périmètre **obligatoire et
explicite**, aucun défaut :

| Scope | Racine Classes modélisée | Note |
|---|---|---|
| `PER_MACHINE` | `HKLM\Software\Classes` | élévation requise |
| `PER_USER` | `HKCU\Software\Classes` | avertissement si exe sous Program Files |
| `PER_USER_OR_MACHINE` | `HKMU\Software\Classes` (résolu selon ALLUSERS) | scope actuel du Package ; les deux portées restent à prouver (P1-F) |

Fragment généré pour `.yourcut` (décidée) :

```xml
<Icon Id="YourCutProjectIcon.ico" SourceFile="$(var.IconPath)" />
<!-- dans le composant du File YourCutExe, comme le ProgId actuel -->
<ProgId Id="YourCut.Project" Description="Projet YourCut AI by Quantum" Icon="YourCutProjectIcon.ico">
  <Extension Id="yourcut" ContentType="application/x-yourcut-project" />
  <Verb Id="open" Command="Ouvrir" TargetFile="YourCutExe" Argument="&quot;%1&quot;" />
</ProgId>
```

- Commande modélisée : `"C:\Program Files\Quantum\YourCut\yourcut-montage.exe" "%1"`
  (exe quoté **et** `"%1"` quoté : un chemin de projet avec espaces
  ne casse pas la commande).
- Icône ProgId : `Icon` dédié `YourCutProjectIcon.ico`, Id **distinct**
  de l'icône ARP `YourCutIcon.ico` (hypothèse WIX0094 n°1 du plan :
  collision d'Id — à confirmer contre l'historique du commit
  `0172595` avant câblage, pas de contournement aveugle).
- Désinstallation : le ProgId vivant dans le composant de l'exe, MSI
  retire les clés possédées (`.yourcut`, `YourCut.Project`,
  `DefaultIcon`, `shell\open\command` sous la racine du scope).
  **Ne jamais supprimer le `UserChoice`** de l'utilisateur (app par
  défaut choisie dans Windows, hors MSI) — le plan de nettoyage
  l'exclut explicitement, test à l'appui.

## Décision NON tranchée : `.yourcut-effets` / `.yourcut-audio`

Déclarées dans `packaging/identity.json`, non associées sous Windows.
Ce prototype ne les invente pas comme décidées : les générer sans
`simulation_only=True` lève `UndecidedDecisionError` ; les variantes
de simulation portent le marqueur SIMULATION dans le fragment et des
Id de File placeholders (`YourCutEffetsExe`/`YourCutAudioExe`, noms
réels du fragment généré par `build-installer.ps1` non vérifiés ici).

Options (constante `SISTER_DECISION`) :

- **A.** Associer chacune à son module (ProgId + Verb + icône
  distincts : effets → `yourcut-effets.exe`, audio → `yourcut-audio.exe`).
- **B.** Associer les deux à `yourcut-montage.exe`.
- **C.** Exclure les deux et le documenter (`identity.json`/notes).

Recommandation conditionnelle : **A, si** l'on prouve d'abord que
`yourcut-effets.exe` et `yourcut-audio.exe` acceptent un chemin de
fichier en argument (non vérifié) ; sinon C documentée plutôt qu'une
association ouvrant le mauvais programme. Décision au coordinateur.

## Validation fail-closed (tests négatifs pour chaque refus)

Spec : argument Verb non quoté / `"%*"` / argument surnuméraire,
Verb absent ou ≠ `open`, chemin exe relatif / UNC / avec `/` / `..` /
non-`.exe`, extension malformée (point, espace, majuscules, tiret en
bord, wildcard…), icône manquante, collision d'Id avec l'ARP, source
d'icône relative ou non-`.ico`, ProgId/ContentType malformés.
Collection : doublons ProgId (insensible à la casse), extension, icône.
Commande : exe non quoté, `%1` non quoté, relatif, `%*`, arguments en
trop. Fragment WiX injecté : XML illisible, aucun ProgId, Verb absent,
argument non quoté, icône non déclarée, doublons ProgId/extension/Id
Icon — garde prototype pour un futur `packaging/validate.py` (P1-A),
**non câblée**.

Passe critique (critic-loop) intégrée : échappement XML des libellés
(testé), refus UNC (exe distant exécuté au double-clic), avertissement
per-user + Program Files, exclusion UserChoice du nettoyage.

## Preuves

```
python3 -m unittest yourcut.catalogue.windows_assoc_sim.test_windows_assoc_sim
Ran 41 tests in 0.031s — OK
```

Aucun fichier `packaging/` touché par ce chantier (hashes SHA-256
relevés avant/après, identiques) ; seuls fichiers nouveaux :
`yourcut/catalogue/windows_assoc_sim/` et le présent document.
Aucun commit, aucun push.

## Non vérifiés, explicitement

- **MSI réel** : fragment non compilé par WiX 5.0.2 ; sémantique exacte
  `ProgId`/`Verb`/`Icon` à vérifier contre la doc de la version
  épinglée avant tout câblage dans `yourcut.wxs` (sérialiser avec
  P1-B, même fichier, un seul auteur à la fois).
- **Double-clic Windows réel**, icône Explorateur, désinstallation
  propre, upgrade, les deux portées per-user/per-machine : P1-F.
- **SmartScreen** (installeur non signé assumé) : non constaté ici.
- Cause réelle de WIX0094 : hypothèse collision d'Id non prouvée.
- Acceptation d'un chemin en argument par les exe Effets/Audio.
- Comportement actuel exact du double-clic `.yourcut` sans Verb.
