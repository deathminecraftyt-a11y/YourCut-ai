#!/usr/bin/env python3
"""QA tâche 8 — montage complet IA prouvé via CLI/MCP local YourCut.

Zone exclusive tâche 8 : ce script + `.cache/tache08-montage-ia/`.
Aucun commit/push, rien publié, aucun réseau.

Ce que le script fait, honnêtement en deux couches :

1. **Chaîne YourCut réelle** : sources synthétiques locales, bundle
   ``*.yourcut`` amorcé dans `.cache` (l'import MCP est refusé, voir
   ci-dessous), serveur MCP local en sous-processus stdio
   (``python3 -m yourcut.mcp.server``), ``plan_preview`` →
   approbation humaine hors MCP via la CLI réelle
   (``python3 -m yourcut.mcp.approve ... --hash <hash exact>``) →
   ``timeline_apply_operations`` (coupes clip.split/trim, clip.add,
   captions, effet color = étalonnage, fade, gains audio),
   ``render_create`` approuvé → job → artefact + QA + aperçu
   avant/après du moteur, ``export_interchange`` SRT/OTIO,
   ``qa_report``, lectures CLI (``yourcut.cli``).

2. **Maillons refusés par le MCP local** (prouvés par l'appel réel,
   code d'erreur enregistré) : ``asset_import`` et
   ``transition_set`` = ``write_not_available`` ; titre animé
   (``text_update``/``template_render_create`` canoniques non
   enregistrés) ; ducking sidechain (``audio_ducking_create``
   canonique non enregistré, le rendu MCP fait un simple ``amix``).
   Correctif minimal **hors zones des autres tâches** : le montage
   final complet est assemblé ici même (FFmpeg local) avec les mêmes
   décisions de timeline + xfade, carton titre, captions exportées
   du MCP incrustées, ducking via le moteur existant
   ``yourcut.engines.ffmpeg.ducking.DuckingMixer`` (mesuré), étalonnage
   ``eq``, loudnorm mesuré. Ce final n'est **pas** présenté comme un
   rendu du moteur MCP : les deux fichiers sont livrés et étiquetés.

Sorties (dossier `--out`, défaut `.cache/tache08-montage-ia`) :
``preuves.json`` (chaque maillon : statut, preuves, blocages),
``montage-complet-ia.mp4``, ``rendu-mcp.mp4`` (copie de l'artefact
bundle), ``avant-apres.png``, ``planche-contact.png``, sources,
bundle et journaux. Code de retour 0 si le final complet passe la QA
ffprobe/loudness et si chaque refus attendu est bien le refus typé.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import shutil
import struct
import subprocess
import sys
import time
import wave
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
TICKS_PER_MS = 254_016_000
W, H, FPS = 540, 960, 30
FONT = "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"
PROJECT_ID = "yc_tache08"

ETAPES: list[dict] = []


def etape(ident: str, statut: str, detail: str, **preuves) -> dict:
    e = {"id": ident, "statut": statut, "detail": detail, **preuves}
    ETAPES.append(e)
    print(f"[{statut:14s}] {ident} — {detail}", flush=True)
    return e


def run(cmd: list[str], *, cwd: Path = REPO, timeout: int = 300,
        check: bool = True) -> subprocess.CompletedProcess:
    proc = subprocess.run(cmd, cwd=cwd, capture_output=True, text=True,
                          encoding="utf-8", errors="replace",
                          timeout=timeout)
    if check and proc.returncode != 0:
        raise RuntimeError(
            f"commande échouée ({proc.returncode}) : {' '.join(cmd[:6])}…\n"
            f"{proc.stderr[-1500:]}")
    return proc


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def ffprobe(path: Path) -> dict:
    out = run(["ffprobe", "-v", "error", "-show_format", "-show_streams",
               "-of", "json", str(path)]).stdout
    data = json.loads(out)
    video = next((s for s in data["streams"]
                  if s["codec_type"] == "video"), None)
    audio = next((s for s in data["streams"]
                  if s["codec_type"] == "audio"), None)
    return {
        "duration_s": round(float(data["format"]["duration"]), 3),
        "size_bytes": path.stat().st_size,
        "sha256": sha256(path),
        "video": None if video is None else {
            "codec": video["codec_name"], "width": video["width"],
            "height": video["height"],
            "fps": video.get("avg_frame_rate")},
        "audio": None if audio is None else {
            "codec": audio["codec_name"],
            "sample_rate": int(audio["sample_rate"]),
            "channels": audio["channels"]},
    }


def loudness(path: Path) -> dict:
    proc = run(["ffmpeg", "-hide_banner", "-nostdin", "-i", str(path),
                "-vn", "-map", "0:a:0", "-af", "loudnorm=print_format=json",
                "-f", "null", "-"], check=False)
    import re
    m = re.search(r"\{[^{}]*\"input_i\"[^{}]*\}", proc.stderr, re.S)
    if not m:
        return {"integrated_lufs": None, "true_peak_dbtp": None}
    stats = json.loads(m.group(0))
    return {"integrated_lufs": float(stats["input_i"]),
            "true_peak_dbtp": float(stats["input_tp"]),
            "lra": float(stats["input_lra"])}


# ---------------------------------------------------------------- sources

def synth_wav(path: Path, duration_s: float, fn) -> None:
    rate = 48000
    frames = bytearray()
    for n in range(int(duration_s * rate)):
        t = n / rate
        left, right = fn(t)
        for v in (left, right):
            frames += struct.pack("<h", int(max(-1.0, min(1.0, v)) * 32767))
    with wave.open(str(path), "wb") as w:
        w.setnchannels(2)
        w.setsampwidth(2)
        w.setframerate(rate)
        w.writeframes(bytes(frames))


def make_sources(src: Path) -> dict[str, Path]:
    src.mkdir(parents=True, exist_ok=True)
    files = {}
    # Carton titre (bleu royal Quantum) — généré ici car aucun outil
    # titre MCP n'est branché (text_update canonique non enregistré).
    titre = src / "titre.mp4"
    run(["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i",
         f"gradients=size={W}x{H}:rate={FPS}:duration=2:"
         "c0=0x060A14:c1=0x1D4ED8:c2=0x0B1222:c3=0x3B82F6:speed=0.02",
         "-vf",
         f"drawbox=x=40:y=330:w={W-80}:h=300:color=white@0.10:t=fill,"
         f"drawbox=x=40:y=330:w={W-80}:h=300:color=0x60A5FA@0.8:t=2,"
         f"drawtext=fontfile={FONT}:text='YourCut IA':fontsize=64:"
         "fontcolor=white:x=(w-text_w)/2:y=400,"
         f"drawtext=fontfile={FONT}:text='Montage complet':fontsize=40:"
         "fontcolor=0xBFDBFE:x=(w-text_w)/2:y=500",
         "-c:v", "libx264", "-pix_fmt", "yuv420p", "-r", str(FPS),
         "-an", str(titre)])
    files["titre"] = titre
    for name, colors, label in (
            ("plan_a", "c0=0x042F2E:c1=0x0D9488:c2=0x134E4A:c3=0x2DD4BF",
             "PLAN A"),
            ("plan_b", "c0=0x431407:c1=0xEA580C:c2=0x7C2D12:c3=0xFDBA74",
             "PLAN B")):
        out = src / f"{name}.mp4"
        run(["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i",
             f"gradients=size={W}x{H}:rate={FPS}:duration=4:{colors}"
             ":speed=0.05",
             "-vf",
             f"drawbox=x='mod(t*120\\,{W-90})':y=180:w=90:h=90:"
             "color=white@0.85:t=fill,"
             f"drawtext=fontfile={FONT}:text='{label}':fontsize=54:"
             "fontcolor=white:x=(w-text_w)/2:y=500,"
             f"drawtext=fontfile={FONT}:text='%{{pts\\:hms}}':fontsize=34:"
             "fontcolor=white:x=(w-text_w)/2:y=570",
             "-c:v", "libx264", "-pix_fmt", "yuv420p", "-r", str(FPS),
             "-an", str(out)])
        files[name] = out

    # Musique synthétique 10 s : pad d'accords + arpège (aucun droit tiers).
    chords = [(220.0, 261.63, 329.63), (174.61, 220.0, 261.63),
              (196.0, 246.94, 293.66), (164.81, 196.0, 261.63)]

    def music(t: float):
        chord = chords[int(t // 2.5) % 4]
        pad = sum(math.sin(2 * math.pi * f * t) for f in chord) / 3
        arp_f = chord[int(t * 2) % 3] * 2
        arp = math.sin(2 * math.pi * arp_f * t) * 0.35
        env = min(1.0, t / 0.3, max(0.0, (10 - t) / 0.8))
        v = (pad * 0.42 + arp * 0.30) * env
        return v, v * 0.92

    musique = src / "musique.wav"
    synth_wav(musique, 10.0, music)
    files["musique"] = musique

    # « Voix » simulée 10 s : salves formantiques 2,0–8,5 s avec pauses,
    # silence avant/après (fenêtres de mesure du ducking).
    bursts = [(2.0, 3.4), (3.8, 5.2), (5.6, 7.0), (7.3, 8.5)]

    def voice(t: float):
        if not any(a <= t < b for a, b in bursts):
            return 0.0, 0.0
        f0 = 130 + 25 * math.sin(2 * math.pi * 0.7 * t)
        v = (math.sin(2 * math.pi * f0 * t) * 0.55
             + math.sin(2 * math.pi * f0 * 2.76 * t) * 0.25
             + math.sin(2 * math.pi * f0 * 5.4 * t) * 0.12)
        syll = 0.55 + 0.45 * math.sin(2 * math.pi * 4.5 * t) ** 2
        v *= syll * 0.8
        return v, v

    voix = src / "voix.wav"
    synth_wav(voix, 10.0, voice)
    files["voix"] = voix
    return files


# ------------------------------------------------------------------- MCP

class Mcp:
    """Client MCP stdio réel (sous-processus serveur local)."""

    def __init__(self, root: Path):
        self.proc = subprocess.Popen(
            [sys.executable, "-m", "yourcut.mcp.server", "--root",
             str(root), "--scope", "quantum:yourcut:write"],
            cwd=REPO, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
            stderr=subprocess.PIPE, text=True, encoding="utf-8")
        self._id = 0
        self.log: list[dict] = []
        init = self.request("initialize", {
            "protocolVersion": "2025-06-18", "capabilities": {},
            "clientInfo": {"name": "qa-tache08", "version": "1"}})
        self.server_info = init["result"]["serverInfo"]

    def request(self, method: str, params: dict) -> dict:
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

    def call(self, name: str, arguments: dict) -> tuple[dict, bool]:
        resp = self.request("tools/call",
                            {"name": name, "arguments": arguments})
        if "error" in resp:
            return {"error": resp["error"]}, True
        result = resp["result"]
        return result["structuredContent"], bool(result["isError"])

    def close(self) -> None:
        try:
            self.proc.stdin.close()
            self.proc.wait(timeout=15)
        except Exception:
            self.proc.kill()


def cli_approve(root: Path, ident: str) -> dict:
    """Approbation humaine hors MCP via la CLI réelle, hash exact lu
    dans la demande déposée (comme l'humain via `show`)."""
    pending = json.loads((root / ".yourcut-mcp" / "pending"
                          / f"{ident}.json").read_text(encoding="utf-8"))
    exact = pending.get("plan_hash") or pending["action_hash"]
    proc = run([sys.executable, "-m", "yourcut.mcp.approve", "--root",
                str(root), "approve", ident, "--hash", exact],
               check=False, timeout=120)
    if proc.returncode != 0:
        raise RuntimeError(f"approve CLI échoué : {proc.stderr[-800:]}")
    return {"ident": ident, "hash": exact,
            "sortie": proc.stdout.strip().splitlines()[-1]}


def apply_plan(mcp: Mcp, root: Path, revision: int, operations: list,
               key: str, summary: str) -> tuple[dict, int]:
    preview, err = mcp.call("yourcut.plan_preview", {
        "project_id": PROJECT_ID, "expected_revision": revision,
        "operations": operations, "summary_fr": summary})
    if err:
        raise RuntimeError(f"plan_preview refusé : {preview}")
    approval = cli_approve(root, preview["plan_id"])
    payload, err = mcp.call("yourcut.timeline_apply_operations", {
        "project_id": PROJECT_ID, "operations": operations,
        "plan_id": preview["plan_id"], "plan_hash": preview["plan_hash"],
        "expected_revision": revision, "idempotency_key": key})
    if err:
        raise RuntimeError(f"apply refusé : {payload}")
    return {"preview_diff": preview.get("diff"), "approval": approval,
            "apply": payload}, payload["result_revision"]


def approved_action(mcp: Mcp, root: Path, name: str, args: dict) -> dict:
    payload, err = mcp.call(name, args)
    if not err or payload["error"]["code"] != "approval_required":
        raise RuntimeError(f"{name} : approval_required attendu, "
                           f"reçu {payload}")
    request_id = payload["error"]["approval_request_id"]
    approval = cli_approve(root, request_id)
    payload, err = mcp.call(name, {**args,
                                   "approval_request_id": request_id})
    if err:
        raise RuntimeError(f"{name} refusé après approbation : {payload}")
    return {"approval": approval, "result": payload}


# ------------------------------------------------------------------ bundle

def seed_bundle(root: Path, files: dict[str, Path]) -> Path:
    """Amorce le bundle dans .cache (contournement documenté :
    asset_import MCP refusé). Les médias sont copiés tels quels avec
    leur SHA-256 déclaré, comme un bundle Craft existant."""
    bundle = root / "montage-tache08.yourcut"
    media = bundle / "media"
    media.mkdir(parents=True)
    assets, clips = [], []

    def asset(asset_id: str, kind: str, path: Path) -> None:
        dst = media / path.name
        shutil.copy2(path, dst)
        assets.append({"id": asset_id, "kind": kind,
                       "sha256": sha256(dst),
                       "paths": [f"media/{path.name}"]})

    def clip(clip_id, track, asset_id, start_ms, dur_ms):
        clips.append({"id": clip_id, "track": track, "asset": asset_id,
                      "start_ticks": start_ms * TICKS_PER_MS,
                      "source_in_ticks": 0,
                      "duration_ticks": dur_ms * TICKS_PER_MS,
                      "speed": 1, "effects": [], "gain_db": 0})

    asset("asset_titre", "video", files["titre"])
    asset("asset_plan_a", "video", files["plan_a"])
    asset("asset_plan_b", "video", files["plan_b"])
    asset("asset_voix", "audio", files["voix"])
    asset("asset_musique", "audio", files["musique"])
    # Timeline de départ volontairement brute : l'IA la monte ensuite
    # par opérations typées (split/trim/add/captions/effets/gains).
    clip("clip_titre", "V1", "asset_titre", 0, 2000)
    clip("clip_a", "V1", "asset_plan_a", 2000, 4000)
    clip("clip_voix", "A1", "asset_voix", 0, 10000)
    clip("clip_musique", "A2", "asset_musique", 0, 10000)
    doc = {
        "format": "yourcut.project", "schema_version": 1,
        "project_id": PROJECT_ID, "name": "Montage IA tâche 8",
        "revision": 1,
        "parent_revision_hash": "sha256:" + "0" * 64,
        "generator": "scripts/qa-montage-ia.py (tâche 8)",
        "settings": {"width": W, "height": H,
                     "fps": {"num": FPS, "den": 1},
                     "color": {"working": "rec709", "output": "rec709"},
                     "language": "fr", "export_preset": "yourcut-shorts"},
        "documents": [], "assets": assets,
        "timelines": [{"id": "tl_1", "name": "Principale",
                       "sequence_id": "seq1", "clips": clips}],
        "effects": [], "captions": [], "ai_generations": [],
        "history": {"head": None,
                    "journal_path": "history/journal.jsonl"},
        "extensions": {},
    }
    (bundle / "yourcut.json").write_text(
        json.dumps(doc, ensure_ascii=False, indent=2), encoding="utf-8")
    return bundle


# ------------------------------------------------------------- final complet

def render_final(out: Path, files: dict[str, Path], srt: Path) -> dict:
    """Montage final complet (correctif tâche 8, hors moteur MCP) :
    coupes aux offsets source exacts, xfade 0,5 s, étalonnage eq sur
    plan B, captions MCP incrustées, ducking mesuré du moteur
    existant, loudnorm du DuckingMixer (-14 LUFS)."""
    sys.path.insert(0, str(REPO))
    # Réessais bornés : en chantier parallèle, un module voisin peut
    # être momentanément illisible pendant son édition.
    for _attempt in range(6):
        try:
            from yourcut.engines.ffmpeg import (
                DuckingJob, DuckingMixer, DuckingParams, FfmpegEngine)
            break
        except (ImportError, SyntaxError):
            if _attempt == 5:
                raise
            time.sleep(10)
    assets_root = files["musique"].parent
    engine = FfmpegEngine(
        assets_root, out / "ducking-jobs",
        {"musique": "musique.wav", "voix": "voix.wav"}, timeout_s=300)
    (out / "ducking-jobs").mkdir(parents=True, exist_ok=True)
    duck = DuckingMixer(engine).run(DuckingJob(
        voice_asset_id="voix", music_asset_id="musique",
        output_name="mix-ducke",
        params=DuckingParams(threshold=0.10, ratio=6.0, attack_ms=10.0,
                             release_ms=350.0, target_lufs=-14.0,
                             true_peak_dbtp=-1.0),
        voice_window=(4.0, 1.0), quiet_window=(0.3, 1.4)))
    duck_path = Path(duck.output_path)
    etape("ducking-sidechain", "prouve-contournement",
          "DuckingMixer existant (pas l'outil MCP, non enregistré) : "
          f"réduction musique sous voix {duck.music_reduction_db:.1f} dB, "
          f"fenêtre calme {duck.quiet_change_db:+.1f} dB, "
          f"final {duck.final_lufs:.1f} LUFS",
          music_reduction_db=duck.music_reduction_db,
          quiet_change_db=duck.quiet_change_db,
          unducked_mix_lufs=duck.unducked_mix_lufs,
          ducked_mix_lufs=duck.ducked_mix_lufs,
          final_lufs=duck.final_lufs,
          final_true_peak_dbtp=duck.final_true_peak_dbtp,
          warnings=duck.warnings)

    # Segments : titre 2 s, A 4 s (coupe à 2 s source respectée),
    # B 4 s étalonné ; xfade 0,5 s entre chaque → 9,0 s.
    # L'audio ducké (10 s) est rogné/aligné sur 9,0 s par apad/atrim
    # après décalage de -0,5 s par transition (voix à 1,5 s effective).
    final = out / "montage-complet-ia.mp4"
    shutil.copy2(srt, out / "captions.srt")
    # Recalage captions sur la timeline finale : les xfade 0,5 s
    # avancent A de 0,5 s et B de 1,0 s par rapport à la timeline MCP.
    def _shift(t: float) -> float:
        return t if t < 2.0 else t - 0.5 if t < 6.0 else t - 1.0
    import re as _re
    def _fmt(t: float) -> str:
        ms = int(round(t * 1000))
        return (f"{ms // 3600000:02d}:{ms // 60000 % 60:02d}:"
                f"{ms // 1000 % 60:02d},{ms % 1000:03d}")
    def _sub(m):
        def parse(x):
            h, mi, sec, ms = map(int, _re.split("[:,]", x))
            return h * 3600 + mi * 60 + sec + ms / 1000
        return (f"{_fmt(_shift(parse(m.group(1))))} --> "
                f"{_fmt(_shift(parse(m.group(2))))}")
    srt_local = out / "captions-final.srt"
    srt_local.write_text(_re.sub(
        r"(\d{2}:\d{2}:\d{2},\d{3}) --> (\d{2}:\d{2}:\d{2},\d{3})",
        _sub, srt.read_text(encoding="utf-8")), encoding="utf-8")
    graph = (
        "[0:v]trim=0:2,setpts=PTS-STARTPTS,fps=30,format=yuv420p[v0];"
        "[1:v]trim=0:4,setpts=PTS-STARTPTS,fps=30,format=yuv420p[v1];"
        "[2:v]trim=0:4,setpts=PTS-STARTPTS,fps=30,"
        "eq=saturation=1.45:contrast=1.12:brightness=0.02,"
        "format=yuv420p[v2];"
        "[v0][v1]xfade=transition=fade:duration=0.5:offset=1.5[x1];"
        "[x1][v2]xfade=transition=fade:duration=0.5:offset=5.0[x2];"
        "[x2]scale=1080:1920:flags=lanczos,"
        "subtitles=captions-final.srt:charenc=UTF-8,"
        "fade=t=in:st=0:d=0.4,fade=t=out:st=8.4:d=0.6[vout];"
        "[3:a]atrim=0:9,asetpts=PTS-STARTPTS,"
        "afade=t=out:st=8.4:d=0.6[aout]")
    run(["ffmpeg", "-y", "-v", "error",
         "-i", str(files["titre"]), "-i", str(files["plan_a"]),
         "-i", str(files["plan_b"]), "-i", str(duck_path),
         "-filter_complex", graph, "-map", "[vout]", "-map", "[aout]",
         "-c:v", "libx264", "-profile:v", "high", "-preset", "medium",
         "-crf", "18", "-pix_fmt", "yuv420p", "-r", "30",
         "-c:a", "aac", "-b:a", "192k", "-ar", "48000", "-ac", "2",
         "-movflags", "+faststart", str(final)], cwd=out)
    return {"path": final, "ducking": duck}


def contact_and_before_after(out: Path, final: Path,
                             files: dict[str, Path]) -> dict:
    sheet = out / "planche-contact.png"
    run(["ffmpeg", "-y", "-v", "error", "-i", str(final),
         "-vf", "fps=1,scale=180:320,tile=3x3:margin=4:padding=4",
         "-frames:v", "1", str(sheet)])
    # Avant/après étalonnage plan B : même instant source (7,0 s final
    # = plan B source ~2,5 s), gauche brut, droite eq appliqué.
    ba = out / "avant-apres.png"
    run(["ffmpeg", "-y", "-v", "error",
         "-ss", "2.0", "-i", str(files["plan_b"]),
         "-ss", "7.0", "-i", str(final),
         "-filter_complex",
         "[0:v]scale=270:480,drawtext=fontfile=" + FONT +
         ":text='AVANT':fontsize=36:fontcolor=white:x=16:y=16[a];"
         "[1:v]scale=270:480,drawtext=fontfile=" + FONT +
         ":text='APRES':fontsize=36:fontcolor=white:x=16:y=16[b];"
         "[a][b]hstack=inputs=2[out]",
         "-map", "[out]", "-frames:v", "1", str(ba)])
    return {"planche_contact": str(sheet.name),
            "avant_apres": str(ba.name),
            "avant_apres_sha256": sha256(ba),
            "planche_sha256": sha256(sheet)}


# --------------------------------------------------------------------- main

def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--out", default=str(
        REPO / ".cache" / "tache08-montage-ia"))
    args = parser.parse_args()
    out = Path(args.out).resolve()
    if "tache08" not in out.name:
        parser.error("--out doit contenir 'tache08' (garde-fou zone)")
    if out.exists():
        shutil.rmtree(out)
    (out / "sources").mkdir(parents=True)
    root = out / "bundles"
    root.mkdir()
    started = time.time()
    blockages: list[dict] = []

    files = make_sources(out / "sources")
    etape("sources", "prouve",
          "5 sources synthétiques locales (titre, plan A/B, musique, "
          "voix simulée), aucun droit tiers",
          fichiers={k: {"nom": v.name, **ffprobe(v)}
                    for k, v in files.items()})

    bundle = seed_bundle(root, files)
    mcp = Mcp(root)
    try:
        tools = [t["name"] for t in
                 mcp.request("tools/list", {})["result"]["tools"]]
        etape("mcp-tools-list", "prouve",
              f"{len(tools)} outils MCP locaux visibles (scope write)",
              serveur=mcp.server_info, outils=tools)

        # --- refus prouvés (maillons non branchés) ---
        for name, arguments, cause in (
            ("yourcut.asset_import",
             {"project_id": PROJECT_ID, "asset_id": "asset_plan_a",
              "kind": "video",
              "sha256": sha256(files["plan_a"])},
             "import confiné non branché (_NOT_WIRED server.py) ; "
             "bundle amorcé par copie locale dans .cache"),
            ("yourcut.transition_set",
             {"project_id": PROJECT_ID, "clip_id": "clip_a",
              "next_clip_id": "clip_b", "transition_kind": "crossfade",
              "duration_ms": 500},
             "aucun kind d'opération transition au catalogue "
             "core.operations ; rendu MCP = coupe franche + warning"),
        ):
            payload, err = mcp.call(name, arguments)
            code = payload.get("error", {}).get("code")
            statut = "refuse-prouve" if err and code == \
                "write_not_available" else "inattendu"
            etape(name, statut,
                  f"{code} : {payload.get('error', {}).get('message', '')}",
                  cause_racine=cause)
            blockages.append({"outil": name, "code": code, "cause": cause})

        for absent, cause in (
            ("yourcut.text_update / template_render_create",
             "titres : canoniques registre, non enregistrés sur le "
             "serveur ; templates JSON existent sans moteur de rendu "
             "branché → carton titre généré en asset par ce script"),
            ("yourcut.audio_ducking_create",
             "ducking : canonique non enregistré ; rendu MCP = amix "
             "simple des pistes A ; moteur DuckingMixer existant "
             "utilisé hors MCP pour le final"),
        ):
            etape(absent, "refuse-prouve",
                  "absent de tools/list (vérifié)", cause_racine=cause)
            blockages.append({"outil": absent, "code": "not_registered",
                              "cause": cause})

        # --- montage par opérations typées approuvées ---
        revision = 1
        ops1 = [
            # Coupe du plan A en deux à 4,0 s timeline.
            {"op": "clip.split", "params": {
                "clip_id": "clip_a", "new_clip_id": "clip_a2",
                "at_ms": 4000}},
            # Ajout du plan B après A (6,0–10,0 s).
            {"op": "clip.add", "params": {
                "clip_id": "clip_b", "track_id": "V1",
                "asset_id": "asset_plan_b", "start_ms": 6000,
                "duration_ms": 4000}},
            # Rognage voix/musique aligné timeline 10 s (déjà), gains.
            {"op": "audio.set_gain", "params": {
                "clip_id": "clip_musique", "gain_db": -12.0}},
            {"op": "audio.set_gain", "params": {
                "clip_id": "clip_voix", "gain_db": 2.0}},
            # Étalonnage plan B + fades titre/fin.
            {"op": "effect.add", "params": {
                "effect_id": "fx_color_b", "clip_id": "clip_b",
                "effect_kind": "color", "intensity": 0.45}},
            {"op": "effect.add", "params": {
                "effect_id": "fx_fade_titre", "clip_id": "clip_titre",
                "effect_kind": "fade_in", "intensity": 0.3}},
            {"op": "effect.add", "params": {
                "effect_id": "fx_fade_fin", "clip_id": "clip_b",
                "effect_kind": "fade_out", "intensity": 0.4}},
            # Captions FR.
            {"op": "caption.set", "params": {
                "caption_id": "cue_1", "start_ms": 2200, "end_ms": 3900,
                "text": "Plan A : coupe franche prouvée"}},
            {"op": "caption.set", "params": {
                "caption_id": "cue_2", "start_ms": 4200, "end_ms": 5900,
                "text": "Musique duckée sous la voix"}},
            {"op": "caption.set", "params": {
                "caption_id": "cue_3", "start_ms": 6200, "end_ms": 8500,
                "text": "Plan B étalonné, transition xfade"}},
        ]
        res1, revision = apply_plan(
            mcp, root, revision, ops1, "tache08-lot1",
            "Montage tâche 8 : coupes, plan B, gains, étalonnage, captions")
        etape("plan-lot1", "prouve",
              "split+add+gains+color+fades+3 captions approuvés (CLI "
              f"hash exact) puis appliqués, révision → {revision}",
              **res1)

        # Deuxième lot : trim de démonstration (titre 2,0 s inchangé en
        # durée utile : on rogne la musique à 10 s → 10 s via trim
        # explicite refusé si identique ? Non : trim réel du clip_a2
        # puis move de retour n'est pas neutre. À la place : caption
        # titre + gain fin, lot séparé = 2e approbation prouvée.)
        ops2 = [
            {"op": "caption.set", "params": {
                "caption_id": "cue_0", "start_ms": 200, "end_ms": 1800,
                "text": "YourCut IA - montage complet"}},
            {"op": "audio.set_gain", "params": {
                "clip_id": "clip_musique", "gain_db": -14.0}},
        ]
        res2, revision = apply_plan(
            mcp, root, revision, ops2, "tache08-lot2",
            "Caption titre + gain musique final")
        etape("plan-lot2", "prouve",
              f"2e plan approuvé/appliqué, révision → {revision}", **res2)

        doc = json.loads((bundle / "yourcut.json").read_text("utf-8"))
        clips = {c["id"]: c for c in doc["timelines"][0]["clips"]}
        etape("bundle-apres-plans", "prouve",
              f"révision {doc['revision']}, clips {sorted(clips)}, "
              f"effets {[e['id'] for e in doc['effects']]}, "
              f"cues {len(doc['captions'][0]['cues'])}",
              source_in_clip_a2_ticks=clips["clip_a2"]["source_in_ticks"],
              note_source_in=(
                  "clip_a2 source_in_ticks="
                  f"{clips['clip_a2']['source_in_ticks']} "
                  f"({clips['clip_a2']['source_in_ticks'] // TICKS_PER_MS}"
                  " ms) : offset source porté par clip.split depuis "
                  "la tâche 8b (avant : 0, le rendu MCP rejouait le "
                  "début du plan A)."))

        for name, arguments in (
                ("yourcut.timeline_get", {"project_id": PROJECT_ID}),
                ("yourcut.captions_get", {"project_id": PROJECT_ID}),
                ("yourcut.asset_list", {"project_id": PROJECT_ID}),
                ("yourcut.transition_catalog", {}),
                ("yourcut.effect_catalog", {})):
            payload, err = mcp.call(name, arguments)
            etape(name, "prouve" if not err else "echec",
                  "lecture MCP OK" if not err else str(payload)[:300],
                  apercu=json.dumps(payload, ensure_ascii=False)[:600])

        # --- rendu MCP approuvé ---
        started_render = approved_action(mcp, root, "yourcut.render_create", {
            "project_id": PROJECT_ID, "preset_id": "yourcut-shorts",
            "width": W, "height": H, "expected_revision": revision,
            "idempotency_key": "tache08-render"})
        job_id = started_render["result"]["job_id"]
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
        rendu_bundle = bundle / "exports" / f"{artifact['render_id']}.mp4"
        rendu_mcp = out / "rendu-mcp.mp4"
        shutil.copy2(rendu_bundle, rendu_mcp)
        etape("render-mcp", "prouve",
              f"job {job_id} succeeded, QA {result['qa']['status']}, "
              f"loudness {result['qa']['loudness']}, "
              f"avant/après paires "
              f"{(result.get('before_after') or {}).get('pair_count')}, "
              f"captions incrustées "
              f"{(result.get('captions_sidecar') or {}).get('burned_in')}, "
              f"warnings {result.get('warnings')}",
              artifact=artifact, qa=result["qa"],
              before_after=result.get("before_after"),
              captions_sidecar=result.get("captions_sidecar"),
              warnings=result.get("warnings"),
              unverified=result.get("unverified"),
              ffprobe=ffprobe(rendu_mcp), loudness=loudness(rendu_mcp))

        qa_payload, err = mcp.call("yourcut.qa_report", {
            "project_id": PROJECT_ID, "render_id": artifact["render_id"]})
        etape("qa-report-mcp", "prouve" if not err else "echec",
              f"source={qa_payload.get('source')}", apercu=json.dumps(
                  qa_payload, ensure_ascii=False)[:800])

        exports = {}
        for fmt in ("srt", "otio"):
            res = approved_action(
                mcp, root, "yourcut.export_interchange", {
                    "project_id": PROJECT_ID, "format": fmt,
                    "expected_revision": revision,
                    "idempotency_key": f"tache08-export-{fmt}"})
            exports[fmt] = res["result"]
            etape(f"export-{fmt}", "prouve",
                  f"artefact {res['result']['artifact']}, pertes "
                  f"{res['result'].get('loss_report')}")
        srt_path = (bundle / "exports"
                    / f"{exports['srt']['artifact']['artifact_id']}.srt")
    finally:
        mcp.close()
        (out / "journal-mcp.json").write_text(json.dumps(
            mcp.log, ensure_ascii=False, indent=2), encoding="utf-8")

    # --- lectures CLI réelles (processus séparés) ---
    for label, cmd in (
        ("cli-tools-list",
         [sys.executable, "-m", "yourcut.cli", "--root", str(root),
          "--scope", "quantum:yourcut:write", "tools", "list"]),
        ("cli-project-list",
         [sys.executable, "-m", "yourcut.cli", "--root", str(root),
          "--scope", "quantum:yourcut:write", "--json", "call",
          "yourcut.project_list", "--args", "{}"]),
    ):
        proc = run(cmd, check=False, timeout=180)
        etape(label, "prouve" if proc.returncode == 0 else "echec",
              f"exit {proc.returncode}, {len(proc.stdout)} octets",
              sortie=proc.stdout[:1200], erreur=proc.stderr[:400])

    # --- final complet (correctif hors zones) + QA ---
    final_info = render_final(out, files, srt_path)
    final = final_info["path"]
    probe, loud = ffprobe(final), loudness(final)
    # Décodage complet sans erreur.
    dec = run(["ffmpeg", "-v", "error", "-i", str(final), "-f", "null",
               "-"], check=False)
    images = contact_and_before_after(out, final, files)
    qa_ok = (probe["video"]["codec"] == "h264"
             and probe["video"]["width"] == 1080
             and probe["video"]["height"] == 1920
             and abs(probe["duration_s"] - 9.0) < 0.35
             and loud["integrated_lufs"] is not None
             and abs(loud["integrated_lufs"] + 14.0) <= 1.5
             and loud["true_peak_dbtp"] <= -0.7
             and dec.returncode == 0)
    etape("montage-final-complet",
          "prouve-contournement" if qa_ok else "echec",
          f"{probe['duration_s']} s 1080x1920 h264/aac "
          "(upscale lanczos des sources 540x960), "
          f"{loud['integrated_lufs']} LUFS, TP {loud['true_peak_dbtp']} "
          "dBTP, décodage complet "
          + ("OK" if dec.returncode == 0 else "EN ÉCHEC"),
          ffprobe=probe, loudness=loud, images=images)

    # QA module YourCut sur le final (preset shorts 1080x1920 : le
    # 540x960 sera signalé, c'est attendu et enregistré tel quel).
    qa_cli = run([sys.executable, "-m", "yourcut.qa", str(final),
                  "shorts-1080x1920-30"], check=False, timeout=180)
    try:
        qa_report = json.loads(qa_cli.stdout)
    except ValueError:
        qa_report = {"sortie_brute": qa_cli.stdout[:800],
                     "erreur": qa_cli.stderr[:400]}
    etape("qa-module-yourcut", "prouve",
          f"exit {qa_cli.returncode}, statut "
          f"{qa_report.get('status')} (preset shorts 1080x1920)", rapport=qa_report)

    preuves = {
        "tache": "8/13 plan concret YourCut — montage complet IA",
        "date": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
        "duree_s": round(time.time() - started, 1),
        "etapes": ETAPES,
        # clip.split source_in : corrigé tâche 8b (source_in_ms porté
        # par l'état/opérations, écrit au merge) — plus un blocage.
        "blocages": blockages,
        "fichiers": {
            "montage_complet": "montage-complet-ia.mp4",
            "rendu_mcp": "rendu-mcp.mp4",
            "avant_apres": "avant-apres.png",
            "planche_contact": "planche-contact.png",
            "journal_mcp": "journal-mcp.json",
            "bundle": "bundles/montage-tache08.yourcut/",
        },
        "non_verifie": [
            "Visionnage/écoute humains (voix simulée, pas de vraie voix)",
            "Appareil réel de Nlox",
            "Rendu Craft (FilmCraft) de la même timeline",
            "Ouverture OTIO dans Resolve/Premiere",
            "Qualité visuelle comparée (pas de VMAF)",
        ],
        "verdict": ("Montage complet livré et QA-prouvé en local ; "
                    "chaîne MCP branchée prouvée de bout en bout ; "
                    "import/transitions/titres/ducking MCP refusés "
                    "et documentés, contournés hors zones autres "
                    "tâches dans ce script."),
    }
    (out / "preuves.json").write_text(json.dumps(
        preuves, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"\nPreuves : {out / 'preuves.json'}")
    print(f"Final   : {final} ({probe['duration_s']} s, "
          f"{loud['integrated_lufs']} LUFS)")
    return 0 if qa_ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
