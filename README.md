<p align="center">
  <img src="assets/logo/yourcut-logo-256.png" alt="Logo YourCut AI by Quantum — Y Nova Cut, blanc sur noir" width="160">
</p>

<h1 align="center">YourCut AI by Quantum</h1>

<p align="center">
  <strong>Le studio de montage pensé d'abord pour les IA, utilisable par les humains.</strong><br>
  Montage, effets et audio dans un même écosystème Quantum — gratuit,
  sans filigrane sur vos vidéos, et pilotable par un agent IA avec votre approbation.
</p>

<p align="center">
  Créé par <strong>Nlox</strong> · Projet Quantum · Alpha publique en construction
</p>

---

## État du projet — alpha honnête

> **YourCut est en alpha.** Il n'y a pas encore de version stable, ni
> d'installeur public recommandé pour un usage quotidien. Le code est
> public pour être lu, testé et amélioré, pas pour promettre un produit fini.

Ce que cela veut dire concrètement :

- **Ne montez pas un projet irremplaçable uniquement dans YourCut.**
  Gardez vos médias originaux et une copie de vos projets ailleurs.
- Les trois applications (Montage, Effets, Audio) sont en cours
  d'adaptation au style Quantum ; des écrans, noms internes et
  comportements hérités de la base technique peuvent encore apparaître.
- Le serveur MCP local sait **lire** un projet ; les **écritures par IA
  ne sont pas encore branchées** : elles sont refusées proprement plutôt
  que simulées. Le branchement au MCP Quantum unique est prévu, pas annoncé
  comme disponible.
- Les captures ci-dessous sont de **vraies captures Linux** de la
  pré-release de test v0.1.0-test (QA du 2026-12-21, Ubuntu 24.04 en
  VM Xvfb, rendu logiciel) — pas des maquettes. Le **thème clair
  Montage n'y est pas appliqué** (bug constaté, captures d'échec
  conservées telles quelles) et l'interface est encore en anglais.
- Les moteurs externes (FFmpeg, Blender, MLT, OBS…) restent des processus
  séparés, optionnels selon le module, et tous ne sont pas encore prouvés
  de bout en bout dans YourCut.

Chaque étape n'est déclarée terminée qu'avec une preuve : tests verts,
rendu vérifié (ffprobe, images extraites, niveaux audio) et limites dites.

## Ce qu'est YourCut

YourCut AI by Quantum est un studio de montage en trois modules, fondé
sur les applications permissives **FilmCraft, EffectCraft et SoundCraft**
(ArtCraft, MIT ou Apache-2.0), forkées, modifiées et intégrées au style
Quantum (bleu royal, blanc/noir, logo Y Nova Cut). Par-dessus, YourCut
ajoute son propre noyau IA :

| Module | Rôle | Base |
|---|---|---|
| **Montage** (`yourcut-montage`) | Timeline multipiste, coupes, transitions, titres, sous-titres, étalonnage | FilmCraft modifié |
| **Effets** (`yourcut-effets`) | Motion design, compositing, templates animés | EffectCraft modifié |
| **Audio** (`yourcut-audio`) | Mixage, ducking automatique, loudness de livraison | SoundCraft modifié |
| **Noyau IA** (`yourcut/`) | Projet JSON versionné, journal, annulation, QA de rendu, outils sémantiques `yourcut.*` | Code YourCut (Python) |

Le principe : **l'humain et l'IA lisent le même projet**. Une IA ne clique
pas à l'écran et ne lance pas de commandes libres : elle prépare un plan
d'opérations typées, vous voyez l'aperçu et le diff, vous approuvez, puis
seulement l'écriture a lieu — journalisée et annulable.

```text
Interface humaine Quantum          Agent IA
        │                              │
        └──────────┬───────────────────┘
            Projet YourCut JSON versionné
            journal · snapshots · undo/redo
                       │
        Montage · Effets · Audio (base Craft modifiée)
                       │
        Moteurs séparés, chacun sous sa licence :
        FFmpeg · MLT · Blender · OBS · Whisper · voix…
```

## Ce qui existe déjà, ce qui arrive

**Présent dans le code, avec tests :**

- Noyau projet : bundle `*.yourcut`, schéma JSON versionné, migrations,
  journal durable, snapshots, opérations atomiques, undo/redo, confinement
  des dossiers et registre de médias par identifiant.
- Outils sémantiques `yourcut.*` en lecture, catalogue de commandes en
  liste fermée (allowlist), préparation de plans avec hash d'approbation
  et idempotence.
- Serveur MCP **local** (stdio, aucun port réseau) en lecture seule par
  défaut, filtré par scopes `quantum:yourcut:read|write`.
- QA de rendu automatique, presets d'export sociaux, interchange
  OTIO/EDL/FCP XML avec pertes rapportées, templates motion Quantum.
- Moteurs séparés en préparation : détection de plans, silences, voix
  (consentement bloquant pour le clonage), Blender, MLT, OBS.
- Identité et packaging : logo Y Nova Cut, noms visibles `yourcut-*`,
  définitions Linux/macOS/Windows. **Tarball Linux x86_64 de la
  pré-release de test v0.1.0-test prouvé installé et lancé** sur
  Ubuntu 24.04 (voir [`docs/installation-linux.md`](docs/installation-linux.md)
  et le rapport [`docs/captures-linux/RAPPORT-QA-LINUX.md`](docs/captures-linux/RAPPORT-QA-LINUX.md)) ;
  non signé, empreinte SHA256 à vérifier.

**En cours / pas encore prouvé :**

- Écritures IA approuvées de bout en bout et branchement au MCP Quantum
  unique (un seul compte, une seule page d'auth pour tout Quantum).
- Interface tablette/téléphone prouvée sur appareil réel.
- Installeurs Windows/macOS recommandés et paquets Linux
  (.deb/.rpm/Flatpak) : définitions présentes, **pas encore prouvés
  comme installation publique** ; seul le tarball Linux de test
  ci-dessus l'est. Tous non signés au début, sommes SHA256.
- Une vraie vidéo Shorts montée de bout en bout par l'IA, vérifiée
  visuellement, comme preuve du MVP.

## Logo et captures

Le logo officiel est **Y Nova Cut** : un Y étoilé blanc sur fond noir,
décliné en blanc, noir et bleu royal, en PNG (16 à 1024 px), SVG et
favicon dans [`assets/logo/`](assets/logo/).

<p align="center">
  <img src="assets/logo/yourcut-logo-128.png" alt="YourCut — Y Nova Cut blanc sur noir" width="96">
  <img src="assets/logo/yourcut-logo-bleu-royal.svg" alt="YourCut — Y Nova Cut bleu royal" width="96">
  <img src="assets/logo/yourcut-logo-noir.svg" alt="YourCut — Y Nova Cut noir" width="96">
</p>

**Captures réelles (Linux, v0.1.0-test, 2026-12-21)** — VM Ubuntu
24.04, Xvfb 1600×1000, rendu logiciel llvmpipe, thème sombre bleu
royal. Lancement et affichage prouvés ; clics non exercés, audio réel
et GPU réel non vérifiés. Aucune maquette n'est présentée comme une
capture du produit.

![Montage : projet QA ouvert, titre sur V2, V1 et A1 coupés](docs/captures-linux/01-montage-projet-qa.png)

![Effets : écran d'accueil « Welcome to YourCut Effets »](docs/captures-linux/04-effets.png)

![Audio : démo « Midnight Groove », 9 pistes](docs/captures-linux/05-audio-demo.png)

Le thème clair Montage est en échec constaté (capture
pixel-identique au sombre) : les captures `02` et `03` du dossier
[`docs/captures-linux/`](docs/captures-linux/) sont conservées
renommées `ECHEC`, pas maquillées en réussite. Captures clair/sombre
multi-écrans sur appareil réel : toujours à venir.

## Essayer sur Linux (alpha de test)

Tarball x86_64 non signé de la pré-release v0.1.0-test, installation
utilisateur sans sudo, empreinte SHA256 à vérifier avant tout :
guide honnête, bugs connus et limites dans
[`docs/installation-linux.md`](docs/installation-linux.md).
Windows/macOS : pas encore d'installeur public recommandé.

## Tester depuis les sources

Prérequis : Git, Python 3.12+ pour le noyau IA ; Rust pour compiler les
applications. Aucun compte et aucune clé API ne sont nécessaires pour
les tests ci-dessous.

```sh
git clone https://github.com/deathminecraftyt-a11y/YourCut-ai.git
cd YourCut-ai
```

### 1. Noyau IA (rapide, sans compilation)

```sh
python3 -m unittest discover -s yourcut/core/tests
python3 packaging/validate.py
```

La première commande lance la suite du noyau (projet, journal, snapshots,
opérations, sécurité) ; la seconde vérifie la cohérence de l'identité et
du packaging. Les deux doivent se terminer sans erreur.

### 2. Serveur MCP local en lecture seule

```sh
mkdir -p /tmp/yourcut-projets
python3 -m yourcut.mcp.server --root /tmp/yourcut-projets
```

Le serveur parle MCP sur l'entrée/sortie standard, sans ouvrir de port
réseau. Sans option, il est en lecture seule (`quantum:yourcut:read`) ;
les écritures sont refusées tant que le moteur d'écriture approuvé n'est
pas branché — c'est le comportement voulu en alpha.

### 3. Compiler une application (long)

```sh
cd craft/filmcraft
cargo build --release --locked -p filmcraft -p filmcraft-cli
```

Même principe dans `craft/effectcraft` (`effectcraft`) et
`craft/soundcraft` (`soundcraft`) : les noms de crates internes sont
encore ceux de la base Craft, les binaires visibles `yourcut-montage`,
`yourcut-effets` et `yourcut-audio` sont produits par l'étape de
packaging (voir [`packaging/README.md`](packaging/README.md)).
La compilation complète prend du temps et de l'espace disque ; les
artefacts CI Linux sont la voie la plus simple pour un premier essai.

## Roadmap

1. **Base Craft intégrée** — identité Quantum, style bleu royal,
   packaging, licences et notices complètes. *(en cours de finition)*
2. **Noyau IA** — projet JSON, journal, snapshots, opérations approuvées,
   QA automatique. *(code et tests présents, écritures à brancher)*
3. **MVP prouvé** — import, coupes, transitions, titres, sous-titres,
   voix, ducking, export 9:16 ; preuve : une vraie Shorts montée par
   l'IA et vérifiée visuellement.
4. **MCP Quantum unique** — outils `yourcut.*` dans le MCP Quantum,
   scopes, guide IA, approbation du plan exact avant chaque écriture.
5. **Audio et couleurs avancés** — mixage, loudness, LUT, scopes.
6. **Effets et motion** — templates Quantum, Blender/Natron en moteurs
   séparés, détourage.
7. **Tablette et téléphone** — interface humaine prouvée sur appareil réel.
8. **Distribution** — installeurs non signés + SHA256, puis release
   publique seulement quand les preuves ci-dessus sont réunies ;
   relecture licence et marque avant tout store.

Le détail du plan et des décisions est dans
[`docs/OBJECTIFS.md`](docs/OBJECTIFS.md).

## Licence — gratuit pour toujours, vente interdite pour toujours

YourCut AI by Quantum est **source-available** sous licence permanente
(voir [`LICENSE`](LICENSE) et [`NOTICE`](NOTICE)) :

- **Utilisez-le gratuitement**, y compris commercialement.
- **Monétisez vos vidéos** : elles sont à vous, sans filigrane et sans
  crédit obligatoire dans les vidéos exportées.
- **Étudiez, modifiez et redistribuez** le logiciel gratuitement, en
  source ou en binaire, hébergement gratuit compris.
- Toute copie redistribuée ou mise à disposition, modifiée ou non, doit
  garder, **dans le logiciel**, en au moins un lieu raisonnablement
  visible (écran À propos, mentions de licence, NOTICE ou README), le
  crédit exact : « Based on YourCut AI by Quantum, created by Nlox ».
  Aucun crédit n'est exigé dans les vidéos exportées.
- **Vendre le logiciel est interdit pour toujours** — y compris une
  version modifiée, renommée, un fork, ou tout produit/service payant qui
  contient ou incorpore du matériel YourCut (code, documentation,
  templates, assets originaux) en tout ou partie. Modifier le code ne
  donne jamais le droit de le vendre. Cette interdiction ne concerne ni
  vos vidéos, ni vos prestations de montage réalisées avec YourCut.

La base Craft d'origine (FilmCraft, EffectCraft, SoundCraft, craft-libs)
reste sous MIT ou Apache-2.0, au choix, réutilisable et même vendable par
d'autres sans matériel YourCut, avec ses notices reproduites dans
[`LICENSES/`](LICENSES/) (notices craft-libs des trois révisions
épinglées incluses, voir [`LICENSES/README.md`](LICENSES/README.md)) ; les
modifications sont listées dans
[`docs/MODIFICATIONS-CRAFT.md`](docs/MODIFICATIONS-CRAFT.md). Les moteurs
externes (FFmpeg, MLT, Blender, Natron, Ardour, OBS, modèles de
reconnaissance vocale…) gardent chacun leur propre licence, qu'ils
soient appelés en processus séparés, distribués à côté ou téléchargés
au premier lancement.

## Attribution

Based on YourCut AI by Quantum, created by Nlox.
Projet original : https://github.com/deathminecraftyt-a11y/YourCut-ai
