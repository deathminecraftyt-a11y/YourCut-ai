# Reproductibilité WiX + SHA256SUMS LF — prototype (2026-12-21)

Prototype logique pure `yourcut/catalogue/wix_repro_sim/`, zone
P1-D/E du plan `plan-corrections-packaging-windows.md` (audit
`audit-packaging-windows.md` §1/§7). Aucune E/S, aucun câblage :
`packaging/windows/build-installer.ps1` lu en lecture seule, non
modifié. Aucun commit, aucun push, aucun build WiX/MSI pour le
produire.

Les trois trous visés, constatés statiquement dans le script actuel :

1. **Épinglage conditionnel** (l.233-248) : WiX 5.0.2 et
   `WixToolset.UI.wixext/5.0.2` installés seulement si absents ; un
   `wix` ou une extension UI préinstallés d'une autre version sont
   acceptés tels quels (l'extension n'est cherchée que par son nom).
2. **Pas de `-pdbtype none`** (l.254-257) : un `.wixpdb` peut partir
   dans `dist/` uploadé en bloc, hors `SHA256SUMS`.
3. **SHA256SUMS CRLF + fausse revérification** (l.264-268) :
   `Set-Content -Encoding ASCII` sous pwsh écrit en CRLF, et la
   « revérification » re-hache le MSI sans relire le fichier ; seul
   le MSI est couvert, `NON-SIGNE.txt` ne l'est pas.

## Usage (prototype, non câblé)

```python
from yourcut.catalogue.wix_repro_sim import (
    build_sha256sums, evaluate_repro, format_report)

# Écriture canonique (l'appelant écrit ces octets tels quels, LF) :
sums = build_sha256sums({"YourCut-0.1.0-x64.msi": msi_bytes,
                         "NON-SIGNE.txt": note_bytes})

# Porte complète : sorties brutes + arguments + artefacts +
# SHA256SUMS RELU depuis le disque (pas la variable d'écriture).
result = evaluate_repro(
    wix_version_raw="5.0.2",                      # wix --version
    ui_extension_raw="WixToolset.UI.wixext 5.0.2",  # wix extension list
    build_args=["build", "yourcut.wxs", "-pdbtype", "none", "-o", "…"],
    artefacts={"YourCut-0.1.0-x64.msi": msi_bytes,
               "NON-SIGNE.txt": note_bytes},
    sha256sums_bytes=sums_relu_du_disque)
print(format_report(result))  # OK… ou REFUS motivé, codes stables
```

Tests : `python3 -m unittest yourcut.catalogue.wix_repro_sim.test_wix_repro_sim -v`

## Règles bloquantes (fail-closed)

| Famille | Refus si… (codes) |
|---|---|
| Version WiX | absente (`WIX_VERSION_ABSENTE`), sortie non reconnue — bannière, `v5.0.2`, `5.0`, `5.0.2.1` (`WIX_VERSION_ILLISIBLE`), ou différente de **5.0.2 exact**, préversion comprise (`WIX_VERSION_DIFFERENTE`). Métadonnée `+build` tolérée (même version semver) |
| Extension UI | absente de la liste, y compris comme préfixe/suffixe d'un autre identifiant (`UI_EXT_ABSENTE`), nom sans version lisible — le trou actuel (`UI_EXT_VERSION_ILLISIBLE`), version ≠ 5.0.2 (`UI_EXT_VERSION_DIFFERENTE`), entrées contradictoires (`UI_EXT_AMBIGUE`) |
| `-pdbtype` | absent (`PDBTYPE_NONE_ABSENT`), valeur ≠ `none` même accompagnée d'un `none` (`PDBTYPE_NON_NONE`), répété (`PDBTYPE_DUPLIQUE`), sans valeur (`PDBTYPE_VALEUR_MANQUANTE`). Formes `-pdbtype none` et `-pdbtype=none` reconnues |
| Artefacts | `.wixpdb`/`.pdb` présent, **même couvert par SHA256SUMS** (`PDB_DANS_ARTEFACTS`), artefact vide, aucun MSI ou plusieurs MSI, nom non canonique (espace, séparateur, `-` initial, `..`), doublon à la casse près (collision Windows) |
| SHA256SUMS relu | vide, BOM, **tout `\r` (CRLF refusé)**, non-ASCII, sans LF final, ligne vide, ligne hors format strict `<hash minuscule>  <nom>` (un espace, tabulation, marqueur `*`, majuscules, hash tronqué, espace final refusés), doublon (casse comprise), auto-référence, **tri non déterministe** (point de code, sans locale) |
| Couverture + relecture | artefact présent non listé (`COUVERTURE_SHA_MANQUANTE`, `NON-SIGNE.txt` compris), nom listé absent (`ARTEFACT_LISTE_ABSENT`), **hash relu ≠ hash recalculé** (`HASH_DIVERGENT`), SHA256SUMS des artefacts différent des octets relus (`SHA256SUMS_DIVERGENT`) |

Décisions du prototype, à confirmer au câblage P1-D/E :

- **Pdb refusé même hashé** plutôt que « couvert par SHA » : avec
  `-pdbtype none` exigé, sa présence prouve que le drapeau n'a pas
  eu l'effet attendu ; l'artefact de référence du plan est
  MSI + SHA256SUMS + NON-SIGNE.txt, rien d'autre.
- **Couverture totale** : tout artefact sauf `SHA256SUMS` lui-même
  est hashé, ce qui tranche la « décision documentée » P1-E dans le
  sens strict (`NON-SIGNE.txt` vérifiable par l'utilisateur).
- Exactement un MSI, noms d'artefacts ASCII sans espace : le format
  `sha256sum` reste alors sans ambiguïté d'interprétation.

## Preuves d'exécution (2026-12-21)

- Tests : `Ran 39 tests … OK` — chaque code de refus a au moins un
  test négatif, plus vecteur SHA256 connu (`abc`), tri déterministe
  quel que soit l'ordre d'insertion, aller-retour écriture→relecture
  avec modification d'un octet entre les deux (`HASH_DIVERGENT`), et
  reproduction de l'état actuel du script (wix 6.0.0 préinstallé,
  extension au nom seul, pas de `-pdbtype`, SHA256SUMS CRLF ne
  couvrant que le MSI) refusée en une passe avec les 4 codes
  attendus dans l'ordre.
- Interop réelle (artefacts témoins dans `/tmp`, aucun MSI) : le
  `SHA256SUMS` généré passe `sha256sum -c` sous Linux
  (`NON-SIGNE.txt: OK`, `YourCut-0.1.0-x64.msi: OK`, sortie 0) et
  `od -c` confirme les LF sans `\r`.
- **Correction d'hypothèse d'audit, mesurée** : la variante CRLF du
  même fichier passe aussi `sha256sum -c` avec GNU coreutils 9.4
  (sortie 0, il tolère le `\r`). L'audit disait ce point non vérifié
  (« lirait un nom suffixé `\r` et échouerait ») : c'est faux sur
  cette version. Le refus CRLF du prototype reste donc une exigence
  de format canonique unique (acceptation P1-E : LF prouvé par
  `od -c`), pas une protection contre un échec démontré de
  `sha256sum` — les parseurs plus anciens ou non-GNU n'ont pas été
  testés.

## Limites et non vérifié, explicitement

- **WiX et MSI réels non vérifiés** : aucun `wix` exécuté, aucun MSI
  produit ni inspecté. Le format exact des sorties `wix --version`
  et `wix extension list` sur Windows n'est pas sourcé localement :
  le parseur accepte les formes plausibles (`nom version`,
  `nom/version`, `nom=version`, version seule) et refuse le reste —
  à confronter à la vraie sortie au premier build P1-D, puis durcir
  ou assouplir en connaissance de cause. De même, `-pdbtype=none`
  et l'insensibilité de casse de la valeur sont supposés, pas prouvés
  contre WiX 5.0.2.
- Le prototype reçoit les artefacts **en mémoire** (octets) : un MSI
  réel de dizaines de Mo devra être hashé en flux au câblage, la
  logique de comparaison restant identique.
- Une erreur de format bloquante (CRLF, BOM, non-ASCII, sans LF
  final) empêche le parsing des lignes : couverture et hashes ne
  sont alors pas contrôlés dans la même passe (les familles
  versions/`-pdbtype` le sont toujours).
- `-pdbtype` apparaissant comme valeur d'une autre option
  (ex. `-o -pdbtype`) serait lu comme le drapeau : sans objet pour
  les arguments réels du script, à garder en tête si les arguments
  deviennent dynamiques.
- Non câblé : ni `build-installer.ps1`, ni le workflow, ni
  `packaging/validate.py` n'appellent ce prototype. L'état actuel du
  packaging reste donc celui de l'audit tant que P1-D/E n'est pas
  exécuté sur autorisation du coordinateur.

## Prochaine action concrète

Au câblage P1-D/E (un seul passage sur `build-installer.ps1`) :
vérifier `wix --version` et la version de l'extension même si
présents (échec si ≠ 5.0.2), ajouter `-pdbtype none`, écrire
`SHA256SUMS` en LF explicite couvrant MSI + `NON-SIGNE.txt`, puis
relire le fichier et le vérifier (cette logique, portée en
PowerShell ou appelée en Python fail-closed), avec les tests
négatifs ci-dessus comme garde de non-régression. Preuve finale
toujours P1-F : `sha256sum -c` vert sur l'artefact réel téléchargé,
`dist/` sans pdb, versions consignées dans le log du job.
