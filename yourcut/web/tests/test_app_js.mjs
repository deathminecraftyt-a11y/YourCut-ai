/* Tests unitaires des fonctions pures de app.js (Node >= 18, aucun paquet).
   Lancer : node --test yourcut/web/tests/test_app_js.mjs */
import test from "node:test";
import assert from "node:assert/strict";
import { createRequire } from "node:module";
import { readFileSync } from "node:fs";
import { fileURLToPath } from "node:url";
import { dirname, join } from "node:path";

const here = dirname(fileURLToPath(import.meta.url));
const require = createRequire(import.meta.url);
const { formatDuration, isValidProject, filterProjects, clipAtTime,
        isValidTemplate, filterTemplates, QUANTUM_SERVICES,
        QUANTUM_SERVICE_SOON, QUANTUM_OAUTH, QUANTUM_SCOPE_RE,
        isOAuthConfigured,
        resolveConsent, defaultScopes, filterGrantedScopes,
        base64UrlEncode, randomToken, pkceChallenge,
        buildAuthorizeUrl, parseCallback, validateCallback,
        normalizeLinkCode, LOGIN_HINT_KEY, DEFAULT_LOGIN_HINT,
        WELCOME_INTENTS, normalizeLoginHintEmail, resolvePrefillEmail,
        resolveAccountRole, resolveWhoami, validateTokenResponse, isFirstLaunch,
        isPendingFresh, readBoundedJson, resolveStateBadge } =
  require(join(here, "..", "app.js"));
const ETAT = "e".repeat(43);
const DEFI = "d".repeat(43);
const demo = JSON.parse(readFileSync(join(here, "..", "demo-projects.json"), "utf8"));
const catalogue = JSON.parse(
  readFileSync(join(here, "..", "templates-catalogue.json"), "utf8"));

test("formatDuration : secondes, minutes, heures", () => {
  assert.equal(formatDuration(0), "0:00");
  assert.equal(formatDuration(45), "0:45");
  assert.equal(formatDuration(754), "12:34");
  assert.equal(formatDuration(1320), "22:00");
  assert.equal(formatDuration(3725), "1:02:05");
  assert.equal(formatDuration(-5), "0:00");
  assert.equal(formatDuration("abc"), "0:00");
});

test("isValidProject : accepte la démo, rejette les données cassées", () => {
  for (const p of demo.projects) assert.equal(isValidProject(p), true, p.id);
  assert.equal(isValidProject(null), false);
  assert.equal(isValidProject({}), false);
  const broken = structuredClone(demo.projects[0]);
  broken.tracks[0].clips[0].end_s = broken.duration_s + 10;
  assert.equal(isValidProject(broken), false);
  const noTracks = structuredClone(demo.projects[0]);
  noTracks.tracks = [];
  assert.equal(isValidProject(noTracks), false);
});

test("filterProjects : format, brouillons et recherche", () => {
  const all = filterProjects(demo.projects, "", "all");
  assert.equal(all.length, demo.projects.length);
  assert.ok(filterProjects(demo.projects, "", "short").every((p) => p.format === "short"));
  assert.ok(filterProjects(demo.projects, "", "long").every((p) => p.format === "long"));
  assert.ok(filterProjects(demo.projects, "", "draft").every((p) => p.status === "draft"));
  assert.equal(filterProjects(demo.projects, "tutoriel", "all").length, 1);
  assert.equal(filterProjects(demo.projects, "zzz-absent", "all").length, 0);
  assert.deepEqual(filterProjects(null, "", "all"), []);
});

test("clipAtTime : clip vidéo courant aux bornes", () => {
  const short = demo.projects.find((p) => p.id === "demo-short-ville");
  assert.equal(clipAtTime(short, 0).label, "Accroche selfie");
  assert.equal(clipAtTime(short, 10).label, "Rue piétonne");
  assert.equal(clipAtTime(short, 44.9).label, "Plan final");
  assert.equal(clipAtTime(null, 0), null);
});

test("templates Quantum : catalogue valide, filtre par catégorie", () => {
  assert.equal(catalogue.templates.length, 6);
  for (const t of catalogue.templates) assert.equal(isValidTemplate(t), true, t.id);
  assert.equal(filterTemplates(catalogue.templates, "all").length, 6);
  assert.equal(filterTemplates(catalogue.templates, "title").length, 2);
  assert.equal(filterTemplates(catalogue.templates, "lower-third").length, 2);
  assert.equal(filterTemplates(catalogue.templates, "outro").length, 2);
  assert.equal(filterTemplates(catalogue.templates, "stat").length, 0);
  assert.deepEqual(filterTemplates(null, "all"), []);
});

test("isValidTemplate : rejette asset externe, linéaire et boîte hors cadre", () => {
  const base = catalogue.templates[0];
  const external = structuredClone(base); external.external_assets = true;
  assert.equal(isValidTemplate(external), false);
  const linear = structuredClone(base); linear.motion.entrance = "linear";
  assert.equal(isValidTemplate(linear), false);
  const offCanvas = structuredClone(base);
  offCanvas.preview.elements[0].box.x = 1.5;
  assert.equal(isValidTemplate(offCanvas), false);
  const noProps = structuredClone(base); noProps.props = [];
  assert.equal(isValidTemplate(noProps), false);
});

test("resolveConsent : écrire inclut lire, inconnus ignorés, yourcut actif", () => {
  assert.deepEqual(QUANTUM_SERVICES,
    ["chat", "wiki", "search", "hub", "releases", "yourcut"]);
  assert.equal(QUANTUM_SERVICE_SOON, null);
  assert.deepEqual(resolveConsent({}), []);
  assert.deepEqual(resolveConsent(null), []);
  assert.deepEqual(resolveConsent({ "chat:read": true }), ["quantum:chat:read"]);
  assert.deepEqual(resolveConsent({ "wiki:write": true }),
    ["quantum:wiki:read", "quantum:wiki:write"]);
  // YourCut actif : write opt-in inclut read (périmètre serveur (b)).
  assert.deepEqual(resolveConsent({ "yourcut:write": true }),
    ["quantum:yourcut:read", "quantum:yourcut:write"]);
  assert.deepEqual(resolveConsent({ "yourcut:read": true }),
    ["quantum:yourcut:read"]);
  assert.deepEqual(resolveConsent({ "inconnu:write": true, "hub:read": true }),
    ["quantum:hub:read"]);
});

test("scopes par défaut : lecture seule des 6 services, jamais full", () => {
  assert.deepEqual(defaultScopes(), [
    "quantum:chat:read", "quantum:wiki:read", "quantum:search:read",
    "quantum:hub:read", "quantum:releases:read", "quantum:yourcut:read"]);
  assert.ok(!defaultScopes().some((s) => s.includes("write") || s.includes("full")));
});

test("filterGrantedScopes : seuls les scopes connus survivent", () => {
  assert.deepEqual(
    filterGrantedScopes("quantum:chat:read quantum:full quantum:yourcut:write bidon"),
    ["quantum:chat:read", "quantum:yourcut:read", "quantum:yourcut:write"]);
  assert.deepEqual(filterGrantedScopes("quantum:search:write"),
    ["quantum:search:read", "quantum:search:write"]);
  assert.deepEqual(filterGrantedScopes(""), []);
  assert.deepEqual(filterGrantedScopes(null), []);
});

test("activation client : clientId yourcut-web epingle, allowlist stricte", () => {
  // Client pré-enregistré côté serveur (activation 2026-12-22).
  assert.equal(QUANTUM_OAUTH.issuer, "https://quantum-mcp-nlox.vercel.app");
  assert.equal(QUANTUM_OAUTH.clientId, "yourcut-web");
  assert.equal(isOAuthConfigured(), true);
  // Allowlist : tout autre clientId, meme bien forme, n'active rien.
  for (const id of ["yourcut-natif", "autre-client", null, ""]) {
    assert.equal(isOAuthConfigured({ ...QUANTUM_OAUTH, clientId: id }), false, id);
  }
  assert.equal(isOAuthConfigured({ issuer: "http://x", clientId: "yourcut-web" }), false);
  // Allowlist scopes : 6 services x read/write, jamais full.
  for (const s of ["chat", "wiki", "search", "hub", "releases", "yourcut"]) {
    assert.ok(QUANTUM_SCOPE_RE.test("quantum:" + s + ":read"), s);
    assert.ok(QUANTUM_SCOPE_RE.test("quantum:" + s + ":write"), s);
  }
  for (const s of ["quantum:full", "quantum:chat:admin",
                   "quantum:CHAT:read", "chat:read"]) {
    assert.equal(QUANTUM_SCOPE_RE.test(s), false, s);
  }
});

test("PKCE S256 : vecteur RFC 7636 et verifier 43 caractères", async () => {
  // Vecteur de l'annexe B de la RFC 7636.
  assert.equal(
    await pkceChallenge("dBjftJeZ4CVP-mB92K27uhbUJU1p1r_wW1gFWFOEjXk"),
    "E9Melhoa2OwvFrEMTJguCHaoeK1t8URWbuGJSstw-cM");
  const verifier = randomToken(32);
  assert.equal(verifier.length, 43);
  assert.match(verifier, /^[A-Za-z0-9_-]+$/);
  assert.notEqual(randomToken(32), randomToken(32));
  assert.equal(base64UrlEncode(new Uint8Array([251, 255, 254])), "-__-");
});

test("buildAuthorizeUrl : PKCE S256, state, scopes, resource", () => {
  const url = new URL(buildAuthorizeUrl({
    issuer: QUANTUM_OAUTH.issuer, clientId: "yourcut-web",
    redirectUri: "https://exemple.test/yourcut/",
    scopes: defaultScopes(), state: ETAT, challenge: DEFI,
  }));
  assert.equal(url.origin + url.pathname,
    "https://quantum-mcp-nlox.vercel.app/authorize");
  assert.equal(url.searchParams.get("response_type"), "code");
  assert.equal(url.searchParams.get("code_challenge_method"), "S256");
  assert.equal(url.searchParams.get("code_challenge"), DEFI);
  assert.equal(url.searchParams.get("state"), ETAT);
  assert.equal(url.searchParams.get("scope"), defaultScopes().join(" "));
  assert.equal(url.searchParams.get("resource"),
    "https://quantum-mcp-nlox.vercel.app/mcp");
  assert.ok(url.searchParams.get("scope").includes("quantum:yourcut:read"));
  assert.ok(!url.searchParams.get("scope").includes("write"));
});

test("callback : parse, state/iss fail-closed, erreur générique", () => {
  const cb = parseCallback("?code=code-autorisation&state=" + ETAT + "&iss=" +
    encodeURIComponent(QUANTUM_OAUTH.issuer), "");
  assert.deepEqual(validateCallback(cb, ETAT, QUANTUM_OAUTH.issuer),
    { ok: true, code: "code-autorisation" });
  assert.equal(validateCallback(cb, "a".repeat(43), QUANTUM_OAUTH.issuer).ok, false);
  assert.equal(validateCallback(cb, null, QUANTUM_OAUTH.issuer).ok, false);
  const mauvaisIss = parseCallback("?code=code-autorisation&state=" + ETAT + "&iss=https://pirate.test", "");
  assert.equal(validateCallback(mauvaisIss, ETAT, QUANTUM_OAUTH.issuer).reason, "iss");
  const refuse = parseCallback("?error=access_denied&state=" + ETAT, "");
  assert.equal(validateCallback(refuse, ETAT, QUANTUM_OAUTH.issuer).reason, "refused");
  assert.equal(parseCallback("?autre=1", "#connexion"), null);
  assert.equal(parseCallback("", ""), null);
});

test("normalizeLinkCode : XXXX-XXXX, ambigus et longueurs rejetés", () => {
  assert.equal(normalizeLinkCode("abcd2345"), "ABCD-2345");
  assert.equal(normalizeLinkCode("AB-CD 23 45"), "ABCD-2345");
  assert.equal(normalizeLinkCode("ABCD234"), null);
  assert.equal(normalizeLinkCode("ABCD23456"), null);
  assert.equal(normalizeLinkCode("O0I1L234"), null);
  assert.equal(normalizeLinkCode(""), null);
  assert.equal(normalizeLinkCode(null), null);
});

test("accueil : aucun e-mail en dur, pré-remplissage config locale vide par défaut", () => {
  // Adresse synthétique construite, jamais un e-mail réel en dur.
  const exemple = ["personne", "exemple.fr"].join("@");
  assert.equal(DEFAULT_LOGIN_HINT, "");
  assert.equal(LOGIN_HINT_KEY, "yourcut-login-hint");
  assert.deepEqual(WELCOME_INTENTS, ["signup", "signin", "local"]);
  assert.equal(normalizeLoginHintEmail("  " + exemple.toUpperCase() + " "), exemple);
  assert.equal(normalizeLoginHintEmail(""), null);
  assert.equal(normalizeLoginHintEmail("pas-un-email"), null);
  assert.equal(normalizeLoginHintEmail("a@b"), null);
  assert.equal(normalizeLoginHintEmail(null), null);
  // Pré-remplissage : config locale seulement, vide par défaut/invalide.
  assert.equal(resolvePrefillEmail(null), "");
  assert.equal(resolvePrefillEmail(""), "");
  assert.equal(resolvePrefillEmail("pas-un-email"), "");
  assert.equal(resolvePrefillEmail("  " + exemple.toUpperCase() + " "), exemple);
  // Aucun e-mail ne produit un rôle ; whoami exige authenticated===true.
  assert.equal(resolveAccountRole({ email: exemple }), null);
  assert.equal(resolveAccountRole({ email: exemple, role: "admin" }), null);
  assert.equal(resolveAccountRole({ authenticated: "true", role: "admin" }), null);
  assert.equal(resolveAccountRole({ authenticated: false, role: "admin" }), null);
  assert.equal(resolveAccountRole({ authenticated: true, role: "superadmin" }), null);
  assert.equal(resolveAccountRole({ authenticated: true, role: "Admin" }), null);
  assert.equal(resolveAccountRole(null), null);
  // Seule la réponse whoami serveur confirme un rôle.
  assert.equal(resolveAccountRole({ authenticated: true, role: "admin" }), "admin");
  assert.equal(resolveAccountRole({ authenticated: true, role: "user" }), "user");
  assert.equal(resolveAccountRole({ authenticated: true, role: "member" }), "user");
});

test("accueil : premier lancement tant que le local n'est pas choisi", () => {
  assert.equal(isFirstLaunch(null), true);
  assert.equal(isFirstLaunch(""), true);
  assert.equal(isFirstLaunch("admin"), true); // valeur forgée ignorée
  assert.equal(isFirstLaunch("local"), false);
});

test("accueil : login_hint + screen_hint seulement si valides/intention", () => {
  const base = {
    issuer: QUANTUM_OAUTH.issuer, clientId: "yourcut-web",
    redirectUri: "https://exemple.test/yourcut/",
    scopes: defaultScopes(), state: ETAT, challenge: DEFI,
  };
  const exemple = ["personne", "exemple.fr"].join("@");
  const signup = new URL(buildAuthorizeUrl({
    ...base, intent: "signup", loginHint: exemple }));
  assert.equal(signup.searchParams.get("login_hint"), exemple);
  assert.equal(signup.searchParams.get("screen_hint"), "signup");
  const signin = new URL(buildAuthorizeUrl({
    ...base, intent: "signin", loginHint: "invalide" }));
  assert.equal(signin.searchParams.get("login_hint"), null);
  assert.equal(signin.searchParams.get("screen_hint"), null);
  const sans = new URL(buildAuthorizeUrl(base));
  assert.equal(sans.searchParams.get("login_hint"), null);
  assert.equal(sans.searchParams.get("screen_hint"), null);
});

test("whoami gardien : non authentifié = aucune session, rôle serveur seul", () => {
  assert.equal(resolveWhoami(null), null);
  assert.equal(resolveWhoami({ authenticated: false, role: "admin" }), null);
  assert.equal(resolveWhoami({ authenticated: "true", role: "admin" }), null);
  assert.deepEqual(resolveWhoami({ authenticated: true, role: "admin" }),
    { authenticated: true, role: "admin" });
  // Authentifié, rôle inconnu : connecté sans privilège (pas admin).
  assert.deepEqual(resolveWhoami({ authenticated: true, role: "superadmin" }),
    { authenticated: true, role: null });
});

test("validateTokenResponse : Bearer, expiration et scopes allowlist (Tout accepter)", () => {
  const demandes = ["quantum:chat:read"];
  const ok = validateTokenResponse({
    access_token: "a".repeat(32), refresh_token: "r".repeat(32),
    token_type: "Bearer", expires_in: 900, scope: "quantum:chat:read",
    role: "admin",
  }, demandes);
  assert.equal(ok.scopes.join(" "), "quantum:chat:read");
  assert.equal(ok.role, null); // rôle /token ignoré, whoami décidera
  const base = { access_token: "a".repeat(32), token_type: "Bearer",
    expires_in: 900, scope: "quantum:chat:read" };
  assert.equal(validateTokenResponse(
    { ...base, scope: "quantum:chat:read quantum:full" }, demandes), null);
  // « Tout accepter » au consentement accorde les écritures non
  // demandées : acceptées si dans l'allowlist des 6 services.
  assert.deepEqual(validateTokenResponse(
    { ...base, scope: "quantum:yourcut:read quantum:yourcut:write" },
    demandes).scopes,
    ["quantum:yourcut:read", "quantum:yourcut:write"]);
  assert.equal(validateTokenResponse(
    { ...base, scope: "quantum:ecosystem:read" }, demandes), null);
  assert.equal(validateTokenResponse({ ...base, scope: "" }, demandes), null);
  assert.equal(validateTokenResponse(
    { ...base, token_type: "MAC" }, demandes), null);
  assert.equal(validateTokenResponse(
    { ...base, expires_in: 0 }, demandes), null);
  assert.equal(validateTokenResponse(
    { ...base, expires_in: 999999 }, demandes), null);
  assert.equal(validateTokenResponse(
    { ...base, access_token: "court" }, demandes), null);
  // scope absent = identique au demandé (RFC 6749).
  const { scope, ...sansScope } = base;
  assert.deepEqual(validateTokenResponse(sansScope, demandes).scopes, demandes);
});

test("buildAuthorizeUrl : issuer épinglé et scopes connus seulement", () => {
  const base = { clientId: "yourcut-web",
    redirectUri: "https://exemple.test/yourcut/",
    scopes: defaultScopes(), state: ETAT, challenge: DEFI };
  assert.throws(() => buildAuthorizeUrl(
    { ...base, issuer: "https://pirate.test" }));
  assert.throws(() => buildAuthorizeUrl(
    { ...base, issuer: QUANTUM_OAUTH.issuer, scopes: ["quantum:full"] }));
  assert.throws(() => buildAuthorizeUrl(
    { ...base, issuer: QUANTUM_OAUTH.issuer, clientId: null }));
  // Client hors allowlist (meme le natif) refuse cote web.
  assert.throws(() => buildAuthorizeUrl(
    { ...base, issuer: QUANTUM_OAUTH.issuer, clientId: "yourcut-natif" }));
  // yourcut:read/write admis (activation), inconnu refusé.
  assert.ok(buildAuthorizeUrl({ ...base, issuer: QUANTUM_OAUTH.issuer,
    scopes: ["quantum:yourcut:read"] }));
  assert.throws(() => buildAuthorizeUrl(
    { ...base, issuer: QUANTUM_OAUTH.issuer,
      scopes: ["quantum:inconnu:read"] }));
});

test("durcissement 2026-12-22 : callback dupliqué, pending, JSON borné", async () => {
  // Paramètre dupliqué ou code+erreur : retour ambigu refusé.
  const dup = parseCallback(
    "?code=code-un&code=code-deux&state=" + ETAT, "");
  assert.equal(validateCallback(dup, ETAT, QUANTUM_OAUTH.issuer).ok, false);
  const mixte = parseCallback(
    "?code=code-autorisation&error=access_denied&state=" + ETAT, "");
  assert.equal(validateCallback(mixte, ETAT, QUANTUM_OAUTH.issuer).ok, false);
  // Code trop court / state attendu trop court : refusés.
  assert.equal(validateCallback(
    { code: "abc", state: ETAT, iss: null, error: null },
    ETAT, QUANTUM_OAUTH.issuer).ok, false);
  // Issuer repointé même en https : jamais configuré.
  assert.equal(isOAuthConfigured(
    { issuer: "https://pirate.test", clientId: "yourcut-web" }), false);
  assert.equal(isOAuthConfigured(
    { ...QUANTUM_OAUTH, clientId: "mauvais id!" }), false);
  // Authorize : redirect http non-loopback / state court refusés.
  const base = { issuer: QUANTUM_OAUTH.issuer, clientId: "yourcut-web",
    scopes: defaultScopes(), state: ETAT, challenge: DEFI };
  assert.throws(() => buildAuthorizeUrl(
    { ...base, redirectUri: "http://exemple.test/cb" }));
  assert.throws(() => buildAuthorizeUrl(
    { ...base, redirectUri: "https://exemple.test/cb#frag" }));
  assert.throws(() => buildAuthorizeUrl(
    { ...base, redirectUri: "https://exemple.test/cb", state: "court" }));
  // Pending : futur forgé, expiré, scope full refusés ; frais accepté.
  const pending = { state: ETAT, verifier: "v".repeat(43),
    scopes: ["quantum:chat:read"], createdAt: 1000000 };
  assert.equal(isPendingFresh(pending, 1000000 + 60000), true);
  assert.equal(isPendingFresh(pending, 999999), false);
  assert.equal(isPendingFresh(pending, 1000000 + 16 * 60000), false);
  assert.equal(isPendingFresh(
    { ...pending, scopes: ["quantum:full"] }, 1000000), false);
  // /token : scopes demandés forgés (full) jamais acceptés.
  assert.equal(validateTokenResponse({
    access_token: "a".repeat(32), token_type: "Bearer",
    expires_in: 900, scope: "quantum:full",
  }, ["quantum:full"]), null);
  // JSON borné : géant ou non-JSON rejetés, normal accepté.
  const reponse = (texte) => ({ text: async () => texte });
  assert.deepEqual(await readBoundedJson(reponse('{"ok":true}')), { ok: true });
  await assert.rejects(readBoundedJson(reponse("x".repeat(70000))));
  await assert.rejects(readBoundedJson(reponse("pas du json")));
});

/* ----- Tâche 12d : appairage, contrat relais préparé ----- */
const { RELAY_CONTRACT, RELAY_ERROR_CODES, sanitizeRelayErrorCode,
        relayErrorMessage, buildRelayTransport, createDeviceLink,
        WEB_RELAY_CAPABILITIES, executeWebRelayAction } =
  require(join(here, "..", "app.js"));

test("12d contrat : branché (activation), base épinglée, repointage refusé", () => {
  assert.equal(RELAY_CONTRACT.wired, true);
  assert.equal(RELAY_CONTRACT.base, QUANTUM_OAUTH.issuer);
  assert.equal(RELAY_CONTRACT.claimPath, "/yourcut/pair/claim");
  assert.equal(RELAY_CONTRACT.pollPath, "/yourcut/device/poll");
  assert.equal(RELAY_CONTRACT.resultPath, "/yourcut/device/result");
  assert.equal(RELAY_CONTRACT.revokePath, "/yourcut/device/revoke");
  /* Écriture PWA branchée (2026-12-28) : lecture + écriture AMV,
     exactement les capacités exécutées par pwa-write.js. */
  assert.deepEqual(WEB_RELAY_CAPABILITIES, [
    "project_list", "project_get", "timeline_get", "template_list",
    "mode_list", "mode_set", "project_unified_get",
    "clip_create", "clip_update", "clip_delete",
    "template_unified_list", "template_apply",
    "template_montage_create", "export_format_list",
    "project_create", "asset_deposit_list", "asset_import",
    "asset_list", "plan_preview", "timeline_apply_operations",
    "effect_add", "transition_set", "text_update",
    "captions_update", "color_update", "music_analyze",
    "render_create", "job_status", "preset_list"
  ]);
  let appels = 0;
  const fetchInterdit = () => { appels++; return Promise.reject(new Error("live")); };
  assert.ok(buildRelayTransport(fetchInterdit));
  assert.equal(buildRelayTransport(fetchInterdit,
    { ...RELAY_CONTRACT, wired: true, base: "https://pirate.test" }), null);
  assert.equal(appels, 0);
});

test("12d codes d'erreur : allowlist 12c, le reste assaini", () => {
  for (const code of RELAY_ERROR_CODES) {
    assert.equal(sanitizeRelayErrorCode(code, 400), code);
    assert.ok(relayErrorMessage(code).length > 10, code);
  }
  assert.equal(sanitizeRelayErrorCode("chemin/secret/serveur", 500), "http_error");
  assert.equal(sanitizeRelayErrorCode(null, 401), "unauthorized");
  assert.equal(sanitizeRelayErrorCode(undefined, 403), "unauthorized");
});

test("12d sans transport : appairage honnête, aucun état créé", async () => {
  const lien = createDeviceLink(null);
  assert.deepEqual(lien.status(), { paired: false, device_id: null,
    device_name: null, paused: false, revocation: "not_checked",
    transport_wired: false, capabilities: WEB_RELAY_CAPABILITIES,
    polling: false, last_poll_ok_at: null, last_poll_error_code: null });
  const r = await lien.pair("ABCD-EFGH", "Tablette");
  assert.equal(r.ok, false);
  assert.equal(r.code, "relay_not_wired");
  assert.match(r.message, /non envoyé/);
  assert.equal(lien.status().paired, false);
  assert.equal(lien.pause().code, "not_paired");
  const rev = await lien.revoke();
  assert.equal(rev.server_revocation, "not_performed_not_paired");
});

test("12d faux serveur : appairage, pause/reprise, révocation, aucun secret exposé", async () => {
  const appels = [];
  const transport = {
    claim: async (code, name) => { appels.push(["claim", code, name]);
      return { device_id: "dev-test-1", device_token: "jeton-test-0123456789abcdef" }; },
    revoke: async (id, token) => { appels.push(["revoke", id, token]); return { status: "revoked" }; },
  };
  const lien = createDeviceLink(transport);
  const r = await lien.pair("abcd efgh", "Tablette");
  assert.deepEqual(r, { ok: true, status: "paired",
    device_id: "dev-test-1", device_name: "Tablette" });
  assert.ok(!JSON.stringify(lien.status()).includes("jeton-test"));
  assert.equal(lien.status().revocation, "not_checked");
  // Ré-appairage refusé avant réseau : code non brûlé.
  const bis = await lien.pair("JKMN-PQRS", "Autre");
  assert.equal(bis.code, "already_paired");
  assert.equal(appels.length, 1);
  assert.equal(lien.pause().status, "paused");
  assert.equal(lien.status().paused, true);
  assert.equal(lien.resume().status, "resumed");
  const rev = await lien.revoke();
  assert.equal(rev.server_revocation, "performed");
  assert.equal(lien.status().paired, false);
  assert.deepEqual(appels[1], ["revoke", "dev-test-1", "jeton-test-0123456789abcdef"]);
});

test("12d révocation injoignable : still_paired, puis oubli local honnête", async () => {
  const transport = {
    claim: async () => ({ device_id: "dev-2", device_token: "jeton-test-0123456789abcdef" }),
    revoke: async () => { const e = new Error("x"); e.code = "network_error"; throw e; },
  };
  const lien = createDeviceLink(transport);
  await lien.pair("ABCD-EFGH", "PC");
  const r = await lien.revoke();
  assert.equal(r.ok, false);
  assert.equal(r.status, "still_paired");
  assert.equal(r.server_revocation, "not_performed");
  assert.equal(lien.status().paired, true); // rien effacé
  const oublie = await lien.revoke({ forceLocal: true });
  assert.equal(oublie.ok, true);
  assert.equal(oublie.server_revocation, "not_performed");
  assert.match(oublie.message, /non confirmée/);
  assert.equal(lien.status().paired, false);
});

test("12d déjà révoqué serveur et codes d'appairage typés sans fuite", async () => {
  const transport = {
    claim: async () => { const e = new Error("/chemin/secret");
      e.code = "pairing_code_expired"; throw e; },
    revoke: async () => { const e = new Error("x"); e.code = "device_revoked"; throw e; },
  };
  const lien = createDeviceLink(transport);
  const r = await lien.pair("ABCD-EFGH", "PC");
  assert.equal(r.code, "pairing_code_expired");
  assert.ok(!r.message.includes("secret"));
  assert.equal(lien.status().paired, false);
  const lien2 = createDeviceLink({
    claim: async () => ({ device_id: "dev-3", device_token: "jeton-test-0123456789abcdef" }),
    revoke: transport.revoke,
  });
  await lien2.pair("ABCD-EFGH", "PC");
  const rev = await lien2.revoke();
  assert.equal(rev.server_revocation, "already_revoked");
  assert.equal(lien2.status().paired, false);
});

test("12d réponse claim mal formée : aucun appairage créé", async () => {
  for (const reponse of [null, {}, { device_id: "dev 1", device_token: "jeton-test-0123456789" },
                         { device_id: "dev-1", device_token: "court" }]) {
    const lien = createDeviceLink({ claim: async () => reponse, revoke: async () => ({}) });
    const r = await lien.pair("ABCD-EFGH", "PC");
    assert.equal(r.code, "invalid_response");
    assert.equal(lien.status().paired, false);
  }
});

test("12d transport fetch branché (faux fetch) : jeton en en-tête seul", async () => {
  const requetes = [];
  const fauxFetch = async (url, opts) => {
    requetes.push([url, opts]);
    const corps = url.endsWith("/claim")
      ? { device_id: "dev-9", device_token: "jeton-test-0123456789abcdef" }
      : { status: "revoked" };
    return { ok: true, status: 200, text: async () => JSON.stringify(corps) };
  };
  const transport = buildRelayTransport(fauxFetch, { ...RELAY_CONTRACT, wired: true });
  const lien = createDeviceLink(transport);
  await lien.pair("ABCD-EFGH", "Tablette");
  await lien.revoke();
  const [urlClaim, optsClaim] = requetes[0];
  assert.equal(urlClaim, QUANTUM_OAUTH.issuer + "/yourcut/pair/claim");
  assert.deepEqual(JSON.parse(optsClaim.body),
    { code: "ABCD-EFGH", device_name: "Tablette",
      capabilities: WEB_RELAY_CAPABILITIES });
  assert.equal(optsClaim.headers.Authorization, undefined);
  const [urlRevoke, optsRevoke] = requetes[1];
  assert.equal(urlRevoke, QUANTUM_OAUTH.issuer + "/yourcut/device/revoke");
  assert.equal(optsRevoke.headers.Authorization, "Bearer jeton-test-0123456789abcdef");
  assert.ok(!optsRevoke.body.includes("jeton-test"));
  for (const [, opts] of requetes) {
    assert.equal(opts.credentials, "omit");
    assert.equal(opts.redirect, "error");
    assert.equal(opts.cache, "no-store");
  }
  // Erreur serveur inconnue assainie, message serveur jamais recopié.
  const transportErr = buildRelayTransport(async () => ({
    ok: false, status: 500,
    text: async () => JSON.stringify({ error: { code: "boom", message: "/secret" } }),
  }), { ...RELAY_CONTRACT, wired: true });
  const lienErr = createDeviceLink(transportErr);
  const r = await lienErr.pair("ABCD-EFGH", "PC");
  assert.equal(r.code, "http_error");
  assert.ok(!r.message.includes("secret"));
});


test("heartbeat web : poll annonce capacités, project_list done, unsupported typé", async () => {
  const demo = JSON.parse(readFileSync(join(here, "..", "demo-projects.json"), "utf8"));
  const executor = (action, args) => executeWebRelayAction(action, args,
    { projects: demo.projects, templates: [] });
  const commandes = [
    { command_id: "cmd-1", action: "project_list", args: {} },
    { command_id: "cmd-2", action: "clip_split", args: {} },
    null,
  ];
  const resultats = [];
  const transport = {
    claim: async () => ({ device_id: "dev-web-1",
      device_token: "jeton-test-0123456789abcdef" }),
    poll: async (id, token) => {
      assert.equal(id, "dev-web-1");
      assert.ok(token.startsWith("jeton-test"));
      return { status: commandes.length ? "command" : "idle",
               command: commandes.shift() ?? null };
    },
    result: async (id, token, commandId, ok, result) => {
      resultats.push([commandId, ok, result]);
      return { status: ok ? "done" : "failed" };
    },
    revoke: async () => ({ status: "revoked" }),
  };
  const lien = createDeviceLink(transport, executor);
  // Timers factices : aucun vrai poll en boucle pendant le test.
  const timers = [];
  lien.startPolling({ setTimeout: (fn, ms) => { timers.push([fn, ms]); return timers.length; },
                      clearTimeout: () => {}, now: () => 1000 });
  await lien.pair("ABCD-EFGH", "Téléphone");
  // Laisser le premier cycle (déclenché par pair) se terminer.
  await new Promise((r) => setImmediate(r));
  await new Promise((r) => setImmediate(r));
  assert.equal(resultats.length, 1);
  assert.equal(resultats[0][0], "cmd-1");
  assert.equal(resultats[0][1], true);
  assert.ok(resultats[0][2].total >= 1);
  assert.equal(resultats[0][2].source, "yourcut-web-demo");
  assert.equal(lien.status().last_poll_ok_at, 1000);
  assert.equal(lien.status().polling, true);
  const second = await lien.pollOnce();
  assert.equal(second.status, "failed");
  assert.deepEqual(resultats[1][2], { error: { code: "unsupported_action" } });
  const idle = await lien.pollOnce();
  assert.equal(idle.status, "idle");
  lien.pause();
  assert.equal(lien.status().polling, false);
  assert.equal((await lien.pollOnce()).status, "paused");
  lien.resume();
  assert.equal(lien.status().polling, true);
  lien.stopPolling();
});

test("heartbeat web : erreur réseau backoff puis reprise wake, révocation terminale", async () => {
  let polls = 0;
  const transport = {
    claim: async () => ({ device_id: "dev-web-2",
      device_token: "jeton-test-0123456789abcdef" }),
    poll: async () => {
      polls++;
      if (polls === 1) { const e = new Error("x"); e.code = "network_error"; throw e; }
      if (polls === 2) return { status: "idle", command: null };
      return { status: "revoked", revoked: true };
    },
    result: async () => ({}),
    revoke: async () => ({}),
  };
  const lien = createDeviceLink(transport, () => ({}));
  const timers = [];
  lien.startPolling({ setTimeout: (fn, ms) => { timers.push([fn, ms]); return timers.length; },
                      clearTimeout: () => {}, now: () => 2000 });
  await lien.pair("ABCD-EFGH", "Téléphone");
  await new Promise((r) => setImmediate(r));
  await new Promise((r) => setImmediate(r));
  assert.equal(lien.status().last_poll_error_code, "network_error");
  assert.ok(timers.length >= 1); // relance planifiée (backoff)
  assert.equal(lien.wakePolling().ok, true); // reprise immédiate
  await new Promise((r) => setImmediate(r));
  await new Promise((r) => setImmediate(r));
  assert.equal(lien.status().last_poll_ok_at, 2000);
  const rev = await lien.pollOnce();
  assert.equal(rev.status, "revoked");
  assert.equal(lien.status().paired, false);
  assert.equal(lien.status().polling, false);
});

test("exécuteur web : lectures réelles, refus typés, aucun montage inventé", () => {
  const demo = JSON.parse(readFileSync(join(here, "..", "demo-projects.json"), "utf8"));
  const data = { projects: demo.projects, templates: [] };
  const liste = executeWebRelayAction("project_list", {}, data);
  assert.ok(liste.projects.length >= 1);
  const id = liste.projects[0].project_id;
  assert.equal(executeWebRelayAction("project_get", { project_id: id }, data).project_id, id);
  assert.ok(executeWebRelayAction("timeline_get", { project_id: id }, data).tracks.length >= 1);
  assert.equal(executeWebRelayAction("template_list", {}, data).total, 0);
  assert.throws(() => executeWebRelayAction("project_get", {}, data),
    (e) => e.code === "invalid_argument");
  assert.throws(() => executeWebRelayAction("project_get", { project_id: "nope" }, data),
    (e) => e.code === "project_not_found");
  assert.throws(() => executeWebRelayAction("render_batch_create", {}, data),
    (e) => e.code === "unsupported_action");
});

/* ----- Ressources clips/musique/SFX ----- */
const resources = require(join(here, "..", "app.js"));
const catalogueSources = JSON.parse(
  readFileSync(join(here, "..", "resources-catalogue.json"), "utf8"));

test("catalogue sources : valide, Pixabay en pause non connectable", () => {
  assert.equal(catalogueSources.schema, "yourcut.resources-catalogue/1");
  assert.ok(catalogueSources.sources.length >= 14);
  for (const s of catalogueSources.sources)
    assert.equal(resources.isValidResourceSource(s), true, s.id);
  const pixabay = catalogueSources.sources.find((s) => s.id === "pixabay");
  assert.equal(pixabay.acces, "pause");
  assert.equal(pixabay.import_direct, false);
  const directs = catalogueSources.sources.filter((s) => s.import_direct);
  assert.deepEqual(directs.map((s) => s.id).sort(),
    ["openverse", "wikimedia-commons"]);
  assert.ok(resources.filterResourceSources(catalogueSources.sources, "clip")
    .every((s) => s.kinds.includes("clip")));
  assert.ok(resources.filterResourceSources(catalogueSources.sources, "sfx")
    .some((s) => s.id === "lasonotheque"));
});

test("licenceGuard : CC0/CC BY acceptés, NC/ND/SA/Restricted refusés", () => {
  assert.equal(resources.licenceGuard("CC0 1.0", "cc0").ok, true);
  assert.equal(resources.licenceGuard("Public domain", "cc0").ok, true);
  assert.equal(resources.licenceGuard("CC BY 4.0", "cc0").ok, false);
  const by = resources.licenceGuard("CC BY 4.0", "commercial");
  assert.equal(by.ok, true); assert.equal(by.credit_required, true);
  for (const bad of ["CC BY-NC 4.0", "CC BY-ND 4.0", "CC BY-SA 4.0",
                     "Restricted", "", "Licence inconnue"])
    assert.equal(resources.licenceGuard(bad, "commercial").ok, false, bad);
  assert.equal(resources.licenceGuard("Licence Pexels", "manuel").ok, true);
  assert.equal(resources.licenceGuard("Licence Pexels", "commercial").ok, false);
});

test("normalisation Openverse/Wikimedia + preuve + crédits", () => {
  const ov = resources.normalizeOpenverseItem({
    title: "Whoosh", creator: "Ada", license: "by", license_version: "4.0",
    license_url: "https://creativecommons.org/licenses/by/4.0/",
    foreign_landing_url: "https://example.org/whoosh",
    url: "https://example.org/whoosh.mp3", source: "freesound",
    attribution: '"Whoosh" by Ada is licensed under CC BY 4.0.'
  }, "musique");
  assert.equal(ov.licence, "BY 4.0");
  const proof = resources.buildProofRecord(ov,
    { mode: "commercial", date: "2026-12-22T15:00:00Z", sha256: "ab".repeat(32) });
  assert.equal(proof.schema, "yourcut.asset-proof/1");
  assert.equal(proof.credit_required, true);
  assert.ok(proof.credit.includes("Ada"));
  assert.ok(resources.creditsBlock([proof]).includes("Ada"));
  const wm = resources.normalizeWikimediaPage({
    title: "File:Clouds_over_Joshua_Tree.webm",
    imageinfo: [{ url: "https://upload.wikimedia.org/clouds.webm",
      descriptionurl: "https://commons.wikimedia.org/wiki/File:Clouds.webm",
      extmetadata: {
        LicenseShortName: { value: "Public domain" },
        Artist: { value: '<a href="//x">NPS</a>' } } }]
  }, "clip");
  assert.equal(wm.author, "NPS");
  assert.equal(resources.licenceGuard(wm.licence, "cc0").ok, true);
  assert.ok(resources.buildOpenverseUrl("musique", "rain", "cc0")
    .startsWith("https://api.openverse.org/v1/audio/?"));
  assert.ok(resources.buildWikimediaUrl("clip", "clouds")
    .includes("filetype%3Avideo"));
});

test("validateManualProof : pause, NC et CC BY sans crédit refusés", () => {
  const sources = catalogueSources.sources;
  const base = { source_id: "pexels", title: "Plan ville",
    page_url: "https://www.pexels.com/video/1/", author: "Ada",
    licence: "Licence Pexels", credit: "" };
  assert.equal(resources.validateManualProof(base, sources), null);
  assert.ok(resources.validateManualProof(
    { ...base, source_id: "pixabay" }, sources).includes("pause"));
  assert.ok(resources.validateManualProof(
    { ...base, licence: "CC BY-NC 4.0" }, sources));
  assert.ok(resources.validateManualProof(
    { ...base, licence: "CC BY 4.0" }, sources).includes("crédit"));
  assert.equal(resources.validateManualProof(
    { ...base, licence: "CC BY 4.0", credit: "Ada, CC BY 4.0" }, sources), null);
});

/* ----- Effets sonores : sources auditées seulement ----- */
const sfxCatalogue = JSON.parse(
  readFileSync(join(here, "..", "sfx-catalogue.json"), "utf8"));

test("catalogue SFX : seule Freesound CC0 via Openverse connectable", () => {
  assert.equal(sfxCatalogue.schema, "yourcut.sfx-catalogue/1");
  for (const s of sfxCatalogue.sources)
    assert.equal(resources.isValidSfxSource(s), true, s.id);
  const connectables = sfxCatalogue.sources.filter((s) => s.connectable);
  assert.deepEqual(connectables.map((s) => s.id),
    ["openverse-freesound-cc0"]);
  const pixabay = sfxCatalogue.sources.find((s) => s.id === "pixabay-sfx");
  assert.equal(pixabay.audit, "pause_non_connectable");
  assert.equal(pixabay.connectable, false);
  for (const s of sfxCatalogue.sources.filter((x) => !x.connectable))
    assert.ok(s.audit.endsWith("non_connectable"), s.id);
  // Une source à auditer ne peut pas se déclarer connectable.
  assert.equal(resources.isValidSfxSource(
    { ...pixabay, connectable: true }), false);
  // Verdicts audits 2026-12-22 : statuts connus, jamais connectables,
  // même forgés en connectable.
  const verdicts = {
    "soundkit-cc0": "selection_cc0_a_embarquer_non_connectable",
    "wyzowl-sfx-kit": "pack_optionnel_non_connectable",
    "kenney-ui-audio": "pack_optionnel_non_connectable",
    "plinkfx": "pack_optionnel_non_connectable",
    "meta-oculus-audio-pack": "pack_optionnel_non_connectable",
    "mirli-soundbox": "moteur_externe_optionnel_non_connectable",
    "openshot": "moteur_separe_gpl_non_connectable",
    "lotsofsounds": "byok_non_connectable",
    "soundza-api": "byok_non_connectable",
    "arnofaure-free-sfx": "refuse_non_connectable",
    "materialfoundry": "refuse_non_connectable",
    "fiehrfly": "refuse_non_connectable",
    "muses": "refuse_non_connectable",
    "github-topics-sfx": "decouverte_seulement_non_connectable"
  };
  for (const [id, audit] of Object.entries(verdicts)) {
    const s = sfxCatalogue.sources.find((x) => x.id === id);
    assert.ok(s, id);
    assert.equal(s.audit, audit, id);
    assert.equal(s.connectable, false, id);
    assert.equal(resources.isValidSfxSource(s), true, id);
    assert.equal(resources.isValidSfxSource(
      { ...s, connectable: true }), false, id);
  }
  assert.equal(
    sfxCatalogue.integration_soundkit.fichiers_embarques, 0);
});

test("sfxGuard + buildSfxUrl : Freesound CC0, NC/ND/SA/provenance refusés", () => {
  const url = resources.buildSfxUrl("deep whoosh", "cc0");
  assert.ok(url.startsWith("https://api.openverse.org/v1/audio/?"));
  assert.ok(url.includes("source=freesound"));
  assert.ok(url.includes("license=cc0%2Cpdm"));
  assert.ok(resources.buildSfxUrl("pop", "commercial")
    .includes("license=cc0%2Cpdm%2Cby"));
  const item = (license, source) => resources.normalizeOpenverseItem({
    title: "Whoosh", creator: "Ada", license, license_version: "1.0",
    url: "https://cdn.freesound.org/x.mp3", source,
    foreign_landing_url: "https://freesound.org/s/1/"
  }, "sfx");
  const ok = item("cc0", "freesound");
  assert.equal(ok.kind, "sfx");
  assert.equal(ok.provenance, "freesound");
  assert.equal(resources.sfxGuard(ok, "cc0").ok, true);
  for (const bad of ["by-nc", "by-nd", "by-sa", "restricted", ""])
    assert.equal(resources.sfxGuard(item(bad, "freesound"), "commercial").ok,
      false, bad);
  assert.equal(resources.sfxGuard(item("cc0", "jamendo"), "cc0").ok, false);
  const by = item("by", "freesound");
  assert.equal(resources.sfxGuard(by, "cc0").ok, false);
  assert.equal(resources.sfxGuard(by, "commercial").credit_required, true);
  const proof = resources.buildProofRecord(ok,
    { mode: "cc0", date: "2026-12-22T17:00:00Z", sha256: "cd".repeat(32) });
  assert.equal(proof.kind, "sfx");
  assert.equal(proof.provenance, "freesound");
  assert.equal(proof.sha256.length, 64);
});

test("resolveStateBadge : état réel, jamais démo figée", () => {
  assert.equal(resolveStateBadge({}).label, "Éditeur local · projets démo");
  assert.equal(resolveStateBadge({ localMode: true }).label,
    "Local sans compte · éditeur local");
  assert.equal(resolveStateBadge({ connected: true, localMode: true }).label,
    "Connecté à Quantum · projets démo locaux");
  assert.equal(resolveStateBadge({ paired: true }).label,
    "Appareil appairé · heartbeat en cours");
  assert.equal(resolveStateBadge({ paired: true, paused: true, online: true }).label,
    "Appareil appairé · en pause");
  assert.equal(resolveStateBadge({ paired: true, online: true, connected: true }).label,
    "Appareil appairé · en ligne");
  assert.match(resolveStateBadge({ paired: true, online: true }).title,
    /project_list/);
});
