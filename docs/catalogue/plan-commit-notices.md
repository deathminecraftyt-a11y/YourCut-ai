# Plan commit — lot notices LICENSES/craft (9 fichiers craft-libs)

Plan rédigé le 2026-12-21, **non appliqué** : aucun staging, aucun commit,
aucun push, aucun MCP faits pour ce plan. Zone exclusive de cette tâche :
ce fichier. Ce plan n'est pas un avis juridique.

## Périmètre exact du lot (9 fichiers, rien d'autre)

Les 9 fichiers non suivis (`??`) de `LICENSES/craft/`, copies conformes
des documents amont craft-libs (`ATTRIBUTION.md`, `NOTICE`, `LICENSE-MIT`)
aux 3 révisions épinglées dans les `Cargo.lock` des apps (copie prouvée
par `docs/catalogue/rapport-copie-notices.md`, cmp source ↔ destination
9/9). `LICENSE-APACHE` non dupliqué : `LICENSES/Apache-2.0.txt` déjà
suivi, byte-identique (10 174 o, sha256 `0d542e0c…94594`, re-mesuré).

| Fichier | Lignes | Octets | sha256 |
|---|---:|---:|---|
| `LICENSES/craft/craft-libs-ATTRIBUTION-filmcraft-52b9746.md` | 287 | 54 345 | `07f8e3bf19f68eafdc0f993776ff22354ad7122a8fc80c720dc601681f2dcd33` |
| `LICENSES/craft/craft-libs-ATTRIBUTION-effectcraft-a754ce6.md` | 286 | 53 810 | `4165837a07d49d9df12fd90bf2851a168b980b1599a61a1f5e763bd36f09c20e` |
| `LICENSES/craft/craft-libs-ATTRIBUTION-soundcraft-abe14c9.md` | 286 | 53 810 | `4165837a07d49d9df12fd90bf2851a168b980b1599a61a1f5e763bd36f09c20e` |
| `LICENSES/craft/craft-libs-NOTICE-filmcraft-52b9746.txt` | 801 | 46 793 | `03c6852f95c141ac5f28fb1e70a652c164642b182c8f10676efc950876258f54` |
| `LICENSES/craft/craft-libs-NOTICE-effectcraft-a754ce6.txt` | 801 | 46 793 | `03c6852f95c141ac5f28fb1e70a652c164642b182c8f10676efc950876258f54` |
| `LICENSES/craft/craft-libs-NOTICE-soundcraft-abe14c9.txt` | 801 | 46 793 | `03c6852f95c141ac5f28fb1e70a652c164642b182c8f10676efc950876258f54` |
| `LICENSES/craft/craft-libs-MIT-filmcraft-52b9746.txt` | 21 | 1 102 | `2f42c0cafc8ad394d91373fe1f342aee5453850b151a51405c68cae9ada86d26` |
| `LICENSES/craft/craft-libs-MIT-effectcraft-a754ce6.txt` | 21 | 1 102 | `2f42c0cafc8ad394d91373fe1f342aee5453850b151a51405c68cae9ada86d26` |
| `LICENSES/craft/craft-libs-MIT-soundcraft-abe14c9.txt` | 21 | 1 102 | `2f42c0cafc8ad394d91373fe1f342aee5453850b151a51405c68cae9ada86d26` |
| **Total** | **3 325** | **305 650** | — |

Révisions complètes : filmcraft `52b9746cbc2f5e2952f63bedda247643cd0614fa`,
effectcraft `a754ce614e68eaa6f767c8ede383085666f89264`,
soundcraft `abe14c9628064da59e386335f6ae2a4ecc97b016`
(re-vérifiées dans les 3 `Cargo.lock`, une seule révision par app).

Doublons volontaires, pas une erreur : copie par app/révision.
`NOTICE` et `LICENSE-MIT` sont byte-identiques aux 3 révisions,
`ATTRIBUTION` effectcraft = soundcraft, seule la filmcraft diffère
(+535 o, ligne `speech-guitar`, cf. `attribution-craft-libs.md`).
Git dédupliquera : 4 blobs distincts attendus
(attr-film `ac4d6927…`, attr-effect/sound `55687427…`,
MIT `e1450bdf…`, NOTICE `f0f5167f…`, hashes `git hash-object` mesurés).

## État mesuré au moment du plan (preuves)

- Branche `main`, HEAD `1709a719e73be2a49dd67ceb7f538b074afbe290`,
  **index vide** (0 fichier stagé).
- Arbre très sale : 211 fichiers suivis modifiés + nombreux non suivis
  (catalogue, captures…) → staging chirurgical obligatoire, jamais
  `git add -A`, `git add .` ni `git add LICENSES/craft/` (glob).
- Les 9 : `??`, mode 0644, LF seuls (0 CRLF, 0 NUL, LF final),
  aucun motif secret/chemin local détecté (grep motifs usuels),
  non ignorés (`git check-ignore` négatif), pas de `.gitattributes`
  racine, `core.autocrlf`/`core.eol` non définis, aucun hook actif.
- Références déjà rédigées mais **non commitées** (autres lots) :
  `LICENSES/README.md` l.55-57 (table app/révision/fichiers/sha256,
  hashes concordants avec le tableau ci-dessus) et `NOTICE` l.41-43.
  À HEAD, `LICENSES/README.md` dit encore « Reste à ajouter :
  craft/craft-libs-NOTICE.txt… » : le commit des 9 seuls est sûr
  (ajouts purs) mais ne ferme pas la documentation — voir séquence.

## Vérifications avant staging (fail-closed : tout écart = arrêt)

```bash
cd ~/workspace/YourCut-ai
git branch --show-current            # attendu : main
git rev-parse HEAD                   # attendu : 1709a719… (sinon re-planifier)
git diff --cached --name-only        # attendu : vide (sinon : autre agent, arrêt)
git status --porcelain -- LICENSES/craft/   # attendu : exactement les 9 en ??
sha256sum -c <<'EOF'
07f8e3bf19f68eafdc0f993776ff22354ad7122a8fc80c720dc601681f2dcd33  LICENSES/craft/craft-libs-ATTRIBUTION-filmcraft-52b9746.md
4165837a07d49d9df12fd90bf2851a168b980b1599a61a1f5e763bd36f09c20e  LICENSES/craft/craft-libs-ATTRIBUTION-effectcraft-a754ce6.md
4165837a07d49d9df12fd90bf2851a168b980b1599a61a1f5e763bd36f09c20e  LICENSES/craft/craft-libs-ATTRIBUTION-soundcraft-abe14c9.md
03c6852f95c141ac5f28fb1e70a652c164642b182c8f10676efc950876258f54  LICENSES/craft/craft-libs-NOTICE-filmcraft-52b9746.txt
03c6852f95c141ac5f28fb1e70a652c164642b182c8f10676efc950876258f54  LICENSES/craft/craft-libs-NOTICE-effectcraft-a754ce6.txt
03c6852f95c141ac5f28fb1e70a652c164642b182c8f10676efc950876258f54  LICENSES/craft/craft-libs-NOTICE-soundcraft-abe14c9.txt
2f42c0cafc8ad394d91373fe1f342aee5453850b151a51405c68cae9ada86d26  LICENSES/craft/craft-libs-MIT-filmcraft-52b9746.txt
2f42c0cafc8ad394d91373fe1f342aee5453850b151a51405c68cae9ada86d26  LICENSES/craft/craft-libs-MIT-effectcraft-a754ce6.txt
2f42c0cafc8ad394d91373fe1f342aee5453850b151a51405c68cae9ada86d26  LICENSES/craft/craft-libs-MIT-soundcraft-abe14c9.txt
EOF
# attendu : 9/9 OK. Optionnel : re-cmp contre le cache Cargo
# (~/.cargo/git/checkouts/craft-libs-*/<rev>/ATTRIBUTION.md|NOTICE|LICENSE-MIT)
```

## Staging chirurgical (chemins explicites, un par un dans la commande)

```bash
git add -- \
  LICENSES/craft/craft-libs-ATTRIBUTION-filmcraft-52b9746.md \
  LICENSES/craft/craft-libs-ATTRIBUTION-effectcraft-a754ce6.md \
  LICENSES/craft/craft-libs-ATTRIBUTION-soundcraft-abe14c9.md \
  LICENSES/craft/craft-libs-NOTICE-filmcraft-52b9746.txt \
  LICENSES/craft/craft-libs-NOTICE-effectcraft-a754ce6.txt \
  LICENSES/craft/craft-libs-NOTICE-soundcraft-abe14c9.txt \
  LICENSES/craft/craft-libs-MIT-filmcraft-52b9746.txt \
  LICENSES/craft/craft-libs-MIT-effectcraft-a754ce6.txt \
  LICENSES/craft/craft-libs-MIT-soundcraft-abe14c9.txt
```

## Vérifications après staging, avant commit (fail-closed)

```bash
git diff --cached --name-only | sort   # exactement les 9, aucun autre
git diff --cached --stat               # 9 files changed, 3325 insertions(+)
git ls-files -s -- LICENSES/craft/craft-libs-*   # mode 100644, 4 blobs distincts
for f in $(git diff --cached --name-only); do
  git show ":$f" | sha256sum; done     # = tableau ci-dessus (contenu stagé, pas disque)
git diff --cached --check              # aucun marqueur de conflit / erreur d'espace bloquante
```

Si un 10e fichier apparaît ou un hash diverge : `git restore --staged -- <chemins>`
et arrêt, pas de correction silencieuse du contenu (copies conformes :
toute retouche casserait la preuve cmp/sha256).

## Message de commit proposé

```
Licences: notices craft-libs par app/révision (9 fichiers)

Copies conformes ATTRIBUTION/NOTICE/LICENSE-MIT de craft-libs aux
révisions épinglées filmcraft 52b9746, effectcraft a754ce6,
soundcraft abe14c9 (sha256 vérifiés, cmp 9/9). LICENSE-APACHE non
dupliqué : LICENSES/Apache-2.0.txt byte-identique.
```

Sans `[skip ci]` par défaut : laisser le workflow licences valider.
Si les minutes Actions sont le facteur bloquant, décision coordinateur
explicite avant d'ajouter `[skip ci]` (perte de la preuve CI).

```bash
git commit -m "Licences: notices craft-libs par app/révision (9 fichiers)" -m "Copies conformes ATTRIBUTION/NOTICE/LICENSE-MIT de craft-libs aux révisions épinglées filmcraft 52b9746, effectcraft a754ce6, soundcraft abe14c9 (sha256 vérifiés, cmp 9/9). LICENSE-APACHE non dupliqué : LICENSES/Apache-2.0.txt byte-identique."
```

## Vérifications après commit

```bash
git show --stat HEAD                   # 9 fichiers, 3325 insertions, que des ajouts
git diff HEAD~1 HEAD --name-only       # exactement les 9
git status --porcelain -- LICENSES/craft/   # vide
# hashes depuis le commit (pas le disque) :
for f in $(git diff HEAD~1 HEAD --name-only); do git show "HEAD:$f" | sha256sum; done
```

## Séquence / dépendances (critique)

1. Ce lot (9 ajouts purs) peut partir seul sans casser HEAD.
2. Mais la fermeture documentaire (`LICENSES/README.md`, `NOTICE`,
   et lots voisins `LICENSE`, `THIRD-PARTY.md`, `scripts/licences.sh`,
   `.github/workflows/licences.yml` — tous modifiés non commités,
   diffs de 18 à 96 lignes contenant d'autres changements) doit suivre
   immédiatement en lot(s) séparé(s) relu(s) : ne pas les embarquer
   ici (dépasserait les 9 et mélangerait des relectures), et ne pas
   pousser/distribuer entre les deux en prétendant le trou fermé —
   à HEAD la doc dit encore les notices absentes.
3. Push : hors de ce plan, sur décision coordinateur (un push pour la
   série de lots plutôt qu'un par lot, sauf preuve CI par lot exigée).

## Rollback

- Avant commit (stagé seulement) : `git restore --staged -- <les 9 chemins>`
  — fichiers conservés sur disque, retour à `??`.
- Après commit, avant push : `git reset --soft HEAD~1` puis
  `git restore --staged -- <les 9 chemins>` — aucun contenu perdu.
- Après push : `git revert <sha-du-commit>` (commit inverse, pas de
  force-push sur `main`).
- **Jamais `git reset --hard`** : l'arbre contient 211 modifications
  d'autres équipes, un hard les détruirait.

## Limites / non vérifié

- Provenance : hashes mesurés sur le cache Cargo local et concordants
  (plan copie, rapport copie, `LICENSES/README.md` non commité) ;
  aucun re-fetch amont ni resync GitHub faits pour ce plan.
- Suffisance juridique (copie par app, non-duplication Apache,
  couverture egui/CPAL signalée partielle dans `LICENSES/README.md`) :
  non tranchée ici, coordinateur/juriste.
- Embarquement dans un installeur/bundle : non prouvé (aucun listing
  d'artefact) ; ce commit ne le prouve pas davantage.
- État figé à HEAD `1709a719…` et index vide : si HEAD ou l'index ont
  bougé d'ici l'exécution (agents parallèles), re-mesurer avant staging.
- Rien n'a été stagé, commité, poussé ni envoyé au MCP par ce plan.
