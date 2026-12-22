# YourCut AI by Quantum 0.1.0-test — alpha de test, NON SIGNÉE

**Ceci est une alpha de test, pas une version stable.** Elle sert à
vérifier que les installeurs se construisent et s'installent. Ne montez
pas un projet irremplaçable uniquement dans YourCut : gardez vos médias
originaux et une copie de vos projets ailleurs.

**Installeurs non signés :**

- **Linux x86_64** : tarball, aucune signature ; vérifiez l'empreinte SHA256.
- **macOS arm64** : ni signature ni notarisation → blocage Gatekeeper au premier lancement (Réglages Système → Confidentialité et sécurité → « Ouvrir quand même », macOS 15+).
- **Windows x86_64** : MSI WiX non signé, pas de certificat Authenticode → avertissement SmartScreen (« Informations complémentaires » → « Exécuter quand même », uniquement si l'empreinte SHA256 ci-dessous correspond).

Ne récupérez ces fichiers que depuis cette page du dépôt officiel
`deathminecraftyt-a11y/YourCut-ai`, et vérifiez toujours l'empreinte
SHA256 avant d'installer (voir plus bas).

**Ce qui est dedans, par plateforme (vérifié par extraction des
installeurs publiés le 2026-12-22)** :

- **Linux et macOS** : les trois applications Montage, Effets et Audio
  (base FilmCraft/EffectCraft/SoundCraft modifiée, voir `NOTICE` et
  `docs/MODIFICATIONS-CRAFT.md`), leurs CLI (`yourcut-montage-cli`,
  `yourcut-effets-cli`, `yourcut-audio-cli`) et le logo Y Nova Cut.
- **Windows (MSI)** : **Montage seul** (`yourcut-montage.exe` +
  `yourcut-montage-cli.exe`) — Effets et Audio ne sont pas dans ce MSI.
- **Licences embarquées incomplètes dans cette alpha** : Linux porte
  `LICENSE`, `NOTICE`, `THIRD-PARTY.md` et `LICENSES/` (17 fichiers)
  dans des versions antérieures au dépôt actuel (25 fichiers de
  notices ajoutés depuis sont absents) ; macOS porte `LICENSE`,
  `NOTICE` et `LICENSES/` (17 fichiers, versions antérieures, sans
  `THIRD-PARTY.md`) ; Windows ne porte que `NOTICE`. Les notices
  complètes et à jour sont dans le dépôt (`LICENSE`, `NOTICE`,
  `THIRD-PARTY.md`, `LICENSES/`) ; la prochaine pré-release embarquera
  le bundle complet, contrôlé de façon bloquante en CI avant
  publication.

**Limites connues de cette alpha (honnêtes) :**

- Écrans, noms internes et comportements hérités de la base technique
  peuvent encore apparaître ; le style Quantum n'est pas fini partout.
- Le serveur MCP local sait lire un projet ; les écritures par IA
  approuvées de bout en bout ne sont pas encore prouvées dans
  l'installeur, et le branchement au MCP Quantum unique n'est pas
  annoncé comme disponible dans cette pré-release.
- Les moteurs externes (FFmpeg, Blender, MLT, OBS…) sont des processus
  séparés, optionnels selon le module, et tous ne sont pas prouvés de
  bout en bout.
- Interface tablette/téléphone non prouvée sur appareil réel.
- Aucune capture d'écran dans ces notes : nous publierons de vraies
  captures des écrans réels, pas des maquettes.

**Preuves de ce build** :

- MSI Windows : run GitHub Actions « Release test » 50809869740 (vert,
  partie par partie), commit `1709a719e73be2a49dd67ceb7f538b074afbe290`,
  asset `yourcut-0.1.0-windows-x86_64-non-signe.msi` (77 766 656 octets)
  ajouté à cette pré-release le 2026-12-21 ; empreinte ci-dessous =
  digest GitHub de l'asset, croisée avec le `SHA256SUMS` publié.
- Commit/run d'origine des assets Linux et macOS : non renseignés dans
  ces notes (ne pas deviner : vérifier le tag et les runs).
- Preuve CI par plateforme : binaires GUI+CLI produits, CLI
  principal répond (`--version` ou `--help`). Le GUI n'est pas
  lancé en CI (pas d'écran) : le lancement réel se vérifie sur
  appareil.
- Lancement réel vérifié : **non vérifié** sur appareil réel à la publication de ces notes.

### Assets de cette pré-release

| Plateforme | Asset |
|---|---|
| Linux x86_64 | `yourcut-0.1.0-linux-x86_64.tar.gz` |
| macOS arm64 | `yourcut-0.1.0-macos-arm64-non-signe.dmg` |
| Windows x86_64 | `yourcut-0.1.0-windows-x86_64-non-signe.msi` |
| Asset supplémentaire | `yourcut-shorts-phase0.mp4` |

### Empreintes SHA256

```text
99f7d0c352c2ce70ca298ebb49d5fd96acda8b950b981e5b35847de4a5889217  yourcut-0.1.0-linux-x86_64.tar.gz
92fb07fd62d7cd750863d827eb84fc660c17d427c2ef00b6d86d572009ac868c  yourcut-0.1.0-macos-arm64-non-signe.dmg
be6c185e02e17123b50148263d3bdbd9a154105942734a116ffb536211b8170e  yourcut-0.1.0-windows-x86_64-non-signe.msi
9d409f3230fc114a9607ce77ae49ee80641af63d0b2aeafac337b80e9d4f2776  yourcut-shorts-phase0.mp4
```

Vérifier avant d'installer :

```sh
# Linux x86_64
sha256sum -c SHA256SUMS
```

```sh
# macOS arm64
shasum -a 256 -c SHA256SUMS
```

```powershell
# Windows x86_64 (comparer avec la ligne du SHA256SUMS fourni)
Get-FileHash .\yourcut-0.1.0-windows-x86_64-non-signe.msi -Algorithm SHA256
```

Si l'empreinte ne correspond pas : ne pas installer, re-télécharger
depuis cette page, et signaler le problème.
