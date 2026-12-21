# Prototype `crypto_copies_gate_sim` — garde copies crypto + quarantaine

Date : 2026-12-21. Zone exclusive : `yourcut/catalogue/crypto_copies_gate_sim/`
+ ce fichier. **Aucun code produit modifié, aucune copie modifiée, aucun
câblage, aucun commit/push.** Sources lecture seule :
`docs/catalogue/audit-consent-crypto.md` (4 copies, seule v2 décode
strictement, §5.5 gardes), `docs/catalogue/ed25519-core-sim.md` (5e copie
verify-only), balayage de l'arbre ci-dessous.

## Ce que fait la garde (AST, pas grep)

`gate.scan(root)` parse `yourcut/**/*.py` (882 fichiers au 2026-12-21) et
détecte par AST — mentions en docstring/chaînes ignorées, alias d'import
résolus (`import hmac as _hmac`, `from hmac import new`,
`getattr(hmac, "new")`, `__import__("hmac")`) :

- `ed25519-copy` : ≥2 primitives définies (`_xrecover`, `_scalarmult`,
  `_decode_point`, … y compris par lambda), ou constante de courbe
  (`2**255-19`, `L`, `By`) + ≥1 primitive — une copie renommée ne passe pas
  en silence ;
- `ed25519-mint` : définition d'un signataire/dérivation de clé
  (`_ed25519_sign`, `sign_consent`, `_signer_ed25519`, fixtures
  `mint_*_proof`… ; noms génériques `_sign`/`_keypair` seulement avec
  contexte Ed25519 — le `_sign` d'icônes web n'est pas un faux positif) ;
- `hmac-mint` : appel `hmac.new`/`hmac.digest` résolu (mint et verify
  partagent l'appel : capacité, pas intention). `compare_digest` seul ne
  signale rien.

Classification par zone, jamais auto-déclarée : `produit` (hors catalogue),
`prototype` (catalogue), `test-only` (`tests/`, ou `test_*.py`/
`fixtures_test_only.py` sous catalogue seulement — un `test_*.py` produit
ne blanchit pas un mint), `quarantaine` (registre uniquement).

Fail-closed, violations triées au format `CODE chemin détail` :

| Code | Déclencheur |
|---|---|
| `undeclared` | copie/mint hors tests absent du registre `REGISTRY` |
| `capability-drift` | capacités trouvées ≠ déclarées (gain **ou** perte) |
| `declared-missing` | fichier déclaré absent |
| `classification` | classification déclarée ≠ zone (mensonge de registre) |
| `ed25519-mint-forbidden` | mint Ed25519 hors produit/quarantaine/tests, **ou sous `yourcut/mcp/`** — même déclaré, non négociable par registre (G3) |
| `quarantine-import` | import (absolu, relatif, `importlib.import_module`, `__import__` littéral) d'un module en quarantaine hors tests et hors son propre paquet |
| `stale-exception` | exception quarantaine devenue inutile |
| `unparseable` / `symlink` / `missing-scope` | fichier illisible/non parsable, lien symbolique, périmètre absent |

Sortie exacte déterministe : lignes `chemin|classification|capacités`
triées, `EXCEPTION …`, `VIOLATION …`, `RESULT OK|FAIL findings=N
violations=M` ; `render_json()` canonique (`sort_keys`). Aucune horloge.

## Inventaire réel (2026-12-21, arbre partagé en mouvement)

```text
yourcut/catalogue/agent_121/security.py|prototype|hmac-mint
yourcut/catalogue/approval_cas_sim/store.py|prototype|hmac-mint
yourcut/catalogue/approval_verifier/tests/fixtures_test_only.py|test-only|ed25519-mint
yourcut/catalogue/approval_verifier/verifier.py|quarantaine|ed25519-copy
yourcut/catalogue/approval_verifier_v2/tests/fixtures_test_only.py|test-only|ed25519-mint
yourcut/catalogue/approval_verifier_v2/verifier.py|prototype|ed25519-copy
yourcut/catalogue/ed25519_core_sim/core.py|prototype|ed25519-copy
yourcut/catalogue/ed25519_core_sim/tests/fixtures_test_only.py|test-only|ed25519-mint
yourcut/catalogue/jti_burned_status/store.py|prototype|hmac-mint
yourcut/catalogue/jti_store_v2/store.py|prototype|hmac-mint
yourcut/catalogue/p0_approbation/test_approval.py|test-only|hmac-mint
yourcut/catalogue/p0_voix/consentement.py|quarantaine|ed25519-copy,ed25519-mint,hmac-mint
yourcut/catalogue/plan_expire_sim/test_sim.py|test-only|hmac-mint
yourcut/catalogue/template_render_sim/job_contract.py|prototype|hmac-mint
yourcut/engines/voice/consent.py|produit|ed25519-copy,ed25519-mint,hmac-mint
yourcut/export/publish.py|produit|hmac-mint
yourcut/mcp/approval.py|produit|ed25519-copy,ed25519-mint
yourcut/mcp/write_path.py|produit|hmac-mint
EXCEPTION quarantine-import yourcut/catalogue/agent_loop_approval_sim/simulateur.py (prototype antérieur à v2, migration en attente)
EXCEPTION quarantine-import yourcut/catalogue/approval_chain_sim/chain.py (prototype antérieur à v2, migration en attente)
EXCEPTION quarantine-import yourcut/catalogue/claim_send_sim/claim.py (prototype antérieur à v2, migration en attente)
RESULT OK findings=18 violations=0
```

Preuve en conditions réelles : `template_render_sim/job_contract.py`
(mint HMAC, autre agent) est apparu pendant cette tâche ; la garde l'a
signalé `undeclared` avant déclaration au registre. Lecture : 5 copies Ed25519 (1 produit consent, 2 prototypes verify-only
v2 + core_sim, 2 quarantaine v1 + p0_voix — `x=0` mort, audit §1/§5.5) ;
mint HMAC produit dans `export/publish.py` et `mcp/write_path.py`
(`mint_approval_proof`, déclaré) ; **aucun import produit** des modules en
quarantaine, mais **3 prototypes importent encore le vérificateur v1** :
dette explicite en exceptions exactes (rendues dans la sortie, jamais
silencieuses ; tout 4e importeur échoue, exception périmée échoue).

> **Correction 2026-12-21** : `yourcut/mcp/approval.py` (approbation
> signée P0-3, produit) est entré dans l'arbre après la garde — copie +
> signataire clé appareil exercé par le geste humain CLI/GUI, serveur MCP
> verify-only. Déclaré au registre + exception G3 exacte unique
> `MCP_MINT_EXCEPTIONS`, rendue en ligne `EXCEPTION mcp-mint …` (4
> exceptions au total) ; non déclaré, capacités différentes ou exception
> périmée = échec, tout autre mint sous `yourcut/mcp/` reste interdit.

## Preuves

```bash
PYTHONDONTWRITEBYTECODE=1 python3 -m unittest \
  yourcut.catalogue.crypto_copies_gate_sim.tests.test_crypto_copies_gate_sim
# Ran 19 tests — OK (18 fixtures synthétiques + 1 arbre réel exact)
```

Négatifs prouvés sur fixtures : nouvelle copie non déclarée, mint HMAC par
alias/`from import`/`getattr`/`__import__`, copie renommée (constante de
courbe), mint dans prototype verify-only et dans `mcp/` même déclaré,
dérive de capacité gain et perte, fichier déclaré absent, classification
mensongère, import quarantaine produit/prototype/relatif/dynamique,
`test_*.py` produit non blanchi, fichier non parsable et lien symbolique
fail-closed. Positifs : docstring mentionnant `ed25519_sign`/`hmac.new`
non signalée (là où grep crierait), `compare_digest` seul, `_sign` sans
contexte Ed25519, mint en tests inventorié sans blocage, rendu exact et
JSON déterministes (deux scans identiques), la zone de la garde ne se
signale pas elle-même.

Critic-loop (évasions cherchées) : import dynamique littéral et
primitives-lambda attrapés après correction ; restent assumés ci-dessous.

## Non vérifié / limites

- **Aucun câblage** : la garde n'est branchée ni en CI ni au câblage réel
  A1.1 (extraction `core/ed25519.py`) ; le produit garde ses copies
  actuelles. Au câblage : ajouter `yourcut/core/ed25519.py` au registre,
  retirer les copies migrées, vider les 3 exceptions quarantaine, brancher
  en CI avec la sortie exacte ci-dessus comme baseline.
- Périmètre `yourcut/**/*.py` seulement : copies Rust/JS (`craft/`),
  code généré par `exec`/`eval` de chaînes, import dynamique non littéral,
  mint via une bibliothèque tierce ou `hashlib` détourné : non détectés.
- Inventaire = définitions/appels, pas les imports d'un signataire existant
  (sauf quarantaine) : un nouveau module produit important `sign_consent`
  ne serait pas signalé — à couvrir au câblage si le coordinateur le veut.
- Exclusion des fixtures TEST ONLY des artefacts livrés : non vérifiée
  (même résiduel que les autres prototypes catalogue).
- Performance : parse complet de 882 fichiers, ~15–25 s sur cette machine
  partagée (CPU 1,5) ; à mesurer en CI avant d'en faire un gate bloquant
  à chaque commit. Optimisation possible : cache par hash de fichier.
- Arbre partagé : l'inventaire exact vaut au 2026-12-21 ; un autre agent
  ajoutant une copie fera échouer le test arbre réel — c'est le but, mais
  la mise à jour du registre doit alors être relue, pas automatique.
