"""Lot wave50-13 (2026-12-27) — transcription/monitoring MCP réel.

551 monitoring, 561 séparation intervenants, 562 changements de
locuteur, 563 sync transcript, 566 édition texte, 567 montage
transcript, 568 recherche phrase, 573 traduction manuelle.
Un outil ``yourcut.transcript_update`` à opérations, données
fixture dans un bundle réel, approbation humaine simulée par
l'inbox locale comme les lots précédents.
Limites : segments/mots étiquetés fournis (pas d'ASR/diarisation),
monitoring = config persistée (pas d'appareil réel), coupes
ripple appliquées aux sous-titres + plan renvoyé pour la vidéo.
"""
import json
import tempfile
import unittest
from pathlib import Path

from yourcut.core.read_tools import TICKS_PER_SECOND
from yourcut.mcp.agent_loop import ApprovalInbox
from yourcut.mcp.server import McpServer

S = TICKS_PER_SECOND


def _cue(cid, start_ms, end_ms, speaker, words):
    return {"id": cid,
            "start_ticks": round(start_ms / 1000 * S),
            "end_ticks": round(end_ms / 1000 * S),
            "text": " ".join(w[0] for w in words),
            "speaker": speaker,
            "words": [{"text": t,
                       "start_ticks": round(a / 1000 * S),
                       "end_ticks": round(b / 1000 * S)}
                      for t, a, b in words]}


def make_bundle(root):
    bundle = Path(root) / "demo.yourcut"
    bundle.mkdir(parents=True)
    doc = {
        "format": "yourcut.project", "schema_version": 1,
        "project_id": "yc_demo", "name": "Démo", "revision": 3,
        "settings": {"width": 1080, "height": 1920,
                     "fps": {"num": 30, "den": 1}},
        "assets": [],
        "timelines": [{"id": "tl_1", "name": "Principal", "clips": []}],
        "captions": [{"id": "cap_fr", "language": "fr", "cues": [
            _cue("cue_1", 0, 1000, "S1",
                 [("Bonjour", 0, 400), ("le", 400, 600),
                  ("monde", 600, 1000)]),
            _cue("cue_2", 1000, 2000, "S2",
                 [("Bonjour", 1000, 1500), ("Québec", 1500, 2000)]),
            _cue("cue_3", 2000, 3000, "S1",
                 [("Merci", 2000, 2500), ("beaucoup", 2500, 3000)]),
        ]}],
        "history": {"head": None, "operations": []},
    }
    (bundle / "yourcut.json").write_text(
        json.dumps(doc), encoding="utf-8")
    return bundle


class LotWave13TranscriptionTest(unittest.TestCase):
    def setUp(self):
        self.root = tempfile.mkdtemp(prefix="yc-wave13-")
        self.bundle = make_bundle(self.root)
        self.revision = 3
        self.srv = McpServer(self.root, scopes=[
            "quantum:yourcut:read", "quantum:yourcut:write"])
        self.srv.handle({"jsonrpc": "2.0", "id": 0,
                         "method": "initialize",
                         "params": {"protocolVersion": "2025-06-18"}})
        self.addCleanup(self.srv.close)

    def call(self, name, args):
        r = self.srv.handle({"jsonrpc": "2.0", "id": 2,
                             "method": "tools/call",
                             "params": {"name": name,
                                        "arguments": args}})
        return r["result"]["structuredContent"]

    def op(self, operation, key, **args):
        args = {"project_id": "yc_demo", "operation": operation,
                "expected_revision": self.revision,
                "idempotency_key": key, **args}
        first = self.call("yourcut.transcript_update", args)
        err = first.get("error") or {}
        self.assertEqual(err.get("code"), "approval_required",
                         f"{operation}: {first}")
        req = err["approval_request_id"]
        loop = ApprovalInbox(Path(self.root))
        loop.approve(req, expected_hash=loop.pending(
            req)["action_hash"])
        done = self.call("yourcut.transcript_update",
                         {**args, "approval_request_id": req})
        self.assertNotIn("error", done, f"{operation}: {done}")
        self.revision = done["revision"]
        return done

    def test_ids_551_561_562_563_566_567_568_573(self):
        # 568 recherche phrase (accents/casse ignorés), sans mutation.
        found = self.op("search", "w13-search",
                        query="bonjour le monde")
        self.assertEqual(found["matches"][0]["start_ms"], 0)
        self.assertEqual(found["matches"][0]["end_ms"], 1000)
        self.assertEqual(self.op("search", "w13-search2",
                                 query="quebec")
                         ["matches"][0]["start_ms"], 1500)
        self.assertEqual(self.revision, 3)
        # 562 changements de locuteur.
        changes = self.op("speaker_changes", "w13-changes")["changes"]
        self.assertEqual(changes, [
            {"at_s": 1.0, "from": "S1", "to": "S2"},
            {"at_s": 2.0, "from": "S2", "to": "S1"}])
        # 561 séparation : piste par intervenant + temps de parole.
        sep = self.op("speaker_separate", "w13-separate")
        self.assertEqual(sep["speakers"]["S1"]["speaking_s"], 2.0)
        self.assertEqual(sep["speakers"]["S2"]["speaking_s"], 1.0)
        track = self.call("yourcut.captions_get", {
            "project_id": "yc_demo", "track_id": "cap_speaker_S1"})
        self.assertEqual(len(track["tracks"][0]["cues"]), 2)
        # 573 traduction manuelle : piste en, timings inchangés.
        tr = self.op("translate_manual", "w13-translate",
                     target_language="en",
                     translations={"cue_1": "Hello world",
                                   "cue_2": "Hello Quebec"})
        self.assertEqual((tr["track_id"], tr["translated"]),
                         ("cap_en", 2))
        en = self.call("yourcut.captions_get", {
            "project_id": "yc_demo", "language": "en"})
        self.assertEqual(en["tracks"][0]["cues"][0]["text"],
                         "Hello world")
        self.assertEqual(en["tracks"][0]["cues"][0]["start_ticks"], 0)
        # 551 monitoring : config persistée + avertissement larsen.
        mon = self.op("monitoring_configure", "w13-monitoring",
                      output_device="Casque USB",
                      input_device="Micro USB", sample_rate=48000,
                      input_monitoring=True, headphones=False)
        self.assertTrue(any("feedback_risk" in w for w in
                            mon["monitoring"]["warnings"]))
        # 563 sync : +500 ms affine appliqué à la piste fr.
        sync = self.op("transcript_sync", "w13-sync",
                       track_id="cap_fr",
                       anchors=[{"source_ms": 0, "target_ms": 500},
                                {"source_ms": 3000,
                                 "target_ms": 3500}])
        self.assertEqual((sync["scale"], sync["offset_ms"],
                          sync["max_error_ms"]), (1.0, 500.0, 0.0))
        # 566 édition texte : supprimer « le » (indice 1), ripple.
        edit = self.op("text_edit", "w13-text-edit",
                       track_id="cap_fr", delete_word_indices=[1])
        self.assertEqual(edit["removed_ms"], 200)
        self.assertEqual([w["text"] for w in edit["kept_words"]],
                         ["Bonjour", "monde", "Bonjour", "Québec",
                          "Merci", "beaucoup"])
        fr = self.call("yourcut.captions_get", {
            "project_id": "yc_demo", "track_id": "cap_fr"})
        self.assertEqual(fr["tracks"][0]["cues"][0]["text"],
                         "Bonjour monde")
        # 567 montage : garder les 4 premiers mots restants.
        montage = self.op("montage", "w13-montage",
                          track_id="cap_fr",
                          keep_word_indices=[0, 1, 2, 3])
        self.assertEqual(montage["removed_ms"], 1000)
        self.assertEqual(montage["cues_after"], 2)
        # Persistance bundle : 6 écritures, révision 3 -> 9.
        doc = json.loads((self.bundle / "yourcut.json").read_text(
            encoding="utf-8"))
        self.assertEqual(doc["revision"], 9)
        self.assertEqual(
            doc["settings"]["audio_monitoring"]["output"],
            "Casque USB")
        self.assertEqual({t["id"] for t in doc["captions"]},
                         {"cap_fr", "cap_speaker_S1",
                          "cap_speaker_S2", "cap_en"})

    def test_refus_avant_approbation(self):
        # Traduction d'un caption_id inconnu : refus typé, aucune
        # demande d'approbation déposée.
        bad = self.call("yourcut.transcript_update", {
            "project_id": "yc_demo", "operation": "translate_manual",
            "expected_revision": 3, "idempotency_key": "w13-bad",
            "target_language": "en",
            "translations": {"cue_zz": "x"}})
        self.assertEqual(bad["error"]["code"], "invalid_argument")
        # Monitoring sans sortie : refus, jamais deviné.
        bad2 = self.call("yourcut.transcript_update", {
            "project_id": "yc_demo",
            "operation": "monitoring_configure",
            "expected_revision": 3, "idempotency_key": "w13-bad2"})
        self.assertEqual(bad2["error"]["code"], "invalid_argument")


if __name__ == "__main__":
    unittest.main()
