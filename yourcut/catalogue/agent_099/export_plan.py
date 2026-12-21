"""Agent 99 - logique pure export/rendu (stdlib, aucun shell, asset_id seulement).

Couvre 863-871 : frequence audio, profondeur couleur, HDR (plan seulement,
moteur non branche), metadonnees de sortie (allowlist), file de rendu,
plusieurs projets/sequences, lots, arriere-plan (drapeau + priorite).
Aucun rendu ici : le moteur FFmpeg separe execute les jobs approuves.
Root-cause (skill) : les presets figent 48000 Hz et le moteur force
format=yuv420p + -map_metadata -1, donc tout reglage doit etre valide
ici puis branche explicitement, jamais suppose applique.
Captions (skill2) : sous-titres en sidecar par defaut, jamais brules
sans choix explicite ; langue BCP47 simple dans les metadonnees.
"""
from __future__ import annotations
import hashlib, json, re

ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_-]{2,63}$")
LANG_RE = re.compile(r"^[a-z]{2}(-[A-Z]{2})?$")
SAMPLE_RATES = (22050, 44100, 48000, 96000, 192000)
COLOR_DEPTHS = {8: "yuv420p", 10: "yuv420p10le", 12: "yuv420p12le"}
HDR_MODES = ("sdr", "hdr10", "hlg")
# HDR exige 10 bits min et un codec capable ; h264 8 bits des presets = refus.
HDR_CODECS = {"hevc", "h265", "av1", "prores_422_hq", "prores_4444"}
META_KEYS = {"title", "description", "language", "copyright", "artist", "comment"}
MAX_BATCH = 64
MAX_META_CHARS = 500

def _id(v, name):
    if not ID_RE.match(v or ""):
        raise ValueError(f"{name} invalide (asset_id seulement, jamais un chemin)")
    return v

def validate_export_settings(*, sample_rate_hz=48000, color_depth_bits=8,
                             hdr_mode="sdr", video_codec="h264",
                             metadata=None, subtitle_mode="sidecar"):
    """Normalise les reglages 863-866 et rend des fragments d'args (liste,
    jamais une chaine shell). Leve ValueError sur toute combinaison
    incoherente plutot que de la laisser echouer dans FFmpeg."""
    if sample_rate_hz not in SAMPLE_RATES:
        raise ValueError(f"frequence audio supportee: {list(SAMPLE_RATES)}")
    if color_depth_bits not in COLOR_DEPTHS:
        raise ValueError(f"profondeur couleur supportee: {sorted(COLOR_DEPTHS)} bits")
    if hdr_mode not in HDR_MODES:
        raise ValueError(f"hdr_mode supporte: {list(HDR_MODES)} (dolby_vision non code)")
    if hdr_mode != "sdr":
        if color_depth_bits < 10:
            raise ValueError("HDR exige >=10 bits (cause racine: yuv420p 8 bits force)")
        if video_codec not in HDR_CODECS:
            raise ValueError(f"HDR exige un codec {sorted(HDR_CODECS)}, recu {video_codec!r}")
    if subtitle_mode not in ("sidecar", "burned", "none"):
        raise ValueError("subtitle_mode: sidecar|burned|none")
    meta = {}
    for k, v in (metadata or {}).items():
        if k not in META_KEYS:
            raise ValueError(f"metadonnee refusee: {k!r} (allowlist {sorted(META_KEYS)})")
        v = str(v).strip()
        if not v or len(v) > MAX_META_CHARS or any(ord(c) < 32 for c in v):
            raise ValueError(f"metadonnee {k}: texte 1..{MAX_META_CHARS} sans controle")
        if k == "language" and not LANG_RE.match(v):
            raise ValueError("language BCP47 simple requise (fr, fr-BE)")
        meta[k] = v
    args = ["-ar", str(sample_rate_hz), "-pix_fmt", COLOR_DEPTHS[color_depth_bits]]
    if hdr_mode == "hdr10":
        args += ["-color_primaries", "bt2020", "-color_trc", "smpte2084",
                 "-colorspace", "bt2020nc"]
    elif hdr_mode == "hlg":
        args += ["-color_primaries", "bt2020", "-color_trc", "arib-std-b67",
                 "-colorspace", "bt2020nc"]
    for k in sorted(meta):
        args += ["-metadata", f"{k}={meta[k]}"]
    return {"sample_rate_hz": sample_rate_hz, "color_depth_bits": color_depth_bits,
            "pix_fmt": COLOR_DEPTHS[color_depth_bits], "hdr_mode": hdr_mode,
            "video_codec": video_codec, "metadata": meta,
            "subtitle_mode": subtitle_mode,
            "subtitle_burned": subtitle_mode == "burned",
            "ffmpeg_args": args, "approval_required": True, "qa_required": True,
            "engine_wired": hdr_mode == "sdr",
            "note": "HDR = plan valide seulement, moteur/presets non branches" if hdr_mode != "sdr" else "a brancher sur build_args (actuellement -ar absent, yuv420p et -map_metadata -1 forces)"}

def _job_id(project_id, sequence_id, preset_id):
    raw = json.dumps([project_id, sequence_id, preset_id], separators=(",", ":"))
    return "job-" + hashlib.sha256(raw.encode()).hexdigest()[:16]

def plan_batch(projects, preset_ids, *, background=False, priority=0):
    """868-871 : expansion deterministe projets x sequences x presets.
    projects = [{project_id, sequence_ids:[...]}]. Doublons dedupliques,
    plafond MAX_BATCH, aucun chemin."""
    if not projects or not preset_ids:
        raise ValueError("projects et preset_ids requis")
    if not isinstance(priority, int) or not -10 <= priority <= 10:
        raise ValueError("priority entiere -10..10")
    preset_ids = list(dict.fromkeys(_id(p, "preset_id") for p in preset_ids))
    jobs, seen = [], set()
    for proj in projects:
        pid = _id(proj.get("project_id"), "project_id")
        seqs = proj.get("sequence_ids") or []
        if not seqs:
            raise ValueError(f"{pid}: sequence_ids requis")
        for sid in dict.fromkeys(_id(s, "sequence_id") for s in seqs):
            for preset in preset_ids:
                jid = _job_id(pid, sid, preset)
                if jid in seen:
                    continue
                seen.add(jid)
                jobs.append({"job_id": jid, "project_id": pid, "sequence_id": sid,
                             "preset_id": preset, "status": "queued",
                             "priority": priority, "background": bool(background),
                             "approval_required": True, "qa_required": True})
    if len(jobs) > MAX_BATCH:
        raise ValueError(f"lot trop grand: {len(jobs)} > {MAX_BATCH}")
    return {"job_count": len(jobs), "project_count": len({j['project_id'] for j in jobs}),
            "sequence_count": len({(j['project_id'], j['sequence_id']) for j in jobs}),
            "background": bool(background), "jobs": jobs}

class RenderQueue:
    """867/871 : file pure (priorite puis FIFO), transitions strictes.
    Persistance/execution = moteur separe (mcp/jobs en memoire aujourd'hui)."""
    _NEXT = {"queued": {"running", "cancelled"}, "running": {"succeeded", "failed", "cancelled"},
             "succeeded": set(), "failed": {"queued"}, "cancelled": {"queued"}}
    def __init__(self):
        self._jobs, self._seq = {}, 0
    def enqueue(self, jobs):
        added = []
        for j in jobs:
            if j["job_id"] in self._jobs:  # idempotent: pas de double rendu
                continue
            self._seq += 1
            self._jobs[j["job_id"]] = {**j, "status": "queued", "_seq": self._seq}
            added.append(j["job_id"])
        return added
    def ordered(self):
        live = [j for j in self._jobs.values() if j["status"] in ("queued", "running")]
        return [{k: v for k, v in j.items() if not k.startswith("_")}
                for j in sorted(live, key=lambda j: (-j["priority"], j["_seq"]))]
    def transition(self, job_id, status):
        j = self._jobs.get(job_id)
        if j is None:
            raise ValueError("job_id inconnu")
        if status not in self._NEXT[j["status"]]:
            raise ValueError(f"transition refusee: {j['status']} -> {status}")
        j["status"] = status
        return {k: v for k, v in j.items() if not k.startswith("_")}
    def next_queued(self):
        q = [j for j in self.ordered() if j["status"] == "queued"]
        return q[0] if q else None
