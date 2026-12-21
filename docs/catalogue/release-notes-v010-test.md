# YourCut AI by Quantum v0.1.0-test — alpha de test, NON SIGNÉE

> **Brouillon local corrigé, non publié.** Ces notes remplacent le modèle
> brut à placeholders publié par erreur avec la pré-release. Avant toute
> republication ou tout partage, le coordinateur doit encore recopier
> l'empreinte SHA256 du MSI Windows depuis l'asset réel et le fichier
> `SHA256SUMS` correspondant : cette empreinte n'est sourcée dans aucun
> des fichiers locaux relus pour ce brouillon, elle n'est donc pas
> inventée ici. Aucun commit, aucun push et aucune modification GitHub
> n'ont été faits pour produire ce brouillon.

**Ceci est une alpha de test, pas une version stable.** Elle sert à
vérifier que les installeurs se construisent, s'installent et se lancent.
Ne montez pas un projet irremplaçable uniquement dans YourCut : gardez vos
médias originaux et une copie de vos projets ailleurs.

## Installeurs non signés — Linux, macOS et Windows

- **Linux x86_64** : tarball `yourcut-0.1.0-linux-x86_64.tar.gz`, aucune
  signature ; vérifiez l'empreinte SHA256 ci-dessous avant d'installer.
- **macOS arm64** : DMG `yourcut-0.1.0-macos-arm64-non-signe.dmg`, ni
  signature ni notarisation. Gatekeeper bloquera le premier lancement :
  Réglages Système, puis Confidentialité et sécurité, puis « Ouvrir quand
  même » sur macOS 15 ou plus récent, uniquement si l'empreinte SHA256
  ci-dessous correspond.
- **Windows x86_64** : MSI non signé, sans certificat Authenticode.
  SmartScreen affichera un avertissement : « Informations
  complémentaires », puis « Exécuter quand même », uniquement si
  l'empreinte SHA256 de l'asset téléchargé correspond à celle publiée
  avec la pré-release. Le build du MSI Windows est prouvé côté
  coordinateur ; en revanche, l'installation et le lancement sur un
  Windows réel ne sont pas prouvés dans les sources locales relues, et
  l'empreinte du MSI reste à recopier depuis l'asset réel avant
  publication de ces notes.

Ne récupérez ces fichiers que depuis la page de la pré-release du dépôt
officiel `deathminecraftyt-a11y/YourCut-ai`, et vérifiez toujours
l'empreinte SHA256 avant d'installer. Si l'empreinte ne correspond pas :
ne pas installer, re-télécharger depuis cette page, et signaler le
problème.

## Ce qui est dedans

Les trois applications **Montage**, **Effets** et **Audio** (base
FilmCraft, EffectCraft et SoundCraft modifiée, voir `NOTICE` et
`docs/MODIFICATIONS-CRAFT.md`), leurs CLI (`yourcut-montage-cli`,
`yourcut-effets-cli`, `yourcut-audio-cli`), le logo Y Nova Cut et la
documentation des licences (`LICENSE`, `NOTICE`, `LICENSES/`). Un asset
supplémentaire `yourcut-shorts-phase0.mp4` accompagne la pré-release.

Le principe de YourCut : l'humain et l'IA lisent le même projet JSON
versionné ; une IA prépare un plan d'opérations typées, l'humain voit
l'aperçu et le diff, approuve, puis seulement l'écriture a lieu,
journalisée et annulable. Dans cette alpha, le serveur MCP local sait
**lire** un projet ; les écritures par IA approuvées de bout en bout ne
sont pas encore prouvées dans l'installeur, et le branchement au MCP
Quantum unique n'est pas annoncé comme disponible dans cette
pré-release.

## Preuves disponibles

- **Linux, prouvé en VM le 2026-12-21** (Ubuntu 24.04, Xvfb 1600×1000,
  rendu logiciel llvmpipe, rapport `docs/captures-linux/RAPPORT-QA-LINUX.md`) :
  tarball téléchargé depuis la pré-release, SHA256 vérifié OK, extraction
  et installation utilisateur réussies, 6 binaires ELF x86_64 sans
  bibliothèque manquante. Les trois CLI répondent en exit 0 ; Montage a
  importé, coupé, titré, rendu et exporté un MP4 réel vérifié par
  ffprobe ; Effets a rendu une frame PNG ; Audio a converti un WAV en
  48 kHz 24-bit vérifié. Les trois GUI se sont lancées et affichées en
  thème sombre bleu royal, captures réelles à l'appui dans
  `docs/captures-linux/`.
- **macOS** : DMG arm64 non signé produit et présent dans la pré-release,
  empreinte ci-dessous. Lancement sur un Mac réel : **non vérifié** dans
  les sources locales relues.
- **Windows** : build du MSI non signé prouvé côté coordinateur.
  Installation et lancement sur un Windows réel : **non vérifiés** dans
  les sources locales relues, qui décrivaient encore le MSI en debug ou
  absent au moment de leur rédaction. Empreinte SHA256 du MSI : **non
  sourcée localement**, à recopier depuis l'asset réel avant publication.
- **Catalogue de fonctionnalités** : 150 rapports d'agents sur 150 et
  1320 fonctionnalités classées sur 1320 (`docs/catalogue/checkpoint-50agents.md`,
  `docs/catalogue/synthese-50agents.md`). Classifié ne veut pas dire
  livré : seulement 23 fonctionnalités sont déclarées disponibles et
  prouvées côté IA, 850 sont codées non prouvées, 316 restent à créer,
  79 passent par un moteur séparé et 52 dépendent de matériel, de cloud
  ou de licence.

## Limites connues de cette alpha

- Écrans, noms internes et comportements hérités de la base technique
  peuvent encore apparaître : les CLI affichent encore les versions
  internes filmcraft 0.21.1, effectcraft 0.27.1 et soundcraft 0.21.0 au
  lieu de YourCut 0.1.0, et l'interface est encore en anglais.
- **Thème clair Montage non appliqué** : bug constaté en QA Linux, la
  capture claire est pixel-identique à la sombre ; les captures d'échec
  sont conservées telles quelles, pas maquillées en réussite.
- `yourcut-effets --help` répond « unknown option » en exit 1, un titre
  par défaut peut être tronqué à 640 px de large, et la fenêtre Effets
  ne s'ouvre pas maximisée au premier lancement.
- Les moteurs externes (FFmpeg, Blender, MLT, OBS et autres) restent des
  processus séparés, optionnels selon le module, et tous ne sont pas
  prouvés de bout en bout dans YourCut.
- Interface tablette et téléphone non prouvée sur appareil réel.
- Aucune version stable, aucun installeur public recommandé pour un
  usage quotidien à ce stade.

## Non vérifié, explicitement

- Installation et lancement du MSI sur un Windows réel, et son empreinte
  SHA256 exacte.
- Lancement du DMG sur un Mac réel, Intel comme Apple Silicon.
- Clics souris et clavier dans les GUI Linux (lancement et affichage
  prouvés, interaction non exercée), audio réel, GPU réel, Wayland.
- Écritures IA approuvées de bout en bout et branchement au MCP Quantum
  unique.
- Une vraie vidéo Shorts montée de bout en bout par l'IA et vérifiée
  visuellement.
- Commit exact de build de chaque asset et run CI d'origine : non
  renseignés ici plutôt qu'inventés, à vérifier sur le tag et le run.
- Relecture juridique finale de la licence et de la marque.

## Assets et empreintes SHA256 sourcées

| Plateforme | Asset | SHA256 |
|---|---|---|
| Linux x86_64 | `yourcut-0.1.0-linux-x86_64.tar.gz` | `99f7d0c352c2ce70ca298ebb49d5fd96acda8b950b981e5b35847de4a5889217` |
| macOS arm64 | `yourcut-0.1.0-macos-arm64-non-signe.dmg` | `92fb07fd62d7cd750863d827eb84fc660c17d427c2ef00b6d86d572009ac868c` |
| Windows x86_64 | MSI non signé | non sourcée dans les fichiers locaux relus ; à recopier depuis l'asset réel et son `SHA256SUMS` avant publication |
| Asset supplémentaire | `yourcut-shorts-phase0.mp4` | `9d409f3230fc114a9607ce77ae49ee80641af63d0b2aeafac337b80e9d4f2776` |

Les trois empreintes ci-dessus viennent des notes corrigées locales
`docs/release-notes-v0.1.0-test.md`, croisées avec
`docs/captures-linux/RAPPORT-QA-LINUX.md` pour le tarball Linux et
`docs/shorts-test.md` pour le MP4.

Vérifier avant d'installer, dans le dossier de téléchargement contenant
aussi le fichier `SHA256SUMS` de la pré-release :

```sh
# Linux x86_64
sha256sum -c SHA256SUMS
```

```sh
# macOS arm64
shasum -a 256 -c SHA256SUMS
```

Sur Windows, calculer l'empreinte du fichier MSI téléchargé avec
`Get-FileHash` en PowerShell, option `-Algorithm SHA256`, et la comparer
à la ligne du MSI dans le `SHA256SUMS` publié avec la pré-release. Ne pas
exécuter le MSI si les deux empreintes diffèrent.

## Licence — source-available, mention dans le logiciel seulement

YourCut AI by Quantum est **source-available** sous licence permanente
(voir `LICENSE` et `NOTICE`), ce n'est pas une licence open source OSI :

- Utilisez-le gratuitement, y compris commercialement.
- **Monétisez vos vidéos** : elles sont à vous, sans filigrane et sans
  crédit obligatoire dans les vidéos exportées.
- Étudiez, modifiez et redistribuez le logiciel gratuitement, en source
  ou en binaire, hébergement gratuit compris.
- Toute copie redistribuée ou mise à disposition, modifiée ou non, doit
  garder, **dans le logiciel seulement**, en au moins un lieu
  raisonnablement visible (écran À propos, mentions de licence, NOTICE
  ou README), le crédit exact : « Based on YourCut AI by Quantum,
  created by Nlox », avec le lien du projet original
  https://github.com/deathminecraftyt-a11y/YourCut-ai. Aucun crédit,
  filigrane ou mention n'est exigé dans les vidéos ou contenus exportés.
- **Vendre le logiciel est interdit pour toujours**, y compris une
  version modifiée, renommée, un fork, ou tout produit ou service payant
  qui contient ou incorpore du matériel YourCut. Modifier le code ne
  donne jamais le droit de le vendre. Cette interdiction ne concerne ni
  vos vidéos, ni vos prestations de montage réalisées avec YourCut.

La base Craft d'origine (FilmCraft, EffectCraft, SoundCraft, craft-libs)
reste sous MIT ou Apache-2.0, au choix, réutilisable par d'autres sans
matériel YourCut, avec ses notices reproduites dans `LICENSES/` ; les
moteurs externes gardent chacun leur propre licence.

Based on YourCut AI by Quantum, created by Nlox.
Projet original : https://github.com/deathminecraftyt-a11y/YourCut-ai

## Sources locales de ce brouillon

`README.md`, `LICENSE`, `docs/release-notes-v0.1.0-test.md`,
`docs/release-test-notes.md`, `docs/progress.md`,
`docs/captures-linux/RAPPORT-QA-LINUX.md`, `docs/shorts-test.md`,
`docs/catalogue/checkpoint-50agents.md` et
`docs/catalogue/synthese-50agents.md`, relus le 2026-12-21. Les sources
locales plus anciennes décrivaient le MSI Windows comme absent ou en
debug ; ce brouillon signale donc le build MSI prouvé côté coordinateur
sans prétendre à une installation Windows réelle vérifiée ni à une
empreinte que les fichiers locaux ne contiennent pas.
