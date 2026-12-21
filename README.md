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
- Il n'y a **aucune capture d'écran dans ce README pour l'instant** :
  nous publierons de vraies captures des écrans réels, pas des maquettes
  présentées comme le produit.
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
  définitions Linux/macOS/Windows et tarball Linux depuis les artefacts CI.

**En cours / pas encore prouvé :**

- Écritures IA approuvées de bout en bout et branchement au MCP Quantum
  unique (un seul compte, une seule page d'auth pour tout Quantum).
- Interface tablette/téléphone prouvée sur appareil réel.
- Installeurs Linux/Windows/macOS (non signés au début) avec sommes SHA256.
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

**Captures d'écran : à venir.** Elles montreront les vrais écrans
Montage, Effets et Audio côte à côte — même langage visuel partout,
états vides, erreurs et hors-ligne compris — dès qu'ils seront stables
sur un vrai appareil. Aucune image de maquette ne sera présentée comme
une capture du produit.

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
- **Étudiez, modifiez et redistribuez** le logiciel gratuitement.
- Toute version modifiée et redistribuée doit garder, **dans le logiciel**
  (README, NOTICE, mentions de licence, écran À propos), le crédit :
  **« Based on YourCut AI by Quantum, created by Nlox »**.
- **Vendre le logiciel est interdit pour toujours** — y compris une
  version modifiée, renommée, un fork, ou tout produit/service payant qui
  utilise ce code en tout ou partie. Modifier le code ne donne jamais le
  droit de le vendre. Cette interdiction ne concerne ni vos vidéos, ni
  vos prestations de montage réalisées avec YourCut.

La base Craft (FilmCraft, EffectCraft, SoundCraft) reste sous MIT ou
Apache-2.0, au choix, avec ses notices reproduites dans
[`LICENSES/`](LICENSES/) ; les modifications sont listées dans
[`docs/MODIFICATIONS-CRAFT.md`](docs/MODIFICATIONS-CRAFT.md). Les moteurs
externes appelés en processus séparés (FFmpeg, MLT, Blender, Natron,
Ardour, OBS, Whisper…) gardent chacun leur propre licence.

## Attribution

Based on **YourCut AI by Quantum, created by Nlox**.
Projet original : https://github.com/deathminecraftyt-a11y/YourCut-ai
