"""Lots médias/timeline 2026-12-27 : preuve par appel MCP réel.

- asset_list étendu : recherche par nom (87) et par date (89),
  orientation détectée (84), hors ligne (110), utilisés/inutilisés
  (111), filtres d'organisation, tris.
- yourcut.media_organize : dossiers (96), collections (97),
  étiquettes (98), favoris (99), notes (100), étoiles (101), tri
  personnalisé (102) — écriture approuvée renforcée, persistée au
  bundle, relue par asset_list, refus typés avant approbation.
- yourcut.timeline_analyze : timecode (181), infos clip (182),
  espaces vides (183), chevauchements (185), hors synchronisation
  audio/vidéo du même média (186).

Serveur local réel (McpServer.handle), aucun réseau.
"""
import json
import tempfile
import unittest
from pathlib import Path

from yourcut.core.read_tools import TICKS_PER_SECOND as S
from yourcut.mcp.agent_loop import ApprovalInbox
from yourcut.mcp.media_tools import MEDIA_ORGANIZE_TOOL_SPECS
from yourcut.mcp.server import McpServer


def make_bundle(root):
    bundle = Path(root) / "demo.yourcut"
    (bundle / "media").mkdir(parents=True)
    (bundle / "media" / "rush.mp4").write_bytes(b"fake-video")
    (bundle / "media" / "photo.jpg").write_bytes(b"fake-photo")
    doc = {
        "format": "yourcut.project", "schema_version": 1,
        "project_id": "yc_demo", "name": "Démo", "revision": 7,
        "settings": {"width": 1080, "height": 1920,
                     "fps": {"num": 30, "den": 1}},
        "assets": [
            {"id": "asset_rush", "kind": "video",
             "display_name": "Rush forêt.mp4",
             "imported_at": "2026-12-20T10:00:00Z",
             "sha256": "a" * 64, "paths": ["media/rush.mp4"],
             "probe": {"width": 1920, "height": 1080,
                       "duration_ticks": 10 * S}},
            {"id": "asset_photo", "kind": "image",
             "display_name": "Portrait studio.jpg",
             "imported_at": "2026-12-25T09:30:00Z",
             "sha256": "b" * 64, "paths": ["media/photo.jpg"],
             "probe": {"width": 1080, "height": 1920}},
            {"id": "asset_perdu", "kind": "audio",
             "display_name": "Voix perdue.wav",
             "imported_at": "2026-11-01T08:00:00Z",
             "sha256": "c" * 64, "paths": ["media/absent.wav"],
             "probe": {"duration_ticks": 5 * S}},
        ],
        "timelines": [{"id": "tl_main", "name": "Principal", "clips": [
            {"id": "clip_v1", "asset": "asset_rush", "track": "V1",
             "start_ticks": 0, "duration_ticks": 3 * S},
            # Espace vide V1 entre 3 s et 5 s, chevauchement 6-7 s.
            {"id": "clip_v2", "asset": "asset_photo", "track": "V1",
             "start_ticks": 5 * S, "duration_ticks": 2 * S},
            {"id": "clip_v3", "asset": "asset_photo", "track": "V1",
             "start_ticks": 6 * S, "duration_ticks": 2 * S},
            # Même média en audio, décalé de 200 ms = hors synchro.
            {"id": "clip_a1", "asset": "asset_rush", "track": "A1",
             "start_ticks": S // 5, "duration_ticks": 3 * S},
        ]}],
        "history": {"head": None, "operations": []},
    }
    (bundle / "yourcut.json").write_text(
        json.dumps(doc), encoding="utf-8")
    return bundle


class MediaToolsTest(unittest.TestCase):
    def setUp(self):
        self.root = tempfile.mkdtemp(prefix="yc-medias-")
        make_bundle(self.root)
        self.srv = McpServer(
            self.root,
            scopes=["quantum:yourcut:read",
                    "quantum:yourcut:write"])
        self.srv.handle({"jsonrpc": "2.0", "id": 0,
                         "method": "initialize",
                         "params": {"protocolVersion": "2025-06-18"}})

    def call(self, name, args):
        r = self.srv.handle({"jsonrpc": "2.0", "id": 2,
                             "method": "tools/call",
                             "params": {"name": name,
                                        "arguments": args}})
        return (r.get("result") or {}).get("structuredContent") or r

    def write(self, name, args, key):
        args = {**args, "idempotency_key": key}
        first = self.call(name, args)
        err = first.get("error") or {}
        self.assertEqual(err.get("code"), "approval_required",
                         f"{name} premier appel: {first}")
        req = err["approval_request_id"]
        loop = ApprovalInbox(Path(self.root))
        loop.approve(req, expected_hash=loop.pending(
            req)["action_hash"])
        done = self.call(name, {**args,
                                "approval_request_id": req})
        self.assertNotIn("error", done, f"{name} réappel: {done}")
        return done

    def asset_ids(self, **args):
        got = self.call("yourcut.asset_list",
                        {"project_id": "yc_demo", **args})
        self.assertNotIn("error", got, got)
        return [a["id"] for a in got["assets"]], got

    def test_tools_list_129_et_descriptions_fr(self):
        lst = self.srv.handle({"jsonrpc": "2.0", "id": 1,
                               "method": "tools/list", "params": {}})
        tools = lst["result"]["tools"]
        self.assertEqual(len(tools), 167)  # 127 + media_organize
        #                                     + timeline_analyze
        names = {t["name"] for t in tools}
        for spec in MEDIA_ORGANIZE_TOOL_SPECS:
            self.assertIn(spec["name"], names)
            for param, schema in spec["inputSchema"][
                    "properties"].items():
                self.assertTrue(
                    schema.get("description"),
                    f"{spec['name']}.{param} sans description FR")

    def test_recherche_nom_date_orientation_hors_ligne_utilises(self):
        ids, got = self.asset_ids(query="foret")  # sans accent
        self.assertEqual(ids, ["asset_rush"])
        self.assertEqual(got["assets"][0]["orientation"], "landscape")
        self.assertTrue(got["assets"][0]["used"])
        self.assertEqual(got["assets"][0]["used_in_clips"], 2)
        self.assertEqual(got["counts"],
                         {"all": 3, "online": 2, "offline": 1,
                          "used": 2, "unused": 1})

        ids, _ = self.asset_ids(imported_after="2026-12-01")
        self.assertEqual(set(ids), {"asset_rush", "asset_photo"})
        ids, _ = self.asset_ids(imported_before="2026-12-01")
        self.assertEqual(ids, ["asset_perdu"])
        ids, _ = self.asset_ids(orientation="portrait")
        self.assertEqual(ids, ["asset_photo"])
        ids, _ = self.asset_ids(online=False)
        self.assertEqual(ids, ["asset_perdu"])
        ids, _ = self.asset_ids(used=False)
        self.assertEqual(ids, ["asset_perdu"])
        ids, _ = self.asset_ids(sort_by="date", sort_order="desc")
        self.assertEqual(ids, ["asset_photo", "asset_rush",
                               "asset_perdu"])
        bad = self.call("yourcut.asset_list",
                        {"project_id": "yc_demo", "sort_by": "poids"})
        self.assertEqual(bad["error"]["code"], "invalid_argument")
        bad = self.call("yourcut.asset_list",
                        {"project_id": "yc_demo",
                         "imported_after": "hier"})
        self.assertEqual(bad["error"]["code"], "invalid_argument")

    def test_media_organize_approuve_persiste_et_filtres(self):
        done = self.write(
            "yourcut.media_organize",
            {"project_id": "yc_demo", "asset_id": "asset_rush",
             "folder": "Rushs", "collections": ["Short forêt"],
             "tags": ["nature", "jour"], "favorite": True,
             "note": "Garder le début", "rating": 5,
             "custom_order": 2, "expected_revision": 7},
            "k-org-1")
        self.assertEqual(done["revision"], 8)
        self.assertEqual(done["organization"]["folder"], "Rushs")
        self.assertEqual(done["organization"]["rating"], 5)

        # Persistance réelle dans le bundle + historique.
        doc = json.loads((Path(self.root) / "demo.yourcut"
                          / "yourcut.json").read_text(
                              encoding="utf-8"))
        self.assertEqual(doc["revision"], 8)
        org = doc["assets"][0]["organization"]
        self.assertEqual(org["collections"], ["Short forêt"])
        self.assertEqual(org["note"], "Garder le début")
        self.assertEqual(len(doc["history"]["operations"]), 1)

        # Filtres asset_list sur l'organisation posée.
        for args in ({"folder": "rushs"},
                     {"collection": "Short forêt"},
                     {"tag": "Nature"}, {"favorite": True},
                     {"min_rating": 4}):
            ids, _ = self.asset_ids(**args)
            self.assertEqual(ids, ["asset_rush"], args)
        ids, _ = self.asset_ids(sort_by="custom")
        self.assertEqual(ids[0], "asset_rush")

        # Refus typés AVANT approbation : révision périmée, étoiles
        # hors bornes, rien à organiser, média inconnu.
        for args, code in (
                ({"expected_revision": 7, "rating": 3},
                 "revision_conflict"),
                ({"expected_revision": 8, "rating": 9},
                 "invalid_argument"),
                ({"expected_revision": 8}, "invalid_argument")):
            refused = self.call(
                "yourcut.media_organize",
                {"project_id": "yc_demo", "asset_id": "asset_rush",
                 "idempotency_key": "k-refus", **args})
            self.assertEqual(refused["error"]["code"], code, refused)
        refused = self.call(
            "yourcut.media_organize",
            {"project_id": "yc_demo", "asset_id": "asset_zzz",
             "rating": 3, "expected_revision": 8,
             "idempotency_key": "k-refus2"})
        self.assertEqual(refused["error"]["code"], "asset_not_found")

    def test_timeline_analyze_timecode_vides_chevauchements_synchro(self):
        got = self.call("yourcut.timeline_analyze",
                        {"project_id": "yc_demo"})
        self.assertNotIn("error", got, got)
        self.assertEqual(got["fps"], 30.0)
        self.assertEqual(got["duration_timecode"], "00:00:08:00")
        clips = {c["clip_id"]: c for c in got["clips"]}
        self.assertEqual(clips["clip_v1"]["start_timecode"],
                         "00:00:00:00")
        self.assertEqual(clips["clip_v2"]["start_timecode"],
                         "00:00:05:00")
        self.assertEqual(clips["clip_v1"]["display_name"],
                         "Rush forêt.mp4")
        between = [g for g in got["gaps"] if g["kind"] == "between"]
        self.assertEqual(len(between), 1)
        self.assertEqual(between[0]["duration_s"], 2.0)
        self.assertEqual(between[0]["after_clip_id"], "clip_v1")
        self.assertEqual(len(got["overlaps"]), 1)
        self.assertEqual(got["overlaps"][0]["overlap_s"], 1.0)
        self.assertEqual(len(got["out_of_sync"]), 1)
        self.assertEqual(got["out_of_sync"][0]["offset_ms"], 200.0)
        # Tolérance large : plus de hors-synchro signalé.
        tolerant = self.call(
            "yourcut.timeline_analyze",
            {"project_id": "yc_demo", "sync_tolerance_ms": 500})
        self.assertEqual(tolerant["out_of_sync"], [])
        bad = self.call("yourcut.timeline_analyze",
                        {"project_id": "yc_demo",
                         "timeline_id": "tl_zzz"})
        self.assertEqual(bad["error"]["code"], "timeline_not_found")


if __name__ == "__main__":
    unittest.main()
