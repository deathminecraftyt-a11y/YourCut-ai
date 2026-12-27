"""Lot wave2-y01 (2026-12-27) — recherches locales 92/93/94/95.

IDs MATRICE moteur_separe < 500 faisables sans moteur externe,
branchés sur l'outil MCP existant ``yourcut.asset_list`` (aucun
nouvel outil) via le paramètre ``local_search`` :

- 92 personne : étiquettes manuelles consenties ``personne:<nom>``
  seulement, aucune reconnaissance faciale ni gabarit ;
- 93 contenu visuel : repli local honnête, histogramme couleur
  4x4x4 mesuré sur les pixels décodés (Pillow local), similarité
  par intersection — pas un modèle IA sémantique ;
- 94 mots prononcés : recherche dans les cues de sous-titres
  existantes du bundle, hits horodatés (pas de transcription) ;
- 95 scène : coupures mesurées par différence moyenne entre
  aperçus stockés successifs du bundle (pas de décodage vidéo).

Consommateur réel : le filtrage/tri d'``asset_list`` lui-même
(92/93 renvoient les médias correspondants triés) et les hits
horodatés 94 / coupures 95 pour naviguer dans la timeline.
"""
import hashlib
import json
import tempfile
import time
import unittest
from pathlib import Path

from PIL import Image

from yourcut.mcp.server import McpServer

TPS = 254_016_000_000


def _png(path, color, size=(32, 32)):
    Image.new("RGB", size, color).save(path, format="PNG")
    return path.read_bytes()


def make_bundle(root):
    bundle = Path(root) / "demo.yourcut"
    (bundle / "media").mkdir(parents=True)
    (bundle / "previews").mkdir()
    files = {
        "rouge.png": _png(bundle / "media/rouge.png", (220, 30, 30)),
        "orange.png": _png(bundle / "media/orange.png", (230, 90, 20)),
        "bleu.png": _png(bundle / "media/bleu.png", (20, 40, 220)),
    }
    # Aperçus stockés : noir, noir (même scène), blanc (coupure).
    _png(bundle / "previews/frame_000.png", (0, 0, 0), (16, 16))
    _png(bundle / "previews/frame_001.png", (4, 4, 4), (16, 16))
    _png(bundle / "previews/frame_002.png", (255, 255, 255), (16, 16))

    def asset(aid, name, tags):
        return {"id": aid, "kind": "image", "display_name": name,
                "sha256": hashlib.sha256(files[name]).hexdigest(),
                "paths": [f"media/{name}"],
                "probe": {"width": 32, "height": 32},
                "organization": {"tags": tags}}

    doc = {
        "format": "yourcut.project", "schema_version": 1,
        "project_id": "yc_demo", "name": "Démo", "revision": 3,
        "settings": {"width": 1920, "height": 1080,
                     "fps": {"num": 25, "den": 1}},
        "assets": [
            asset("asset_rouge", "rouge.png", ["personne:Léa"]),
            asset("asset_orange", "orange.png", ["personne:Marc"]),
            asset("asset_bleu", "bleu.png", ["personne:lea", "plage"]),
        ],
        "timelines": [{"id": "tl_main", "name": "Principal",
                       "clips": []}],
        "captions": [{
            "id": "cap_fr", "language": "fr", "name": "FR",
            "cues": [
                {"id": "cue_1", "start_ticks": TPS,
                 "end_ticks": 2 * TPS,
                 "text": "Bonjour le monde entier"},
                {"id": "cue_2", "start_ticks": 3 * TPS,
                 "end_ticks": 4 * TPS,
                 "text": "On part à la plage"},
            ]}],
        "history": {"head": None, "operations": []},
    }
    (bundle / "yourcut.json").write_text(
        json.dumps(doc), encoding="utf-8")
    return bundle


class LotWave2Y01LocalSearchTest(unittest.TestCase):
    def setUp(self):
        self.root = tempfile.mkdtemp(prefix="yc-wave2-y01-")
        make_bundle(self.root)
        self.srv = McpServer(self.root, scopes=[
            "quantum:yourcut:read", "quantum:yourcut:write"])
        self.srv.handle({"jsonrpc": "2.0", "id": 0,
                         "method": "initialize",
                         "params": {"protocolVersion": "2025-06-18"}})
        self.addCleanup(self.srv.close)

    def call(self, local_search):
        started = time.perf_counter()
        r = self.srv.handle({
            "jsonrpc": "2.0", "id": 2, "method": "tools/call",
            "params": {"name": "yourcut.asset_list",
                       "arguments": {"project_id": "yc_demo",
                                     "local_search": local_search}}})
        self.elapsed = time.perf_counter() - started
        return r["result"]["structuredContent"]

    def test_92_personne_etiquettes_manuelles(self):
        lst = self.srv.handle({"jsonrpc": "2.0", "id": 1,
                               "method": "tools/list", "params": {}})
        self.assertEqual(len(lst["result"]["tools"]), 169)
        out = self.call({"person": "LÉA"})
        self.assertNotIn("error", out, out)
        ids = [a["id"] for a in out["assets"]]
        self.assertEqual(sorted(ids), ["asset_bleu", "asset_rouge"])
        info = out["local_search"]["person"]
        self.assertEqual(info["id_matrice"], 92)
        self.assertEqual(info["basis"], "manual_consented_tag")
        self.assertFalse(info["facial_recognition"])
        self.assertLess(self.elapsed, 5)

    def test_93_visuel_histogramme_mesure(self):
        out = self.call({"visual_reference_asset_id": "asset_rouge",
                         "visual_min_similarity": 0.3})
        self.assertNotIn("error", out, out)
        ids = [a["id"] for a in out["assets"]]
        # Orange proche du rouge, bleu écarté, référence exclue.
        self.assertEqual(ids, ["asset_orange"])
        sim = out["assets"][0]["visual_similarity"]
        self.assertGreaterEqual(sim, 0.3)
        self.assertLess(sim, 1.0)
        info = out["local_search"]["visual"]
        self.assertEqual(info["id_matrice"], 93)
        self.assertEqual(info["method"], "rgb_histogram_4x4x4")
        self.assertFalse(info["semantic_ai_model"])

    def test_94_mots_prononces_cues(self):
        out = self.call({"spoken_words": "bonjour monde"})
        self.assertNotIn("error", out, out)
        hits = out["local_search"]["spoken"]["hits"]
        self.assertEqual(len(hits), 1)
        self.assertEqual(hits[0]["cue_id"], "cue_1")
        self.assertEqual(hits[0]["start_ms"], 1000)
        self.assertEqual(hits[0]["end_ms"], 2000)
        self.assertEqual(out["local_search"]["spoken"]["id_matrice"], 94)

    def test_95_coupures_scene_apercus(self):
        out = self.call({"scene_threshold": 0.35})
        self.assertNotIn("error", out, out)
        scene = out["local_search"]["scene"]
        self.assertEqual(scene["id_matrice"], 95)
        self.assertEqual(scene["frames_measured"], 3)
        cuts = scene["cuts"]
        self.assertEqual(len(cuts), 1)
        self.assertEqual(cuts[0]["frame_index"], 2)
        self.assertGreater(cuts[0]["mean_abs_diff"], 0.9)

    def test_refus_bornes(self):
        bad = [
            {"person": ""},
            {"person": "x" * 81},
            {"visual_reference_asset_id": "asset_absent"},
            {"visual_min_similarity": 2},
            {"spoken_words": "  "},
            {"scene_threshold": -1},
            {"scene_threshold": 1.5},
            {"inconnu": True},
            {},
        ]
        for payload in bad:
            r = self.call(payload)
            self.assertEqual(r["error"]["code"], "invalid_argument",
                             f"{payload}: {r}")


if __name__ == "__main__":
    unittest.main()
