# Tâche 11c — Audit secrets de contenu avant push (2026-12-21 ~20:07 CET)

Aucun commit, aucun push. Aucune valeur de secret lue dans un rapport, affichée ou
copiée : sorties limitées à fichier / règle / compte / classification.

## Verdict
- **Aucun secret haute confiance dans l'arbre versionnable** (suivi + modifié + non suivi).
- **Risque réel unique : 14 fichiers `.token` locaux dans `.tmp-tests/`** (voir §4),
  déjà ignorés par `.gitignore:62` (tâche 11b), 0 suivi — à ne jamais forcer dans un
  commit, suppression locale après accord de Nlox.
- 14 hits basse confiance, tous triés en faux positifs probables de tests (§3).

## 1. Outil et périmètre (preuves)
- `gitleaks`, `trufflehog`, `detect-secrets`, `semgrep` : **absents** de la machine
  (`command -v` vide) ; seul `rg` disponible → scan motifs redacted sûr, aucune
  installation (pas de réseau/achat pour un audit lecture seule).
- Méthode : `rg -c` par règle (comptes par fichier, jamais le contenu), `--hidden`
  (couvre `.github/`), exclusions `.git/`, `**/target/`, `node_modules/`, caches.
  Binaires ignorés par rg (détection NUL). Triage des hits par script Python ne
  sortant que longueur/charset/mot-placeholder, jamais la valeur.
- Périmètre mesuré : **6 176 fichiers** (`rg --files --hidden`), dont 4 533 suivis
  et ~1 623 non suivis au moment de la mesure (dérive multi-agents, re-mesurer
  avant `git add`). Fichiers suivis mais ignorés : **0** (`git ls-files -ci`) →
  aucun trou de couverture par le `.gitignore`.
- Bonus : diff des **4 commits locaux en avance** sur `origin/main` scanné
  (règles haute confiance, comptes seuls) : **0 hit**.
- `.tmp-tests/` (ignoré, 43 fichiers, a grossi depuis 11b) scanné séparément en
  `--no-ignore` avec les mêmes 15 règles : **0 hit de contenu** (mais §4).
- Noms de fichiers : aucun `.env` réel (seul `yourcut/engines/obs/.env.example`),
  aucun `.pem/.key/.p12/.pfx/id_rsa/credentials*` hors `.cache/` (caches venv et
  checkouts cargo tiers, hors périmètre) et les `.token` de `.tmp-tests/`.

## 2. Règles haute confiance : 0 hit partout
Chacune testée individuellement sur tout l'arbre (rc=1 = aucun match) :
`private-key-header`, `aws-access-key` (AKIA/ASIA), `github-token` (ghp_/github_pat_),
`openai-key` (sk-/sk-proj-), `anthropic-key` (sk-ant-), `google-api-key` (AIza),
`google-oauth` (ya29.), `slack-token` (xox*), `stripe-live` (sk_live/rk_live),
`gitlab-token` (glpat-), `npm-token`, `jwt` (eyJ…eyJ…), `bearer-long`.
Batch supplémentaire (0 hit) : SendGrid `SG.`, `AGE-SECRET-KEY`, `pypi-AgEI`,
`dckr_pat_`, `lin_api_`, Vault `hvs.`, bot Telegram.

## 3. Hits basse confiance triés (fichier / règle / compte = 1 chacun)

### url-password — 5 fichiers, faux positifs confirmés par structure
Identifiant et mot de passe de longueur 4, faible diversité, mot placeholder,
hôte example/test/localhost (4/5) — URLs de test, pas des identifiants réels :
- `yourcut/catalogue/assets_libres_gate_sim/tests/test_gate.py` (non suivi, https)
- `yourcut/catalogue/agent_126/test_hardware_compat.py` (non suivi, smb, hôte non-placeholder mais user/pass placeholder len=4)
- `yourcut/mcp/tests/test_relay.py` (**modifié**, https)
- `craft/filmcraft/crates/engine/tests/marker_properties.rs` (suivi propre, https)
- `craft/filmcraft/crates/project/src/marker_url.rs` (suivi propre, https — code de parsing d'URL, exemple en doc/test)

### generic-assignment — 9 fichiers, clé `secret`, valeurs de test
7 contiennent un mot placeholder (test/example/fake/…) :
- `yourcut/catalogue/journal_tool_field_sim/tests/test_journal_tool_field.py` (non suivi, len=32)
- `yourcut/catalogue/proof_inbox_sim/tests/test_proof_inbox_sim.py` (non suivi, len=29)
- `yourcut/catalogue/asset_organization_qc_sim/test_asset_organization_qc_sim.py` (non suivi, len=19)
- `yourcut/catalogue/voiceover_timing_qc_sim/tests/test_voiceover_timing_qc.py` (non suivi, len=57)
- `yourcut/catalogue/journal_audit_sim/tests/test_journal.py` (non suivi, len=37)
- `docs/mcp-quantum-yourcut-staged.patch` (non suivi, len=38)
- `docs/mcp-quantum-yourcut-preparation.patch` (suivi propre, len=38)

2 sans mot placeholder mais structure de phrase de test (alphabétique, 0 chiffre,
entropie 3,3–3,7, fichiers de test catalogue) — **probables faux positifs, à
confirmer visuellement par le coordinateur avant tout commit du catalogue** :
- `yourcut/catalogue/chapter_qc_sim/tests/test_chapter_qc.py` (non suivi, len=20)
- `yourcut/catalogue/hook_analysis_sim/tests/test_hook_analysis_sim.py` (non suivi, len=17)

## 4. Risque réel : jetons locaux dans `.tmp-tests/` (ignorés, non suivis)
- **14 fichiers `*.token`** (10 × 64 o, 4 × 65 o — tailles seulement, contenu
  jamais lu) dans des dossiers `effectcraft-agents-*`, plus 10
  `agent-connection.json` dont les clés sont `app/pid/port/tokenFile/version`
  (le jeton est dans le fichier `.token`, pas dans le JSON).
- Protections prouvées : `git check-ignore -v` → `.gitignore:62:.tmp-tests/` ;
  `git status --porcelain -- .tmp-tests` = 0 ligne ; `git ls-files .tmp-tests` = 0.
- Risque résiduel : un `git add -f` ou un commit fait depuis un autre clone sans
  le `.gitignore` 11b (encore non commité) embarquerait des jetons d'agent locaux.
  → Commit `.gitignore` en premier (plan tâche 11), jamais de `git add -A/-f`,
  suppression locale de `.tmp-tests/` après accord de Nlox (inchangé depuis 11b).

## Limites / non vérifié
- Pas de gitleaks : pas de règles communautaires complètes ni d'entropie de Shannon
  généralisée ; un secret au format inconnu, sans nom de clé évocateur, échapperait
  à ce scan. Recommandation : ajouter gitleaks en CI (gratuit, action officielle)
  avant le premier push public de la série, en complément, pas en remplacement.
- Historique Git ancien (avant les 4 commits en avance) non scanné : déjà poussé,
  hors « avant push » ; un scan d'historique gitleaks trancherait.
- Binaires (PNG, ico, wasm…) non scannés en contenu ; seuls leurs noms l'ont été.
- Arbre en dérive (agents parallèles) : comptes à re-mesurer au moment des commits.
