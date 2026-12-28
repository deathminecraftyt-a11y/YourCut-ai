"""Lot wave6 AUDIO-SEP (2026-12-27) — IDs 532-536 + 653.

Séparation locale réelle DSP (non-IA, aucun modèle/cloud) via
``separation_task`` de l'outil existant
``yourcut.audio_dialogue_restore_create`` (0 nouvel outil, 169) :
masque de Wiener mid/side (voix centrée / musique large) pour
532/534/535/653, HPSS + bandes pour 533/536.

Preuve : appel MCP réel (McpServer.handle + approbation signée)
sur mix synthétiques voix+musique et instruments dont la vérité
terrain est connue du test ; SDR (dB) et corrélation avant/après
mesurés sur les WAV publiés relus dans exports/. Promotion bornée
seulement si le gain SDR prouve une séparation réelle ; limites
écrites dans la matrice (pas un moteur IA type Demucs, voix
supposée centrée, instruments = bandes+percussif étiquetés,
SFX = composante percussive expérimentale).
``speaker_identify`` (560) reste un refus moteur séparé.
"""
import hashlib
import json
import shutil
import tempfile
import unittest
import wave
from pathlib import Path

import numpy as np

from yourcut.mcp.agent_loop import ApprovalInbox
from yourcut.mcp.server import McpServer

SR = 32000
T = 6.0


def _write_wav(path, data):
    pcm = np.clip(data, -1, 1)
    with wave.open(str(path), "wb") as out:
        out.setnchannels(data.shape[1] if data.ndim > 1 else 1)
        out.setsampwidth(2)
        out.setframerate(SR)
        out.writeframes((pcm * 32767).astype(np.int16).tobytes())


def _read_wav(path):
    with wave.open(str(path), "rb") as handle:
        ch = handle.getnchannels()
        raw = handle.readframes(handle.getnframes())
    return np.frombuffer(raw, dtype=np.int16).astype(
        np.float64).reshape(-1, ch) / 32768.0


def _sdr(est, ref):
    n = min(len(est), len(ref))
    est, ref = est[:n], ref[:n]
    a = np.sum(est * ref) / max(np.sum(ref * ref), 1e-12)
    err = est - a * ref
    return (10 * np.log10(np.sum((a * ref) ** 2)
                           / max(np.sum(err ** 2), 1e-12)),
            float(np.corrcoef(est, ref)[0, 1]))


def _mix_voix_musique():
    t = np.arange(int(SR * T)) / SR
    f0 = 130 + 40 * np.sin(2 * np.pi * 0.7 * t) \
        + 15 * np.sin(2 * np.pi * 2.3 * t)
    phase = 2 * np.pi * np.cumsum(f0) / SR
    env = np.clip(np.sin(2 * np.pi * 1.8 * t), 0, 1) ** 1.5 \
        * 0.9 + 0.05
    voice = sum((1.0 / k) * np.sin(k * phase + 0.3 * k)
                for k in range(1, 12)) * env
    voice *= 0.5 / np.max(np.abs(voice))

    def pad(notes, phases):
        return sum(np.sin(2 * np.pi * f * t + p)
                   * (0.7 + 0.3 * np.sin(2 * np.pi * 0.23 * t + p))
                   for f, p in zip(notes, phases))
    ml = pad([220, 261.6, 329.6, 440], [0, 1, 2, 3]) \
        + 0.6 * np.sin(2 * np.pi * 55 * t)
    mr = pad([196, 246.9, 293.7, 392], [2, 0.5, 4, 1]) \
        + 0.6 * np.sin(2 * np.pi * 49 * t + 1)
    music = np.stack([ml, mr], axis=1)
    music *= 0.45 / np.max(np.abs(music))
    return voice, music, music + voice[:, None]


def _mix_instruments():
    rng = np.random.default_rng(7)
    t = np.arange(int(SR * T)) / SR
    bass = 0.5 * np.sin(2 * np.pi * 55 * t) \
        + 0.25 * np.sin(2 * np.pi * 110 * t)
    pad = sum(0.18 * np.sin(2 * np.pi * f * t + p)
              for f, p in [(330, 0), (415, 1), (494, 2)])
    lead = 0.3 * np.sin(2 * np.pi
                         * (2600 + 300 * np.sin(2 * np.pi * 0.5 * t))
                         * t) * (0.6 + 0.4 * np.sin(2 * np.pi * 1.1 * t))
    perc = np.zeros_like(t)
    for start in np.arange(0.25, T, 0.5):
        i, n = int(start * SR), int(0.06 * SR)
        perc[i:i + n] += rng.standard_normal(n) \
            * np.exp(-np.arange(n) / (0.012 * SR)) * 0.7
    comps = {"graves_harmonique": bass, "bas_medium_harmonique": pad,
             "aigus_harmonique": lead, "percussif": perc}
    mono = sum(comps.values())
    return comps, np.stack([mono, mono], axis=1)


@unittest.skipUnless(shutil.which("ffmpeg")
                     and shutil.which("ffprobe"),
                     "ffmpeg/ffprobe requis")
class LotWave6AudioSepTest(unittest.TestCase):
    def setUp(self):
        self.root = tempfile.mkdtemp(prefix="yc-wave6-sep-")
        self.addCleanup(shutil.rmtree, self.root, True)
        bundle = Path(self.root) / "demo.yourcut"
        (bundle / "media").mkdir(parents=True)
        self.bundle = bundle
        self.voice, self.music, mix = _mix_voix_musique()
        self.comps, mix_inst = _mix_instruments()
        self.mix = mix
        self.mix_inst = mix_inst[:, 0]
        _write_wav(bundle / "media" / "mix.wav", mix)
        _write_wav(bundle / "media" / "instruments.wav", mix_inst)
        _write_wav(bundle / "media" / "mono.wav",
                   mix.mean(axis=1, keepdims=True))

        def asset(aid, rel):
            return {"id": aid, "kind": "audio",
                    "sha256": hashlib.sha256(
                        (bundle / rel).read_bytes()).hexdigest(),
                    "paths": [rel]}
        doc = {"format": "yourcut.project", "schema_version": 1,
               "project_id": "yc_demo", "name": "Wave6 audiosep",
               "revision": 5,
               "settings": {"width": 1080, "height": 1920},
               "documents": [],
               "assets": [asset("mix_1", "media/mix.wav"),
                          asset("inst_1", "media/instruments.wav"),
                          asset("mono_1", "media/mono.wav")],
               "timelines": [{"id": "tl1", "name": "Principale",
                              "clips": []}],
               "effects": [], "captions": [],
               "history": {"head": None, "operations": []},
               "renders": [], "previews": []}
        (bundle / "yourcut.json").write_text(
            json.dumps(doc), encoding="utf-8")
        self.srv = McpServer(self.root, scopes=[
            "quantum:yourcut:read", "quantum:yourcut:write"])
        self.srv.handle({"jsonrpc": "2.0", "id": 0,
                         "method": "initialize",
                         "params": {"protocolVersion": "2025-06-18"}})
        self.addCleanup(self.srv.close)
        self.n = 0

    def call(self, name, args=None):
        r = self.srv.handle({
            "jsonrpc": "2.0", "id": 2, "method": "tools/call",
            "params": {"name": name, "arguments": args or {}}})
        return r["result"]["structuredContent"]

    def write(self, args, revision=5):
        self.n += 1
        args = {"project_id": "yc_demo",
                "expected_revision": revision,
                "idempotency_key": f"wave6-sep-{self.n}", **args}
        name = "yourcut.audio_dialogue_restore_create"
        first = self.call(name, args)
        err = first.get("error") or {}
        self.assertEqual(err.get("code"), "approval_required",
                         f"premier appel: {first}")
        req = err["approval_request_id"]
        loop = ApprovalInbox(Path(self.root))
        loop.approve(req, expected_hash=loop.pending(
            req)["action_hash"])
        done = self.call(name, {**args,
                                "approval_request_id": req})
        self.assertNotIn("error", done, f"réappel: {done}")
        return done

    def stems(self, done):
        out = {}
        for stem in done["measurements"]["stems"]:
            path = self.bundle / "exports" / (
                stem["artifact_id"] + ".wav")
            self.assertTrue(path.is_file(), path)
            digest = "sha256:" + hashlib.sha256(
                path.read_bytes()).hexdigest()
            self.assertEqual(digest, stem["sha256"])
            out[stem["name"]] = _read_wav(path)
        return out

    def test_aucun_nouvel_outil_et_enum(self):
        listed = self.srv.handle({
            "jsonrpc": "2.0", "id": 1, "method": "tools/list",
            "params": {}})["result"]["tools"]
        self.assertEqual(len(listed), 169)
        spec = next(t for t in listed if t["name"]
                    == "yourcut.audio_dialogue_restore_create")
        enum = spec["inputSchema"]["properties"][
            "separation_task"]["enum"]
        for task in ("separate_voice_music",
                     "separate_instruments", "extract_voice",
                     "extract_music", "extract_sfx",
                     "separate_sources", "speaker_identify"):
            self.assertIn(task, enum)
        prop = spec["inputSchema"]["properties"][
            "register_stems_as_timeline_assets"]
        self.assertEqual(prop["type"], "boolean")
        self.assertIs(prop["default"], False)

    def test_532_534_535_voix_musique_sdr(self):
        done = self.write({"asset_id": "mix_1",
                           "separation_task":
                           "separate_voice_music"})
        m = done["measurements"]
        self.assertEqual(m["matrix_id"], 532)
        self.assertFalse(m["algorithm"]["ai_model"])
        self.assertTrue(m["matrix_promotable"])
        stems = self.stems(done)
        self.assertEqual(set(stems), {"voix", "musique"})
        # Avant : le mix lui-même contre la vérité terrain.
        sdr_mix_v, _ = _sdr(self.mix.mean(axis=1), self.voice)
        sdr_mix_m, _ = _sdr(self.mix[:, 0], self.music[:, 0])
        sdr_v, corr_v = _sdr(stems["voix"].mean(axis=1),
                             self.voice)
        sdr_m, corr_m = _sdr(stems["musique"][:, 0],
                             self.music[:, 0])
        print(f"\n532 voix SDR {sdr_mix_v:.1f}->{sdr_v:.1f} dB "
              f"corr {corr_v:.3f} ; musique {sdr_mix_m:.1f}->"
              f"{sdr_m:.1f} dB corr {corr_m:.3f}")
        self.assertGreaterEqual(sdr_v - sdr_mix_v, 6.0)
        self.assertGreaterEqual(sdr_m - sdr_mix_m, 6.0)
        self.assertGreaterEqual(corr_v, 0.9)
        self.assertGreaterEqual(corr_m, 0.9)
        # Reconstruction : voix + musique = mix (erreur bornée).
        recon = stems["voix"] + stems["musique"]
        err = 10 * np.log10(np.mean((recon - self.mix) ** 2)
                            / np.mean(self.mix ** 2))
        self.assertLess(err, -20.0)
        for task, mid, stem in (("extract_voice", 534, "voix"),
                                ("extract_music", 535, "musique")):
            done = self.write({"asset_id": "mix_1",
                               "separation_task": task})
            self.assertEqual(done["measurements"]["matrix_id"],
                             mid)
            self.assertEqual(set(self.stems(done)), {stem})

    def test_533_instruments_et_536_sfx_sdr(self):
        done = self.write({"asset_id": "inst_1",
                           "separation_task":
                           "separate_instruments"})
        self.assertEqual(done["measurements"]["matrix_id"], 533)
        stems = self.stems(done)
        self.assertEqual(set(stems), set(self.comps))
        for name, ref in self.comps.items():
            sdr_mix, _ = _sdr(self.mix_inst, ref)
            sdr_stem, corr = _sdr(stems[name].mean(axis=1), ref)
            print(f"\n533 {name} SDR {sdr_mix:.1f}->{sdr_stem:.1f}"
                  f" dB corr {corr:.3f}")
            self.assertGreaterEqual(sdr_stem - sdr_mix, 5.0, name)
        done = self.write({"asset_id": "inst_1",
                           "separation_task": "extract_sfx"})
        self.assertEqual(done["measurements"]["matrix_id"], 536)
        sfx = self.stems(done)["effets_percussifs"].mean(axis=1)
        sdr_mix, _ = _sdr(self.mix_inst, self.comps["percussif"])
        sdr_sfx, corr = _sdr(sfx, self.comps["percussif"])
        print(f"\n536 sfx SDR {sdr_mix:.1f}->{sdr_sfx:.1f} dB "
              f"corr {corr:.3f}")
        self.assertGreaterEqual(sdr_sfx - sdr_mix, 8.0)

    def test_653_sources_sdr(self):
        done = self.write({"asset_id": "mix_1",
                           "separation_task": "separate_sources"})
        self.assertEqual(done["measurements"]["matrix_id"], 653)
        stems = self.stems(done)
        self.assertEqual(set(stems), {"centre", "lateral",
                                      "harmonique", "percussif"})
        sdr_mix, _ = _sdr(self.mix.mean(axis=1), self.voice)
        sdr_c, corr_c = _sdr(stems["centre"].mean(axis=1),
                             self.voice)
        print(f"\n653 centre SDR {sdr_mix:.1f}->{sdr_c:.1f} dB "
              f"corr {corr_c:.3f}")
        self.assertGreaterEqual(sdr_c - sdr_mix, 6.0)
        self.assertGreaterEqual(corr_c, 0.9)

    def _doc(self):
        return json.loads((self.bundle / "yourcut.json").read_text(
            encoding="utf-8"))

    def test_stems_assets_timeline_optionnel_defaut_non(self):
        # Défaut (param absent) : comportement inchangé, aucun
        # asset ajouté, révision inchangée.
        done = self.write({"asset_id": "mix_1",
                           "separation_task": "extract_voice"})
        m = done["measurements"]
        self.assertFalse(m["registered_as_timeline_assets"])
        self.assertEqual(m["timeline_asset_ids"], [])
        self.assertIsNone(m["stems"][0]["timeline_asset_id"])
        doc = self._doc()
        self.assertEqual(doc["revision"], 5)
        self.assertEqual(len(doc["assets"]), 3)

    def test_stems_enregistres_assets_timeline_via_mcp(self):
        done = self.write({
            "asset_id": "mix_1",
            "separation_task": "separate_voice_music",
            "register_stems_as_timeline_assets": True})
        m = done["measurements"]
        self.assertTrue(m["registered_as_timeline_assets"])
        # Assets utilisables sur la timeline, aucun clip posé
        # automatiquement (pas de doublon audio surprise).
        self.assertFalse(m["attached_to_timeline"])
        self.assertEqual(done["revision"], 6)
        stem_ids = {s["name"]: s["timeline_asset_id"]
                    for s in m["stems"]}
        self.assertEqual(set(stem_ids), {"voix", "musique"})
        self.assertEqual(sorted(m["timeline_asset_ids"]),
                         sorted(stem_ids.values()))
        doc = self._doc()
        self.assertEqual(doc["revision"], 6)
        self.assertEqual(doc["timelines"][0]["clips"], [])
        by_id = {a["id"]: a for a in doc["assets"]}
        self.assertEqual(len(doc["assets"]), 5)
        for stem in m["stems"]:
            entry = by_id[stem["timeline_asset_id"]]
            self.assertEqual(entry["kind"], "audio")
            self.assertTrue(entry["audio_only"])
            self.assertEqual("sha256:" + entry["sha256"],
                             stem["sha256"])
            rel = entry["paths"][0]
            self.assertTrue(rel.startswith("media/stems/"), rel)
            media = self.bundle / rel
            self.assertTrue(media.is_file(), media)
            self.assertEqual(
                hashlib.sha256(media.read_bytes()).hexdigest(),
                entry["sha256"])
            self.assertEqual(entry["probe"]["stem"], stem["name"])
            self.assertEqual(entry["probe"]["source_asset_id"],
                             "mix_1")
        # Lecture MCP réelle : les stems sont des assets du projet.
        listed = self.call("yourcut.asset_list",
                           {"project_id": "yc_demo"})
        listed_ids = {a["id"] for a in listed["assets"]}
        self.assertTrue(set(stem_ids.values()) <= listed_ids,
                        listed)
        # Réutilisation MCP réelle d'un stem comme asset source
        # (à la nouvelle révision, sans ré-enregistrement).
        again = self.write(
            {"asset_id": stem_ids["voix"],
             "separation_task": "extract_voice"}, revision=6)
        self.assertEqual(again["measurements"]["matrix_id"], 534)
        self.assertFalse(
            again["measurements"]["registered_as_timeline_assets"])
        doc = self._doc()
        self.assertEqual(doc["revision"], 6)
        self.assertEqual(len(doc["assets"]), 5)

    def test_register_stems_refuse_hors_separation(self):
        # restore_dialogue ne produit pas de stems : refus typé
        # avant approbation, rien enregistré.
        got = self.call(
            "yourcut.audio_dialogue_restore_create",
            {"project_id": "yc_demo", "expected_revision": 5,
             "idempotency_key": "wave6-sep-refus-register",
             "asset_id": "mix_1",
             "register_stems_as_timeline_assets": True})
        err = got.get("error") or {}
        self.assertEqual(err.get("code"), "invalid_argument", got)
        self.assertNotIn("approval_request_id", err)
        self.assertEqual(self._doc()["revision"], 5)
        self.assertEqual(len(self._doc()["assets"]), 3)

    def test_refus_honnetes(self):
        # 560 locuteurs : moteur séparé, refus avant approbation.
        got = self.call(
            "yourcut.audio_dialogue_restore_create",
            {"project_id": "yc_demo", "expected_revision": 5,
             "idempotency_key": "wave6-sep-refus-560",
             "asset_id": "mix_1",
             "separation_task": "speaker_identify"})
        err = got.get("error") or {}
        self.assertEqual(err.get("code"), "engine_unavailable", got)
        self.assertNotIn("approval_request_id", err)
        # Mono : extraction centre impossible, refus typé.
        got = self.call(
            "yourcut.audio_dialogue_restore_create",
            {"project_id": "yc_demo", "expected_revision": 5,
             "idempotency_key": "wave6-sep-refus-mono",
             "asset_id": "mono_1",
             "separation_task": "extract_voice"})
        err = got.get("error") or {}
        self.assertEqual(err.get("code"), "stereo_required", got)
        self.assertNotIn("approval_request_id", err)
        # Force hors bornes : refus schéma/validation.
        got = self.call(
            "yourcut.audio_dialogue_restore_create",
            {"project_id": "yc_demo", "expected_revision": 5,
             "idempotency_key": "wave6-sep-refus-force",
             "asset_id": "mix_1",
             "separation_task": "extract_voice",
             "separation_strength": 9.0})
        self.assertIn("error", got)


if __name__ == "__main__":
    unittest.main()
