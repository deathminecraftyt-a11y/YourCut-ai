# Installer YourCut sur Linux — alpha de test honnête

> **Alpha, pas une version stable.** La seule installation Linux prouvée
> à ce jour est le tarball de la pré-release de test **v0.1.0-test**
> (x86_64, non signé), testé le 2026-12-21 sur Ubuntu 24.04.5 LTS
> x86_64 en VM (Xvfb 1600×1000, rendu logiciel llvmpipe, pas de carte
> son). Détail et captures : [`captures-linux/RAPPORT-QA-LINUX.md`](captures-linux/RAPPORT-QA-LINUX.md).
> Ne montez pas un projet irremplaçable uniquement dans YourCut :
> gardez vos médias originaux et une copie de vos projets ailleurs.

Il n'y a **pas encore** de paquet .deb/.rpm/Flatpak/AppImage public
recommandé, ni de dépôt de paquets, ni de mise à jour automatique
prouvée. Les définitions existent dans `packaging/` ; elles ne sont
pas annoncées comme installables tant qu'elles n'ont pas été prouvées
sur une vraie machine.

## 1. Télécharger

Depuis la page des releases du dépôt officiel
`deathminecraftyt-a11y/YourCut-ai`, pré-release **v0.1.0-test**,
téléchargez :

- `yourcut-0.1.0-linux-x86_64.tar.gz`
- `SHA256SUMS`

Ne récupérez ces fichiers nulle part ailleurs. Note honnête : les
notes de cette pré-release sont encore au modèle (`<version>`,
`<sha>`) — c'est un défaut connu, à corriger avant tout partage
grand public ; les empreintes du fichier `SHA256SUMS` font foi.

## 2. Vérifier l'empreinte SHA256 (obligatoire, non signé)

Le tarball n'est pas signé : l'empreinte est votre seule vérification
d'intégrité.

```sh
sha256sum -c SHA256SUMS
```

Seule la ligne du tarball Linux vous concerne si vous n'avez pas
téléchargé les assets macOS/Shorts (les autres lignes signaleront
des fichiers absents, c'est normal). Empreinte constatée lors de la
QA du 2026-12-21 :

```text
99f7d0c352c2ce70ca298ebb49d5fd96acda8b950b981e5b35847de4a5889217  yourcut-0.1.0-linux-x86_64.tar.gz
```

Si l'empreinte ne correspond pas : n'installez pas, re-téléchargez
depuis la release officielle, et signalez le problème.

## 3. Extraire et installer (utilisateur, sans sudo)

Archive constatée en QA : 697 Mo extraits, 6 binaires ELF x86_64
(3 GUI + 3 CLI), aucune bibliothèque manquante (`ldd`) sur Ubuntu
24.04. Prévoyez l'espace disque en conséquence.

```sh
tar -xzf yourcut-0.1.0-linux-x86_64.tar.gz
cd yourcut-0.1.0-linux-x86_64
sha256sum -c SHA256SUMS   # intégrité interne, chaque fichier de l'archive
mkdir -p ~/.local/bin ~/.local/share
cp bin/yourcut-* ~/.local/bin/
cp -R share/applications share/icons share/mime share/metainfo ~/.local/share/
update-mime-database ~/.local/share/mime 2>/dev/null || true
update-desktop-database ~/.local/share/applications 2>/dev/null || true
gtk-update-icon-cache -q ~/.local/share/icons/hicolor 2>/dev/null || true
```

**Piège constaté en QA :** `~/.local/bin` n'était pas dans le `PATH`
de la machine de test. Vérifiez le vôtre, sinon lancez avec le chemin
complet (`~/.local/bin/yourcut-montage`) ou ajoutez le dossier à
votre `PATH` dans votre shell.

## 4. Lancer

| Commande | Rôle |
|---|---|
| `yourcut-montage` | GUI Montage (timeline, coupes, titres) |
| `yourcut-effets` | GUI Effets (motion design) |
| `yourcut-audio` | GUI Audio (mixage) |
| `yourcut-montage-cli` / `yourcut-effets-cli` / `yourcut-audio-cli` | CLI headless |

Vérification rapide prouvée en QA (exit 0) :

```sh
yourcut-montage-cli --version   # affiche encore « filmcraft-cli 0.21.1 »
yourcut-effets-cli --version    # affiche encore « effectcraft-cli 0.27.1 »
yourcut-audio-cli --version     # affiche encore « soundcraft-cli 0.21.0 (linux x86_64) »
```

Oui, les noms et versions internes hérités de la base Craft
apparaissent encore : c'est un écart connu de l'alpha, pas une
erreur d'installation. Même chose dans les GUI (démo « EFFECTCRAFT »,
« FilmCraft – Demo Project »).

## Ce qui est prouvé (QA Linux 2026-12-21)

- Installation ci-dessus, de bout en bout, depuis la release publique.
- CLI Montage : probe, nouveau projet, import, séquence, coupe
  `timeline.razor`, titre, rendu 1 s, export H.264 4 s vérifié par
  ffprobe (h264+aac 640×360).
- CLI Effets : `info` (770 commandes, 308 effets), rendu d'une frame.
- CLI Audio : `info`, conversion WAV 48 kHz normalisée vérifiée.
- Lancement et affichage des 3 GUI (captures réelles dans
  [`captures-linux/`](captures-linux/), thème sombre bleu royal).

## Bugs et limites connus sur Linux

1. **Thème clair Montage non appliqué** : la préférence `light`
   n'est pas persistée/appliquée, capture pixel-identique au sombre
   (captures 02 et 03, renommées `ECHEC`). Le sombre est le seul
   thème prouvé.
2. **Interface en anglais** partout, malgré le public français.
3. `yourcut-effets --help` / `-h` : `unknown option`, exit 1
   (Montage et Audio répondent).
4. Titre par défaut tronqué au bord droit sur une séquence de
   640 px de large.
5. Fenêtre Effets non maximisée au premier lancement ; warnings de
   définitions dupliquées au démarrage ; vérification de mise à jour
   en échec quand la limite GitHub est atteinte.
6. Nom de projet parfois raccourci après `--save-as`.

## Non vérifié — ne le supposez pas acquis

- Clics souris/clavier dans les GUI (lancement + affichage prouvés,
  interactions non exercées faute d'outil d'automatisation).
- Lecture audio réelle (machine de QA sans carte son), GPU réel
  (llvmpipe logiciel), Wayland, écran téléphone/tablette.
- Lancement via le lanceur graphique (.desktop installé, non cliqué).
- Thème clair Effets/Audio, export vidéo Effets complet, projets
  réels longs, MCP dans l'installeur.
- Autres distributions/versions qu'Ubuntu 24.04 x86_64, et ARM64 :
  aucun binaire Linux ARM64 n'est annoncé.

## Désinstaller

```sh
rm ~/.local/bin/yourcut-*
rm ~/.local/share/applications/io.github.deathminecraftyt_a11y.YourCut.desktop
```

Vos projets et médias ne sont pas touchés par la désinstallation.
Les licences et notices sont dans `share/doc/yourcut/` de l'archive
(`LICENSE`, `NOTICE`, `LICENSES/`) : YourCut est source-available,
gratuit pour toujours, vente du logiciel interdite pour toujours
(voir `LICENSE` à la racine du dépôt).
