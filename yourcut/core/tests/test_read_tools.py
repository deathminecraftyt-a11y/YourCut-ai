"""Tests des 14 outils de lecture yourcut.* sur bundle local synthétique.

Lancer : python3 -m unittest yourcut.core.tests.test_read_tools -v
"""
import hashlib
import json
import tempfile
import unittest
from pathlib import Path

from yourcut.core.read_tools import (
    READ_ANNOTATIONS, ReadToolError, ReadTools, TICKS_PER_SECOND, tool_specs,
)

S = TICKS_PER_SECOND
EXPECTED = [
    "yourcut.project_list", "yourcut.project_get", "yourcut.timeline_get",
    "yourcut.asset_list", "yourcut.asset_probe", "yourcut.effect_catalog",
    "yourcut.transition_catalog", "yourcut.history_list",
    "yourcut.render_status", "yourcut.qa_report", "yourcut.preview_frame",
    "yourcut.preview_contact_sheet", "yourcut.audio_waveform",
    "yourcut.captions_get",
]


def write_json(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data), encoding="utf-8")


def make_bundle(root, dir_name="demo.yourcut", project_id="yc_demo",
                with_qa=True, **over):
    bundle = Path(root) / dir_name
    (bundle / "media").mkdir(parents=True)
    (bundle / "media" / "rush.mp4").write_bytes(b"fake-video-bytes")
    digest = hashlib.sha256(b"fake-video-bytes").hexdigest()
    doc = {
        "format": "yourcut.project", "schema_version": 1,
        "generator": "YourCut AI by Quantum 0.1.0",
        "project_id": project_id, "name": "Démo", "revision": 42,
        "settings": {"width": 1080, "height": 1920,
                     "fps": {"num": 30, "den": 1}},
        "documents": [{"id": "doc_film", "engine": "filmcraft",
                       "path": "documents/main.fcproj",
                       "schema_version": 22, "sha256": "abc"}],
        "assets": [
            {"id": "asset_01", "kind": "video", "sha256": digest,
             "paths": ["media/rush.mp4"],
             "probe": {"duration_ticks": 10 * S, "width": 1920,
                       "height": 1080},
             "rights": {"source": "utilisateur", "consent": True},
             "api_key": "NE-DOIT-PAS-FUITER"},
            {"id": "asset_02", "kind": "audio", "sha256": "0" * 64,
             "paths": ["media/absent.wav"],
             "waveform": {"peaks": [0.1, -0.5, 0.9, -0.2]}},
        ],
        "timelines": [{"id": "tl_main", "name": "Short principal", "clips": [
            {"id": "clip_01", "asset": "asset_01", "track": "V1",
             "start_ticks": 0, "duration_ticks": 3 * S, "effects": []},
            {"id": "clip_02", "asset": "asset_02", "track": "A1",
             "start_ticks": 0, "duration_ticks": 3 * S, "effects": []},
        ]}],
        "effects": [],
        "captions": [{"id": "cap_fr", "language": "fr", "cues": [
            {"id": "cue_01", "start_ticks": 0, "end_ticks": S,
             "text": "Bonjour",
             "words": [{"text": "Bonjour", "start_ticks": 0,
                        "end_ticks": S, "confidence": 0.98}]},
            {"id": "cue_02", "start_ticks": S, "end_ticks": 2 * S,
             "text": "le monde"},
        ]}],
        "history": {"head": "op_2", "operations": [
            {"id": "op_1", "revision_after": 41, "author": "humain"}]},
        "renders": [{"id": "render_1", "status": "done",
                     "preset": "shorts-1080x1920-30"}],
        "previews": [{"id": "art_frame_1s", "kind": "frame",
                      "timeline_id": "tl_main", "at_ticks": S,
                      "sha256": "f" * 64, "media_type": "image/png",
                      "width": 540, "height": 960}],
    }
    doc.update(over)
    write_json(bundle / "yourcut.json", doc)
    (bundle / "history").mkdir(exist_ok=True)
    (bundle / "history" / "journal.jsonl").write_text(
        json.dumps({"id": "op_2", "revision_after": 42, "author": "ia"})
        + "\n" + json.dumps({"id": "op_1", "revision_after": 41}) + "\n",
        encoding="utf-8")
    (bundle / "previews").mkdir(exist_ok=True)
    (bundle / "previews" / "contact_sheet.png").write_bytes(b"\x89PNG-fake")
    if with_qa:
        write_json(bundle / "previews" / "qa" / "qa1.json",
                   {"id": "qa_1", "render_id": "render_1", "status": "warn",
                    "checks": [{"code": "silence", "severity": "ok"}],
                    "unverified": ["Visionnage complet humain"]})
    return bundle


class ReadToolsTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        make_bundle(self.tmp.name)
        make_bundle(self.tmp.name, "autre.yourcut", "yc_autre",
                    name="Autre", with_qa=False, captions=[], renders=[], previews=[])
        self.tools = ReadTools(self.tmp.name)

    def call(self, name, **args):
        return self.tools.call(name, args)

    def assert_code(self, code, name, **args):
        with self.assertRaises(ReadToolError) as ctx:
            self.tools.call(name, args)
        self.assertEqual(ctx.exception.code, code)

    # -- registre / annotations / schémas --------------------------------
    def test_registry_14_readonly_specs(self):
        specs = tool_specs()
        self.assertEqual([s["name"] for s in specs], EXPECTED)
        for spec in specs:
            self.assertEqual(spec["annotations"], READ_ANNOTATIONS, spec)
            self.assertTrue(spec["annotations"]["readOnlyHint"])
            self.assertFalse(spec["annotations"]["destructiveHint"])
            self.assertTrue(spec["annotations"]["idempotentHint"])
            self.assertFalse(spec["annotations"]["openWorldHint"])
            self.assertEqual(spec["scope"], "quantum:yourcut:read")
            schema = spec["inputSchema"]
            self.assertFalse(schema["additionalProperties"])
            for forbidden in ("path", "command", "shell", "url", "filtergraph"):
                self.assertNotIn(forbidden, schema["properties"], spec["name"])
            self.assertIn("outputSchema", spec)

    # -- projets / timeline ------------------------------------------------
    def test_project_list_and_get_no_path_leak(self):
        listed = self.call("yourcut.project_list")
        self.assertEqual(listed["total"], 2)
        self.assertFalse(listed["truncated"])
        page = self.call("yourcut.project_list", limit=1)
        self.assertEqual((len(page["projects"]), page["total"],
                          page["truncated"]), (1, 2, True))
        got = self.call("yourcut.project_get", project_id="yc_demo")
        self.assertEqual(got["revision"], 42)
        self.assertEqual(got["counts"]["assets"], 2)
        self.assertNotIn("path", json.dumps(got))
        self.assert_code("project_not_found", "yourcut.project_get",
                         project_id="yc_absent")

    def test_timeline_get(self):
        tl = self.call("yourcut.timeline_get", project_id="yc_demo")
        self.assertEqual(tl["timeline_id"], "tl_main")
        self.assertEqual(tl["duration_ticks"], 3 * S)
        self.assertEqual(tl["duration_s"], 3.0)
        self.assertEqual(tl["total"], 2)
        # Sections absentes du bundle : listes vides explicites, pas
        # de clés manquantes (l'IA distingue « rien posé » de « aveugle »).
        self.assertEqual(tl["transitions"], [])
        self.assertEqual(tl["effects"], [])
        self.assertEqual(tl["texts"], [])
        self.assertEqual(
            (tl["transitions_total"], tl["effects_total"],
             tl["texts_total"]), (0, 0, 0))
        self.assert_code("timeline_not_found", "yourcut.timeline_get",
                         project_id="yc_demo", timeline_id="tl_absente")

    def test_timeline_get_returns_transitions_effects_texts(self):
        # Lot A FilmCraft P0 : timeline avec transition + effet + texte
        # posés -> timeline_get les renvoie (relecture du montage).
        # Une deuxième timeline prouve le filtrage par timeline.
        make_bundle(
            self.tmp.name, "montage.yourcut", "yc_montage",
            timelines=[
                {"id": "tl_main", "name": "Principal", "clips": [
                    {"id": "clip_a", "asset": "asset_01", "track": "V1",
                     "start_ticks": 0, "duration_ticks": 2 * S,
                     "effects": ["fx_blur"]},
                    {"id": "clip_b", "asset": "asset_01", "track": "V1",
                     "start_ticks": 2 * S, "duration_ticks": 2 * S,
                     "effects": []},
                ]},
                {"id": "tl_autre", "name": "Autre", "clips": [
                    {"id": "clip_x", "asset": "asset_01", "track": "V1",
                     "start_ticks": 0, "duration_ticks": S,
                     "effects": ["fx_autre"]},
                    {"id": "clip_y", "asset": "asset_01", "track": "V1",
                     "start_ticks": S, "duration_ticks": S,
                     "effects": []},
                ]},
            ],
            transitions=[
                {"id": "tr_fondu", "from_clip": "clip_a",
                 "to_clip": "clip_b", "kind": "crossfade",
                 "duration_ticks": S // 2},
                {"id": "tr_autre", "from_clip": "clip_x",
                 "to_clip": "clip_y", "kind": "wipe",
                 "duration_ticks": S // 4, "direction": "left"},
            ],
            effects=[
                {"id": "fx_blur", "clip": "clip_a", "engine": "yourcut",
                 "effect": "blur", "effect_kind": "blur",
                 "intensity": 0.5, "params": {"intensity": 0.5},
                 "path": "/secret/ne-doit-pas-fuiter"},
                {"id": "fx_autre", "clip": "clip_x", "engine": "yourcut",
                 "effect": "blur", "effect_kind": "blur",
                 "intensity": 0.9, "params": {}},
            ],
            texts=[
                {"id": "txt_titre", "track": "T1", "start_ticks": 0,
                 "end_ticks": 2 * S, "text": "Titre",
                 "position": "center"},
            ])
        tl = self.call("yourcut.timeline_get", project_id="yc_montage",
                       timeline_id="tl_main")
        self.assertEqual([t["id"] for t in tl["transitions"]],
                         ["tr_fondu"])
        tr = tl["transitions"][0]
        self.assertEqual(
            (tr["from_clip"], tr["to_clip"], tr["kind"],
             tr["duration_ticks"]),
            ("clip_a", "clip_b", "crossfade", S // 2))
        self.assertEqual([e["id"] for e in tl["effects"]], ["fx_blur"])
        fx = tl["effects"][0]
        self.assertEqual(
            (fx["clip"], fx["effect_kind"], fx["intensity"]),
            ("clip_a", "blur", 0.5))
        self.assertEqual([t["id"] for t in tl["texts"]], ["txt_titre"])
        self.assertEqual(tl["texts"][0]["text"], "Titre")
        self.assertEqual(
            (tl["transitions_total"], tl["effects_total"],
             tl["texts_total"]), (1, 1, 1))
        self.assertFalse(tl["transitions_truncated"])
        self.assertNotIn("ne-doit-pas-fuiter", json.dumps(tl))
        # L'autre timeline voit ses propres transition/effet, pas ceux-ci.
        autre = self.call("yourcut.timeline_get",
                          project_id="yc_montage", timeline_id="tl_autre")
        self.assertEqual([t["id"] for t in autre["transitions"]],
                         ["tr_autre"])
        self.assertEqual([e["id"] for e in autre["effects"]],
                         ["fx_autre"])
        # Spec MCP alignée : la sortie déclare les trois sections.
        spec = next(s for s in tool_specs()
                    if s["name"] == "yourcut.timeline_get")
        props = spec["outputSchema"]["properties"]
        for key, mot_fr in (("transitions", "transitions"),
                            ("effects", "effets"), ("texts", "textes")):
            self.assertIn(key, props)
            self.assertIn(mot_fr, spec["description"])

    def test_timeline_get_offset_et_ordre_effets(self):
        # >limit éléments : la suite doit être atteignable par offset,
        # et les effets sortent en ordre timeline puis empilement.
        clips = [{"id": f"clip_{i}", "asset": "asset_01", "track": "V1",
                  "start_ticks": i * S, "duration_ticks": S,
                  "effects": [f"fx_{i}"]} for i in range(5)]
        # clip_0 porte en plus un empilement à vérifier : fx_z(order 0)
        # avant fx_0(order 1), malgré l'ordre lexicographique inverse.
        clips[0]["effects"] = ["fx_z", "fx_0"]
        effects = [{"id": f"fx_{i}", "clip": f"clip_{i}",
                    "effect_kind": "blur", "intensity": 0.5,
                    "order": 1 if i == 0 else 0} for i in range(5)]
        effects.append({"id": "fx_z", "clip": "clip_0",
                        "effect_kind": "blur", "intensity": 0.5,
                        "order": 0})
        make_bundle(self.tmp.name, "pages.yourcut", "yc_pages",
                    timelines=[{"id": "tl_main", "name": "Pages",
                                "clips": clips}], effects=effects)
        page1 = self.call("yourcut.timeline_get", project_id="yc_pages",
                          limit=2)
        self.assertEqual([c["id"] for c in page1["clips"]],
                         ["clip_0", "clip_1"])
        self.assertEqual((page1["total"], page1["offset"],
                          page1["next_offset"]), (5, 0, 2))
        self.assertEqual([e["id"] for e in page1["effects"]],
                         ["fx_z", "fx_0"])  # empilement, pas lexicographique
        page3 = self.call("yourcut.timeline_get", project_id="yc_pages",
                          limit=2, offset=4)
        self.assertEqual([c["id"] for c in page3["clips"]], ["clip_4"])
        self.assertFalse(page3["truncated"])
        self.assertIsNone(page3["next_offset"])
        # 6 effets au total (fx_z en plus) : offset partagé, la page
        # effets n'a pas la même longueur que la page clips.
        self.assertEqual([e["id"] for e in page3["effects"]],
                         ["fx_3", "fx_4"])
        self.assertIsNone(page3["effects_next_offset"])
        vide = self.call("yourcut.timeline_get", project_id="yc_pages",
                         limit=2, offset=99)
        self.assertEqual((vide["clips"], vide["truncated"],
                          vide["next_offset"]), ([], False, None))
        for bad in (-1, True, "2"):
            self.assert_code("invalid_argument", "yourcut.timeline_get",
                             project_id="yc_pages", offset=bad)
        spec = next(s for s in tool_specs()
                    if s["name"] == "yourcut.timeline_get")
        self.assertIn("offset", spec["inputSchema"]["properties"])
        for key in ("offset", "next_offset", "transitions_next_offset",
                    "effects_next_offset", "texts_next_offset"):
            self.assertIn(key, spec["outputSchema"]["properties"])

    def test_timeline_get_effets_ordre_timeline_pas_lexicographique(self):
        # Cas de repro cycle 2 : clip_b à t=0 (fx_z order 0, fx_a
        # order 1, fx_noorder sans order=500), clip_a à t=10 s (fx_m).
        # L'ancien tri (clip, id) lexicographique donnait l'inverse.
        make_bundle(
            self.tmp.name, "ordre.yourcut", "yc_ordre",
            timelines=[{"id": "tl_main", "name": "Ordre", "clips": [
                {"id": "clip_b", "asset": "asset_01", "track": "V1",
                 "start_ticks": 0, "duration_ticks": S,
                 "effects": ["fx_z", "fx_a", "fx_noorder"]},
                {"id": "clip_a", "asset": "asset_01", "track": "V1",
                 "start_ticks": 10 * S, "duration_ticks": S,
                 "effects": ["fx_m"]},
            ]}],
            effects=[
                {"id": "fx_z", "clip": "clip_b", "effect_kind": "blur",
                 "order": 0},
                {"id": "fx_a", "clip": "clip_b", "effect_kind": "blur",
                 "order": 1},
                {"id": "fx_noorder", "clip": "clip_b",
                 "effect_kind": "blur"},
                {"id": "fx_m", "clip": "clip_a", "effect_kind": "blur",
                 "order": 0},
            ])
        tl = self.call("yourcut.timeline_get", project_id="yc_ordre")
        self.assertEqual([c["id"] for c in tl["clips"]],
                         ["clip_b", "clip_a"])
        self.assertEqual([e["id"] for e in tl["effects"]],
                         ["fx_z", "fx_a", "fx_noorder", "fx_m"])

    def test_timeline_get_plus_de_200_pagine_sans_perte(self):
        # Preuve L6 : 250 clips/effets/textes + 249 transitions, paginés
        # à limit=200 -> union complète, sans doublon ni perte.
        n = 250
        clips = [{"id": f"clip_{i:03d}", "asset": "asset_01",
                  "track": "V1", "start_ticks": i * S,
                  "duration_ticks": S, "effects": [f"fx_{i:03d}"]}
                 for i in range(n)]
        make_bundle(
            self.tmp.name, "dense.yourcut", "yc_dense",
            timelines=[{"id": "tl_main", "name": "Dense",
                        "clips": clips}],
            effects=[{"id": f"fx_{i:03d}", "clip": f"clip_{i:03d}",
                      "effect_kind": "blur", "order": 0}
                     for i in range(n)],
            transitions=[{"id": f"tr_{i:03d}",
                          "from_clip": f"clip_{i:03d}",
                          "to_clip": f"clip_{i + 1:03d}",
                          "kind": "crossfade", "duration_ticks": S // 2}
                         for i in range(n - 1)],
            texts=[{"id": f"txt_{i:03d}", "track": "T1",
                    "start_ticks": i * S, "end_ticks": (i + 1) * S,
                    "text": f"T{i}"} for i in range(n)])
        seen = {"clips": [], "effects": [], "transitions": [],
                "texts": []}
        offset = 0
        while offset is not None:
            page = self.call("yourcut.timeline_get",
                             project_id="yc_dense", limit=200,
                             offset=offset)
            for section in seen:
                seen[section] += [x["id"] for x in page[section]]
            offset = page["next_offset"]
        self.assertEqual(seen["clips"],
                         [f"clip_{i:03d}" for i in range(n)])
        self.assertEqual(seen["effects"],
                         [f"fx_{i:03d}" for i in range(n)])
        self.assertEqual(seen["transitions"],
                         [f"tr_{i:03d}" for i in range(n - 1)])
        self.assertEqual(seen["texts"],
                         [f"txt_{i:03d}" for i in range(n)])

    def test_timeline_get_curseur_principal_sections_inegales(self):
        # Résidu cycle 6 : 2 clips mais 250 effets / 130 textes.
        # Suivre le seul next_offset principal (clips) perdait
        # 150 effets ; il doit vivre jusqu'à épuisement de toutes
        # les sections. clip.effects stocké à l'envers doit sortir
        # en ordre de rendu, id pendant visible en fin.
        make_bundle(
            self.tmp.name, "inegal.yourcut", "yc_inegal",
            timelines=[{"id": "tl_main", "name": "Inégal", "clips": [
                {"id": "clip_0", "asset": "asset_01", "track": "V1",
                 "start_ticks": 0, "duration_ticks": S,
                 "effects": [f"fx_{i:03d}"
                             for i in reversed(range(250))]},
                {"id": "clip_1", "asset": "asset_01", "track": "V1",
                 "start_ticks": S, "duration_ticks": S,
                 "effects": ["fx_absent"]},
            ]}],
            effects=[{"id": f"fx_{i:03d}", "clip": "clip_0",
                      "effect_kind": "blur", "order": i}
                     for i in range(250)],
            transitions=[],
            texts=[{"id": f"txt_{i:03d}", "track": "T1",
                    "start_ticks": i * S, "end_ticks": (i + 1) * S,
                    "text": f"T{i}"} for i in range(130)])
        page1 = self.call("yourcut.timeline_get", project_id="yc_inegal",
                          limit=100)
        self.assertEqual((page1["total"], page1["truncated"],
                          page1["next_offset"]), (2, True, 100))
        self.assertEqual(page1["clips"][0]["effects"][:3],
                         ["fx_000", "fx_001", "fx_002"])
        self.assertEqual(page1["clips"][1]["effects"], ["fx_absent"])
        seen = {"clips": [], "effects": [], "texts": []}
        offset = 0
        while offset is not None:
            page = self.call("yourcut.timeline_get",
                             project_id="yc_inegal", limit=100,
                             offset=offset)
            for section in seen:
                seen[section] += [x["id"] for x in page[section]]
            offset = page["next_offset"]
        self.assertEqual(seen["clips"], ["clip_0", "clip_1"])
        self.assertEqual(seen["effects"],
                         [f"fx_{i:03d}" for i in range(250)])
        self.assertEqual(seen["texts"],
                         [f"txt_{i:03d}" for i in range(130)])

    # -- assets --------------------------------------------------------------
    def test_asset_list_and_probe(self):
        assets = self.call("yourcut.asset_list", project_id="yc_demo")
        by_id = {a["id"]: a for a in assets["assets"]}
        self.assertTrue(by_id["asset_01"]["online"])
        self.assertFalse(by_id["asset_02"]["online"])
        blob = json.dumps(assets)
        self.assertNotIn("rush.mp4", blob)
        self.assertNotIn("NE-DOIT-PAS-FUITER", blob)
        videos = self.call("yourcut.asset_list", project_id="yc_demo",
                           kind="video")
        self.assertEqual(videos["total"], 1)
        probe = self.call("yourcut.asset_probe", project_id="yc_demo",
                          asset_id="asset_01")
        self.assertEqual(probe["probe_status"], "stored")
        self.assertTrue(probe["hash_verified"])
        self.assertEqual(probe["probe"]["width"], 1920)
        offline = self.call("yourcut.asset_probe", project_id="yc_demo",
                            asset_id="asset_02")
        self.assertFalse(offline["online"])
        self.assertIsNone(offline["hash_verified"])
        self.assert_code("asset_not_found", "yourcut.asset_probe",
                         project_id="yc_demo", asset_id="asset_x")

    # -- catalogues ------------------------------------------------------------
    def test_catalogs_builtin_and_bundle_override(self):
        effects = self.call("yourcut.effect_catalog")
        self.assertEqual(effects["source"], "builtin")
        self.assertIn("blur", {e["id"] for e in effects["entries"]})
        transitions = self.call("yourcut.transition_catalog",
                                category="fondu")
        self.assertTrue(all(e["category"] == "fondu"
                            for e in transitions["entries"]))
        self.assertIn("crossfade", {e["id"] for e in transitions["entries"]})
        write_json(Path(self.tmp.name) / "demo.yourcut" / "catalogs"
                   / "effects.json",
                   {"entries": [{"id": "fx_maison", "category": "image",
                                 "params": []}]})
        custom = self.call("yourcut.effect_catalog", project_id="yc_demo")
        self.assertEqual(custom["source"], "bundle")
        self.assertEqual([e["id"] for e in custom["entries"]], ["fx_maison"])

    # -- historique / rendus / QA ---------------------------------------------
    def test_history_merges_journal_dedup(self):
        history = self.call("yourcut.history_list", project_id="yc_demo")
        self.assertEqual(history["head"], "op_2")
        self.assertEqual([op["id"] for op in history["operations"]],
                         ["op_1", "op_2"])
        self.assertEqual(history["total"], 2)

    def test_render_status(self):
        listed = self.call("yourcut.render_status", project_id="yc_demo")
        self.assertEqual(listed["renders"][0]["status"], "done")
        one = self.call("yourcut.render_status", project_id="yc_demo",
                        render_id="render_1")
        self.assertEqual(one["render"]["id"], "render_1")
        none = self.call("yourcut.render_status", project_id="yc_autre")
        self.assertEqual((none["status"], none["total"]), ("none", 0))
        self.assert_code("render_not_found", "yourcut.render_status",
                         project_id="yc_demo", render_id="render_x")

    def test_qa_stored_and_bundle_checks(self):
        stored = self.call("yourcut.qa_report", project_id="yc_demo",
                           render_id="render_1")
        self.assertEqual(stored["source"], "stored")
        self.assertEqual(stored["report"]["status"], "warn")
        self.assert_code("qa_unavailable", "yourcut.qa_report",
                         project_id="yc_demo", render_id="render_x")
        checks = self.call("yourcut.qa_report", project_id="yc_autre")
        self.assertEqual(checks["source"], "bundle_checks")
        self.assertTrue(checks["report"]["unverified"])
        codes = {c["code"] for c in checks["report"]["checks"]}
        self.assertIn("asset_offline", codes)  # asset_02 absent du disque

    # -- aperçus / waveform / captions ------------------------------------------
    def test_previews_refs_only(self):
        frame = self.call("yourcut.preview_frame", project_id="yc_demo",
                          at_ticks=S)
        self.assertTrue(frame["exact"])
        self.assertEqual(frame["preview"]["artifact_id"], "art_frame_1s")
        near = self.call("yourcut.preview_frame", project_id="yc_demo",
                         at_ticks=2 * S)
        self.assertFalse(near["exact"])
        sheet = self.call("yourcut.preview_contact_sheet",
                          project_id="yc_demo")
        self.assertEqual(sheet["contact_sheet"]["kind"], "contact_sheet")
        self.assertTrue(sheet["contact_sheet"]["sha256"])
        self.assertNotIn(self.tmp.name, json.dumps(sheet))
        self.assert_code("preview_unavailable", "yourcut.preview_frame",
                         project_id="yc_autre")

    def test_waveform_downsample_and_unavailable(self):
        wave = self.call("yourcut.audio_waveform", project_id="yc_demo",
                         asset_id="asset_02", buckets=2)
        self.assertEqual(wave["peaks"], [-0.5, 0.9])
        self.assertEqual(wave["total"], 2)
        self.assert_code("waveform_unavailable", "yourcut.audio_waveform",
                         project_id="yc_demo", asset_id="asset_01")

    def test_captions_get(self):
        caps = self.call("yourcut.captions_get", project_id="yc_demo",
                         language="fr", include_words=True)
        self.assertEqual(caps["total"], 2)
        self.assertEqual(caps["tracks"][0]["cues"][0]["text"], "Bonjour")
        self.assertEqual(
            caps["tracks"][0]["cues"][0]["words"][0]["confidence"], 0.98)
        page = self.call("yourcut.captions_get", project_id="yc_demo",
                         limit=1)
        self.assertTrue(page["truncated"])
        self.assert_code("captions_not_found", "yourcut.captions_get",
                         project_id="yc_autre")

    # -- erreurs honnêtes / validation / lecture seule ---------------------------
    def test_not_linked_and_invalid_bundle(self):
        empty = Path(self.tmp.name) / "vide"
        empty.mkdir()
        # Vague 2 : racine existante sans bundle = liste vide,
        # pas « pas lié » ; les autres outils gardent not_linked.
        listing = ReadTools(empty).project_list()
        self.assertEqual(listing["projects"], [])
        self.assertEqual(listing["total"], 0)
        self.assertFalse(listing["truncated"])
        with self.assertRaises(ReadToolError) as ctx:
            ReadTools(empty).project_get({"project_id": "yc_x"})
        self.assertEqual(ctx.exception.code, "yourcut_not_linked")
        with self.assertRaises(ReadToolError) as ctx:
            ReadTools(Path(self.tmp.name) / "absent").project_list()
        self.assertEqual(ctx.exception.code, "yourcut_not_linked")
        bad = Path(self.tmp.name) / "bad.yourcut"
        bad.mkdir()
        (bad / "yourcut.json").write_text('{"format": "autre"}')
        with self.assertRaises(ReadToolError) as ctx:
            ReadTools(bad).project_list()
        self.assertEqual(ctx.exception.code, "invalid_bundle")

    def test_argument_validation(self):
        self.assert_code("unknown_tool", "yourcut.shell")
        self.assert_code("invalid_argument", "yourcut.project_get",
                         project_id="../etc")
        self.assert_code("invalid_argument", "yourcut.project_get",
                         project_id="yc_demo", path="/etc/passwd")
        self.assert_code("invalid_argument", "yourcut.project_list",
                         limit=0)
        self.assert_code("invalid_argument", "yourcut.project_list",
                         limit=True)
        self.assert_code("invalid_argument", "yourcut.preview_frame",
                         project_id="yc_demo", at_ticks=-1)

    def test_read_only_no_file_changed(self):
        before = {
            str(p.relative_to(self.tmp.name)):
                hashlib.sha256(p.read_bytes()).hexdigest()
            for p in Path(self.tmp.name).rglob("*") if p.is_file()
        }
        for name in EXPECTED:
            try:
                self.tools.call(name, {"project_id": "yc_demo"})
            except ReadToolError:
                pass
        after = {
            str(p.relative_to(self.tmp.name)):
                hashlib.sha256(p.read_bytes()).hexdigest()
            for p in Path(self.tmp.name).rglob("*") if p.is_file()
        }
        self.assertEqual(before, after)

    def test_root_is_single_bundle(self):
        tools = ReadTools(Path(self.tmp.name) / "demo.yourcut")
        self.assertEqual(tools.project_list()["total"], 1)


if __name__ == "__main__":
    unittest.main()
