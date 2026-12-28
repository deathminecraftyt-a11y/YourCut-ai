"""Lot wave6 PUBLICATION (2026-12-27) — IDs 891-900, 912-915,
917, 918. Paquets de publication LOCAUX par plateforme, aucun
envoi externe, aucun compte, aucun connecteur : formats,
dimensions, codecs et métadonnées validés sur l'artefact réel
mesuré (ffprobe) avant approbation, file/calendrier/réessai
simulés localement (aucun worker, aucun renvoi automatique).

Politique fallback A/B NON choisie : la promotion matrice de ces
IDs exige un envoi réel approuvé sur compte plateforme (connecteur
officiel OAuth) ; gain compté +0, statuts inchangés, limites
écrites ligne par ligne dans la matrice. Ce module prouve le
paquet local mesuré, pas une publication.

Bornes prudentes YourCut (pré-vol paquet), à revérifier contre la
documentation officielle de chaque plateforme avant tout
connecteur : acceptation plateforme jamais promise.
"""
from __future__ import annotations

import re
from datetime import datetime, timedelta, timezone
from typing import Any, Mapping, Optional, Sequence

__all__ = [
    "Wave6Error", "PLATFORM_PACKAGES", "package_spec",
    "validate_metadata", "validate_measured",
    "queue_simulation", "calendar_weeks", "retry_simulation",
]

# ID matrice -> plateforme du paquet local.
PLATFORM_PACKAGES: dict[str, dict[str, Any]] = {
    # 891 YouTube
    "youtube": {"matrix_id": 891, "preset_id":
                "yourcut-youtube-1080p", "target": (1920, 1080),
                "formats": ("mp4", "mov", "webm", "mkv"),
                "video_codecs": ("h264", "hevc", "vp9", "av1"),
                "audio_codecs": ("aac", "opus", "mp3", None),
                "fps_max": 60, "min_width": 256, "min_height": 144},
    # 892 YouTube Shorts : vertical, durée prudente 180 s.
    "youtube_shorts": {"matrix_id": 892, "preset_id":
                       "yourcut-shorts", "target": (1080, 1920),
                       "formats": ("mp4", "mov", "webm"),
                       "video_codecs": ("h264", "hevc", "vp9"),
                       "audio_codecs": ("aac", "opus", None),
                       "fps_max": 60, "min_width": 144,
                       "min_height": 256, "duration_max_s": 180,
                       "safe_zones": True},
    # 893 TikTok
    "tiktok": {"matrix_id": 893, "preset_id": "yourcut-tiktok",
               "target": (1080, 1920), "formats": ("mp4", "mov"),
               "video_codecs": ("h264", "hevc"),
               "audio_codecs": ("aac", None), "fps_max": 60,
               "min_width": 144, "min_height": 256,
               "safe_zones": True},
    # 894 Instagram fil (preset dédié wave6, 4:5)
    "instagram": {"matrix_id": 894, "preset_id":
                  "yourcut-instagram", "target": (1080, 1350),
                  "formats": ("mp4", "mov"),
                  "video_codecs": ("h264", "hevc"),
                  "audio_codecs": ("aac", None), "fps_max": 60,
                  "min_width": 256, "min_height": 256,
                  "safe_zones": True},
    # 895 Instagram Reels
    "instagram_reels": {"matrix_id": 895, "preset_id":
                        "yourcut-reels", "target": (1080, 1920),
                        "formats": ("mp4", "mov"),
                        "video_codecs": ("h264", "hevc"),
                        "audio_codecs": ("aac", None),
                        "fps_max": 60, "min_width": 144,
                        "min_height": 256, "safe_zones": True},
    # 896 Facebook (preset dédié wave6)
    "facebook": {"matrix_id": 896, "preset_id":
                 "yourcut-facebook", "target": (1920, 1080),
                 "formats": ("mp4", "mov"),
                 "video_codecs": ("h264", "hevc"),
                 "audio_codecs": ("aac", None), "fps_max": 60,
                 "min_width": 256, "min_height": 144},
    # 897 Facebook Reels (preset dédié wave6)
    "facebook_reels": {"matrix_id": 897, "preset_id":
                       "yourcut-facebook-reels",
                       "target": (1080, 1920),
                       "formats": ("mp4", "mov"),
                       "video_codecs": ("h264", "hevc"),
                       "audio_codecs": ("aac", None),
                       "fps_max": 60, "min_width": 144,
                       "min_height": 256, "safe_zones": True},
    # 898 X (preset dédié wave6)
    "x": {"matrix_id": 898, "preset_id": "yourcut-x",
          "target": (1280, 720), "formats": ("mp4", "mov"),
          "video_codecs": ("h264",), "audio_codecs": ("aac", None),
          "fps_max": 60, "min_width": 256, "min_height": 144},
    # 899 LinkedIn (preset dédié wave6)
    "linkedin": {"matrix_id": 899, "preset_id": "yourcut-linkedin",
                 "target": (1920, 1080), "formats": ("mp4",),
                 "video_codecs": ("h264",),
                 "audio_codecs": ("aac", None), "fps_max": 60,
                 "min_width": 256, "min_height": 144},
    # 900 autres plateformes compatibles (paquet générique étiqueté)
    "other": {"matrix_id": 900, "preset_id":
              "yourcut-youtube-1080p", "target": (1920, 1080),
              "formats": ("mp4", "mov", "webm", "mkv"),
              "video_codecs": ("h264", "hevc", "vp9", "av1"),
              "audio_codecs": ("aac", "opus", "mp3", None),
              "fps_max": 120, "min_width": 256, "min_height": 144},
    "vimeo": {"matrix_id": 900, "preset_id":
              "yourcut-youtube-1080p", "target": (1920, 1080),
              "formats": ("mp4", "mov", "webm", "mkv"),
              "video_codecs": ("h264", "hevc", "vp9"),
              "audio_codecs": ("aac", "opus", None),
              "fps_max": 60, "min_width": 256, "min_height": 144},
    "twitch": {"matrix_id": 900, "preset_id":
               "yourcut-youtube-1080p", "target": (1920, 1080),
               "formats": ("mp4", "mov"),
               "video_codecs": ("h264", "hevc"),
               "audio_codecs": ("aac", None), "fps_max": 60,
               "min_width": 256, "min_height": 144},
}

_HASHTAG_RE = re.compile(r"^[\w]{1,60}$", re.UNICODE)
_SECRET_RE = re.compile(
    r"(?i)(token|password|secret|api[_-]?key|authorization|"
    r"bearer)\s*[:=]")


class Wave6Error(Exception):
    def __init__(self, code: str, message_fr: str):
        super().__init__(message_fr)
        self.code = code
        self.message_fr = message_fr


def package_spec(platform: str) -> Optional[dict]:
    spec = PLATFORM_PACKAGES.get(platform)
    if spec is None:
        return None
    out = dict(spec)
    out["platform"] = platform
    out["target_width"], out["target_height"] = spec["target"]
    out.pop("target")
    for key in ("formats", "video_codecs", "audio_codecs"):
        out[key] = list(spec[key])
    out.setdefault("safe_zones", False)
    out.setdefault("duration_max_s", None)
    out["published"] = False
    out["network_used"] = False
    out["note_fr"] = (
        "Paquet local wave6 : bornes prudentes YourCut, "
        "acceptation plateforme non promise, aucun envoi, "
        "aucun compte ; revérifier la doc officielle avant "
        "tout connecteur.")
    return out


def validate_metadata(params: Mapping[str, Any]) -> dict:
    """Métadonnées du paquet : hashtags syntaxe/unicité, aucun
    secret dans titre/description. Refus avant approbation."""
    hashtags = [str(h).lstrip("#").strip()
                for h in params.get("hashtags") or []]
    for tag in hashtags:
        if not _HASHTAG_RE.fullmatch(tag):
            raise Wave6Error(
                "invalid_argument",
                f"hashtag {tag!r} invalide : lettres, chiffres "
                "et _ seulement, sans espace ni # interne "
                "(refusé avant approbation).")
    if len({t.lower() for t in hashtags}) != len(hashtags):
        raise Wave6Error(
            "invalid_argument",
            "hashtags en double (insensible à la casse) : "
            "refusé avant approbation.")
    for field in ("title", "description"):
        if _SECRET_RE.search(str(params.get(field) or "")):
            raise Wave6Error(
                "invalid_argument",
                f"{field} : motif de secret détecté, refusé "
                "avant approbation (jamais de secret dans un "
                "paquet de publication).")
    return {"hashtags": hashtags, "hashtags_count": len(hashtags),
            "ok": True}


def validate_measured(platform: str,
                      measured: Mapping[str, Any]) -> dict:
    """Validation format/dimensions/codecs mesurés (ffprobe ou
    plan de prévisualisation déclaré). Chaque contrôle mesuré est
    rapporté ; un champ non mesuré (None) est dit tel quel, jamais
    inventé, et ne bloque pas (artefact ancien non sondable)."""
    spec = PLATFORM_PACKAGES.get(platform)
    if spec is None:
        raise Wave6Error(
            "platform_limits_unverified",
            f"Plateforme {platform!r} hors catalogue paquet "
            "wave6 : refusé avant approbation.")
    checks: list[dict] = []
    issues: list[str] = []

    def check(field, actual, expected, ok, issue):
        checks.append({"field": field, "actual": actual,
                       "expected": expected,
                       "measured": actual is not None,
                       "ok": bool(ok) if actual is not None
                       else None})
        if actual is not None and not ok:
            issues.append(issue)

    fmt = measured.get("format")
    check("format", fmt, list(spec["formats"]),
          fmt in spec["formats"],
          f"format {fmt!r} hors paquet {platform} "
          f"({', '.join(spec['formats'])})")
    vcodec = measured.get("video_codec")
    check("video_codec", vcodec, list(spec["video_codecs"]),
          vcodec in spec["video_codecs"],
          f"codec vidéo {vcodec!r} hors paquet {platform} "
          f"({', '.join(spec['video_codecs'])}) : ré-encoder "
          "au preset de la plateforme")
    acodec = measured.get("audio_codec")
    if acodec is not None:
        check("audio_codec", acodec,
              [c for c in spec["audio_codecs"] if c],
              acodec in spec["audio_codecs"],
              f"codec audio {acodec!r} hors paquet {platform}")
    width, height = measured.get("width"), measured.get("height")
    check("width", width, f">= {spec['min_width']}",
          isinstance(width, (int, float))
          and width >= spec["min_width"],
          f"largeur {width} < minimum paquet {platform} "
          f"{spec['min_width']}")
    check("height", height, f">= {spec['min_height']}",
          isinstance(height, (int, float))
          and height >= spec["min_height"],
          f"hauteur {height} < minimum paquet {platform} "
          f"{spec['min_height']}")
    if isinstance(width, (int, float)) \
            and isinstance(height, (int, float)) and height:
        from yourcut.mcp.publish_tools import \
            package_platform_limits
        limits = package_platform_limits(platform) or {}
        aspect = round(float(width) / float(height), 4)
        check("aspect_ratio", aspect,
              [limits.get("aspect_min"), limits.get("aspect_max")],
              limits.get("aspect_min", 0) <= aspect
              <= limits.get("aspect_max", 99),
              f"ratio {aspect} hors paquet {platform} "
              f"[{limits.get('aspect_min')}, "
              f"{limits.get('aspect_max')}] : rendre au format "
              "de la plateforme, aucun recadrage silencieux")
    fps = measured.get("fps")
    check("fps", round(float(fps), 3)
          if isinstance(fps, (int, float)) else None,
          f"<= {spec['fps_max']}",
          isinstance(fps, (int, float)) and fps <= spec["fps_max"],
          f"fps {fps} > maximum paquet {platform} "
          f"{spec['fps_max']}")
    duration = measured.get("duration_s")
    if spec.get("duration_max_s"):
        check("duration_s",
              round(float(duration), 3)
              if isinstance(duration, (int, float)) else None,
              f"<= {spec['duration_max_s']}",
              isinstance(duration, (int, float))
              and duration <= spec["duration_max_s"],
              f"durée {duration}s > maximum paquet {platform} "
              f"{spec['duration_max_s']}s")
    return {"platform": platform, "matrix_id": spec["matrix_id"],
            "preset_id": spec["preset_id"],
            "target_width": spec["target"][0],
            "target_height": spec["target"][1],
            "safe_zones_check": bool(spec.get("safe_zones")),
            "checks": checks, "issues": issues,
            "ok": not issues, "published": False,
            "network_used": False}


def _parse_dt(value: Any, field: str) -> datetime:
    try:
        parsed = datetime.fromisoformat(
            str(value or "").replace("Z", "+00:00"))
    except ValueError:
        raise Wave6Error(
            "invalid_argument",
            f"{field} : date ISO 8601 requise.") from None
    if parsed.tzinfo is None:
        raise Wave6Error(
            "invalid_argument",
            f"{field} : fuseau horaire obligatoire.")
    return parsed.astimezone(timezone.utc)


def queue_simulation(publications: Sequence[Mapping],
                     instants: Sequence[Any]) -> dict:
    """915 simulé : état de la file locale à chaque instant
    demandé (≤24), sans worker ni envoi. Comptes mesurés sur le
    journal, échéances relues telles quelles."""
    from yourcut.mcp.publish_local_wave3_lot11 import queue_view
    if not isinstance(instants, (list, tuple)) \
            or not 1 <= len(instants) <= 24:
        raise Wave6Error(
            "invalid_argument",
            "simulate_instants : 1 à 24 instants ISO requis.")
    steps = []
    for instant in instants:
        view = queue_view(publications, str(instant))
        steps.append({
            "at_utc": view["at_utc"],
            "due_manual_upload": len(view["due_manual_upload"]),
            "upcoming": len(view["upcoming"]),
            "blocked_unscheduled":
                len(view["blocked_unscheduled"]),
            "due_plan_hashes": [e["plan_hash"] for e in
                                view["due_manual_upload"]]})
    return {"simulated": True, "sent": False,
            "auto_publish": False, "network_used": False,
            "steps": steps,
            "note_fr": "Simulation locale de la file (915) : "
                       "états mesurés au journal à chaque "
                       "instant, aucun worker, aucun envoi, "
                       "téléversement manuel à l'échéance."}


def calendar_weeks(publications: Sequence[Mapping]) -> dict:
    """914 : regroupement par semaine ISO + densité par
    plateforme, mesurés sur les paquets programmés du journal."""
    from yourcut.mcp.publish_local_wave3_lot11 import _scheduled
    weeks: dict[str, list] = {}
    by_platform: dict[str, int] = {}
    for entry in _scheduled(publications):
        when = _parse_dt(entry["publish_at_utc"],
                         "publish_at_utc")
        iso = when.isocalendar()
        key = f"{iso[0]}-W{iso[1]:02d}"
        weeks.setdefault(key, []).append(entry)
        by_platform[entry["platform"]] = \
            by_platform.get(entry["platform"], 0) + 1
    return {"weeks": {k: {"count": len(v), "entries": v}
                      for k, v in sorted(weeks.items())},
            "by_platform": by_platform,
            "total_scheduled": sum(by_platform.values()),
            "network_used": False}


def retry_simulation(records: Sequence[Mapping], plan_hash: Any,
                     max_attempts: Any = 3,
                     simulate_from: Any = None) -> dict:
    """918 simulé : chronologie des réessais (backoff plafonné)
    à partir d'un instant, sans aucun renvoi. S'arrête au plafond
    ou au refus (already_published/outcome_unknown)."""
    from yourcut.catalogue.agent_105.publish_checks import plan_retry
    if not isinstance(plan_hash, str) or not plan_hash:
        raise Wave6Error(
            "invalid_argument",
            "view=retry : plan_hash requis (918).")
    try:
        ceiling = int(max_attempts or 3)
    except (TypeError, ValueError):
        raise Wave6Error(
            "invalid_argument",
            "max_attempts : entier requis.") from None
    if not 1 <= ceiling <= 10:
        raise Wave6Error(
            "invalid_argument", "max_attempts : 1..10.")
    start = _parse_dt(simulate_from, "simulate_from") \
        if simulate_from else datetime.now(timezone.utc)
    timeline = []
    cursor = start
    for attempt in range(1, ceiling + 2):
        try:
            decision = plan_retry(list(records), plan_hash,
                                  attempt, ceiling)
        except (TypeError, ValueError) as exc:
            raise Wave6Error(
                "invalid_argument", f"view=retry : {exc}") \
                from None
        entry = {"attempt": attempt,
                 "at_utc": cursor.isoformat(),
                 "allowed": bool(decision.get("allowed")),
                 "reason": decision.get("reason"),
                 "delay_s": decision.get("delay_s")}
        timeline.append(entry)
        if not entry["allowed"]:
            break
        cursor = cursor + timedelta(
            seconds=int(decision.get("delay_s") or 0))
    return {"simulated": True, "sent": False,
            "auto_retry": False, "network_used": False,
            "plan_hash": plan_hash, "max_attempts": ceiling,
            "timeline": timeline,
            "note_fr": "Simulation locale du réessai (918) : "
                       "backoff plafonné mesuré sur le journal, "
                       "aucun renvoi effectué ni automatique."}
