/* YourCut PWA — cache statique hors-ligne. Seuls les fichiers de ce
   dossier sont mis en cache : l'OAuth Quantum (autre origine, POST
   /token et /revoke) n'est jamais intercepté ni mis en cache, et le
   retour ?code=… est purgé de l'URL par app.js dès sa lecture. Incrémenter CACHE_NAME à chaque
   modification d'un fichier mis en cache.

   Stratégies :
   - installation : pré-cache individuel (cache HTTP contourné) ; seuls les
     fichiers critiques font échouer l'installation, un fichier optionnel
     absent (icône, manifest…) ne doit pas tuer le hors-ligne ;
   - activation : purge des seuls anciens caches YourCut (jamais ceux des
     autres applications partageant l'origine) ;
   - navigation : réseau d'abord, repli sur l'index en cache si le réseau
     échoue ou répond en erreur ;
   - fichiers statiques connus : cache d'abord + revalidation en arrière-plan
     (stale-while-revalidate), sauf demande explicite de fraîcheur
     (cache: "no-cache"/"reload") servie réseau d'abord ;
   - tout le reste (autre origine, hors périmètre, non-GET, Range,
     no-store, chemin inconnu type API) : non intercepté, jamais mis en cache.
*/
"use strict";

var CACHE_PREFIX = "yourcut-web-";
var CACHE_NAME = "yourcut-web-v22";
var STATIC_FILES = [
  "index.html",
  "styles.css",
  "core.js",
  "pwa-write.js",
  "app.js",
  "editor.js",
  "demo-projects.json",
  "templates-catalogue.json",
  "resources-catalogue.json",
  "sfx-catalogue.json",
  "manifest.webmanifest",
  "icons/icon.svg",
  "icons/icon-maskable.svg",
  "icons/icon-192.png",
  "icons/icon-512.png",
  "icons/icon-maskable-192.png",
  "icons/icon-maskable-512.png",
  "icons/apple-touch-icon.png"
];
/* Sans ces fichiers la page hors-ligne est inutilisable : leur échec doit
   faire échouer l'installation (l'ancien SW reste actif). Le reste est
   best-effort. */
var CORE_FILES = ["index.html", "styles.css", "core.js", "pwa-write.js", "app.js", "editor.js"];
var STATIC_EXTENSIONS = /\.(?:html|css|js|mjs|json|webmanifest|svg|png|jpg|jpeg|gif|webp|avif|ico|woff2?|ttf)$/i;

function scopeUrl() {
  return (self.registration && self.registration.scope) || self.location.href;
}

function absoluteUrl(path) {
  return new URL(path, scopeUrl()).href;
}

/* Clé de cache normalisée : la query string ne crée pas d'entrées doublons
   (app.js?v=2 et app.js partagent la même entrée revalidée). */
function cacheKey(url) {
  var clean = new URL(url.href);
  clean.search = "";
  clean.hash = "";
  return clean.href;
}

function isCacheable(response) {
  /* 200 uniquement : jamais de 206 (Range), d'erreur ni de réponse opaque. */
  return !!response && response.status === 200 &&
    (!response.type || response.type === "basic" || response.type === "default");
}

function putInCache(key, response) {
  return caches.open(CACHE_NAME)
    .then(function (cache) { return cache.put(key, response); })
    .catch(function () { /* quota plein : la réponse reste servie */ });
}

function offlineResponse() {
  return new Response("Hors-ligne : ressource non disponible en cache.", {
    status: 503,
    headers: { "Content-Type": "text/plain; charset=utf-8" }
  });
}

self.addEventListener("install", function (event) {
  event.waitUntil(
    caches.open(CACHE_NAME).then(function (cache) {
      return Promise.all(STATIC_FILES.map(function (file) {
        /* "reload" : ne pas pré-cacher une copie périmée du cache HTTP. */
        var request = new Request(absoluteUrl(file), { cache: "reload" });
        return cache.add(request).catch(function (error) {
          if (CORE_FILES.indexOf(file) !== -1) throw error;
          /* Optionnel absent : on installe quand même le hors-ligne. */
        });
      }));
    }).then(function () { return self.skipWaiting(); })
  );
});

self.addEventListener("activate", function (event) {
  event.waitUntil(
    caches.keys()
      .then(function (names) {
        return Promise.all(names.map(function (name) {
          var obsolete = name.indexOf(CACHE_PREFIX) === 0 && name !== CACHE_NAME;
          return obsolete ? caches.delete(name) : null;
        }));
      })
      .then(function () { return self.clients.claim(); })
  );
});

function handleNavigation(event, url) {
  var request = event.request;
  /* Seule la page d'accueil rafraîchit l'index en cache : naviguer vers un
     autre fichier (icône…) ne doit pas écraser le repli hors-ligne. */
  var isHome = url.pathname === new URL(scopeUrl()).pathname ||
    url.href === absoluteUrl("index.html");
  event.respondWith(
    fetch(request).then(function (response) {
      if (isCacheable(response)) {
        if (isHome) event.waitUntil(putInCache(absoluteUrl("index.html"), response.clone()));
        return response;
      }
      /* 404/500 du serveur : l'index en cache vaut mieux qu'une page d'erreur. */
      return caches.match(absoluteUrl("index.html")).then(function (cached) {
        return cached || response;
      });
    }).catch(function () {
      return caches.match(absoluteUrl("index.html")).then(function (cached) {
        return cached || offlineResponse();
      });
    })
  );
}

function handleStatic(event, url) {
  var request = event.request;
  var key = cacheKey(url);
  /* core.js/app.js/editor.js/styles.css : réseau d'abord, sinon un déploiement sert
     l'ancien JS avec le nouvel index (session OAuth perdue). */
  var isCode = /\/(?:core\.js|pwa-write\.js|app\.js|editor\.js|styles\.css)$/.test(url.pathname);
  var wantsFresh = isCode || request.cache === "no-cache" || request.cache === "reload";

  if (wantsFresh) {
    /* Fraîcheur demandée (ex. fetch demo-projects.json en no-cache) :
       réseau d'abord, cache seulement en repli hors-ligne. */
    event.respondWith(
      fetch(request).then(function (response) {
        if (isCacheable(response)) {
          event.waitUntil(putInCache(key, response.clone()));
        }
        return response;
      }).catch(function () {
        return caches.match(key).then(function (cached) {
          return cached || offlineResponse();
        });
      })
    );
    return;
  }

  event.respondWith(
    caches.match(key).then(function (cached) {
      var network = fetch(request).then(function (response) {
        if (isCacheable(response)) return putInCache(key, response.clone()).then(function () { return response; });
        return response;
      });
      if (cached) {
        /* Revalidation en arrière-plan, sans bloquer l'affichage. */
        event.waitUntil(network.catch(function () { /* hors-ligne : cache conservé */ }));
        return cached;
      }
      return network.catch(function () { return offlineResponse(); });
    })
  );
}

self.addEventListener("fetch", function (event) {
  var request = event.request;
  if (request.method !== "GET") return;
  if (request.cache === "no-store") return; /* jamais lu ni écrit en cache */
  if (request.headers && request.headers.get("range")) return; /* médias : réseau direct */
  var url = new URL(request.url);
  if (url.origin !== self.location.origin) return; // jamais de tiers
  if (url.pathname.indexOf(new URL(scopeUrl()).pathname) !== 0) return; // hors périmètre

  if (request.mode === "navigate") {
    handleNavigation(event, url);
    return;
  }
  if (STATIC_EXTENSIONS.test(url.pathname)) {
    handleStatic(event, url);
  }
  /* Chemin inconnu (API, données dynamiques…) : non intercepté. */
});
