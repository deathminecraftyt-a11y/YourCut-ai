# G0 — Baseline sécurité (re-vérification avant correctifs)

Instantané : 2026-12-21 ~15:56 CET. Zone exclusive de cette tranche :
ce fichier. Tout le reste lu en lecture seule, aucun code touché,
aucun commit, aucun déploiement MCP. Référence relue :
`docs/catalogue/integration-g-securite.md` (instantané ~15:52 CET) et
skill `vibe-coding-security-audit` (27 points : preuve fichier:ligne
ou sortie de commande, jamais déclarer « sécurisé », aucun secret
affiché — aucun secret rencontré ni affiché ici).

État de l'arbre au moment de la mesure : HEAD `1709a71`, arbre de
travail **sale, 257 entrées** `git status --porcelain` (agents
parallèles). Cette baseline décrit donc l'arbre de travail, pas HEAD
seul ; re-vérifier au début de chaque lot (règle G0 du plan).

## 1. Oracles P0 relancés — résultats exacts

Commandes exactes exécutées depuis `~/workspace/YourCut-ai`
(préfixe `PYTHONDONTWRITEBYTECODE=1` ajouté pour rester en lecture
seule, aucun `__pycache__` écrit par cette tranche) :

```text
$ PYTHONDONTWRITEBYTECODE=1 python3 -m unittest yourcut.catalogue.p0_mcp.test_policy
........................
----------------------------------------------------------------------
Ran 24 tests in 0.005s
OK            (exit 0)

$ PYTHONDONTWRITEBYTECODE=1 python3 -m unittest yourcut.catalogue.p0_approbation.test_approval
................
----------------------------------------------------------------------
Ran 16 tests in 0.025s
OK            (exit 0)

$ PYTHONDONTWRITEBYTECODE=1 python3 -m unittest yourcut.catalogue.p0_mlt.test_policy
...................................
----------------------------------------------------------------------
Ran 35 tests in 0.267s
OK            (exit 0)

$ PYTHONDONTWRITEBYTECODE=1 python3 -m unittest yourcut.catalogue.p0_voix.test_consentement
...........................
----------------------------------------------------------------------
Ran 27 tests in 6.480s
OK            (exit 0)
```

Total : **102 tests, 24/16/35/27, conformes aux compteurs attendus**
du plan (§2.2). Aucun écart : les oracles n'ont pas bougé depuis
l'instantané de 15:52. Rappel du plan : les oracles sont la
spécification exécutable, pas une preuve que le code de production
est fermé.

Non relancé dans cette tranche (hors périmètre demandé, à faire
avant G1–G5) : les suites baseline du §2.4 du plan
(`yourcut/mcp/tests`, `export/tests`, `engines/tests`,
`engines/mlt/tests`, `engines/voice/tests`, `core/tests`,
`cargo test` des 3 crates automation). ⚠️ Non vérifié ici.

## 2. Chemins cités dans `integration-g-securite.md` — existence

Méthode : extraction des chemins entre backticks, expansion des
accolades `{a,b,c}`, résolution des abréviations par leur préfixe de
contexte (`filmcraft/…` → `craft/filmcraft/…`, `engines/…` →
`yourcut/engines/…`, fichiers nus → dossier de la ligne), puis test
d'existence un par un.

**Verdict : tous les chemins cités existent**, à deux exceptions
près, qui sont les deux modules explicitement **proposés/nouveaux**
du plan (absence attendue, pas une erreur du plan) :

- ❌ absent (proposé G2a.1) : `yourcut/mcp/approval_assertion.py`
- ❌ absent (proposé G3.1) : `yourcut/core/ed25519.py`

Motifs génériques résolus et vérifiés par instance :
`craft/<app>/` et `craft/<app>/apps/<app>/src/` existent pour
filmcraft/effectcraft/soundcraft ; `craft/<app>/Cargo.toml` existe
pour les 3 apps. Mentions sans chemin précis (rien à tester) :
magasin `jti` (G2a.2, emplacement à choisir), générateur de table
(G4a.2, `scripts/` ou module core), surface UI de collecte du
consentement (G3.7, à désigner). Note : pas de dossier
`craft/filmcraft/crates/automation/tests/` ; les tests FilmCraft
automation vivent en `src/server/tests.rs` (existe).

Détail vérifié OK, par lot :

- Sources/oracles : `docs/catalogue/p0-deux-chemins-mcp.md`,
  `p0-approbation-auth.md`, `p0-mlt-processus.md`,
  `p0-consentement-voix.md` ; `yourcut/catalogue/p0_mcp/policy.py`,
  `p0_approbation/approval.py`, `p0_mlt/policy.py`,
  `p0_voix/consentement.py` (+ les 4 `test_*.py` des oracles) ;
  `docs/securite-command-run.md` (§8 et §10 présents, voir §3).
- G0/G1 : `yourcut/mcp/tests`, `yourcut/export/tests`,
  `yourcut/engines/tests`, `yourcut/engines/mlt/tests`,
  `yourcut/engines/voice/tests`, `yourcut/core/tests`,
  `packaging/`, `scripts/`, `.github/`, `craft/` ;
  `yourcut/engines/_proc.py`,
  `yourcut/engines/tests/test_proc_bounds.py`,
  `yourcut/engines/mlt/runner.py`, `interchange.py`,
  `tests/test_mlt_security.py`, `tests/test_mlt_interchange.py`,
  `yourcut/engines/mlt/README.md` ;
  `yourcut/engines/{ffmpeg,scenes,silences,blender}/engine.py` ;
  `yourcut/mcp/craft_adapter.py`, `previews.py`, `system_vault.py`,
  `yourcut/qa/runner.py` ;
  `yourcut/mcp/tests/test_craft_adapter.py`, `test_previews.py`,
  `test_system_vault.py`.
- G2 : `yourcut/core/journal.py`, `yourcut/mcp/write_path.py`,
  `yourcut/export/publish.py`, `yourcut/mcp/agent_loop.py`,
  `approve.py`, `scopes.py`, `guard.py` ;
  `yourcut/mcp/tests/test_write_path.py`, `test_agent_loop.py`,
  `test_agent_loop_security.py`,
  `yourcut/export/tests/test_export.py` ;
  `yourcut/connexion/` (`service.py`, `modele.py`),
  `yourcut/quantum_connection/contract.py`.
- G3 : `yourcut/engines/voice/consent.py`, `consent.schema.json`,
  `engine.py`, `types.py`, `catalog.py` ;
  `yourcut/engines/voice/tests/test_consent_signature.py`,
  `test_voice_engine.py` ; `yourcut/connexion/service.py`.
- G4 : `yourcut/core/semantic.toml`, `rules.toml`, `semantic.py`,
  `yourcut/core/tests/test_semantic.py`, `test_securite.py` ;
  FilmCraft `crates/automation/src/{server,lib,bridge,live,long_job}.rs`,
  `apps/filmcraft-cli/src/{main,args,probe}.rs`,
  `apps/filmcraft-cli/tests/` ;
  EffectCraft `crates/automation/src/{server,tools,backend,lib,bridge,long_job,confine,control_token,agents}.rs`,
  `apps/effectcraft-cli/src/main.rs` (+ `tests/`,
  `crates/automation/tests/`) ;
  SoundCraft `crates/automation/src/{mcp,lib,profile,agents,args,control_token}.rs`,
  `apps/soundcraft-cli/src/{args,app,mcp,main}.rs` (+ `tests/`,
  `crates/automation/tests/`).
- G5 : `packaging/identity.json`,
  `packaging/flatpak/io.github.deathminecraftyt_a11y.YourCut.yml`,
  `packaging/linux/nfpm.yaml`, `packaging/macos/build-dmg.sh`,
  `packaging/windows/yourcut.wxs`, `build-installer.ps1`,
  `scripts/stage-linux-tarball.sh`, `scripts/validate-packaging.sh`,
  `packaging/validate.py`,
  `.github/workflows/{packaging,release-test,ci-yourcut}.yml`,
  `scripts/test-stage-linux-tarball.sh`,
  `packaging/macos/test-build-dmg.sh`,
  `packaging/windows/test-build-installer.ps1`.
- G6 : `docs/guide-ia/06-yourcut-montage.md`, `docs/connexion/`,
  `docs/connexion-quantum.md`, `README.md`, `yourcut/mcp/README.md`,
  `docs/securite-command-run.md`.

## 3. Déjà corrigé (partiel) vs ouvert — preuves ciblées

Contrôles par grep ciblé sur les marqueurs du plan, pas un audit
complet. Aucun des 4 P0 n'est fermé ; plusieurs sous-parties sont
déjà en place et ne doivent pas être refaites.

### G4 — Contournements CLI/MCP Craft : partiellement corrigé, ouvert

- ✅ Déjà là : gate opt-in P1 décrit et implémenté —
  `docs/securite-command-run.md` §10 (brut désactivé par défaut,
  retiré de `tools/list`, rejeté à `tools/call`) ; opt-in lu dans
  `craft/filmcraft/crates/automation/src/server.rs:57`,
  `craft/effectcraft/crates/automation/src/backend.rs:14`,
  `craft/soundcraft/crates/automation/src/mcp.rs:40` ; 2 tests CLI
  posent l'opt-in (`filmcraft-cli/tests/it/workflows.rs:105`,
  `soundcraft-cli/tests/it/cli.rs:16`), comme annoncé au §2.3.
- ✅ Reconfirmé : `grep -rn YOURCUT_CRAFT_RAW_COMMANDS packaging/
  scripts/ .github/` → **0 occurrence**. Le packaging ne pose
  jamais l'opt-in.
- ❌ Ouvert (raison d'être de G4) : l'opt-in env posable par le
  lanceur existe toujours dans les 3 crates ; outils typés mutants,
  CLI `exec`/`run`/`script`, canal GUI et API bibliothèque restent
  hors gate (limites écrites au §10 du doc sécurité lui-même).

### G1 — Confinement processus : partiellement corrigé, ouvert

- ✅ Déjà là : `yourcut/engines/_proc.py` fournit `run_bounded`
  (drain en streaming avec caps, kill de groupe) et `minimal_env`
  (allowlist, hooks chargeur refusés dans `env_extra`) ;
  `yourcut/qa/runner.py:7,26` passe déjà par `run_bounded` (G1.10 :
  rien à changer si prouvé par ses tests) ;
  `yourcut/mcp/previews.py:356` plafonne déjà le timeout à 3600 s ;
  `yourcut/mcp/system_vault.py` passe déjà le secret par stdin,
  jamais en argv.
- ❌ Ouvert : validation timeout/caps de `_proc.py:112-115` =
  `<= 0` seulement — `NaN`, `inf`, `> 3600`, booléen non refusés là
  (trou P0-2 toujours présent) ; `yourcut/engines/mlt/runner.py:95`
  et `:195` utilisent toujours `subprocess.run(capture_output=True)`
  hors lanceur borné ; `yourcut/engines/mlt/interchange.py:118`
  refuse une **denylist** d'extensions playlist, pas l'allowlist
  média de l'oracle ; `yourcut/mcp/craft_adapter.py:430` capture
  toujours par `communicate()` (plafond après capture) ;
  `previews.py:362-365` capture par `subprocess.run` + PIPE sans
  drain borné ni `-protocol_whitelist` visible au grep ;
  `system_vault.py` `_default_runner` : `capture_output=True` sans
  `env=` → environnement hérité complet.

### G2 — Approbation authentifiée : fail-closed déjà là, ouvert

- ✅ Déjà là : chemin fail-closed — `approval_unverified` présent
  (`yourcut/mcp/write_path.py:322,861-905`,
  `yourcut/export/publish.py:179-375`) ; un `approver_id`
  déclaratif seul n'est pas accepté comme preuve.
- ❌ Ouvert : `yourcut/mcp/approval_assertion.py` absent, aucun
  `verify_approval`/assertion EdDSA en production (grep vide hors
  `_verify_approval_proof` HMAC existant) ;
  `mint_approval_proof` toujours dans le code accessible
  (`write_path.py:327`, `publish.py:184`) ;
  identité déclarative toujours câblée :
  `local_approver_id()` + `getpass.getuser()`
  (`yourcut/mcp/agent_loop.py:123,132`, usages `:342,397,912,1037`).

### G3 — Consentement voix v3 : v2 signé déjà là, ouvert

- ✅ Déjà là : consentement v2 signé consommé par le moteur
  (`yourcut/engines/voice/consent.py:47` `SCHEMA =
  "yourcut.voice-consent/2"`, refus typé `consent_unauthenticated`
  `:614`).
- ❌ Ouvert : pas de v3 — schéma toujours
  `"const": "yourcut.voice-consent/2"`
  (`consent.schema.json:75-77`), `signed_name` toujours requis
  (`consent.py:418-421`, `consent.schema.json:114,149`), legacy
  `/1` toujours défini (`consent.py:48`), aucun
  `quantum_account_id`/`analyser_document`/`CleCompte` dans
  `consent.py`/`engine.py`/schéma (grep vide) ;
  `yourcut/core/ed25519.py` absent.

### G5/G6/G7

- ❌ G5 ouvert : les 3 CLI toujours déclarées produit dans
  `packaging/identity.json:34,42,50`
  (`yourcut-montage-cli`, `yourcut-effets-cli`, `yourcut-audio-cli`).
  ✅ Le packaging ne pose pas l'opt-in brut (grep 0, ci-dessus).
- ⚠️ G6 non audité ici : les fichiers existent (§2), leur contenu
  (garantie bornée, aucune voie Craft présentée aux IA) n'a pas été
  relu dans cette tranche.
- ⚠️ G7 / grille 27 points : non fait. Points engagés par les 4 P0
  selon le plan : 1/4, 5/9/10, 13/15, 20, 26/27 — tous ❌ ouverts
  au sens ci-dessus tant que G1–G5 ne sont pas prouvés ; les autres
  points (HTTPS, headers, CORS, paiements…) restent ⚠️ à auditer
  sur les surfaces web/serveur avant toute annonce publique.

## 4. Non-vérifié (explicite)

- Suites baseline §2.4 du plan et `cargo test` : non relancés ici.
- Binaires release (G4/G5), `melt` réel, Windows/macOS réels,
  serveur Quantum (G2b) : non exercés, comme dans le plan (§12).
- Contenu des docs G6, canal GUI et API bibliothèque Craft au-delà
  des marqueurs grep ci-dessus.
- L'arbre bouge (257 entrées sales) : tout numéro de ligne ci-dessus
  vaut à l'instantané et doit être re-vérifié avant chaque lot.
