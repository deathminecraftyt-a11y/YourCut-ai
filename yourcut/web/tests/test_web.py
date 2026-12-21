"""Validation statique de la PWA YourCut (yourcut/web/).

Bibliothèque standard uniquement, aucun backend, aucun réseau.
Lancer depuis la racine du dépôt :
    python3 -m unittest yourcut.web.tests.test_web   # si importable
ou directement :
    python3 yourcut/web/tests/test_web.py
"""

import json
import re
import shutil
import struct
import subprocess
import unittest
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

    def test_navigation_quatre_destinations_libellees(self):
        nav = re.findall(r'class="nav-item[^"]*"[^>]*data-view="(\w+)"', self.html)
        self.assertEqual(nav, ["projects", "timeline", "templates", "about"])
        for label in ("Projets", "Timeline", "Modèles", "À propos"):
            self.assertIn(label, self.doc.text)
        self.assertIn('aria-label="Navigation principale"', self.html)
        self.assertIn('aria-current="page"', self.html)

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
        self.assertGreaterEqual(len(self.data["templates"]), 4)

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

    def test_aucun_backend(self):
        js = read("app.js")
        fetches = re.findall(r'fetch\(\s*"([^"]+)"', js)
        self.assertEqual(fetches, ["demo-projects.json"])
        self.assertNotRegex(js, r'https?://')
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
        for name in ("app.js", "service-worker.js"):
            result = subprocess.run(
                [node, "--check", str(WEB / name)],
                capture_output=True, text=True, timeout=30,
            )
            self.assertEqual(result.returncode, 0, f"{name} : {result.stderr}")


if __name__ == "__main__":
    unittest.main(verbosity=2)
