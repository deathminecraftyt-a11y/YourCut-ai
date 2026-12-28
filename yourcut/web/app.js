/* YourCut AI by Quantum — PWA statique : éditeur unifié 7 modes
   (core.js + editor.js, vue #editor), projets démo et modèles en
   lecture seule (sources locales demo-projects.json et
   templates-catalogue.json, généré depuis yourcut/templates/), plus
   l'écran Connexion Quantum (OAuth 2.1 + PKCE vers le MCP Quantum
   unique, tokens en mémoire seule). Hors connexion Quantum explicite,
   aucune donnée n'est envoyée. Rendu textContent (pas d'innerHTML
   pour les données) afin d'éviter toute injection depuis le JSON. */
"use strict";

/* ---------- Fonctions pures (testables sous Node) ---------- */

function formatDuration(totalSeconds) {
  var s = Math.max(0, Math.round(Number(totalSeconds) || 0));
  var h = Math.floor(s / 3600);
  var m = Math.floor((s % 3600) / 60);
  var sec = s % 60;
  var mm = h > 0 ? String(m).padStart(2, "0") : String(m);
  var ss = String(sec).padStart(2, "0");
  return h > 0 ? h + ":" + mm + ":" + ss : mm + ":" + ss;
}

function isValidProject(p) {
  return Boolean(
    p && typeof p === "object" &&
    typeof p.id === "string" && p.id.length > 0 &&
    typeof p.title === "string" && p.title.length > 0 &&
    (p.format === "short" || p.format === "long") &&
    Number.isFinite(p.duration_s) && p.duration_s > 0 &&
    Array.isArray(p.tracks) && p.tracks.length > 0 &&
    p.tracks.every(function (t) {
      return t && typeof t.name === "string" && Array.isArray(t.clips) &&
        t.clips.every(function (c) {
          return c && typeof c.label === "string" &&
            Number.isFinite(c.start_s) && Number.isFinite(c.end_s) &&
            c.start_s >= 0 && c.end_s > c.start_s && c.end_s <= p.duration_s;
        });
    })
  );
}

function filterProjects(projects, query, filter) {
  var q = String(query || "").trim().toLowerCase();
  return (Array.isArray(projects) ? projects : []).filter(function (p) {
    if (!isValidProject(p)) return false;
    if (filter === "short" && p.format !== "short") return false;
    if (filter === "long" && p.format !== "long") return false;
    if (filter === "draft" && p.status !== "draft") return false;
    if (!q) return true;
    var haystack = (p.title + " " + (p.description || "") + " " +
      (p.status_label_fr || "")).toLowerCase();
    return haystack.indexOf(q) !== -1;
  });
}

function clipAtTime(project, timeS) {
  if (!isValidProject(project)) return null;
  var video = project.tracks.filter(function (t) { return t.kind === "video"; })[0];
  var track = video || project.tracks[0];
  var found = null;
  track.clips.forEach(function (c) {
    if (timeS >= c.start_s && timeS < c.end_s) found = c;
  });
  return found;
}

var TEMPLATE_CATEGORIES = ["title", "lower-third", "outro"];

function isValidTemplate(t) {
  return Boolean(
    t && typeof t === "object" &&
    typeof t.id === "string" && /^[a-z0-9-]+$/.test(t.id) &&
    typeof t.name_fr === "string" && t.name_fr.length > 0 &&
    TEMPLATE_CATEGORIES.indexOf(t.category) !== -1 &&
    t.external_assets === false &&
    Number.isFinite(t.duration_s_default) && t.duration_s_default > 0 &&
    Array.isArray(t.formats) && t.formats.length === 3 &&
    Array.isArray(t.props) && t.props.length > 0 &&
    t.props.every(function (prop) {
      return prop && typeof prop.name === "string" &&
        typeof prop.label_fr === "string" &&
        typeof prop.default === "string" &&
        Number.isFinite(prop.max_chars) && prop.max_chars > 0;
    }) &&
    t.motion && t.motion.entrance === "spring" &&
    t.preview && Array.isArray(t.preview.elements) &&
    t.preview.elements.length > 0 &&
    t.preview.elements.every(function (e) {
      return e && (e.kind === "text" || e.kind === "shape") && e.box &&
        ["x", "y", "w", "h"].every(function (k) {
          return Number.isFinite(e.box[k]) && e.box[k] >= 0 && e.box[k] <= 1;
        }) &&
        (e.kind !== "text" || typeof e.text === "string");
    })
  );
}

function filterTemplates(templates, category) {
  return (Array.isArray(templates) ? templates : []).filter(function (t) {
    if (!isValidTemplate(t)) return false;
    return !category || category === "all" || t.category === category;
  });
}

/* ----- Connexion Quantum : OAuth 2.1 + PKCE (fonctions pures) -----
   Audit docs/connexion-quantum.md : navigateur système / page d'auth
   Quantum unique, PKCE S256, state >= 128 bits, iss vérifié, scopes
   lecture par défaut, jamais quantum:full, tokens en mémoire seule
   (jamais localStorage/sessionStorage), révocation POST /revoke.
   Activation YourCut (feu vert Nlox 2026-12-22) : le scope
   quantum:yourcut:* est live côté MCP unique, carte YourCut active,
   lecture par défaut et écriture en opt-in comme les autres. */

/* Services connectables sur le MCP Quantum unique (périmètre
   yourcut-web décision (b), aligné serveur) : 6 services x
   read/write, défaut lecture x6 (yourcut:read inclus), write en
   opt-in explicite par service, jamais quantum:full. */
var QUANTUM_SERVICES = ["chat", "wiki", "search", "hub", "releases", "yourcut"];
var QUANTUM_SERVICE_SOON = null;
var QUANTUM_SCOPE_RE = /^quantum:(chat|wiki|search|hub|releases|yourcut):(read|write)$/;

/* Base codée en dur (audit P2-6) : jamais repointable par l'URL, un
   paramètre ou un réglage. clientId officiel "yourcut-web",
   pré-enregistré côté serveur quantum-mcp (activation 2026-12-22,
   redirects HTTPS exactes yourcut-web.vercel.app et
   yourcut-web-nlox.vercel.app, périmètre (b) ci-dessus). Pas de
   DCR libre pour l'app officielle (audit P1-3, usurpable), aucun
   secret : client public + PKCE S256. */
var QUANTUM_OAUTH = {
  issuer: "https://quantum-mcp-nlox.vercel.app",
  authorizePath: "/authorize",
  tokenPath: "/token",
  revokePath: "/revoke",
  whoamiPath: "/whoami",
  resource: "https://quantum-mcp-nlox.vercel.app/mcp",
  clientId: "yourcut-web"
};

function isOAuthConfigured(config) {
  var c = config || QUANTUM_OAUTH;
  /* Issuer épinglé exact : une config repointée (même en https)
     n'active jamais la connexion, clientId de forme stricte. */
  /* Allowlist client : seul l'identifiant officiel epingle active,
     pas n'importe quel clientId bien forme. */
  return Boolean(c && c.issuer === QUANTUM_OAUTH.issuer &&
    c.clientId === QUANTUM_OAUTH.clientId);
}

/* Normalise un choix { "service:read": bool, ... } en scopes accordés.
   Écrire inclut Lire. Services inconnus ignorés : jamais
   quantum:full. */
function resolveConsent(selection) {
  var granted = [];
  QUANTUM_SERVICES.forEach(function (service) {
    var read = Boolean(selection && selection[service + ":read"]);
    var write = Boolean(selection && selection[service + ":write"]);
    if (write) { granted.push("quantum:" + service + ":read"); granted.push("quantum:" + service + ":write"); }
    else if (read) { granted.push("quantum:" + service + ":read"); }
  });
  return granted;
}

/* Scopes demandés par défaut : lecture seule des 6 services
   (yourcut:read inclus, confirmé par /whoami serveur).
   L'écriture est un opt-in explicite, service par service. */
function defaultScopes() {
  return QUANTUM_SERVICES.map(function (s) { return "quantum:" + s + ":read"; });
}

/* Filtre des scopes renvoyés par le serveur : seuls les scopes connus
   des 6 services survivent (full/inconnus écartés de l'UI). */
function filterGrantedScopes(scopeString) {
  var wanted = {};
  String(scopeString || "").split(/\s+/).forEach(function (scope) {
    var m = QUANTUM_SCOPE_RE.exec(scope);
    if (m) wanted[m[1] + ":" + m[2]] = true;
  });
  return resolveConsent(wanted);
}

function base64UrlEncode(bytes) {
  var binary = "";
  for (var i = 0; i < bytes.length; i++) binary += String.fromCharCode(bytes[i]);
  var b64 = typeof btoa !== "undefined" ? btoa(binary)
    : Buffer.from(bytes).toString("base64");
  return b64.replace(/\+/g, "-").replace(/\//g, "_").replace(/=+$/, "");
}

/* Jeton aléatoire base64url depuis un CSPRNG (32 octets = 256 bits
   pour state et code_verifier ; verifier = 43 caractères, RFC 7636). */
function randomToken(byteLength, cryptoObj) {
  var c = cryptoObj || (typeof crypto !== "undefined" ? crypto : null);
  if (!c || !c.getRandomValues) throw new Error("CSPRNG indisponible");
  var bytes = new Uint8Array(byteLength || 32);
  c.getRandomValues(bytes);
  return base64UrlEncode(bytes);
}

/* code_challenge S256 = base64url(SHA-256(verifier)). */
function pkceChallenge(verifier, subtle) {
  var s = subtle || (typeof crypto !== "undefined" ? crypto.subtle : null);
  if (!s || !s.digest) return Promise.reject(new Error("WebCrypto indisponible"));
  var data = new TextEncoder().encode(String(verifier));
  return s.digest("SHA-256", data).then(function (hash) {
    return base64UrlEncode(new Uint8Array(hash));
  });
}

function buildAuthorizeUrl(opts) {
  /* Issuer épinglé : aucune URL d'auth repointable, scopes connus
     seulement (jamais quantum:full ici),
     redirect https (ou http loopback) sans fragment/userinfo,
     state/challenge base64url de longueur PKCE réelle. */
  var redirectOk = typeof (opts && opts.redirectUri) === "string" &&
    (/^https:\/\/[A-Za-z0-9.-]+(?::[0-9]{1,5})?(?:\/[^\s#]*)?$/.test(opts.redirectUri) ||
     /^http:\/\/(?:127\.0\.0\.1|localhost|\[::1\])(?::[0-9]{1,5})?(?:\/[^\s#]*)?$/.test(opts.redirectUri));
  if (!opts || opts.issuer !== QUANTUM_OAUTH.issuer ||
      opts.clientId !== QUANTUM_OAUTH.clientId ||
      !redirectOk ||
      !/^[A-Za-z0-9_-]{43,128}$/.test(opts.state || "") ||
      !/^[A-Za-z0-9_-]{43,128}$/.test(opts.challenge || "") ||
      !Array.isArray(opts.scopes) || !opts.scopes.length ||
      opts.scopes.some(function (scope) {
        return !QUANTUM_SCOPE_RE.test(scope);
      })) throw new Error("authorize invalide");
  var url = new URL(opts.issuer + QUANTUM_OAUTH.authorizePath);
  url.searchParams.set("response_type", "code");
  url.searchParams.set("client_id", opts.clientId);
  url.searchParams.set("redirect_uri", opts.redirectUri);
  url.searchParams.set("scope", opts.scopes.join(" "));
  url.searchParams.set("state", opts.state);
  url.searchParams.set("code_challenge", opts.challenge);
  url.searchParams.set("code_challenge_method", "S256");
  url.searchParams.set("resource", QUANTUM_OAUTH.resource);
  /* Accueil : login_hint = e-mail saisi/config locale validé (indice
     seulement, jamais un identifiant ni un privilège) ; screen_hint=signup
     demande à la page d'auth unique d'ouvrir l'inscription quand
     l'intention est « créer un compte » (indice ignorable côté
     serveur, non vérifié tant que le client n'est pas enregistré). */
  var loginHint = normalizeLoginHintEmail(opts.loginHint);
  if (loginHint) url.searchParams.set("login_hint", loginHint);
  if (opts.intent === "signup") url.searchParams.set("screen_hint", "signup");
  return url.toString();
}

/* Lit un retour OAuth (query ou fragment). Ne renvoie que les champs
   attendus ; l'appelant purge l'URL immédiatement après lecture. */
function parseCallback(search, hash) {
  var params = new URLSearchParams(String(search || "").replace(/^\?/, ""));
  if (!params.has("code") && !params.has("error") && hash) {
    params = new URLSearchParams(String(hash).replace(/^#/, ""));
  }
  if (!params.has("code") && !params.has("error")) return null;
  /* Paramètre dupliqué ou code+erreur simultanés = retour ambigu,
     refusé (aligné sur le loopback natif) plutôt que premier-gagnant. */
  var duplique = ["code", "state", "iss", "error"].some(function (cle) {
    return params.getAll(cle).length > 1;
  });
  if (duplique || (params.has("code") && params.has("error"))) {
    return { code: null, state: null, iss: null, error: "invalid_request" };
  }
  return {
    code: params.get("code"),
    state: params.get("state"),
    iss: params.get("iss"),
    error: params.get("error")
  };
}

/* Validation fail-closed du retour : state exact, iss exact si présent
   (RFC 9207), code présent et sans erreur. Message générique sinon. */
function validateCallback(callback, expectedState, issuer) {
  if (!callback) return { ok: false, reason: "absent" };
  if (callback.error) return { ok: false, reason: "refused" };
  if (!/^[^\s]{8,2048}$/.test(callback.code || "") ||
      !/^[A-Za-z0-9_-]{43,128}$/.test(expectedState || "") ||
      callback.state !== expectedState) {
    return { ok: false, reason: "state" };
  }
  if (callback.iss && callback.iss !== issuer) return { ok: false, reason: "iss" };
  return { ok: true, code: callback.code };
}

/* Code d'appairage XXXX-XXXX : forme seule (alphabet sans ambiguïté
   0/O, 1/I/L), insensible à la casse, tiret/espaces ignorés.
   Renvoie le code normalisé ou null. Ne dit rien de sa validité
   réelle : existence/expiration/usage unique = décision serveur. */
function normalizeLinkCode(raw) {
  var clean = String(raw || "").toUpperCase().replace(/[^A-HJ-KM-NP-Z2-9]/g, "");
  if (clean.length !== 8) return null;
  return clean.slice(0, 4) + "-" + clean.slice(4, 8);
}

/* ----- Appairage appareil : contrat relais préparé (tâche 12d) -----
   Miroir web du relais local (yourcut/mcp/relay.py +
   relay_service.py, contrat docs/plan-concret/tache-12c-revocation.md
   §3.2/§4) : mêmes endpoints, mêmes codes d'erreur assainis, mêmes
   états honnêtes (already_paired avant réseau, révocation jamais
   affirmée sans réponse serveur, pause locale ≠ révocation,
   revocation:"not_checked" tant que le serveur n'a pas répondu).
   Le serveur MCP Quantum unique expose ces endpoints depuis
   l'activation YourCut (2026-12-22) : RELAY_CONTRACT.wired vaut
   true, le transport fetch est construit et le code d'appairage
   part au serveur (usage unique, 10 minutes). Depuis le
   2026-12-23, cette PWA poll aussi le relais (heartbeat : en ligne
   serveur si dernier poll < 90 s) et annonce uniquement les
   lectures qu'elle exécute réellement sur ses données locales
   (WEB_RELAY_CAPABILITIES : project_list/project_get/timeline_get/
   template_list, projets démo étiquetés comme tels). Le montage
   complet reste l'appareil natif / relais machine toujours allumée :
   un navigateur, écran verrouillé, ne garantit pas le fond
   (iOS surtout) — WakeLock + reprise visibilitychange/online
   durcissent le visible, sans promettre l'impossible.
   Secret : le jeton d'appareil renvoyé par claim ne vit que dans la
   fermeture de createDeviceLink (mémoire seule, jamais affiché,
   jamais journalisé, jamais dans un stockage) ; status() n'expose
   que des métadonnées affichables. Conséquence honnête : recharger
   la page perd l'appairage local sans révoquer côté serveur — le
   jour J, révoquer avant de recharger ou depuis le compte Quantum
   (device_status/device_revoke) ; le coffre système reste la voie
   du backend natif. Les capacités du relais natif (85 branchées)
   ne sont jamais annoncées ici : seulement les lectures web
   ci-dessous, noms exacts sans préfixe attendus par le serveur
   (intersection avec ses 85 actions). */
var RELAY_CONTRACT = {
  base: QUANTUM_OAUTH.issuer,
  claimPath: "/yourcut/pair/claim",
  pollPath: "/yourcut/device/poll",
  resultPath: "/yourcut/device/result",
  revokePath: "/yourcut/device/revoke",
  wired: true
};
/* Écriture PWA branchée (2026-12-28, demande Mahmoudi pour les
   AMV de Solarus) : capacités exécutées par pwa-write.js —
   projets réels persistés, médias déposés dans l'onglet,
   approbations humaines dans la PWA, timeline/texte/effets,
   analyse rythme, export MP4 navigateur. Jamais annoncer une
   capacité non exécutée ci-dessous. */
var WEB_RELAY_CAPABILITIES = [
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
];
var RELAY_POLL_INTERVAL_MS = 5000;
var RELAY_POLL_MAX_BACKOFF_MS = 60000;

function relayActionError(code) {
  var err = new Error(code);
  err.code = code;
  return err;
}

/* Exécuteur web honnête : lectures sur les données locales de la
   PWA (projets démo + catalogue templates), étiquetées
   source="yourcut-web" ; tout le reste = unsupported_action typé,
   jamais un faux succès de montage. */
function executeWebRelayAction(action, args, data) {
  var projects = (data && Array.isArray(data.projects) ? data.projects : [])
    .filter(isValidProject);
  var templates = (data && Array.isArray(data.templates) ? data.templates : [])
    .filter(isValidTemplate);
  args = args && typeof args === "object" ? args : {};
  function summary(p) {
    return {
      project_id: p.id, name: p.title, format: p.format,
      duration_s: p.duration_s, status: p.status || null,
      source: "yourcut-web-demo"
    };
  }
  function findProject() {
    var id = args.project_id;
    if (typeof id !== "string" || !id) {
      throw relayActionError("invalid_argument");
    }
    var found = projects.filter(function (p) { return p.id === id; })[0];
    if (!found) throw relayActionError("project_not_found");
    return found;
  }
  if (action === "project_list") {
    return {
      projects: projects.map(summary), total: projects.length,
      limit: projects.length, truncated: false,
      source: "yourcut-web-demo",
      note: "Projets d'exemple de la PWA web ; le montage complet " +
        "vit sur l'appareil natif / relais machine."
    };
  }
  if (action === "project_get") {
    var p = findProject();
    var out = summary(p);
    out.description = p.description || null;
    out.tracks = p.tracks.map(function (t) {
      return { name: t.name, kind: t.kind || null, clips: t.clips.length };
    });
    return out;
  }
  if (action === "timeline_get") {
    var tp = findProject();
    return {
      project_id: tp.id, name: tp.title, duration_s: tp.duration_s,
      source: "yourcut-web-demo",
      tracks: tp.tracks.map(function (t) {
        return {
          name: t.name, kind: t.kind || null,
          clips: t.clips.map(function (c) {
            return { label: c.label, start_s: c.start_s, end_s: c.end_s };
          })
        };
      })
    };
  }
  if (action === "template_list") {
    return {
      templates: templates.map(function (t) {
        return {
          id: t.id, name_fr: t.name_fr, category: t.category,
          duration_s_default: t.duration_s_default, formats: t.formats
        };
      }),
      total: templates.length, source: "yourcut-web"
    };
  }
  throw relayActionError("unsupported_action");
}

/* Codes d'erreur serveur relayables tels quels (allowlist 12c §4,
   identique à relay._SERVER_ERROR_CODES). Tout autre code devient
   http_error : jamais de message/chemin serveur recopié dans l'UI. */
var RELAY_ERROR_CODES = [
  "device_revoked", "device_not_linked", "device_paused",
  "pairing_code_invalid", "pairing_code_expired",
  "pairing_code_used", "pairing_rate_limited",
  "unauthorized", "forbidden", "invalid_argument",
  "command_not_found", "command_expired"
];

function sanitizeRelayErrorCode(code, httpStatus) {
  if (typeof code === "string" && RELAY_ERROR_CODES.indexOf(code) !== -1) {
    return code;
  }
  if (httpStatus === 401 || httpStatus === 403) return "unauthorized";
  return "http_error";
}

/* Messages FR honnêtes par code : aucun faux succès, aucune fuite. */
function relayErrorMessage(code) {
  var messages = {
    relay_not_wired: "Appairage non branché dans cette page : code " +
      "non envoyé, non conservé, non brûlé.",
    already_paired: "Cet appareil est déjà appairé : révoquez-le " +
      "d'abord, le code saisi n'a pas été envoyé.",
    not_paired: "Aucun appareil appairé ici : rien à faire.",
    invalid_code: "Code incomplet : 8 caractères au format XXXX-XXXX.",
    invalid_response: "Réponse du serveur illisible : aucun appairage " +
      "créé ici, réessayez ou demandez un nouveau code.",
    pairing_code_invalid: "Code refusé par Quantum (invalide). " +
      "Demandez un nouveau code à votre IA.",
    pairing_code_expired: "Code expiré (10 minutes). Demandez-en un " +
      "nouveau à votre IA.",
    pairing_code_used: "Code déjà utilisé (usage unique). Demandez-en " +
      "un nouveau à votre IA.",
    pairing_rate_limited: "Trop de tentatives : attendez avant de " +
      "réessayer.",
    device_revoked: "Appareil révoqué côté Quantum : appairage local " +
      "effacé.",
    device_not_linked: "Appareil inconnu côté Quantum : appairage " +
      "local effacé.",
    unauthorized: "Refusé par Quantum (non autorisé).",
    forbidden: "Refusé par Quantum (interdit).",
    network_error: "Serveur injoignable : rien n'a été confirmé.",
    http_error: "Erreur du serveur Quantum : rien n'a été confirmé."
  };
  return messages[code] || messages.http_error;
}

function relayFailure(code) {
  return { ok: false, code: code, message: relayErrorMessage(code) };
}

/* Transport fetch du contrat, construit seulement si wired. Le jeton
   d'appareil ne part qu'en en-tête Authorization (jamais dans le
   corps, l'URL ou un journal), redirections refusées (fetch
   recopierait l'en-tête), credentials omis, cache no-store. */
function buildRelayTransport(fetchFn, contract) {
  var c = contract || RELAY_CONTRACT;
  if (!c.wired || typeof fetchFn !== "function" ||
      c.base !== QUANTUM_OAUTH.issuer) return null;
  function post(path, body, deviceToken) {
    var headers = { "Content-Type": "application/json" };
    if (deviceToken) headers.Authorization = "Bearer " + deviceToken;
    return fetchFn(c.base + path, {
      method: "POST",
      headers: headers,
      body: JSON.stringify(body),
      credentials: "omit",
      cache: "no-store",
      redirect: "error"
    }).then(function (response) {
      return response.text().then(function (text) {
        var data = null;
        /* Réponse bornée : au-delà de 64 Kio, illisible (jamais un
           JSON tronqué interprété). */
        try { data = text && text.length <= 65536 ? JSON.parse(text) : null; }
        catch (e) { data = null; }
        if (!response.ok) {
          var raw = data && data.error && typeof data.error === "object"
            ? data.error.code : (data && data.code);
          var err = new Error("relay");
          err.code = sanitizeRelayErrorCode(raw, response.status);
          throw err;
        }
        return data;
      });
    }, function () {
      var err = new Error("relay");
      err.code = "network_error";
      throw err;
    });
  }
  return {
    claim: function (code, deviceName) {
      return post(c.claimPath, {
        code: code, device_name: deviceName,
        capabilities: WEB_RELAY_CAPABILITIES.slice()
      }, null);
    },
    /* Heartbeat + commandes : capacités ré-annoncées à chaque poll
       (le serveur les re-intersecte et met à jour last_seen). */
    poll: function (deviceId, deviceToken) {
      return post(c.pollPath, {
        device_id: deviceId,
        capabilities: WEB_RELAY_CAPABILITIES.slice()
      }, deviceToken);
    },
    result: function (deviceId, deviceToken, commandId, ok, result) {
      return post(c.resultPath, {
        device_id: deviceId, command_id: commandId,
        ok: Boolean(ok), result: result
      }, deviceToken);
    },
    revoke: function (deviceId, deviceToken) {
      return post(c.revokePath, { device_id: deviceId }, deviceToken);
    }
  };
}

/* Machine d'état appairage (miroir RelayService) : transport
   injectable (faux serveur en tests, fetch le jour J, null tant que
   non branché). Toutes les méthodes renvoient des objets affichables
   sans secret. */
function createDeviceLink(transport, executor) {
  var deviceId = null;
  var deviceName = null;
  var deviceToken = null; /* mémoire seule, jamais exposé */
  var paused = false;
  var polling = false;
  var pollTimer = null;
  var pollInFlight = false;
  var pollBackoffMs = RELAY_POLL_INTERVAL_MS;
  var lastPollOkAt = null;
  var lastPollErrorCode = null;
  var timerFns = {
    setTimeout: function (fn, ms) { return setTimeout(fn, ms); },
    clearTimeout: function (id) { clearTimeout(id); },
    now: function () { return Date.now(); },
    onStatus: null
  };

  function status() {
    return {
      paired: Boolean(deviceId && deviceToken),
      device_id: deviceId,
      device_name: deviceName,
      paused: paused,
      revocation: "not_checked",
      transport_wired: Boolean(transport),
      capabilities: WEB_RELAY_CAPABILITIES.slice(),
      polling: polling,
      last_poll_ok_at: lastPollOkAt,
      last_poll_error_code: lastPollErrorCode
    };
  }
  function notify() {
    if (typeof timerFns.onStatus === "function") {
      try { timerFns.onStatus(status()); } catch (e) { /* UI seule */ }
    }
  }
  function stopTimer() {
    if (pollTimer !== null) timerFns.clearTimeout(pollTimer);
    pollTimer = null;
  }
  function wipeLocal() {
    stopTimer();
    polling = false;
    deviceId = null;
    deviceName = null;
    deviceToken = null;
    paused = false;
    lastPollOkAt = null;
    lastPollErrorCode = null;
  }
  function transportCode(err) {
    var code = err && err.code;
    if (code === "network_error") return code;
    return sanitizeRelayErrorCode(code, null);
  }
  function canPoll() {
    return Boolean(status().paired && !paused && transport &&
      typeof transport.poll === "function" &&
      typeof transport.result === "function" &&
      typeof executor === "function");
  }

  /* Un cycle heartbeat/commande. Ne rejette jamais : renvoie un
     état affichable sans secret. Révocation signalée = terminal,
     effacement local, arrêt du poll. */
  function pollOnce() {
    if (!status().paired) return Promise.resolve({ status: "not_paired" });
    if (paused) return Promise.resolve({ status: "paused" });
    if (!canPoll()) return Promise.resolve({ status: "not_wired" });
    if (pollInFlight) return Promise.resolve({ status: "in_flight" });
    pollInFlight = true;
    var id = deviceId;
    var token = deviceToken;
    return transport.poll(id, token).then(function (data) {
      lastPollOkAt = timerFns.now();
      lastPollErrorCode = null;
      pollBackoffMs = RELAY_POLL_INTERVAL_MS;
      if (data && (data.revoked === true || data.status === "revoked")) {
        wipeLocal();
        notify();
        return { status: "revoked" };
      }
      var cmd = data && data.command;
      if (!cmd) { notify(); return { status: "idle" }; }
      var commandId = cmd.command_id || cmd.id;
      var action = typeof cmd.action === "string" ? cmd.action
        : (typeof cmd.tool === "string"
          ? cmd.tool.replace(/^yourcut\./, "") : "");
      if (typeof commandId !== "string" || !commandId ||
          commandId.length > 128 || /\s/.test(commandId)) {
        /* Sans id corrélable : rien exécuté (anti double exécution). */
        notify();
        return { status: "failed", code: "invalid_command" };
      }
      var execution;
      if (WEB_RELAY_CAPABILITIES.indexOf(action) === -1) {
        execution = Promise.reject(
          relayActionError("unsupported_action"));
      } else {
        /* Exécuteur possiblement async (écriture PWA : hash,
           analyse musique, dépôt) — toujours attendu avant le
           résultat, jamais un faux succès anticipé. */
        execution = Promise.resolve().then(function () {
          return executor(action,
            cmd.args && typeof cmd.args === "object" ? cmd.args : {});
        });
      }
      return execution.then(function (result) {
        if (!result || typeof result !== "object") {
          throw relayActionError("invalid_result");
        }
        return { ok: true, result: result };
      }).catch(function (err) {
        var code = err && typeof err.code === "string" &&
          /^[a-z][a-z0-9_]{0,63}$/.test(err.code)
          ? err.code : "backend_error";
        var error = { code: code };
        /* Détails assainis attendus par le serveur Quantum :
           approval_request_id pour réappeler après approbation
           humaine dans l'onglet. */
        if (err && typeof err.approval_request_id === "string" &&
            /^[A-Za-z0-9_-]{1,128}$/.test(err.approval_request_id)) {
          error.approval_request_id = err.approval_request_id;
        }
        if (err && WEB_RELAY_CAPABILITIES.indexOf(err.action) !== -1) {
          error.action = err.action;
        }
        if (err && ["none", "plan", "enhanced"].indexOf(
              err.approval_level) !== -1) {
          error.approval_level = err.approval_level;
        }
        return { ok: false, result: { error: error } };
      }).then(function (outcome) {
        return transport.result(id, token, commandId,
          outcome.ok, outcome.result).then(function () {
          notify();
          return { status: outcome.ok ? "done" : "failed",
                   action: action };
        });
      });
    }).catch(function (err) {
      var code = transportCode(err);
      lastPollErrorCode = code;
      if (code === "device_revoked" || code === "device_not_linked") {
        wipeLocal();
        notify();
        return { status: "revoked", code: code };
      }
      notify();
      return { status: "error", code: code };
    }).then(function (outcome) {
      pollInFlight = false;
      return outcome;
    });
  }

  function scheduleNext(delayMs) {
    stopTimer();
    if (!polling) return;
    pollTimer = timerFns.setTimeout(function () {
      pollTimer = null;
      runCycle();
    }, delayMs);
  }
  function runCycle() {
    if (!polling) return Promise.resolve({ status: "stopped" });
    return pollOnce().then(function (outcome) {
      if (!polling) return outcome;
      if (outcome.status === "error") {
        scheduleNext(pollBackoffMs);
        pollBackoffMs = Math.min(pollBackoffMs * 2,
          RELAY_POLL_MAX_BACKOFF_MS);
      } else if (outcome.status === "done" ||
                 outcome.status === "failed") {
        scheduleNext(250); /* commande traitée : re-poll rapide */
      } else {
        scheduleNext(RELAY_POLL_INTERVAL_MS);
      }
      return outcome;
    });
  }

  var api = {
    status: status,
    pollOnce: pollOnce,

    /* Démarre le heartbeat (5 s). opts injectables pour les tests :
       setTimeout/clearTimeout/now/onStatus. Sans exécuteur ou sans
       transport poll : refus honnête, aucun timer. */
    startPolling: function (opts) {
      if (opts && typeof opts === "object") {
        ["setTimeout", "clearTimeout", "now", "onStatus"].forEach(
          function (key) {
            if (typeof opts[key] === "function") timerFns[key] = opts[key];
          });
      }
      if (!canPoll()) return { ok: false, code: "not_wired" };
      if (polling) return { ok: true, status: "already_polling" };
      polling = true;
      pollBackoffMs = RELAY_POLL_INTERVAL_MS;
      notify();
      runCycle();
      return { ok: true, status: "polling" };
    },
    stopPolling: function () {
      polling = false;
      stopTimer();
      notify();
      return { ok: true, status: "stopped" };
    },
    /* Reprise immédiate (visibilitychange visible, online, focus) :
       annule l'attente/backoff et poll tout de suite. */
    wakePolling: function () {
      if (!polling || !canPoll()) return { ok: false, code: "not_polling" };
      pollBackoffMs = RELAY_POLL_INTERVAL_MS;
      stopTimer();
      runCycle();
      return { ok: true, status: "woken" };
    },

    pair: function (rawCode, rawName) {
      var code = normalizeLinkCode(rawCode);
      if (!code) return Promise.resolve(relayFailure("invalid_code"));
      /* Garde anti-orphelin (12c §2.5) : refus avant tout réseau,
         le code à usage unique n'est pas brûlé. */
      if (status().paired) {
        return Promise.resolve(relayFailure("already_paired"));
      }
      if (!transport) {
        return Promise.resolve(relayFailure("relay_not_wired"));
      }
      var name = String(rawName || "").trim().slice(0, 64) ||
        "Cet appareil YourCut";
      return transport.claim(code, name).then(function (data) {
        var idOk = data && typeof data.device_id === "string" &&
          data.device_id.length > 0 && data.device_id.length <= 128 &&
          !/\s/.test(data.device_id);
        var tokenOk = data && typeof data.device_token === "string" &&
          data.device_token.length >= 16 &&
          data.device_token.length <= 8192 &&
          !/\s/.test(data.device_token);
        if (!idOk || !tokenOk) return relayFailure("invalid_response");
        deviceId = data.device_id;
        deviceName = name;
        deviceToken = data.device_token;
        paused = false;
        /* En ligne dès l'appairage : premier heartbeat immédiat. */
        api.startPolling();
        return { ok: true, status: "paired", device_id: deviceId,
                 device_name: deviceName };
      }).catch(function (err) {
        return relayFailure(transportCode(err));
      });
    },

    /* Pause locale (12b) : l'appairage et le jeton sont conservés,
       le heartbeat s'arrête (l'appareil repassera hors ligne
       serveur après 90 s) ; ≠ pause serveur, ≠ révocation. */
    pause: function () {
      if (!status().paired) return relayFailure("not_paired");
      paused = true;
      api.stopPolling();
      return { ok: true, status: "paused" };
    },
    resume: function () {
      if (!status().paired) return relayFailure("not_paired");
      paused = false;
      api.startPolling();
      return { ok: true, status: "resumed" };
    },

    /* Révocation honnête (12c §2.4) : succès serveur ou déjà
       révoqué/inconnu → effacement local ; injoignable ou refus →
       rien n'est effacé (still_paired, réessayable), sauf
       forceLocal explicite qui efface en déclarant toujours la
       révocation serveur non faite. */
    revoke: function (options) {
      var forceLocal = Boolean(options && options.forceLocal);
      if (!status().paired) {
        return Promise.resolve({ ok: false, status: "unpaired",
          code: "not_paired",
          server_revocation: "not_performed_not_paired",
          message: relayErrorMessage("not_paired") });
      }
      if (!transport) {
        if (forceLocal) {
          wipeLocal();
          return Promise.resolve({ ok: true, status: "unpaired",
            server_revocation: "not_performed",
            message: "Appairage oublié ici seulement : révocation " +
              "serveur non faite (relais pas encore branché)." });
        }
        return Promise.resolve({ ok: false, status: "still_paired",
          code: "relay_not_wired", server_revocation: "not_performed",
          message: relayErrorMessage("relay_not_wired") });
      }
      api.stopPolling();
      return transport.revoke(deviceId, deviceToken).then(function () {
        wipeLocal();
        return { ok: true, status: "revoked",
          server_revocation: "performed",
          message: "Appareil révoqué côté Quantum et effacé ici." };
      }).catch(function (err) {
        var code = transportCode(err);
        if (code === "device_revoked" || code === "device_not_linked") {
          wipeLocal();
          return { ok: true, status: "unpaired",
            server_revocation: "already_revoked",
            message: relayErrorMessage(code) };
        }
        if (forceLocal) {
          wipeLocal();
          return { ok: true, status: "unpaired",
            server_revocation: "not_performed",
            message: "Appairage oublié ici seulement : révocation " +
              "serveur non confirmée, révoquez aussi depuis votre " +
              "compte Quantum." };
        }
        /* Échec : reprendre le heartbeat, l'appareil reste lié. */
        api.startPolling();
        return { ok: false, status: "still_paired", code: code,
          server_revocation: "not_performed",
          message: relayErrorMessage(code) +
            " Appairage conservé ici, réessayable." };
      });
    }
  };
  return api;
}

/* ----- Accueil premier lancement (fonctions pures) -----
   Trois choix : créer un compte Quantum / se connecter (même page
   d'auth Quantum unique, OAuth PKCE ci-dessus) ou continuer sans
   compte en local. Aucun e-mail n'est codé en dur : le champ est
   vide par défaut et n'est pré-rempli que depuis la configuration
   locale de cet appareil (LOGIN_HINT_KEY, login_hint modifiable/
   effaçable). Il ne donne AUCUN privilège local. Un rôle
   administrateur n'est reconnu que s'il vient de la réponse
   whoami du serveur Quantum (resolveAccountRole exige
   authenticated === true et ignore volontairement tout e-mail,
   la réponse /token et tout réglage local). */
var LOGIN_HINT_KEY = "yourcut-login-hint";
var DEFAULT_LOGIN_HINT = "";
var WELCOME_INTENTS = ["signup", "signin", "local"];

/* Valide la forme d'un e-mail de login_hint (saisi ou config
   locale). Renvoie l'adresse normalisée (trim, minuscules) ou null
   si vide/invalide : dans ce cas aucun login_hint n'est envoyé, la
   page Quantum demandera l'adresse. */
function normalizeLoginHintEmail(raw) {
  var email = String(raw || "").trim().toLowerCase();
  if (!email || email.length > 254) return null;
  if (!/^[^\s@]+@[^\s@]+\.[^\s@]{2,}$/.test(email)) return null;
  return email;
}

/* Pré-remplissage : config locale seulement, vide par défaut.
   Une valeur locale invalide donne un champ vide (fail-closed). */
function resolvePrefillEmail(storedConfigValue) {
  return normalizeLoginHintEmail(storedConfigValue) || DEFAULT_LOGIN_HINT;
}

/* Rôle du compte : SEULE la réponse whoami du serveur fait foi
   (authenticated === true, role exact). Un e-mail, la réponse
   /token ou un réglage local ne produisent jamais un rôle. */
function resolveAccountRole(whoamiPayload) {
  var whoami = resolveWhoami(whoamiPayload);
  return whoami ? whoami.role : null;
}

/* Whoami gardien : null si non authentifié/mal formé (fail-closed,
   aucune session). Authentifié avec rôle inconnu = connecté sans
   privilège (role null), aligné sur le modèle natif. */
function resolveWhoami(whoamiPayload) {
  if (!whoamiPayload || typeof whoamiPayload !== "object" ||
      Array.isArray(whoamiPayload)) return null;
  if (whoamiPayload.authenticated !== true) return null;
  var role = whoamiPayload.role === "admin" ? "admin"
    : (whoamiPayload.role === "user" || whoamiPayload.role === "member")
      ? "user" : null;
  return { authenticated: true, role: role };
}

/* Réponse /token validée strictement avant tout whoami : Bearer,
   tokens bornés sans espace, expiration bornée, scopes accordés
   dans l'allowlist des 6 services (le consentement « Tout
   accepter » peut accorder les écritures non demandées ; full ou
   inconnu = refus en bloc). Un rôle/e-mail dans /token est ignoré.
   Renvoie la session provisoire ou null. */
function validateTokenResponse(data, requestedScopes) {
  if (!data || typeof data !== "object" || Array.isArray(data)) return null;
  if (String(data.token_type || "").toLowerCase() !== "bearer") return null;
  function tokenOk(v) {
    return typeof v === "string" && v.length >= 16 && v.length <= 8192 &&
      !/\s/.test(v);
  }
  if (!tokenOk(data.access_token)) return null;
  if (data.refresh_token != null && !tokenOk(data.refresh_token)) return null;
  if (!Number.isFinite(data.expires_in) || data.expires_in <= 0 ||
      data.expires_in > 86400) return null;
  /* Scopes demandés revalidés (allowlist) : un pending forgé ne
     peut pas faire accepter quantum:full/yourcut via /token. */
  if (!Array.isArray(requestedScopes) || !requestedScopes.length ||
      requestedScopes.some(function (scope) {
        return !QUANTUM_SCOPE_RE.test(scope);
      })) return null;
  var scopes;
  if (data.scope == null) scopes = requestedScopes.slice();
  else if (typeof data.scope === "string") {
    scopes = data.scope.split(/\s+/).filter(Boolean);
    /* La page de consentement Quantum peut accorder plus que la
       demande initiale (acceptation globale = les 12 scopes read/write
       des 6 services, écriture incluse) : c'est le choix explicite
       de l'utilisateur sur la page d'auth unique, pas une escalade.
       On accepte donc tout scope de l'allowlist des 6 services ;
       quantum:full et tout scope inconnu restent refusés en bloc. */
    if (!scopes.length || scopes.some(function (scope) {
      return !QUANTUM_SCOPE_RE.test(scope);
    })) return null;
  } else return null;
  scopes = scopes.filter(function (scope, i) {
    return scopes.indexOf(scope) === i;
  });
  return {
    accessToken: data.access_token,
    refreshToken: data.refresh_token || null,
    scopes: scopes,
    expiresIn: data.expires_in,
    role: null
  };
}

/* Pending OAuth (sessionStorage) encore frais : âge entre 0 et
   15 min (un createdAt futur forgé est refusé), verifier/state de
   forme PKCE réelle, scopes de l'allowlist seulement. */
function isPendingFresh(pending, nowMs) {
  if (!pending || typeof pending !== "object") return false;
  var age = (typeof nowMs === "number" ? nowMs : Date.now()) -
    pending.createdAt;
  return Number.isFinite(pending.createdAt) && age >= 0 &&
    age <= 15 * 60 * 1000 &&
    /^[A-Za-z0-9_-]{43,128}$/.test(pending.verifier || "") &&
    /^[A-Za-z0-9_-]{43,128}$/.test(pending.state || "") &&
    Array.isArray(pending.scopes) && pending.scopes.length > 0 &&
    pending.scopes.every(function (scope) {
      return QUANTUM_SCOPE_RE.test(scope);
    });
}

/* Corps JSON borné (64 Kio, aligné natif) : un serveur qui renvoie
   un corps géant ou non-JSON fait échouer l'appel, aucune session. */
function readBoundedJson(response) {
  return response.text().then(function (text) {
    if (!text || text.length > 65536) throw new Error("reponse illisible");
    return JSON.parse(text);
  });
}

/* Premier lancement : vrai tant qu'aucun choix d'accueil n'a été
   mémorisé localement (« local » = continuer sans compte). Toute
   autre valeur stockée est ignorée (fail-closed vers l'accueil). */
function isFirstLaunch(storedChoice) {
  return storedChoice !== "local";
}

/* Badge d'état de la topbar : reflète l'état réel, jamais figé sur
   « démo lecture seule » quand la page est connectée ou appairée.
   Priorité : appairage (en ligne > pause > heartbeat) > session
   Quantum > choix local sans compte > démo locale initiale. */
function resolveStateBadge(state) {
  var s = state || {};
  if (s.paired && s.online && !s.paused) return {
    label: "Appareil appairé · en ligne",
    title: "Cet appareil répond au MCP Quantum (4 lectures web : " +
      "project_list, project_get, timeline_get, template_list, " +
      "projets démo étiquetés). Écran verrouillé : hors ligne " +
      "après ~90 s possible." };
  if (s.paired && s.paused) return {
    label: "Appareil appairé · en pause",
    title: "Appairage conservé, relais en pause locale : aucune " +
      "commande traitée. Ce n'est pas une révocation." };
  if (s.paired) return {
    label: "Appareil appairé · heartbeat en cours",
    title: "Appairé, heartbeat pas encore confirmé (poll toutes " +
      "les 5 s, en ligne serveur si dernier poll < 90 s)." };
  if (s.connected) return {
    label: "Connecté à Quantum · projets démo locaux",
    title: "Session Quantum active en mémoire seule ; les projets " +
      "affichés restent les projets démo locaux en lecture seule." };
  if (s.localMode) return {
    label: "Local sans compte · éditeur local",
    title: "Mode local sans compte : éditeur 7 modes et projet sur " +
      "cet appareil, projets démo en lecture seule." };
  return {
    label: "Éditeur local · projets démo",
    title: "Éditeur 7 modes et projet sur cet appareil ; projets " +
      "démo en lecture seule ; la connexion Quantum (vue Quantum) " +
      "est optionnelle et explicite" };
}

/* ----- Ressources clips/musique/SFX (yourcut.resources-catalogue/1) -----
   Catalogue de sources avec licence/statut, import direct gratuit sans
   clé (Openverse audio/image, Wikimedia Commons clip/audio/image),
   manuel sinon, Pixabay en pause non connectable (décision de Nlox).
   Garde-fous : NC, ND, SA, Restricted et licence inconnue refusés ;
   CC BY accepté seulement avec crédit. Aucun achat, aucune clé. */
var RESOURCE_KINDS = ["clip", "musique", "sfx", "image"];
var RESOURCE_ACCES = ["direct", "manuel", "plateforme", "pause"];

function isValidResourceSource(s) {
  return Boolean(
    s && typeof s === "object" &&
    typeof s.id === "string" && /^[a-z0-9-]+$/.test(s.id) &&
    typeof s.name === "string" && s.name.length > 0 &&
    Array.isArray(s.kinds) && s.kinds.length > 0 &&
    s.kinds.every(function (k) { return RESOURCE_KINDS.indexOf(k) !== -1; }) &&
    RESOURCE_ACCES.indexOf(s.acces) !== -1 &&
    typeof s.licence_fr === "string" && s.licence_fr.length > 0 &&
    typeof s.statut_fr === "string" && s.statut_fr.length > 0 &&
    typeof s.url === "string" && /^https:\/\//.test(s.url) &&
    /* Une source en pause n'est jamais importable directement. */
    (s.acces !== "pause" || s.import_direct === false) &&
    (s.import_direct !== true || s.acces === "direct")
  );
}

function filterResourceSources(sources, kind) {
  return (Array.isArray(sources) ? sources : []).filter(function (s) {
    if (!isValidResourceSource(s)) return false;
    return !kind || kind === "all" || s.kinds.indexOf(kind) !== -1;
  });
}

/* Verdict licence. mode : "cc0" (CC0/domaine public seulement),
   "commercial" (CC0 + CC BY avec crédit), "manuel" (licence déclarée
   d'un téléchargement manuel : NC/ND/SA/Restricted refusés, le reste
   accepté sous la responsabilité de la preuve enregistrée). */
function licenceGuard(licence, mode) {
  var raw = String(licence == null ? "" : licence).trim();
  var l = raw.toLowerCase();
  function refuse(raison) {
    return { ok: false, credit_required: false, raison_fr: raison };
  }
  if (!l || /inconnue|unknown|non.?free|pas libre/.test(l))
    return refuse("Licence inconnue ou non libre : refusé.");
  if (/restricted/.test(l))
    return refuse("Asset « Restricted » : refusé (Free License seulement).");
  if (/\bnc\b|by-nc|non.?commercial|pas d'usage commercial/.test(l))
    return refuse("Licence NC (non commerciale) : refusé pour un usage monétisé.");
  if (/\bnd\b|by-nd|no.?deriv|pas de modification/.test(l))
    return refuse("Licence ND (pas de modification) : refusé pour un montage.");
  if (/\bsa\b|by-sa|share.?alike|partage à l'identique|partage a l'identique/.test(l))
    return refuse("Licence SA (partage à l'identique) : refusé sauf accord de Nlox.");
  if (/^(cc0|pdm)\b|cc0-1\.0|public domain|domaine public/.test(l))
    return { ok: true, credit_required: false,
             raison_fr: "CC0 / domaine public : utilisable sans crédit." };
  if (/^(by)\b|cc[ -]by\b|attribution/.test(l)) {
    if (mode === "cc0")
      return refuse("CC BY : crédit obligatoire, hors du filtre CC0 seulement.");
    return { ok: true, credit_required: true,
             raison_fr: "CC BY : utilisable avec le crédit généré dans la preuve." };
  }
  if (mode === "manuel")
    return { ok: true, credit_required: false,
             raison_fr: "Licence déclarée enregistrée dans la preuve : " +
               "vérifiez-la sur la page de l'asset avant publication." };
  return refuse("Licence non reconnue comme CC0/CC BY : refusé en import direct.");
}

function stripHtmlText(s) {
  return String(s == null ? "" : s)
    .replace(/<[^>]*>/g, " ")
    .replace(/&amp;/g, "&").replace(/&lt;/g, "<").replace(/&gt;/g, ">")
    .replace(/&quot;/g, '"').replace(/&#39;|&apos;/g, "'")
    .replace(/\s+/g, " ").trim();
}

function resourceCredit(asset, verdict) {
  if (!verdict || !verdict.credit_required) return "";
  if (asset.credit) return asset.credit;
  var parts = [asset.title || "Asset"];
  if (asset.author) parts.push("par " + asset.author);
  parts.push("licence " + (asset.licence || ""));
  if (asset.page_url) parts.push(asset.page_url);
  return parts.join(" — ");
}

function normalizeOpenverseItem(item, kind) {
  if (!item || typeof item !== "object" || !item.url) return null;
  var licence = String(item.license || "").toUpperCase() +
    (item.license_version ? " " + item.license_version : "");
  return {
    source_id: "openverse", source_name: "Openverse" +
      (item.source ? " (" + item.source + ")" : ""),
    kind: kind === "image" ? "image" : kind === "sfx" ? "sfx" : "musique",
    provenance: String(item.source || item.provider || "").toLowerCase(),
    title: stripHtmlText(item.title) || "Sans titre",
    author: stripHtmlText(item.creator),
    licence: licence.trim(),
    licence_url: item.license_url || "",
    page_url: item.foreign_landing_url || "",
    file_url: item.url,
    credit: stripHtmlText(item.attribution)
  };
}

function normalizeWikimediaPage(page, kind) {
  if (!page || typeof page !== "object") return null;
  var info = (page.imageinfo || [])[0];
  if (!info || !info.url) return null;
  var meta = info.extmetadata || {};
  function metaValue(key) {
    return meta[key] && meta[key].value != null ? String(meta[key].value) : "";
  }
  var title = String(page.title || "").replace(/^File:/, "")
    .replace(/_/g, " ").trim();
  return {
    source_id: "wikimedia-commons", source_name: "Wikimedia Commons",
    kind: kind,
    title: title || "Sans titre",
    author: stripHtmlText(metaValue("Artist")),
    licence: stripHtmlText(metaValue("LicenseShortName")),
    licence_url: metaValue("LicenseUrl"),
    page_url: info.descriptionurl || "",
    file_url: info.url,
    credit: stripHtmlText(metaValue("Attribution"))
  };
}

function buildOpenverseUrl(kind, query, mode) {
  var endpoint = kind === "image" ? "images" : "audio";
  var params = new URLSearchParams({
    q: String(query || ""), page_size: "12", format: "json",
    filter_dead: "true"
  });
  if (mode === "commercial") params.set("license_type", "commercial");
  else params.set("license", "cc0,pdm");
  return "https://api.openverse.org/v1/" + endpoint + "/?" + params.toString();
}

function buildWikimediaUrl(kind, query) {
  var filetype = kind === "clip" ? "video" : kind === "image" ? "bitmap" : "audio";
  var params = new URLSearchParams({
    action: "query", generator: "search", gsrnamespace: "6",
    gsrlimit: "20", gsrsearch: String(query || "") + " filetype:" + filetype,
    prop: "imageinfo", iiprop: "url|extmetadata",
    iiextmetadatafilter: "LicenseShortName|LicenseUrl|Artist|Attribution",
    format: "json", formatversion: "2", origin: "*"
  });
  return "https://commons.wikimedia.org/w/api.php?" + params.toString();
}

/* Preuve par asset : tout ce qu'il faut pour contester une réclamation. */
function buildProofRecord(asset, opts) {
  var o = opts || {};
  var verdict = licenceGuard(asset.licence, o.mode || "commercial");
  return {
    schema: "yourcut.asset-proof/1",
    source_id: asset.source_id || "",
    source_name: asset.source_name || "",
    provenance: asset.provenance || "",
    kind: asset.kind || "",
    title: asset.title || "",
    author: asset.author || "",
    licence: asset.licence || "",
    licence_url: asset.licence_url || "",
    page_url: asset.page_url || "",
    file_url: asset.file_url || "",
    credit: resourceCredit(asset, verdict),
    credit_required: Boolean(verdict.credit_required),
    import_mode: o.import_mode || "direct",
    date_import: o.date || new Date().toISOString(),
    sha256: o.sha256 || null
  };
}

function creditsBlock(proofs) {
  var lines = (Array.isArray(proofs) ? proofs : [])
    .filter(function (p) { return p && p.credit; })
    .map(function (p) { return "• " + p.credit; });
  if (!lines.length)
    return "Aucun crédit requis pour les assets enregistrés " +
      "(CC0 / domaine public ou licence sans attribution).";
  return "Crédits des ressources :\n" + lines.join("\n");
}

/* Validation d'une preuve manuelle. Pixabay (pause) et toute source
   inconnue sont refusés ; CC BY sans crédit est refusé. */
function validateManualProof(input, sources) {
  var d = input || {};
  var source = (Array.isArray(sources) ? sources : []).filter(function (s) {
    return s && s.id === d.source_id;
  })[0];
  if (!source) return "Choisissez le site d'origine dans le catalogue.";
  if (source.acces === "pause")
    return source.name + " est en pause : non connectable, preuve refusée.";
  if (!String(d.title || "").trim()) return "Titre de l'asset requis.";
  if (!/^https:\/\//.test(String(d.page_url || "").trim()))
    return "URL https de la page de l'asset requise (preuve).";
  var verdict = licenceGuard(d.licence, "manuel");
  if (!verdict.ok) return verdict.raison_fr;
  if (verdict.credit_required && !String(d.credit || "").trim())
    return "Licence CC BY : le crédit exact à publier est obligatoire.";
  return null;
}

/* ----- Effets sonores (yourcut.sfx-catalogue/1, miroir
   yourcut.stock.sfx) : sources auditées seulement, connectable en
   direct = Freesound CC0 via Openverse. Audits 2026-12-22 :
   SoundKit CC0 en sélection à embarquer avec preuve par fichier
   (aucun fichier embarqué), Wyzowl/Kenney/plinkfx/Meta Oculus en
   packs optionnels, Mirli moteur externe (NC bloqués), OpenShot
   GPL séparé jamais lié, Lots of Sounds/API Soundza BYOK,
   arnofaure/MaterialFoundry/fiehrfly/muses refusés, topics en
   découverte seulement ; tous non connectables (bouton désactivé,
   aucun lien). ----- */
var SFX_AUDITS = ["auditee_connectable",
  "selection_cc0_a_embarquer_non_connectable",
  "pack_optionnel_non_connectable",
  "moteur_externe_optionnel_non_connectable",
  "moteur_separe_gpl_non_connectable",
  "byok_non_connectable",
  "refuse_non_connectable",
  "decouverte_seulement_non_connectable",
  "a_auditer_non_connectable", "pause_non_connectable"];

function isValidSfxSource(s) {
  return Boolean(
    s && typeof s === "object" &&
    typeof s.id === "string" && /^[a-z0-9-]+$/.test(s.id) &&
    typeof s.nom === "string" && s.nom.length > 0 &&
    SFX_AUDITS.indexOf(s.audit) !== -1 &&
    typeof s.licence_fr === "string" && s.licence_fr.length > 0 &&
    (s.connectable === true) === (s.audit === "auditee_connectable")
  );
}

function buildSfxUrl(query, mode) {
  var params = new URLSearchParams({
    q: String(query || ""), page_size: "12", format: "json",
    filter_dead: "true", source: "freesound",
    license: mode === "commercial" ? "cc0,pdm,by" : "cc0,pdm"
  });
  return "https://api.openverse.org/v1/audio/?" + params.toString();
}

/* Garde-fou SFX : provenance Freesound + verdict licence. */
function sfxGuard(asset, mode) {
  if (!asset || String(asset.provenance || "").toLowerCase() !== "freesound")
    return { ok: false, credit_required: false,
             raison_fr: "Provenance autre que Freesound : refusé " +
               "dans la section SFX auditée." };
  return licenceGuard(asset.licence, mode);
}

/* ----- Ajouts communautaires (miroir yourcut.community/1) -----
   Déclaratif seulement : types fermés, aucun code/secret accepté.
   La validation serveur/Python reste la référence. */
var COMMUNITY_TYPES = ["effet_visuel", "effet_audio", "transition",
  "modele", "preset", "fonctionnalite"];
var COMMUNITY_SEED = [
  { id: "flou-royal", type: "effet_visuel", titre: "Flou royal",
    description: "Flou bleu royal translucide pour fonds et titres.",
    version: "1.0.0", licence: "CC-BY-4.0",
    auteur: { nom_affiche: "Communauté Quantum", compte_id: "quantum" } },
  { id: "fondu-doux", type: "transition", titre: "Fondu doux",
    description: "Fondu enchaîné lent entre deux plans.",
    version: "1.0.0", licence: "CC0-1.0",
    auteur: { nom_affiche: "Communauté Quantum", compte_id: "quantum" } },
  { id: "voix-claire", type: "preset", titre: "Voix claire",
    description: "Preset audio voix : présence et intelligibilité.",
    version: "1.0.0", licence: "CC-BY-4.0",
    auteur: { nom_affiche: "Communauté Quantum", compte_id: "quantum" } }
];

function validateCommunityItem(item) {
  if (!item || typeof item !== "object") return "Ajout invalide.";
  if (!/^[a-z0-9][a-z0-9-]{2,63}$/.test(item.id || "")) return "Identifiant invalide.";
  if (COMMUNITY_TYPES.indexOf(item.type) === -1) return "Type inconnu.";
  if (!item.titre || item.titre.trim().length < 3 || item.titre.length > 80)
    return "Titre de 3 à 80 caractères.";
  var texte = JSON.stringify(item);
  if (/<script|javascript:|ghp_[A-Za-z0-9]{20,}|sk-[A-Za-z0-9]{20,}|-----BEGIN/i.test(texte))
    return "Contenu actif ou secret refusé.";
  if (/"(code|script|shell|command|url|html|token|secret|password)"\s*:/i.test(texte))
    return "Clé interdite : ajouts déclaratifs seulement.";
  return null;
}

function filterCommunity(items, type) {
  return (items || []).filter(function (i) {
    return !type || type === "all" || i.type === type;
  });
}

if (typeof module !== "undefined" && module.exports) {
  module.exports = {
    formatDuration: formatDuration,
    isValidProject: isValidProject,
    filterProjects: filterProjects,
    clipAtTime: clipAtTime,
    isValidTemplate: isValidTemplate,
    filterTemplates: filterTemplates,
    QUANTUM_SERVICES: QUANTUM_SERVICES,
    QUANTUM_SERVICE_SOON: QUANTUM_SERVICE_SOON,
    QUANTUM_OAUTH: QUANTUM_OAUTH,
    QUANTUM_SCOPE_RE: QUANTUM_SCOPE_RE,
    isOAuthConfigured: isOAuthConfigured,
    resolveConsent: resolveConsent,
    defaultScopes: defaultScopes,
    filterGrantedScopes: filterGrantedScopes,
    base64UrlEncode: base64UrlEncode,
    randomToken: randomToken,
    pkceChallenge: pkceChallenge,
    buildAuthorizeUrl: buildAuthorizeUrl,
    parseCallback: parseCallback,
    validateCallback: validateCallback,
    normalizeLinkCode: normalizeLinkCode,
    RELAY_CONTRACT: RELAY_CONTRACT,
    RELAY_ERROR_CODES: RELAY_ERROR_CODES,
    sanitizeRelayErrorCode: sanitizeRelayErrorCode,
    relayErrorMessage: relayErrorMessage,
    buildRelayTransport: buildRelayTransport,
    createDeviceLink: createDeviceLink,
    WEB_RELAY_CAPABILITIES: WEB_RELAY_CAPABILITIES,
    RELAY_POLL_INTERVAL_MS: RELAY_POLL_INTERVAL_MS,
    executeWebRelayAction: executeWebRelayAction,
    LOGIN_HINT_KEY: LOGIN_HINT_KEY,
    DEFAULT_LOGIN_HINT: DEFAULT_LOGIN_HINT,
    WELCOME_INTENTS: WELCOME_INTENTS,
    normalizeLoginHintEmail: normalizeLoginHintEmail,
    resolvePrefillEmail: resolvePrefillEmail,
    resolveAccountRole: resolveAccountRole,
    resolveWhoami: resolveWhoami,
    validateTokenResponse: validateTokenResponse,
    isPendingFresh: isPendingFresh,
    readBoundedJson: readBoundedJson,
    isFirstLaunch: isFirstLaunch,
    resolveStateBadge: resolveStateBadge,
    COMMUNITY_TYPES: COMMUNITY_TYPES,
    COMMUNITY_SEED: COMMUNITY_SEED,
    validateCommunityItem: validateCommunityItem,
    filterCommunity: filterCommunity,
    RESOURCE_KINDS: RESOURCE_KINDS,
    isValidResourceSource: isValidResourceSource,
    filterResourceSources: filterResourceSources,
    licenceGuard: licenceGuard,
    stripHtmlText: stripHtmlText,
    normalizeOpenverseItem: normalizeOpenverseItem,
    normalizeWikimediaPage: normalizeWikimediaPage,
    buildOpenverseUrl: buildOpenverseUrl,
    buildWikimediaUrl: buildWikimediaUrl,
    buildProofRecord: buildProofRecord,
    creditsBlock: creditsBlock,
    validateManualProof: validateManualProof,
    SFX_AUDITS: SFX_AUDITS,
    isValidSfxSource: isValidSfxSource,
    buildSfxUrl: buildSfxUrl,
    sfxGuard: sfxGuard
  };
}

/* ---------- Application navigateur ---------- */

if (typeof document !== "undefined") {
  (function init() {
    var state = {
      projects: [],
      templates: [],
      filter: "all",
      templateCategory: "all",
      query: "",
      selectedId: null,
      playing: false,
      timeS: 0,
      rafId: null,
      lastTick: null
    };

    function $(id) { return document.getElementById(id); }
    function el(tag, className, text) {
      var node = document.createElement(tag);
      if (className) node.className = className;
      if (text != null) node.textContent = text;
      return node;
    }

    /* ----- Snackbar ----- */
    var snackbarTimer = null;
    function showSnackbar(message) {
      var bar = $("snackbar");
      $("snackbar-text").textContent = message;
      bar.hidden = false;
      window.clearTimeout(snackbarTimer);
      snackbarTimer = window.setTimeout(function () { bar.hidden = true; }, 4500);
    }
    $("snackbar-close").addEventListener("click", function () {
      $("snackbar").hidden = true;
    });

    /* ----- Thème clair/sombre (système par défaut, choix mémorisé) ----- */
    function applyTheme(theme, announce) {
      document.documentElement.setAttribute("data-theme", theme);
      var btn = $("theme-btn");
      btn.setAttribute("aria-pressed", theme === "dark" ? "true" : "false");
      btn.setAttribute("aria-label", theme === "dark"
        ? "Passer au thème clair" : "Passer au thème sombre");
      var meta = document.querySelector('meta[name="theme-color"]');
      if (meta) meta.setAttribute("content", theme === "dark" ? "#0b1222" : "#1d4ed8");
      try { window.localStorage.setItem("yourcut-theme", theme); } catch (e) { /* stockage indisponible */ }
      if (announce) showSnackbar(theme === "dark" ? "Thème sombre activé." : "Thème clair activé.");
    }
    var savedTheme = null;
    try { savedTheme = window.localStorage.getItem("yourcut-theme"); } catch (e) { savedTheme = null; }
    if (savedTheme === "dark" || savedTheme === "light") {
      applyTheme(savedTheme, false);
    } else if (window.matchMedia("(prefers-color-scheme: dark)").matches) {
      applyTheme("dark", false);
    }
    $("theme-btn").addEventListener("click", function () {
      var current = document.documentElement.getAttribute("data-theme");
      applyTheme(current === "dark" ? "light" : "dark", true);
    });

    /* ----- Accessibilité 1083/1084 : contraste élevé + taille de
       texte, choix mémorisés localement (réglages MCP
       high_contrast_set / text_scale_set). ----- */
    var contrastBtn = $("contrast-btn");
    var scaleSelect = $("text-scale-select");
    function applyContrast(high, announce) {
      if (high) {
        document.documentElement.setAttribute("data-contrast", "high");
      } else {
        document.documentElement.removeAttribute("data-contrast");
      }
      if (contrastBtn) {
        contrastBtn.setAttribute("aria-pressed", high ? "true" : "false");
      }
      try {
        window.localStorage.setItem(
          "yourcut-contrast", high ? "high" : "standard");
      } catch (e) { /* stockage indisponible */ }
      if (announce) {
        showSnackbar(high ? "Contraste élevé activé."
                          : "Contraste élevé désactivé.");
      }
    }
    function applyTextScale(scale, announce) {
      if (!(scale >= 0.85 && scale <= 2.0)) return;
      document.documentElement.style.setProperty(
        "--yc-text-scale", String(scale));
      if (scaleSelect) scaleSelect.value = String(scale);
      try {
        window.localStorage.setItem("yourcut-text-scale", String(scale));
      } catch (e) { /* stockage indisponible */ }
      if (announce) {
        showSnackbar("Taille du texte : "
                     + Math.round(scale * 100) + " %.");
      }
    }
    try {
      applyContrast(
        window.localStorage.getItem("yourcut-contrast") === "high",
        false);
      applyTextScale(parseFloat(
        window.localStorage.getItem("yourcut-text-scale")), false);
    } catch (e) { /* stockage indisponible */ }
    if (contrastBtn) {
      contrastBtn.addEventListener("click", function () {
        applyContrast(
          document.documentElement.getAttribute("data-contrast")
            !== "high", true);
      });
    }
    if (scaleSelect) {
      scaleSelect.addEventListener("change", function () {
        applyTextScale(parseFloat(scaleSelect.value), true);
      });
    }

    /* ----- Navigation entre vues ----- */
    var navItems = Array.prototype.slice.call(document.querySelectorAll(".nav-item"));
    /* "timeline" (Montage démo lecture seule) reste une vue routable
       (#timeline, ouverture d'un projet démo) sans destination nav :
       la nav garde 8 destinations, "editor" en tête. */
    var VIEW_NAMES = ["editor", "projects", "timeline", "templates", "community", "ressources", "sfx", "connexion", "about"];
    /* pushHash : la navigation par l'utilisateur écrit #vue dans
       l'URL (partage, rechargement sur la même vue, bouton retour
       du navigateur). Le routage initial et le retour OAuth ne
       poussent rien : leur URL est déjà la bonne. */
    function showView(name, focusMain, pushHash) {
      navItems.forEach(function (item) {
        var active = item.getAttribute("data-view") === name;
        item.classList.toggle("is-active", active);
        if (active) item.setAttribute("aria-current", "page");
        else item.removeAttribute("aria-current");
      });
      VIEW_NAMES.forEach(function (view) {
        var section = $("view-" + view);
        var active = view === name;
        section.hidden = !active;
        section.classList.toggle("is-active", active);
      });
      if (name !== "timeline") stopPlayback();
      if (pushHash && window.location.hash !== "#" + name) {
        try { window.history.pushState(null, "", "#" + name); }
        catch (e) { /* URL non modifiable : la vue reste affichée */ }
      }
      if (focusMain) $("main").focus({ preventScroll: true });
      window.scrollTo({ top: 0 });
    }
    navItems.forEach(function (item) {
      item.addEventListener("click", function () {
        showView(item.getAttribute("data-view"), false, true);
      });
    });
    /* Bouton retour/avance et lien collé : suivre le hash. Un hash
       inconnu (ancre interne, retour OAuth déjà purgé) ne change
       pas la vue. */
    window.addEventListener("hashchange", function () {
      var name = window.location.hash.replace("#", "");
      if (VIEW_NAMES.indexOf(name) !== -1) showView(name, false, false);
    });

    /* ----- Cartes projets ----- */
    function projectCard(project) {
      var card = el("article", "project-card glass");

      var thumb = el("div", "project-thumb" + (project.format === "short" ? " is-short" : ""));
      thumb.setAttribute("aria-hidden", "true");
      thumb.appendChild(el("span", "thumb-format",
        (project.format === "short" ? "Short " : "Long ") + (project.aspect || "")));
      var play = el("span", "thumb-play");
      var disc = el("span", null, "▶");
      play.appendChild(disc);
      thumb.appendChild(play);
      thumb.appendChild(el("span", "thumb-duration", formatDuration(project.duration_s)));
      card.appendChild(thumb);

      card.appendChild(el("h2", "project-title", project.title));
      card.appendChild(el("p", "project-desc", project.description || ""));

      var meta = el("p", "project-meta-line");
      var pill = el("span", "status-pill",
        (project.status === "draft" ? "✎ " : "✓ ") + (project.status_label_fr || project.status || ""));
      meta.appendChild(pill);
      meta.appendChild(el("span", null, "Modifié le " + (project.updated_fr || "—")));
      meta.appendChild(el("span", null, project.resolution || ""));
      card.appendChild(meta);

      var btn = el("button", "btn btn-primary", "Ouvrir le montage");
      btn.type = "button";
      btn.setAttribute("aria-label", "Ouvrir le montage de « " + project.title + " » (lecture seule)");
      btn.addEventListener("click", function () {
        selectProject(project.id, true);
      });
      card.appendChild(btn);
      return card;
    }

    function renderProjects() {
      var grid = $("projects-grid");
      grid.textContent = "";
      var visible = filterProjects(state.projects, state.query, state.filter);
      visible.forEach(function (p) { grid.appendChild(projectCard(p)); });
      $("projects-empty").hidden = visible.length !== 0;
      $("projects-status").textContent = visible.length === 0
        ? "Aucun projet démo affiché."
        : visible.length + (visible.length > 1 ? " projets démo affichés" : " projet démo affiché") +
          " sur " + state.projects.length + " — lecture seule, données locales.";
    }

    $("search-input").addEventListener("input", function (event) {
      state.query = event.target.value;
      renderProjects();
    });
    Array.prototype.forEach.call(document.querySelectorAll(".chip[data-filter]"), function (chip) {
      chip.addEventListener("click", function () {
        state.filter = chip.getAttribute("data-filter");
        Array.prototype.forEach.call(document.querySelectorAll(".chip[data-filter]"), function (c) {
          var active = c === chip;
          c.classList.toggle("is-active", active);
          c.setAttribute("aria-pressed", active ? "true" : "false");
        });
        renderProjects();
      });
    });
    $("reset-filters").addEventListener("click", function () {
      state.query = "";
      $("search-input").value = "";
      document.querySelector('.chip[data-filter="all"]').click();
    });

    /* ----- Modèles Quantum Effets (catalogue généré) ----- */
    function templatePreview(t) {
      /* Miniature dessinée depuis les éléments réels du template
         (boîtes normalisées 16:9, couleurs du thème bleu royal) :
         aucun asset, aucun innerHTML, textContent uniquement. */
      var box = el("div", "template-preview");
      box.setAttribute("aria-hidden", "true");
      t.preview.elements.forEach(function (e) {
        var node = el("span", "template-preview-el kind-" + e.kind,
          e.kind === "text" ? e.text : null);
        node.style.left = (e.box.x * 100) + "%";
        node.style.top = (e.box.y * 100) + "%";
        node.style.width = (e.box.w * 100) + "%";
        node.style.height = (e.box.h * 100) + "%";
        if (e.kind === "shape") {
          node.style.background = e.gradient_to
            ? "linear-gradient(135deg," + e.fill + "," + e.gradient_to + ")"
            : e.fill;
          if (e.border) node.style.border = "1px solid " + e.border;
          /* radius_px est à l'échelle 1080p : miniature ~1/6. */
          node.style.borderRadius = Math.min(24, (e.radius_px || 0) / 6) + "px";
        } else {
          node.style.color = e.color;
          node.style.fontWeight = String(e.font_weight || 500);
          node.style.textAlign = e.align || "left";
          node.style.textTransform = e.uppercase ? "uppercase" : "none";
          /* Taille relative au conteneur (cqw) : 1080p -> miniature. */
          node.style.fontSize = ((e.font_size_px_1080 || 40) / 19.2) + "cqw";
        }
        box.appendChild(node);
      });
      return box;
    }

    function templateCard(t) {
      var card = el("article", "template-card glass");
      card.appendChild(templatePreview(t));
      card.appendChild(el("h2", "project-title", t.name_fr));
      card.appendChild(el("p", null, t.category_fr + " — " + (t.description_fr || "")));
      var meta = el("p", "project-meta-line");
      meta.appendChild(el("span", "status-pill",
        t.duration_s_default.toLocaleString("fr-FR") + " s @30 fps"));
      meta.appendChild(el("span", null,
        t.formats.map(function (f) { return f.label_fr; }).join(" · ")));
      meta.appendChild(el("span", null, "v" + t.version));
      card.appendChild(meta);
      var props = el("ul", "template-props");
      t.props.forEach(function (prop) {
        var item = el("li");
        item.appendChild(el("strong", null, prop.label_fr + " : "));
        item.appendChild(el("span", null,
          "« " + prop.default + " » (" + prop.max_chars + " car. max" +
          (prop.required ? ", requis" : "") + ")"));
        props.appendChild(item);
      });
      card.appendChild(props);
      card.appendChild(el("p", "template-motion",
        "Entrées ressort (damping " + t.motion.damping[0] + "–" +
        t.motion.damping[1] + ", stiffness " + t.motion.stiffness[0] +
        "–" + t.motion.stiffness[1] + "), décalées — aucun asset tiers."));
      return card;
    }

    function renderTemplates() {
      var grid = $("templates-grid");
      grid.textContent = "";
      var visible = filterTemplates(state.templates, state.templateCategory);
      visible.forEach(function (t) { grid.appendChild(templateCard(t)); });
      $("templates-empty").hidden = visible.length !== 0;
      $("templates-status").textContent = visible.length === 0
        ? "Aucun modèle Quantum affiché."
        : visible.length + (visible.length > 1 ? " modèles Quantum affichés" :
            " modèle Quantum affiché") + " sur " + state.templates.length +
          " — catalogue local généré depuis yourcut/templates/.";
    }

    Array.prototype.forEach.call(
      document.querySelectorAll("[data-template-category]"), function (chip) {
        chip.addEventListener("click", function () {
          state.templateCategory = chip.getAttribute("data-template-category");
          Array.prototype.forEach.call(
            document.querySelectorAll("[data-template-category]"), function (c) {
              var active = c === chip;
              c.classList.toggle("is-active", active);
              c.setAttribute("aria-pressed", active ? "true" : "false");
            });
          renderTemplates();
        });
      });

    /* ----- Timeline ----- */
    function selectedProject() {
      var found = null;
      state.projects.forEach(function (p) {
        if (p.id === state.selectedId) found = p;
      });
      return found;
    }

    function renderTimeline() {
      var project = selectedProject();
      var tracksBox = $("tracks");
      var clipList = $("clip-list");
      var metaBox = $("project-meta");
      tracksBox.textContent = "";
      clipList.textContent = "";
      metaBox.textContent = "";

      if (!project) {
        $("timeline-lead").textContent = "Sélectionnez un projet démo pour voir ses pistes.";
        $("preview-title").textContent = "Aucun projet";
        $("preview-format").textContent = "";
        $("preview-clip").textContent = "";
        $("play-btn").disabled = true;
        $("scrub").disabled = true;
        return;
      }

      $("timeline-lead").textContent = "« " + project.title + " » — pistes et clips en lecture seule.";
      $("preview-title").textContent = project.title;
      $("preview-format").textContent =
        (project.format === "short" ? "Short vertical " : "Vidéo longue ") +
        (project.aspect || "") + " · " + (project.resolution || "");
      var preview = $("preview");
      preview.className = "preview " + (project.format === "short" ? "preview-tall" : "preview-wide");
      preview.setAttribute("aria-label",
        "Aperçu statique de « " + project.title + " », format " + (project.aspect || ""));

      project.tracks.forEach(function (track) {
        var row = el("div", "track");
        row.appendChild(el("span", "track-name", track.name));
        var lane = el("div", "track-lane");
        lane.setAttribute("aria-hidden", "true");
        track.clips.forEach(function (clip) {
          var block = el("span", "clip-block kind-" + (track.kind || "video"), clip.label);
          block.style.left = (clip.start_s / project.duration_s * 100) + "%";
          block.style.width = ((clip.end_s - clip.start_s) / project.duration_s * 100) + "%";
          block.title = clip.label + " · " + formatDuration(clip.start_s) +
            " → " + formatDuration(clip.end_s);
          lane.appendChild(block);
        });
        var head = el("span", "playhead");
        head.setAttribute("data-playhead", "true");
        lane.appendChild(head);
        row.appendChild(lane);
        tracksBox.appendChild(row);

        track.clips.forEach(function (clip) {
          var item = el("li");
          item.setAttribute("data-clip-start", String(clip.start_s));
          item.setAttribute("data-clip-end", String(clip.end_s));
          item.appendChild(el("span", "clip-track", track.name));
          item.appendChild(el("span", null, clip.label));
          item.appendChild(el("span", "clip-time",
            formatDuration(clip.start_s) + " → " + formatDuration(clip.end_s)));
          clipList.appendChild(item);
        });
      });

      [
        ["Titre", project.title],
        ["Format", (project.format === "short" ? "Short " : "Long ") + (project.aspect || "")],
        ["Résolution", project.resolution || "—"],
        ["Durée", formatDuration(project.duration_s)],
        ["État", project.status_label_fr || project.status || "—"],
        ["Modifié le", project.updated_fr || "—"],
        ["Moteur", project.engine || "—"],
        ["Pistes", String(project.tracks.length)],
        ["Accès", "Lecture seule (démo statique)"]
      ].forEach(function (pair) {
        var wrap = el("div");
        wrap.appendChild(el("dt", null, pair[0]));
        wrap.appendChild(el("dd", null, pair[1]));
        metaBox.appendChild(wrap);
      });

      $("play-btn").disabled = false;
      $("scrub").disabled = false;
      $("time-total").textContent = formatDuration(project.duration_s);
      updatePlayhead();
    }

    function updatePlayhead() {
      var project = selectedProject();
      if (!project) return;
      var ratio = Math.min(1, Math.max(0, state.timeS / project.duration_s));
      Array.prototype.forEach.call(document.querySelectorAll("[data-playhead]"), function (head) {
        head.style.left = (ratio * 100) + "%";
      });
      $("scrub").value = String(Math.round(ratio * 1000));
      $("time-current").textContent = formatDuration(state.timeS);
      var clip = clipAtTime(project, Math.min(state.timeS, project.duration_s - 0.001));
      $("preview-clip").textContent = clip ? "Clip : " + clip.label : "";
      Array.prototype.forEach.call($("clip-list").children, function (item) {
        var start = Number(item.getAttribute("data-clip-start"));
        var end = Number(item.getAttribute("data-clip-end"));
        item.classList.toggle("is-current", state.timeS >= start && state.timeS < end);
      });
    }

    function setPlaying(playing) {
      state.playing = playing;
      var btn = $("play-btn");
      btn.setAttribute("aria-pressed", playing ? "true" : "false");
      btn.setAttribute("aria-label", playing
        ? "Mettre l'aperçu en pause" : "Lire l'aperçu du montage");
      $("play-icon").firstElementChild.setAttribute("d",
        playing ? "M7 5h4v14H7V5Zm6 0h4v14h-4V5Z" : "M8 5v14l11-7L8 5Z");
    }
    function stopPlayback() {
      if (state.rafId) window.cancelAnimationFrame(state.rafId);
      state.rafId = null;
      state.lastTick = null;
      if (state.playing) setPlaying(false);
    }
    function tick(now) {
      var project = selectedProject();
      if (!project || !state.playing) return;
      if (state.lastTick == null) state.lastTick = now;
      var delta = (now - state.lastTick) / 1000;
      state.lastTick = now;
      /* Lecture d'aperçu accélérée pour les longs formats : 1 s réelle = durée/60. */
      var speed = Math.max(1, project.duration_s / 60);
      state.timeS += delta * speed;
      if (state.timeS >= project.duration_s) {
        state.timeS = project.duration_s;
        updatePlayhead();
        stopPlayback();
        showSnackbar("Fin de l'aperçu de « " + project.title + " ».");
        return;
      }
      updatePlayhead();
      state.rafId = window.requestAnimationFrame(tick);
    }
    $("play-btn").addEventListener("click", function () {
      var project = selectedProject();
      if (!project) return;
      if (state.playing) { stopPlayback(); return; }
      if (state.timeS >= project.duration_s) state.timeS = 0;
      setPlaying(true);
      state.lastTick = null;
      state.rafId = window.requestAnimationFrame(tick);
    });
    $("scrub").addEventListener("input", function (event) {
      var project = selectedProject();
      if (!project) return;
      state.timeS = Number(event.target.value) / 1000 * project.duration_s;
      updatePlayhead();
    });

    function selectProject(id, goToTimeline) {
      state.selectedId = id;
      state.timeS = 0;
      stopPlayback();
      renderTimeline();
      if (goToTimeline) {
        showView("timeline", false, true);
        var project = selectedProject();
        if (project) showSnackbar("« " + project.title + " » ouvert en lecture seule.");
      }
    }

    /* ----- Chargement des données démo (fichier statique local) ----- */
    function loadDemo() {
      return window.fetch("demo-projects.json", { cache: "no-cache" })
        .then(function (response) {
          if (!response.ok) throw new Error("HTTP " + response.status);
          return response.json();
        })
        .then(function (data) {
          state.projects = (Array.isArray(data.projects) ? data.projects : [])
            .filter(isValidProject);
          renderProjects();
          if (state.projects.length > 0) selectProject(state.projects[0].id, false);
          else renderTimeline();
        })
        .catch(function () {
          $("projects-status").textContent =
            "Impossible de lire demo-projects.json. Servez ce dossier en HTTP " +
            "(par exemple : python3 -m http.server) plutôt qu'en file://.";
          showSnackbar("Projets démo illisibles : servez le dossier en HTTP local.");
        });
    }

    /* ----- PWA : installation + hors-ligne ----- */
    var deferredInstall = null;
    window.addEventListener("beforeinstallprompt", function (event) {
      event.preventDefault();
      deferredInstall = event;
      $("install-btn").hidden = false;
    });
    $("install-btn").addEventListener("click", function () {
      if (!deferredInstall) return;
      deferredInstall.prompt();
      deferredInstall.userChoice.then(function () {
        deferredInstall = null;
        $("install-btn").hidden = true;
      });
    });
    window.addEventListener("offline", function () {
      showSnackbar("Hors-ligne : la démo statique reste disponible.");
    });
    window.addEventListener("online", function () {
      showSnackbar("Connexion rétablie.");
    });
    if ("serviceWorker" in navigator &&
        (window.location.protocol === "https:" ||
         window.location.hostname === "localhost" ||
         window.location.hostname === "127.0.0.1")) {
      window.addEventListener("load", function () {
        navigator.serviceWorker.register("service-worker.js").catch(function () {
          /* Hors-ligne indisponible : la page reste utilisable en ligne. */
        });
      });
    }

    function loadTemplates() {
      return window.fetch("templates-catalogue.json", { cache: "no-cache" })
        .then(function (response) {
          if (!response.ok) throw new Error("HTTP " + response.status);
          return response.json();
        })
        .then(function (data) {
          state.templates = (Array.isArray(data.templates) ? data.templates : [])
            .filter(isValidTemplate);
          renderTemplates();
        })
        .catch(function () {
          state.templates = [];
          renderTemplates();
          $("templates-status").textContent =
            "Catalogue des modèles illisible (templates-catalogue.json). " +
            "Régénérez-le : python3 yourcut/templates/catalogue.py";
        });
    }

    /* ----- Connexion Quantum : OAuth 2.1 + PKCE, mémoire seule -----
       - Aucun mot de passe ni code à coller dans l'app : redirection
         vers la page d'auth Quantum unique (domaine affiché avant).
       - state + code_verifier : sessionStorage le temps du retour
         (TTL 15 min), purgés dès le callback lu. Ce ne sont pas des
         tokens ; les TOKENS ne vivent qu'en mémoire JS (variable
         ci-dessous), jamais dans un stockage : recharger la page
         déconnecte, c'est voulu.
       - Callback : URL purgée (history.replaceState) AVANT l'échange,
         state/iss validés fail-closed, erreurs génériques.
       - Échange et révocation : POST form-encoded, redirections
         refusées, credentials omis, cache no-store.
       - clientId officiel "yourcut-web" pré-enregistré serveur
         (activation 2026-12-22) : bouton actif seulement si
         l'allowlist issuer+clientId épinglés passe. */
    var PENDING_KEY = "yourcut-quantum-oauth-pending";
    /* Accueil premier lancement : seul le choix « continuer sans
       compte en local » est mémorisé (préférence d'affichage, aucun
       droit, aucun e-mail, aucun token). Sans ce choix et sans lien
       profond, l'app s'ouvre sur la vue #connexion (carte accueil). */
    var ACCUEIL_KEY = "yourcut-accueil-choix";
    var accueilChoice = null;
    try { accueilChoice = window.localStorage.getItem(ACCUEIL_KEY); } catch (e) { accueilChoice = null; }
    /* Pré-remplissage e-mail : config locale de cet appareil
       seulement (LOGIN_HINT_KEY), vide par défaut, aucun privilège. */
    try {
      $("accueil-email").value = resolvePrefillEmail(
        window.localStorage.getItem(LOGIN_HINT_KEY));
    } catch (e) { $("accueil-email").value = DEFAULT_LOGIN_HINT; }
    var quantumSession = null; /* {accessToken, refreshToken, scopes, expiresAt, role} mémoire seule */
    var expiryTimer = null;

    function journal(message) {
      var list = $("connexion-journal");
      var item = el("li", null, message);
      list.insertBefore(item, list.firstChild);
      while (list.children.length > 8) list.removeChild(list.lastChild);
    }

    function requestedScopes() {
      var selection = {};
      Array.prototype.forEach.call(
        document.querySelectorAll("[data-consent]"), function (box) {
          if (box.checked && !box.disabled) {
            selection[box.getAttribute("data-consent")] = true;
          }
        });
      return resolveConsent(selection);
    }

    function renderStateBadge() {
      var badge = $("state-badge");
      var text = $("state-badge-text");
      if (!badge || !text) return;
      var link = (typeof deviceLink !== "undefined" && deviceLink)
        ? deviceLink.status() : {};
      var view = resolveStateBadge({
        connected: Boolean(quantumSession),
        localMode: !quantumSession && accueilChoice === "local",
        paired: Boolean(link.paired),
        paused: Boolean(link.paused),
        online: Boolean(link.paired && !link.paused &&
          link.last_poll_ok_at &&
          (Date.now() - link.last_poll_ok_at < 90000))
      });
      text.textContent = view.label;
      badge.title = view.title;
    }

    function renderConnexion() {
      var configured = isOAuthConfigured();
      var granted = quantumSession ? quantumSession.scopes : [];
      QUANTUM_SERVICES.forEach(function (service) {
        var pill = $("svc-status-" + service);
        var write = granted.indexOf("quantum:" + service + ":write") !== -1;
        var read = granted.indexOf("quantum:" + service + ":read") !== -1;
        pill.textContent = write ? "✓ Connecté · lire + écrire"
          : read ? "✓ Connecté · lire" : "○ Non connecté";
      });
      var connected = Boolean(quantumSession);
      var localMode = !connected && accueilChoice === "local";
      /* Premier lancement : écran d'accueil resserré (CSS
         body[data-welcome="1"]) pour que les trois choix tiennent
         dans le premier écran, même sur téléphone ; le détail
         écosystème reste dessous, accessible en défilant. */
      document.body.dataset.welcome =
        (!connected && isFirstLaunch(accueilChoice)) ? "1" : "0";
      $("connexion-state").textContent = connected
        ? "Connecté à l'écosystème Quantum"
        : localMode ? "Sans compte · local" : "Non connecté";
      var wanted = requestedScopes();
      $("consent-summary").textContent = connected
        ? "Accès accordés : " + (granted.join(", ") || "aucun") +
          ". Session en mémoire seule : recharger la page déconnecte."
        : wanted.length
          ? "À la connexion, accès demandés : " + wanted.join(", ") + "."
          : "Aucun accès coché : cochez au moins un service en lecture.";
      $("oauth-open").disabled = !configured || wanted.length === 0;
      $("oauth-open").textContent = connected
        ? "Reconnecter avec ces accès" : "Se connecter à Quantum";
      $("oauth-note").textContent = configured
        ? "Vous allez ouvrir quantum-mcp-nlox.vercel.app dans ce navigateur " +
          "pour vous connecter à votre compte Quantum. YourCut ne vous " +
          "demandera jamais votre mot de passe ni un code à coller."
        : "Connexion pas encore activée : le client officiel YourCut Web " +
          "n'est pas encore enregistré côté Quantum (enregistrement " +
          "préalable exigé, pas d'enregistrement libre usurpable). " +
          "Aucun appel réseau n'est fait et vos choix d'accès ci-dessous " +
          "sont déjà ceux qui seront demandés, en lecture par défaut.";
      $("revoke-device").disabled = !connected;
      /* Carte d'accueil premier lancement : même état, mêmes règles.
         Créer/se connecter suivent l'activation OAuth (client
         pré-enregistré + au moins un accès coché) ; le local est
         toujours disponible. Le rôle affiché vient uniquement de
         la réponse serveur (quantumSession.role), jamais de l'e-mail. */
      $("accueil-state").textContent = connected
        ? "Connecté à l'écosystème Quantum"
        : localMode ? "Sans compte · local" : "Non connecté";
      $("accueil-create").disabled = !configured || wanted.length === 0;
      $("accueil-signin").disabled = !configured || wanted.length === 0;
      $("accueil-local").textContent = localMode
        ? "Continuer sans compte en local (actif)"
        : "Continuer sans compte en local";
      $("accueil-note").textContent = connected
        ? "Session Quantum active en mémoire seule : les services de " +
          "l'écosystème ci-dessous montrent vos accès accordés. " +
          "Recharger la page déconnecte."
        : configured
          ? "« Créer un compte Quantum » et « Se connecter » ouvrent la " +
            "page d'authentification Quantum unique dans votre navigateur " +
            "(quantum-mcp-nlox.vercel.app) : aucun mot de passe dans " +
            "YourCut. « Continuer sans compte » reste 100 % local."
          : "Création de compte et connexion pas encore activées : le " +
            "client officiel YourCut Web n'est pas encore enregistré côté " +
            "Quantum, aucun appel réseau n'est fait. En attendant, " +
            "« Continuer sans compte en local » fonctionne dès maintenant.";
      $("accueil-role").textContent = connected && quantumSession.role === "admin"
        ? "Rôle administrateur confirmé par le whoami du serveur Quantum pour " +
          "cette session."
        : connected
          ? "Connecté sans rôle administrateur confirmé par le whoami serveur : " +
            "aucun privilège d'administration dans YourCut."
          : "Aucun privilège local : l'e-mail ne donne aucun " +
            "droit dans YourCut. Un rôle administrateur n'existe que " +
            "s'il est confirmé par le whoami du serveur Quantum.";
      renderStateBadge();
    }

    function clearSession(message) {
      quantumSession = null;
      if (expiryTimer) { window.clearTimeout(expiryTimer); expiryTimer = null; }
      renderConnexion();
      if (message) { journal(message); showSnackbar(message); }
    }

    function armExpiry() {
      if (expiryTimer) window.clearTimeout(expiryTimer);
      if (!quantumSession || !quantumSession.expiresAt) return;
      var delay = Math.max(0, quantumSession.expiresAt - Date.now());
      expiryTimer = window.setTimeout(function () {
        /* Expiration : révoquer au mieux avant d'oublier, sinon le
           refresh token resterait valable côté serveur. */
        revokeTokensBestEffort(quantumSession);
        clearSession("Session Quantum expirée et révoquée au mieux : " +
          "reconnectez-vous.");
      }, delay);
    }

    function redirectUri() {
      return window.location.origin + window.location.pathname;
    }

    /* intent : "signup" (créer un compte), "signin" (se connecter)
       ou absent (bouton de la carte Accès). Même page d'auth Quantum
       unique dans le navigateur ; l'e-mail validé part en
       login_hint et est enregistré comme config locale de cet
       appareil (champ vide = config effacée), jamais un privilège.
       Un e-mail
       saisi mais invalide bloque avec un message (fail-closed),
       un champ vide part sans indice. */
    function startOAuth(intent) {
      if (!isOAuthConfigured()) return;
      var scopes = requestedScopes();
      if (!scopes.length) return;
      var emailRaw = $("accueil-email").value;
      var loginHint = normalizeLoginHintEmail(emailRaw);
      if (String(emailRaw || "").trim() && !loginHint) {
        $("accueil-note").textContent =
          "Adresse e-mail invalide : corrigez-la ou effacez le champ " +
          "pour continuer sans indice.";
        $("accueil-email").focus();
        showSnackbar("Adresse e-mail invalide.");
        return;
      }
      /* Config locale du login_hint : e-mail validé enregistré sur
         cet appareil seulement, champ vide = effacé. Aucun droit. */
      try {
        if (loginHint) window.localStorage.setItem(LOGIN_HINT_KEY, loginHint);
        else window.localStorage.removeItem(LOGIN_HINT_KEY);
      } catch (e) { /* config locale indisponible : champ vide au retour */ }
      var state = randomToken(32);
      var verifier = randomToken(32);
      pkceChallenge(verifier).then(function (challenge) {
        try {
          window.sessionStorage.setItem(PENDING_KEY, JSON.stringify({
            state: state, verifier: verifier, scopes: scopes,
            intent: intent === "signup" ? "signup" : "signin",
            createdAt: Date.now()
          }));
        } catch (e) {
          showSnackbar("Stockage de session indisponible : connexion impossible ici.");
          return;
        }
        /* Reconnexion : la redirection recharge la page et perd la
           session mémoire ; révoquer l'ancienne au mieux d'abord
           (keepalive), jamais de refresh orphelin. */
        if (quantumSession) {
          revokeTokensBestEffort(quantumSession);
          quantumSession = null;
        }
        journal((intent === "signup"
          ? "Création de compte : redirection"
          : "Connexion : redirection") +
          " vers quantum-mcp-nlox.vercel.app (" +
          scopes.length + " scope(s), lecture par défaut).");
        window.location.assign(buildAuthorizeUrl({
          issuer: QUANTUM_OAUTH.issuer,
          clientId: QUANTUM_OAUTH.clientId,
          redirectUri: redirectUri(),
          scopes: scopes, state: state, challenge: challenge,
          loginHint: loginHint, intent: intent
        }));
      }).catch(function () {
        showSnackbar("Connexion impossible dans ce navigateur (WebCrypto absent).");
      });
    }
    $("oauth-open").addEventListener("click", function () { startOAuth("signin"); });
    $("accueil-create").addEventListener("click", function () { startOAuth("signup"); });
    $("accueil-signin").addEventListener("click", function () { startOAuth("signin"); });
    /* Continuer sans compte : choix local mémorisé (affichage seul,
       aucun droit), puis projets démo locaux. La carte d'accueil
       reste dans la vue Quantum pour se connecter plus tard. */
    $("accueil-local").addEventListener("click", function () {
      accueilChoice = "local";
      try { window.localStorage.setItem(ACCUEIL_KEY, "local"); } catch (e) { /* idem */ }
      renderConnexion();
      journal("Mode local sans compte choisi : aucun envoi, aucun privilège.");
      showView("projects", false, true);
      showSnackbar("YourCut en local, sans compte. Connexion Quantum possible à tout moment dans la vue Quantum.");
    });

    function tokenRequest(path, fields, keepalive) {
      var body = new URLSearchParams(fields);
      return window.fetch(QUANTUM_OAUTH.issuer + path, {
        method: "POST",
        headers: { "Content-Type": "application/x-www-form-urlencoded" },
        body: body.toString(),
        credentials: "omit",
        cache: "no-store",
        /* keepalive : la révocation au mieux survit à la redirection
           de reconnexion (sinon refresh orphelin côté serveur). */
        keepalive: Boolean(keepalive),
        redirect: "error" /* jamais suivre une redirection avec un token */
      });
    }

    /* Whoami gardien : la session provisoire n'existe pour l'UI
       qu'après une réponse serveur authentifiée. Échec, non-OK,
       payload mal formé ou authenticated !== true = rejet, aucune
       session, tokens révoqués au mieux par l'appelant. Le rôle
       admin ne vient que de cette réponse. */
    function fetchWhoami(session) {
      return window.fetch(QUANTUM_OAUTH.issuer + QUANTUM_OAUTH.whoamiPath, {
        method: "GET",
        headers: { "Authorization": "Bearer " + session.accessToken },
        credentials: "omit",
        cache: "no-store",
        redirect: "error"
      }).then(function (response) {
        if (!response.ok) throw new Error("whoami_http_" + response.status);
        return readBoundedJson(response);
      }).then(function (payload) {
        var whoami = resolveWhoami(payload);
        if (!whoami) throw new Error("whoami_invalide");
        return whoami;
      });
    }

    /* Révocation au mieux (whoami échoué, expiration, reconnexion) :
       fire-and-forget keepalive, aucun état UI créé, jamais un
       refresh token orphelin gardé en silence côté serveur. */
    function revokeTokensBestEffort(session) {
      if (!session) return;
      [[session.refreshToken, "refresh_token"],
       [session.accessToken, "access_token"]]
        .filter(function (paire) { return Boolean(paire[0]); })
        .forEach(function (paire) {
          tokenRequest(QUANTUM_OAUTH.revokePath, {
            token: paire[0], client_id: QUANTUM_OAUTH.clientId,
            token_type_hint: paire[1]
          }, true).catch(function () { /* déjà refusés localement */ });
        });
    }

    /* Retour OAuth : purge d'abord, validation ensuite, échange enfin. */
    function handleCallback() {
      var callback = parseCallback(window.location.search, window.location.hash);
      if (!callback) return;
      /* Purge immédiate : code/state ne restent ni dans l'historique
         visible, ni dans un Referer, ni dans un partage d'URL. */
      window.history.replaceState(null, "", window.location.pathname + "#connexion");
      showView("connexion", false);
      var pending = null;
      try {
        pending = JSON.parse(window.sessionStorage.getItem(PENDING_KEY) || "null");
        window.sessionStorage.removeItem(PENDING_KEY);
      } catch (e) { pending = null; }
      var fresh = isPendingFresh(pending, Date.now());
      var verdict = validateCallback(callback,
        fresh ? pending.state : null, QUANTUM_OAUTH.issuer);
      if (!verdict.ok || !isOAuthConfigured()) {
        journal("Retour de connexion refusé ou expiré : aucune session créée.");
        showSnackbar("Connexion refusée ou expirée. Réessayez depuis cet écran.");
        renderConnexion();
        return;
      }
      var provisional = null;
      tokenRequest(QUANTUM_OAUTH.tokenPath, {
        grant_type: "authorization_code",
        code: verdict.code,
        redirect_uri: redirectUri(),
        client_id: QUANTUM_OAUTH.clientId,
        code_verifier: pending.verifier,
        resource: QUANTUM_OAUTH.resource
      }).then(function (response) {
        if (!response.ok) throw new Error("token_http_" + response.status);
        return readBoundedJson(response);
      }).then(function (data) {
        provisional = validateTokenResponse(data, pending.scopes);
        if (!provisional) throw new Error("token_invalide");
        if (provisional.scopes.indexOf("quantum:yourcut:read") === -1 &&
            provisional.scopes.indexOf("quantum:yourcut:write") === -1)
          throw new Error("yourcut_non_accorde");
        provisional.expiresAt = Date.now() + provisional.expiresIn * 1000;
        /* Pas encore « connecté » : whoami authentifié d'abord. */
        return fetchWhoami(provisional);
      }).then(function (whoami) {
        provisional.role = whoami.role;
        quantumSession = provisional;
        provisional = null;
        armExpiry();
        renderConnexion();
        journal("Connecté à Quantum (" + quantumSession.scopes.length +
          " scope(s), whoami confirmé). Tokens en mémoire seule.");
        showSnackbar("Connecté à Quantum.");
      }).catch(function (err) {
        revokeTokensBestEffort(provisional);
        provisional = null;
        /* Diagnostic sans token : code d'étape seulement. */
        var etape = err && /^[a-z0-9_]{1,40}$/.test(err.message || "")
          ? err.message : "reseau";
        journal("Échec connexion à l'étape : " + etape + ".");
        clearSession(etape === "yourcut_non_accorde"
          ? "Accès YourCut non accordé au consentement : cochez YourCut " +
            "puis réessayez."
          : "Connexion non confirmée par le serveur Quantum (" + etape +
            ") : aucune session créée. Réessayez depuis cet écran.");
      });
    }

    /* Consentement : lecture cochée par défaut (HTML), écriture opt-in ;
       cocher Écrire coche Lire, décocher Lire décoche Écrire. */
    Array.prototype.forEach.call(
      document.querySelectorAll("[data-consent]"), function (box) {
        box.addEventListener("change", function () {
          var key = box.getAttribute("data-consent");
          var service = key.split(":")[0];
          var readBox = document.querySelector('[data-consent="' + service + ':read"]');
          var writeBox = document.querySelector('[data-consent="' + service + ':write"]');
          if (box.checked && key.slice(-6) === ":write" && readBox) readBox.checked = true;
          if (!box.checked && key.slice(-5) === ":read" && writeBox) writeBox.checked = false;
          renderConnexion();
        });
      });
    $("consent-readonly").addEventListener("click", function () {
      Array.prototype.forEach.call(
        document.querySelectorAll("[data-consent]"), function (box) {
          box.checked = box.getAttribute("data-consent").slice(-5) === ":read";
        });
      renderConnexion();
      journal("Accès remis en lecture seule pour les 5 services.");
    });
    $("consent-refuse").addEventListener("click", function () {
      Array.prototype.forEach.call(
        document.querySelectorAll("[data-consent]"), function (box) {
          box.checked = false;
        });
      renderConnexion();
      journal("Aucun accès coché : rien ne sera demandé.");
    });

    /* Révocation : POST /revoke (refresh puis access), effacement
       mémoire immédiat dans tous les cas, confirmation en deux temps.
       Hors-ligne : la session locale est coupée quand même ; la
       révocation serveur non confirmée est dite honnêtement (les
       tokens mémoire-seule ne permettent pas de file persistante). */
    var revokeArmed = false;
    var revokeLabel = $("revoke-device").textContent;
    $("revoke-device").addEventListener("click", function () {
      if (!quantumSession) return;
      if (!revokeArmed) {
        revokeArmed = true;
        this.textContent = "Confirmer la révocation ?";
        window.setTimeout(function () {
          revokeArmed = false;
          $("revoke-device").textContent = revokeLabel;
        }, 4000);
        return;
      }
      revokeArmed = false;
      this.textContent = revokeLabel;
      var session = quantumSession;
      var tokens = [[session.refreshToken, "refresh_token"],
                    [session.accessToken, "access_token"]]
        .filter(function (paire) { return Boolean(paire[0]); });
      /* Effacement local immédiat, avant tout appel serveur : la
         session ne vit plus ici même si /revoke échoue ensuite. */
      clearSession();
      if (!tokens.length) {
        /* Aucun token à révoquer : ne jamais prétendre un succès
           serveur (Promise.all([]) résoudrait à tort). */
        journal("Session effacée ici ; aucun token à révoquer côté Quantum.");
        showSnackbar("Session effacée ici.");
        return;
      }
      var calls = tokens.map(function (paire) {
        return tokenRequest(QUANTUM_OAUTH.revokePath, {
          token: paire[0], client_id: QUANTUM_OAUTH.clientId,
          token_type_hint: paire[1]
        }).then(function (r) { if (!r.ok) throw new Error("revoke"); });
      });
      Promise.all(calls).then(function () {
        journal("Session révoquée côté Quantum et effacée ici.");
        showSnackbar("Session révoquée côté Quantum et effacée ici.");
      }).catch(function () {
        var message = "Session effacée ici ; révocation serveur non " +
          "confirmée (réseau ?). Révoquez aussi depuis votre compte Quantum.";
        journal(message);
        showSnackbar(message);
      });
    });

    /* Appairage appareil (tâche 12d) : boutons Appairer / Pause /
       Révoquer branchés sur createDeviceLink (contrat relais 12c).
       Transport fetch branché (RELAY_CONTRACT.wired=true depuis
       l'activation) : aucun faux succès, état affiché tel quel. Le
       code saisi est effacé du champ dès la tentative (jamais
       journalisé) ; le jeton d'appareil ne vit qu'en mémoire dans
       la fermeture. */
    /* Écriture PWA : store persistant + médias IndexedDB +
       approbations dans l'onglet + rendu MP4 navigateur. */
    var pwaMedia = window.YourCutPwaWrite
      ? window.YourCutPwaWrite.createIndexedDbMedia() : null;
    var pwaStore = window.YourCutPwaWrite
      ? window.YourCutPwaWrite.createStore({
          storage: window.localStorage,
          media: pwaMedia,
          legacyExecute: executeWebRelayAction,
          analyzeFn: window.YourCutPwaWrite.analyzeAssetBrowser,
          renderFn: window.YourCutPwaWrite.renderProjectBrowser,
          onChange: function () { renderPwaWrite(); }
        }) : null;
    var deviceLink = createDeviceLink(
      buildRelayTransport(window.fetch && window.fetch.bind(window)),
      function (action, args) {
        var data = {
          projects: state.projects, templates: state.templates,
          unifiedTemplates: window.YourCutCore
            ? window.YourCutCore.TEMPLATES : []
        };
        if (pwaStore) return pwaStore.execute(action, args, data);
        return executeWebRelayAction(action, args, data);
      });
    function renderPwaWrite() {
      var box = $("pwa-approvals");
      if (!box || !pwaStore) return;
      var pending = pwaStore.listPending();
      box.textContent = "";
      if (!pending.length) {
        box.textContent = "Aucune approbation en attente.";
      }
      pending.forEach(function (item) {
        var row = document.createElement("p");
        row.className = "status-line";
        var label = document.createElement("span");
        label.textContent = "⏳ " + item.summary_fr + " ";
        var yes = document.createElement("button");
        yes.type = "button";
        yes.className = "btn btn-primary";
        yes.textContent = "Approuver";
        yes.addEventListener("click", function () {
          pwaStore.decide(item.id, true);
        });
        var no = document.createElement("button");
        no.type = "button";
        no.className = "btn btn-glass";
        no.textContent = "Refuser";
        no.addEventListener("click", function () {
          pwaStore.decide(item.id, false);
        });
        row.appendChild(label);
        row.appendChild(yes);
        row.appendChild(no);
        box.appendChild(row);
      });
      var deposits = $("pwa-deposits");
      if (deposits) {
        var list = pwaStore.listDeposits();
        deposits.textContent = list.length
          ? list.map(function (d) {
              return d.name + " · " + d.kind + " · " + d.asset_id;
            }).join("\n")
          : "Aucun média déposé : importez clips et musique ci-dessus.";
      }
      var exportsBox = $("pwa-exports");
      if (exportsBox) {
        exportsBox.textContent = "";
        var jobs = pwaStore.listJobs();
        if (!jobs.length) {
          exportsBox.textContent = "Aucun export pour l'instant.";
        }
        jobs.forEach(function (job) {
          var row = document.createElement("p");
          row.className = "status-line";
          row.textContent = job.job_id + " · " + job.status +
            (job.status === "running"
              ? " " + Math.round((job.progress || 0) * 100) + " %" : "") +
            (job.error ? " · " + job.error.code : "") + " ";
          if (job.status === "done") {
            var dl = document.createElement("button");
            dl.type = "button";
            dl.className = "btn btn-primary";
            dl.textContent = "Télécharger le MP4";
            dl.addEventListener("click", function () {
              pwaMedia.get(job.job_id).then(function (blob) {
                if (!blob) return;
                var url = URL.createObjectURL(blob);
                var a = document.createElement("a");
                a.href = url;
                a.download = "yourcut-amv.mp4";
                a.click();
                setTimeout(function () {
                  URL.revokeObjectURL(url);
                }, 4000);
              });
            });
            row.appendChild(dl);
          }
          exportsBox.appendChild(row);
        });
      }
    }
    var pwaImport = $("pwa-import");
    if (pwaImport && pwaStore) {
      pwaImport.addEventListener("change", function () {
        var files = Array.prototype.slice.call(pwaImport.files || []);
        files.reduce(function (chain, file) {
          return chain.then(function () {
            return window.YourCutPwaWrite.depositFile(
              pwaStore, pwaMedia, file);
          });
        }, Promise.resolve()).then(function () {
          renderPwaWrite();
          showSnackbar("Médias déposés : votre IA peut les importer.");
        }).catch(function () {
          showSnackbar("Import refusé : fichier non reconnu.");
        });
        pwaImport.value = "";
      });
    }
    renderPwaWrite();
    /* WakeLock écran quand appairé + visible : retarde la veille
       tant que la page est au premier plan. Honnête : ne survit
       pas à l'écran verrouillé / onglet tué — pour du toujours-en-
       ligne, relais sur machine allumée (yourcut-relay). */
    var wakeLockSentinel = null;
    function refreshWakeLock() {
      var s = deviceLink.status();
      var wanted = s.paired && !s.paused &&
        document.visibilityState === "visible" &&
        navigator.wakeLock && navigator.wakeLock.request;
      if (wanted && !wakeLockSentinel) {
        navigator.wakeLock.request("screen").then(function (sentinel) {
          wakeLockSentinel = sentinel;
          sentinel.addEventListener("release", function () {
            if (wakeLockSentinel === sentinel) wakeLockSentinel = null;
          });
        }).catch(function () { /* refus navigateur : poll continue */ });
      } else if (!wanted && wakeLockSentinel) {
        var old = wakeLockSentinel;
        wakeLockSentinel = null;
        old.release().catch(function () { /* déjà relâché */ });
      }
    }
    document.addEventListener("visibilitychange", function () {
      if (document.visibilityState === "visible") {
        deviceLink.wakePolling();
      }
      refreshWakeLock();
    });
    window.addEventListener("online", function () {
      deviceLink.wakePolling();
    });
    window.addEventListener("focus", function () {
      deviceLink.wakePolling();
    });
    /* onStatus enregistré avant l'appairage (startPolling sans
       appairage échoue honnêtement mais mémorise le callback). */
    deviceLink.startPolling({
      onStatus: function () { renderLink(); refreshWakeLock(); }
    });
    var linkCodeInput = $("link-code");
    var linkBusy = false;
    var linkRevokeArmed = false;
    var linkForgetVisible = false;

    function renderLink(note) {
      var s = deviceLink.status();
      var online = s.paired && !s.paused && s.last_poll_ok_at &&
        (Date.now() - s.last_poll_ok_at < 90000);
      $("link-state").textContent = s.paired
        ? (s.paused ? "⏸ Appairé · en pause locale"
          : online ? "● En ligne · heartbeat actif"
                    : "✓ Appairé · heartbeat en cours…")
        : "○ Non appairé";
      $("link-device-line").textContent = s.paired
        ? "Appareil : " + s.device_name + " · identifiant " +
          s.device_id + " · capacités web : " +
          s.capabilities.join(", ") +
          (s.last_poll_ok_at
            ? " · dernier heartbeat " +
              new Date(s.last_poll_ok_at).toLocaleTimeString("fr-FR")
            : " · heartbeat pas encore confirmé") +
          (s.last_poll_error_code
            ? " · dernière erreur " + s.last_poll_error_code : "") +
          ". Écran verrouillé : le navigateur peut suspendre cette " +
          "page (hors ligne après ~90 s) ; pour du toujours-en-ligne, " +
          "relais YourCut sur une machine allumée. Jeton en mémoire " +
          "seule : recharger la page perd l'appairage local sans " +
          "révoquer côté serveur."
        : "Aucun appareil appairé dans cette page. " +
          (s.transport_wired
            ? "Saisissez le code donné par votre IA pour appairer."
            : "Relais préparé mais pas encore branché côté Quantum " +
              "(dernière étape) : Appairer répondra honnêtement " +
              "sans rien envoyer.");
      $("link-continue").disabled = linkBusy || s.paired ||
        !normalizeLinkCode(linkCodeInput.value);
      $("link-pause").disabled = linkBusy || !s.paired;
      $("link-pause").textContent = s.paused
        ? "Reprendre le relais" : "Mettre le relais en pause";
      $("link-pause").setAttribute("aria-pressed",
        s.paused ? "true" : "false");
      $("link-revoke").disabled = linkBusy || !s.paired;
      if (!linkRevokeArmed) {
        $("link-revoke").textContent = "Révoquer cet appareil";
      }
      $("link-forget").hidden = !(linkForgetVisible && s.paired);
      $("link-forget").disabled = linkBusy;
      if (typeof note === "string") $("link-note").textContent = note;
      renderStateBadge();
      refreshWakeLock();
    }

    if (linkCodeInput) {
      linkCodeInput.addEventListener("input", function () {
        renderLink(linkCodeInput.value &&
            !normalizeLinkCode(linkCodeInput.value)
          ? "Code incomplet : 8 caractères au format XXXX-XXXX."
          : "");
      });
      $("link-continue").addEventListener("click", function () {
        var rawCode = linkCodeInput.value;
        if (!normalizeLinkCode(rawCode) || linkBusy) return;
        /* Hygiène secret : le champ est vidé avant tout traitement,
           le code n'apparaît ni au journal ni au message. */
        linkCodeInput.value = "";
        linkBusy = true;
        renderLink("Appairage en cours…");
        deviceLink.pair(rawCode, $("link-device-name").value)
          .then(function (result) {
            linkBusy = false;
            linkForgetVisible = false;
            var message = result.ok
              ? "Appareil appairé : " + result.device_name +
                " (" + result.device_id + ")."
              : result.message;
            renderLink(message);
            journal(result.ok
              ? "Appareil appairé (" + result.device_id + ")."
              : "Appairage non fait (" + result.code + ") : " +
                "aucun état créé.");
            showSnackbar(message);
          });
      });
      $("link-pause").addEventListener("click", function () {
        var s = deviceLink.status();
        var result = s.paused ? deviceLink.resume() : deviceLink.pause();
        var message = result.ok
          ? (result.status === "paused"
              ? "Relais en pause locale : appairage conservé, " +
                "aucune commande traitée. Ce n'est pas une révocation."
              : "Relais repris : l'appairage redevient actif ici.")
          : result.message;
        renderLink(message);
        if (result.ok) journal(message);
        showSnackbar(message);
      });
      $("link-revoke").addEventListener("click", function () {
        if (linkBusy || !deviceLink.status().paired) return;
        if (!linkRevokeArmed) {
          linkRevokeArmed = true;
          this.textContent = "Confirmer la révocation ?";
          renderLink("Révoquer coupe définitivement cet appareil " +
            "côté Quantum : un nouvel appairage sera nécessaire.");
          window.setTimeout(function () {
            linkRevokeArmed = false;
            renderLink();
          }, 4000);
          return;
        }
        linkRevokeArmed = false;
        linkBusy = true;
        renderLink("Révocation en cours…");
        deviceLink.revoke().then(function (result) {
          linkBusy = false;
          /* Échec honnête : proposer l'oubli local explicite, en
             déclarant la révocation serveur non faite. */
          linkForgetVisible = !result.ok &&
            result.status === "still_paired";
          renderLink(result.message);
          journal(result.message);
          showSnackbar(result.message);
        });
      });
      $("link-forget").addEventListener("click", function () {
        if (linkBusy) return;
        linkBusy = true;
        deviceLink.revoke({ forceLocal: true }).then(function (result) {
          linkBusy = false;
          linkForgetVisible = false;
          renderLink(result.message);
          journal(result.message);
          showSnackbar(result.message);
        });
      });
      renderLink("");
    }

    /* Fond modifiable : verre / nuance / animation, persistés. */
    function applyBgOption(attr, value, storageKey) {
      document.documentElement.setAttribute(attr, value);
      Array.prototype.forEach.call(
        document.querySelectorAll("[data-" + attr.slice(5) + "-option]"),
        function (btn) {
          btn.setAttribute("aria-pressed",
            btn.getAttribute("data-" + attr.slice(5) + "-option") === value
              ? "true" : "false");
        });
      try { window.localStorage.setItem(storageKey, value); } catch (e) { /* idem */ }
    }
    [["data-glass", "yourcut-glass", ["subtle", "balanced", "crystal"], "balanced"],
     ["data-accent", "yourcut-accent", ["royal", "saphir", "ardoise", "ocean"], "royal"],
     ["data-motion", "yourcut-motion", ["on", "off"], "on"]
    ].forEach(function (spec) {
      var attr = spec[0], key = spec[1], allowed = spec[2], fallback = spec[3];
      var saved = null;
      try { saved = window.localStorage.getItem(key); } catch (e) { saved = null; }
      applyBgOption(attr, allowed.indexOf(saved) !== -1 ? saved : fallback, key);
      Array.prototype.forEach.call(
        document.querySelectorAll("[data-" + attr.slice(5) + "-option]"),
        function (btn) {
          btn.addEventListener("click", function () {
            applyBgOption(attr, btn.getAttribute("data-" + attr.slice(5) + "-option"), key);
            journal("Fond modifié : " + attr.slice(5) + " = " +
              btn.getAttribute("data-" + attr.slice(5) + "-option") + ".");
          });
        });
    });

    /* ----- Ajouts communautaires (local, rien exécuté) ----- */
    var communityType = "all";
    function communityLoad(key, fallback) {
      try {
        var raw = window.localStorage.getItem(key);
        return raw ? JSON.parse(raw) : fallback;
      } catch (e) { return fallback; }
    }
    function communitySave(key, value) {
      try { window.localStorage.setItem(key, JSON.stringify(value)); }
      catch (e) { /* stockage indisponible : session seulement */ }
    }
    var communityMine = communityLoad("yourcut-community-mine", []);
    var communityInstalled = communityLoad(
      "yourcut-community-installed", {});
    function communityItems() {
      return COMMUNITY_SEED.concat(communityMine.filter(function (i) {
        return !validateCommunityItem(i);
      }));
    }
    function renderCommunity() {
      var grid = $("community-grid");
      if (!grid) return;
      grid.textContent = "";
      var visible = filterCommunity(communityItems(), communityType);
      visible.forEach(function (item) {
        var card = el("article", "template-card glass");
        card.appendChild(el("h2", "project-title", item.titre));
        card.appendChild(el("p", null, item.description || ""));
        var meta = el("p", "project-meta-line");
        meta.appendChild(el("span", "status-pill", item.type));
        meta.appendChild(el("span", null,
          "par " + item.auteur.nom_affiche + " · v" + item.version +
          " · " + item.licence));
        card.appendChild(meta);
        var inst = communityInstalled[item.id];
        var btn = el("button", "btn " + (inst && inst.actif
          ? "btn-primary" : "btn-glass"),
          !inst ? "Installer" : inst.actif ? "Actif — désactiver"
            : "Installé — activer");
        btn.type = "button";
        btn.addEventListener("click", function () {
          if (!communityInstalled[item.id])
            communityInstalled[item.id] = { actif: false };
          else
            communityInstalled[item.id].actif =
              !communityInstalled[item.id].actif;
          communitySave("yourcut-community-installed",
                        communityInstalled);
          renderCommunity();
        });
        card.appendChild(btn);
        grid.appendChild(card);
      });
      $("community-empty").hidden = visible.length !== 0;
      var actifs = Object.keys(communityInstalled).filter(
        function (k) { return communityInstalled[k].actif; }).length;
      $("community-status").textContent = visible.length +
        " ajout(s) affiché(s), " + actifs + " actif(s) sur cet " +
        "appareil. Publication publique : via le compte Quantum, " +
        "dès le MCP unique branché (dernière étape).";
    }
    Array.prototype.forEach.call(
      document.querySelectorAll("[data-community-type]"),
      function (chip) {
        chip.addEventListener("click", function () {
          communityType = chip.getAttribute("data-community-type");
          Array.prototype.forEach.call(
            document.querySelectorAll("[data-community-type]"),
            function (c) {
              var active = c === chip;
              c.classList.toggle("is-active", active);
              c.setAttribute("aria-pressed", active ? "true" : "false");
            });
          renderCommunity();
        });
      });
    var communityCreate = $("community-create");
    if (communityCreate) communityCreate.addEventListener("click",
      function () {
        var titre = $("community-new-title").value.trim();
        var item = {
          schema: "yourcut.community/1",
          id: titre.toLowerCase().normalize("NFD")
            .replace(/[\u0300-\u036f]/g, "")
            .replace(/[^a-z0-9]+/g, "-").replace(/^-|-$/g, "")
            .slice(0, 64) || "ajout",
          type: $("community-new-type").value,
          titre: titre,
          description: $("community-new-desc").value.trim(),
          version: "1.0.0", licence: "yourcut-community",
          auteur: { nom_affiche: "Vous (cet appareil)",
                    compte_id: "local" },
          payload: { parametres: {} }
        };
        var erreur = validateCommunityItem(item);
        if (!erreur && communityItems().some(function (i) {
          return i.id === item.id;
        })) erreur = "Un ajout avec cet identifiant existe déjà.";
        if (erreur) {
          $("community-create-status").textContent = erreur;
          return;
        }
        communityMine.push(item);
        communitySave("yourcut-community-mine", communityMine);
        $("community-create-status").textContent =
          "« " + titre + " » publié sur cet appareil. Publication " +
          "publique directe : dès la connexion au compte Quantum.";
        renderCommunity();
      });
    renderCommunity();

    /* ----- Ressources : catalogue, import direct, preuves -----
       Catalogue local resources-catalogue.json. Import direct gratuit
       sans clé : Openverse / Wikimedia Commons (fetch explicite au
       clic, garde-fous licence, preuve par asset en localStorage).
       Manuel sinon ; Pixabay en pause, aucun bouton de connexion. */
    var resourceSources = [];
    var resourceKind = "all";
    var PROOFS_KEY = "yourcut-asset-proofs";
    var assetProofs = [];
    try {
      var storedProofs = JSON.parse(window.localStorage.getItem(PROOFS_KEY) || "[]");
      if (Array.isArray(storedProofs)) assetProofs = storedProofs.filter(function (p) {
        return p && p.schema === "yourcut.asset-proof/1";
      });
    } catch (e) { assetProofs = []; }

    function saveProofs() {
      try { window.localStorage.setItem(PROOFS_KEY, JSON.stringify(assetProofs)); }
      catch (e) { /* stockage indisponible : preuves en mémoire seule */ }
    }
    function addProof(proof) {
      assetProofs.push(proof);
      saveProofs();
      renderProofs();
      renderSfxProofs();
    }
    var KIND_LABELS = { clip: "Clips", musique: "Musique", sfx: "SFX", image: "Images" };

    function resourceCard(source) {
      var card = el("article", "template-card glass resource-card" +
        (source.acces === "pause" ? " is-paused" : ""));
      var head = el("p", "resource-head");
      head.appendChild(el("span", "status-pill resource-status-" + source.acces,
        source.statut_fr));
      card.appendChild(head);
      card.appendChild(el("h2", "template-title", source.name));
      var kinds = el("p", "resource-kinds");
      source.kinds.forEach(function (k) {
        kinds.appendChild(el("span", "status-pill", KIND_LABELS[k] || k));
      });
      card.appendChild(kinds);
      function line(label, value) {
        if (!value) return;
        var p = el("p", "template-desc");
        p.appendChild(el("strong", null, label + " : "));
        p.appendChild(document.createTextNode(value));
        card.appendChild(p);
      }
      line("Licence", source.licence_fr);
      line("Attribution", source.attribution_fr);
      line("Limites", source.limites_fr);
      line("Plateformes", source.plateformes_fr);
      var actions = el("div", "resources-actions");
      if (source.acces === "pause") {
        var paused = el("button", "btn btn-glass", "En pause — non connectable");
        paused.type = "button";
        paused.disabled = true;
        paused.setAttribute("aria-label",
          source.name + " en pause, non connectable");
        actions.appendChild(paused);
      } else {
        if (source.import_direct) {
          var direct = el("button", "btn btn-primary", "Rechercher ici");
          direct.type = "button";
          direct.addEventListener("click", function () {
            var select = $("resources-source");
            select.value = source.id === "openverse"
              ? "openverse-audio" : "wikimedia-clip";
            $("resources-query").focus();
            $("resources-import-title").scrollIntoView({ behavior: "smooth" });
          });
          actions.appendChild(direct);
        }
        var open = el("a", "btn btn-glass",
          source.acces === "direct" ? "Ouvrir le site" : "Ouvrir et télécharger manuellement");
        open.href = source.url;
        open.target = "_blank";
        open.rel = "noopener noreferrer";
        actions.appendChild(open);
      }
      card.appendChild(actions);
      return card;
    }

    function renderResourceSources() {
      var grid = $("resources-grid");
      if (!grid) return;
      grid.textContent = "";
      var visible = filterResourceSources(resourceSources, resourceKind);
      visible.forEach(function (s) { grid.appendChild(resourceCard(s)); });
      $("resources-empty").hidden = visible.length !== 0;
      $("resources-status").textContent = visible.length +
        " source(s) affichée(s) sur " + resourceSources.length +
        " — catalogue local, licence et statut relus le 2026-12-22. " +
        "Aucune plateforme ne garantit zéro réclamation : gardez la preuve par asset.";
      /* Formulaire manuel : toutes les sources sauf celles en pause. */
      var manual = $("manual-source");
      var previous = manual.value;
      manual.textContent = "";
      resourceSources.filter(function (s) { return s.acces !== "pause"; })
        .forEach(function (s) {
          var opt = el("option", null, s.name);
          opt.value = s.id;
          manual.appendChild(opt);
        });
      if (previous) manual.value = previous;
    }

    Array.prototype.forEach.call(
      document.querySelectorAll("[data-resource-kind]"),
      function (chip) {
        chip.addEventListener("click", function () {
          resourceKind = chip.getAttribute("data-resource-kind");
          Array.prototype.forEach.call(
            document.querySelectorAll("[data-resource-kind]"),
            function (c) {
              var active = c === chip;
              c.classList.toggle("is-active", active);
              c.setAttribute("aria-pressed", active ? "true" : "false");
            });
          renderResourceSources();
        });
      });

    function loadResourceSources() {
      return window.fetch("resources-catalogue.json", { cache: "no-cache" })
        .then(function (r) {
          if (!r.ok) throw new Error("HTTP " + r.status);
          return r.json();
        })
        .then(function (data) {
          resourceSources = (Array.isArray(data.sources) ? data.sources : [])
            .filter(isValidResourceSource);
          renderResourceSources();
        })
        .catch(function () {
          $("resources-status").textContent =
            "Catalogue des sources illisible (resources-catalogue.json).";
        });
    }

    /* ----- Import direct Openverse / Wikimedia ----- */
    function sha256Hex(buffer) {
      if (!window.crypto || !window.crypto.subtle) return Promise.resolve(null);
      return window.crypto.subtle.digest("SHA-256", buffer).then(function (hash) {
        return Array.prototype.map.call(new Uint8Array(hash), function (b) {
          return b.toString(16).padStart(2, "0");
        }).join("");
      }).catch(function () { return null; });
    }
    function downloadBlob(blob, filename) {
      var url = URL.createObjectURL(blob);
      var a = el("a");
      a.href = url;
      a.download = filename;
      document.body.appendChild(a);
      a.click();
      a.remove();
      window.setTimeout(function () { URL.revokeObjectURL(url); }, 4000);
    }
    function assetFilename(asset) {
      var base = (asset.title || "asset").toLowerCase()
        .normalize("NFD").replace(/[̀-ͯ]/g, "")
        .replace(/[^a-z0-9]+/g, "-").replace(/^-|-$/g, "").slice(0, 60) || "asset";
      var ext = (String(asset.file_url || "").split("?")[0]
        .match(/\.([a-z0-9]{2,5})$/i) || [])[1];
      return base + (ext ? "." + ext.toLowerCase() : "");
    }
    function importAsset(asset, mode, statusNode, button) {
      button.disabled = true;
      statusNode.textContent = "Téléchargement et calcul du hash…";
      window.fetch(asset.file_url, { credentials: "omit" })
        .then(function (r) {
          if (!r.ok) throw new Error("HTTP " + r.status);
          return r.blob();
        })
        .then(function (blob) {
          return blob.arrayBuffer().then(function (buffer) {
            return sha256Hex(buffer).then(function (hash) {
              downloadBlob(blob, assetFilename(asset));
              addProof(buildProofRecord(asset,
                { mode: mode, import_mode: "direct", sha256: hash }));
              statusNode.textContent = "Importé : fichier téléchargé, preuve " +
                "enregistrée" + (hash ? " avec hash SHA-256." : " (hash indisponible).");
              showSnackbar("Asset importé, preuve de licence enregistrée.");
            });
          });
        })
        .catch(function () {
          /* CORS ou réseau : preuve sans hash + ouverture du fichier,
             jamais un faux succès d'import. */
          addProof(buildProofRecord(asset,
            { mode: mode, import_mode: "direct-sans-hash", sha256: null }));
          statusNode.textContent = "Téléchargement direct bloqué par le site " +
            "source : preuve enregistrée sans hash, fichier ouvert dans un " +
            "nouvel onglet pour l'enregistrer à la main.";
          window.open(asset.file_url, "_blank", "noopener");
        })
        .then(function () { button.disabled = false; });
    }

    function resultCard(asset, mode, guard) {
      var verdict = guard ? guard(asset, mode)
        : licenceGuard(asset.licence, mode);
      var card = el("article", "glass resource-result");
      card.appendChild(el("h3", "resource-result-title", asset.title));
      var meta = el("p", "resource-kinds");
      meta.appendChild(el("span", "status-pill", asset.source_name));
      meta.appendChild(el("span", "status-pill", asset.licence || "Licence ?"));
      meta.appendChild(el("span", "status-pill " +
        (verdict.ok ? "resource-ok" : "resource-refused"),
        verdict.ok ? "✓ " + verdict.raison_fr : "✕ " + verdict.raison_fr));
      card.appendChild(meta);
      if (asset.author)
        card.appendChild(el("p", "template-desc", "Auteur : " + asset.author));
      if (asset.kind === "image") {
        var img = el("img", "resource-preview");
        img.src = asset.file_url;
        img.alt = asset.title;
        img.loading = "lazy";
        card.appendChild(img);
      } else if (asset.kind === "clip") {
        var video = el("video", "resource-preview");
        video.src = asset.file_url;
        video.controls = true;
        video.preload = "metadata";
        card.appendChild(video);
      } else {
        var audio = el("audio", "resource-audio");
        audio.src = asset.file_url;
        audio.controls = true;
        audio.preload = "none";
        card.appendChild(audio);
      }
      var status = el("p", "status-line", "");
      status.setAttribute("role", "status");
      var actions = el("div", "resources-actions");
      var importBtn = el("button", "btn btn-primary", "Importer + preuve");
      importBtn.type = "button";
      importBtn.disabled = !verdict.ok;
      importBtn.addEventListener("click", function () {
        importAsset(asset, mode, status, importBtn);
      });
      actions.appendChild(importBtn);
      if (asset.page_url) {
        var page = el("a", "btn btn-glass", "Page source");
        page.href = asset.page_url;
        page.target = "_blank";
        page.rel = "noopener noreferrer";
        actions.appendChild(page);
      }
      card.appendChild(actions);
      card.appendChild(status);
      return card;
    }

    function searchResources() {
      var choice = $("resources-source").value;
      var mode = $("resources-licence").value;
      var query = $("resources-query").value.trim();
      var status = $("resources-search-status");
      var results = $("resources-results");
      if (!query) {
        status.textContent = "Tapez un mot-clé de recherche.";
        $("resources-query").focus();
        return;
      }
      var kind = choice.split("-")[1];
      var isOpenverse = choice.indexOf("openverse") === 0;
      var url = isOpenverse
        ? buildOpenverseUrl(kind, query, mode)
        : buildWikimediaUrl(kind, query);
      status.textContent = "Recherche en cours sur " +
        (isOpenverse ? "Openverse" : "Wikimedia Commons") + " (sans clé)…";
      results.textContent = "";
      $("resources-search").disabled = true;
      window.fetch(url, { credentials: "omit" })
        .then(function (r) {
          if (!r.ok) throw new Error("HTTP " + r.status);
          return r.json();
        })
        .then(function (data) {
          var assets = isOpenverse
            ? (data.results || []).map(function (item) {
                return normalizeOpenverseItem(item, kind);
              })
            : ((data.query && data.query.pages) || []).map(function (page) {
                return normalizeWikimediaPage(page, kind);
              });
          assets = assets.filter(Boolean);
          var refused = assets.filter(function (a) {
            return !licenceGuard(a.licence, mode).ok;
          }).length;
          assets.forEach(function (a) { results.appendChild(resultCard(a, mode)); });
          status.textContent = assets.length + " résultat(s), dont " + refused +
            " refusé(s) par le garde-fou licence (affichés, non importables). " +
            "Vérifiez la page source avant publication.";
          if (!assets.length)
            status.textContent = "Aucun résultat pour cette recherche et ce filtre licence.";
        })
        .catch(function (error) {
          status.textContent = "Recherche impossible (" + error.message +
            "). Vérifiez la connexion, ou utilisez le site en manuel ci-dessous.";
        })
        .then(function () { $("resources-search").disabled = false; });
    }
    if ($("resources-search")) {
      $("resources-search").addEventListener("click", searchResources);
      $("resources-query").addEventListener("keydown", function (event) {
        if (event.key === "Enter") searchResources();
      });
    }

    /* ----- Preuve manuelle + registre ----- */
    if ($("manual-add")) $("manual-add").addEventListener("click", function () {
      var sourceId = $("manual-source").value;
      var source = resourceSources.filter(function (s) {
        return s.id === sourceId;
      })[0] || {};
      var input = {
        source_id: sourceId,
        title: $("manual-title").value.trim(),
        page_url: $("manual-url").value.trim(),
        author: $("manual-author").value.trim(),
        licence: $("manual-licence").value.trim(),
        credit: $("manual-credit").value.trim()
      };
      var error = validateManualProof(input, resourceSources);
      if (error) {
        $("manual-status").textContent = error;
        return;
      }
      addProof(buildProofRecord({
        source_id: sourceId, source_name: source.name || sourceId,
        kind: (source.kinds || [])[0] || "", title: input.title,
        author: input.author, licence: input.licence, licence_url: "",
        page_url: input.page_url, file_url: "", credit: input.credit
      }, { mode: "manuel", import_mode: "manuel" }));
      $("manual-status").textContent =
        "Preuve enregistrée pour « " + input.title + " ».";
      showSnackbar("Preuve manuelle enregistrée.");
    });

    function renderProofs() {
      var list = $("resources-proofs");
      if (!list) return;
      list.textContent = "";
      assetProofs.forEach(function (proof, index) {
        var item = el("li", "resource-proof");
        item.appendChild(el("strong", null, proof.title || "Asset"));
        item.appendChild(document.createTextNode(
          " — " + proof.source_name + " · " + proof.licence +
          (proof.author ? " · " + proof.author : "") +
          " · " + String(proof.date_import || "").slice(0, 10) +
          (proof.sha256 ? " · SHA-256 " + proof.sha256.slice(0, 12) + "…" : " · sans hash")));
        if (proof.credit)
          item.appendChild(el("span", "resource-proof-credit",
            "Crédit : " + proof.credit));
        var remove = el("button", "btn btn-glass resource-proof-remove", "Retirer");
        remove.type = "button";
        remove.setAttribute("aria-label",
          "Retirer la preuve de « " + (proof.title || "asset") + " »");
        remove.addEventListener("click", function () {
          assetProofs.splice(index, 1);
          saveProofs();
          renderProofs();
        });
        item.appendChild(remove);
        list.appendChild(item);
      });
      $("resources-proofs-status").textContent = assetProofs.length
        ? assetProofs.length + " preuve(s) conservée(s) sur cet appareil."
        : "Aucune preuve pour l'instant : importez un asset ou enregistrez " +
          "une preuve manuelle.";
    }
    if ($("proofs-export")) $("proofs-export").addEventListener("click", function () {
      downloadBlob(new Blob([JSON.stringify({
        schema: "yourcut.asset-proofs/1",
        exported_at: new Date().toISOString(),
        proofs: assetProofs
      }, null, 2)], { type: "application/json" }),
        "yourcut-preuves-licences.json");
    });
    if ($("proofs-credits")) $("proofs-credits").addEventListener("click", function () {
      var text = creditsBlock(assetProofs);
      if (navigator.clipboard && navigator.clipboard.writeText) {
        navigator.clipboard.writeText(text).then(function () {
          showSnackbar("Bloc crédits copié.");
        }).catch(function () { showSnackbar(text); });
      } else showSnackbar(text);
    });
    if ($("proofs-clear")) $("proofs-clear").addEventListener("click", function () {
      assetProofs = [];
      saveProofs();
      renderProofs();
      showSnackbar("Preuves effacées de cet appareil.");
    });
    renderProofs();
    loadResourceSources();

    /* ----- Effets sonores : catalogue audité, recherche, preuves.
       Seule Freesound CC0 via Openverse a un bouton actif ; import
       et preuve : registre commun Ressources (hash SHA-256). */
    var sfxSources = [];
    var SFX_AUDIT_LABELS = {
      auditee_connectable: "Auditée — connectable",
      selection_cc0_a_embarquer_non_connectable:
        "Sélection CC0 — à embarquer avec preuve",
      pack_optionnel_non_connectable: "Pack optionnel — catalogue",
      moteur_externe_optionnel_non_connectable:
        "Moteur externe optionnel",
      moteur_separe_gpl_non_connectable: "GPL — moteur séparé",
      byok_non_connectable: "BYOK — pas le cœur",
      refuse_non_connectable: "Refusé à l'audit",
      decouverte_seulement_non_connectable: "Découverte seulement",
      a_auditer_non_connectable: "À auditer — non connectable",
      pause_non_connectable: "En pause — non connectable"
    };

    function sfxCard(source) {
      var card = el("article", "template-card glass resource-card" +
        (source.connectable ? "" : " is-paused"));
      var head = el("p", "resource-head");
      head.appendChild(el("span", "status-pill " +
        (source.connectable ? "resource-status-direct"
          : "resource-status-pause"),
        SFX_AUDIT_LABELS[source.audit] || source.audit));
      card.appendChild(head);
      card.appendChild(el("h2", "template-title", source.nom));
      function line(label, value) {
        if (!value) return;
        var p = el("p", "template-desc");
        p.appendChild(el("strong", null, label + " : "));
        p.appendChild(document.createTextNode(value));
        card.appendChild(p);
      }
      line("Licence", source.licence_fr);
      line("Attribution", source.attribution_fr);
      line("Limites", source.limites_fr);
      line("Plateformes", source.plateformes_fr);
      line("Note", source.note_fr);
      var actions = el("div", "resources-actions");
      if (source.connectable) {
        var direct = el("button", "btn btn-primary", "Rechercher ici");
        direct.type = "button";
        direct.addEventListener("click", function () {
          $("sfx-query").focus();
          $("sfx-search-title").scrollIntoView({ behavior: "smooth" });
        });
        actions.appendChild(direct);
      } else {
        var blocked = el("button", "btn btn-glass",
          SFX_AUDIT_LABELS[source.audit] || "Non connectable");
        blocked.type = "button";
        blocked.disabled = true;
        blocked.setAttribute("aria-label", source.nom + " : " +
          (SFX_AUDIT_LABELS[source.audit] || "non connectable"));
        actions.appendChild(blocked);
      }
      card.appendChild(actions);
      return card;
    }

    function renderSfxSources() {
      var grid = $("sfx-grid");
      if (!grid) return;
      grid.textContent = "";
      sfxSources.forEach(function (s) { grid.appendChild(sfxCard(s)); });
      var connectables = sfxSources.filter(function (s) {
        return s.connectable;
      }).length;
      $("sfx-status").textContent = sfxSources.length +
        " source(s) SFX au catalogue, dont " + connectables +
        " auditée(s) connectable(s) en direct — sélection CC0 à " +
        "embarquer, packs optionnels, moteurs externes/séparés, " +
        "BYOK, refusées, à auditer et en pause sont non " +
        "connectables ici. Aucune plateforme ne garantit zéro " +
        "réclamation : gardez la preuve par asset.";
    }

    function loadSfxSources() {
      return window.fetch("sfx-catalogue.json", { cache: "no-cache" })
        .then(function (r) {
          if (!r.ok) throw new Error("HTTP " + r.status);
          return r.json();
        })
        .then(function (data) {
          sfxSources = (Array.isArray(data.sources) ? data.sources : [])
            .filter(isValidSfxSource);
          renderSfxSources();
        })
        .catch(function () {
          $("sfx-status").textContent =
            "Catalogue des sources SFX illisible (sfx-catalogue.json).";
        });
    }

    function renderSfxProofs() {
      var list = $("sfx-proofs");
      if (!list) return;
      var mine = assetProofs.filter(function (p) { return p.kind === "sfx"; });
      list.textContent = "";
      mine.forEach(function (proof) {
        var item = el("li", "resource-proof");
        item.appendChild(el("strong", null, proof.title || "Effet sonore"));
        item.appendChild(document.createTextNode(
          " — " + proof.source_name + " · " + proof.licence +
          (proof.author ? " · " + proof.author : "") +
          " · " + String(proof.date_import || "").slice(0, 10) +
          (proof.sha256 ? " · SHA-256 " + proof.sha256.slice(0, 12) + "…"
            : " · sans hash")));
        if (proof.credit)
          item.appendChild(el("span", "resource-proof-credit",
            "Crédit : " + proof.credit));
        list.appendChild(item);
      });
      $("sfx-proofs-status").textContent = mine.length
        ? mine.length + " preuve(s) d'effet(s) sonore(s) sur cet appareil."
        : "Aucun effet sonore importé pour l'instant.";
    }

    function searchSfx() {
      var mode = $("sfx-licence").value;
      var query = $("sfx-query").value.trim();
      var status = $("sfx-search-status");
      var results = $("sfx-results");
      if (!query) {
        status.textContent = "Tapez un mot-clé de recherche.";
        $("sfx-query").focus();
        return;
      }
      status.textContent = "Recherche en cours sur Openverse " +
        "(Freesound, sans clé)…";
      results.textContent = "";
      $("sfx-search").disabled = true;
      window.fetch(buildSfxUrl(query, mode), { credentials: "omit" })
        .then(function (r) {
          if (!r.ok) throw new Error("HTTP " + r.status);
          return r.json();
        })
        .then(function (data) {
          var assets = (data.results || []).map(function (item) {
            return normalizeOpenverseItem(item, "sfx");
          }).filter(Boolean);
          var refused = assets.filter(function (a) {
            return !sfxGuard(a, mode).ok;
          }).length;
          assets.forEach(function (a) {
            results.appendChild(resultCard(a, mode, sfxGuard));
          });
          status.textContent = assets.length + " résultat(s), dont " +
            refused + " refusé(s) par le garde-fou (affichés, non " +
            "importables). Vérifiez la page source avant publication.";
          if (!assets.length)
            status.textContent = "Aucun résultat Freesound pour cette " +
              "recherche et ce filtre licence.";
        })
        .catch(function (error) {
          status.textContent = "Recherche impossible (" + error.message +
            "). Vérifiez la connexion ; aucune autre source SFX " +
            "n'est connectable en direct dans cette section.";
        })
        .then(function () { $("sfx-search").disabled = false; });
    }
    if ($("sfx-search")) {
      $("sfx-search").addEventListener("click", searchSfx);
      $("sfx-query").addEventListener("keydown", function (event) {
        if (event.key === "Enter") searchSfx();
      });
      Array.prototype.forEach.call(
        document.querySelectorAll("[data-sfx-preset]"),
        function (chip) {
          chip.addEventListener("click", function () {
            $("sfx-query").value = chip.getAttribute("data-sfx-preset");
            searchSfx();
          });
        });
    }
    renderSfxProofs();
    loadSfxSources();

    renderConnexion();
    handleCallback();

    /* Lien profond #connexion (et autres vues) pour captures/partage.
       Sans lien profond : premier lancement (aucun choix d'accueil
       mémorisé) = écran d'accueil dans la vue #connexion ; choix
       local déjà fait = projets, comme avant. Un retour OAuth a déjà
       forcé #connexion dans handleCallback ci-dessus. */
    var hashView = window.location.hash.replace("#", "");
    if (VIEW_NAMES.indexOf(hashView) !== -1) {
      showView(hashView, false);
    } else if (isFirstLaunch(accueilChoice)) {
      showView("connexion", false);
    }

    loadDemo();
    loadTemplates();
  })();
}
