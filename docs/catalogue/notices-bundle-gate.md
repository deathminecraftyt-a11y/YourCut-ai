# Prototype garde bundle notices — listing d'artefact, fail-closed

Prototype du 2026-12-21, suite à `rapport-copie-notices.md` (9 notices
craft-libs copiées, `cmp` 9/9) et `rapport-fermeture-notices.md` (trou
fermé dans le dépôt, mais embarquement installeur/bundle **non prouvé** ;
amélioration proposée : `packaging/validate.py` ne refuse pas encore un
bundle sans les 9 fichiers). Ce document n'est pas un avis juridique.

**Périmètre** : logique pure dans
`yourcut/catalogue/notices_bundle_gate/` (`gate.py`, `fixtures.py`,
`test_notices_bundle_gate.py`) + ce document. Aucune E/S, aucun réseau,
**aucun artefact réel lu ou inventé** (fixtures de listings simulés
tar/zip/MSI et autres canaux), **aucun câblage packaging/CI**, aucun
commit/push. `packaging/validate.py` a été lu en lecture seule : il
exige aujourd'hui nommément `LICENSE`, `NOTICE`, `THIRD-PARTY.md`,
`LICENSES/Apache-2.0.txt` dans le dépôt et la présence des chaînes du
bundle dans les scripts d'installeurs, mais aucun des 9 chemins
craft-libs et aucun listing d'artefact.

## Ce que la garde vérifie

`check_listing(listing, channel, observed_sha256=None)` reçoit un
listing injecté (chemins tels que `tar -tf`, listing zip, `dir /s`
après extraction MSI…) et refuse (`NoticesGateError`) sauf si les
**13 chemins** suivants sont présents sous un même préfixe :

- `LICENSE`, `NOTICE`, `THIRD-PARTY.md` ;
- `LICENSES/Apache-2.0.txt` — exactement une fois dans tout le listing
  (non-duplication décidée par le plan) ;
- les 9 `LICENSES/craft/craft-libs-{ATTRIBUTION,NOTICE,MIT}-<app>-<rév>`
  (filmcraft `52b9746`, effectcraft `a754ce6`, soundcraft `abe14c9`).

| Canal | Préfixe exigé (suffixe) | Casse |
|---|---|---|
| `linux-tarball` | `…/share/doc/yourcut/` | exacte |
| `flatpak` | `app/share/doc/yourcut/` | exacte |
| `linux-deb-rpm` | `usr/share/doc/yourcut/` | exacte |
| `macos-dmg` | `…/YourCut.app/Contents/Resources/` | exacte |
| `windows-msi` | libre (dossier d'installation), unique | insensible, `\` acceptés |
| `zip` | libre (racine d'archive), unique | insensible |

Préfixes par canal repris de la section « Vérification listing
artefacts » de `plan-copie-notices.md`. Normalisation : `./` initial,
`/` initial et multiples, lettre de lecteur Windows, entrées dossier
ignorées (un dossier ne prouve pas un fichier).

## Refus (fail-closed, tous testés)

- Canal inconnu, listing vide/dossiers seuls, entrée non-chaîne,
  traversée `..` ;
- chacun des 13 chemins manquant (testé un par un) ;
- Apache ou notice épinglée en double, `LICENSE` en double sous le
  préfixe du bundle (une copie homonyme hors bundle, ex. doc d'un
  tiers, est ignorée et ne remplace pas celle du bundle) ;
- notice `craft-libs-*` inconnue/périmée sous le préfixe (ancien +
  nouveau fichier d'une même app dans une release : interdit par le
  plan) ;
- notices éparpillées sous plusieurs préfixes, ou bundle complet au
  mauvais emplacement pour le canal ;
- casse divergente hors canaux Windows.

## Contenu, pas seulement présence

Un listing prouve la présence, pas le contenu. `observed_sha256`
optionnel reçoit les sha256 des 10 fichiers épinglés (9 craft-libs +
Apache) extraits de l'artefact réel, indexés par chemin relatif
canonique : manquant, surnuméraire, mal formé ou divergent = refus.
Les 10 hashes épinglés dans `gate.py` sont ceux des rapports ; contrôle
en lecture seule le 2026-12-21 : **10/10** concordent avec les fichiers
actuels du dépôt (`LICENSES/Apache-2.0.txt` + 9 craft-libs).
`LICENSE`/`NOTICE`/`THIRD-PARTY.md` ne sont pas épinglés (ils évoluent).

## Preuve

```bash
python3 -m unittest yourcut.catalogue.notices_bundle_gate.test_notices_bundle_gate
# Ran 23 tests in 0.066s — OK (2026-12-21)
```

23 tests : constantes (9/13/10), acceptation des 6 canaux sur listings
simulés complets, tarball `./` sans dossier racine, zip à la racine,
MSI casse libre, hashes observés conformes (10 contrôlés), `LICENSE`
homonyme ignorée ; refus : 13 manquants un par un, manquant MSI/zip,
canal inconnu, vide/dossiers, non-chaîne, doublons Apache/`LICENSE`,
notice périmée, préfixes éparpillés, mauvais emplacement, casse,
traversée, dossier ≠ fichier, hash divergent/manquant/surnuméraire/
mal formé.

## Non vérifié / hors prototype

- **Aucun embarquement prouvé** : aucun listing d'artefact réel
  (tarball, Flatpak, deb/rpm, DMG, MSI) n'a été produit ni contrôlé
  ici ; les fixtures sont simulées et étiquetées comme telles. À faire
  par canal sur artefact réel re-téléchargé (sha256 de l'artefact
  consigné, extraction + hashes des 10 épinglés) avant distribution.
- Aucun câblage : `packaging/validate.py`, les scripts de staging et la
  CI n'appellent pas cette garde ; le branchement (et le test négatif
  « retirer un fichier du stage → refus » proposé par le plan) reste au
  propriétaire packaging.
- Les emplacements réels des 13 fichiers dans chaque installeur
  (notamment DMG `Contents/Resources/` et dossier MSI) sont repris du
  plan, non mesurés sur artefact ; si un canal place le bundle
  ailleurs, la garde refusera jusqu'à mise à jour délibérée de
  `CHANNELS`.
- Suffisance juridique du bundle : non tranchée ici (coordinateur /
  juriste), réserves des rapports inchangées (forks storytold,
  `THIRD-PARTY.md` inventaire seul).
