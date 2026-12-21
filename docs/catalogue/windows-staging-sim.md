# Staging Windows anti faux-vert — prototype simulé (P1-C)

Prototype logique pure, **non câblé** : `packaging/` n'est pas modifié
(lecture seule), aucun build, aucun MSI, aucun commit/push. Il simule la
garde corrigée du plan `plan-corrections-packaging-windows.md` P1-C
(audit `audit-packaging-windows.md` §6) sur un staging simulé — dict
mémoire ou dossier temporaire chargé en mémoire — pour prouver les
refus avant de toucher au script PowerShell réel.

Code : `yourcut/catalogue/windows_staging_sim/` (`staging.py`,
`__init__.py`, `test_windows_staging_sim.py`).

## Règles (fail-closed, toutes bloquantes)

- **Python absent = refus** (`PYTHON_ABSENT`), jamais le warning actuel
  qui emballe sans `packaging/validate.py`. `detecter_python()` est
  injectable et toute erreur de détection vaut absence.
- **Binaire non-vide ne suffit pas** : pour chacun des 6 `.exe` attendus
  (3 modules × GUI/CLI, noms visibles de `packaging/identity.json`) —
  magic `MZ`, taille ≥ 64 Kio (seuil plausible, paramétrable), en-tête
  PE parsé (`e_lfanew` borné, signature `PE\0\0`), machine x64
  `0x8664`, **SHA256 épinglé** par l'appelant (pin absent, malformé ou
  divergent = refus, comparaison `hmac.compare_digest`). Un `.exe`
  inattendu/non épinglé dans le staging est aussi refusé.
- **Icône / RTF / NOTICE présents avant verdict** : icône ICO valide
  (≥ 9 tailles, entrées non tronquées), `licence-fr.rtf` avec en-tête
  `{\rtf` et crédit exact « Based on YourCut AI by Quantum, created by
  Nlox. », `NOTICE` non vide portant le même crédit. Un placeholder
  vide ou sans crédit ne passe pas.
- **Noms** : chemins absolus, `..`, antislashs et doublons insensibles
  à la casse (Windows) refusés ; entrées non-`bytes` refusées sans
  crash ; le chargeur de dossier refuse les liens symboliques.
- **Verdict** : `REFUSE` dès une issue, sinon
  `STAGING_VALIDE_PAS_PREUVE_WIX`. `pret_wix` vaut **toujours `False`** :
  `-StageOnly` (mode `stage_only`) ne produit jamais un verdict
  « prêt WiX », et la simulation complète non plus — seul un vrai
  `wix build` + installation Windows réelle (P1-F) prouvera WiX/MSI.
  Un mode inconnu (y compris `pret_wix`) est refusé.

## Preuves (exécutées le 2026-12-21, Linux)

`python3 -m unittest yourcut.catalogue.windows_staging_sim.test_windows_staging_sim -v`
→ **26 tests, OK** (0 échec). Couverture négative incluse : faux exe de
4 octets `4D 5A 90 00` refusé même avec son propre hash épinglé, RTF
absent refusé, hash divergent refusé, python absent refusé, icône/
NOTICE absentes ou sans crédit, MZ gonflé sans PE, machine x86, ELF,
exe surprise, doublon de casse, traversée de chemin, icône tronquée,
frontière de taille (seuil−1 refusé, seuil accepté), symlink refusé.

## Limites / non vérifiés

- **Windows/WiX réels non vérifiés** : aucun `build-installer.ps1`
  exécuté, aucun MSI produit/inspecté, aucune installation. Le câblage
  dans le script PowerShell (fail-closed python, contrôle PE, icône/RTF
  dans `-StageOnly`, test CI) reste le chantier P1-C réel.
- Confiance d'entrée : la logique pure ne peut pas vérifier que
  `python_disponible` dit vrai (l'appelant doit passer
  `detecter_python()`) ni que les hashes épinglés viennent d'une source
  fiable (artefacts CI vérifiés) plutôt que du staging lui-même.
- Seuil 64 Kio = plausibilité minimale, pas une preuve d'exécutable
  fonctionnel ; l'exécution `--version` reste au job build (plan P1-C).
- Hors périmètre ici : parsing XML `.wxs`/fragment, unicité des
  `Component Id`, compte `LICENSES/`, association `.yourcut` (P1-A),
  génération du RTF fr-fr (P1-B), reproductibilité WiX (P1-D).
