//! Settings ▸ Quantum Account + native welcome (accueil) state machine: the one Quantum
//! account for the whole ecosystem, reached through the single Quantum auth page.
//!
//! Contract: `docs/connexion/contrat-ecrans-natifs-rust.md` (task 2b), mirroring the proven
//! Python client (`yourcut/connexion/accueil.py`, `client_natif.py`, `coffre_os.py`).
//! Implemented here, in this module only (no MCP Craft, task 1, is touched):
//!
//! - **Whoami is the gatekeeper.** [`QuantumAccount::SignedIn`] wraps a sealed
//!   [`SignedInSession`] (private fields, no public constructor). The only way to build one
//!   is [`QuantumAccount::apply_whoami`] from the `Verifying` state with a [`WhoamiProof`],
//!   and a proof is only minted by [`parse_whoami_response`] from a 200 response whose
//!   `authenticated` is the boolean `true`. `is_admin` comes only from `role == "admin"`
//!   in that payload — never from `/token`, a local email, a restored file or a click.
//! - **No connected state is serializable.** Neither [`QuantumAccount`], [`SignedInSession`],
//!   tokens nor the vault envelope derive any serde trait; the host state already holds this
//!   value with `#[serde(skip)]`. The only persistable record is [`PersistedChoice`]
//!   (`compte`/`local` + local email prefill, schema `yourcut.connexion.accueil/1`), parsed
//!   strictly: any secret/privilege key (`token`, `role`, `connecte`, …) is refused.
//! - **PKCE loopback flow (RFC 8252 / RFC 7636 S256).** [`PkceFlow`] builds the pinned-issuer
//!   `/authorize` URL for the **system browser** (never a WebView, no password/token/code
//!   field exists in this app), [`LoopbackListener`] receives the single return on an
//!   ephemeral `127.0.0.1` port at the exact path `/oauth/callback` with a secret-free page
//!   (`no-store`, `no-referrer`, CSP `default-src 'none'`), and `state` (single use,
//!   constant-time compare) plus `iss` are verified before any server call.
//! - **Vault trait, fail-closed.** [`RefreshVault`] is the platform hook (macOS Keychain,
//!   Windows Credential Manager, Linux Secret Service, Android Keystore) with the exact
//!   Python-interoperable envelope (service `yourcut-quantum-oauth`, account = `client_id`,
//!   JSON `{"v":1,"client_id":…,"scopes":[…],"refresh_token":…}`). No file/env/preferences
//!   fallback exists; [`UnavailableVault`] is the honest default until a platform backend
//!   is wired by the native shell. The MCP device-token vault (task 1) is a different
//!   service and is neither reused nor touched.
//! - **Fail-closed while unregistered.** No official YourCut `client_id` exists yet
//!   ([`CLIENT_ID`] is `None`): sign-in is refused locally with an honest error, no network
//!   call, no free dynamic registration, and opening a web page never pretends to connect.
//!
//! The UI performs no network or vault I/O itself: a backend drives [`finish_sign_in`],
//! [`restore_session`], [`sign_out`] and [`forget_persisted`] through the injected
//! [`QuantumTransport`] (which must pin the issuer, refuse redirects and bound responses;
//! the parsers here re-bound everything anyway) and [`RefreshVault`]. Access tokens live
//! only in the sealed [`BackendSession`] (redacted `Debug`, never serialized/logged/env).

use std::fmt;
use std::time::Duration;

use craft::theme::Variant;
use craft::ui::buttons::Button;
use craft::ui::contract::{Props as _, Show as _};
use craft::ui::display::Text;
use craft::ui::runtime::env::Label as UiLabel;

use crate::FilmcraftApp;

/// Pinned issuer of the single Quantum auth page. Never configurable by a remote parameter.
pub const ISSUER: &str = "https://quantum-mcp-nlox.vercel.app";
/// OAuth authorization endpoint opened in the system browser (PKCE S256).
pub const AUTHORIZE_URL: &str = "https://quantum-mcp-nlox.vercel.app/authorize";
/// Token endpoint (code exchange and refresh grant), HTTPS pinned, redirects refused.
pub const TOKEN_URL: &str = "https://quantum-mcp-nlox.vercel.app/token";
/// Whoami endpoint: the only gatekeeper to a signed-in state.
pub const WHOAMI_URL: &str = "https://quantum-mcp-nlox.vercel.app/whoami";
/// Revocation endpoint (refresh token first, then access token).
pub const REVOKE_URL: &str = "https://quantum-mcp-nlox.vercel.app/revoke";
/// The single Quantum MCP entry point (resource indicator + permissions page in browser).
pub const AUTH_URL: &str = "https://quantum-mcp-nlox.vercel.app/mcp";
/// Domain shown to the person before the system browser opens.
pub const AUTH_DOMAIN: &str = "quantum-mcp-nlox.vercel.app";

/// Official pre-registered native client id. `None` until Quantum registers the official
/// YourCut client: sign-in then fails closed locally (no network, no dynamic registration).
pub const CLIENT_ID: Option<&str> = None;

/// Least-privilege default scope; `quantum:full` and any admin scope are never requested.
pub const DEFAULT_SCOPES: &[&str] = &["quantum:yourcut:read"];

/// Exact loopback callback path (RFC 8252), same as the Python client.
pub const LOOPBACK_PATH: &str = "/oauth/callback";
/// Browser wait bound: 5 minutes, cancellable, never an infinite wait.
pub const BROWSER_TIMEOUT: Duration = Duration::from_secs(300);
/// Server responses are bounded to 64 KiB, as in the Python client.
pub const MAX_RESPONSE_BYTES: usize = 64 * 1024;
/// Vault service name, identical to `coffre_os.py` so Python and Rust interoperate.
pub const VAULT_SERVICE: &str = "yourcut-quantum-oauth";
/// Schema of the only persistable welcome record (choice + local prefill, nothing else).
pub const PERSISTED_SCHEMA: &str = "yourcut.connexion.accueil/1";

const MAX_TOKEN_CHARS: usize = 8192;
const MAX_EXPIRES_IN_SECS: u64 = 86_400;
const MAX_ENVELOPE_BYTES: usize = 16 * 1024;

/// One ecosystem service on the shared account. `id` is the scope segment
/// (`quantum:<id>:read|write`), matching `SERVICES` in `yourcut/mcp/scopes.py`.
pub struct Service {
    pub id: &'static str,
    pub label: &'static str,
    /// YourCut's MCP backend runs locally and is not deployed yet.
    pub local_only: bool,
}

pub const SERVICES: &[Service] = &[
    Service { id: "chat", label: "Quantum AI", local_only: false },
    Service { id: "wiki", label: "Wiki-AI", local_only: false },
    Service { id: "search", label: "Quantum Search", local_only: false },
    Service { id: "hub", label: "Quantum Hub", local_only: false },
    Service { id: "releases", label: "Quantum Releases", local_only: false },
    Service { id: "ecosystem", label: "Quantum Ecosystem", local_only: false },
    Service { id: "yourcut", label: "YourCut AI", local_only: true },
];

impl Service {
    pub fn scope(&self, write: bool) -> String {
        format!("quantum:{}:{}", self.id, if write { "write" } else { "read" })
    }
}

/// Generic account errors: honest for the person, never carrying a secret or server detail.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum AccountError {
    /// No official `client_id`: refused locally, no network call was made.
    ClientNotRegistered,
    /// The system browser could not be opened, or the wait timed out / was invalid.
    BrowserFailed,
    /// Server unreachable or response unreadable/refused (generic on purpose).
    ServerUnreachable,
    /// Whoami did not prove the session (non-200, malformed, `authenticated != true`).
    WhoamiRefused,
    /// OS vault absent/locked: no fallback of any kind.
    VaultUnavailable,
    /// OS vault present but the operation failed.
    VaultFailed,
    /// Refresh grant refused/expired; the stored envelope was erased, never replayed.
    RevokedOrExpired,
    /// No OS entropy source on this platform build: PKCE secrets are never improvised.
    EntropyUnavailable,
}

impl AccountError {
    pub fn message(self) -> &'static str {
        match self {
            AccountError::ClientNotRegistered => {
                "Sign-in is not available yet: the official YourCut client is not registered with Quantum. Nothing was sent. Editing works fully offline without an account."
            }
            AccountError::BrowserFailed => "The sign-in return was invalid or expired. Try again, or continue without an account.",
            AccountError::ServerUnreachable => "Quantum could not be reached or refused the request. You are not signed in.",
            AccountError::WhoamiRefused => "The server did not confirm this session. You are not signed in.",
            AccountError::VaultUnavailable => "The system vault is unavailable, so the session was not kept. You are not signed in.",
            AccountError::VaultFailed => "The system vault failed, so the session was abandoned. You are not signed in.",
            AccountError::RevokedOrExpired => "The saved session was refused or expired and has been erased. Sign in again.",
            AccountError::EntropyUnavailable => "Secure random generation is unavailable on this platform, so sign-in was refused.",
        }
    }
}

impl fmt::Display for AccountError {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        f.write_str(self.message())
    }
}

/// Intents the UI sends to the backend (contract §2). The UI itself does no I/O.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum AccountIntent {
    SignIn,
    CancelSignIn,
    ContinueWithoutAccount,
    RestoreSession,
    SignOut,
    ForgetPersisted,
}

/// Events the backend sends to the UI. `StateChanged` is the only channel to `SignedIn`.
#[derive(Clone, Debug, PartialEq)]
pub enum AccountEvent {
    StateChanged(QuantumAccount),
    Error(AccountError),
}

/// A proven session, sealed: private fields, no public constructor, no serde. Only
/// [`QuantumAccount::apply_whoami`] builds one, from a [`WhoamiProof`].
#[derive(Clone, Debug, PartialEq)]
pub struct SignedInSession {
    account: Option<String>,
    scopes: Vec<String>,
    is_admin: bool,
    refresh_persisted: bool,
}

impl SignedInSession {
    /// Server-reported account email (whoami), if the server sent a valid one.
    pub fn account(&self) -> Option<&str> {
        self.account.as_deref()
    }
    /// Granted scopes, exactly as validated from the token response (subset of requested).
    pub fn scopes(&self) -> &[String] {
        &self.scopes
    }
    /// True only when the whoami payload said `role == "admin"` exactly.
    pub fn is_admin(&self) -> bool {
        self.is_admin
    }
    /// True only when the OS vault confirmed storing the refresh token.
    pub fn refresh_persisted(&self) -> bool {
        self.refresh_persisted
    }
}

/// Welcome/account state, mirroring `AccueilNatif`. Deliberately **not** serializable:
/// persisting `SignedIn` would restore a connected state without proof.
#[derive(Clone, Debug, PartialEq)]
pub enum QuantumAccount {
    /// First launch, no choice yet: welcome screen, "continue without account" visible.
    Unknown,
    /// Chose the Quantum account but not signed in; carries the last honest error, if any.
    SignedOut { error: Option<AccountError> },
    /// System browser opened; waiting for the loopback return, cancellable, 5 min bound.
    WaitingBrowser,
    /// Code exchanged / refresh granted; whoami + vault in progress. Not signed in yet.
    Verifying,
    /// Proven by whoami only (see [`SignedInSession`]).
    SignedIn(SignedInSession),
    /// "Continue without account": everything local, sign-in stays available.
    LocalWithoutAccount,
    /// Revocation asked for, not yet confirmed (irreversible, so it confirms first).
    ConfirmRevoke(SignedInSession),
}

impl Default for QuantumAccount {
    fn default() -> Self {
        QuantumAccount::Unknown
    }
}

impl QuantumAccount {
    /// "Continue without account" — always available, never a degraded trap.
    pub fn continue_without_account(&mut self) {
        if matches!(self, QuantumAccount::Unknown | QuantumAccount::SignedOut { .. }) {
            *self = QuantumAccount::LocalWithoutAccount;
        }
    }

    /// The person asked to sign in. Fails closed while no official client is registered:
    /// honest error state, no browser page opened, no network. With a registered client
    /// the backend starts the PKCE loopback flow and this moves to `WaitingBrowser`;
    /// opening the browser is never, by itself, being signed in.
    pub fn request_sign_in(&mut self) -> Result<(), AccountError> {
        self.request_sign_in_with_client(CLIENT_ID)
    }

    pub fn request_sign_in_with_client(&mut self, client_id: Option<&str>) -> Result<(), AccountError> {
        if self.is_signed_in() {
            return Ok(());
        }
        match client_id {
            Some(id) if valid_client_id(id) => {
                *self = QuantumAccount::WaitingBrowser;
                Ok(())
            }
            _ => {
                *self = QuantumAccount::SignedOut { error: Some(AccountError::ClientNotRegistered) };
                Err(AccountError::ClientNotRegistered)
            }
        }
    }

    /// Undo while waiting (browser closed, wrong account, offline).
    pub fn cancel_waiting(&mut self) {
        if matches!(self, QuantumAccount::WaitingBrowser | QuantumAccount::Verifying) {
            *self = QuantumAccount::SignedOut { error: None };
        }
    }

    /// Loopback return accepted (state/iss verified): exchange + whoami + vault run now.
    pub fn mark_verifying(&mut self) -> Result<(), AccountError> {
        if matches!(self, QuantumAccount::WaitingBrowser) {
            *self = QuantumAccount::Verifying;
            Ok(())
        } else {
            Err(AccountError::BrowserFailed)
        }
    }

    /// Restore-from-vault arms the same whoami gate; the vault alone never connects.
    pub fn mark_restoring(&mut self) -> Result<(), AccountError> {
        if matches!(self, QuantumAccount::Unknown | QuantumAccount::SignedOut { .. }) {
            *self = QuantumAccount::Verifying;
            Ok(())
        } else {
            Err(AccountError::BrowserFailed)
        }
    }

    /// **The only door to `SignedIn`.** Requires the `Verifying` state (a completed PKCE
    /// exchange or an armed vault restore in this process) and a [`WhoamiProof`] minted
    /// from the server's whoami response. Any other state refuses and signs out.
    pub fn apply_whoami(&mut self, proof: WhoamiProof, granted_scopes: Vec<String>, refresh_persisted: bool) -> Result<(), AccountError> {
        if !matches!(self, QuantumAccount::Verifying) {
            *self = QuantumAccount::SignedOut { error: Some(AccountError::WhoamiRefused) };
            return Err(AccountError::WhoamiRefused);
        }
        *self = QuantumAccount::SignedIn(SignedInSession { account: proof.email, scopes: granted_scopes, is_admin: proof.is_admin, refresh_persisted });
        Ok(())
    }

    /// Any failure after a flow started: back to signed out with an honest generic error,
    /// no role or account kept. A proven session is not torn down by a stray failure.
    pub fn fail(&mut self, error: AccountError) {
        if !self.is_signed_in() {
            *self = QuantumAccount::SignedOut { error: Some(error) };
        }
    }

    pub fn request_revoke(&mut self) {
        if let QuantumAccount::SignedIn(session) = self {
            *self = QuantumAccount::ConfirmRevoke(session.clone());
        }
    }

    pub fn cancel_revoke(&mut self) {
        if let QuantumAccount::ConfirmRevoke(session) = self {
            *self = QuantumAccount::SignedIn(session.clone());
        }
    }

    /// Confirmed in the UI: local state cleared immediately. Returns `true` so the caller
    /// opens the Quantum permissions page, where the grant itself is revoked; the backend
    /// [`sign_out`] additionally revokes tokens and erases the vault, reporting honestly.
    /// This never claims the server confirmed anything.
    pub fn confirm_revoke(&mut self) -> bool {
        if matches!(self, QuantumAccount::ConfirmRevoke(_)) {
            *self = QuantumAccount::SignedOut { error: None };
            true
        } else {
            false
        }
    }

    /// Whether `scope` is granted; write includes read, as on the server. `quantum:full`
    /// is never honoured here: it is never requested and never a valid grant for this app.
    pub fn granted(&self, scope: &str) -> bool {
        let session = match self {
            QuantumAccount::SignedIn(s) | QuantumAccount::ConfirmRevoke(s) => s,
            _ => return false,
        };
        session.scopes.iter().any(|s| s == scope)
            || scope.strip_suffix(":read").is_some_and(|base| session.scopes.iter().any(|s| s == &format!("{base}:write")))
    }

    pub fn is_signed_in(&self) -> bool {
        matches!(self, QuantumAccount::SignedIn(_) | QuantumAccount::ConfirmRevoke(_))
    }

    pub fn session(&self) -> Option<&SignedInSession> {
        match self {
            QuantumAccount::SignedIn(s) | QuantumAccount::ConfirmRevoke(s) => Some(s),
            _ => None,
        }
    }

    pub fn error(&self) -> Option<AccountError> {
        match self {
            QuantumAccount::SignedOut { error } => *error,
            _ => None,
        }
    }
}

// ---------------------------------------------------------------------------
// Validation helpers (mirror the Python regexes/bounds exactly)
// ---------------------------------------------------------------------------

/// `^[A-Za-z0-9][A-Za-z0-9._-]{2,127}$`
pub fn valid_client_id(id: &str) -> bool {
    let b = id.as_bytes();
    (3..=128).contains(&b.len()) && b[0].is_ascii_alphanumeric() && b[1..].iter().all(|c| c.is_ascii_alphanumeric() || matches!(c, b'.' | b'_' | b'-'))
}

/// `^quantum:(hub|releases|chat|wiki|search|ecosystem|yourcut):(read|write)$`
pub fn valid_scope(scope: &str) -> bool {
    SERVICES.iter().any(|s| scope == s.scope(false) || scope == s.scope(true))
}

/// Non-empty, every scope allowed, deduplicated (order kept). `quantum:full` is refused.
pub fn validate_scopes(scopes: &[String]) -> Result<Vec<String>, AccountError> {
    if scopes.is_empty() || scopes.iter().any(|s| !valid_scope(s)) {
        return Err(AccountError::ServerUnreachable);
    }
    let mut out: Vec<String> = Vec::new();
    for s in scopes {
        if !out.contains(s) {
            out.push(s.clone());
        }
    }
    Ok(out)
}

/// `^[^\s]{16,8192}$` (chars, as in Python).
fn valid_token(token: &str) -> bool {
    let n = token.chars().count();
    (16..=MAX_TOKEN_CHARS).contains(&n) && !token.chars().any(char::is_whitespace)
}

/// Authorization code: `^[^\s]{8,2048}$`.
fn valid_code(code: &str) -> bool {
    let n = code.chars().count();
    (8..=2048).contains(&n) && !code.chars().any(char::is_whitespace)
}

/// Normalized (trimmed, lowercased) email or `None`; local prefill / whoami display only,
/// never a privilege. Mirrors the Python `^[^@\s]+@[^@\s]+\.[^@\s]+$`, max 254.
pub fn normalize_email(raw: &str) -> Option<String> {
    let email = raw.trim().to_lowercase();
    if email.len() > 254 || email.chars().any(char::is_whitespace) {
        return None;
    }
    let (local, domain) = email.split_once('@')?;
    if local.is_empty() || domain.contains('@') {
        return None;
    }
    let (host, tld) = domain.rsplit_once('.')?;
    if host.is_empty() || tld.is_empty() {
        return None;
    }
    Some(email)
}

fn json_object(status: u16, body: &[u8]) -> Result<serde_json::Map<String, serde_json::Value>, AccountError> {
    if status != 200 || body.len() > MAX_RESPONSE_BYTES {
        return Err(AccountError::ServerUnreachable);
    }
    let value: serde_json::Value = serde_json::from_slice(body).map_err(|_| AccountError::ServerUnreachable)?;
    match value {
        serde_json::Value::Object(map) => Ok(map),
        _ => Err(AccountError::ServerUnreachable),
    }
}

// ---------------------------------------------------------------------------
// Whoami gatekeeper + token response (sealed proofs/grants, redacted Debug)
// ---------------------------------------------------------------------------

/// Proof that the server confirmed the session. Sealed: only [`parse_whoami_response`]
/// mints one, and only the backend transport may feed it a real whoami response.
pub struct WhoamiProof {
    email: Option<String>,
    is_admin: bool,
}

impl fmt::Debug for WhoamiProof {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        f.debug_struct("WhoamiProof").field("is_admin", &self.is_admin).finish_non_exhaustive()
    }
}

/// Validate a whoami response: 200, JSON object, `authenticated` the boolean `true`
/// (the string `"true"`, `1`, missing, malformed JSON, non-200: all refused). Email is
/// display-only and normalized; a malformed email refuses the whole proof, as in Python.
/// `is_admin` only from `role == "admin"` exactly.
pub fn parse_whoami_response(status: u16, body: &[u8]) -> Result<WhoamiProof, AccountError> {
    let map = json_object(status, body).map_err(|_| AccountError::WhoamiRefused)?;
    if map.get("authenticated") != Some(&serde_json::Value::Bool(true)) {
        return Err(AccountError::WhoamiRefused);
    }
    let email = match map.get("email") {
        None | Some(serde_json::Value::Null) => None,
        Some(serde_json::Value::String(s)) if s.trim().is_empty() => None,
        Some(serde_json::Value::String(s)) => Some(normalize_email(s).ok_or(AccountError::WhoamiRefused)?),
        Some(_) => return Err(AccountError::WhoamiRefused),
    };
    let is_admin = map.get("role").and_then(|v| v.as_str()) == Some("admin");
    Ok(WhoamiProof { email, is_admin })
}

/// Validated `/token` grant. Tokens are sealed and never shown by `Debug`.
pub struct TokenGrant {
    access_token: String,
    refresh_token: Option<String>,
    scopes: Vec<String>,
    expires_in_secs: u64,
}

impl fmt::Debug for TokenGrant {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        f.debug_struct("TokenGrant")
            .field("scopes", &self.scopes)
            .field("expires_in_secs", &self.expires_in_secs)
            .field("has_refresh_token", &self.refresh_token.is_some())
            .finish_non_exhaustive()
    }
}

impl TokenGrant {
    pub fn scopes(&self) -> &[String] {
        &self.scopes
    }
    pub fn expires_in_secs(&self) -> u64 {
        self.expires_in_secs
    }
    pub fn has_refresh_token(&self) -> bool {
        self.refresh_token.is_some()
    }
}

/// Validate a `/token` response against the requested scopes: 200, bounded JSON object,
/// `token_type=Bearer` (case-insensitive), bounded tokens, `0 < expires_in <= 86400`
/// (boolean refused), granted scopes a non-empty subset of requested (absent `scope`
/// means identical to requested, RFC 6749) — anything more is refused as a block.
/// A role/email in this response is never read: it proves nothing.
pub fn parse_token_response(status: u16, body: &[u8], requested: &[String]) -> Result<TokenGrant, AccountError> {
    let requested = validate_scopes(requested)?;
    let map = json_object(status, body)?;
    let bearer = map.get("token_type").and_then(|v| v.as_str()).is_some_and(|t| t.eq_ignore_ascii_case("bearer"));
    if !bearer {
        return Err(AccountError::ServerUnreachable);
    }
    let access_token = map.get("access_token").and_then(|v| v.as_str()).filter(|t| valid_token(t)).ok_or(AccountError::ServerUnreachable)?.to_string();
    let refresh_token = match map.get("refresh_token") {
        None | Some(serde_json::Value::Null) => None,
        Some(serde_json::Value::String(s)) if valid_token(s) => Some(s.clone()),
        Some(_) => return Err(AccountError::ServerUnreachable),
    };
    let expires_in_secs = match map.get("expires_in") {
        Some(serde_json::Value::Number(n)) => {
            let v = n.as_f64().ok_or(AccountError::ServerUnreachable)?;
            if !(v > 0.0 && v <= MAX_EXPIRES_IN_SECS as f64) {
                return Err(AccountError::ServerUnreachable);
            }
            v as u64
        }
        _ => return Err(AccountError::ServerUnreachable),
    };
    let scopes = match map.get("scope") {
        None | Some(serde_json::Value::Null) => requested.clone(),
        Some(serde_json::Value::String(s)) => {
            let granted: Vec<String> = s.split_whitespace().map(str::to_string).collect();
            if granted.is_empty() || granted.iter().any(|g| !requested.contains(g)) {
                return Err(AccountError::ServerUnreachable);
            }
            validate_scopes(&granted)?
        }
        Some(_) => return Err(AccountError::ServerUnreachable),
    };
    Ok(TokenGrant { access_token, refresh_token, scopes, expires_in_secs })
}

// ---------------------------------------------------------------------------
// PKCE flow + loopback return
// ---------------------------------------------------------------------------

/// One in-flight PKCE flow. Verifier/state are sealed, single-use, redacted in `Debug`,
/// and consumed by [`PkceFlow::validate_callback`]; a second return is a replay.
pub struct PkceFlow {
    client_id: String,
    redirect_uri: String,
    scopes: Vec<String>,
    verifier: String,
    state: String,
}

impl fmt::Debug for PkceFlow {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        f.debug_struct("PkceFlow").field("scopes", &self.scopes).finish_non_exhaustive()
    }
}

/// The single loopback return, as parsed from the callback query. The code is sealed
/// until the backend exchanges it; `Debug` never shows it.
#[derive(Clone)]
pub struct Callback {
    code: Option<String>,
    state: Option<String>,
    iss: Option<String>,
    error: Option<String>,
}

impl fmt::Debug for Callback {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        f.debug_struct("Callback").field("has_code", &self.code.is_some()).field("error", &self.error).finish_non_exhaustive()
    }
}

impl Callback {
    /// Parse a callback query string. A duplicated parameter is ambiguous and refused;
    /// unknown parameters are ignored (never trusted), as in the Python listener.
    pub fn from_query(query: &str) -> Result<Callback, AccountError> {
        let mut seen: Vec<String> = Vec::new();
        let mut cb = Callback { code: None, state: None, iss: None, error: None };
        for pair in query.split('&').filter(|p| !p.is_empty()) {
            let (key, value) = pair.split_once('=').unwrap_or((pair, ""));
            let key = percent_decode(key).ok_or(AccountError::BrowserFailed)?;
            if seen.contains(&key) {
                return Err(AccountError::BrowserFailed);
            }
            seen.push(key.clone());
            let value = percent_decode(value).ok_or(AccountError::BrowserFailed)?;
            match key.as_str() {
                "code" => cb.code = Some(value),
                "state" => cb.state = Some(value),
                "iss" => cb.iss = Some(value),
                "error" => cb.error = Some(value),
                _ => {}
            }
        }
        Ok(cb)
    }
}

/// Form fields for the `/token` code exchange. Contains secrets: redacted `Debug`,
/// to be sent only in a TLS POST body to the pinned issuer, never in a URL or log.
pub struct ExchangeRequest {
    pub form: Vec<(String, String)>,
    client_id: String,
    scopes: Vec<String>,
}

impl fmt::Debug for ExchangeRequest {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        f.debug_struct("ExchangeRequest").field("scopes", &self.scopes).finish_non_exhaustive()
    }
}

impl PkceFlow {
    /// Start a flow from caller-supplied entropy (64 verifier bytes, 32 state bytes, as
    /// in Python `token_urlsafe(64)` / `token_urlsafe(32)`). The redirect URI must be the
    /// ephemeral loopback one from [`LoopbackListener`]; anything else is refused.
    pub fn begin_with_entropy(
        client_id: &str,
        redirect_uri: &str,
        scopes: &[String],
        verifier_entropy: &[u8],
        state_entropy: &[u8],
    ) -> Result<PkceFlow, AccountError> {
        if !valid_client_id(client_id) || !valid_loopback_redirect(redirect_uri) {
            return Err(AccountError::ClientNotRegistered);
        }
        if verifier_entropy.len() < 32 || state_entropy.len() < 16 {
            return Err(AccountError::EntropyUnavailable);
        }
        Ok(PkceFlow {
            client_id: client_id.to_string(),
            redirect_uri: redirect_uri.to_string(),
            scopes: validate_scopes(scopes)?,
            verifier: base64url(verifier_entropy),
            state: base64url(state_entropy),
        })
    }

    /// Start a flow with OS entropy (`/dev/urandom` on Unix). Platforms without a wired
    /// entropy source in this crate refuse instead of improvising randomness; the native
    /// shell must inject entropy there (see checkpoint blocages).
    pub fn begin(client_id: &str, redirect_uri: &str, scopes: &[String]) -> Result<PkceFlow, AccountError> {
        let verifier = os_entropy(64)?;
        let state = os_entropy(32)?;
        PkceFlow::begin_with_entropy(client_id, redirect_uri, scopes, &verifier, &state)
    }

    /// S256 challenge: `base64url(sha256(verifier))` without padding (RFC 7636).
    pub fn code_challenge(&self) -> String {
        pkce_challenge(&self.verifier)
    }

    pub fn scopes(&self) -> &[String] {
        &self.scopes
    }

    /// The pinned-issuer `/authorize` URL for the system browser. `login_hint` is only
    /// the locally prefilled email (validated, no privilege); the verifier never leaves
    /// this process — only its S256 challenge is in the URL.
    pub fn authorize_url(&self, login_hint: Option<&str>) -> String {
        let mut params: Vec<(&str, String)> = vec![
            ("response_type", "code".into()),
            ("client_id", self.client_id.clone()),
            ("redirect_uri", self.redirect_uri.clone()),
            ("scope", self.scopes.join(" ")),
            ("state", self.state.clone()),
            ("code_challenge", self.code_challenge()),
            ("code_challenge_method", "S256".into()),
            ("resource", AUTH_URL.into()),
        ];
        if let Some(email) = login_hint.and_then(normalize_email) {
            params.push(("login_hint", email));
        }
        let query = params.iter().map(|(k, v)| format!("{}={}", percent_encode(k), percent_encode(v))).collect::<Vec<_>>().join("&");
        format!("{AUTHORIZE_URL}?{query}")
    }

    /// Verify the loopback return and consume the flow (single use). `state` must match
    /// in constant time and `iss`, when present, must be the pinned issuer; any mismatch,
    /// server `error`, or malformed code refuses **before any server call**.
    pub fn validate_callback(self, callback: &Callback) -> Result<ExchangeRequest, AccountError> {
        if callback.error.is_some() {
            return Err(AccountError::BrowserFailed);
        }
        let state_ok = callback.state.as_deref().is_some_and(|s| constant_time_eq(s.as_bytes(), self.state.as_bytes()));
        if !state_ok {
            return Err(AccountError::BrowserFailed);
        }
        if callback.iss.as_deref().is_some_and(|iss| iss != ISSUER) {
            return Err(AccountError::BrowserFailed);
        }
        let code = callback.code.clone().filter(|c| valid_code(c)).ok_or(AccountError::BrowserFailed)?;
        Ok(ExchangeRequest {
            form: vec![
                ("grant_type".into(), "authorization_code".into()),
                ("code".into(), code),
                ("redirect_uri".into(), self.redirect_uri.clone()),
                ("client_id".into(), self.client_id.clone()),
                ("code_verifier".into(), self.verifier.clone()),
                ("resource".into(), AUTH_URL.into()),
            ],
            client_id: self.client_id.clone(),
            scopes: self.scopes.clone(),
        })
    }
}

/// Only `http://127.0.0.1:<port>/oauth/callback` (ephemeral port) is a valid redirect.
pub fn valid_loopback_redirect(uri: &str) -> bool {
    let Some(rest) = uri.strip_prefix("http://127.0.0.1:") else { return false };
    let Some((port, path)) = rest.split_once('/') else { return false };
    format!("/{path}") == LOOPBACK_PATH && port.parse::<u16>().is_ok_and(|p| p != 0) && port.chars().all(|c| c.is_ascii_digit())
}

/// Minimal secret-free return page: no external resource, no code/state re-displayed.
pub const LOOPBACK_PAGE: &str = "<!doctype html><html lang=\"fr\"><meta charset=\"utf-8\">\
<title>YourCut AI</title><p>Retour reçu. Vous pouvez fermer cet onglet et revenir à YourCut AI.</p></html>";

/// HTTP response for the loopback return, with the anti-leak headers of the contract.
pub fn loopback_response() -> Vec<u8> {
    format!(
        "HTTP/1.1 200 OK\r\nContent-Type: text/html; charset=utf-8\r\nContent-Length: {}\r\n\
Cache-Control: no-store\r\nReferrer-Policy: no-referrer\r\n\
Content-Security-Policy: default-src 'none'\r\nConnection: close\r\n\r\n{}",
        LOOPBACK_PAGE.len(),
        LOOPBACK_PAGE
    )
    .into_bytes()
}

/// Parse one HTTP request head from the loopback socket. Returns `Ok(None)` for a
/// parasite request (wrong path/method: caller answers 404 and keeps waiting, bounded),
/// `Ok(Some(callback))` for the exact callback path, `Err` for a malformed/oversized head.
/// The request target (which carries the code) is never logged or echoed anywhere.
pub fn parse_loopback_request(head: &[u8]) -> Result<Option<Callback>, AccountError> {
    if head.len() > 8192 {
        return Err(AccountError::BrowserFailed);
    }
    let text = std::str::from_utf8(head).map_err(|_| AccountError::BrowserFailed)?;
    let line = text.lines().next().ok_or(AccountError::BrowserFailed)?;
    let mut parts = line.split_whitespace();
    let (method, target) = (parts.next(), parts.next());
    let (Some("GET"), Some(target)) = (method, target) else {
        return Ok(None);
    };
    let (path, query) = target.split_once('?').unwrap_or((target, ""));
    if path != LOOPBACK_PATH {
        return Ok(None);
    }
    Callback::from_query(query).map(Some)
}

/// Ephemeral loopback listener on `127.0.0.1` (native only; the web build has no socket
/// and must refuse). One valid return is accepted; parasite requests are bounded.
#[cfg(not(target_arch = "wasm32"))]
pub struct LoopbackListener {
    listener: std::net::TcpListener,
    redirect_uri: String,
}

#[cfg(not(target_arch = "wasm32"))]
impl LoopbackListener {
    pub fn bind() -> Result<LoopbackListener, AccountError> {
        let listener = std::net::TcpListener::bind(("127.0.0.1", 0)).map_err(|_| AccountError::BrowserFailed)?;
        let port = listener.local_addr().map_err(|_| AccountError::BrowserFailed)?.port();
        listener.set_nonblocking(true).map_err(|_| AccountError::BrowserFailed)?;
        Ok(LoopbackListener { listener, redirect_uri: format!("http://127.0.0.1:{port}{LOOPBACK_PATH}") })
    }

    pub fn redirect_uri(&self) -> &str {
        &self.redirect_uri
    }

    /// Wait at most `timeout` (capped at [`BROWSER_TIMEOUT`]) for the single return.
    pub fn wait_for_callback(&self, timeout: Duration) -> Result<Callback, AccountError> {
        use std::io::{Read, Write};
        let deadline = std::time::Instant::now() + timeout.min(BROWSER_TIMEOUT);
        let mut parasites = 0;
        loop {
            if std::time::Instant::now() >= deadline || parasites > 5 {
                return Err(AccountError::BrowserFailed);
            }
            match self.listener.accept() {
                Ok((mut stream, _)) => {
                    let _ = stream.set_read_timeout(Some(Duration::from_secs(2)));
                    let mut buf = Vec::new();
                    let mut chunk = [0u8; 1024];
                    while buf.len() <= 8192 && !buf.windows(4).any(|w| w == b"\r\n\r\n") {
                        match stream.read(&mut chunk) {
                            Ok(0) => break,
                            Ok(n) => buf.extend_from_slice(&chunk[..n]),
                            Err(_) => break,
                        }
                    }
                    match parse_loopback_request(&buf) {
                        Ok(Some(callback)) => {
                            let _ = stream.write_all(&loopback_response());
                            return Ok(callback);
                        }
                        Ok(None) => {
                            parasites += 1;
                            let _ = stream.write_all(b"HTTP/1.1 404 Not Found\r\nContent-Length: 0\r\nConnection: close\r\n\r\n");
                        }
                        Err(e) => return Err(e),
                    }
                }
                Err(ref e) if e.kind() == std::io::ErrorKind::WouldBlock => {
                    std::thread::sleep(Duration::from_millis(25));
                }
                Err(_) => return Err(AccountError::BrowserFailed),
            }
        }
    }
}

// ---------------------------------------------------------------------------
// OS vault trait (contract §3) + interoperable envelope
// ---------------------------------------------------------------------------

/// Refresh-token envelope, sealed and redacted. Serialized form is byte-compatible with
/// the Python vault: `{"v":1,"client_id":…,"scopes":[…],"refresh_token":…}` stored under
/// service [`VAULT_SERVICE`], account = `client_id`.
pub struct RefreshEnvelope {
    client_id: String,
    scopes: Vec<String>,
    refresh_token: String,
}

impl fmt::Debug for RefreshEnvelope {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        f.debug_struct("RefreshEnvelope").field("scopes", &self.scopes).finish_non_exhaustive()
    }
}

impl RefreshEnvelope {
    pub fn new(client_id: &str, scopes: &[String], refresh_token: &str) -> Result<RefreshEnvelope, AccountError> {
        if !valid_client_id(client_id) || !valid_token(refresh_token) {
            return Err(AccountError::VaultFailed);
        }
        Ok(RefreshEnvelope {
            client_id: client_id.to_string(),
            scopes: validate_scopes(scopes).map_err(|_| AccountError::VaultFailed)?,
            refresh_token: refresh_token.to_string(),
        })
    }

    pub fn scopes(&self) -> &[String] {
        &self.scopes
    }

    /// Exact JSON value handed to the OS vault (secret: stdin/native API only, never argv,
    /// never a file, never an environment variable, never a log).
    pub fn encode(&self) -> String {
        serde_json::json!({
            "v": 1,
            "client_id": self.client_id,
            "scopes": self.scopes,
            "refresh_token": self.refresh_token,
        })
        .to_string()
    }

    /// Strict decode: bounded, JSON object, exactly the four keys, version 1, same
    /// `client_id`, allowed scopes, well-formed token. Anything else is refused.
    pub fn decode(raw: &str, expected_client_id: &str) -> Result<RefreshEnvelope, AccountError> {
        if raw.len() > MAX_ENVELOPE_BYTES || !valid_client_id(expected_client_id) {
            return Err(AccountError::VaultFailed);
        }
        let value: serde_json::Value = serde_json::from_str(raw).map_err(|_| AccountError::VaultFailed)?;
        let map = value.as_object().ok_or(AccountError::VaultFailed)?;
        let keys: Vec<&str> = map.keys().map(String::as_str).collect();
        if keys.len() != 4 || !["v", "client_id", "scopes", "refresh_token"].iter().all(|k| keys.contains(k)) {
            return Err(AccountError::VaultFailed);
        }
        if map.get("v").and_then(|v| v.as_u64()) != Some(1) || map.get("client_id").and_then(|v| v.as_str()) != Some(expected_client_id) {
            return Err(AccountError::VaultFailed);
        }
        let scopes: Vec<String> = map
            .get("scopes")
            .and_then(|v| v.as_array())
            .ok_or(AccountError::VaultFailed)?
            .iter()
            .map(|v| v.as_str().map(str::to_string).ok_or(AccountError::VaultFailed))
            .collect::<Result<_, _>>()?;
        let refresh_token = map.get("refresh_token").and_then(|v| v.as_str()).ok_or(AccountError::VaultFailed)?;
        RefreshEnvelope::new(expected_client_id, &scopes, refresh_token)
    }
}

/// Platform OS vault hook. Backends: macOS Keychain, Windows Credential Manager, Linux
/// Secret Service, Android Keystore (the Rust side owns Android; Python does not).
/// **Fail-closed, no fallback**: absent/locked/failed = error, the session is abandoned
/// and tokens revoked — never a silent downgrade to file/env/preferences/journal.
/// Secrets never travel in argv (stdin or native API) nor in errors/`Debug`.
pub trait RefreshVault {
    fn store_refresh(&self, client_id: &str, scopes: &[String], refresh_token: &str) -> Result<(), AccountError>;
    fn load_refresh(&self, client_id: &str) -> Result<Option<RefreshEnvelope>, AccountError>;
    /// Returns whether an envelope was actually erased (honest reporting).
    fn erase_refresh(&self, client_id: &str) -> Result<bool, AccountError>;
}

/// Honest default until the native shell wires a platform backend: everything refuses.
/// With this vault a sign-in that requires persistence is abandoned, never degraded.
pub struct UnavailableVault;

impl RefreshVault for UnavailableVault {
    fn store_refresh(&self, _client_id: &str, _scopes: &[String], _refresh_token: &str) -> Result<(), AccountError> {
        Err(AccountError::VaultUnavailable)
    }
    fn load_refresh(&self, _client_id: &str) -> Result<Option<RefreshEnvelope>, AccountError> {
        Err(AccountError::VaultUnavailable)
    }
    fn erase_refresh(&self, _client_id: &str) -> Result<bool, AccountError> {
        Err(AccountError::VaultUnavailable)
    }
}

// ---------------------------------------------------------------------------
// Backend orchestration (injected transport + vault; UI does no I/O)
// ---------------------------------------------------------------------------

/// HTTPS transport to the pinned issuer, injected by the native shell. Implementations
/// must: only call [`TOKEN_URL`]/[`WHOAMI_URL`]/[`REVOKE_URL`], refuse redirects, bound
/// responses to [`MAX_RESPONSE_BYTES`], never log form fields or the Authorization header.
pub trait QuantumTransport {
    /// POST a form to the token or revoke endpoint; returns (status, bounded body).
    fn post_form(&self, url: &str, form: &[(String, String)]) -> Result<(u16, Vec<u8>), AccountError>;
    /// GET whoami with the access token as Bearer; returns (status, bounded body).
    fn get_whoami(&self, access_token: &str) -> Result<(u16, Vec<u8>), AccountError>;
}

/// Live backend session: tokens in memory only, sealed, redacted, never serialized.
pub struct BackendSession {
    client_id: String,
    scopes: Vec<String>,
    access_token: String,
    refresh_token: Option<String>,
    refresh_persisted: bool,
}

impl fmt::Debug for BackendSession {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        f.debug_struct("BackendSession").field("scopes", &self.scopes).field("refresh_persisted", &self.refresh_persisted).finish_non_exhaustive()
    }
}

impl BackendSession {
    pub fn scopes(&self) -> &[String] {
        &self.scopes
    }
    pub fn refresh_persisted(&self) -> bool {
        self.refresh_persisted
    }
}

/// Honest revocation outcome: local always cleared, vault/server only when confirmed.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub struct RevokeOutcome {
    pub local_cleared: bool,
    pub vault_erased: bool,
    pub server_confirmed: bool,
}

fn revoke_best_effort(transport: &dyn QuantumTransport, client_id: &str, refresh: Option<&str>, access: Option<&str>) -> bool {
    let mut confirmed = true;
    let mut any = false;
    for token in [refresh, access].into_iter().flatten() {
        any = true;
        let form = vec![("token".to_string(), token.to_string()), ("client_id".to_string(), client_id.to_string())];
        match transport.post_form(REVOKE_URL, &form) {
            Ok((200, _)) => {}
            _ => confirmed = false,
        }
    }
    any && confirmed
}

/// Finish a sign-in: verify callback (no server call on mismatch) → exchange code →
/// **whoami gatekeeper** → store refresh in vault (when a vault is required) → only then
/// `SignedIn`. `vault: None` means explicit memory-only (`refresh_persisted == false`,
/// the UI says reconnection is required); `Some(vault)` with no refresh token issued, or
/// a vault failure, abandons the session and revokes the tokens best-effort.
pub fn finish_sign_in(
    state: &mut QuantumAccount,
    flow: PkceFlow,
    callback: &Callback,
    transport: &dyn QuantumTransport,
    vault: Option<&dyn RefreshVault>,
) -> Result<BackendSession, AccountError> {
    let exchange = match flow.validate_callback(callback) {
        Ok(exchange) => exchange,
        Err(e) => {
            state.fail(e);
            return Err(e);
        }
    };
    if let Err(e) = state.mark_verifying() {
        state.fail(e);
        return Err(e);
    }
    let grant = transport.post_form(TOKEN_URL, &exchange.form).and_then(|(status, body)| parse_token_response(status, &body, &exchange.scopes));
    let grant = match grant {
        Ok(grant) => grant,
        Err(e) => {
            state.fail(e);
            return Err(e);
        }
    };
    let proof = transport.get_whoami(&grant.access_token).and_then(|(status, body)| parse_whoami_response(status, &body));
    let proof = match proof {
        Ok(proof) => proof,
        Err(e) => {
            revoke_best_effort(transport, &exchange.client_id, grant.refresh_token.as_deref(), Some(&grant.access_token));
            state.fail(e);
            return Err(e);
        }
    };
    let refresh_persisted = match vault {
        None => false,
        Some(vault) => {
            let stored = grant
                .refresh_token
                .as_deref()
                .ok_or(AccountError::VaultFailed)
                .and_then(|refresh| vault.store_refresh(&exchange.client_id, &grant.scopes, refresh));
            match stored {
                Ok(()) => true,
                Err(e) => {
                    revoke_best_effort(transport, &exchange.client_id, grant.refresh_token.as_deref(), Some(&grant.access_token));
                    state.fail(e);
                    return Err(e);
                }
            }
        }
    };
    state.apply_whoami(proof, grant.scopes.clone(), refresh_persisted)?;
    Ok(BackendSession {
        client_id: exchange.client_id.clone(),
        scopes: grant.scopes.clone(),
        access_token: grant.access_token.clone(),
        refresh_token: grant.refresh_token.clone(),
        refresh_persisted,
    })
}

/// Restore at launch: absent envelope = `Ok(None)`, **no network call**, state untouched.
/// Present = refresh grant → rotation re-stored in the vault immediately → whoami
/// gatekeeper → `SignedIn`. Any failure after reading erases the envelope (a rotated or
/// revoked refresh is never replayed), revokes best-effort, and signs out. The vault
/// alone never connects anyone.
pub fn restore_session(
    state: &mut QuantumAccount,
    client_id: &str,
    transport: &dyn QuantumTransport,
    vault: &dyn RefreshVault,
) -> Result<Option<BackendSession>, AccountError> {
    if !valid_client_id(client_id) {
        state.fail(AccountError::ClientNotRegistered);
        return Err(AccountError::ClientNotRegistered);
    }
    let envelope = match vault.load_refresh(client_id) {
        Ok(Some(envelope)) => envelope,
        Ok(None) => return Ok(None),
        Err(e) => {
            state.fail(e);
            return Err(e);
        }
    };
    let abandon = |state: &mut QuantumAccount, e: AccountError| {
        let _ = vault.erase_refresh(client_id);
        state.fail(e);
        e
    };
    if let Err(e) = state.mark_restoring() {
        return Err(abandon(state, e));
    }
    let form = vec![
        ("grant_type".to_string(), "refresh_token".to_string()),
        ("refresh_token".to_string(), envelope.refresh_token.clone()),
        ("client_id".to_string(), client_id.to_string()),
        ("scope".to_string(), envelope.scopes.join(" ")),
    ];
    let grant = transport.post_form(TOKEN_URL, &form).and_then(|(status, body)| parse_token_response(status, &body, &envelope.scopes));
    let grant = match grant {
        Ok(grant) => grant,
        Err(_) => return Err(abandon(state, AccountError::RevokedOrExpired)),
    };
    // Rotation first: the new refresh replaces the old in the vault before whoami.
    let rotated = grant.refresh_token.as_deref().ok_or(AccountError::VaultFailed).and_then(|refresh| vault.store_refresh(client_id, &grant.scopes, refresh));
    if let Err(e) = rotated {
        revoke_best_effort(transport, client_id, grant.refresh_token.as_deref(), Some(&grant.access_token));
        return Err(abandon(state, e));
    }
    let proof = transport.get_whoami(&grant.access_token).and_then(|(status, body)| parse_whoami_response(status, &body));
    let proof = match proof {
        Ok(proof) => proof,
        Err(e) => {
            revoke_best_effort(transport, client_id, grant.refresh_token.as_deref(), Some(&grant.access_token));
            return Err(abandon(state, e));
        }
    };
    state.apply_whoami(proof, grant.scopes.clone(), true)?;
    Ok(Some(BackendSession {
        client_id: client_id.to_string(),
        scopes: grant.scopes.clone(),
        access_token: grant.access_token.clone(),
        refresh_token: grant.refresh_token.clone(),
        refresh_persisted: true,
    }))
}

/// Sign out: local state cleared immediately, vault erased, then `POST /revoke`
/// (refresh first, then access). The outcome says honestly what was confirmed.
pub fn sign_out(state: &mut QuantumAccount, session: BackendSession, transport: &dyn QuantumTransport, vault: Option<&dyn RefreshVault>) -> RevokeOutcome {
    *state = QuantumAccount::SignedOut { error: None };
    let vault_erased = vault.map(|v| v.erase_refresh(&session.client_id).unwrap_or(false)).unwrap_or(false);
    let server_confirmed = revoke_best_effort(transport, &session.client_id, session.refresh_token.as_deref(), Some(&session.access_token));
    RevokeOutcome { local_cleared: true, vault_erased, server_confirmed }
}

/// Revoke the persisted refresh without a live session ("forget this device").
pub fn forget_persisted(client_id: &str, transport: &dyn QuantumTransport, vault: &dyn RefreshVault) -> RevokeOutcome {
    let envelope = vault.load_refresh(client_id).ok().flatten();
    let vault_erased = vault.erase_refresh(client_id).unwrap_or(false);
    let server_confirmed = match &envelope {
        Some(envelope) => revoke_best_effort(transport, client_id, Some(&envelope.refresh_token), None),
        None => false,
    };
    RevokeOutcome { local_cleared: true, vault_erased, server_confirmed }
}

// ---------------------------------------------------------------------------
// The only persistable record: choice + local prefill (never connected state)
// ---------------------------------------------------------------------------

/// Welcome choice persisted locally. Contains no token, role, or connected flag, and its
/// strict parser refuses any such key: a restored file can never fabricate a session or
/// an admin. `email_prefill` is local config only, empty by default, no privilege.
#[derive(Clone, Debug, PartialEq, Eq)]
pub struct PersistedChoice {
    /// `Some(true)` = chose the Quantum account, `Some(false)` = local, `None` = unknown.
    pub chose_account: Option<bool>,
    pub email_prefill: String,
}

impl PersistedChoice {
    pub fn encode(&self) -> String {
        let choix = match self.chose_account {
            Some(true) => serde_json::Value::String("compte".into()),
            Some(false) => serde_json::Value::String("local".into()),
            None => serde_json::Value::Null,
        };
        serde_json::json!({
            "schema": PERSISTED_SCHEMA,
            "choix": choix,
            "email_prefill": self.email_prefill,
        })
        .to_string()
    }

    pub fn decode(raw: &str) -> Result<PersistedChoice, AccountError> {
        if raw.len() > MAX_ENVELOPE_BYTES {
            return Err(AccountError::ServerUnreachable);
        }
        let value: serde_json::Value = serde_json::from_str(raw).map_err(|_| AccountError::ServerUnreachable)?;
        let map = value.as_object().ok_or(AccountError::ServerUnreachable)?;
        const FORBIDDEN: &[&str] = &[
            "token",
            "jeton",
            "secret",
            "password",
            "mot_de_passe",
            "code",
            "api_key",
            "refresh_token",
            "access_token",
            "role",
            "admin",
            "est_admin",
            "connecte",
            "authenticated",
            "code_verifier",
            "state",
            "client_id",
        ];
        if map.keys().any(|k| FORBIDDEN.contains(&k.as_str()))
            || map.keys().any(|k| !["schema", "choix", "email_prefill"].contains(&k.as_str()))
            || map.get("schema").and_then(|v| v.as_str()) != Some(PERSISTED_SCHEMA)
        {
            return Err(AccountError::ServerUnreachable);
        }
        let chose_account = match map.get("choix") {
            None | Some(serde_json::Value::Null) => None,
            Some(serde_json::Value::String(s)) if s == "compte" => Some(true),
            Some(serde_json::Value::String(s)) if s == "local" => Some(false),
            Some(_) => return Err(AccountError::ServerUnreachable),
        };
        let email_prefill = match map.get("email_prefill") {
            None | Some(serde_json::Value::Null) => String::new(),
            Some(serde_json::Value::String(s)) if s.trim().is_empty() => String::new(),
            Some(serde_json::Value::String(s)) => normalize_email(s).ok_or(AccountError::ServerUnreachable)?,
            Some(_) => return Err(AccountError::ServerUnreachable),
        };
        Ok(PersistedChoice { chose_account, email_prefill })
    }

    /// State at launch from this record: `compte` restarts signed out until a fresh
    /// whoami-proven flow or vault restore; it never restarts connected.
    pub fn initial_state(&self) -> QuantumAccount {
        match self.chose_account {
            Some(true) => QuantumAccount::SignedOut { error: None },
            Some(false) => QuantumAccount::LocalWithoutAccount,
            None => QuantumAccount::Unknown,
        }
    }
}

// ---------------------------------------------------------------------------
// Small crypto/encoding primitives (no new dependency in the UI crate)
// ---------------------------------------------------------------------------

/// PKCE S256 challenge for a verifier (RFC 7636 test vector covered in tests).
pub fn pkce_challenge(verifier: &str) -> String {
    base64url(&sha256(verifier.as_bytes()))
}

fn base64url(data: &[u8]) -> String {
    const ALPHABET: &[u8] = b"ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789-_";
    let mut out = String::new();
    for chunk in data.chunks(3) {
        let b = [chunk[0], *chunk.get(1).unwrap_or(&0), *chunk.get(2).unwrap_or(&0)];
        let n = ((b[0] as u32) << 16) | ((b[1] as u32) << 8) | b[2] as u32;
        out.push(ALPHABET[(n >> 18) as usize & 63] as char);
        out.push(ALPHABET[(n >> 12) as usize & 63] as char);
        if chunk.len() > 1 {
            out.push(ALPHABET[(n >> 6) as usize & 63] as char);
        }
        if chunk.len() > 2 {
            out.push(ALPHABET[n as usize & 63] as char);
        }
    }
    out
}

fn percent_encode(raw: &str) -> String {
    let mut out = String::new();
    for &b in raw.as_bytes() {
        match b {
            b'A'..=b'Z' | b'a'..=b'z' | b'0'..=b'9' | b'-' | b'.' | b'_' | b'~' => out.push(b as char),
            _ => out.push_str(&format!("%{b:02X}")),
        }
    }
    out
}

fn percent_decode(raw: &str) -> Option<String> {
    let bytes = raw.as_bytes();
    let mut out = Vec::new();
    let mut i = 0;
    while i < bytes.len() {
        match bytes[i] {
            b'%' => {
                let hex = raw.get(i + 1..i + 3)?;
                out.push(u8::from_str_radix(hex, 16).ok()?);
                i += 3;
            }
            b'+' => {
                out.push(b' ');
                i += 1;
            }
            b => {
                out.push(b);
                i += 1;
            }
        }
    }
    String::from_utf8(out).ok()
}

fn constant_time_eq(a: &[u8], b: &[u8]) -> bool {
    if a.len() != b.len() {
        return false;
    }
    a.iter().zip(b).fold(0u8, |acc, (x, y)| acc | (x ^ y)) == 0
}

#[cfg(unix)]
fn os_entropy(n: usize) -> Result<Vec<u8>, AccountError> {
    use std::io::Read;
    let mut buf = vec![0u8; n];
    std::fs::File::open("/dev/urandom").and_then(|mut f| f.read_exact(&mut buf)).map_err(|_| AccountError::EntropyUnavailable)?;
    Ok(buf)
}

#[cfg(not(unix))]
fn os_entropy(_n: usize) -> Result<Vec<u8>, AccountError> {
    Err(AccountError::EntropyUnavailable)
}

/// SHA-256 (FIPS 180-4), small self-contained implementation so the UI crate needs no
/// new dependency for the PKCE challenge. Verified against known vectors in tests.
fn sha256(data: &[u8]) -> [u8; 32] {
    const K: [u32; 64] = [
        0x428a2f98, 0x71374491, 0xb5c0fbcf, 0xe9b5dba5, 0x3956c25b, 0x59f111f1, 0x923f82a4, 0xab1c5ed5, 0xd807aa98, 0x12835b01, 0x243185be, 0x550c7dc3,
        0x72be5d74, 0x80deb1fe, 0x9bdc06a7, 0xc19bf174, 0xe49b69c1, 0xefbe4786, 0x0fc19dc6, 0x240ca1cc, 0x2de92c6f, 0x4a7484aa, 0x5cb0a9dc, 0x76f988da,
        0x983e5152, 0xa831c66d, 0xb00327c8, 0xbf597fc7, 0xc6e00bf3, 0xd5a79147, 0x06ca6351, 0x14292967, 0x27b70a85, 0x2e1b2138, 0x4d2c6dfc, 0x53380d13,
        0x650a7354, 0x766a0abb, 0x81c2c92e, 0x92722c85, 0xa2bfe8a1, 0xa81a664b, 0xc24b8b70, 0xc76c51a3, 0xd192e819, 0xd6990624, 0xf40e3585, 0x106aa070,
        0x19a4c116, 0x1e376c08, 0x2748774c, 0x34b0bcb5, 0x391c0cb3, 0x4ed8aa4a, 0x5b9cca4f, 0x682e6ff3, 0x748f82ee, 0x78a5636f, 0x84c87814, 0x8cc70208,
        0x90befffa, 0xa4506ceb, 0xbef9a3f7, 0xc67178f2,
    ];
    let mut h: [u32; 8] = [0x6a09e667, 0xbb67ae85, 0x3c6ef372, 0xa54ff53a, 0x510e527f, 0x9b05688c, 0x1f83d9ab, 0x5be0cd19];
    let bit_len = (data.len() as u64).wrapping_mul(8);
    let mut msg = data.to_vec();
    msg.push(0x80);
    while msg.len() % 64 != 56 {
        msg.push(0);
    }
    msg.extend_from_slice(&bit_len.to_be_bytes());
    for block in msg.chunks_exact(64) {
        let mut w = [0u32; 64];
        for i in 0..16 {
            w[i] = u32::from_be_bytes([block[4 * i], block[4 * i + 1], block[4 * i + 2], block[4 * i + 3]]);
        }
        for i in 16..64 {
            let s0 = w[i - 15].rotate_right(7) ^ w[i - 15].rotate_right(18) ^ (w[i - 15] >> 3);
            let s1 = w[i - 2].rotate_right(17) ^ w[i - 2].rotate_right(19) ^ (w[i - 2] >> 10);
            w[i] = w[i - 16].wrapping_add(s0).wrapping_add(w[i - 7]).wrapping_add(s1);
        }
        let (mut a, mut b, mut c, mut d, mut e, mut f, mut g, mut hh) = (h[0], h[1], h[2], h[3], h[4], h[5], h[6], h[7]);
        for i in 0..64 {
            let s1 = e.rotate_right(6) ^ e.rotate_right(11) ^ e.rotate_right(25);
            let ch = (e & f) ^ (!e & g);
            let t1 = hh.wrapping_add(s1).wrapping_add(ch).wrapping_add(K[i]).wrapping_add(w[i]);
            let s0 = a.rotate_right(2) ^ a.rotate_right(13) ^ a.rotate_right(22);
            let maj = (a & b) ^ (a & c) ^ (b & c);
            let t2 = s0.wrapping_add(maj);
            hh = g;
            g = f;
            f = e;
            e = d.wrapping_add(t1);
            d = c;
            c = b;
            b = a;
            a = t1.wrapping_add(t2);
        }
        for (slot, v) in h.iter_mut().zip([a, b, c, d, e, f, g, hh]) {
            *slot = slot.wrapping_add(v);
        }
    }
    let mut out = [0u8; 32];
    for (i, v) in h.iter().enumerate() {
        out[4 * i..4 * i + 4].copy_from_slice(&v.to_be_bytes());
    }
    out
}

// ---------------------------------------------------------------------------
// Welcome / account screens (Settings ▸ Quantum Account + accueil states)
// ---------------------------------------------------------------------------

fn line(ui: &mut egui::Ui, text: String) {
    Text::new(UiLabel::from(text)).show(ui);
}

/// The page body. Returns nothing: it edits no preference, so OK/Cancel of the Settings
/// window never save or undo the account state. No password, token or code field exists;
/// sign-in is the system-browser PKCE flow driven by the backend, and while the official
/// client is unregistered the button refuses honestly instead of opening a page that
/// cannot connect anything. "Continue without account" is always visible on welcome.
pub fn show(app: &mut FilmcraftApp, state: &mut QuantumAccount, ui: &mut egui::Ui) {
    line(
        ui,
        tl!("One Quantum account for the whole ecosystem: Quantum AI, Wiki-AI, Quantum Search and YourCut AI share the same sign-in and the same permissions page.").to_string(),
    );
    line(ui, tl!("Sign-in happens in your system browser. YourCut AI never asks for, sees or stores your password.").to_string());
    line(ui, tlf!("Sign-in page: {domain}", domain = AUTH_DOMAIN));

    match state.clone() {
        QuantumAccount::Unknown | QuantumAccount::SignedOut { .. } => {
            if let Some(error) = state.error() {
                line(ui, error.message().to_string());
            } else {
                line(ui, tl!("Status: not signed in. Editing works fully offline without an account.").to_string());
            }
            if Button::new(UiLabel::from(tl!("Sign in with Quantum in your browser").to_string()))
                .variant(Variant::PRIMARY)
                .automation_key("settings.quantum.signIn")
                .show(ui)
                .clicked()
            {
                // Fail-closed while CLIENT_ID is None: honest error, nothing opened/sent.
                // Once registered, the backend runs loopback PKCE + whoami from here.
                let _ = state.request_sign_in();
            }
            if Button::new(UiLabel::from(tl!("Continue without an account").to_string()))
                .variant(Variant::GHOST)
                .automation_key("settings.quantum.continueLocal")
                .show(ui)
                .clicked()
            {
                state.continue_without_account();
            }
        }
        QuantumAccount::LocalWithoutAccount => {
            line(ui, tl!("You are using YourCut AI without an account: everything stays on this computer.").to_string());
            if Button::new(UiLabel::from(tl!("Sign in with Quantum in your browser").to_string()))
                .variant(Variant::PRIMARY)
                .automation_key("settings.quantum.signIn")
                .show(ui)
                .clicked()
            {
                let _ = state.request_sign_in();
            }
        }
        QuantumAccount::WaitingBrowser => {
            line(
                ui,
                tl!("Waiting for sign-in in your browser… Finish there, then come back. There is no code to copy or paste; this page waits at most 5 minutes.")
                    .to_string(),
            );
            if Button::new(UiLabel::from(tl!("Cancel sign-in").to_string())).automation_key("settings.quantum.cancel").show(ui).clicked() {
                state.cancel_waiting();
            }
        }
        QuantumAccount::Verifying => {
            line(ui, tl!("Verifying your account with Quantum…").to_string());
        }
        QuantumAccount::SignedIn(session) => {
            match session.account() {
                Some(account) => line(ui, tlf!("Signed in as {account}.", account = account)),
                None => line(ui, tl!("Signed in with Quantum.").to_string()),
            }
            if session.is_admin() {
                line(ui, tl!("Administrator (confirmed by the Quantum server).").to_string());
            }
            if !session.refresh_persisted() {
                line(ui, tl!("This session is not saved on this computer: you will need to sign in again at the next launch.").to_string());
            }
            if Button::new(UiLabel::from(tl!("Manage permissions in your browser").to_string())).automation_key("settings.quantum.manage").show(ui).clicked() {
                crate::links::open(app, ui.ctx(), AUTH_URL);
            }
            if Button::new(UiLabel::from(tl!("Revoke access…").to_string()))
                .variant(Variant::GHOST)
                .automation_key("settings.quantum.revoke")
                .show(ui)
                .clicked()
            {
                state.request_revoke();
            }
        }
        QuantumAccount::ConfirmRevoke(session) => {
            let account = session.account().unwrap_or("Quantum");
            line(
                ui,
                tlf!(
                    "Revoke access for {account}? This signs this app out immediately and opens the Quantum permissions page in your browser, where you confirm the revocation itself. Your projects stay on this computer.",
                    account = account
                ),
            );
            if Button::new(UiLabel::from(tl!("Revoke and open the permissions page").to_string()))
                .variant(Variant::PRIMARY)
                .automation_key("settings.quantum.revokeConfirm")
                .show(ui)
                .clicked()
                && state.confirm_revoke()
            {
                crate::links::open(app, ui.ctx(), AUTH_URL);
            }
            if Button::new(UiLabel::from(tl!("Keep access").to_string())).automation_key("settings.quantum.revokeCancel").show(ui).clicked() {
                state.cancel_revoke();
            }
        }
    }

    line(ui, tl!("Services").to_string());
    for service in SERVICES {
        let status = if service.local_only {
            tl!("local only — MCP backend not deployed yet")
        } else if state.is_signed_in() {
            tl!("signed in — live status not checked yet")
        } else {
            tl!("not signed in")
        };
        line(ui, format!("{} — {}", crate::i18n::t(service.label), status));
    }

    line(ui, tl!("Permissions (scopes)").to_string());
    line(
        ui,
        tl!("You choose these on the Quantum sign-in page, per service: read, or write (which includes read). A permission alone never approves a change: every write still needs your approval of the exact plan.").to_string(),
    );
    for service in SERVICES {
        for write in [false, true] {
            let scope = service.scope(write);
            let granted = if state.is_signed_in() { if state.granted(&scope) { tl!("granted") } else { tl!("not granted") } } else { tl!("chosen at sign-in") };
            line(ui, format!("{scope} — {granted}"));
        }
    }
    if !state.is_signed_in() {
        line(ui, tl!("Revoking access becomes available here once you are signed in; until then there is nothing to revoke.").to_string());
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::cell::RefCell;

    const CLIENT: &str = "yourcut-native-test";
    const REDIRECT: &str = "http://127.0.0.1:49152/oauth/callback";
    const ACCESS: &str = "access-token-0123456789abcdef";
    const REFRESH: &str = "refresh-token-0123456789abcdef";

    fn scopes() -> Vec<String> {
        vec!["quantum:yourcut:read".to_string()]
    }

    fn flow() -> PkceFlow {
        PkceFlow::begin_with_entropy(CLIENT, REDIRECT, &scopes(), &[7u8; 64], &[9u8; 32]).unwrap()
    }

    fn callback_for(flow: &PkceFlow) -> Callback {
        Callback::from_query(&format!("code=auth-code-123456&state={}&iss={}", flow.state, percent_encode(ISSUER))).unwrap()
    }

    fn waiting() -> QuantumAccount {
        let mut state = QuantumAccount::default();
        state.request_sign_in_with_client(Some(CLIENT)).unwrap();
        state
    }

    #[derive(Default)]
    struct FakeTransport {
        token: RefCell<Vec<(u16, Vec<u8>)>>,
        whoami: RefCell<Vec<(u16, Vec<u8>)>>,
        calls: RefCell<Vec<String>>,
        revoke_status: u16,
    }

    impl FakeTransport {
        fn ok(whoami: &str) -> FakeTransport {
            FakeTransport {
                token: RefCell::new(vec![(
                    200,
                    format!(
                        r#"{{"access_token":"{ACCESS}","refresh_token":"{REFRESH}","token_type":"Bearer","expires_in":3600,"scope":"quantum:yourcut:read","role":"admin"}}"#
                    )
                    .into_bytes(),
                )]),
                whoami: RefCell::new(vec![(200, whoami.as_bytes().to_vec())]),
                calls: RefCell::new(Vec::new()),
                revoke_status: 200,
            }
        }
    }

    impl QuantumTransport for FakeTransport {
        fn post_form(&self, url: &str, _form: &[(String, String)]) -> Result<(u16, Vec<u8>), AccountError> {
            self.calls.borrow_mut().push(url.to_string());
            if url == REVOKE_URL {
                return Ok((self.revoke_status, b"{}".to_vec()));
            }
            let mut queue = self.token.borrow_mut();
            if queue.is_empty() {
                return Err(AccountError::ServerUnreachable);
            }
            Ok(queue.remove(0))
        }
        fn get_whoami(&self, _access_token: &str) -> Result<(u16, Vec<u8>), AccountError> {
            self.calls.borrow_mut().push(WHOAMI_URL.to_string());
            let mut queue = self.whoami.borrow_mut();
            if queue.is_empty() {
                return Err(AccountError::ServerUnreachable);
            }
            Ok(queue.remove(0))
        }
    }

    #[derive(Default)]
    struct FakeVault {
        stored: RefCell<Option<String>>,
        fail_store: bool,
    }

    impl RefreshVault for FakeVault {
        fn store_refresh(&self, client_id: &str, scopes: &[String], refresh_token: &str) -> Result<(), AccountError> {
            if self.fail_store {
                return Err(AccountError::VaultFailed);
            }
            *self.stored.borrow_mut() = Some(RefreshEnvelope::new(client_id, scopes, refresh_token)?.encode());
            Ok(())
        }
        fn load_refresh(&self, client_id: &str) -> Result<Option<RefreshEnvelope>, AccountError> {
            match &*self.stored.borrow() {
                None => Ok(None),
                Some(raw) => RefreshEnvelope::decode(raw, client_id).map(Some),
            }
        }
        fn erase_refresh(&self, _client_id: &str) -> Result<bool, AccountError> {
            Ok(self.stored.borrow_mut().take().is_some())
        }
    }

    #[test]
    fn services_and_scopes_match_the_mcp_contract() {
        let ids: Vec<&str> = SERVICES.iter().map(|s| s.id).collect();
        assert_eq!(ids, ["chat", "wiki", "search", "hub", "releases", "ecosystem", "yourcut"]);
        let yourcut = SERVICES.iter().find(|s| s.id == "yourcut").unwrap();
        assert!(yourcut.local_only, "YourCut MCP is local only, not deployed");
        assert_eq!(yourcut.scope(false), "quantum:yourcut:read");
        assert!(AUTH_URL.starts_with("https://"));
        assert!(valid_scope("quantum:yourcut:write"));
        assert!(!valid_scope("quantum:full"));
        assert!(!valid_scope("quantum:admin:read"));
        assert!(CLIENT_ID.is_none(), "no official client registered yet: fail closed");
    }

    #[test]
    fn welcome_states_and_unregistered_client_fail_closed() {
        let mut state = QuantumAccount::default();
        assert_eq!(state, QuantumAccount::Unknown);
        assert_eq!(state.request_sign_in(), Err(AccountError::ClientNotRegistered));
        assert_eq!(state.error(), Some(AccountError::ClientNotRegistered));
        assert!(!state.is_signed_in(), "refused sign-in never fabricates a session");
        state.continue_without_account();
        assert_eq!(state, QuantumAccount::LocalWithoutAccount);
        // With a registered client, waiting is still not signed in; cancel returns out.
        let mut state = waiting();
        assert_eq!(state, QuantumAccount::WaitingBrowser);
        assert!(!state.granted("quantum:yourcut:read"));
        state.cancel_waiting();
        assert_eq!(state, QuantumAccount::SignedOut { error: None });
        state.request_revoke();
        assert!(!state.confirm_revoke(), "revocation without a session is a no-op");
    }

    #[test]
    fn connected_state_is_not_serializable_by_construction() {
        // The sealed session has no public constructor and no serde derive in this module;
        // the only persistable record refuses every secret/privilege key.
        let source = include_str!("quantum_account.rs");
        let derive = concat!("#[derive(Clone, Debug, Default, PartialEq, Ser", "ialize, Deser", "ialize)]");
        assert!(!source.contains(derive), "connected state must not derive serde");
        for raw in [
            r#"{"schema":"yourcut.connexion.accueil/1","choix":"compte","connecte":true}"#,
            r#"{"schema":"yourcut.connexion.accueil/1","choix":"compte","role":"admin"}"#,
            r#"{"schema":"yourcut.connexion.accueil/1","choix":"compte","refresh_token":"x"}"#,
            r#"{"schema":"autre/9","choix":"compte"}"#,
        ] {
            assert!(PersistedChoice::decode(raw).is_err(), "refused: {raw}");
        }
        let choice = PersistedChoice::decode(r#"{"schema":"yourcut.connexion.accueil/1","choix":"compte","email_prefill":"  Personne@Exemple.fr "}"#).unwrap();
        assert_eq!(choice.email_prefill, "personne@exemple.fr");
        assert_eq!(choice.initial_state(), QuantumAccount::SignedOut { error: None }, "compte restarts signed out");
        assert_eq!(PersistedChoice::decode(&choice.encode()).unwrap(), choice);
    }

    #[test]
    fn whoami_is_the_only_gatekeeper_and_admin_comes_from_it_alone() {
        // Malformed / refused whoami payloads never mint a proof.
        for (status, body) in [
            (200, br#"{"authenticated":"true","role":"admin"}"#.as_slice()),
            (200, br#"{"authenticated":1}"#.as_slice()),
            (200, br#"{"authenticated":false}"#.as_slice()),
            (401, br#"{"authenticated":true}"#.as_slice()),
            (200, b"not json".as_slice()),
            (200, br#"{"authenticated":true,"email":"pas-un-email"}"#.as_slice()),
        ] {
            assert!(parse_whoami_response(status, body).is_err());
        }
        // A proof cannot be applied outside Verifying (no click/file fabrication).
        let proof = parse_whoami_response(200, br#"{"authenticated":true,"email":"a@exemple.fr","role":"admin"}"#).unwrap();
        let mut state = QuantumAccount::default();
        assert!(state.apply_whoami(proof, scopes(), true).is_err());
        assert!(!state.is_signed_in());
        // Full fake flow: /token claims admin, whoami says user -> not admin.
        let transport = FakeTransport::ok(r#"{"authenticated":true,"email":"a@exemple.fr","role":"user"}"#);
        let vault = FakeVault::default();
        let f = flow();
        let cb = callback_for(&f);
        let mut state = waiting();
        let session = finish_sign_in(&mut state, f, &cb, &transport, Some(&vault)).unwrap();
        assert!(state.is_signed_in());
        assert!(!state.session().unwrap().is_admin(), "role in /token is ignored");
        assert!(state.session().unwrap().refresh_persisted());
        assert!(session.refresh_persisted());
        assert!(vault.stored.borrow().is_some(), "refresh stored before SignedIn");
        // Admin only via whoami role == "admin" exactly.
        let transport = FakeTransport::ok(r#"{"authenticated":true,"role":"admin"}"#);
        let f = flow();
        let cb = callback_for(&f);
        let mut state = waiting();
        finish_sign_in(&mut state, f, &cb, &transport, None).unwrap();
        assert!(state.session().unwrap().is_admin());
        assert!(!state.session().unwrap().refresh_persisted(), "memory-only is explicit");
    }

    #[test]
    fn whoami_refusal_and_vault_failure_abandon_and_revoke() {
        // Whoami refused: no session, tokens revoked best-effort, nothing in vault.
        let transport = FakeTransport::ok(r#"{"authenticated":false}"#);
        let vault = FakeVault::default();
        let f = flow();
        let cb = callback_for(&f);
        let mut state = waiting();
        assert_eq!(finish_sign_in(&mut state, f, &cb, &transport, Some(&vault)).err(), Some(AccountError::WhoamiRefused));
        assert!(!state.is_signed_in());
        assert!(vault.stored.borrow().is_none());
        assert!(transport.calls.borrow().iter().any(|u| u == REVOKE_URL), "revoked best-effort");
        // Vault failure at sign-in: session abandoned and revoked, nothing stored.
        let transport = FakeTransport::ok(r#"{"authenticated":true}"#);
        let vault = FakeVault { stored: RefCell::new(None), fail_store: true };
        let f = flow();
        let cb = callback_for(&f);
        let mut state = waiting();
        assert!(finish_sign_in(&mut state, f, &cb, &transport, Some(&vault)).is_err());
        assert!(!state.is_signed_in());
        assert!(transport.calls.borrow().iter().any(|u| u == REVOKE_URL));
        // Unavailable vault (platform backend not wired) also fails closed.
        let transport = FakeTransport::ok(r#"{"authenticated":true}"#);
        let f = flow();
        let cb = callback_for(&f);
        let mut state = waiting();
        assert_eq!(finish_sign_in(&mut state, f, &cb, &transport, Some(&UnavailableVault)).err(), Some(AccountError::VaultUnavailable));
        assert!(!state.is_signed_in());
    }

    #[test]
    fn pkce_rfc7636_vector_and_pinned_authorize_url() {
        // RFC 7636 appendix B vector.
        assert_eq!(pkce_challenge("dBjftJeZ4CVP-mB92K27uhbUJU1p1r_wW1gFWFOEjXk"), "E9Melhoa2OwvFrEMTJguCHaoeK1t8URWbuGJSstw-cM");
        assert_eq!(sha256(b"abc").iter().map(|b| format!("{b:02x}")).collect::<String>(), "ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad");
        let f = flow();
        let url = f.authorize_url(Some("Personne@Exemple.fr"));
        assert!(url.starts_with(&format!("{AUTHORIZE_URL}?")), "{url}");
        for needle in [
            "response_type=code",
            "code_challenge_method=S256",
            "scope=quantum%3Ayourcut%3Aread",
            "redirect_uri=http%3A%2F%2F127.0.0.1%3A49152%2Foauth%2Fcallback",
            "login_hint=personne%40exemple.fr",
        ] {
            assert!(url.contains(needle), "missing {needle} in {url}");
        }
        assert!(!url.contains(&f.verifier), "verifier never leaves the process");
        // Non-loopback redirect, full scope and weak entropy are refused.
        assert!(PkceFlow::begin_with_entropy(CLIENT, "https://evil.example/cb", &scopes(), &[7u8; 64], &[9u8; 32]).is_err());
        assert!(PkceFlow::begin_with_entropy(CLIENT, REDIRECT, &["quantum:full".into()], &[7u8; 64], &[9u8; 32]).is_err());
        assert!(PkceFlow::begin_with_entropy(CLIENT, REDIRECT, &scopes(), &[7u8; 8], &[9u8; 32]).is_err());
    }

    #[test]
    fn bad_state_or_iss_makes_no_server_call() {
        for query in [
            "code=auth-code-123456&state=faux-state".to_string(),
            format!("code=auth-code-123456&state={}&iss=https%3A%2F%2Fevil.example", flow().state),
            "error=access_denied&state=x".to_string(),
            "code=a&code=b&state=x".to_string(),
        ] {
            let transport = FakeTransport::ok(r#"{"authenticated":true}"#);
            let f = flow();
            let cb = Callback::from_query(&query).unwrap_or(Callback { code: None, state: None, iss: None, error: Some("dup".into()) });
            let mut state = waiting();
            assert!(finish_sign_in(&mut state, f, &cb, &transport, None).is_err());
            assert!(transport.calls.borrow().is_empty(), "no server call on bad return: {query}");
            assert!(!state.is_signed_in());
        }
    }

    #[test]
    fn token_response_bounds_and_scope_superset_refused() {
        let requested = scopes();
        for body in [
            format!(r#"{{"access_token":"{ACCESS}","token_type":"Bearer","expires_in":3600,"scope":"quantum:yourcut:write"}}"#),
            format!(r#"{{"access_token":"{ACCESS}","token_type":"Basic","expires_in":3600}}"#),
            format!(r#"{{"access_token":"{ACCESS}","token_type":"Bearer","expires_in":0}}"#),
            format!(r#"{{"access_token":"{ACCESS}","token_type":"Bearer","expires_in":86401}}"#),
            format!(r#"{{"access_token":"{ACCESS}","token_type":"Bearer","expires_in":true}}"#),
            r#"{"access_token":"court","token_type":"Bearer","expires_in":3600}"#.to_string(),
        ] {
            assert!(parse_token_response(200, body.as_bytes(), &requested).is_err(), "{body}");
        }
        // Absent scope = requested (RFC 6749); Debug never shows the token.
        let grant =
            parse_token_response(200, format!(r#"{{"access_token":"{ACCESS}","token_type":"bearer","expires_in":3600}}"#).as_bytes(), &requested).unwrap();
        assert_eq!(grant.scopes(), requested.as_slice());
        assert!(!format!("{grant:?}").contains(ACCESS));
    }

    #[test]
    fn envelope_is_python_interoperable_and_strict() {
        let envelope = RefreshEnvelope::new(CLIENT, &scopes(), REFRESH).unwrap();
        let raw = envelope.encode();
        assert!(raw.contains(r#""v":1"#) && raw.contains(r#""client_id":"yourcut-native-test""#));
        assert!(!format!("{envelope:?}").contains(REFRESH), "Debug redacted");
        assert_eq!(RefreshEnvelope::decode(&raw, CLIENT).unwrap().scopes(), scopes().as_slice());
        for bad in [
            raw.replace(r#""v":1"#, r#""v":2"#),
            raw.replace("yourcut-native-test", "autre-client"),
            raw.replace("quantum:yourcut:read", "quantum:full"),
            format!("{} ", raw.trim_end_matches('}')) + r#","extra":1}"#,
        ] {
            assert!(RefreshEnvelope::decode(&bad, CLIENT).is_err(), "{bad}");
        }
        assert_eq!(VAULT_SERVICE, "yourcut-quantum-oauth");
    }

    #[test]
    fn restore_absent_makes_no_call_rotation_and_refusal_erase() {
        // Absent envelope: no network, state untouched.
        let transport = FakeTransport::ok(r#"{"authenticated":true}"#);
        let vault = FakeVault::default();
        let mut state = QuantumAccount::SignedOut { error: None };
        assert!(restore_session(&mut state, CLIENT, &transport, &vault).unwrap().is_none());
        assert!(transport.calls.borrow().is_empty());
        // Present: rotation re-stored, whoami gates, admin from whoami.
        *vault.stored.borrow_mut() = Some(RefreshEnvelope::new(CLIENT, &scopes(), "ancien-refresh-0123456789").unwrap().encode());
        let transport = FakeTransport::ok(r#"{"authenticated":true,"role":"admin"}"#);
        let mut state = QuantumAccount::SignedOut { error: None };
        let session = restore_session(&mut state, CLIENT, &transport, &vault).unwrap().unwrap();
        assert!(state.session().unwrap().is_admin());
        assert!(session.refresh_persisted());
        let stored = vault.stored.borrow().clone().unwrap();
        assert!(stored.contains(REFRESH), "rotated refresh replaced the old one");
        // Grant refused: envelope erased, never replayed, signed out.
        let transport = FakeTransport { token: RefCell::new(vec![(400, b"{}".to_vec())]), ..FakeTransport::default() };
        let mut state = QuantumAccount::SignedOut { error: None };
        assert_eq!(restore_session(&mut state, CLIENT, &transport, &vault).err(), Some(AccountError::RevokedOrExpired));
        assert!(vault.stored.borrow().is_none(), "envelope erased after refusal");
        assert!(!state.is_signed_in());
    }

    #[test]
    fn revoke_outcome_is_honest_online_and_offline() {
        let vault = FakeVault::default();
        *vault.stored.borrow_mut() = Some(RefreshEnvelope::new(CLIENT, &scopes(), REFRESH).unwrap().encode());
        let transport = FakeTransport::ok(r#"{"authenticated":true,"role":"user"}"#);
        let f = flow();
        let cb = callback_for(&f);
        let mut state = waiting();
        let session = finish_sign_in(&mut state, f, &cb, &transport, Some(&vault)).unwrap();
        let outcome = sign_out(&mut state, session, &transport, Some(&vault));
        assert_eq!(outcome, RevokeOutcome { local_cleared: true, vault_erased: true, server_confirmed: true });
        assert_eq!(state, QuantumAccount::SignedOut { error: None });
        // Server unreachable: local/vault still cleared, server NOT claimed confirmed.
        let mut transport = FakeTransport::ok(r#"{"authenticated":true}"#);
        transport.revoke_status = 503;
        let f = flow();
        let cb = callback_for(&f);
        let mut state = waiting();
        let session = finish_sign_in(&mut state, f, &cb, &transport, Some(&vault)).unwrap();
        let outcome = sign_out(&mut state, session, &transport, Some(&vault));
        assert!(outcome.local_cleared && outcome.vault_erased && !outcome.server_confirmed);
        // Forget persisted without a session.
        *vault.stored.borrow_mut() = Some(RefreshEnvelope::new(CLIENT, &scopes(), REFRESH).unwrap().encode());
        let outcome = forget_persisted(CLIENT, &transport, &vault);
        assert!(outcome.vault_erased && !outcome.server_confirmed);
        assert!(vault.stored.borrow().is_none());
    }

    #[test]
    fn write_includes_read_full_never_granted_and_revoke_confirms() {
        let transport = FakeTransport {
            token: RefCell::new(vec![(
                200,
                format!(r#"{{"access_token":"{ACCESS}","refresh_token":"{REFRESH}","token_type":"Bearer","expires_in":3600,"scope":"quantum:yourcut:write"}}"#)
                    .into_bytes(),
            )]),
            whoami: RefCell::new(vec![(200, br#"{"authenticated":true}"#.to_vec())]),
            calls: RefCell::new(Vec::new()),
            revoke_status: 200,
        };
        let f = PkceFlow::begin_with_entropy(CLIENT, REDIRECT, &["quantum:yourcut:write".to_string()], &[7u8; 64], &[9u8; 32]).unwrap();
        let cb = callback_for(&f);
        let mut state = waiting();
        finish_sign_in(&mut state, f, &cb, &transport, None).unwrap();
        assert!(state.granted("quantum:yourcut:read"), "write includes read");
        assert!(state.granted("quantum:yourcut:write"));
        assert!(!state.granted("quantum:wiki:read"));
        state.request_revoke();
        state.cancel_revoke();
        assert!(state.is_signed_in(), "cancelling keeps the session");
        state.request_revoke();
        assert!(state.confirm_revoke());
        assert_eq!(state, QuantumAccount::SignedOut { error: None });
    }

    #[cfg(not(target_arch = "wasm32"))]
    #[test]
    fn loopback_real_socket_exact_path_headers_and_no_code_echo() {
        use std::io::{Read, Write};
        let listener = LoopbackListener::bind().unwrap();
        assert!(valid_loopback_redirect(listener.redirect_uri()));
        let port: u16 = listener.redirect_uri().trim_start_matches("http://127.0.0.1:").trim_end_matches(LOOPBACK_PATH).parse().unwrap();
        let client = std::thread::spawn(move || {
            // Parasite first: wrong path gets 404, listener keeps waiting (bounded).
            let mut s = std::net::TcpStream::connect(("127.0.0.1", port)).unwrap();
            s.write_all(b"GET /autre HTTP/1.1\r\nHost: 127.0.0.1\r\n\r\n").unwrap();
            let mut resp = String::new();
            let _ = s.read_to_string(&mut resp);
            assert!(resp.starts_with("HTTP/1.1 404"), "{resp}");
            let mut s = std::net::TcpStream::connect(("127.0.0.1", port)).unwrap();
            s.write_all(b"GET /oauth/callback?code=code-secret-123456&state=etat-123 HTTP/1.1\r\nHost: 127.0.0.1\r\n\r\n").unwrap();
            let mut resp = String::new();
            s.read_to_string(&mut resp).unwrap();
            resp
        });
        let callback = listener.wait_for_callback(Duration::from_secs(10)).unwrap();
        assert_eq!(callback.code.as_deref(), Some("code-secret-123456"));
        let resp = client.join().unwrap();
        for header in ["Cache-Control: no-store", "Referrer-Policy: no-referrer", "Content-Security-Policy: default-src 'none'"] {
            assert!(resp.contains(header), "missing {header}");
        }
        assert!(!resp.contains("code-secret-123456"), "code never echoed in the return page");
        assert!(!format!("{callback:?}").contains("code-secret-123456"), "code never in Debug");
    }
}
