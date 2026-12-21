# Tâche 2c — Écrans natifs Rust `quantum_account.rs` (checkpoint 2026-12-21)

Suite de `tache-02-connexion.md` + `tache-02b-coffre.md`, sur le contrat
`docs/connexion/contrat-ecrans-natifs-rust.md`. Zone exclusive respectée :
`craft/filmcraft/crates/ui-egui/src/panels/quantum_account.rs` (seul fichier
code touché, réécrit) + ce checkpoint. **Aucun commit/push, aucun live,
MCP Craft (tâche 1) non touché**, aucun autre fichier `craft/` modifié
(`panels.rs`/`settings.rs`/`state.rs` déjà branchés, signature `show()`
inchangée ; l'état y est déjà en `#[serde(skip)]`). Travail des autres
agents préservé.

## Fait

- **Whoami gardien, état connecté scellé** : `SignedIn(SignedInSession)`,
  champs privés, aucun constructeur public ; l'ancien `signed_in(account,
  scopes)` appelable par l'UI est supprimé. Seule porte :
  `apply_whoami(WhoamiProof, scopes, refresh_persisted)` depuis l'état
  `Verifying` seulement, et `WhoamiProof` n'est émis que par
  `parse_whoami_response` (200 + JSON objet borné 64 Kio +
  `authenticated` booléen `true` exact ; `"true"`/`1`/non-200/mal formé =
  refus ; e-mail serveur normalisé ou refus ; `is_admin` seulement si
  `role == "admin"` exact). Rôle/e-mail de `/token` jamais lus.
- **Pas de Serialize de l'état connecté** : `Serialize`/`Deserialize`
  retirés de l'énum (aucun derive serde dans le module : session, tokens,
  enveloppe coffre scellés, `Debug` expurgé). Seul persistable :
  `PersistedChoice` (schéma `yourcut.connexion.accueil/1`, choix
  `compte`/`local` + e-mail pré-rempli local vide par défaut), parseur
  strict refusant toute clé secrète/privilège (`token`, `role`, `admin`,
  `connecte`, `code_verifier`, `client_id`, …) ; `compte` redémarre
  `SignedOut`, jamais connecté. Aucun e-mail livré, aucun champ mot de
  passe/token/code.
- **États/écrans accueil miroir `AccueilNatif`** : `Unknown` (défaut,
  premier lancement), `SignedOut { error }`, `WaitingBrowser`,
  `Verifying`, `SignedIn` (compte whoami, badge admin serveur seulement,
  mention si `refresh_persisted == false`), `LocalWithoutAccount`,
  `ConfirmRevoke`. Bouton « Continue without an account » toujours
  visible à l'accueil ; domaine d'auth affiché ; textes via `tl!` comme
  l'existant (traductions FR `fr.tsv` hors zone, à compléter).
  `granted()` n'honore plus `quantum:full` (jamais demandé ni accordé).
- **PKCE loopback contrat** : constantes épinglées issuer
  `https://quantum-mcp-nlox.vercel.app` (`/authorize`, `/token`,
  `/whoami`, `/revoke`, resource `/mcp`), `CLIENT_ID = None` = refus
  fermé local honnête (aucun réseau, pas de DCR libre, le bouton
  n'ouvre plus `/mcp` en prétendant connecter). `PkceFlow` : verifier
  64 octets/state 32 octets d'entropie OS (`/dev/urandom` Unix ;
  plateforme sans source câblée = refus `EntropyUnavailable`, jamais de
  hasard improvisé), challenge S256 (SHA-256/base64url maison, aucune
  dépendance ajoutée à la crate UI), URL `/authorize` épinglée
  (`login_hint` = pré-remplissage local validé seulement, verifier
  jamais émis), redirect strict `http://127.0.0.1:<port>/oauth/callback`.
  `LoopbackListener` natif (hors wasm) : port éphémère, un seul retour,
  chemin exact, parasites bornés (≤5, 404), lecture bornée 8 Kio,
  timeout ≤ 5 min, page sans secret réaffiché + `no-store` /
  `Referrer-Policy: no-referrer` / CSP `default-src 'none'`, code jamais
  journalisé/écho/`Debug`. `state` usage unique comparé en temps
  constant, `iss` épinglé si présent, paramètre dupliqué refusé —
  tout écart = refus **avant tout appel serveur**.
- **Coffre trait** : `RefreshVault` (store/load/erase) selon contrat §3,
  enveloppe interopérable Python exacte (service
  `yourcut-quantum-oauth`, compte = `client_id`, JSON strict
  `{"v":1,"client_id":…,"scopes":[…],"refresh_token":…}`, clé en trop/
  version/client/scope/token invalides = refus, bornée 16 Kio),
  `UnavailableVault` fail-closed par défaut (aucun repli fichier/env/
  préférences/journal). Le coffre du jeton d'appareil MCP (tâche 1)
  n'est ni réutilisé ni touché.
- **Orchestration backend injectée** (l'UI ne fait aucun I/O) :
  `QuantumTransport` (le shell natif doit épingler l'issuer, refuser
  les redirections, borner les réponses ; les parseurs re-bornent tout),
  `finish_sign_in` (callback → échange `/token` validé strict : Bearer,
  expiration `0 < x ≤ 86 400`, tokens bornés, scopes accordés ⊆ demandés
  sinon refus en bloc → whoami gardien → coffre avant `SignedIn` ;
  échec whoami/coffre/refresh absent avec coffre exigé = session
  abandonnée, révocation au mieux, `SignedOut` ; `vault: None` =
  mémoire seule explicite), `restore_session` (absente = aucun appel
  réseau ; présente = grant refresh → rotation ré-enregistrée → whoami ;
  échec = enveloppe effacée, jamais rejouée), `sign_out` /
  `forget_persisted` (effacement local immédiat, coffre effacé, puis
  `/revoke` refresh puis access, résultat honnête
  `{local_cleared, vault_erased, server_confirmed}`). Intentions/
  événements du contrat §2 déclarés (`AccountIntent`/`AccountEvent`).

## Preuves locales (2026-12-21, aucun live, aucune CI)

```sh
rustfmt --edition 2024 quantum_account.rs   # OK
# Compilation crate complète filmcraft-ui-egui : NON prouvée ici —
# `cargo test -p filmcraft-ui-egui --lib quantum_account` tué par le
# timeout d'outil après ~4 min (VM 1,5 CPU déjà saturée par les rustc
# des autres agents) ; pas relancé pour ne pas saturer.
# Preuve ciblée sans saturer : harnais autonome /tmp/qa-harness
# (module copié hors UI show()/imports craft, serde_json du cache,
# cargo test --offline -j 1) :
#   running 13 tests — 13 passed, 0 failed, aucun warning
#   (accueil/refus client absent, non-sérialisable + clés interdites,
#    whoami gardien/admin via whoami seul, whoami refusé + coffre en
#    panne/unavailable = abandon+révocation, vecteur RFC 7636 + SHA-256
#    « abc », URL épinglée, state/iss faux = zéro appel serveur,
#    /token bornes + scope en plus refusé, enveloppe stricte interop,
#    restauration absente/rotation/refus-efface, révocation honnête
#    en ligne/hors-ligne/forget, write⊇read, loopback socket réel
#    127.0.0.1 : 404 parasite puis retour exact, en-têtes anti-fuite,
#    code jamais écho ni en Debug)
grep e-mails réels sur le fichier  # aucun (exemples @exemple.fr en test)
```

## Non vérifié / blocages

- **`show()` non compilé dans la vraie crate** ici (voir ci-dessus) :
  patterns Button/Text/`tl!` repris de l'existant, mais compilation
  `filmcraft-ui-egui`, captures 390/1280 clair/sombre, focus clavier et
  reduced-motion restent à prouver (captures = tâche d'intégration).
- **Client officiel toujours absent** (`CLIENT_ID = None`) et
  **`/whoami` + refresh (émission/rotation/TTL) live non prouvés**
  côté `quantum-mcp` : aucun flux réel possible, refus fermé partout.
  Scope `quantum:yourcut:*` pas encore live (MCP dernière étape).
- **Backends plateforme non câblés** (hors zone UI, shell natif) :
  coffres réels Keychain/Credential Manager/Secret Service/Keystore
  Android, transport HTTPS épinglé, entropie Windows/wasm (refus
  explicite en attendant, pas de repli), branchement des intentions
  UI → backend (thread loopback + navigateur système), traductions FR
  des nouvelles chaînes, écran d'accueil bloquant au lancement (ici :
  états + écran Réglages ; l'hôte décide de l'affichage initial).
- Restauration/renouvellement automatiques au lancement non branchés
  dans l'app (fonctions prêtes, appelant hôte à faire).

## Reste

1. Compiler/tester dans la crate complète + captures, quand la VM
   n'est pas saturée (ou en CI).
2. Enregistrer le client officiel, confirmer whoami/refresh serveur,
   prouver le flux live bout en bout.
3. Câbler shell natif : transport, coffres plateforme, entropie
   Windows/Android, intentions UI, accueil au lancement, FR.
