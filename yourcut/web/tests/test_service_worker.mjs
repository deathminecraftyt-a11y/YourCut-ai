/* Tests comportementaux de service-worker.js (Node >= 18, aucun paquet).
   Le SW est exécuté dans une VM avec des mocks Cache Storage / fetch :
   on vérifie le cache et le hors-ligne, pas seulement le texte source.
   Lancer : node --test yourcut/web/tests/test_service_worker.mjs */
import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { fileURLToPath } from "node:url";
import { dirname, join } from "node:path";
import vm from "node:vm";

const here = dirname(fileURLToPath(import.meta.url));
const SOURCE = readFileSync(join(here, "..", "service-worker.js"), "utf8");
const ORIGIN = "https://example.test";
const SCOPE = ORIGIN + "/app/";
/* Nom du cache courant lu dans la source : le test suit les bumps. */
const CACHE_NAME = SOURCE.match(/CACHE_NAME = "([^"]+)"/)[1];

/* Charge un SW neuf. `routes` : url -> {status, body} | "offline".
   Toute URL absente répond 404. Retourne listeners, caches et journal fetch. */
function loadSW(routes = {}) {
  const listeners = {};
  const stores = new Map(); // nom -> Map(clé -> Response)
  const fetched = [];
  let online = true;

  async function fakeFetch(input) {
    const url = typeof input === "string" ? input : input.url;
    fetched.push(url);
    if (!online) throw new TypeError("offline");
    const route = routes[url.split("?")[0]]; // un serveur statique ignore la query
    if (route === "offline") throw new TypeError("offline");
    if (!route) return new Response("absent", { status: 404 });
    return new Response(route.body ?? "ok", { status: route.status ?? 200 });
  }

  function cacheFor(name) {
    if (!stores.has(name)) stores.set(name, new Map());
    const store = stores.get(name);
    return {
      async add(request) {
        const response = await fakeFetch(request);
        if (!response.ok) throw new TypeError("cache.add " + response.status);
        store.set(typeof request === "string" ? request : request.url, response);
      },
      async put(key, response) { store.set(key, response); },
      async match(key) {
        const hit = store.get(key);
        return hit ? hit.clone() : undefined;
      },
    };
  }

  const caches = {
    async open(name) { return cacheFor(name); },
    async keys() { return [...stores.keys()]; },
    async delete(name) { return stores.delete(name); },
    async match(key) {
      for (const name of stores.keys()) {
        const hit = await cacheFor(name).match(key);
        if (hit) return hit;
      }
      return undefined;
    },
  };

  const self = {
    location: { origin: ORIGIN, href: SCOPE + "service-worker.js" },
    registration: { scope: SCOPE },
    clients: { claim: async () => {} },
    skipWaiting: async () => {},
    addEventListener(type, fn) { listeners[type] = fn; },
  };
  vm.runInNewContext(SOURCE, {
    self, caches, fetch: fakeFetch, URL, Request, Response, Promise, console,
  });

  async function fire(type, request) {
    const waits = [];
    let responded;
    const event = {
      request,
      waitUntil(p) { waits.push(Promise.resolve(p)); },
      respondWith(p) { responded = Promise.resolve(p); },
    };
    listeners[type](event);
    const response = responded ? await responded : undefined;
    await Promise.all(waits);
    return { response, intercepted: responded !== undefined };
  }

  const req = (path, opts = {}) => ({
    url: path.startsWith("http") ? path : SCOPE + path,
    method: opts.method ?? "GET",
    mode: opts.mode ?? "cors",
    cache: opts.cache ?? "default",
    headers: { get: (n) => (n === "range" ? opts.range ?? null : null) },
  });

  return {
    fire, req, stores, fetched,
    setOnline(v) { online = v; },
    cachedKeys() { return [...stores.values()].flatMap((s) => [...s.keys()]); },
    seedCache(name, entries) {
      stores.set(name, new Map(Object.entries(entries).map(
        ([k, body]) => [k, new Response(body, { status: 200 })])));
    },
  };
}

const ALL_OK = Object.fromEntries(
  ["index.html", "styles.css", "core.js", "pwa-write.js", "app.js", "editor.js",
   "demo-projects.json",
   "manifest.webmanifest", "icons/icon.svg", "icons/icon-maskable.svg",
   "icons/icon-192.png", "icons/icon-512.png", "icons/icon-maskable-192.png",
   "icons/icon-maskable-512.png", "icons/apple-touch-icon.png"]
    .map((f) => [SCOPE + f, { body: "contenu " + f }]));

test("install : pré-cache tous les fichiers statiques", async () => {
  const sw = loadSW(ALL_OK);
  await sw.fire("install");
  assert.deepEqual(sw.cachedKeys().sort(), Object.keys(ALL_OK).sort());
});

test("install : un fichier optionnel absent ne tue pas le hors-ligne", async () => {
  const routes = { ...ALL_OK };
  delete routes[SCOPE + "icons/icon.svg"]; // 404
  const sw = loadSW(routes);
  await sw.fire("install"); // ne doit pas rejeter
  assert.ok(sw.cachedKeys().includes(SCOPE + "index.html"));
  assert.ok(!sw.cachedKeys().includes(SCOPE + "icons/icon.svg"));
});

test("install : un fichier critique absent fait échouer l'installation", async () => {
  const routes = { ...ALL_OK };
  delete routes[SCOPE + "app.js"];
  const sw = loadSW(routes);
  await assert.rejects(() => sw.fire("install"));
});

test("activate : purge les anciens caches YourCut, épargne les autres apps", async () => {
  const sw = loadSW(ALL_OK);
  sw.seedCache("yourcut-web-v1", { [SCOPE + "index.html"]: "vieux" });
  sw.seedCache("autre-app-v1", { [ORIGIN + "/autre/"]: "à garder" });
  await sw.fire("install");
  await sw.fire("activate");
  assert.ok(!sw.stores.has("yourcut-web-v1"));
  assert.ok(sw.stores.has("autre-app-v1"), "cache d'une autre app supprimé !");
  assert.equal(sw.stores.size, 2);
});

test("navigation hors-ligne : repli sur l'index en cache", async () => {
  const sw = loadSW(ALL_OK);
  await sw.fire("install");
  sw.setOnline(false);
  const { response } = await sw.fire("fetch", sw.req("", { mode: "navigate" }));
  assert.equal(response.status, 200);
  assert.equal(await response.text(), "contenu index.html");
});

test("navigation : erreur serveur (500) -> index en cache ; sans cache -> 503", async () => {
  const sw = loadSW({ ...ALL_OK, [SCOPE]: { status: 500, body: "boom" } });
  await sw.fire("install");
  const { response } = await sw.fire("fetch", sw.req("", { mode: "navigate" }));
  assert.equal(await response.text(), "contenu index.html");

  const vide = loadSW({});
  vide.setOnline(false);
  const r2 = await vide.fire("fetch", vide.req("", { mode: "navigate" }));
  assert.equal(r2.response.status, 503);
});

test("navigation en ligne : l'index en cache est rafraîchi", async () => {
  const sw = loadSW({ ...ALL_OK, [SCOPE]: { body: "nouvel index" } });
  await sw.fire("install");
  await sw.fire("fetch", sw.req("", { mode: "navigate" }));
  sw.setOnline(false);
  const { response } = await sw.fire("fetch", sw.req("", { mode: "navigate" }));
  assert.equal(await response.text(), "nouvel index");
});

test("code (styles.css) : réseau d'abord, jamais l'ancien JS/CSS", async () => {
  const routes = { ...ALL_OK, [SCOPE + "styles.css"]: { body: "css v2" } };
  const sw = loadSW(routes);
  sw.seedCache(CACHE_NAME, { [SCOPE + "styles.css"]: "css v1" });
  const first = await sw.fire("fetch", sw.req("styles.css"));
  assert.equal(await first.response.text(), "css v2"); // frais dès le 1er fetch
});

test("no-cache (demo-projects.json) : réseau d'abord, cache en repli", async () => {
  const routes = { ...ALL_OK, [SCOPE + "demo-projects.json"]: { body: "démo fraîche" } };
  const sw = loadSW(routes);
  sw.seedCache(CACHE_NAME, { [SCOPE + "demo-projects.json"]: "démo périmée" });
  const fresh = await sw.fire("fetch", sw.req("demo-projects.json", { cache: "no-cache" }));
  assert.equal(await fresh.response.text(), "démo fraîche");
  sw.setOnline(false);
  const offline = await sw.fire("fetch", sw.req("demo-projects.json", { cache: "no-cache" }));
  assert.equal(await offline.response.text(), "démo fraîche"); // repli sur le cache à jour
});

test("statique inconnu hors-ligne : 503 propre, pas d'exception", async () => {
  const sw = loadSW(ALL_OK);
  sw.setOnline(false);
  const { response } = await sw.fire("fetch", sw.req("jamais-vu.css"));
  assert.equal(response.status, 503);
});

test("jamais interceptés : tiers, POST, Range, no-store, hors périmètre, API", async () => {
  const sw = loadSW(ALL_OK);
  const cases = [
    sw.req("https://tiers.example/app.js"),
    sw.req("app.js", { method: "POST" }),
    sw.req("video.mp4", { range: "bytes=0-99" }),
    sw.req("app.js", { cache: "no-store" }),
    sw.req(ORIGIN + "/autre-app/app.js"),
    sw.req("api/projets"), // chemin dynamique inconnu : pas de cache
  ];
  for (const request of cases) {
    const { intercepted } = await sw.fire("fetch", request);
    assert.equal(intercepted, false, request.url + " " + request.method);
  }
  assert.deepEqual(sw.cachedKeys(), []);
});

test("query string : une seule entrée de cache par fichier", async () => {
  const sw = loadSW(ALL_OK);
  await sw.fire("fetch", sw.req("app.js?v=1"));
  await sw.fire("fetch", sw.req("app.js?v=2"));
  assert.deepEqual(sw.cachedKeys(), [SCOPE + "app.js"]);
});

test("réponses en erreur jamais mises en cache", async () => {
  const sw = loadSW({ [SCOPE + "app.js"]: { status: 500, body: "boom" } });
  const { response } = await sw.fire("fetch", sw.req("app.js"));
  assert.equal(response.status, 500);
  assert.deepEqual(sw.cachedKeys(), []);
});
