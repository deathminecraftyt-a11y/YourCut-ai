# Plan corrigé de sauvegarde hors VM — YourCut (réponse à la QA)

Rédigé le 2026-12-21. **Aucun upload, aucun commit, aucun push exécutés par ce
document.** Il corrige `plan-sauvegarde-hors-vm.md` point par point après
`qa-plan-sauvegarde-hors-vm.md` (3 P0, P1-1 à P1-6, P2). Skill appliquée :
`root-cause-debugger` (cause racine par P0, hypothèses éliminées, correction à
la racine, preuve de non-régression = portes G0–G7 ci-dessous). Ce plan
remplace le plan initial pour toute exécution ; en cas de contradiction, celui-ci
fait foi.

## Mesure fraîche (périssable, à refaire au gel)

Mesurée pendant la rédaction, avant l'écriture de ce fichier :
HEAD `1709a719e73be2a49dd67ceb7f538b074afbe290`, **1 242 entrées**
porcelain `--untracked-files=all` (211 modifiés ` M`, +9 492/−1 492 ;
1 031 non suivis, 20 568 136 octets), 0 stagé. Zones : `yourcut/catalogue/`
661, `docs/catalogue/` 250, `craft/` 134, `docs/` hors catalogue 75,
`yourcut/` hors catalogue 90, `packaging/` 14, `scripts/` 7,
`.github/workflows/` 5, racine 5, `assets/` 1. Binaires dans le statut :
40 PNG (35 captures non suivies + 5 icônes web modifiées `yourcut/web/icons/`)
+ 1 `.ico`. 30 fichiers vides, 11 exécutables, 0 lien symbolique, 0 nom
sensible (motif élargi `*.env*`, `credentials*`, `*.pem/.key/.token`,
`id_rsa*`, `service-account*.json` : aucun match). Outils de scan
`gitleaks`/`trufflehog`/`detect-secrets` : **absents de la VM** (vérifié par
`which`, sortie vide) — voir §Scan. Ce fichier lui-même ajoute +1 non suivi
(`docs/catalogue/` → 251) dès son écriture : preuve supplémentaire que seuls
les **règles** ci-dessous sont durables, jamais les comptes.

## Les 3 P0 : cause racine et correction

### P0-1 — Branche sur dépôt public = publication

- **Cause racine** : le plan confondait « protéger `main` » et « protéger le
  contenu ». Sur `deathminecraftyt-a11y/YourCut-ai` (public), une branche
  poussée est aussi visible/indexée/irréversible que `main` ; le push unique
  rendait les 11 lots publics simultanément, lot licences compris.
- **Hypothèses éliminées** : branche « privée par défaut » (non, GitHub n'a
  pas de branche privée dans un dépôt public) ; `[skip ci]` comme protection
  (non, et inutile : les 3 workflows `push` ne visent que `main`, mesuré).
- **Correction à la racine** : embranchement explicite, décidé **avant** tout
  push (§Routes). La sauvegarde hors VM et la publication deviennent deux
  étapes séparables ; l'accord de publication de Nlox porte sur la liste
  exacte du contenu (manifeste d'état figé), pas sur « le catalogue ».

### P0-2 — Le bundle ne contient pas les exclus

- **Cause racine** : un `git bundle` ne transporte que des objets committés ;
  tout exclu des commits (35 PNG de captures, patch orphelin, fichier retiré
  au scan, archive ignorée `.cache/…tar.gz`) est absent du bundle. L'hybride
  A + B1 littéral perdait les captures en laissant croire le contraire.
- **Correction** : deux artefacts privés complémentaires et indissociables —
  bundle (commits) **+ tar des exclus** avec sa propre liste et son propre
  SHA-256 — ou liste d'abandon explicite signée par Nlox, fichier par fichier.
  Aucun fichier ne sort d'un lot sans entrer dans l'un des deux registres
  (EXCLU-PRIVÉ ou ABANDON, §Partition).

### P0-3 — « Merge lot par lot » impossible depuis une branche empilée

- **Cause racine** : 11 commits empilés sur une branche se mergent en bloc ;
  l'intégration sélective exige des cherry-picks (nouveaux hashes, conflits
  possibles entre lots non indépendants), ce qui invalide la vérification
  « hash distant = hash local » pour la phase d'intégration.
- **Correction** : mécanique réelle écrite au §Intégration, au choix assumé :
  merge unique après tests sur la branche (recommandé vu les dépendances
  inter-lots), ou cherry-picks ordonnés avec table de correspondance
  ancien→nouveau hash et test entre chaque lot. Le mot « merge lot par lot »
  disparaît.

## Routes (décision n° 1 de Nlox, avant tout le reste)

- **Route R1 — Privé d'abord (recommandée)** : gel → partition prouvée →
  scan → commits locaux en lots sur branche locale `sauvegarde-2026-12-21` →
  bundle + tar des exclus déposés en stockage privé (Drive ou Dropbox,
  décision n° 3) → restauration d'essai prouvée. **Aucun push.** La
  publication (push de la branche ou intégration `main`) est une étape
  ultérieure, séparée, après relecture du manifeste. La sauvegarde hors VM
  est atteinte dès la restauration d'essai verte, sans rien publier.
- **Route R2 — Publication immédiate assumée** : même chaîne, puis un seul
  push de la branche. Exige l'accord explicite de Nlox sur le contenu listé
  au manifeste d'état figé (dont `docs/catalogue/` entier, chemins `/home/…`
  triés au scan, matrice et tranches `agent_*` non intégrées, sous licence
  source-available avec notices Apache du lot 1 dans le même push). Sans cet
  accord nommé, R2 est interdite.
- Interdits dans les deux routes : asset de release GitHub ou lien Muse
  expirant comme sauvegarde (publics/éphémères), archive naïve de l'arbre
  (22 Go avec `target/` et caches ignorés).

## Gel (porte G0)

Le compteur stable ne prouve rien (P2) ; le gel est un mécanisme :

1. Propriétaire du gel nommé (l'exécutant), fenêtre annoncée, agents/crons
   écrivant dans le dépôt arrêtés ou mis en pause, liste consignée.
2. Empreinte de contenu : manifeste d'état figé (§Partition) généré deux fois
   à ≥ 5 minutes d'intervalle ; les deux SHA-256 agrégés doivent être
   **identiques** et aucun `mtime` du périmètre ne doit dépasser l'heure de
   début du gel. Sinon, le gel a échoué : on recommence, on ne committe pas.
3. Tout fichier apparu après le gel part en RELIQUAT et bloque (G1) jusqu'à
   assignation explicite ou nouveau gel.

## Partition des lots (porte G1) — exhaustive et prouvée par script

Règles par chemin, appliquées **dans cet ordre** (première règle qui matche
gagne) sur la liste figée `git status --porcelain=v1 -z --untracked-files=all` :

| Ordre | Registre / lot | Règle de chemin |
|---|---|---|
| 0 | **EXCLU-PRIVÉ** | `docs/**/*.png` (35 captures, par **type** et non par dossier — P1-6) ; `docs/mcp-quantum-yourcut-staged.patch` tant qu'il n'est pas appliqué puis supprimé (jamais committé tel quel) ; tout fichier retiré au scan (§Scan) |
| 1 | L1 licences/racine | `LICENSE`, `LICENSES/**`, `NOTICE`, `README.md`, `THIRD-PARTY.md`, `scripts/licences.sh`, `scripts/check-craft-libs.sh` |
| 2 | L2 CI | `.github/workflows/**` |
| 3 | L3a/L3b/L3c craft | `craft/filmcraft/**`, `craft/effectcraft/**`, `craft/soundcraft/**` (un commit par crate) |
| 4 | L4 moteurs | `yourcut/engines/**` |
| 5 | L5 web | `yourcut/web/**` (icônes PNG modifiées incluses : ce sont des assets produit, pas des captures) |
| 6 | L6 MCP | `yourcut/mcp/**` |
| 7 | L8 catalogue code | `yourcut/catalogue/**` |
| 8 | L7 divers YourCut | tout autre `yourcut/**` (`core`, `export`, `templates`, `pipeline`, `quantum_connection`, `wave20`, `qa/runner.py`, et tout nouveau sous-dossier — la règle attrape ce que la liste de 15:52 ratait) |
| 9 | L9 docs catalogue | `docs/catalogue/**` (ce fichier inclus) |
| 10 | L10 docs restants | tout autre `docs/**` non-PNG : rapports `.md`, logs `.txt`, scripts `.cjs/.sh`, `resultats-sonde.json` des dossiers captures, `docs/licence/`, `docs/parite/`, `docs/connexion/*.md`, docs racine |
| 11 | L11 packaging/scripts | `packaging/**`, `assets/**` (`.ico`), tout autre `scripts/**` — dont `scripts/stage-linux-tarball.sh` et son test, orphelins du découpage initial (P1-4) |
| 12 | **RELIQUAT** | tout le reste. **Porte : RELIQUAT = 0**, sinon arrêt et assignation manuelle consignée avant de continuer |
| — | **ABANDON** | uniquement des chemins listés un par un et signés par la décision n° 2 ; vide par défaut |

Cas particuliers : les 30 fichiers vides sont listés dans le manifeste et
triés un par un dans leur lot (garder si `__init__.py`/placeholder voulu,
sinon ABANDON signé) — jamais committés en aveugle par un `git add` de zone.
L'archive ignorée `.cache/sauvegarde-catalogue-2026-12-21.tar.gz` (absente du
porcelain) est inventoriée à part : soit versée au tar des exclus, soit
ABANDON signé ; elle ne compte pas comme filet (périmée, même VM).

**Preuve mécanique (script d'exécution, hors dépôt, ex. `/tmp/partition.py`)** :
il lit le statut figé en `-z`, applique les règles, écrit une liste par lot
(séparateur NUL) et le **manifeste d'état figé** `etat-fige.tsv`
(`chemin, statut, octets, sha256, lot, mode exécutable`), puis échoue si :
union des lots + EXCLU-PRIVÉ + ABANDON + RELIQUAT ≠ statut figé ; intersection
de deux lots non vide ; RELIQUAT non vide ; compte d'un lot ≠ compte annoncé.
Le SHA-256 agrégé du manifeste (lignes triées `LC_ALL=C`) est la référence de
toutes les vérifications ultérieures — il couvre les 211 modifiés et les zones
hors catalogue, contrairement au manifeste de 15:54 (P2).

**Simulation des règles sur l'arbre réel** (faite pendant la rédaction, lecture
seule, comptes déjà périmés à la lecture) : 1 247 entrées réparties en
EXCLU-PRIVÉ 36, L1 7, L2 5, L3 51/43/40, L4 28, L5 19, L6 18, L7 25, L8 661,
L9 255, L10 39, L11 20 — somme = 1 247, **RELIQUAT = 0**. Les règles
partitionnent donc l'arbre actuel, y compris `scripts/stage-linux-tarball.sh`
(L11) et `yourcut/qa/runner.py` (L7) que l'ancien découpage ratait ; la preuve
définitive reste celle du script sur l'état figé (G1).

## Scan secrets et contenu (porte G2) — procédure nommée

Le scan limité de la QA (0 trouvaille haute confiance ; 16 fichiers avec
`/home/…/`, 10 formes d'e-mail, 1 paramètre d'URL signée en fixture) est un
signal, **pas** une preuve, et ne sera pas cité comme « scan fait » (P1-1).
Procédure exigée, sur le périmètre figé, valeurs **jamais affichées**
(comptages et chemins seulement) :

1. **Noms** : motif élargi ci-dessus + `*.env*`/`credentials*` (le
   `.gitignore` réel ne couvre que `.env`, `.env.*`, `credentials.json`,
   `*.token` — P1-2) ; tout match = EXCLU-PRIVÉ + investigation.
2. **Contenu texte** : `gitleaks` (version épinglée, binaire vérifié par
   SHA-256 avant usage ; absent de la VM à ce jour, installation = décision
   d'exécution, pas un acquis) en mode `--no-git --redact` sur une copie
   exportée du périmètre inclus, **plus** motifs haute confiance maison
   (en-têtes de clé privée, formes de tokens GitHub/`sk-…`/AWS, `Bearer`
   long, affectations littérales `api_key/password/secret/token = "…"`) sur
   fichiers entiers des non suivis et sur le diff des 211 modifiés.
   Faux positifs (fixtures de tests) : allowlist par empreinte de trouvaille,
   chaque entrée justifiée par écrit ; jamais d'allowlist par dossier.
3. **Angles morts explicites** : longues chaînes base64/hexadécimales
   revues une par une ; les 304+ JSON de rapports inclus au périmètre ;
   le patch orphelin relu ligne à ligne (il contient au moins un `/home/…/`) ;
   chemins `/home/…/` et e-mails triés (garder, neutraliser, ou EXCLU-PRIVÉ,
   décision consignée par fichier) ; e-mail d'auteur des futurs commits
   vérifié avant le premier commit (identité déjà publique ou non — choix de
   Nlox, pas un défaut silencieux).
4. **Binaires** : les 35 PNG exclus restent scannés avant archivage privée —
   métadonnées (chunks texte/EXIF via `pngcheck`/`exiftool` ou équivalent),
   OCR ou relecture visuelle **exhaustive des 35** (pas d'échantillon) ;
   `.ico` inspecté (9 icônes embarquées, provenance consignée). Les 5 icônes
   web du lot L5 : métadonnées vérifiées aussi.
5. **Rapport de scan** : « 0 trouvaille » ou liste des fichiers concernés
   (jamais les valeurs), outil + version + périmètre + date. Tout secret
   confirmé = retiré vers EXCLU-PRIVÉ **et** révoqué s'il a circulé ; le
   retrait est reflété dans la partition (re-preuve G1) avant tout commit.

## Commits locaux (porte G3)

Branche locale `sauvegarde-2026-12-21` depuis HEAD. Un commit par lot, dans
l'ordre L1 → L11 (L3 en trois commits), staging **par liste NUL du lot**
(`git add --pathspec-from-file=… --pathspec-file-nul`), jamais `git add -A`
ni par dossier. Avant chaque commit : `git diff --cached --stat` relu, compte
= compte du manifeste, aucun fichier hors lot. Après chaque commit : le
porcelain décroît exactement du compte du lot ; hash d'arbre
(`git rev-parse HEAD^{tree}`) consigné par lot — c'est la preuve principale
de contenu, supérieure aux comptes. À la fin : porcelain restant = EXCLU-PRIVÉ
+ ABANDON uniquement, rien d'autre ; sinon arrêt (reliquat = perte silencieuse,
risque symétrique du P0-2).

## Artefacts privés (porte G4)

1. **Bundle** : `git bundle create yourcut-sauvegarde-2026-12-21.bundle
   sauvegarde-2026-12-21 main` (références nommées, pas `--all` aveugle) ;
   `git bundle verify` + SHA-256 consignés.
2. **Tar des exclus** : liste = registre EXCLU-PRIVÉ (+ archive `.cache/` si
   retenue), `tar -czf yourcut-exclus-2026-12-21.tar.gz -T liste` avec modes
   préservés ; SHA-256 et compte de fichiers consignés. Sans ce tar, la
   sauvegarde est incomplète par construction (P0-2).
3. **Dépôt privé** : destination Drive ou Dropbox (décision n° 3), quota
   vérifié **avant** upload, réglages de partage du connecteur vérifiés
   (privé par défaut prouvé, pas supposé), nommage versionné sans écrasement
   (`…-2026-12-21-v1`, puis `-v2`…), chiffrement de l'archive proposé à Nlox
   (le bundle contient tout l'historique + le non-publié ; Drive/Dropbox ne
   sont pas de bout en bout) et deuxième copie si Nlox l'accepte — point de
   défaillance unique sinon, assumé par écrit.
4. Si B2 (patch + tar des non suivis) est un jour retenue à la place :
   `git diff --binary --full-index`, liste des non suivis capturée dans la
   même fenêtre de gel que le tar (pas de course TOCTOU), dossiers vides et
   bits exécutables traités explicitement, restauration d'essai exigée comme
   pour le bundle. B2 reste inférieure à bundle + tar des exclus.

## Vérification et restauration d'essai (portes G5–G6)

« Sauvegardé » ne se dit qu'après, dans l'ordre :

- **G5** : re-téléchargement des deux artefacts depuis le stockage distant,
  SHA-256 recalculés = SHA-256 d'avant upload (égalité exigée, pas
  « proche »).
- **G6** : clone du bundle **re-téléchargé** dans un dossier vierge hors du
  dépôt de travail, `git checkout sauvegarde-2026-12-21` **explicite** (le
  HEAD par défaut d'un clone de bundle peut être l'ancien `main` — piège
  signalé par la QA), extraction du tar des exclus par-dessus, puis :
  manifeste régénéré sur le clone = manifeste d'état figé (comptes, hashes
  par fichier, lots), `git status` du clone = EXCLU-PRIVÉ seul en non suivi,
  hash d'arbre du dernier commit = celui consigné en G3, tests ciblés sur le
  clone (au minimum suite Python catalogue) avec résultat réel consigné.
- Route R2 seulement, **G7** : après push, `git ls-remote origin
  sauvegarde-2026-12-21` = hash local **et** clone frais depuis GitHub
  repassant les contrôles G6. `ls-remote` seul ne prouve qu'une référence,
  pas une complétude (P2) : la complétude vient de G1 + G3 + G6.

## Intégration vers `main` (après sauvegarde prouvée, étape séparée)

Déclencheurs réels mesurés : `ci-yourcut.yml`, `licences.yml`,
`packaging.yml` sur `push: branches: [main]` + filtres `paths` ;
`release-test.yml` et `wasm-manuel.yml` en `workflow_dispatch` seul. Donc :
pousser la branche ne déclenche **aucune** CI (`[skip ci]` retiré du plan),
et tester avant `main` = `workflow_dispatch` manuel workflow par workflow sur
la branche (les filtres `paths` ne s'appliquent pas au dispatch) **ou** tests
locaux nommés par lot. L'argument « minutes Actions » est retiré tant qu'il
n'est pas sourcé (dépôt public, aucun chiffre vérifié).

- **Option I1 — Merge unique (recommandée)** : tests sur la branche
  (dispatch + locaux), puis merge de `sauvegarde-2026-12-21` dans `main` en
  une fois. Simple, hashes préservés, CI déclenchée par les `paths` touchés.
  Prévoir l'échec CI post-merge : correctif en commit suivant sur `main`,
  jamais de réécriture ; la branche et les artefacts privés restent le filet.
- **Option I2 — Cherry-picks ordonnés** : seulement si Nlox veut intégrer par
  morceaux. Ordre L1 → L11, un cherry-pick = un nouveau hash consigné dans
  une table ancien→nouveau, tests du lot + CI `main` verts avant le suivant,
  conflit = résolution consignée ou arrêt (le lot fautif reste sur la branche,
  `main` reste au dernier lot vert). La vérification d'intégration porte sur
  les hashes d'arbre par lot, pas sur les hashes de commit d'origine.

## Cycle de vie et incident

- Branche de sauvegarde : conservée jusqu'à intégration complète + G6 repassé
  sur `main` ; suppression ensuite seulement sur décision de Nlox (en R2, sa
  suppression ne dépublie pas l'historique déjà cloné/indexé — le dire).
  Artefacts privés conservés au moins jusqu'à la sauvegarde suivante prouvée.
- Secret découvert **après** push : révocation/rotation d'abord, réécriture
  d'historique ensuite, notification si le secret appartient à un tiers ;
  la procédure s'applique même si le fichier est « vite retiré ».
- Exécutant et vérificateur nommés avant G0 (idéalement différents pour G5–G6) ;
  machine de restauration d'essai = dossier vierge hors dépôt, consignée.

## Décisions demandées à Nlox (reformulées, rien n'est exécuté sans elles)

1. **Route** : R1 privé d'abord (recommandée) ou R2 publication immédiate
   avec accord sur le contenu listé au manifeste d'état figé ?
2. **Exclus et abandon** : captures PNG en archive privée seulement
   (recommandé) ou commitées en connaissance de cause ? Liste d'abandon
   éventuelle (patch orphelin, fichiers vides, archive `.cache/`) signée
   fichier par fichier.
3. **Destination privée** : Google Drive ou Dropbox ? Chiffrement de
   l'archive et deuxième copie acceptés ?
4. **Intégration ultérieure** : I1 merge unique (recommandée) ou I2
   cherry-picks par lot ? (Décidable après la sauvegarde, pas avant.)

## Non vérifié

Contenu sémantique des 211 diffs et des tranches `agent_*` (complétude
toujours non prouvée) ; secrets encodés ou rendus en image au-delà du scan
limité de la QA (aucun OCR ni inspection de métadonnées faits à ce jour) ;
quotas et réglages de partage Drive/Dropbox ; minutes Actions ; comportement
réel de GitHub sur ce dépôt (secret scanning/push protection, protection de
branche) ; licences du contenu au-delà du constat P1-3 ; limites GitHub
citées par le plan initial sans URL ni date (à sourcer si on s'en sert — les
tailles mesurées, plus gros fichier < 1 Mio, rendent le point non bloquant) ;
tout changement postérieur à la mesure ci-dessus — les compteurs montaient
encore. Tant que G5–G6 (et G7 en R2) ne sont pas prouvés, la sauvegarde est
« en cours », pas « faite », et le risque de perte reste entier.
