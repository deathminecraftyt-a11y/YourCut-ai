#!/usr/bin/env python3
"""Preuve montage complet IA YourCut (2026-12-22), 100 % local.

Chaîne réelle, aucun raccourci bundle : médias synthétiques générés,
dépôt CLI `yourcut import deposit`, analyse musique CLI, serveur MCP
local stdio (sous-processus JSON-RPC), plans approuvés par le canal
humain CLI `yourcut.mcp.approve` (simulé ici, étiqueté comme tel),
import/coupes/transitions/titres/keyframes/captions/effets Short
(shake/punch/velocity/reframe_fill)/ducking mesuré puis réimporté et
posé en piste, rendu approuvé, QA, exports OTIO/SRT, aperçu
avant/après, reframe fond flou CLI séparé. Rien n'est publié.

Usage : python3 docs/montage-complet-ia-2026-12-22/preuve.py [sortie]
Sortie par défaut : ce dossier (vidéo, frames, rapport.json) ;
travail confiné dans un dossier temporaire sauf YOURCUT_PREUVE_ROOT.
"""
import hashlib
import json
import math
import os
import random
import shutil
import subprocess
import sys
import tempfile
import time
import wave
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
OUT = Path(sys.argv[1]).resolve() if len(sys.argv) > 1 else Path(__file__).parent
REPORT = {"schema": "yourcut.montage-complet-preuve/1", "steps": [],
          "missing": [], "unverified": []}


def step(name, **data):
    REPORT["steps"].append({"step": name, **data})
    print(f"[{name}] {json.dumps(data, ensure_ascii=False)[:300]}", flush=True)


def run(cmd, **kw):
    proc = subprocess.run(cmd, capture_output=True, text=True,
                          encoding="utf-8", cwd=REPO, timeout=600, **kw)
    if proc.returncode != 0:
        raise RuntimeError(f"{cmd[:4]} rc={proc.returncode}: "
                           f"{proc.stdout[-500:]} {proc.stderr[-500:]}")
    return proc


# ---------------------------------------------------------------- médias
def make_media(src: Path):
    src.mkdir(parents=True)
    for name, hue in (("clipA.mp4", 0), ("clipB.mp4", 140)):
        run(["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i",
             "testsrc2=size=640x360:rate=30:duration=4",
             "-vf", f"hue=h={hue},format=yuv420p",
             "-c:v", "libx264", "-preset", "veryfast", "-an",
             str(src / name)])
    sr, dur = 48000, 8.0
    # Musique 120 BPM : kick chaque temps (0,5 s), accent fort / 2 s
    # (drops à 0/2/4/6 s = points de coupe, méthode Nlox).
    music = [0.0] * int(sr * dur)
    rng = random.Random(42)
    for beat in range(16):
        t0, accent = beat * 0.5, beat % 4 == 0
        amp = 0.85 if accent else 0.45
        for i in range(int(sr * 0.28)):
            t = i / sr
            music[int(t0 * sr) + i] += amp * math.exp(-t * 14) * \
                math.sin(2 * math.pi * (120 - 70 * t) * t)
        for i in range(int(sr * 0.05)):  # hat
            t = i / sr
            music[int((t0 + 0.25) * sr) + i] += 0.12 * \
                math.exp(-t * 60) * rng.uniform(-1, 1)
    # Voix synthétique : syllabes harmoniques avec pauses, 0,3-7,7 s.
    voice = [0.0] * int(sr * dur)
    t = 0.3
    while t < 7.4:
        seg = rng.uniform(0.35, 0.6)
        f0 = rng.uniform(120, 170)
        for i in range(int(sr * seg)):
            tt = i / sr
            env = min(1.0, tt * 30, (seg - tt) * 30)
            voice[int(t * sr) + i] = 0.5 * env * (
                math.sin(2 * math.pi * f0 * tt)
                + 0.5 * math.sin(2 * math.pi * 2 * f0 * tt)
                + 0.25 * math.sin(2 * math.pi * 3 * f0 * tt)) / 1.75
        t += seg + rng.uniform(0.15, 0.35)
    for name, samples in (("music.wav", music), ("voice.wav", voice)):
        with wave.open(str(src / name), "wb") as fh:
            fh.setnchannels(1); fh.setsampwidth(2); fh.setframerate(sr)
            fh.writeframes(b"".join(
                int(max(-1, min(1, s)) * 32767).to_bytes(
                    2, "little", signed=True) for s in samples))
    step("media", files=sorted(p.name for p in src.iterdir()))


# ---------------------------------------------------------------- MCP stdio
class Mcp:
    def __init__(self, root: Path):
        env = {**os.environ,
               "YOURCUT_APPROVAL_KEY_FILE": str(root.parent / "device.key")}
        self.proc = subprocess.Popen(
            [sys.executable, "-m", "yourcut.mcp.server", "--root", str(root),
             "--scope", "quantum:yourcut:write"],
            stdin=subprocess.PIPE, stdout=subprocess.PIPE,
            stderr=subprocess.PIPE, text=True, encoding="utf-8",
            cwd=REPO, env=env)
        self.root, self._id = root, 0
        self.rpc("initialize", {"protocolVersion": "2025-06-18",
                                "capabilities": {},
                                "clientInfo": {"name": "preuve-montage",
                                               "version": "1"}})
        tools = self.rpc("tools/list", {})["tools"]
        step("mcp_tools", count=len(tools))

    def rpc(self, method, params):
        self._id += 1
        self.proc.stdin.write(json.dumps(
            {"jsonrpc": "2.0", "id": self._id, "method": method,
             "params": params}) + "\n")
        self.proc.stdin.flush()
        line = self.proc.stdout.readline()
        if not line:
            raise RuntimeError("MCP fermé: " + self.proc.stderr.read()[-800:])
        return json.loads(line)["result"]

    def call(self, name, args, expect_error=False):
        result = self.rpc("tools/call", {"name": name, "arguments": args})
        payload, is_error = result["structuredContent"], result["isError"]
        if is_error and not expect_error:
            raise RuntimeError(f"{name}: {json.dumps(payload)[:600]}")
        return payload, is_error

    def approve(self, request_id):
        """Canal humain CLI (simulé) : hash exact lu dans pending/."""
        pending = json.loads((self.root / ".yourcut-mcp" / "pending"
                              / f"{request_id}.json").read_text("utf-8"))
        digest = pending.get("plan_hash") or pending.get("action_hash")
        run([sys.executable, "-m", "yourcut.mcp.approve", "--root",
             str(self.root), "approve", request_id, "--hash", digest],
            env={**os.environ, "YOURCUT_APPROVAL_KEY_FILE":
                 str(self.root.parent / "device.key")})

    def action(self, name, args):
        """Écriture renforcée : demande -> approbation CLI -> réappel."""
        payload, is_error = self.call(name, args, expect_error=True)
        assert is_error and payload["error"]["code"] == "approval_required", \
            (name, payload)
        rid = payload["error"]["approval_request_id"]
        self.approve(rid)
        payload, _ = self.call(name, {**args, "approval_request_id": rid})
        return payload

    def plan_tool(self, name, project_id, revision, ops, business, key):
        """Plan approuvé : preview -> approbation CLI -> outil métier."""
        preview, _ = self.call("yourcut.plan_preview", {
            "project_id": project_id, "expected_revision": revision,
            "operations": ops, "summary_fr": f"Preuve {name}"})
        self.approve(preview["plan_id"])
        payload, _ = self.call(name, {
            "project_id": project_id, **business,
            "plan_id": preview["plan_id"], "plan_hash": preview["plan_hash"],
            "expected_revision": revision, "idempotency_key": key})
        assert payload["result_revision"] == revision + 1, payload
        return revision + 1, payload

    def revision(self, project_id):
        payload, _ = self.call("yourcut.project_get",
                               {"project_id": project_id})
        return payload["revision"]

    def close(self):
        self.proc.stdin.close()
        self.proc.wait(timeout=30)


def cli_json(*args, root=None):
    cmd = [sys.executable, "-m", "yourcut.cli"]
    if root:
        cmd += ["--root", str(root), "--scope", "quantum:yourcut:write"]
    proc = run(cmd + ["--json", *args])
    return json.loads(proc.stdout)


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    work = Path(os.environ.get("YOURCUT_PREUVE_ROOT")
                or tempfile.mkdtemp(prefix="yourcut-preuve-"))
    root, src = work / "root", work / "src"
    root.mkdir(parents=True, exist_ok=True)
    make_media(src)

    # Analyse musique CLI (méthode Nlox : beats/accents d'abord).
    analysis = cli_json("music", "analyze", str(src / "music.wav"))
    step("music_analyze_cli", bpm=analysis.get("bpm"),
         drop=analysis.get("drop"), accents=analysis.get("accents"))

    mcp = Mcp(root)
    try:
        created = mcp.action("yourcut.project_create", {
            "name": "Preuve montage complet IA", "width": 1080,
            "height": 1920, "fps_num": 30, "fps_den": 1, "language": "fr",
            "expected_revision": 0, "idempotency_key": "preuve-create"})
        pid = created["project_id"]
        rev = mcp.revision(pid)
        step("project_create", project_id=pid, revision=rev)

        assets = {}
        for fname in ("clipA.mp4", "clipB.mp4", "voice.wav", "music.wav"):
            dep = cli_json("import", "deposit", str(src / fname),
                           "--project-id", pid, root=root)
            imported = mcp.action("yourcut.asset_import", {
                "project_id": pid, "asset_id": dep["asset_id"],
                "kind": dep["kind"], "sha256": dep["sha256"],
                "expected_revision": rev,
                "idempotency_key": f"preuve-import-{fname}"})
            assets[fname] = dep["asset_id"]
            rev = mcp.revision(pid)
            step("import", file=fname, asset_id=dep["asset_id"],
                 kind=dep["kind"], revision=rev)

        analysed, _ = mcp.call("yourcut.music_analyze", {
            "project_id": pid, "asset_id": assets["music.wav"]})
        step("music_analyze_mcp", bpm=analysed.get("bpm"),
             drop=analysed.get("drop"))

        # Captions auto : refus honnête attendu sans faster-whisper.
        payload, is_error = mcp.call("yourcut.captions_generate", {
            "project_id": pid, "asset_id": assets["voice.wav"],
            "expected_revision": rev, "idempotency_key": "preuve-capgen"},
            expect_error=True)
        step("captions_generate", is_error=is_error,
             code=(payload.get("error") or {}).get("code"))
        if is_error:
            REPORT["missing"].append(
                "captions_generate: " + str(
                    (payload.get("error") or {}).get("message", ""))[:200])

        def clip(cid, track, asset, start, dur, source_in=0):
            return {"op": "clip.add", "params": {
                "clip_id": cid, "track_id": track, "asset_id": asset,
                "start_ms": start, "duration_ms": dur,
                "source_in_ms": source_in}}

        # Coupes sur les accents 0/2/4/6 s ; voix + musique en pistes A.
        ops = [clip("clip_1", "V1", assets["clipA.mp4"], 0, 2000),
               clip("clip_2", "V1", assets["clipB.mp4"], 2000, 2000),
               clip("clip_3", "V1", assets["clipA.mp4"], 4000, 2000, 2000),
               clip("clip_4", "V1", assets["clipB.mp4"], 6000, 2000, 2000),
               clip("voice_1", "A1", assets["voice.wav"], 0, 8000),
               clip("music_1", "A2", assets["music.wav"], 0, 8000)]
        rev, _ = mcp.plan_tool(
            "yourcut.timeline_apply_operations", pid, rev, ops,
            {"operations": ops}, "preuve-clips")
        step("clips_add", revision=rev, clips=6)

        # Coupe franche au temps 1 s (clip_split) + trim/move prouvés
        # sur le second morceau (aller-retour sans trou).
        rev, _ = mcp.plan_tool(
            "yourcut.clip_split", pid, rev,
            [{"op": "clip.split", "params": {
                "clip_id": "clip_1", "new_clip_id": "clip_1b",
                "at_ms": 1000}}],
            {"clip_id": "clip_1", "new_clip_id": "clip_1b", "at_ms": 1000},
            "preuve-split")
        rev, _ = mcp.plan_tool(
            "yourcut.clip_trim", pid, rev,
            [{"op": "clip.trim", "params": {
                "clip_id": "clip_1b", "source_in_ms": 1100}}],
            {"clip_id": "clip_1b", "source_in_ms": 1100}, "preuve-trim")
        step("cut_split_trim", revision=rev)

        # Effets Short posés par plan IA (kinds débloqués 2026-12-22) :
        # reframe_fill partout (16:9 -> 9:16 plein cadre), zoom keyframé
        # clip_1, punch clip_2, shake au drop clip_3, velocity clip_4.
        def fx(eid, cid, kind, intensity):
            return {"op": "effect.add", "params": {
                "effect_id": eid, "clip_id": cid, "effect_kind": kind,
                "intensity": intensity}}
        ops = [fx(f"fx_reframe_{c}", c, "reframe_fill", 1.0)
               for c in ("clip_1", "clip_1b", "clip_2", "clip_3", "clip_4")]
        ops += [fx("fx_zoom", "clip_1", "zoom", 0.4),
                fx("fx_punch", "clip_2", "punch_zoom", 0.7),
                fx("fx_shake", "clip_3", "shake", 0.35),
                fx("fx_velocity", "clip_4", "velocity_curve", 0.5),
                fx("fx_flash", "clip_3", "flash", 0.5)]
        rev, _ = mcp.plan_tool("yourcut.timeline_apply_operations", pid, rev,
                               ops, {"operations": ops}, "preuve-effets")
        step("effects", revision=rev, kinds=sorted(
            {o["params"]["effect_kind"] for o in ops}))

        # Keyframes scale modérés (tête entière : 1,00 -> 1,15).
        for at, value, key in ((0, 1.0, "preuve-kf0"),
                               (1000, 1.15, "preuve-kf1")):
            rev, _ = mcp.plan_tool(
                "yourcut.keyframe_set", pid, rev,
                [{"op": "keyframe.set", "params": {
                    "effect_id": "fx_zoom", "clip_id": "clip_1",
                    "property": "scale", "at_ms": at, "value": value}}],
                {"effect_id": "fx_zoom", "clip_id": "clip_1",
                 "property": "scale", "at_ms": at, "value": value}, key)
        step("keyframes", revision=rev)

        # Transitions xfade aux accents.
        for tid, a, b, kind, extra in (
                ("tr_1", "clip_1b", "clip_2", "crossfade", {}),
                ("tr_2", "clip_2", "clip_3", "wipe",
                 {"direction": "left"}),
                ("tr_3", "clip_3", "clip_4", "zoom", {})):
            params = {"transition_id": tid, "from_clip_id": a,
                      "to_clip_id": b, "transition_kind": kind,
                      "duration_ms": 300, **extra}
            business = {"transition_id": tid, "clip_id": a,
                        "next_clip_id": b, "transition_kind": kind,
                        "duration_ms": 300, **extra}
            rev, _ = mcp.plan_tool(
                "yourcut.transition_set", pid, rev,
                [{"op": "transition.set", "params": params}], business,
                f"preuve-{tid}")
        step("transitions", revision=rev)

        # Titre lower-third + captions manuelles (zone sûre, 2-3 mots).
        rev, _ = mcp.plan_tool(
            "yourcut.text_update", pid, rev,
            [{"op": "text.set", "params": {
                "text_id": "txt_1", "track_id": "T1", "start_ms": 0,
                "end_ms": 2000, "text": "Montage complet IA",
                "template_id": "lower-third-royal-glass",
                "position": "lower_third"}}],
            {"action": "set", "text_id": "txt_1", "track_id": "T1",
             "start_ms": 0, "end_ms": 2000, "text": "Montage complet IA",
             "template_id": "lower-third-royal-glass",
             "position": "lower_third"}, "preuve-titre")
        cues = [(300, 1800, "COUPES SUR LES BEATS"),
                (2100, 3800, "TRANSITIONS XFADE"),
                (4100, 5800, "SHAKE AU DROP"),
                (6100, 7700, "DUCKING MESURE")]
        ops = [{"op": "caption.set", "params": {
            "caption_id": f"cap_{i}", "start_ms": s, "end_ms": e,
            "text": text}} for i, (s, e, text) in enumerate(cues, 1)]
        rev, _ = mcp.plan_tool("yourcut.timeline_apply_operations", pid, rev,
                               ops, {"operations": ops}, "preuve-captions")
        step("title_captions", revision=rev, cues=len(cues))

        # Gain musique sous la voix, puis ducking sidechain mesuré.
        rev, _ = mcp.plan_tool(
            "yourcut.audio_mix_update", pid, rev,
            [{"op": "audio.set_gain", "params": {
                "clip_id": "music_1", "gain_db": -14}}],
            {"clip_id": "music_1", "gain_db": -14}, "preuve-gain")
        ducked = mcp.action("yourcut.audio_ducking_create", {
            "project_id": pid, "voice_asset_id": assets["voice.wav"],
            "music_asset_id": assets["music.wav"],
            "expected_revision": rev, "idempotency_key": "preuve-ducking"})
        rev = mcp.revision(pid)
        step("ducking", revision=rev, artifact=ducked.get("artifact"),
             measurements=ducked.get("measurements"))

        # Réimport du mix ducké (dépôt utilisateur) et pose en piste A1
        # à la place voix+musique : le rendu final porte le ducking.
        bundle = next(root.glob("*.yourcut"))
        wav = sorted((bundle / "exports").glob("*.wav"),
                     key=lambda p: p.stat().st_mtime)[-1]
        dep = cli_json("import", "deposit", str(wav),
                       "--project-id", pid, root=root)
        mcp.action("yourcut.asset_import", {
            "project_id": pid, "asset_id": dep["asset_id"],
            "kind": dep["kind"], "sha256": dep["sha256"],
            "expected_revision": rev,
            "idempotency_key": "preuve-import-ducked"})
        rev = mcp.revision(pid)
        ops = [{"op": "clip.remove", "params": {"clip_id": "voice_1"}},
               {"op": "clip.remove", "params": {"clip_id": "music_1"}},
               clip("mix_1", "A1", dep["asset_id"], 0, 8000)]
        rev, _ = mcp.plan_tool("yourcut.timeline_apply_operations", pid, rev,
                               ops, {"operations": ops}, "preuve-mix")
        step("ducked_on_timeline", revision=rev, asset_id=dep["asset_id"])

        timeline, _ = mcp.call("yourcut.timeline_get",
                               {"project_id": pid, "limit": 200})
        step("timeline_get", duration_ticks=timeline.get("duration_ticks"),
             clips=timeline.get("total"))
        preview, _ = mcp.call("yourcut.export_preview", {
            "project_id": pid, "preset_id": "yourcut-shorts",
            "width": 1080, "height": 1920, "expected_revision": rev})
        step("export_preview", **{k: preview.get(k) for k in
                                  ("preset_id", "width", "height")})

        started = mcp.action("yourcut.render_create", {
            "project_id": pid, "preset_id": "yourcut-shorts",
            "width": 1080, "height": 1920, "expected_revision": rev,
            "include_before_after": True,
            "idempotency_key": "preuve-render"})
        job_id = started["job_id"]
        deadline = time.time() + 600
        while time.time() < deadline:
            status, _ = mcp.call("yourcut.job_status", {"job_id": job_id})
            if status["status"] in ("succeeded", "failed", "cancelled"):
                break
            time.sleep(0.5)
        assert status["status"] == "succeeded", status
        result = status["result"]
        step("render", job_id=job_id, artifact=result.get("artifact"),
             qa_status=(result.get("qa") or {}).get("status"),
             loudness=(result.get("qa") or {}).get("loudness"),
             bitrate=(result.get("qa") or {}).get("bitrate"),
             transitions=result.get("transitions"),
             before_after=result.get("before_after"),
             warnings=result.get("warnings"),
             unverified=result.get("unverified"))
        REPORT["render"] = result

        render_id = result["artifact"]["render_id"]
        exported = bundle / "exports" / f"{render_id}.mp4"
        final = OUT / "montage-complet-ia.mp4"
        shutil.copyfile(exported, final)
        REPORT["video"] = {
            "file": final.name, "bytes": final.stat().st_size,
            "sha256": hashlib.sha256(final.read_bytes()).hexdigest()}
        for fmt in ("otio", "srt"):
            out = mcp.action("yourcut.export_interchange", {
                "project_id": pid, "format": fmt, "expected_revision": rev,
                "idempotency_key": f"preuve-export-{fmt}"})
            step(f"export_{fmt}", artifact=out.get("artifact"),
                 loss_report=out.get("loss_report"))
        qa, _ = mcp.call("yourcut.qa_report",
                         {"project_id": pid, "render_id": render_id})
        step("qa_report", source=qa.get("source"))
        rel = str(exported.relative_to(root))
        file_qa, is_error = mcp.call("yourcut.qa_file_check", {
            "file": rel, "preset_id": "shorts-1080x1920-30",
            "expected_duration_s": 8.0}, expect_error=True)
        step("qa_file_check", is_error=is_error, report=file_qa)
        for name, args in (("preview_frame", {"project_id": pid}),
                           ("preview_contact_sheet",
                            {"project_id": pid, "limit": 20})):
            payload, is_error = mcp.call(f"yourcut.{name}", args,
                                         expect_error=True)
            step(name, is_error=is_error, payload=payload)
        # Aperçus avant/après copiés tels quels du bundle.
        previews = sorted((bundle / "previews").rglob("*.png")) \
            if (bundle / "previews").exists() else []
        for i, png in enumerate(previews[:8]):
            shutil.copyfile(png, OUT / f"apercu-{i}-{png.name}")
        step("previews_copied", count=min(8, len(previews)),
             total=len(previews))
    finally:
        mcp.close()

    # Reframe fond flou CLI séparé (16:9 -> 9:16) + aperçu avant/après.
    proc = run([sys.executable, "-m", "yourcut.reframe",
                str(src / "clipA.mp4"), str(OUT / "reframe-flou-9x16.mp4"),
                "--mode", "blur", "--width", "540", "--height", "960",
                "--preview", str(OUT / "reframe-avant-apres.png"),
                "--overwrite"])
    step("reframe_cli", report=json.loads(proc.stdout))

    # QA externe chiffrée sur la vidéo finale.
    probe = json.loads(run([
        "ffprobe", "-v", "error", "-show_streams", "-show_format",
        "-of", "json", str(OUT / "montage-complet-ia.mp4")]).stdout)
    loud = run(["ffmpeg", "-hide_banner", "-nostdin", "-i",
                str(OUT / "montage-complet-ia.mp4"), "-vn", "-af",
                "loudnorm=print_format=json", "-f", "null", "-"]).stderr
    REPORT["probe"] = probe
    REPORT["loudnorm_stderr_tail"] = loud[-600:]
    for at in (0.5, 1.9, 2.15, 3.0, 4.15, 5.0, 7.0):
        run(["ffmpeg", "-y", "-v", "error", "-ss", str(at), "-i",
             str(OUT / "montage-complet-ia.mp4"), "-frames:v", "1",
             "-vf", "scale=270:480", str(OUT / f"frame-{at}.png")])
    run(["ffmpeg", "-y", "-v", "error",
         "-i", str(OUT / "frame-0.5.png"), "-i", str(OUT / "frame-2.15.png"),
         "-i", str(OUT / "frame-4.15.png"), "-i", str(OUT / "frame-7.0.png"),
         "-filter_complex", "[0][1][2][3]hstack=inputs=4",
         str(OUT / "planche-frames.png")])
    REPORT["unverified"] = [
        "approbation humaine simulée par le canal CLI local (script)",
        "médias synthétiques, pas un vrai rush ni une vraie voix",
        "appareil réel / GUI non testés", "rien publié"]
    (OUT / "rapport.json").write_text(
        json.dumps(REPORT, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(REPORT["video"], ensure_ascii=False))
    print("OK", OUT / "rapport.json")


if __name__ == "__main__":
    main()
