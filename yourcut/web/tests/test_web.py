"""Validation statique de la PWA YourCut (yourcut/web/).

Bibliothèque standard uniquement, aucun backend, aucun réseau.
Lancer depuis la racine du dépôt :
    python3 -m unittest yourcut.web.tests.test_web   # si importable
ou directement :
    python3 yourcut/web/tests/test_web.py
"""

import json
import math
import re
import shutil
import struct
import subprocess
import unittest
import zlib
from html.parser import HTMLParser
from pathlib import Path

WEB = Path(__file__).resolve().parent.parent


def read(name):
    return (WEB / name).read_text(encoding="utf-8")


class _Collector(HTMLParser):
    """Collecte balises, attributs, ids et texte visible."""

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.tags = []
        self.ids = []
        self.text = []
        self.stack = []
        self.errors = []
        self.void = {
            "area", "base", "br", "col", "embed", "hr", "img", "input",
            "link", "meta", "param", "source", "track", "wbr",
        }

    def handle_starttag(self, tag, attrs):
        attr = dict(attrs)
        self.tags.append((tag, attr))
        if "id" in attr:
            self.ids.append(attr["id"])
        if tag not in self.void:
            self.stack.append(tag)

    def handle_startendtag(self, tag, attrs):
        self.tags.append((tag, dict(attrs)))

    def handle_endtag(self, tag):
        if tag in self.void:
            return
        if not self.stack:
            self.errors.append(f"fermeture orpheline </{tag}>")
        elif self.stack[-1] == tag:
            self.stack.pop()
        elif tag in self.stack:
            while self.stack and self.stack[-1] != tag:
                self.errors.append(f"<{self.stack.pop()}> non fermé avant </{tag}>")
            self.stack.pop()
        else:
            self.errors.append(f"fermeture inattendue </{tag}>")

    def handle_data(self, data):
        if data.strip():
            self.text.append(data.strip())


class TestHtml(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.html = read("index.html")
        cls.doc = _Collector()
        cls.doc.feed(cls.html)
        cls.doc.close()

    def test_doctype_et_langue(self):
        self.assertTrue(self.html.lstrip().lower().startswith("<!doctype html>"))
        html_attrs = next(a for t, a in self.doc.tags if t == "html")
        self.assertEqual(html_attrs.get("lang"), "fr")

    def test_balises_equilibrees_et_ids_uniques(self):
        self.assertEqual(self.doc.errors, [])
        self.assertEqual(self.doc.stack, [], f"balises non fermées : {self.doc.stack}")
        self.assertEqual(len(self.doc.ids), len(set(self.doc.ids)), "ids dupliqués")

    def test_meta_pwa(self):
        metas = [a for t, a in self.doc.tags if t == "meta"]
        viewport = next(a for a in metas if a.get("name") == "viewport")
        self.assertIn("width=device-width", viewport["content"])
        self.assertIn("viewport-fit=cover", viewport["content"])
        self.assertTrue(any(a.get("name") == "theme-color" for a in metas))
        links = [a for t, a in self.doc.tags if t == "link"]
        self.assertTrue(any(a.get("rel") == "manifest" for a in links))
        self.assertTrue(any(a.get("rel") == "stylesheet" for a in links))

    def test_navigation_huit_destinations_libellees(self):
        nav = re.findall(r'class="nav-item[^"]*"[^>]*data-view="(\w+)"', self.html)
        # Éditeur en tête ; Montage démo (timeline) hors nav mais
        # toujours routable (ouverture d'un projet démo, #timeline).
        self.assertEqual(nav, ["editor", "projects", "templates",
                               "community", "ressources", "sfx",
                               "connexion", "about"])
        for label in ("Éditeur", "Projets", "Modèles", "Ajouts",
                      "Ressources", "Sons", "Quantum", "À propos"):
            self.assertIn(label, self.doc.text)
        self.assertIn('aria-label="Navigation principale"', self.html)
        self.assertIn('aria-current="page"', self.html)

    def test_showview_couvre_toutes_les_vues_nav(self):
        # Régression P0 2026-12-22 : "community" absent de la liste
        # showView() rendait la vue Ajouts inaccessible (écran vide),
        # alors que la nav, la section et le routage hash la connaissaient.
        nav = re.findall(r'class="nav-item[^"]*"[^>]*data-view="(\w+)"', self.html)
        app = read("app.js")
        m = re.search(r'var VIEW_NAMES = \[([^\]]+)\]', app)
        self.assertIsNotNone(m, "VIEW_NAMES introuvable dans app.js")
        vues = re.findall(r'"(\w+)"', m.group(1))
        # Toutes les destinations nav sont routables, plus timeline.
        self.assertEqual(vues, ["editor", "projects", "timeline",
                                "templates", "community", "ressources",
                                "sfx", "connexion", "about"])
        for vue in nav:
            self.assertIn(vue, vues)
        # Routage hash : la nav écrit #vue (partage/retour navigateur)
        # et hashchange suit le bouton retour.
        self.assertIn("history.pushState", app)
        self.assertIn('"hashchange"', app)
        for vue in vues:
            self.assertIn(f'id="view-{vue}"', self.html)

    def test_accessibilite_de_base(self):
        self.assertIn('class="skip-link"', self.html)
        self.assertIn('href="#main"', self.html)
        # Chaque bouton icône seul porte un aria-label.
        for tag, attrs in self.doc.tags:
            if tag == "button" and "btn-icon" in attrs.get("class", ""):
                self.assertTrue(attrs.get("aria-label"), f"bouton icône sans label : {attrs}")
        # Images décoratives ou décrites, jamais sans alt.
        for tag, attrs in self.doc.tags:
            if tag == "img":
                self.assertIn("alt", attrs)
        self.assertIn("<noscript>", self.html)

    def test_aucune_ressource_externe(self):
        self.assertNotRegex(self.html, r'https?://')
        # Aucun usage d'innerHTML (le mot peut apparaître en commentaire).
        self.assertNotRegex(read("app.js"), r"\.innerHTML\s*=")


class TestCssResponsive(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.css = read("styles.css")

    def test_classes_de_fenetre_material(self):
        # Compact <600, medium 600–839 (rail), expanded >=840 (drawer).
        self.assertIn("@media (min-width: 600px)", self.css)
        self.assertIn("@media (min-width: 840px)", self.css)

    def test_style_royal_et_themes(self):
        self.assertIn("#1d4ed8", self.css.lower())
        self.assertIn('[data-theme="dark"]', self.css)
        self.assertIn("backdrop-filter", self.css)

    def test_cibles_tactiles_48px(self):
        self.assertRegex(self.css, r"\.btn\s*\{[^}]*min-height:\s*48px")
        self.assertRegex(self.css, r"\.chip\s*\{[^}]*min-height:\s*48px")
        self.assertRegex(self.css, r"\.nav-item\s*\{[^}]*min-width:\s*48px")

    def test_barre_compacte_tient_sous_390px(self):
        # Régression L27 (QA PWA 390px) : 8 destinations x min-width:48px
        # + 4px de padding = 388px, donc dépassement certain à 360/375px
        # et marge de 2px seulement à 390px ; de plus le bloc compact
        # écrasait la safe-area latérale posée par la règle de base.
        # Le bloc compact de la nav (d'autres blocs 599px existent,
        # ex. éditeur) : celui qui règle .app-nav.
        blocs = [b.split("@media")[0] for b in
                 self.css.split("@media (max-width: 599px)")[1:]]
        bloc = next(b for b in blocs if ".app-nav" in b)
        self.assertIn("padding-left: calc(2px + env(safe-area-inset-left))", bloc)
        self.assertIn("padding-right: calc(2px + env(safe-area-inset-right))", bloc)
        # flex partage la largeur réelle ; la hauteur tactile reste 56px.
        self.assertRegex(bloc, r"\.nav-item\s*\{[^}]*min-width:\s*0")
        self.assertRegex(self.css, r"\.nav-item\s*\{[^}]*min-height:\s*56px")
        # « Ressources » ne peut plus chevaucher ses voisins.
        self.assertRegex(bloc, r"\.nav-label\s*\{[^}]*text-overflow:\s*ellipsis")
        # Arithmétique : la cellule compacte tient à chaque largeur cible,
        # là où l'ancien plancher de 48px dépassait sous 388px.
        for largeur in (320, 360, 375, 390, 393, 412):
            cellule = (largeur - 4) / 8
            self.assertGreaterEqual(cellule, 39)
            self.assertLessEqual(8 * cellule + 4, largeur)
        self.assertGreater(8 * 48 + 4, 375)

    def test_mouvement_reduit_et_zones_sures(self):
        self.assertIn("prefers-reduced-motion", self.css)
        self.assertIn("env(safe-area-inset-bottom)", self.css)
        self.assertIn(":focus-visible", self.css)


class TestDonneesDemo(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = json.loads(read("demo-projects.json"))

    def test_schema_lecture_seule(self):
        self.assertEqual(self.data["schema"], "yourcut.web-demo")
        self.assertTrue(self.data["readonly"])
        self.assertGreaterEqual(len(self.data["projects"]), 4)
        # Les templates Quantum ne vivent plus en copie démo : catalogue
        # généré séparé (voir TestCatalogueTemplates).

    def test_projets_valides(self):
        ids = set()
        formats = set()
        for p in self.data["projects"]:
            self.assertNotIn(p["id"], ids)
            ids.add(p["id"])
            formats.add(p["format"])
            self.assertIn(p["format"], ("short", "long"))
            self.assertGreater(p["duration_s"], 0)
            self.assertTrue(p["tracks"])
            for track in p["tracks"]:
                self.assertIn(track["kind"], ("video", "overlay", "audio"))
                for clip in track["clips"]:
                    self.assertGreaterEqual(clip["start_s"], 0)
                    self.assertGreater(clip["end_s"], clip["start_s"])
                    self.assertLessEqual(clip["end_s"], p["duration_s"])
        # La démo couvre téléphone vertical et format long.
        self.assertEqual(formats, {"short", "long"})


class TestCatalogueTemplates(unittest.TestCase):
    """Vue Modèles branchée sur le catalogue généré, pas une copie démo."""

    @classmethod
    def setUpClass(cls):
        cls.catalogue = json.loads(read("templates-catalogue.json"))
        cls.html = read("index.html")
        cls.js = read("app.js")
        cls.sw = read("service-worker.js")

    def test_catalogue_six_templates_source_unique(self):
        self.assertEqual(self.catalogue["schema"],
                         "yourcut.templates-catalogue/1")
        templates = self.catalogue["templates"]
        self.assertEqual(len(templates), 6)
        index = json.loads((WEB.parent / "templates" / "index.json")
                           .read_text(encoding="utf-8"))
        self.assertEqual([t["id"] for t in templates],
                         [t["id"] for t in index["templates"]])
        for t in templates:
            self.assertFalse(t["external_assets"], t["id"])
            self.assertTrue(t["props"], t["id"])
            self.assertTrue(t["preview"]["elements"], t["id"])

    def test_ui_branchee_catalogue_et_filtres(self):
        self.assertIn('fetch("templates-catalogue.json"', self.js)
        demo = json.loads(read("demo-projects.json"))
        self.assertNotIn("templates", demo)  # plus de copie démo
        for cat in ("all", "title", "lower-third", "outro"):
            self.assertIn(f'data-template-category="{cat}"', self.html)
        for element_id in ("templates-grid", "templates-status",
                           "templates-empty"):
            self.assertIn(f'id="{element_id}"', self.html)
        # Hors-ligne : le catalogue est pré-caché par le service worker.
        self.assertIn('"templates-catalogue.json"', self.sw)


def decode_png_rgba(data):
    """Décode un PNG 8 bits RGB/RGBA (stdlib) -> (w, h, bytearray RGBA).

    Sert aux tests d'opacité/zone sûre des icônes : l'en-tête IHDR seul
    ne prouve ni les coins transparents ni le plein cadre opaque.
    """
    assert data[:8] == b"\x89PNG\r\n\x1a\n"
    pos, idat = 8, b""
    width = height = ctype = None
    while pos < len(data):
        length, kind = struct.unpack(">I4s", data[pos:pos + 8])
        chunk = data[pos + 8:pos + 8 + length]
        pos += 12 + length
        if kind == b"IHDR":
            width, height, depth, ctype = struct.unpack(">IIBB", chunk[:10])
            assert depth == 8 and ctype in (2, 6), (depth, ctype)
        elif kind == b"IDAT":
            idat += chunk
    channels = 4 if ctype == 6 else 3
    raw, stride = zlib.decompress(idat), width * channels
    rows, prev, offset = [], bytearray(stride), 0
    for _ in range(height):
        filt = raw[offset]
        line = bytearray(raw[offset + 1:offset + 1 + stride])
        offset += 1 + stride
        for i in range(stride):
            left = line[i - channels] if i >= channels else 0
            up, up_left = prev[i], prev[i - channels] if i >= channels else 0
            if filt == 1:
                line[i] = (line[i] + left) & 0xFF
            elif filt == 2:
                line[i] = (line[i] + up) & 0xFF
            elif filt == 3:
                line[i] = (line[i] + (left + up) // 2) & 0xFF
            elif filt == 4:
                pa = abs(up - up_left)    # |p - left|, p = left+up-up_left
                pb = abs(left - up_left)  # |p - up|
                pc = abs(left + up - 2 * up_left)  # |p - up_left|
                pred = left if pa <= pb and pa <= pc else up if pb <= pc else up_left
                line[i] = (line[i] + pred) & 0xFF
            else:
                assert filt == 0, filt
        rows.append(line)
        prev = line
    rgba = bytearray(width * height * 4)
    for y, line in enumerate(rows):
        for x in range(width):
            src, dst = x * channels, (y * width + x) * 4
            rgba[dst:dst + 3] = line[src:src + 3]
            rgba[dst + 3] = line[src + 3] if channels == 4 else 255
    return width, height, rgba


class TestManifestEtServiceWorker(unittest.TestCase):
    def test_manifest(self):
        manifest = json.loads(read("manifest.webmanifest"))
        self.assertEqual(manifest["display"], "standalone")
        self.assertEqual(manifest["lang"], "fr")
        self.assertTrue(manifest["icons"])
        for icon in manifest["icons"]:
            self.assertTrue((WEB / icon["src"]).is_file(), icon["src"])

    def test_icones_png_installables(self):
        # Chrome/Android exige des PNG 192/512 pour proposer l'installation
        # (le SVG seul ne suffit pas) ; iOS exige un apple-touch-icon PNG.
        manifest = json.loads(read("manifest.webmanifest"))
        png = {(i["purpose"], i["sizes"]): i["src"]
               for i in manifest["icons"] if i["type"] == "image/png"}
        for purpose in ("any", "maskable"):
            for size in (192, 512):
                src = png[(purpose, f"{size}x{size}")]
                data = (WEB / src).read_bytes()
                self.assertTrue(data.startswith(b"\x89PNG\r\n\x1a\n"), src)
                width, height = struct.unpack(">II", data[16:24])  # IHDR
                self.assertEqual((width, height), (size, size), src)
        html = read("index.html")
        match = re.search(r'rel="apple-touch-icon" href="([^"]+)"', html)
        self.assertIsNotNone(match)
        self.assertTrue(match.group(1).endswith(".png"))
        data = (WEB / match.group(1)).read_bytes()
        self.assertEqual(struct.unpack(">II", data[16:24]), (180, 180))

    def test_icones_master_opacite_et_zone_sure(self):
        # Une seule identité : le master Y Nova Cut (blanc sur noir),
        # pas l'ancien dessin dégradé. SVG any = géométrie du master,
        # SVG maskable = même signe réduit à 79 %.
        master_y = "M92 92h104l60 104 60-104h104L306 268v152H206V268L92 92z"
        for name in ("icons/icon.svg", "icons/icon-maskable.svg"):
            svg = read(name)
            self.assertIn(master_y, svg, name)
            self.assertNotIn("linearGradient", svg, name)
        self.assertIn("scale(0.79)", read("icons/icon-maskable.svg"))
        manifest = json.loads(read("manifest.webmanifest"))
        self.assertEqual(manifest["background_color"], "#000000")
        # any : coins transparents (arrondi du master), centre opaque.
        for size in (192, 512):
            w, h, px = decode_png_rgba(
                (WEB / f"icons/icon-{size}.png").read_bytes())
            self.assertEqual((w, h), (size, size))
            for x, y in ((0, 0), (size - 1, 0), (0, size - 1),
                         (size - 1, size - 1)):
                self.assertEqual(px[(y * w + x) * 4 + 3], 0, (size, x, y))
            self.assertEqual(px[((size // 2) * w + size // 2) * 4 + 3], 255)
        # maskable + apple : plein cadre 100 % opaque, fond noir, et tout
        # pixel clair (le signe) dans la zone sûre = cercle central 80 %
        # (rayon 40 % du côté, +1 px de tolérance d'anticrénelage).
        for name, size in (("icons/icon-maskable-192.png", 192),
                           ("icons/icon-maskable-512.png", 512),
                           ("icons/apple-touch-icon.png", 180)):
            w, h, px = decode_png_rgba((WEB / name).read_bytes())
            self.assertEqual((w, h), (size, size), name)
            self.assertTrue(all(px[i] == 255 for i in range(3, len(px), 4)),
                            f"{name} non opaque")
            self.assertEqual(tuple(px[0:3]), (0, 0, 0), name)  # coin noir
            centre, rayon = size / 2, 0.40 * size + 1
            for y in range(h):
                for x in range(w):
                    if px[(y * w + x) * 4] > 200:  # blanc du signe
                        self.assertLessEqual(
                            math.hypot(x + 0.5 - centre, y + 0.5 - centre),
                            rayon, f"{name} signe hors zone sûre à {(x, y)}")

    def test_service_worker_cache_existant(self):
        sw = read("service-worker.js")
        listed = re.findall(r'"([\w./-]+)"', sw.split("STATIC_FILES")[1].split("]")[0])
        self.assertIn("index.html", listed)
        self.assertIn("demo-projects.json", listed)
        for name in listed:
            if name == ".":
                continue
            self.assertTrue((WEB / name).is_file(), f"fichier en cache absent : {name}")
        # Jamais de tiers : le SW ignore les origines étrangères.
        self.assertIn("url.origin !== self.location.origin", sw)

    def test_reseau_borne_au_local_et_a_l_auth_quantum(self):
        # Seuls appels : les 4 JSON locaux + tokenRequest() OAuth vers
        # la base Quantum codée en dur + import direct explicite
        # (au clic) Openverse / Wikimedia Commons, sans clé. Aucune
        # autre origine codée en dur, jamais.
        js = read("app.js")
        fetches = re.findall(r'fetch\(\s*"([^"]+)"', js)
        self.assertEqual(fetches, ["demo-projects.json",
                                   "templates-catalogue.json",
                                   "resources-catalogue.json",
                                   "sfx-catalogue.json"])
        origines = set(re.findall(r'https://[a-z0-9.-]+', js))
        self.assertEqual(origines, {"https://quantum-mcp-nlox.vercel.app",
                                    "https://api.openverse.org",
                                    "https://commons.wikimedia.org"})
        self.assertNotRegex(js, r'http://')
        self.assertNotIn("XMLHttpRequest", js)
        self.assertNotIn("WebSocket", js)


class TestServiceWorkerComportement(unittest.TestCase):
    def test_cache_et_hors_ligne_node(self):
        node = shutil.which("node")
        if not node:
            self.skipTest("node absent : comportement SW non vérifié")
        result = subprocess.run(
            [node, "--test", str(WEB / "tests" / "test_service_worker.mjs")],
            capture_output=True, text=True, timeout=60,
        )
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)


class TestSyntaxeJs(unittest.TestCase):
    def test_node_check(self):
        node = shutil.which("node")
        if not node:
            self.skipTest("node absent : syntaxe JS non vérifiée par node --check")
        for name in ("core.js", "app.js", "editor.js", "service-worker.js"):
            result = subprocess.run(
                [node, "--check", str(WEB / name)],
                capture_output=True, text=True, timeout=30,
            )
            self.assertEqual(result.returncode, 0, f"{name} : {result.stderr}")


class TestConnexionQuantum(unittest.TestCase):
    """Écran Connexion Quantum : OAuth PKCE, scopes lecture par
    défaut (6 services, YourCut actif), callback purgé, révocation,
    tokens mémoire seule, fond modifiable."""

    @classmethod
    def setUpClass(cls):
        cls.html = read("index.html")
        cls.css = read("styles.css")
        cls.js = read("app.js")
        cls.readme = read("README.md")

    def test_services_et_carte_yourcut_active(self):
        self.assertIn('id="view-connexion"', self.html)
        for service in ("chat", "wiki", "search", "hub", "releases", "yourcut"):
            self.assertIn(f'data-service="{service}"', self.html)
            self.assertIn(f'id="svc-status-{service}"', self.html)
            self.assertIn(f"quantum:{service}:read", self.html)
            self.assertIn(f"quantum:{service}:write", self.html)
        for label in ("Quantum Chat", "Wiki-AI", "Quantum Search",
                      "Hub skills", "Releases", "YourCut"):
            self.assertIn(label, self.html)
        # YourCut actif (activation 2026-12-22) : carte normale,
        # read coché par défaut, write opt-in décoché.
        self.assertIn('class="glass service-card" data-service="yourcut"', self.html)
        self.assertIn('data-consent="yourcut:read" checked', self.html)
        self.assertIn('data-consent="yourcut:write">', self.html)
        self.assertNotIn("Bientôt", self.html)

    def test_scopes_lecture_par_defaut(self):
        # 6 cases Lire cochées, 6 Écrire décochées (YourCut inclus).
        self.assertEqual(len(re.findall(
            r'data-consent="(?:chat|wiki|search|hub|releases|yourcut):read" checked',
            self.html)), 6)
        self.assertEqual(len(re.findall(
            r'data-consent="(?:chat|wiki|search|hub|releases|yourcut):write">',
            self.html)), 6)
        self.assertIn("Lecture seule par défaut", self.html)
        self.assertIn("defaultScopes", self.js)
        self.assertNotIn("quantum:full", self.html)
        # Plus de faux consentement démo ni de « Tout accepter » écriture.
        for interdit in ("Tout accepter", "démo locale) :",
                         "Connecté (démo)"):
            self.assertNotIn(interdit, self.html + self.js)

    def test_oauth_pkce_state_callback_purge_revocation(self):
        for marqueur in ("code_challenge_method", '"S256"', "randomToken(32)",
                         "validateCallback", "history.replaceState",
                         'redirect: "error"', 'cache: "no-store"',
                         'credentials: "omit"', "revokePath",
                         "isPendingFresh", "readBoundedJson",
                         "token_type_hint"):
            self.assertIn(marqueur, self.js)
        # Activation client : clientId officiel épinglé +
        # allowlist ; bouton livré désactivé en
        # HTML, activé par JS seulement si l'allowlist passe.
        self.assertIn('clientId: "yourcut-web"', self.js)
        self.assertNotIn("clientId: null", self.js)
        self.assertIn("QUANTUM_SCOPE_RE", self.js)
        self.assertIn('id="oauth-open" class="btn btn-primary" '
                      'type="button" disabled', self.html)
        for element_id in ("oauth-open", "oauth-note", "consent-readonly",
                           "consent-refuse", "consent-choices",
                           "consent-summary", "revoke-device",
                           "connexion-journal", "connexion-state"):
            self.assertIn(f'id="{element_id}"', self.html)
        self.assertIn("Révoquer cette session", self.html)

    def test_tokens_memoire_seule(self):
        # Aucun token dans un stockage : localStorage ne sert qu'au
        # thème/fond, sessionStorage qu'au pending OAuth purgé.
        for ligne in self.js.splitlines():
            if "localStorage" in ligne and "setItem" in ligne:
                self.assertNotRegex(ligne.lower(), r"token|quantum|consent|session")
            if "sessionStorage" in ligne and "setItem" in ligne:
                self.assertIn("PENDING_KEY", ligne)
        self.assertIn("quantumSession = null", self.js)
        self.assertIn("en mémoire seule", self.html)
        self.assertIn("sessionStorage.removeItem(PENDING_KEY)", self.js)

    def test_aucun_mot_de_passe_ni_ressource_externe_html(self):
        self.assertNotIn('type="password"', self.html.lower())
        self.assertIn("Aucun mot de passe", self.html)
        self.assertIn("quantum-mcp-nlox.vercel.app", self.html)
        self.assertNotRegex(self.html, r"https?://")

    def test_correctif_chips_projets_isoles(self):
        # Le handler projets ne doit capturer que ses propres chips,
        # pas celles des Modèles (data-template-category).
        self.assertIn('querySelectorAll(".chip[data-filter]")', self.js)
        self.assertNotIn('querySelectorAll(".chip")', self.js)

    def test_textes_badge_et_readme_a_jour(self):
        self.assertIn("Éditeur local · projets démo", self.html)
        # Badge d'état réel (vague2 agent 11) : ids + fonction pure,
        # jamais figé « lecture seule » une fois connecté/appairé.
        self.assertIn('id="state-badge"', self.html)
        self.assertIn('id="state-badge-text"', self.html)
        self.assertIn("resolveStateBadge", self.js)
        self.assertIn("Appareil appairé · en ligne", self.js)
        self.assertIn("Connecté à Quantum · projets démo locaux", self.js)
        self.assertNotIn("Consultation démo · lecture seule", self.html)
        # QR inerte expliqué en texte visible, pas seulement en title.
        self.assertIn('id="link-scan-note"', self.html)
        self.assertIn("scan QR n'est pas", self.html)
        # Origines tierces honnêtes dans le README (pas « seule »).
        self.assertNotIn("seule origine tierce", self.readme)
        for hote in ("api.openverse.org", "commons.wikimedia.org",
                     "quantum-mcp-nlox.vercel.app"):
            self.assertIn(hote, self.readme)

    def test_entetes_securite_vercel(self):
        config = json.loads(read("vercel.json"))
        regles = {r["source"]: {h["key"]: h["value"]
                                 for h in r["headers"]}
                  for r in config["headers"]}
        globaux = regles["/(.*)"]
        csp = globaux["Content-Security-Policy"]
        self.assertIn("script-src 'self'", csp)
        self.assertIn("object-src 'none'", csp)
        self.assertIn("frame-ancestors 'none'", csp)
        self.assertNotIn("unsafe-eval", csp)
        self.assertEqual(globaux["X-Content-Type-Options"], "nosniff")
        self.assertEqual(globaux["Referrer-Policy"], "no-referrer")
        self.assertIn("camera=()", globaux["Permissions-Policy"])
        self.assertIn("screen-wake-lock=(self)",
                      globaux["Permissions-Policy"])
        self.assertNotIn("Sans backend", self.html + self.readme)
        self.assertIn("neuf vues", self.readme)
        self.assertIn("activation", self.readme.lower())
        self.assertNotIn("« Bientôt », désactivée", self.readme)
        self.assertIn("mémoire seule", self.readme)
        self.assertNotIn("4 vues", self.readme)

    def test_appairage_saisie_honnete(self):
        for element_id in ("link-code", "link-device-name",
                           "link-continue", "link-scan", "link-note"):
            self.assertIn(f'id="{element_id}"', self.html)
        self.assertIn("Lier cet appareil (appairage)", self.html)
        self.assertIn("jamais conservé ici", self.html)
        self.assertIn("normalizeLinkCode", self.js)
        self.assertIn(".link-input", self.css)

    def test_appairage_boutons_etat_honnete_12d(self):
        # Tâche 12d : Appairer / Pause / Révoquer branchés sur le
        # contrat relais préparé, état affiché, aucun faux succès.
        for element_id in ("link-state", "link-device-line", "link-pause",
                           "link-revoke", "link-forget"):
            self.assertIn(f'id="{element_id}"', self.html)
        for libelle in ("Appairer cet appareil",
                        "Mettre le relais en pause",
                        "Révoquer cet appareil", "Non appairé"):
            self.assertIn(libelle, self.html)
        # Pause/Révoquer désactivés tant que non appairé (état réel).
        self.assertIn('id="link-pause" class="btn btn-glass" type="button" '
                      'disabled', self.html)
        self.assertIn('id="link-revoke" class="btn btn-glass" '
                      'type="button" disabled', self.html)
        self.assertIn('id="link-forget" class="btn btn-glass" '
                      'type="button" hidden', self.html)
        # Contrat relais branché (activation) : endpoints serveur.
        for marqueur in ("RELAY_CONTRACT", "wired: true",
                         "/yourcut/pair/claim", "/yourcut/device/revoke",
                         "/yourcut/device/poll", "/yourcut/device/result",
                         "WEB_RELAY_CAPABILITIES", "project_list",
                         "wakePolling", "visibilitychange", "wakeLock",
                         "createDeviceLink", "buildRelayTransport",
                         "already_paired", "still_paired",
                         "not_performed", "not_checked",
                         "relay_not_wired"):
            self.assertIn(marqueur, self.js)
        # Limite écran verrouillé dite honnêtement dans la page.
        self.assertIn("écran", self.html)
        self.assertIn("hors ligne après ~90 s", self.html)
        # Aucun secret dans un stockage : le jeton d'appareil ne vit
        # qu'en mémoire (fermeture), jamais local/sessionStorage.
        for ligne in self.js.splitlines():
            if "Storage" in ligne and "setItem" in ligne:
                self.assertNotRegex(ligne.lower(), r"device|link|relay")
        # Le code saisi est effacé du champ dès la tentative.
        self.assertIn('linkCodeInput.value = "";', self.js)

    def test_fond_modifiable(self):
        for attr in ('data-glass="subtle"', 'data-glass="crystal"',
                     'data-accent="saphir"', 'data-accent="ardoise"',
                     'data-accent="ocean"', 'data-motion="off"'):
            self.assertIn(f"html[{attr}]", self.css)
        for option in ("subtle", "balanced", "crystal", "royal", "saphir",
                       "ardoise", "ocean"):
            self.assertIn(f'-option="{option}"', self.html)
        self.assertIn("yourcut-glass", self.js)
        self.assertIn("yourcut-accent", self.js)
        self.assertIn("yourcut-motion", self.js)


class TestAccueilPremierLancement(unittest.TestCase):
    """Accueil premier lancement dans la vue #connexion : créer un
    compte Quantum / se connecter (page d'auth unique, navigateur) /
    continuer sans compte en local. Aucun e-mail en dur : champ vide
    par défaut, pré-remplissage config locale seulement, aucun
    privilège local ; admin seulement si le whoami serveur confirme."""

    @classmethod
    def setUpClass(cls):
        cls.html = read("index.html")
        cls.css = read("styles.css")
        cls.js = read("app.js")
        cls.readme = read("README.md")

    def test_trois_choix_et_email_vide_par_defaut(self):
        for element_id in ("accueil", "accueil-title", "accueil-state",
                           "accueil-email", "accueil-email-note",
                           "accueil-create", "accueil-signin",
                           "accueil-local", "accueil-note", "accueil-role"):
            self.assertIn(f'id="{element_id}"', self.html)
        for label in ("Bienvenue dans YourCut", "Créer un compte Quantum",
                      "Se connecter", "Continuer sans compte en local"):
            self.assertIn(label, self.html)
        # Aucun e-mail en dur (index/app/README) : champ vide par
        # défaut, type e-mail (jamais mot de passe), config locale seule.
        email_en_dur = r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}"
        for contenu in (self.html, self.js, self.readme):
            self.assertNotRegex(contenu, email_en_dur)
        self.assertNotIn("SUGGESTED_EMAIL", self.html + self.js + self.readme)
        champ = re.search(r'<input id="accueil-email"[^>]*>', self.html, re.S)
        self.assertIsNotNone(champ)
        self.assertNotIn("value=", champ.group(0))
        self.assertIn('type="email"', self.html)
        self.assertNotIn('type="password"', self.html.lower())
        self.assertIn("Vide par défaut", self.html)
        self.assertIn("configuration locale", self.html)
        self.assertIn('var DEFAULT_LOGIN_HINT = "";', self.js)
        self.assertIn("resolvePrefillEmail(", self.js)
        self.assertIn("window.localStorage.getItem(LOGIN_HINT_KEY)", self.js)
        self.assertIn("window.localStorage.setItem(LOGIN_HINT_KEY, loginHint)",
                      self.js)
        self.assertIn("window.localStorage.removeItem(LOGIN_HINT_KEY)", self.js)
        # Accueil dans la vue connexion existante, avant les services.
        self.assertLess(self.html.index('id="view-connexion"'),
                        self.html.index('id="accueil"'))
        self.assertLess(self.html.index('id="accueil"'),
                        self.html.index('id="services-grid"'))

    def test_aucun_privilege_local_admin_serveur_seul(self):
        self.assertIn("Aucun privilège local", self.html)
        self.assertIn("<code>whoami</code> du serveur Quantum", self.html)
        for marqueur in ("LOGIN_HINT_KEY", "normalizeLoginHintEmail",
                         "resolvePrefillEmail", "resolveAccountRole",
                         "isFirstLaunch", 'whoamiPath: "/whoami"',
                         # Whoami gardien (tâche 2/13) : session
                         # provisoire seulement, connectée après
                         # whoami authentifié, rôle serveur seul.
                         "fetchWhoami(provisional)",
                         "provisional.role = whoami.role",
                         "validateTokenResponse(data, pending.scopes)",
                         "whoamiPayload.authenticated !== true",
                         "role: null"):
            self.assertIn(marqueur, self.js)
        # Rôle jamais depuis /token, l'e-mail ou un réglage local.
        self.assertNotIn("resolveAccountRole(data)", self.js)
        self.assertIn("whoami", self.readme)
        self.assertIn('"yourcut-accueil-choix"', self.js)
        self.assertIn('window.localStorage.setItem(ACCUEIL_KEY, "local")',
                      self.js)

    def test_oauth_navigateur_page_unique_et_etat(self):
        # Créer/se connecter passent par le même startOAuth PKCE vers
        # la page d'auth unique ; boutons fermés tant que non activé.
        self.assertIn('startOAuth("signup")', self.js)
        self.assertIn('startOAuth("signin")', self.js)
        self.assertIn('id="accueil-create" class="btn btn-primary" '
                      'type="button" disabled', self.html)
        self.assertIn('id="accueil-signin" class="btn btn-glass" '
                      'type="button" disabled', self.html)
        self.assertIn("login_hint", self.js)
        self.assertIn("screen_hint", self.js)
        # État connecté écosystème + mode local affichés.
        self.assertIn("Connecté à l'écosystème Quantum", self.js)
        self.assertIn("Sans compte · local", self.js)
        # Premier lancement sans lien profond -> vue connexion.
        self.assertIn("isFirstLaunch(accueilChoice)", self.js)
        self.assertIn(".accueil-card", self.css)
        self.assertIn(".accueil-actions", self.css)

    def test_accueil_premier_ecran_et_montage_fr(self):
        # Premier lancement resserré : data-welcome posé par le JS,
        # chapeau dupliqué masqué en CSS (choix visibles sans défiler).
        self.assertIn("document.body.dataset.welcome", self.js)
        self.assertIn('body[data-welcome="1"] #view-connexion .view-head .lead',
                      self.css)
        # FR actif : la vue montage est libellée en français (l'id
        # interne timeline et le lien #timeline restent inchangés).
        self.assertIn('<h1 id="timeline-title">Montage</h1>', self.html)
        self.assertIn("Ouvrir le montage", self.js)
        self.assertNotIn(">Timeline<", self.html)
        # Contraste AA des pistes en sombre (texte blanc) + ellipse.
        sombre = self.css.split('[data-theme="dark"]', 1)[1]
        self.assertIn("--track-video: #2563eb", sombre)
        self.assertIn("--track-audio: #1d4ed8", sombre)
        self.assertIn("text-overflow: ellipsis", self.css)



class TestRessources(unittest.TestCase):
    """Vue Ressources : catalogue sources, import direct, preuves."""

    @classmethod
    def setUpClass(cls):
        cls.catalogue = json.loads(read("resources-catalogue.json"))
        cls.html = read("index.html")
        cls.js = read("app.js")
        cls.css = read("styles.css")
        cls.sw = read("service-worker.js")

    def test_catalogue_sources_licence_statut(self):
        self.assertEqual(self.catalogue["schema"],
                         "yourcut.resources-catalogue/1")
        sources = {s["id"]: s for s in self.catalogue["sources"]}
        for attendu in ("openverse", "wikimedia-commons", "pexels",
                        "pixabay", "mixkit", "coverr", "videvo",
                        "youtube-audio-library", "uppbeat", "ncs",
                        "lasonotheque", "voicy"):
            self.assertIn(attendu, sources)
        for s in sources.values():
            self.assertTrue(s["licence_fr"], s["id"])
            self.assertTrue(s["statut_fr"], s["id"])
            self.assertIn(s["acces"],
                          ("direct", "manuel", "plateforme", "pause"))
        # Direct sans clé : Openverse + Wikimedia seulement.
        directs = {s["id"] for s in sources.values() if s["import_direct"]}
        self.assertEqual(directs, {"openverse", "wikimedia-commons"})
        # Pixabay en pause, jamais connectable ni importable.
        self.assertEqual(sources["pixabay"]["acces"], "pause")
        self.assertFalse(sources["pixabay"]["import_direct"])

    def test_ui_ressources_branchee(self):
        self.assertIn('data-view="ressources"', self.html)
        self.assertIn('id="view-ressources"', self.html)
        self.assertIn('"ressources"', self.js)  # VIEW_NAMES
        for element_id in ("resources-source", "resources-query",
                           "resources-search", "resources-results",
                           "resources-grid", "manual-source",
                           "manual-add", "resources-proofs",
                           "proofs-export", "proofs-credits"):
            self.assertIn(f'id="{element_id}"', self.html)
        self.assertIn('fetch("resources-catalogue.json"', self.js)
        self.assertIn("api.openverse.org/v1/", self.js)
        self.assertIn("commons.wikimedia.org/w/api.php", self.js)
        self.assertIn("licenceGuard", self.js)
        self.assertIn("yourcut.asset-proof/1", self.js)
        self.assertIn("En pause — non connectable", self.js)
        self.assertIn(".resources-panel", self.css)
        self.assertIn('"resources-catalogue.json"', self.sw)
        # Aucune clé demandée dans la vue (pas de champ mot de passe/clé).
        vue = self.html.split('id="view-ressources"', 1)[1] \
            .split('id="view-sfx"', 1)[0]
        self.assertNotIn('type="password"', vue)
        self.assertNotRegex(vue, r"https?://")


class TestEffetsSonores(unittest.TestCase):
    """Vue Effets sonores : sources auditées seulement (SFX)."""

    @classmethod
    def setUpClass(cls):
        cls.catalogue = json.loads(read("sfx-catalogue.json"))
        cls.html = read("index.html")
        cls.js = read("app.js")
        cls.sw = read("service-worker.js")

    def test_catalogue_sfx_auditees_seulement_connectables(self):
        self.assertEqual(self.catalogue["schema"],
                         "yourcut.sfx-catalogue/1")
        sources = {s["id"]: s for s in self.catalogue["sources"]}
        connectables = {s["id"] for s in sources.values()
                        if s["connectable"]}
        # Seule source auditée connectable : Freesound CC0 via Openverse.
        self.assertEqual(connectables, {"openverse-freesound-cc0"})
        for s in sources.values():
            self.assertTrue(s["licence_fr"], s["id"])
            if not s["connectable"]:
                self.assertTrue(
                    s["audit"].endswith("non_connectable"), s["id"])
        self.assertEqual(sources["pixabay-sfx"]["audit"],
                         "pause_non_connectable")
        self.assertIn("whoosh", self.catalogue["presets"])
        # Verdicts audits SFX 2026-12-22 consignés au catalogue UI.
        verdicts = {
            "soundkit-cc0":
                "selection_cc0_a_embarquer_non_connectable",
            "wyzowl-sfx-kit": "pack_optionnel_non_connectable",
            "kenney-ui-audio": "pack_optionnel_non_connectable",
            "plinkfx": "pack_optionnel_non_connectable",
            "meta-oculus-audio-pack": "pack_optionnel_non_connectable",
            "mirli-soundbox":
                "moteur_externe_optionnel_non_connectable",
            "openshot": "moteur_separe_gpl_non_connectable",
            "lotsofsounds": "byok_non_connectable",
            "soundza-api": "byok_non_connectable",
            "arnofaure-free-sfx": "refuse_non_connectable",
            "materialfoundry": "refuse_non_connectable",
            "fiehrfly": "refuse_non_connectable",
            "muses": "refuse_non_connectable",
            "github-topics-sfx":
                "decouverte_seulement_non_connectable",
        }
        for sid, audit in verdicts.items():
            self.assertEqual(sources[sid]["audit"], audit, sid)
            self.assertFalse(sources[sid]["connectable"], sid)
        self.assertEqual(
            self.catalogue["integration_soundkit"]
            ["fichiers_embarques"], 0)

    def test_catalogue_sfx_parite_backend(self):
        # Le JSON PWA est le miroir exact du catalogue backend
        # yourcut.stock.sfx (aucune dérive silencieuse).
        import sys
        sys.path.insert(0, str(WEB.parent.parent))
        from yourcut.stock.sfx import sfx_catalogue
        self.assertEqual(self.catalogue, sfx_catalogue())

    def test_ui_sfx_branchee_sans_cle_ni_lien_tiers(self):
        self.assertIn('data-view="sfx"', self.html)
        self.assertIn('id="view-sfx"', self.html)
        self.assertIn('"sfx"', self.js)  # VIEW_NAMES
        for element_id in ("sfx-licence", "sfx-query", "sfx-search",
                           "sfx-results", "sfx-grid", "sfx-proofs"):
            self.assertIn(f'id="{element_id}"', self.html)
        self.assertIn('fetch("sfx-catalogue.json"', self.js)
        self.assertIn("source: \"freesound\"", self.js)
        self.assertIn("sfxGuard", self.js)
        self.assertIn("À auditer — non connectable", self.js)
        for label in ("Sélection CC0 — à embarquer avec preuve",
                      "Pack optionnel — catalogue",
                      "Moteur externe optionnel",
                      "GPL — moteur séparé",
                      "BYOK — pas le cœur",
                      "Refusé à l'audit",
                      "Découverte seulement"):
            self.assertIn(label, self.js)
        self.assertIn('"sfx-catalogue.json"', self.sw)
        vue = self.html.split('id="view-sfx"', 1)[1] \
            .split('id="view-connexion"', 1)[0]
        self.assertNotIn('type="password"', vue)
        self.assertNotRegex(vue, r"https?://")


class TestEditeurSeptModes(unittest.TestCase):
    """Éditeur unifié intégré 2026-12-26 : 7 modes, Montage central,
    bouton rond déplaçable, templates utilisables, export par mode,
    aucun mode IA/MCP ni Export, provenance clean-room honnête."""

    @classmethod
    def setUpClass(cls):
        cls.html = read("index.html")
        cls.core = read("core.js")
        cls.editor = read("editor.js")
        cls.sw = read("service-worker.js")
        cls.css = read("styles.css")

    def test_vue_editeur_et_scripts(self):
        self.assertIn('id="view-editor"', self.html)
        self.assertIn('data-view="editor"', self.html)
        # Ordre de chargement defer : core avant app avant editor.
        self.assertLess(self.html.index('src="core.js"'),
                        self.html.index('src="app.js"'))
        self.assertLess(self.html.index('src="app.js"'),
                        self.html.index('src="editor.js"'))
        for ident in ("ed-fab", "ed-popover", "ed-mode-grid", "ed-panel",
                      "ed-templates", "ed-tracks", "ed-clip-editor",
                      "ed-canvas", "ed-import", "ed-export",
                      "ed-project-json", "ed-mcp-test"):
            self.assertIn(f'id="{ident}"', self.html, ident)
        # Entrées depuis la démo Montage et le catalogue Modèles.
        self.assertGreaterEqual(self.html.count("data-goto-editor"), 2)

    def test_sept_modes_sans_ia_ni_export(self):
        modes = re.findall(r"id: '(\w+)'", self.core.split("TEMPLATES")[0])
        self.assertEqual(modes, ["montage", "animation", "sound", "photo",
                                 "vfx", "capcut", "motion"])
        self.assertIn("central: true", self.core)
        for nom in ("YourCut Montage", "YourCut Animation", "YourCut Sound",
                    "Photo & Design", "VFX & 3D", "YourCut CapCut",
                    "YourCut Motion"):
            self.assertIn(nom, self.core, nom)

    def test_provenance_clean_room(self):
        # CapCraft = référence (AGPL), Concat seulement origine créditée.
        self.assertIn("CapCraft", self.core)
        self.assertIn("aucun code AGPL copié", self.core)
        self.assertIn("crédite jub0t/Concat", self.core)
        self.assertIn("AbsentMotion", self.core)
        self.assertIn("aucun code copié", self.html)

    def test_bouton_rond_deplacable_memoire(self):
        self.assertIn("yourcut-fab-pos", self.editor)
        self.assertIn("pointerdown", self.editor)
        self.assertIn("pointermove", self.editor)
        self.assertIn("#ed-fab", self.css)
        self.assertIn("border-radius: 50%", self.css)
        self.assertIn("touch-action: none", self.css)

    def test_templates_et_export_dans_chaque_mode(self):
        self.assertIn("yourcut.template.apply", self.editor)
        self.assertIn("Ajouter au Montage", self.editor)
        self.assertIn("Exporter ce mode", self.editor)
        self.assertIn("exportCurrent", self.editor)
        # Projet local validé, jamais de token dans l'éditeur.
        self.assertIn("yourcut-unified-project", self.editor)
        self.assertNotIn("access_token", self.editor)
        self.assertNotIn("refresh_token", self.editor)
        # Le SW reste enregistré par app.js seul.
        self.assertNotIn("serviceWorker.register", self.editor)

    def test_sw_precache_editeur_et_version(self):
        self.assertIn('"core.js"', self.sw)
        self.assertIn('"editor.js"', self.sw)
        self.assertNotIn("yourcut-web-v19", self.sw)
        self.assertIn("yourcut-web-v21", self.sw)
        self.assertIn("core\\.js|pwa-write\\.js|app\\.js|editor\\.js", self.sw)

    def test_lot3_capcut_motion_ui(self):
        # CapCut : cues éditables, export SRT/VTT, chroma/masque/sticker.
        for marker in ("ed-cues", "ed-cue-add", "ed-export-srt",
                       "ed-export-vtt", "ed-chroma-enabled",
                       "ed-mask-shape", "ed-sticker-animation",
                       "exportCaptions", "chromaAlpha",
                       "drawChromaSubject", "drawSticker"):
            self.assertIn(marker, self.editor + self.core, marker)
        for filtre in ("chaud", "froid"):
            self.assertIn(filtre, self.core)
        self.assertIn("filter.overlay", self.editor)
        # Motion : keyframes éditables, courbe par segment, scrub.
        for marker in ("ed-keyframes", "ed-kf-add",
                       "ed-motion-scrub", "evaluateKeyframes",
                       "yc-kf-marker"):
            self.assertIn(marker, self.editor + self.css, marker)
        # Montage central : clip rouvert dans son mode, SRT/VTT.
        self.assertIn("openClipInMode", self.editor)
        self.assertIn("ed-apply-clip", self.editor)
        self.assertIn("yourcut.caption.export", self.editor)

    def test_tactile_48px_editeur(self):
        self.assertIn(".yc-actions button", self.css)
        self.assertRegex(self.css, r"\.yc-field input[^}]*min-height: 48px")


if __name__ == "__main__":
    unittest.main(verbosity=2)
