"""Pure logic for catalogue features 546-554 (audio export / metering).

No I/O, no shell, no paths: plans and verdicts only, so an AI tool layer can
validate a request before any engine (SoundCraft / FFmpeg) is touched.

Root-cause lessons encoded (skill root-cause-debugger):
- A meter sentinel / silence is "no reading", never a level (mirrors
  LoudnessReading::measured in craft/soundcraft/crates/mix/src/meter.rs).
- A track assigned to two stems would be summed twice in a stem export;
  reject at plan time instead of debugging a loud stem afterwards.
Captions lesson (skill captions): the voice stem must keep its timeline
offset (voice starts at 0 s) or word-synced captions drift; the stem plan
therefore carries start_offset_s and rejects a non-zero voice offset unless
explicitly declared.
"""
from __future__ import annotations

import math
import re

LAYOUTS = {
    "mono": ("C",),
    "stereo": ("L", "R"),
    "5.1": ("L", "R", "C", "LFE", "Ls", "Rs"),
    "7.1": ("L", "R", "C", "LFE", "Lss", "Rss", "Lrs", "Rrs"),
}
# ITU-R BS.775 stereo fold-down gains (to L, to R), LFE dropped.
_ITU_FOLD = {
    "L": (1.0, 0.0), "R": (0.0, 1.0), "C": (0.7071, 0.7071),
    "LFE": (0.0, 0.0), "Ls": (0.7071, 0.0), "Rs": (0.0, 0.7071),
    "Lss": (0.7071, 0.0), "Rss": (0.0, 0.7071),
    "Lrs": (0.7071, 0.0), "Rrs": (0.0, 0.7071),
}
_VST3_ID = re.compile(r"^vst3:[0-9A-F]{32}$")


def channel_layout(name: str) -> dict:
    """546-550 helper: resolve mono/stereo/multichannel layout."""
    key = str(name).strip().lower()
    if key not in LAYOUTS:
        raise ValueError(f"unknown layout {name!r}; expected {sorted(LAYOUTS)}")
    speakers = LAYOUTS[key]
    return {"layout": key, "channels": len(speakers), "speakers": list(speakers),
            "multichannel": len(speakers) > 2}


def stereo_fold_gains(layout: str) -> dict:
    """Downmix coefficients to stereo; mono folds equally to L/R."""
    info = channel_layout(layout)
    if info["layout"] == "mono":
        return {"C": (0.7071, 0.7071)}
    return {sp: _ITU_FOLD[sp] for sp in info["speakers"]}


def plan_separate_tracks(tracks: list[dict]) -> list[dict]:
    """546: one export entry per audible track; muted excluded, solo wins."""
    seen, plan = set(), []
    any_solo = any(t.get("solo") for t in tracks)
    for t in tracks:
        tid = t.get("id")
        if not tid or tid in seen:
            raise ValueError(f"duplicate or missing track id {tid!r}")
        seen.add(tid)
        if t.get("muted") or (any_solo and not t.get("solo")):
            continue
        plan.append({"track_id": tid, "layout": channel_layout(t.get("layout", "stereo"))["layout"],
                     "start_offset_s": float(t.get("start_offset_s", 0.0))})
    if not plan:
        raise ValueError("no audible track to export")
    return plan


def plan_stems(groups: dict[str, list[str]], voice_offset_s: float = 0.0,
               declared_offset: bool = False) -> list[dict]:
    """547: grouped stems (voice/music/effects...), each track in one stem."""
    if not groups:
        raise ValueError("no stem group")
    owner: dict[str, str] = {}
    plan = []
    for stem, track_ids in groups.items():
        if not track_ids:
            raise ValueError(f"empty stem {stem!r}")
        for tid in track_ids:
            if tid in owner:
                raise ValueError(f"track {tid!r} in stems {owner[tid]!r} and {stem!r}: would sum twice")
            owner[tid] = stem
        offset = float(voice_offset_s) if stem == "voice" else 0.0
        if stem == "voice" and offset != 0.0 and not declared_offset:
            raise ValueError("voice stem offset would desync word-timed captions; declare it explicitly")
        plan.append({"stem": stem, "track_ids": list(track_ids), "start_offset_s": offset})
    return plan


def vu_meter(peak_linear: float | None) -> dict:
    """552: peak -> dBFS + zone. Silence/None = no reading, not -inf level."""
    if peak_linear is None or peak_linear <= 0 or not math.isfinite(peak_linear):
        return {"dbfs": None, "zone": "no_reading", "clipping": False}
    db = round(20 * math.log10(peak_linear), 2)
    zone = "red" if db >= -3 else "yellow" if db >= -12 else "green"
    return {"dbfs": db, "zone": zone, "clipping": peak_linear >= 1.0}


def lufs_verdict(integrated_lufs: float | None, target_lufs: float = -14.0,
                 tolerance: float = 1.0, true_peak_dbtp: float | None = None,
                 true_peak_max: float = -1.0) -> dict:
    """553: verdict vs target (default -14 LUFS, Shorts/YouTube practice)."""
    if integrated_lufs is None or not math.isfinite(integrated_lufs):
        return {"verdict": "no_reading", "suggested_gain_db": None}
    gain = round(target_lufs - integrated_lufs, 2)
    if true_peak_dbtp is not None and true_peak_dbtp > true_peak_max:
        verdict = "fail_true_peak"
    elif abs(integrated_lufs - target_lufs) <= tolerance:
        verdict = "pass"
    else:
        verdict = "adjust"
    return {"verdict": verdict, "suggested_gain_db": gain,
            "headroom_after_gain_db": (round(true_peak_max - (true_peak_dbtp + gain), 2)
                                       if true_peak_dbtp is not None else None)}


def monitoring_plan(output_device: str | None, input_device: str | None = None,
                    sample_rate: int = 48000, input_monitoring: bool = False,
                    headphones: bool = False) -> dict:
    """551: validate a monitoring setup; flag feedback risk, never guess a device."""
    if not output_device:
        raise ValueError("no output device selected: monitoring cannot be assumed")
    if sample_rate not in (44100, 48000, 88200, 96000):
        raise ValueError(f"unsupported sample rate {sample_rate}")
    warnings = []
    if input_monitoring and not input_device:
        raise ValueError("input monitoring without an input device")
    if input_monitoring and not headphones:
        warnings.append("feedback_risk: input monitoring on speakers; use headphones")
    return {"output": output_device, "input": input_device, "sample_rate": sample_rate,
            "input_monitoring": input_monitoring, "warnings": warnings}


def validate_vst3_id(plugin_id: str) -> bool:
    """554: SoundCraft VST3 ids are vst3:<32 upper-case hex> (vst3-host lib.rs)."""
    return bool(_VST3_ID.match(str(plugin_id)))
