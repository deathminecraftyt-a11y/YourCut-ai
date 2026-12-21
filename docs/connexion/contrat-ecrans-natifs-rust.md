# Contrat écrans natifs Rust ↔ connexion Quantum (tâche 2b, 2026-12-21)

Spec d'accroches pour l'équipe `craft/` — **aucun fichier `craft/`
touché par cette tâche**, et rien ici ne touche au MCP Craft
(tâche 1). Le contrat de référence est le client Python prouvé par
tests locaux : `yourcut/connexion/accueil.py` (états),
`client_natif.py` (OAuth PKCE, whoami gardien, restauration,
révocation), `coffre_os.py` (refresh token au coffre OS,
fail-closed, aucun repli fichier/env). Le Rust doit reproduire ce
contrat, pas l'inventer : mêmes états, mêmes refus, même enveloppe
coffre (interopérable Python ↔ Rust sur le même appareil).

## État actuel observé (lecture seule, 2026-12-21)

`craft/filmcraft/crates/ui-egui/src/panels/quantum_account.rs`
(293 lignes, non suivi git à l'arrivée), branché dans
`panels/settings.rs` (`quantum_account::show`) :

- États `QuantumAccount::{SignedOut, WaitingBrowser, SignedIn
  {account, scopes}, ConfirmRevoke}` ; aucun champ mot de passe,
  token ou code ; révocation confirmée, jamais présentée comme
  confirmée serveur. Bon socle.
- Écarts à corriger par l'équipe craft pour atteindre le contrat :
  1. `signed_in(account, scopes)` est appelable par n'importe quel
     code UI : rien ne prouve un whoami. **À fermer** : `SignedIn`
     ne doit être constructible que par le backend après whoami
     authentifié (voir accroches).
  2. `#[derive(Serialize, Deserialize)]` sur l'énum : persister
     `SignedIn` restaurerait un état connecté sans preuve.
     **Interdit** : ne jamais sérialiser l'état connecté/rôle ;
     seuls choix `compte`/`local` + e-mail pré-rempli local sont
     persistables (schéma `yourcut.connexion.accueil/1`).
  3. `AUTH_URL = …/mcp` ouvre la page d'auth mais sans flux OAuth
     natif (PKCE S256, `state` usage unique, retour loopback
     `127.0.0.1`, échange `/token`, whoami). Ouvrir une URL ne
     connecte pas : `WaitingBrowser` doit attendre le retour
     loopback puis whoami, avec annulation et timeout 5 min.
  4. Aucun coffre OS : pas de restauration au lancement, pas de
     rotation, révocation locale seulement. À brancher selon §3.
  5. Pas d'états `inconnu` (premier lancement) ni
     `local_sans_compte`, pas d'écran d'accueil bloquant, pas de
     badge admin (rôle serveur whoami seulement).

## 1. États et écrans (miroir `AccueilNatif`)

| Rust (cible) | Python | Écran |
|---|---|---|
| `Unknown` | `INCONNU` | Accueil premier lancement : « Se connecter avec Quantum » (navigateur système, domaine affiché), « Continuer sans compte » toujours visible, e-mail pré-rempli local modifiable, aucun champ mot de passe |
| `SignedOut` | `NON_CONNECTE` | Même accueil + message d'erreur honnête éventuel (whoami refusé, coffre indisponible, client non enregistré) |
| `WaitingBrowser` | `en_attente_navigateur` | « Connexion dans votre navigateur… », bouton Annuler, timeout 5 min, aucun code à coller |
| `Verifying` | flux `whoami` | « Vérification du compte en cours… » (échange + whoami + coffre) |
| `SignedIn { account, scopes, is_admin, refresh_persisted }` | `CONNECTE` | Compte (e-mail serveur whoami), scopes accordés, badge admin **seulement** si `role == "admin"` du whoami, mention si `refresh_persisted == false` (« reconnexion requise au prochain lancement »), bouton Déconnecter |
| `LocalWithoutAccount` | `LOCAL_SANS_COMPTE` | Tout local ; action « Se connecter » disponible |
| `ConfirmRevoke` | — | Confirmation explicite, puis résultat honnête : local effacé toujours, serveur confirmé seulement si `/revoke` a répondu 200, coffre effacé seulement si confirmé |

Style : bleu royal translucide Quantum (`quantum-royal-glass-style`),
clair/sombre, focus visible, `prefers-reduced-motion`, cibles
≥ 44 px, textes FR. Aucun e-mail livré dans le produit ; le
pré-remplissage vient de la config locale seulement, sans privilège.

## 2. Accroches backend (à implémenter côté craft)

L'UI ne fait **aucun** réseau ni coffre directement. Un backend
unique (crate ou module `quantum_account_backend`) expose des
événements ; l'UI envoie des intentions et rend l'état reçu.

```rust
pub enum AccountIntent {
    SignIn,            // démarrer OAuth navigateur système
    CancelSignIn,      // abandonner l'attente navigateur
    ContinueWithoutAccount,
    RestoreSession,    // au lancement : coffre -> refresh -> whoami
    SignOut,           // après ConfirmRevoke
    ForgetPersisted,   // révoquer le refresh du coffre sans session
}

pub enum AccountEvent {
    StateChanged(AccountState),       // seul canal vers SignedIn
    Error(AccountError),              // générique, sans secret
}

pub enum AccountError {
    ClientNotRegistered,  // pas de client_id officiel : refus fermé
    BrowserFailed,
    ServerUnreachable,
    WhoamiRefused,        // non-200 / authenticated != true / mal formé
    VaultUnavailable,     // coffre absent/verrouillé : aucun repli
    VaultFailed,
    RevokedOrExpired,     // grant refresh refusé, enveloppe effacée
}
```

Règles non négociables (miroir Python, testées là-bas) :

- OAuth 2.1 + PKCE S256, navigateur **système** (jamais WebView),
  issuer épinglé `https://quantum-mcp-nlox.vercel.app`,
  `/authorize`, `state` aléatoire usage unique, `iss` vérifié,
  retour loopback éphémère `127.0.0.1` chemin exact, page de
  retour sans secret réaffiché (`no-store`, `no-referrer`,
  CSP `default-src 'none'`), aucun log du code.
- `client_id` pré-enregistré officiel requis (config locale /
  constante de build du client officiel) ; absent = refus fermé,
  aucun appel réseau, pas de DCR libre. Scopes demandés ⊆ liste
  autorisée (`quantum:<service>:read|write`, jamais
  `quantum:full`/admin), défaut `quantum:yourcut:read`.
- `/token` : HTTPS épinglé, redirections refusées, réponses
  bornées 64 Kio, `token_type=Bearer`, expiration
  `0 < x ≤ 86 400`, tokens bornés, scopes accordés ⊆ demandés
  sinon refus en bloc. Rôle/e-mail dans `/token` ignorés.
- **Whoami gardien** : seule une réponse 200
  `authenticated: true` crée `SignedIn` ; échec réseau, non-200,
  JSON mal formé, `authenticated` non booléen = pas de session,
  tokens révoqués au mieux puis effacés, retour `SignedOut`.
  `is_admin` seulement depuis `role == "admin"` exact de ce
  payload. Jamais d'e-mail local, de fichier restauré ou de clic.
- Access token mémoire seule, jamais sérialisé/journalisé/env,
  `Debug` expurgé. Refresh token : §3.

## 3. Coffre OS (miroir `coffre_os.py`)

Trait unique, backends plateforme, **fail-closed sans repli**
(ni fichier même `0600`, ni variable d'environnement, ni
préférences, ni journal) :

```rust
pub trait RefreshVault {
    fn store_refresh(&self, client_id: &str, scopes: &[String],
                     refresh_token: &str) -> Result<(), AccountError>;
    fn load_refresh(&self, client_id: &str)
        -> Result<Option<RefreshEnvelope>, AccountError>;
    fn erase_refresh(&self, client_id: &str) -> Result<bool, AccountError>;
}
```

- Backends : macOS Keychain, Windows Credential Manager, Linux
  Secret Service, Android Keystore (le Python ne couvre pas
  Android ; c'est l'accroche Rust qui doit le faire). Backend
  absent/verrouillé/en échec = `VaultUnavailable`/`VaultFailed`,
  session abandonnée et tokens révoqués — jamais de dégradation
  silencieuse en fichier. Secret jamais dans argv (stdin ou API
  native), jamais dans les erreurs/`Debug`.
- Enveloppe **identique** au Python pour interopérer :
  service `yourcut-quantum-oauth`, compte = `client_id`, valeur
  JSON strict `{"v":1,"client_id":…,"scopes":[…],
  "refresh_token":…}` ; clé en trop, version inconnue,
  `client_id` différent, scope hors liste autorisée ou token mal
  formé = refus. (Le coffre du jeton d'appareil MCP, tâche 1, est
  un service distinct : ne pas le réutiliser ni le toucher.)
- Connexion : enregistrer le refresh au coffre **avant** de passer
  `SignedIn` ; échec coffre ou aucun refresh émis = pas de session.
  `refresh_persisted` reflète la confirmation du coffre.
- Restauration (`RestoreSession` au lancement) : enveloppe absente
  = rester `SignedOut`/`Unknown`, aucun appel réseau. Présente =
  grant `refresh_token`, rotation ré-enregistrée au coffre
  immédiatement, puis whoami gardien. Tout échec après lecture =
  enveloppe effacée du coffre (un refresh tourné/révoqué ne se
  rejoue jamais), tokens révoqués au mieux, `SignedOut` + erreur
  générique. Le coffre seul ne connecte jamais.
- Renouvellement access expiré : même grant + rotation + whoami,
  remplacement atomique ; échec = session et coffre effacés.
- Déconnexion : effacement local immédiat (mémoire + coffre),
  puis `POST /revoke` refresh puis access ; résultat honnête
  (`local_efface`, `coffre_efface`, `serveur_confirme`).
  `ForgetPersisted` couvre le cas sans session en mémoire.

## 4. Tests d'acceptation craft (à écrire côté Rust)

Miroir des tests Python (`test_client_natif.py`,
`test_coffre_os.py`, 95 tests connexion au 2026-12-21), transport
et coffre factices injectés, aucun vrai trousseau en test :

1. Flux complet factice → `SignedIn`, rôle user ; admin seulement
   via whoami (rôle `/token` ignoré).
2. Whoami refusé/panne/mal formé/`authenticated: "true"` → pas de
   session, révocation au mieux, `SignedOut`.
3. Scopes accordés en plus → refus en bloc, pas de whoami.
4. `state`/`iss` faux → aucun appel serveur.
5. Coffre en panne à la connexion → session abandonnée, révoquée,
   rien stocké, aucun fichier créé (scan : pas d'écriture de
   token hors coffre, pas d'env).
6. Restauration : rotation remplacée au coffre, whoami gardien ;
   absente → aucun appel ; grant refusé/whoami refusé → enveloppe
   effacée.
7. Révocation : coffre effacé, serveur confirmé/hors-ligne dit
   honnêtement ; `ForgetPersisted` sans session.
8. Sérialisation : aucun état connecté/rôle/token persistable ;
   `Debug`/`repr` sans token.
9. Captures 390/1280 clair/sombre des écrans §1, focus clavier,
   reduced-motion.

## 5. Blocages hors craft (ne pas contourner)

- **Client officiel YourCut non enregistré côté Quantum** : sans
  `client_id` pré-enregistré (natif + web), refus fermé partout,
  aucun flux live possible. Pas de DCR libre usurpable.
- **`/whoami` réel non prouvé** : existence, payload exact
  (`authenticated`/`email`/`role`), CORS web, TTL et rotation des
  refresh tokens, rate-limits `/token`/`/revoke` — côté serveur
  `quantum-mcp`, hors dépôt. Aucun test live fait dans cette tâche.
- Scope `quantum:yourcut:*` pas encore live (MCP Quantum en toute
  dernière étape, tâche 12) ; ne rien brancher au MCP Craft
  (tâche 1) depuis les écrans compte.
