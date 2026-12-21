# Tâche 2b — Coffre OS connexion + contrat écrans natifs (checkpoint 2026-12-21)

Suite de `tache-02-connexion.md`. Zone exclusive respectée :
`yourcut/connexion/`, `docs/connexion/contrat-ecrans-natifs-rust.md`,
ce checkpoint. **Aucun commit/push, aucun live, `craft/` et MCP
Craft (tâche 1) non touchés** (lecture seule de
`quantum_account.rs` pour la spec ; le coffre du jeton d'appareil
MCP `yourcut/mcp/system_vault.py` n'est ni réutilisé ni modifié —
service distinct). Travail des autres agents préservé.

## Fait

- **Coffre OS** `yourcut/connexion/coffre_os.py` (nouveau, stdlib) :
  refresh token au coffre du système — Windows Credential Manager
  (`ctypes` CredWrite/Read/DeleteW, générique, persistance locale),
  macOS Trousseau (CLI `security`), Linux Secret Service
  (`secret-tool`) ; secret par **stdin, jamais argv**. **Fail-closed
  sans repli** : backend absent/verrouillé/en échec = `ErreurCoffre`,
  jamais fichier (même 0600), jamais variable d'environnement,
  jamais journal — le module n'ouvre aucun fichier et ne lit aucune
  env (scan de source testé). Enveloppe JSON strict v1
  `{client_id, scopes, refresh_token}`, service
  `yourcut-quantum-oauth`, compte = `client_id` ; clé en trop,
  version/client/scope/token invalides = refus. Android Keystore =
  accroche Rust (pas de backend Python), spec §3.
- **Branchement client** (`client_natif.py`) : coffre injectable
  (`ClientQuantumNatif(coffre=…)`) et **branché par défaut** dans
  `connecter_via_navigateur` (coffre plateforme). Connexion :
  échange PKCE → whoami gardien → **enregistrement refresh au
  coffre avant CONNECTE** ; échec coffre ou aucun refresh émis =
  session abandonnée, tokens révoqués au mieux, accueil
  NON_CONNECTE. Sans coffre fourni (tests/bibliothèque) : mémoire
  seule explicite `SessionNatif.refresh_persiste=False`.
- **Restauration** `restaurer_session(accueil, client_id)` :
  enveloppe absente = `None`, aucun appel réseau ; présente =
  grant `refresh_token` → **rotation ré-enregistrée au coffre** →
  whoami gardien → CONNECTE (admin seulement via whoami). Tout
  échec après lecture = enveloppe effacée du coffre (jamais
  rejouée), révocation au mieux, NON_CONNECTE. Sans coffre =
  `ErreurCoffre`. `AccueilNatif.preparer_restauration_coffre()`
  arme le flux whoami (TTL/usage unique, refusé en mode local).
- **Renouvellement** `renouveler(session)` : grant refresh +
  rotation coffre + whoami, remplacement atomique ; échec =
  ancienne et nouvelle sessions effacées, coffre effacé, révocation.
- **Révocation** : effacement immédiat mémoire + coffre, puis
  `POST /revoke` ; résultat honnête `{local_efface, coffre_efface,
  serveur_confirme}`. `revoquer_refresh_persiste(client_id)` pour
  déconnecter sans session en mémoire. Validation `/token`
  factorisée (code PKCE et refresh : Bearer, bornes, scopes ⊆
  demandés).
- **Spec accroches Rust** `docs/connexion/contrat-ecrans-natifs-rust.md` :
  état observé de `quantum_account.rs` (lecture seule) et écarts
  (`signed_in()` non gardé par whoami, `Serialize` sur l'état
  connecté à interdire, `AUTH_URL /mcp` sans flux PKCE/loopback,
  aucun coffre, pas d'états inconnu/local), états/écrans miroir
  `AccueilNatif`, intentions/événements backend, trait
  `RefreshVault` par plateforme (Keychain/Credential Manager/
  Secret Service/Keystore) avec enveloppe interopérable Python,
  tests d'acceptation craft, blocages hors craft.
- Exports `__init__.py`, README connexion à jour. Deux marqueurs de
  test mis à jour sans affaiblir (dict révocation + `coffre_efface` ;
  scan modules : `subprocess` toléré pour `coffre_os.py` seulement,
  CLI épinglés, aucun module réseau, pas de `shell=True`).

## Preuves locales (2026-12-21, aucun live, aucune CI)

```sh
python3 -m unittest discover -s yourcut/connexion/tests
# Ran 95 tests — OK (79 avant + 16 nouveaux test_coffre_os :
# stdin jamais argv linux/mac, backend absent/android refusé,
# enveloppe stricte, scan sans repli fichier/env, connexion
# persistée, coffre en panne = abandon+révocation, sans refresh
# émis = refus, restauration rotation+whoami admin, absente =
# aucun appel, whoami/grant refusés = enveloppe effacée,
# renouveler rotation puis échec efface tout, révocation coffre)
python3 -m py_compile yourcut/connexion/{coffre_os,client_natif,accueil}.py  # OK
# Cette VM (Linux sans secret-tool) : backend None,
# enregistrer_refresh -> ErreurCoffre « coffre du système
# indisponible » (fail-closed prouvé, aucun fichier créé)
grep e-mails réels + type=password sur la zone  # aucun résultat
```

## Non vérifié / blocages

- **Client officiel YourCut toujours absent côté Quantum** : pas de
  `client_id` pré-enregistré (natif + web) = refus fermé, aucun
  flux live. Enregistrement officiel (pas de DCR libre) = étape
  serveur hors zone.
- **`/whoami` live non prouvé** : existence, payload exact
  (`authenticated`/`email`/`role`), CORS web, et surtout ici
  **émission + rotation + TTL des refresh tokens** et rate-limits
  `/token`/`/revoke` côté `quantum-mcp`. Conséquence du
  fail-closed : si le serveur n'émet pas de refresh token, la
  connexion native avec coffre est refusée — à confirmer serveur
  avant activation. Aucun test live fait (pas de client).
- **Coffres réels non exercés** : Windows/macOS/Linux Secret
  Service seulement via runner factice (CLI `security -w` stdin et
  `secret-tool` à prouver sur appareils réels), Android Keystore
  seulement spécifié côté Rust. Sur cette VM le backend est
  absent : refus prouvé, stockage réel non prouvé.
- **Écrans Rust `craft/` non touchés** : spec seulement ; portage,
  captures 390/1280 clair/sombre et tests d'acceptation §4 à
  l'équipe craft. Scope `quantum:yourcut:*` pas encore live
  (MCP dernière étape, tâche 12).

## Reste

1. Enregistrer le client officiel, confirmer whoami + refresh
   (émission/rotation/TTL) serveur, prouver le flux live bout en
   bout (connexion, restauration après redémarrage, révocation).
2. Prouver les coffres réels par plateforme (dont Android
   Keystore côté Rust) sur appareils.
3. Portage écrans `craft/` sur le contrat, captures finales.
