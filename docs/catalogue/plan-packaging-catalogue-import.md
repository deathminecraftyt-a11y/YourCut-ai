# Plan packaging — le runtime livré embarque-t-il `yourcut/catalogue/`, ou faut-il une promotion vers `core` ?

- Date : 2026-12-21 (instantané, voir §7 sur la volatilité des compteurs)
- Statut : **PLAN SEUL — rien n'est appliqué.** Aucun code, packaging, workflow,
  commit, push ni MCP n'est modifié par ce document. Toute application exige
  la décision du §6.
- Skills suivis : `evidence-based-completion` (preuves datées, non-vérifié
  explicite) et `critic-loop` (passe adversariale au §5).

## 1. Verdict court (prouvé sur les scripts de packaging, pas sur un artefact téléchargé)

**Aujourd'hui, le runtime livré n'embarque ni `yourcut/catalogue/`, ni
`yourcut/core/`, ni aucun Python YourCut.** Les canaux de livraison
n'emballent que les binaires Rust Craft renommés + desktop/icônes/MIME +
bundle de licences. La question « catalogue ou promotion core » est donc
incomplète : **promouvoir vers `core` ne suffit pas à livrer**, car `core`
lui-même n'est dans aucun installeur. Il faut d'abord décider d'ajouter un
runtime Python au produit livré (§6, décision D1), ensuite seulement choisir
ce qu'on y met (décision D2).

## 2. Preuves — contenu déclaré par chaque canal

| Canal | Source lue | Contenu emballé | Python YourCut ? |
|---|---|---|---|
| Tarball Linux | `scripts/stage-linux-tarball.sh` (en-tête lignes 9-13 ; staging binaires + desktop/MIME/icônes + licences + README/VERSION/SHA256SUMS) | `bin/` 3 GUI + 3 CLI, `share/…`, `share/doc/yourcut/` | Non |
| Windows MSI | `packaging/windows/yourcut.wxs:24-38` | `yourcut-montage.exe`, `yourcut-montage-cli.exe`, `NOTICE` (même les 4 autres binaires sont absents du `.wxs` actuel) | Non |
| macOS DMG | `packaging/macos/build-dmg.sh` (`install` des binaires `Contents/MacOS/`, licences `Contents/Resources/`) | 6 binaires + copie `YourCut`, Info.plist, icône, licences | Non |
| Flatpak | `packaging/flatpak/io.github.deathminecraftyt_a11y.YourCut.yml:29-42` | 6 binaires `/app/bin/`, desktop, MIME, metainfo, icône, licences | Non |
| deb/rpm (nfpm) | `packaging/linux/nfpm.yaml` (`contents:` = `${STAGE}/usr/bin/` + `${STAGE}/usr/share/`) | Contrat de stage : 6 binaires + share/doc ; aucun script de staging nfpm n'existe encore (dit dans le fichier) | Non |
| Workflow release | `.github/workflows/release-test.yml` (copie `craft/$APP/target/release/$APP` + `$APP-cli` en artefacts, puis staging) | Artefacts = binaires Rust seuls en entrée des 3 scripts | Non |
| Porte packaging | `packaging/validate.py` | Valide identité, icônes, desktop, MIME, metainfo, présence du bundle licence par canal ; **aucun contrôle** sur `yourcut/catalogue`, `yourcut/core` ni un runtime Python | — |

Commande de contrôle reproductible (lecture seule, exécutée le 2026-12-21) :

```sh
grep -RIn -E "yourcut[/\\](core|catalogue|mcp)" packaging/ \
  scripts/stage-linux-tarball.sh .github/workflows/packaging.yml \
  .github/workflows/release-test.yml
# Résultat : 0 occurrence. Les seuls « python » des scripts de packaging
# servent à lancer packaging/validate.py / pad_icon.py au moment du build,
# pas à embarquer du code produit.
```

## 3. Preuves — état de `yourcut/catalogue/` et de son intégration

Mesures du 2026-12-21 dans l'arbre de travail (compteurs volatils, §7) :

- 371 dossiers de 1er niveau, 2 116 fichiers, 1 268 `.py` dont 372
  `test_*.py`, 150 `spec.json`, 252 dossiers `__pycache__`, 23 Mo.
- **Non suivi par git : `git ls-files yourcut/catalogue | wc -l` → 0**
  (idem `docs/catalogue/`). Conséquence décisive : un checkout propre —
  donc la CI de release — **ne contient pas le catalogue du tout**. Même
  en ajoutant une ligne de copie aux scripts de packaging, la release CI
  échouerait ou livrerait un dossier vide tant que le catalogue n'est pas
  commité. À comparer : `git ls-files yourcut/core` → 30 fichiers suivis.
- Pas de `yourcut/catalogue/__init__.py` : c'est un namespace package
  implicite. Ça fonctionne en dev depuis la racine du dépôt, mais c'est
  fragile une fois installé (collisions de namespace, ordre de `sys.path`).
- **0 import depuis le code réel** : `grep -RIn --include='*.py'
  'yourcut\.catalogue' yourcut --exclude-dir=catalogue` → 0. Confirmé par
  `docs/catalogue/cartographie-prototypes-integration.md` (« Fait
  d'intégration décisif ») : aucun prototype n'est importé par `core`,
  `mcp`, `connexion`, `export`, `pipeline`, `qa`, `engines`. Les tests
  catalogue prouvent la logique pure en isolation, pas l'intégration.
- Imports internes : bibliothèque standard uniquement dans l'échantillon
  compté (json, re, dataclasses, math, hashlib… ; `unittest` dans les
  tests). Aucune dépendance tierce repérée — à re-vérifier module par
  module avant toute promotion, pas à supposer pour les 371 dossiers.

Conclusion de fait : le catalogue est aujourd'hui un **stock de prototypes
dev-only**, et le produit livré est un **produit Rust seul**. L'écart entre
les deux n'est pas un oubli d'une ligne de packaging : c'est une frontière
d'architecture non encore tranchée.

## 4. Options (à décider, §6 — aucune n'est appliquée ici)

### Option A — Promotion sélective vers le code réel, puis runtime Python livré (recommandée)

1. Pour chaque fonction retenue : choisir le prototype canonique (règle
   v2 > v1, diff obligatoire quand la v2 est plus petite — voir
   cartographie), le **fusionner dans le module réel existant**
   (`yourcut/core/`, `mcp/`, `engines/`, `qa/`…) plutôt que créer un module
   parallèle, migrer ses tests dans la suite du module cible, retirer le
   vocabulaire « sim/prototype », revue sécurité si le module touche
   fichiers/réseau/processus.
2. Le catalogue restant est gelé/archivé comme référence, jamais livré.
3. Ajouter le runtime Python au packaging (voir D1) en n'embarquant que
   `yourcut/` réel (core, mcp, engines…), tests et `__pycache__` exclus.

Avantages : surface livrée minimale et relue, pas de doublons v1/v2, pas de
tests/spec internes chez l'utilisateur. Coût : travail de fusion par
fonction (c'est le vrai chantier d'intégration, pas du packaging).

### Option B — Embarquer `yourcut/catalogue/` entier tel quel

Exige au minimum, avant même le packaging : commiter les 2 116 fichiers,
ajouter `__init__.py`, exclure tests/`spec.json`/`__pycache__` (sinon
23 Mo dont du bytecode périmable), dédupliquer v1/v2, décider d'un point
d'entrée qui importe réellement ces modules (aujourd'hui : aucun), et un
interpréteur Python livré (D1). Sans point d'entrée, embarquer le catalogue
ne change **rien** au comportement du produit : ce serait du poids mort
signé/notarisé chez l'utilisateur. Non recommandé en l'état.

### Option C — Statu quo explicite : catalogue dev-only assumé

Déclarer noir sur blanc (README + notes de release) que la release alpha =
3 GUI + 3 CLI Craft, que la couche IA Python (`core`/`mcp`/catalogue) se
lance depuis le dépôt (`python3 -m yourcut.mcp.server`, README ligne ~180)
et n'est pas dans les installeurs. Coût nul, honnêteté maximale ; mais
l'utilisateur qui installe le MSI/DMG n'a pas la partie « piloté par IA »
du produit. Acceptable pour une alpha de test si c'est dit.

## 5. Critic-loop — ce qui ferait échouer chaque option chez l'utilisateur

- **Python absent ou mauvais** : Windows n'a pas de Python système fiable,
  macOS n'en garantit pas un utilisable, Flatpak impose le runtime du
  sandbox. « Copier les .py » sans interpréteur décidé (système avec
  version minimale vérifiée au lancement / interpréteur embarqué type
  python-build-standalone / gel type PyInstaller) = fonctionnalité morte
  sur la machine réelle. Si interpréteur embarqué : licences PSF + deps à
  ajouter au bundle, taille, signature/notarisation de chaque binaire
  ajouté, mises à jour de sécurité Python à suivre.
- **Checkout propre** : tant que le catalogue (et `docs/catalogue/`) sont
  non suivis, toute preuve locale « ça marche depuis mon arbre » est
  fausse pour la CI. Le test décisif est `git archive` / clone temporaire
  + build depuis ce clone (§6, preuve P1).
- **Bytecode et tests livrés** : embarquer `__pycache__` (252 dossiers)
  risque du code périmé différent des sources ; embarquer 372 fichiers de
  tests et 150 `spec.json` expose l'interne et gonfle la surface d'audit
  sans bénéfice utilisateur.
- **Namespace sans `__init__.py`** : installé à côté d'un autre package
  `yourcut` (ou d'un `catalogue` générique si le chemin est mal posé),
  l'import peut résoudre ailleurs en silence. Exiger un import test depuis
  l'artefact extrait, `python3 -I`, cwd hors dépôt (P4).
- **MSI incomplet** : le `.wxs` actuel ne contient que montage + CLI ;
  ajouter Python avant de compléter les 6 binaires créerait un installeur
  incohérent entre OS. Ordre des chantiers à trancher.
- **« Embarqué » ≠ « utilisé »** : sans câblage dans `mcp/server.py` ou
  les GUI, la présence des fichiers ne prouve aucune fonctionnalité.
  La preuve finale est un comportement observable via l'outil IA, pas un
  listing d'archive.

## 6. Plan de vérification (à exécuter seulement après décision) et preuves exigées

Décisions requises de Nlox / du coordinateur, dans cet ordre :

- **D1 — Runtime Python livré ?** Oui/non ; si oui : interpréteur système
  (version min + message d'erreur propre si absent) ou embarqué ; chemin
  d'installation par OS (tarball `share/yourcut/python/` ou `lib/`,
  macOS `Contents/Resources/`, Windows `INSTALLFOLDER\python\`, Flatpak
  `/app/lib/yourcut/`, deb/rpm `/usr/lib/yourcut/`) ; lanceur exposé
  (ex. `yourcut-mcp`) ou bibliothèque interne seulement.
- **D2 — Contenu** : option A (promotion sélective, liste des fonctions
  retenues), B (catalogue entier, avec les préalables du §4B) ou C
  (statu quo documenté).
- **D3 — Suivi git** : commiter quoi, quand (catalogue entier, ou
  seulement les modules promus au fil de l'eau — recommandé avec A).
- **D4 — Porte CI** : ajouter à `packaging/validate.py` un contrôle
  « runtime Python présent/absent conforme à D1/D2 » qui échoue si un
  script de packaging oublie le dossier — symétrique du contrôle licence
  existant.

Preuves à produire avant de déclarer « le runtime livré embarque X »
(evidence-based-completion : un script qui mentionne un chemin n'est pas
une preuve, seul l'artefact réel compte) :

- **P1 — Checkout propre** : clone/`git archive` dans un dossier temporaire,
  build depuis ce clone ; le contenu Python décidé doit y être présent
  (sinon : non commité, échec).
- **P2 — Listing de chaque artefact réel** : `tar -tzf … | grep yourcut/`,
  `dpkg-deb -c`, listing MSI (`msiinfo`/WiX), `hdiutil attach` + `find
  YourCut.app`, `flatpak build` + listing `/app`. Un canal non listé =
  non prouvé pour ce canal.
- **P3 — Manifest d'intégrité** : hashes des fichiers Python livrés vs
  sources du commit de release (le tarball Linux a déjà `SHA256SUMS`
  interne : vérifier qu'il couvre le nouveau dossier).
- **P4 — Import depuis l'artefact extrait** : extraction dans un dossier
  vierge, cwd hors dépôt, `PYTHONPATH=<extrait> python3 -I -c "import
  yourcut.core…"` (+ module promu), sans le dépôt dans `sys.path`.
- **P5 — Comportement** : démarrage du serveur MCP depuis l'artefact
  installé et un appel d'outil réel passant par le code promu ; capture de
  la sortie. Sans P5, on a prouvé un emballage, pas une fonctionnalité.
- **P6 — Test négatif** : renommer le dossier Python installé → l'erreur
  doit être propre et explicite (pas un crash silencieux ni un repli sur
  un autre `yourcut` du système).
- **P7 — Non-régression packaging** : `python3 packaging/validate.py`,
  `scripts/test-stage-linux-tarball.sh`, tests dmg/installer existants,
  toujours verts ; bundle licence inchangé (ou augmenté si interpréteur
  embarqué).

## 7. Limites et non-vérifié

- **Aucun artefact de release téléchargé ni listé ici** (tarball, MSI, DMG
  de la v0.1.0-test) : le verdict du §1 repose sur les scripts et
  manifestes de packaging de l'arbre de travail au 2026-12-21, qui peuvent
  différer de ce qui a été publié. P2 reste dû sur les artefacts réels.
- Arbre de travail très modifié et partagé entre agents parallèles :
  compteurs du §3 volatils (371 dossiers mesurés ici contre 365 dans la
  cartographie du même jour). Re-compter au moment de la décision.
- Non vérifié : présence éventuelle de chaînes Python embarquées dans les
  binaires Rust (aucun indice dans les scripts ; `strings` sur un binaire
  réel trancherait), comportement Windows/macOS réel, disponibilité d'un
  Python utilisable dans le runtime Flatpak visé.
- Ce plan ne tranche ni la liste des fonctions à promouvoir, ni le sort
  des prototypes non retenus (archivage), ni la signature/notarisation.
