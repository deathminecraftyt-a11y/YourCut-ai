/* YourCut PWA — cache statique hors-ligne. Aucun backend, aucun appel réseau
   autre que les fichiers de ce dossier. Incrémenter CACHE_NAME à chaque
   modification d'un fichier mis en cache. */
"use strict";

var CACHE_NAME = "yourcut-web-v1";
var STATIC_FILES = [
  ".",
  "index.html",
  "styles.css",
  "app.js",
  "demo-projects.json",
  "manifest.webmanifest",
  "icons/icon.svg",
  "icons/icon-maskable.svg"
];

self.addEventListener("install", function (event) {
  event.waitUntil(
    caches.open(CACHE_NAME)
      .then(function (cache) { return cache.addAll(STATIC_FILES); })
      .then(function () { return self.skipWaiting(); })
  );
});

self.addEventListener("activate", function (event) {
  event.waitUntil(
    caches.keys()
      .then(function (names) {
        return Promise.all(names.map(function (name) {
          return name === CACHE_NAME ? null : caches.delete(name);
        }));
      })
      .then(function () { return self.clients.claim(); })
  );
});

self.addEventListener("fetch", function (event) {
  var request = event.request;
  if (request.method !== "GET") return;
  var url = new URL(request.url);
  if (url.origin !== self.location.origin) return; // jamais de tiers

  /* Navigation : réseau d'abord, repli sur l'index en cache (hors-ligne). */
  if (request.mode === "navigate") {
    event.respondWith(
      fetch(request).catch(function () {
        return caches.match("index.html");
      })
    );
    return;
  }

  /* Fichiers statiques : cache d'abord, puis réseau (et mise en cache). */
  event.respondWith(
    caches.match(request).then(function (cached) {
      if (cached) return cached;
      return fetch(request).then(function (response) {
        if (response && response.ok) {
          var copy = response.clone();
          caches.open(CACHE_NAME).then(function (cache) {
            cache.put(request, copy);
          });
        }
        return response;
      });
    })
  );
});
