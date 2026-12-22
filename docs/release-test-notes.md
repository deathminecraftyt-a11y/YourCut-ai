# YourCut AI by Quantum — notes de pré-release de TEST (alpha)

> **Statut : modèle, à ne JAMAIS publier tel quel.** La pré-release
> `v0.1.0-test` (publiée le 2026-12-21) a reçu ce modèle brut,
> placeholders `<…>` compris : c'est le défaut que ce fichier et le
> générateur ci-dessous corrigent. Générer les notes réelles avec
> `scripts/release-notes.py` (empreintes SHA256 réelles par plateforme,
> plateforme sans empreinte dite absente, refus si un placeholder
> subsiste), puis valider avec `scripts/release-notes.py --check <fichier>`
> avant toute publication. Ne cocher que ce qui a été réellement
> vérifié (skill evidence-based-completion).
> Notes corrigées de la v0.1.0-test : `docs/release-notes-v0.1.0-test.md`
> (Linux + macOS + Windows MSI + Shorts, lancement réel non vérifié).

Le workflow `.github/workflows/release-test.yml` est **manuel uniquement**
(`workflow_dispatch`, version `X.Y.Z` numérique) et ne publie **aucune**
release : il produit des artefacts Actions éphémères (14 jours). Publier
ou corriger une pré-release GitHub reste une étape séparée, manuelle,
après vérification.

---

## Texte prêt à coller dans la pré-release

### YourCut AI by Quantum `<version>` — alpha de test, NON SIGNÉE

**Ceci est une alpha de test, pas une version stable.** Elle sert à
vérifier que les installeurs se construisent et s'installent. Ne montez
pas un projet irremplaçable uniquement dans YourCut : gardez vos médias
originaux et une copie de vos projets ailleurs.

**Installeurs non signés sur les trois plateformes :**

- **Windows** : pas de certificat Authenticode → avertissement
  SmartScreen (« Informations complémentaires » → « Exécuter quand même »,
  uniquement si l'empreinte SHA256 ci-dessous correspond).
- **macOS** : ni signature ni notarisation → blocage Gatekeeper au premier
  lancement (Réglages Système → Confidentialité et sécurité → « Ouvrir quand même » (macOS 15+)).
- **Linux** : tarball, aucune signature ; vérifiez l'empreinte SHA256.

Ne récupérez ces fichiers que depuis cette page du dépôt officiel
`deathminecraftyt-a11y/YourCut-ai`, et vérifiez toujours l'empreinte
SHA256 avant d'installer (voir plus bas).

**Ce qui est dedans** : les trois applications Montage, Effets et Audio
(base FilmCraft/EffectCraft/SoundCraft modifiée, voir `NOTICE` et
`docs/MODIFICATIONS-CRAFT.md`), leurs CLI (`yourcut-montage-cli`,
`yourcut-effets-cli`, `yourcut-audio-cli`), le logo Y Nova Cut et la
documentation des licences (`LICENSE`, `NOTICE`, `LICENSES/`).

**Limites connues de cette alpha (honnêtes) :**

- Écrans, noms internes et comportements hérités de la base technique
  peuvent encore apparaître ; le style Quantum n'est pas fini partout.
- Le serveur MCP local sait lire un projet ; les écritures par IA
  approuvées de bout en bout ne sont pas encore prouvées dans
  l'installeur, et le branchement au MCP Quantum unique n'est pas annoncé
  comme disponible dans cette pré-release.
- Les moteurs externes (FFmpeg, Blender, MLT, OBS…) sont des processus
  séparés, optionnels selon le module, et tous ne sont pas prouvés de
  bout en bout.
- Interface tablette/téléphone non prouvée sur appareil réel.
- Aucune capture d'écran dans ces notes : nous publierons de vraies
  captures des écrans réels, pas des maquettes.

**Preuves de ce build** (à remplir depuis le run réel, rien d'autre) :

- Commit construit : `<sha complet>`
- Run GitHub Actions « Release test » : `<URL du run>` (déclenché
  manuellement, version `<version>`)
- Preuve CI par plateforme : binaires GUI+CLI produits, CLI principal
  répond (`--version` ou `--help`). Le GUI n'est pas lancé en CI (pas
  d'écran) : le lancement réel se vérifie sur appareil.
- Lancement réel vérifié : `<plateforme + appareil + date, ou « non vérifié »>`

### Assets attendus

| Plateforme | Asset | Fichiers d'empreinte |
|---|---|---|
| Linux x86_64 | `yourcut-<version>-linux-x86_64.tar.gz` | `SHA256SUMS` (à côté) ; le tarball contient aussi un `SHA256SUMS` interne couvrant chaque fichier de l'archive |
| Windows x86_64 | `yourcut-<version>-windows-x86_64-non-signe.msi` | `SHA256SUMS` + `NON-SIGNE.txt` |
| macOS arm64 | `yourcut-<version>-macos-arm64-non-signe.dmg` | `SHA256SUMS` + `NON-SIGNE.txt` |

Chaque artefact Actions s'appelle
`yourcut-<version>-<plateforme>-<arch>-non-signe` et contient le dossier
`dist/` complet (installeur + `SHA256SUMS` + `NON-SIGNE.txt`).
Si une plateforme échoue, publier seulement les plateformes réussies et
le dire ici — ne jamais annoncer un asset absent.

### Empreintes SHA256

Coller ici le contenu exact des trois `SHA256SUMS` du run :

```text
<linux :   empreinte  yourcut-<version>-linux-x86_64.tar.gz>
<windows : empreinte  yourcut-<version>-windows-x86_64-non-signe.msi>
<macos :   empreinte  yourcut-<version>-macos-arm64-non-signe.dmg>
```

Vérifier avant d'installer :

```sh
# Linux
sha256sum -c SHA256SUMS
# macOS
shasum -a 256 -c SHA256SUMS
```

```powershell
# Windows (comparer avec la ligne du SHA256SUMS fourni)
Get-FileHash .\yourcut-<version>-windows-x86_64-non-signe.msi -Algorithm SHA256
```

Si l'empreinte ne correspond pas : ne pas installer, re-télécharger
depuis cette page, et signaler le problème.

---

## Checklist avant de publier la pré-release (ne pas coller)

- [ ] Notes générées par `scripts/release-notes.py` et validées par
      `scripts/release-notes.py --check` (aucun placeholder `<…>`).
- [ ] Version `X.Y.Z` numérique choisie, workflow « Release test »
      déclenché manuellement sur le commit visé.
- [ ] Run terminé : noter l'URL du run et le SHA complet construit.
- [ ] Artefacts des 3 plateformes téléchargés (ou échecs dits dans les notes).
- [ ] `SHA256SUMS` de chaque plateforme vérifié localement
      (`sha256sum -c` / `shasum -a 256 -c` / `Get-FileHash`) et collé
      tel quel dans les notes.
- [ ] `NON-SIGNE.txt` présent à côté du MSI et du DMG.
- [ ] Au moins un lancement réel sur appareil par plateforme annoncée,
      sinon écrire « lancement réel non vérifié » dans les notes.
- [ ] Pré-release marquée **pre-release** sur GitHub (pas « latest »),
      titre contenant « alpha de test, non signée ».
- [ ] Après publication : re-télécharger un asset depuis la page
      publique et revérifier son empreinte (preuve de la surface réelle).
- [ ] Mettre à jour `docs/progress.md` avec run, empreintes et limites.

Porte MSI (2026-12-21) : `scripts/release-notes.py --check` refuse
désormais tout asset `.msi` annoncé sans empreinte SHA256 appariée
(ligne `<64 hex>  <asset>.msi` recopiée depuis l'asset réel), sans
avertissement SmartScreen, sans mention de l'absence de certificat
Authenticode et sans commande `Get-FileHash` ; même principe pour
le DMG (Gatekeeper + notarisation) et le tarball. Le MSI réel a été
ajouté à la pré-release le 2026-12-21 (run 50809869740 vert, asset
77 766 656 octets, empreinte recopiée depuis le digest GitHub et le
`SHA256SUMS` publié) et les notes corrigées l'annoncent désormais.
Règle permanente : jamais annoncer un MSI de mémoire, seulement avec
l'empreinte recopiée depuis l'asset publié.

Porte renforcée (2026-12-22) : `--check` refuse aussi les placeholders
textuels (`TODO`/`FIXME`/`XXX`/`À REMPLIR`), tout asset supplémentaire
annoncé sans empreinte appariée (`.mp4`, `.zip`, `.deb`, `.rpm`,
`.AppImage`, `.flatpak`), une même empreinte recopiée pour deux assets,
un asset en double dans les empreintes, et une version de titre
différente de la version des assets `yourcut-X.Y.Z-*`. Preuves :
`scripts/test-release-notes.sh` (19 contrôles) et `--check` vert sur
`docs/release-notes-v0.1.0-test.md`. Revérifié en lecture publique le
2026-12-22 : les 4 empreintes des notes corrigées égalent les digests
GitHub des 4 assets publiés, mais le corps public de la pré-release
contient encore `<version>`, `<sha complet>` et `<URL du run>` — la
correction locale est prête, son application sur GitHub reste une
étape de publication séparée, non faite ici.

## Non vérifié (état au 2026-12-21, correction des notes)

La pré-release `v0.1.0-test` existe (alpha, non signée) avec tarball
Linux, DMG macOS, MSI Windows, Shorts MP4 et `SHA256SUMS` ; les
empreintes des notes corrigées viennent des digests GitHub des assets,
croisés avec le contenu du `SHA256SUMS` publié (MSI : run 50809869740,
commit 1709a719e73be2a49dd67ceb7f538b074afbe290). Restent non vérifiés :
installation/lancement du MSI sur un vrai Windows, lancement GUI sur
appareil réel, commit exact de build des assets Linux/macOS et leurs
runs CI d'origine (non renseignés plutôt qu'inventés),
et la correction du corps de la pré-release sur GitHub (étape séparée,
non faite ici). `packaging/validate.py` vert et les scripts présents
sont des indices, pas des preuves d'installeur fonctionnel.
