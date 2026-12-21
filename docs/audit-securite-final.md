# Audit sécurité final YourCut — vague 5 (lecture seule)

Date : 2026-12-21. Base auditée : `HEAD 8bf59ae` (vague 4). Méthode :
skill `vibe-coding-security-audit` (27 points), périmètre limité aux
surfaces demandées — MCP, `command_run`, secrets, licences. Aucun code
touché, aucun commit. L'arbre de travail contenait des modifications
parallèles non commitées (vague 5 en cours : `README.md`,
`yourcut/catalogues/`, `yourcut/web/`, `docs/licence-relecture.md`, etc.) :
exclues de cet audit, à ré-auditer une fois commitées — en particulier
si la relecture licence parallèle conclut, le P0-3 devra être réévalué
sur son contenu commité.

Verdict honnête : **pas de faille critique prouvée dans la couche
YourCut auditée** (MCP local lecture seule, écriture non branchée,
aucun secret trouvé), mais **la distribution publique est bloquée**
par les points P0 ci-dessous, surtout côté binaires Craft livrés et
licences tierces. Ne pas déclarer « sécurisé » : ceci liste ce qui a
été vérifié, et ce qui ne l'a pas été.

## Bloqueurs avant public, classés

### P0 — bloquent toute release publique

1. **Les CLI Craft livrées exposent encore leur propre MCP
   `command_run`/`ui_*`.** L'adaptateur YourCut l'évite
   (`yourcut/mcp/craft_adapter.py:44-50`), mais le mode existe dans
   les binaires amont : `craft/filmcraft/apps/filmcraft-cli/src/main.rs:425`
   (`"mcp" => cli_mcp`), `craft/effectcraft/apps/effectcraft-cli/src/main.rs:892`,
   `craft/soundcraft/apps/soundcraft-cli/src/args.rs:58`, et l'outil
   `command_run` est décrit dans
   `craft/filmcraft/crates/automation/src/server.rs:371,677`.
   Si ces CLI partent telles quelles dans l'installeur, n'importe
   quelle IA locale peut contourner scopes, allowlist et approbation
   YourCut en lançant `filmcraft-cli mcp`. Décision requise avant
   public : retirer/désactiver la sous-commande `mcp` (et `--bridge`)
   des CLI livrées, ou la gater derrière le même modèle
   scopes+approbation. Idem à vérifier pour les `control_server`
   des apps GUI (loopback + token d'après
   `craft/effectcraft/apps/effectcraft/src/control_server.rs:35`,
   `craft/soundcraft/apps/soundcraft/src/control_server.rs:76` :
   jamais actifs sans `--control`/token, à prouver sur binaire livré).
2. **`THIRD-PARTY.md` absent, audit dépendances non fait.**
   `LICENSES/README.md` l'exige avant la première release
   (`cargo about`, jamais édité à la main) ainsi qu'un audit
   cargo-deny avec blocage copyleft à chaque release ; aucun des
   deux n'existe dans l'arbre (`THIRD-PARTY.md`, `deny.toml`,
   `about.toml` introuvables). Les dépendances Rust des 3 apps
   Craft (3 `Cargo.lock`) n'ont donc pas de preuve licence/vulnérabilité
   (points 22/27 du skill). Bloquant licence avant binaire public.
3. **Relecture juridique de la licence YourCut non faite.**
   `LICENSES/README.md` la déclare « requise avant distribution
   publique ». Points à trancher par un juriste : coexistence
   vente interdite (couche 2) / droits MIT-Apache sur la base Craft
   (carve-out en tête de `LICENSE`, honnête et nécessaire),
   `LicenseRef-YourCut-Permanent-No-Sale` dans
   `packaging/identity.json:11` et les métadonnées Linux,
   moteurs GPL/LGPL (MLT, FFmpeg selon build, Kdenlive, Natron,
   Blender, Ardour, OBS, Whisper) appelés en processus séparés :
   aucun binaire tiers n'est versionné aujourd'hui (vérifié : aucun
   `.exe/.dll/.so/.dylib`, aucun poids de modèle), donc l'obligation
   naîtra au packaging qui les embarquera — sources correspondantes
   et notices à prévoir à ce moment-là, pas après.

### P1 — bloquent le branchement écriture / MCP distant, pas la lecture locale

4. **L'adaptateur ne re-prouve pas l'approbation humaine.**
   `craft_adapter.py:_revalidate` reconstruit l'appel avec
   `approved=True, enhanced_approval=True` en dur : il re-vérifie
   allowlist/paramètres/cohérence, mais l'attestation du plan exact
   reste celle de l'appelant. Aujourd'hui aucun code de production
   n'appelle `CraftAdapter` (grep : seulement sa définition et ses
   tests) et le serveur MCP refuse toute écriture
   (`server.py:_call_write` → `plan_not_approved` même avec hash bien
   formé). Avant de brancher l'écriture : l'unique appelant doit
   être la couche plan après approbation explicite, avec test qui
   prouve qu'un `CraftCall` forgé sans plan approuvé est refusé
   à l'exécution, pas seulement à la construction.
5. **Confinement couche 2 absent côté moteurs Craft.** Les CLI
   `exec`/`run` n'acceptent pas les racines d'automation (seul leur
   mode `mcp` les prend, écarté) : le confinement est appliqué par
   l'adaptateur avant lancement, avec course TOCTOU théorique contre
   un autre programme local (`craft_adapter.py:44-58`, limite
   assumée et documentée). À fermer (racines dans `exec`/`run`)
   avant d'exposer l'écriture à une IA non supervisée.
6. **Environnement hérité par certains moteurs.** `craft_adapter`,
   `previews`, `qa/runner` et Blender expurgent l'environnement ;
   en revanche FFmpeg (`engines/ffmpeg/engine.py:70,82`), scènes
   (`engines/scenes/engine.py:84,116,137`), silences
   (`engines/silences/engine.py:122`) lancent `subprocess.run` sans
   `env=` (héritage complet, jetons inclus) et MLT copie tout
   `os.environ` (`engines/mlt/runner.py:101`). Pas d'exposition
   prouvée (argv en tableau, pas de shell), mais incohérent avec la
   règle « aucun jeton hérité » : aligner sur l'env minimal avant
   public. Idem `stdin` non fermé sur ces moteurs (l'adaptateur et
   les previews ferment, eux).
7. **Sorties d'erreur moteurs partiellement brutes.** FFmpeg/scènes
   renvoient la queue de `stderr` dans l'exception
   (`ffmpeg/engine.py:85-86`, `scenes/engine.py:89`) : chemins
   locaux possibles vers l'appelant. L'adaptateur et `read_tools`
   expurgent (`<confined>`, clés path/secret retirées) ; aligner
   les moteurs avant de brancher leurs erreurs sur le MCP.

### P2 — durcissement / hygiène

8. Plafond de sortie de l'adaptateur appliqué après lecture complète
   par `communicate` : un moteur qui inonde stdout n'est arrêté que
   par le timeout (`craft_adapter.py:59-61`, documenté).
9. `yourcut/mcp/server.py` : `--root` défaut `.` (ou `$YOURCUT_ROOT`)
   et scope via `$YOURCUT_MCP_SCOPES` — configuration locale de
   l'utilisateur, acceptable en stdio, mais le guide d'installation
   public doit imposer un dossier de bundles dédié, jamais le home.
10. Polices OFL : 16 fichiers `.ttf` versionnés, textes OFL présents
    dans `LICENSES/` ; ne pas vendre les polices seules, ne pas
    renommer Noto Sans SC (nom réservé « Source »,
    `LICENSES/README.md`). Vérifié présent, pas d'action sauf
    packaging.
11. `craft/craft-libs-NOTICE.txt` manquant tant que craft-libs n'est
    qu'une dépendance épinglée (`LICENSES/README.md`) : à ajouter
    dès son import, avec `THIRD-PARTY.md` (P0-2).

## Ce qui est prouvé bon (preuves)

- **MCP YourCut : stdio uniquement, aucun réseau.** `server.py`
  n'importe ni socket ni HTTP, borne 1 Mio/message, JSON-RPC strict,
  `initialize` requis, scopes fixés au lancement (défaut lecture
  seule, scope inconnu = échec de lancement, champ `scopes` du
  client ignoré), `tools/list` filtré **et** `tools/call` re-vérifié,
  écritures toutes refusées (scope → arguments interdits
  `approved/path/command/shell/url/filtergraph` → plan → refus final).
- **Scopes fail-closed.** `scopes.py` : 34 outils classés, outil
  `yourcut.*` inconnu refusé, descripteur qui rétrograde une
  écriture en lecture masqué, `quantum:full` ne vaut jamais
  approbation, consentement jamais au-delà du demandé.
- **`command_run` jamais exposé par YourCut.** Interdit en dur à
  trois couches indépendantes : catalogue niveau 0
  (`core/catalog.py:147`, insensible casse/séparateurs, familles
  `ui/script/prefs/shortcuts/plugin`, segments download/upload/
  publish/import…), sémantique (`core/semantic.py:64`,
  `policy.raw_command_run` doit valoir `false`, un TOML modifié ne
  peut pas le rouvrir), serveur MCP (arguments interdits ci-dessus).
  Paramètres dangereux (`path`, `force`, `deleteFiles`, `overwrite`,
  tout `*path`) jamais transmissibles par l'appelant, y compris
  imbriqués.
- **Adaptateur Craft : argv tableau, `shell=False`, stdin fermé,
  timeout dur + kill du groupe, binaire absolu au nom exact hors
  racines d'écriture, confinement racines + symlinks, env expurgé
  (aucun `FILMCRAFT_CONTROL_TOKEN` hérité), sorties bornées et
  chemins expurgés.** Aucun `shell=True`/`os.system` dans `yourcut/`
  hors tests (grep).
- **Lecture confinée.** `core/read_tools.py` : chemins résolus dans
  le bundle, absolus/`..`/symlinks sortants refusés, clés
  path/url/token/secret/password retirées récursivement des
  sorties, pagination bornée.
- **Secrets : aucun trouvé.** Aucun `.env`/clé/credentials versionné
  (seul `yourcut/engines/obs/.env.example`, mot de passe vide),
  `.gitignore` couvre `.env*` (sauf example), `*.pem/*.key/*.p12/
  *.pfx/*.token`, `credentials.json`, `service-account*.json`,
  modèles ; grep motifs (clés `sk-`, `ghp_`, `github_pat_`, `AKIA`,
  clés privées PEM) : rien hors `craft/`, et dans `craft/` uniquement
  des faux positifs (noms de fixtures `…-masks…`, préfixes de
  dossiers temporaires). Historique git (21 commits) : aucun fichier
  secret jamais versionné. Mot de passe OBS uniquement via
  l'environnement, jamais stocké/journalisé, loopback par défaut,
  distant en clair refusé sans double opt-in
  (`engines/obs/client.py:69-115`). Publication export liée à un
  événement d'approbation journalisé + hash comparé en temps
  constant (`export/publish.py:207-232`).
- **Licences couches 1-2 en ordre dans l'arbre.** `LICENSE` avec
  carve-out Craft, `NOTICE` composite, textes Apache-2.0 + 3 MIT +
  5 OFL + notices/attributions amont dans `LICENSES/`, notices et
  `UPSTREAM.md` par app, modifications listées
  (`docs/MODIFICATIONS-CRAFT.md`, Apache-2.0 §4b), marques ArtCraft
  hors branding, staging Linux qui refuse un tarball sans licences
  (`scripts/stage-linux-tarball.sh:184-194`).
- **Tests ciblés verts à l'audit** :
  `python3 -m unittest yourcut.mcp.test_scopes
  yourcut.mcp.tests.test_server yourcut.mcp.tests.test_craft_adapter`
  → 76 tests OK (2026-12-21).

## Points du skill : état sur ce périmètre

| # | Point | État |
|---|-------|------|
| 1 | Clés hors code client | ✅ aucune clé ; OBS par env |
| 2 | `.env` non versionné, gitignore | ✅ prouvé ci-dessus |
| 3 | Historique scanné | ⚠️ grep motifs + noms de fichiers seulement ; pas de gitleaks/trufflehog installé — à lancer avant public |
| 4 | Secrets dans logs/erreurs | ✅ MCP/OBS/adaptateur ; ⚠️ stderr moteurs (P1-7) |
| 5-10 | Auth/comptes/admin/IDOR | ⚠️ hors périmètre : pas de compte ni de serveur réseau YourCut ; scopes MCP = équivalent local, prouvés. Le futur MCP Quantum distant devra re-prouver 5-10 côté auth |
| 11-16 | BDD/injections/XSS/uploads/CSRF | ⚠️ pas de BDD web ni de formulaire ; entrées MCP validées (schémas fermés, arguments inconnus refusés) ✅ sur ce périmètre |
| 17-20 | HTTPS/headers/CORS/rate-limit | ⚠️ sans objet en stdio local ; OBS distant TLS opt-in. À re-auditer si transport réseau un jour |
| 21 | Debug/erreurs génériques | ✅ erreurs MCP génériques, pas de stack ni chemin vers le client |
| 22 | Dépendances auditées | ❌ P0-2 (pas de cargo-deny/audit prouvé) |
| 23-25 | Paiements/quotas | ⚠️ sans objet (aucun paiement, aucune clé IA serveur) |
| 26 | Données perso minimales | ✅ local, aucun envoi ; suppression = fichiers utilisateur |
| 27 | Mentions/licences | ❌ P0-2/P0-3 avant distribution |

## Non vérifié (explicite)

- Binaires réellement livrés (aucun installeur audité ici) : modes
  `mcp`/`--bridge`/`--control` des apps Craft sur binaire compilé,
  signatures, contenu du staging au-delà des scripts.
- Scan secrets professionnel (gitleaks/trufflehog) et audit
  vulnérabilités des dépendances Rust/Python.
- Surfaces hors périmètre demandé : web (`yourcut/web/` non commité),
  catalogues, moteurs voix/captions/shorts/templates en détail,
  GUI Craft (parsing de projets hostiles, plugins — `plugins/index.json`
  est vide, aucun plugin livré).
- Comportement sur appareil réel de Nlox.

## Ordre de fermeture recommandé

1. P0-1 : décider et prouver la neutralisation du MCP Craft livré.
2. P0-2 : `cargo about` → `THIRD-PARTY.md` + cargo-deny en CI.
3. P0-3 : relecture juriste licence + plan moteurs GPL au packaging.
4. P1-4/5 avant tout branchement écriture ; P1-6/7 alignement env/erreurs.
5. Scan gitleaks sur tout l'historique, puis ré-audit sur l'arbre commité.
