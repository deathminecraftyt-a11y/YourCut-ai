#!/usr/bin/env python3
"""QA tâche 8b — rendu MCP après clip.split sans replay du début.

Preuve du correctif ``source_in_ticks`` : source synthétique locale
6 s en trois couleurs (rouge 0–2 s, vert 2–4 s, bleu 4–6 s), bundle
amorcé dans `.cache` (import MCP toujours refusé, tâche 8), serveur
MCP local stdio réel, plan ``clip.split`` à 2 s puis 4 s approuvé par
la CLI réelle (hash exact), ``render_create`` approuvé, puis mesure
de la couleur dominante des frames rendues à 1 s / 3 s / 5 s.

Avant le correctif, les segments droits repartaient à
``source_in_ticks = 0`` : frame à 3 s rouge et à 5 s verte (replay).
Attendu après : rouge, vert, bleu — et ``source_in_ticks`` du bundle
à 0 / 2 s / 4 s exactement.

Sorties (défaut `.cache/tache08b-split-source/`) : `preuves.json`,
`rendu-mcp.mp4`, sources et bundle. Code retour 0 si tout passe.
Aucun réseau, rien publié.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import shutil
import subprocess
import sys
import time
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
TPM = 254_016_000  # ticks par milliseconde
W, H, FPS = 540, 960, 30
PROJECT_ID = "yc_tache08b"


def run(cmd, *, timeout=300, check=True):
    proc = subprocess.run(cmd, cwd=REPO, capture_output=True, text=True,
                          encoding="utf-8", errors="replace",
                          timeout=timeout)
    if check and proc.returncode != 0:
        raise RuntimeError(
            f"commande échouée ({proc.returncode}) : {' '.join(cmd[:6])}…\n"
            f"{proc.stderr[-1500:]}")
    return proc


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


class Mcp:
    """Client MCP stdio réel (sous-processus serveur local)."""

    def __init__(self, root: Path):
        self.proc = subprocess.Popen(
            [sys.executable, "-m", "yourcut.mcp.server", "--root",
             str(root), "--scope", "quantum:yourcut:write"],
            cwd=REPO, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
            stderr=subprocess.PIPE, text=True, encoding="utf-8")
        self._id = 0
        self.log = []
        init = self.request("initialize", {
            "protocolVersion": "2025-06-18", "capabilities": {},
            "clientInfo": {"name": "qa-tache08b", "version": "1"}})
        self.server_info = init["result"]["serverInfo"]

    def request(self, method, params):
        self._id += 1
        msg = {"jsonrpc": "2.0", "id": self._id, "method": method,
               "params": params}
        self.proc.stdin.write(json.dumps(msg) + "\n")
        self.proc.stdin.flush()
        line = self.proc.stdout.readline()
        if not line:
            raise RuntimeError("serveur MCP fermé : "
                               + self.proc.stderr.read()[-1000:])
        resp = json.loads(line)
        self.log.append({"method": method, "params": params,
                         "response": resp})
        return resp

    def call(self, name, arguments):
        resp = self.request("tools/call",
                            {"name": name, "arguments": arguments})
        if "error" in resp:
            return {"error": resp["error"]}, True
        result = resp["result"]
        return result["structuredContent"], bool(result["isError"])

    def close(self):
        try:
            self.proc.stdin.close()
            self.proc.wait(timeout=15)
        except Exception:
            self.proc.kill()


def cli_approve(root: Path, ident: str) -> dict:
    pending = json.loads((root / ".yourcut-mcp" / "pending"
                          / f"{ident}.json").read_text(encoding="utf-8"))
    exact = pending.get("plan_hash") or pending["action_hash"]
    proc = run([sys.executable, "-m", "yourcut.mcp.approve", "--root",
                str(root), "approve", ident, "--hash", exact],
               check=False, timeout=120)
    if proc.returncode != 0:
        raise RuntimeError(f"approve CLI échoué : {proc.stderr[-800:]}")
    return {"ident": ident, "hash": exact}


def make_source(path: Path) -> None:
    """Rouge 0–2 s, vert 2–4 s, bleu 4–6 s + sinus 440 Hz."""
    run(["ffmpeg", "-y", "-v", "error",
         "-f", "lavfi", "-i",
         f"color=c=0xFF0000:size={W}x{H}:rate={FPS}:duration=2",
         "-f", "lavfi", "-i",
         f"color=c=0x00C000:size={W}x{H}:rate={FPS}:duration=2",
         "-f", "lavfi", "-i",
         f"color=c=0x0000FF:size={W}x{H}:rate={FPS}:duration=2",
         "-f", "lavfi", "-i", "sine=frequency=440:sample_rate=48000:"
         "duration=6",
         "-filter_complex",
         "[0:v][1:v][2:v]concat=n=3:v=1:a=0[v];[3:a]volume=0.2[a]",
         "-map", "[v]", "-map", "[a]",
         "-c:v", "libx264", "-pix_fmt", "yuv420p", "-r", str(FPS),
         "-c:a", "aac", "-ar", "48000", "-ac", "2", str(path)])


def seed_bundle(root: Path, source: Path) -> Path:
    bundle = root / "split-source.yourcut"
    media = bundle / "media"
    media.mkdir(parents=True)
    dst = media / source.name
    shutil.copy2(source, dst)
    doc = {
        "format": "yourcut.project", "schema_version": 1,
        "project_id": PROJECT_ID, "name": "Split source tâche 8b",
        "revision": 1,
        "parent_revision_hash": "sha256:" + "0" * 64,
        "generator": "scripts/qa-split-source-in.py (tâche 8b)",
        "settings": {"width": W, "height": H,
                     "fps": {"num": FPS, "den": 1},
                     "color": {"working": "rec709", "output": "rec709"},
                     "language": "fr", "export_preset": "yourcut-shorts"},
        "documents": [],
        "assets": [{"id": "asset_plan", "kind": "video",
                    "sha256": sha256(dst),
                    "paths": [f"media/{source.name}"]}],
        "timelines": [{"id": "tl_1", "name": "Principale",
                       "sequence_id": "seq1", "clips": [{
                           "id": "clip_a", "track": "V1",
                           "asset": "asset_plan", "start_ticks": 0,
                           "source_in_ticks": 0,
                           "duration_ticks": 6000 * TPM,
                           "speed": 1, "effects": [], "gain_db": 0}]}],
        "effects": [], "captions": [], "ai_generations": [],
        "history": {"head": None,
                    "journal_path": "history/journal.jsonl"},
        "extensions": {},
    }
    (bundle / "yourcut.json").write_text(
        json.dumps(doc, ensure_ascii=False, indent=2), encoding="utf-8")
    return bundle


def frame_mean_rgb(path: Path, at_s: float) -> dict:
    proc = subprocess.run(
        ["ffmpeg", "-v", "error", "-ss", f"{at_s:.3f}", "-i", str(path),
         "-frames:v", "1", "-vf", "scale=1:1", "-f", "rawvideo",
         "-pix_fmt", "rgb24", "-"],
        cwd=REPO, capture_output=True, timeout=120)
    if proc.returncode != 0 or len(proc.stdout) < 3:
        raise RuntimeError(f"frame {at_s}s illisible : "
                           f"{proc.stderr.decode(errors='replace')[-500:]}")
    r, g, b = proc.stdout[:3]
    dominant = max((("rouge", r), ("vert", g), ("bleu", b)),
                   key=lambda kv: kv[1])[0]
    return {"at_s": at_s, "rgb": [r, g, b], "dominant": dominant}


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--out", default=".cache/tache08b-split-source")
    args = parser.parse_args()
    out = (REPO / args.out).resolve()
    if ".cache" not in out.parts:
        raise SystemExit("--out doit rester sous .cache/")
    if out.exists():
        shutil.rmtree(out)
    (out / "sources").mkdir(parents=True)
    root = out / "bundles"
    root.mkdir()

    source = out / "sources" / "plan-rvb.mp4"
    make_source(source)
    bundle = seed_bundle(root, source)

    preuves = {"source": {"path": str(source.relative_to(REPO)),
                          "sha256": sha256(source)}}
    mcp = Mcp(root)
    try:
        preuves["server_info"] = mcp.server_info
        ops = [
            {"op": "clip.split", "params": {
                "clip_id": "clip_a", "new_clip_id": "clip_a2",
                "at_ms": 2000}},
            {"op": "clip.split", "params": {
                "clip_id": "clip_a2", "new_clip_id": "clip_a3",
                "at_ms": 4000}},
        ]
        preview, err = mcp.call("yourcut.plan_preview", {
            "project_id": PROJECT_ID, "expected_revision": 1,
            "operations": ops,
            "summary_fr": "Tâche 8b : splits à 2 s et 4 s"})
        if err:
            raise RuntimeError(f"plan_preview refusé : {preview}")
        approval = cli_approve(root, preview["plan_id"])
        payload, err = mcp.call("yourcut.timeline_apply_operations", {
            "project_id": PROJECT_ID, "operations": ops,
            "plan_id": preview["plan_id"],
            "plan_hash": preview["plan_hash"], "expected_revision": 1,
            "idempotency_key": "tache08b-split"})
        if err:
            raise RuntimeError(f"apply refusé : {payload}")
        revision = payload["result_revision"]
        preuves["plan"] = {"approval": approval, "apply": payload}

        doc = json.loads((bundle / "yourcut.json").read_text("utf-8"))
        clips = {c["id"]: c for c in doc["timelines"][0]["clips"]}
        source_in_ms = {cid: c["source_in_ticks"] // TPM
                        for cid, c in sorted(clips.items())}
        preuves["bundle"] = {"revision": doc["revision"],
                             "source_in_ms": source_in_ms}
        expected = {"clip_a": 0, "clip_a2": 2000, "clip_a3": 4000}
        if source_in_ms != expected:
            raise RuntimeError(
                f"source_in_ms {source_in_ms} != attendu {expected}")

        # Rendu MCP approuvé (approbation renforcée hors MCP).
        render_args = {"project_id": PROJECT_ID,
                       "preset_id": "yourcut-shorts",
                       "width": W, "height": H,
                       "expected_revision": revision,
                       "idempotency_key": "tache08b-render"}
        payload, err = mcp.call("yourcut.render_create", render_args)
        if not err or payload["error"]["code"] != "approval_required":
            raise RuntimeError(f"render approval_required attendu : "
                               f"{payload}")
        request_id = payload["error"]["approval_request_id"]
        cli_approve(root, request_id)
        payload, err = mcp.call(
            "yourcut.render_create",
            {**render_args, "approval_request_id": request_id})
        if err:
            raise RuntimeError(f"render_create refusé : {payload}")
        job_id = payload["job_id"]
        deadline = time.time() + 240
        while True:
            payload, err = mcp.call("yourcut.job_status",
                                    {"job_id": job_id})
            if err:
                raise RuntimeError(f"job_status : {payload}")
            if payload["status"] in ("succeeded", "failed", "cancelled"):
                break
            if time.time() > deadline:
                raise RuntimeError("job render timeout")
            time.sleep(0.25)
        if payload["status"] != "succeeded":
            raise RuntimeError(f"render MCP échoué : {payload}")
        result = payload["result"]
        artifact = result["artifact"]
        rendu = out / "rendu-mcp.mp4"
        shutil.copy2(bundle / "exports" / f"{artifact['render_id']}.mp4",
                     rendu)
        preuves["render"] = {"job_id": job_id, "artifact": artifact,
                             "qa": result["qa"],
                             "warnings": result.get("warnings"),
                             "sha256": sha256(rendu),
                             "size_bytes": rendu.stat().st_size}
    finally:
        mcp.close()
        (out / "journal-mcp.json").write_text(
            json.dumps(mcp.log, ensure_ascii=False, indent=2),
            encoding="utf-8")

    frames = [frame_mean_rgb(rendu, t) for t in (1.0, 3.0, 5.0)]
    preuves["frames"] = frames
    dominants = [f["dominant"] for f in frames]
    preuves["verdict"] = {
        "dominants_1s_3s_5s": dominants,
        "attendu": ["rouge", "vert", "bleu"],
        "replay_debut_plan": dominants != ["rouge", "vert", "bleu"],
    }
    (out / "preuves.json").write_text(
        json.dumps(preuves, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(preuves["verdict"], ensure_ascii=False))
    print(f"preuves : {out / 'preuves.json'}")
    return 0 if dominants == ["rouge", "vert", "bleu"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
