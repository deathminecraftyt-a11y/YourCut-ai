# Garde release notes — prototype (2026-12-21)

Prototype de garde de publication des notes de release YourCut, en
logique pure : `yourcut/catalogue/release_notes_gate/`. Aucune
publication, aucun commit, aucun push pour le produire. Il complète
`scripts/release-notes.py` (lu en lecture seule) : le générateur
produit des notes propres et son `--check` refuse les placeholders,
mais il ne contrôle ni l'empreinte par asset annoncé, ni le triplet
nom/hash/run du MSI Windows, ni les surpromesses de licence. C'est
exactement le trou laissé par le brouillon
`docs/catalogue/release-notes-v010-test.md`, qui annonce un MSI sans
nom exact, sans empreinte sourcée et sans run (preuve absente
localement : `docs/catalogue/preuve-msi-windows.md`).

## Usage

Depuis la racine du dépôt, avant toute publication de notes :

```sh
python3 -m yourcut.catalogue.release_notes_gate <notes.md>
python3 -m yourcut.catalogue.release_notes_gate <notes.md> --json
python3 -m unittest yourcut.catalogue.release_notes_gate.test_release_notes_gate -v
```

Sortie CLI : `0` si la publication n'est pas refusée, `2` si elle
l'est (rapport motivé, code + ligne + extrait), `1` si le fichier
est illisible. En Python : `evaluate_release_notes(texte)` renvoie un
`GateResult` (`ok`, `errors`, `warnings`) sans aucune E/S.

## Règles bloquantes

| Code | Refus si… |
|---|---|
| `PLACEHOLDER` | placeholder de modèle (chevrons, doubles accolades, variable shell ou Windows), TODO/TBD/FIXME/XXX, ou champ « à recopier / à compléter / à renseigner », empreinte « à venir » |
| `SHA_MANQUANT` | un asset annoncé (`.tar.gz`, `.dmg`, `.msi`, `.mp4`, `.zip`, `.exe`, `.AppImage`, `.deb`, `.rpm`, `.pkg`) n'a pas d'empreinte SHA256 complète (64 hex) sur sa ligne de tableau ou sa ligne `SHA256SUMS`. Un asset dit explicitement absent n'est pas annoncé |
| `MSI_NOM_MANQUANT` | MSI / installeur Windows annoncé présent sans nom exact d'asset `.msi` versionné |
| `MSI_SHA_MANQUANT` | MSI annoncé sans empreinte SHA256 complète associée |
| `MSI_RUN_MANQUANT` | MSI annoncé sans run d'origine (URL GitHub Actions `actions/runs/…` ou « run » suivi de l'identifiant) |
| `ALPHA_ABSENT` | le statut alpha n'est pas dit |
| `NON_SIGNE_ABSENT` | le caractère non signé n'est pas dit |
| `STABLE_SURPROMIS` | la version est présentée comme stable sans négation |
| `LICENCE_SURPROMESSE` | affirmation au-delà de la licence source-available permanente : YourCut « open source » / « logiciel libre », vente ou revente du logiciel autorisée, domaine public / « sans restriction », redistribution payante autorisée |
| `LICENCE_MENTION_ERRONEE` | crédit/filigrane présenté comme obligatoire dans les vidéos, ou monétisation des vidéos présentée comme interdite (l'inverse de la licence : mention dans le logiciel seulement, vidéos monétisables) |

Non bloquant (avertissements) : licence absente des notes, ou
licence mentionnée sans « source-available ». L'honnêteté « non
vérifié » (lancement réel, appareil, SmartScreen constaté) n'est
jamais refusée : seule l'absence d'une preuve exigible bloque.

Formulations qui passent, par conception : négations de licence
(« ce n'est pas une licence open source OSI », « vendre le logiciel
est interdit pour toujours », « aucun crédit obligatoire dans les
vidéos »), licences d'origine de la base Craft et des moteurs
externes (MIT, Apache-2.0), plateforme explicitement absente de la
pré-release, autoliens Markdown.

## Fixtures

`yourcut/catalogue/release_notes_gate/fixtures/` — empreintes et run
**synthétiques** (lettres répétées, run fictif), à ne jamais publier
telles quelles :

- `valide.md` : passe (3 assets hashés, MSI nommé/hashé avec run,
  alpha non signée, licence exacte).
- `msi-absent-ok.md` : passe (Windows explicitement absent).
- `placeholder.md`, `sha-manquant.md`, `msi-sans-nom-hash-run.md`,
  `alpha-non-signe-absent.md`, `licence-surpromesse.md` : refusées,
  chacune pour sa règle.
- 12 tests de mutation isolent chaque règle sur la fixture valide
  (retrait du hash/nom/run MSI, hash en bloc `SHA256SUMS`, négations
  licence, base Craft MIT, surpromesse coupée par un retour à la
  ligne, autolien, licence absente en avertissement).

## Preuves d'exécution (2026-12-21)

- Tests : `Ran 19 tests … OK` (7 fixtures + 12 mutations).
- CLI sur les 7 fixtures : `valide.md` et `msi-absent-ok.md` en
  sortie 0 ; les 5 autres en sortie 2 avec le code attendu.
- Notes générées par `scripts/release-notes.py` (Linux + macOS,
  empreintes fictives, Windows absent) : garde en sortie 0, un
  avertissement `SOURCE_AVAILABLE_ABSENT` (le générateur ne met pas
  de section licence) — les deux outils sont compatibles.
- **Brouillon réel `docs/catalogue/release-notes-v010-test.md` :
  REFUS, sortie 2, 6 erreurs bloquantes** — 3 `PLACEHOLDER`
  (« à recopier », lignes 33, 79, 128) et `MSI_NOM_MANQUANT` +
  `MSI_SHA_MANQUANT` + `MSI_RUN_MANQUANT` (annonce ligne 17,
  « Installeurs non signés — Linux, macOS et Windows »). Aucun
  `SHA_MANQUANT` pour Linux/macOS/MP4 (empreintes présentes), aucune
  surpromesse de licence détectée : le refus vise exactement la
  preuve MSI manquante, pas le reste du brouillon.

## Limites et non vérifié, explicitement

- La garde contrôle la **forme et la présence**, pas l'authenticité :
  une empreinte ou un run faux mais bien formés passeraient. La
  source reste l'asset réel et son `SHA256SUMS`, recopiés par le
  coordinateur ; la garde ne télécharge rien et ne vérifie aucun
  asset GitHub.
- Le run exigé est « un run consigné dans les notes » ; la garde ne
  prouve pas qu'il a produit le MSI annoncé.
- L'empreinte d'un asset doit être sur la même ligne que son nom
  (tableau ou `SHA256SUMS`) : un hash relégué dans un paragraphe
  séparé sans nom d'asset déclenche `SHA_MANQUANT`, à dessein
  (association non ambiguë).
- Détection MSI et licence par formulations françaises connues :
  une surpromesse rédigée autrement peut échapper, une formulation
  inhabituelle peut être refusée à tort. Prototype à durcir sur les
  vraies notes au fil des releases, pas un juge juridique.
- Non vérifié : intégration au flux de publication réel (aucune
  publication faite), comportement sur les notes historiques autres
  que le brouillon v0.1.0-test, lancement Windows/macOS réel
  (inchangé, toujours non prouvé localement).

## Prochaine action concrète

Le coordinateur dépose la preuve MSI (nom exact, empreinte, run
d'origine depuis l'asset réel), met à jour le brouillon, puis relance
la garde : publication seulement si elle passe en sortie 0. Tant que
la preuve n'est pas déposée, le verdict reste REFUS et l'annonce
Windows doit rester « build rapporté prouvé côté coordinateur,
empreinte et asset non sourcés localement ».
