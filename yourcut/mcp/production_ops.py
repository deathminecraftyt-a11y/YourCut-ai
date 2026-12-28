"""Production / broadcast / immersif (lot wave38, aucun nouvel outil).

Branché sur les outils MCP existants uniquement :
- ``yourcut.media_organize`` (écriture approuvée) : paramètre
  ``production`` persisté dans ``doc["production"]`` du bundle
  (modèles de genre 1111-1120, journal 1124, script 1125, prises
  1130/1131, archives 1140, supports 1141, LUT monitoring 1165,
  pistes internationales 1169, variantes 1170, état immersif
  1171/1173/1178-1181/1183-1195).
- ``yourcut.timeline_analyze`` (lecture) : paramètre ``production``
  (sync rushes forme d'onde réelle 1126, décodage LTC réel 1127,
  timecode externe 1128, enregistreurs/dérive 1129, conformation
  EDL 1134 / XML 1135 en plan relu, porte diffusion 1161,
  catalogue 1196, plans immersifs/VR/stéréo/audio spatial).
- ``yourcut.system_capability_list`` (lecture) : sondes stockage
  réseau/NAS 1105/1106 et GPU AMD 1108, mesurées sur la machine,
  jamais simulées (voir extra_tools).
- ``yourcut.template_unified_list`` : paramètre ``genre`` listant
  les modèles de production ci-dessous.

Limites honnêtes : aucun client SMB/NFS intégré (partage monté par
l'OS seulement, aucun identifiant accepté), aucun GPU promis sans
matériel AMD présent, LTC décodé sur signal propre (pas de
restauration d'un LTC dégradé), conformation = plan de relink relu
(pas d'application silencieuse), plans 360/VR = filtres ffmpeg
v360/stereo3d validés en paramètres (rendu via les outils render
existants), pas de stitch multi-caméras ni de stabilisation gyro
(1174-1177, 1182 non traités dans ce lot).
"""
from __future__ import annotations

import hashlib
import math
import re
import struct
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any, Mapping, Optional

__all__ = [
    "ProductionError", "GENRE_PROFILES", "GENRE_IDS",
    "normalize_production_patch", "production_view",
    "validate_production_query", "decode_ltc_asset",
    "parse_conform", "spatial_metadata_xml",
]


class ProductionError(Exception):
    def __init__(self, code: str, message_fr: str):
        super().__init__(message_fr)
        self.code = code
        self.message_fr = message_fr


def _bad(message: str) -> ProductionError:
    return ProductionError("invalid_argument", message)


# ---------------------------------------------------------------------------
# Modèles de genre (1111-1120) : paramètres réels de montage/livraison
# ---------------------------------------------------------------------------

GENRE_PROFILES: dict[str, dict[str, Any]] = {
    "long_metrage": {  # 1111
        "id_matrice": 1111, "name_fr": "Long métrage",
        "fps": [24, 25], "loudness_lufs": -23.0,
        "true_peak_dbtp": -1.0, "ratio": "2.39:1",
        "duration_s": [3600, 14400], "proxy_preset": "proxy-540p",
        "sections_fr": ["acte 1", "acte 2", "acte 3", "générique"],
        "deliverables_fr": ["master ProRes", "sous-titres sidecar",
                            "M&E", "QA visionnage intégral"],
        "checks_fr": ["proxy pour montage long",
                      "timecode continu", "sous-titres relus"]},
    "documentaire": {  # 1112
        "id_matrice": 1112, "name_fr": "Documentaire",
        "fps": [25, 30], "loudness_lufs": -23.0,
        "true_peak_dbtp": -1.0, "ratio": "16:9",
        "duration_s": [300, 7200], "proxy_preset": "proxy-540p",
        "sections_fr": ["chapitres", "interviews", "archives",
                       "voix off"],
        "deliverables_fr": ["master", "liste des sources citées",
                            "sous-titres"],
        "checks_fr": ["citations sources/archives présentes",
                      "voix off sans débordement"]},
    "serie": {  # 1113
        "id_matrice": 1113, "name_fr": "Série",
        "fps": [25, 30], "loudness_lufs": -23.0,
        "true_peak_dbtp": -1.0, "ratio": "16:9",
        "duration_s": [1200, 3600], "proxy_preset": "proxy-540p",
        "sections_fr": ["previously", "générique", "actes",
                       "cliffhanger"],
        "deliverables_fr": ["épisode master", "récap",
                            "gabarit réutilisable"],
        "checks_fr": ["saison/épisode numérotés",
                      "cohérence inter-épisodes"]},
    "publicite": {  # 1114
        "id_matrice": 1114, "name_fr": "Publicité",
        "fps": [25, 30], "loudness_lufs": -14.0,
        "true_peak_dbtp": -1.0, "ratio": "16:9",
        "duration_s": [5, 120], "proxy_preset": None,
        "sections_fr": ["accroche", "produit", "logo/CTA"],
        "deliverables_fr": ["déclinaisons 16:9/9:16/1:1",
                            "versions 5/15/30/60 s"],
        "checks_fr": ["durée exacte au frame",
                      "safe zones par déclinaison",
                      "loudness -23 broadcast / -14 en ligne"]},
    "clip_musical": {  # 1115
        "id_matrice": 1115, "name_fr": "Clip musical",
        "fps": [25, 30], "loudness_lufs": -14.0,
        "true_peak_dbtp": -1.0, "ratio": "16:9",
        "duration_s": [60, 600], "proxy_preset": "proxy-540p",
        "sections_fr": ["intro", "couplets", "refrains", "outro"],
        "deliverables_fr": ["master", "version verticale"],
        "checks_fr": ["calage beat/tempo mesuré",
                      "droits musique vérifiés"]},
    "emission_tv": {  # 1116
        "id_matrice": 1116, "name_fr": "Émission TV",
        "fps": [25, 50], "loudness_lufs": -23.0,
        "true_peak_dbtp": -1.0, "ratio": "16:9",
        "duration_s": [600, 7200], "proxy_preset": "proxy-540p",
        "sections_fr": ["plateau", "magnétos", "invités",
                       "générique"],
        "deliverables_fr": ["master broadcast", "conducteur"],
        "checks_fr": ["EBU R128 -23 LUFS", "lower-thirds",
                      "25/50 fps"]},
    "journal_tv": {  # 1117
        "id_matrice": 1117, "name_fr": "Journal télévisé",
        "fps": [25, 50], "loudness_lufs": -23.0,
        "true_peak_dbtp": -1.0, "ratio": "16:9",
        "duration_s": [300, 3600], "proxy_preset": "proxy-540p",
        "sections_fr": ["titres", "sujets", "météo"],
        "deliverables_fr": ["conducteur", "master du créneau"],
        "checks_fr": ["durée exacte du créneau", "sources citées",
                      "lower-thirds"]},
    "sport": {  # 1119
        "id_matrice": 1119, "name_fr": "Retransmission sportive",
        "fps": [25, 50], "loudness_lufs": -23.0,
        "true_peak_dbtp": -1.0, "ratio": "16:9",
        "duration_s": [1800, 14400], "proxy_preset": "proxy-540p",
        "sections_fr": ["avant-match", "match", "replays",
                       "après-match"],
        "deliverables_fr": ["master", "résumé"],
        "checks_fr": ["scorebug synchronisé au score",
                      "marqueurs replay/ralenti",
                      "droits du flux vérifiés avant import"]},
    "spectacle": {  # 1120
        "id_matrice": 1120, "name_fr": "Spectacle",
        "fps": [25, 50], "loudness_lufs": -23.0,
        "true_peak_dbtp": -1.0, "ratio": "16:9",
        "duration_s": [1800, 10800], "proxy_preset": "proxy-540p",
        "sections_fr": ["ouverture", "numéros", "saluts"],
        "deliverables_fr": ["master multicam", "audio scène"],
        "checks_fr": ["plan large + rapprochés synchronisés",
                      "audio scène/public séparés"]},
    "multicam": {  # 1122 (création réelle : multicam_create)
        "id_matrice": 1122, "name_fr": "Film multicaméras",
        "fps": [24, 25, 30, 50], "loudness_lufs": -23.0,
        "true_peak_dbtp": -1.0, "ratio": "16:9",
        "duration_s": [60, 14400], "proxy_preset": "proxy-540p",
        "sections_fr": ["angles synchronisés", "coupes par angle",
                       "flatten"],
        "deliverables_fr": ["timeline multicam aplatie",
                            "master"],
        "checks_fr": ["sync mesurée (audio/timecode)",
                      "angle actif relu à tout instant"]},
}
GENRE_IDS = list(GENRE_PROFILES)

_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.\-]{0,127}$")


def _str(value, key, max_len=200, required=False):
    if value is None:
        if required:
            raise _bad(f"production.{key} requis.")
        return None
    if not isinstance(value, str) or len(value) > max_len \
            or (required and not value.strip()):
        raise _bad(f"production.{key} : chaîne courte attendue.")
    return value.strip()


def _num(value, key, lo, hi, integer=False):
    if isinstance(value, bool) or not isinstance(value, (int, float)) \
            or not math.isfinite(value) or not lo <= value <= hi:
        raise _bad(f"production.{key} : nombre entre {lo} et {hi}.")
    return int(value) if integer else float(value)


def _list(value, key, max_items):
    if not isinstance(value, list) or len(value) > max_items:
        raise _bad(f"production.{key} : liste de {max_items} max.")
    return value


# ---------------------------------------------------------------------------
# Écriture : normalisation du patch production (media_organize)
# ---------------------------------------------------------------------------

def _genre_plan(genre: str, options: Mapping[str, Any]) -> dict:
    profile = GENRE_PROFILES[genre]
    opts = dict(options or {})
    unknown = sorted(set(opts) - {
        "season", "episode", "duration_target_s", "loudness_lufs",
        "fps", "ratio", "tempo_bpm", "scorebug", "replay_markers_ms",
        "stage_angles", "sources", "declinaisons"})
    if unknown:
        raise _bad("production.genre_options : clé(s) inconnue(s) "
                   + ", ".join(unknown))
    plan = {"genre": genre, "id_matrice": profile["id_matrice"],
            "name_fr": profile["name_fr"],
            "fps": profile["fps"][0],
            "loudness_lufs": profile["loudness_lufs"],
            "true_peak_dbtp": profile["true_peak_dbtp"],
            "ratio": profile["ratio"],
            "proxy_preset": profile["proxy_preset"],
            "sections_fr": profile["sections_fr"],
            "deliverables_fr": profile["deliverables_fr"],
            "checks_fr": profile["checks_fr"],
            "warnings_fr": []}
    if opts.get("fps") is not None:
        fps = _num(opts["fps"], "genre_options.fps", 1, 240)
        plan["fps"] = fps
        if fps not in profile["fps"]:
            plan["warnings_fr"].append(
                f"fps {fps} hors valeurs usuelles du genre "
                f"{profile['fps']} (accepté, à assumer).")
    if opts.get("loudness_lufs") is not None:
        plan["loudness_lufs"] = _num(
            opts["loudness_lufs"], "genre_options.loudness_lufs",
            -40, -5)
    if opts.get("ratio") is not None:
        ratio = _str(opts["ratio"], "genre_options.ratio", 16, True)
        if not re.fullmatch(r"\d{1,3}:\d{1,3}", ratio):
            raise _bad("production.genre_options.ratio : ex. 16:9.")
        plan["ratio"] = ratio
    if opts.get("duration_target_s") is not None:
        dur = _num(opts["duration_target_s"],
                   "genre_options.duration_target_s", 1, 86400)
        plan["duration_target_s"] = dur
        lo, hi = profile["duration_s"]
        if not lo <= dur <= hi:
            if genre == "publicite":
                raise _bad(
                    "Publicité : durée exacte entre 5 et 120 s "
                    f"(reçu {dur} s).")
            plan["warnings_fr"].append(
                f"Durée cible {dur} s hors plage usuelle "
                f"{lo}-{hi} s du genre.")
    if genre == "serie":
        for key in ("season", "episode"):
            if opts.get(key) is not None:
                plan[key] = _num(opts[key], f"genre_options.{key}",
                                 1, 999, integer=True)
        if "season" in plan and "episode" in plan:
            plan["episode_code"] = (
                f"S{plan['season']:02d}E{plan['episode']:02d}")
    if genre == "clip_musical" and opts.get("tempo_bpm") is not None:
        bpm = _num(opts["tempo_bpm"], "genre_options.tempo_bpm",
                   30, 300)
        plan["tempo_bpm"] = bpm
        plan["beat_interval_ms"] = round(60000.0 / bpm, 3)
    if genre == "sport":
        bug = opts.get("scorebug")
        if bug is not None:
            if not isinstance(bug, dict):
                raise _bad("production.genre_options.scorebug : "
                           "objet {home, away, home_score, "
                           "away_score, clock_s}.")
            plan["scorebug"] = {
                "home": _str(bug.get("home"), "scorebug.home", 40,
                             True),
                "away": _str(bug.get("away"), "scorebug.away", 40,
                             True),
                "home_score": _num(bug.get("home_score", 0),
                                   "scorebug.home_score", 0, 999,
                                   integer=True),
                "away_score": _num(bug.get("away_score", 0),
                                   "scorebug.away_score", 0, 999,
                                   integer=True),
                "clock_s": _num(bug.get("clock_s", 0),
                                "scorebug.clock_s", 0, 86400)}
        markers = opts.get("replay_markers_ms")
        if markers is not None:
            plan["replay_markers_ms"] = sorted(
                _num(m, "replay_markers_ms[]", 0, 86_400_000,
                     integer=True)
                for m in _list(markers, "replay_markers_ms", 500))
    if genre == "spectacle" and opts.get("stage_angles") is not None:
        angles = []
        for entry in _list(opts["stage_angles"], "stage_angles", 16):
            if not isinstance(entry, dict) \
                    or entry.get("role") not in (
                        "large", "rapproche", "public", "scene"):
                raise _bad("stage_angles[] : {role: large|"
                           "rapproche|public|scene, asset_id}.")
            asset_id = _str(entry.get("asset_id"),
                            "stage_angles.asset_id", 128, True)
            angles.append({"role": entry["role"],
                           "asset_id": asset_id})
        plan["stage_angles"] = angles
    if opts.get("sources") is not None:
        plan["sources"] = [
            _str(s, "genre_options.sources[]", 300, True)
            for s in _list(opts["sources"], "sources", 100)]
    if genre == "publicite":
        decl = opts.get("declinaisons") or ["16:9", "9:16", "1:1"]
        plan["declinaisons"] = []
        for ratio in _list(decl, "declinaisons", 8):
            ratio = _str(ratio, "declinaisons[]", 16, True)
            if not re.fullmatch(r"\d{1,3}:\d{1,3}", ratio):
                raise _bad("déclinaison : ratio ex. 9:16.")
            plan["declinaisons"].append(
                {"ratio": ratio, "safe_zone_percent": 5})
    return plan


def _script_breakdown(text: str) -> dict:
    """1125 : dépouillement Fountain/texte (INT/EXT, personnages)."""
    scenes, characters, locations = [], {}, set()
    current = None
    lines = text.splitlines()
    for raw in lines:
        line = raw.strip()
        match = re.match(
            r"^(INT\.?/EXT\.?|EXT\.?/INT\.?|INT\.|EXT\.|I/E\.)\s+"
            r"(.+?)(?:\s+-\s+(.+))?$", line, re.IGNORECASE)
        if match:
            location = match.group(2).strip().title()
            locations.add(location)
            current = {"scene_no": len(scenes) + 1,
                       "interior_exterior": match.group(1).upper(),
                       "location": location,
                       "time_of_day": (match.group(3) or "").strip()
                       .title() or None,
                       "characters": [], "dialogue_lines": 0}
            scenes.append(current)
            continue
        # Personnage Fountain : ligne tout en capitales courte,
        # suivie d'une ligne de dialogue non vide.
        if current is not None and line and len(line) <= 40 \
                and line == line.upper() \
                and re.search(r"[A-ZÀ-Þ]", line) \
                and not line.endswith((".", "!", "?", ":")):
            name = re.sub(r"\s*\(.*\)\s*$", "", line).title()
            characters[name] = characters.get(name, 0) + 1
            if name not in current["characters"]:
                current["characters"].append(name)
            current["dialogue_lines"] += 1
    if not scenes:
        raise _bad("Script : aucune scène INT./EXT. trouvée "
                   "(format Fountain attendu).")
    return {"scene_count": len(scenes), "scenes": scenes,
            "characters": [{"name": n, "dialogue_blocks": c}
                           for n, c in sorted(characters.items())],
            "locations": sorted(locations),
            "estimated_pages": round(len(lines) / 55.0, 2)}


_TAKE_STATUS = ("ok", "circled", "reject", "ng", "hold")


def _normalize_takes(value, asset_ids: set) -> list:
    takes = []
    seen = set()
    for entry in _list(value, "takes", 1000):
        if not isinstance(entry, dict):
            raise _bad("production.takes[] : objet attendu.")
        scene = _str(entry.get("scene"), "takes.scene", 40, True)
        shot = _str(entry.get("shot"), "takes.shot", 40, True)
        take_no = _num(entry.get("take_no"), "takes.take_no", 1,
                       999, integer=True)
        status = entry.get("status") or "ok"
        if status not in _TAKE_STATUS:
            raise _bad(f"takes.status hors {_TAKE_STATUS}.")
        asset_id = entry.get("asset_id")
        if asset_id is not None:
            asset_id = _str(asset_id, "takes.asset_id", 128, True)
            if asset_ids and asset_id not in asset_ids:
                raise ProductionError(
                    "asset_not_found",
                    f"Prise liée à un média absent : {asset_id}.")
        key = (scene, shot, take_no)
        if key in seen:
            raise _bad(f"Prise en double : {scene}/{shot} "
                       f"prise {take_no}.")
        seen.add(key)
        take = {"scene": scene, "shot": shot, "take_no": take_no,
                "status": status, "asset_id": asset_id,
                "rating": _num(entry.get("rating", 0),
                               "takes.rating", 0, 5, integer=True),
                "note": _str(entry.get("note"), "takes.note", 500)}
        if entry.get("peak_dbfs") is not None:
            take["peak_dbfs"] = _num(entry["peak_dbfs"],
                                     "takes.peak_dbfs", -120, 0)
        takes.append(take)
    return takes


def best_takes(takes: list) -> dict:
    """1131 : score explicite, reject jamais choisi."""
    groups: dict[tuple, list] = {}
    for take in takes:
        groups.setdefault((take["scene"], take["shot"]),
                          []).append(take)
    selected, empty = [], []
    for (scene, shot), group in sorted(groups.items()):
        candidates = [t for t in group
                      if t["status"] not in ("reject", "ng")]
        if not candidates:
            empty.append({"scene": scene, "shot": shot,
                          "reason_fr": "toutes les prises sont "
                                       "rejetées"})
            continue

        def score(t):
            value = t.get("rating", 0) * 10.0
            if t["status"] == "circled":
                value += 100.0
            peak = t.get("peak_dbfs")
            if peak is not None:
                value += 15.0 if -12.0 <= peak <= -3.0 else (
                    -20.0 if peak > -1.0 else 0.0)
            return value

        ranked = sorted(candidates,
                        key=lambda t: (-score(t), t["take_no"]))
        best = ranked[0]
        selected.append({
            "scene": scene, "shot": shot,
            "take_no": best["take_no"],
            "asset_id": best.get("asset_id"),
            "status": best["status"], "score": score(best),
            "score_rule_fr": "cerclée +100, étoiles x10, pic "
                             "audio sain -12..-3 dBFS +15, "
                             "pic > -1 dBFS -20 ; rejetée jamais "
                             "choisie",
            "alternatives": [t["take_no"] for t in ranked[1:]]})
    return {"selected": selected, "without_take": empty,
            "human_validation_required": True,
            "note_fr": "Sélection proposée, validation humaine "
                       "avant montage automatique."}


def _normalize_immersive(value) -> dict:
    if not isinstance(value, dict):
        raise _bad("production.immersive : objet attendu.")
    unknown = sorted(set(value) - {
        "projection", "layout", "fov_deg", "yaw_deg", "pitch_deg",
        "roll_deg", "title", "overlay", "camera_keyframes",
        "spatial_audio", "ambisonic", "stereo", "vr_target"})
    if unknown:
        raise _bad("production.immersive : clé(s) inconnue(s) "
                   + ", ".join(unknown))
    out: dict[str, Any] = {}
    projection = value.get("projection") or "equirect"
    if projection not in ("equirect", "cubemap", "flat", "fisheye",
                          "eac"):
        raise _bad("immersive.projection inconnue.")
    out["projection"] = projection
    layout = value.get("layout") or "mono"
    if layout not in ("mono", "sbs", "tb"):
        raise _bad("immersive.layout : mono|sbs|tb.")
    out["layout"] = layout
    out["fov_deg"] = _num(value.get("fov_deg", 90),
                          "immersive.fov_deg", 30, 180)
    # 1178/1179 : orientation bornée, yaw normalisé [-180,180).
    yaw = _num(value.get("yaw_deg", 0), "immersive.yaw_deg",
               -720, 720)
    out["yaw_deg"] = round((yaw + 180.0) % 360.0 - 180.0, 3)
    out["pitch_deg"] = _num(value.get("pitch_deg", 0),
                            "immersive.pitch_deg", -90, 90)
    out["roll_deg"] = _num(value.get("roll_deg", 0),
                           "immersive.roll_deg", -180, 180)
    # Recentrage horizon (1178) = annuler pitch/roll au rendu.
    out["recenter_filter"] = (
        f"v360=equirect:equirect:yaw={-out['yaw_deg']}:"
        f"pitch={-out['pitch_deg']}:roll={-out['roll_deg']}")
    out["preview_filter"] = (
        f"v360=equirect:flat:yaw={out['yaw_deg']}:"
        f"pitch={out['pitch_deg']}:roll={out['roll_deg']}:"
        f"h_fov={out['fov_deg']}:w=1280:h=720")
    if value.get("title") is not None:
        title = value["title"]
        if not isinstance(title, dict):
            raise _bad("immersive.title : {text, yaw_deg, pitch_deg}.")
        tyaw = _num(title.get("yaw_deg", 0), "title.yaw_deg",
                    -720, 720)
        out["title"] = {  # 1181 : wrap couture explicite
            "text": _str(title.get("text"), "title.text", 200, True),
            "yaw_deg": round((tyaw + 180.0) % 360.0 - 180.0, 3),
            "pitch_deg": _num(title.get("pitch_deg", 0),
                              "title.pitch_deg", -90, 90),
            "x_equirect": round(
                ((tyaw + 180.0) % 360.0) / 360.0, 6),
            "seam_wrap": True}
    if value.get("overlay") is not None:
        overlay = value["overlay"]
        if not isinstance(overlay, dict):
            raise _bad("immersive.overlay : {asset_id, yaw_deg, "
                       "pitch_deg, scale}.")
        oyaw = _num(overlay.get("yaw_deg", 0), "overlay.yaw_deg",
                    -720, 720)
        out["overlay"] = {  # 1183
            "asset_id": _str(overlay.get("asset_id"),
                             "overlay.asset_id", 128, True),
            "yaw_deg": round((oyaw + 180.0) % 360.0 - 180.0, 3),
            "pitch_deg": _num(overlay.get("pitch_deg", 0),
                              "overlay.pitch_deg", -90, 90),
            "scale": _num(overlay.get("scale", 0.25),
                          "overlay.scale", 0.01, 2),
            "x_equirect": round(
                ((oyaw + 180.0) % 360.0) / 360.0, 6),
            "seam_wrap": True}
    if value.get("camera_keyframes") is not None:
        frames = []
        for kf in _list(value["camera_keyframes"],
                        "camera_keyframes", 200):
            if not isinstance(kf, dict):
                raise _bad("camera_keyframes[] : objet attendu.")
            frames.append({
                "at_ms": _num(kf.get("at_ms"), "kf.at_ms", 0,
                              86_400_000, integer=True),
                "yaw_deg": _num(kf.get("yaw_deg", 0), "kf.yaw_deg",
                                -720, 720),
                "pitch_deg": _num(kf.get("pitch_deg", 0),
                                  "kf.pitch_deg", -90, 90),
                "fov_deg": _num(kf.get("fov_deg", 90),
                                "kf.fov_deg", 30, 180)})
        out["camera_keyframes"] = sorted(
            frames, key=lambda k: k["at_ms"])  # 1180
    if value.get("spatial_audio") is not None:
        sa = value["spatial_audio"]
        if not isinstance(sa, dict):
            raise _bad("immersive.spatial_audio : {azimuth_deg, "
                       "elevation_deg}.")
        azimuth = _num(sa.get("azimuth_deg", 0), "sa.azimuth_deg",
                       -180, 180)
        elevation = _num(sa.get("elevation_deg", 0),
                         "sa.elevation_deg", -90, 90)
        # 1184 : pan binaural approché equal-power + arrière atténué
        # (dit comme approximation, pas un HRTF mesuré).
        pan = math.sin(math.radians(azimuth))
        left = math.sqrt((1.0 - pan) / 2.0)
        right = math.sqrt((1.0 + pan) / 2.0)
        rear = 0.7 if abs(azimuth) > 90 else 1.0
        out["spatial_audio"] = {
            "azimuth_deg": azimuth, "elevation_deg": elevation,
            "gain_left": round(left * rear, 6),
            "gain_right": round(right * rear, 6),
            "method_fr": "equal-power + atténuation arrière 0,7 ; "
                         "approximation, pas un HRTF personnalisé"}
    if value.get("ambisonic") is not None:
        amb = value["ambisonic"]
        if not isinstance(amb, dict):
            raise _bad("immersive.ambisonic : {azimuth_deg, "
                       "elevation_deg, order}.")
        order = _num(amb.get("order", 1), "amb.order", 1, 3,
                     integer=True)
        azimuth = math.radians(_num(amb.get("azimuth_deg", 0),
                                    "amb.azimuth_deg", -180, 180))
        elevation = math.radians(_num(amb.get("elevation_deg", 0),
                                      "amb.elevation_deg", -90, 90))
        # 1185 : FOA SN3D/ACN (W,Y,Z,X), ordres supérieurs déclarés
        # non calculés ici (honnête).
        out["ambisonic"] = {
            "order": order, "channels": (order + 1) ** 2,
            "format": "ACN/SN3D",
            "foa_gains_wyzx": [
                round(1 / math.sqrt(2), 6),
                round(math.cos(elevation) * math.sin(azimuth), 6),
                round(math.sin(elevation), 6),
                round(math.cos(elevation) * math.cos(azimuth), 6)],
            "note_fr": "gains FOA calculés ; ordres 2-3 = nombre "
                       "de canaux seulement dans ce lot"}
    if value.get("stereo") is not None:
        stereo = value["stereo"]
        if not isinstance(stereo, dict):
            raise _bad("immersive.stereo : {layout, disparity_px, "
                       "width_px}.")
        slayout = stereo.get("layout") or "sbs"
        if slayout not in ("sbs", "tb", "anaglyph"):
            raise _bad("stereo.layout : sbs|tb|anaglyph.")
        disparity = _num(stereo.get("disparity_px", 0),
                         "stereo.disparity_px", -500, 500)
        width = _num(stereo.get("width_px", 1920),
                     "stereo.width_px", 16, 16384, integer=True)
        percent = abs(disparity) / width * 100.0
        out["stereo"] = {  # 1186/1187/1188
            "layout": slayout, "disparity_px": disparity,
            "width_px": width,
            "disparity_percent": round(percent, 4),
            "comfort_fr": ("confortable (≤1 % de la largeur)"
                           if percent <= 1.0 else
                           "risque de fatigue (>1 %) : réduire la "
                           "disparité/convergence"),
            "convert_filter": {
                "sbs": "stereo3d=sbsl:ml",
                "tb": "stereo3d=tbl:ml",
                "anaglyph": "stereo3d=sbsl:arbg"}[slayout]}
    if value.get("vr_target") is not None:
        target = value["vr_target"]
        if target not in ("quest", "youtube360", "generic"):
            raise _bad("immersive.vr_target : quest|youtube360|"
                       "generic.")
        out["vr_export"] = {  # 1189
            "target": target,
            "projection": out["projection"], "layout": out["layout"],
            "recommended": {"width": 3840, "height": 1920,
                            "fps": 30, "codec": "h264",
                            "audio": "aac 48 kHz"},
            "spatial_metadata_required": target == "youtube360",
            "note_fr": "preset de livraison ; le rendu passe par "
                       "render_create existant, lecture casque à "
                       "vérifier sur l'appareil"}
    return out


def normalize_production_patch(patch, *, assets: list,
                               bundle_root: Optional[Path]) -> dict:
    """Valide/normalise un patch production ; rien n'est écrit ici.

    ``assets`` : assets du bundle (ids, sha256, paths) ;
    ``bundle_root`` : pour revérifier les empreintes d'archive sur
    les fichiers réels (1140). Retourne le dict à fusionner dans
    ``doc["production"]`` (remplacement par clé de premier niveau).
    """
    if not isinstance(patch, dict) or not patch:
        raise _bad("production : objet non vide attendu.")
    unknown = sorted(set(patch) - {
        "genre", "genre_options", "shooting_log", "script_text",
        "takes", "archive", "supports", "monitoring_lut",
        "intl_audio", "variants", "immersive", "video_output",
        "immersive360_execute", "restauration_execute",
        "vision_execute",
        "dolby_vision"})
    if unknown:
        raise _bad("production : clé(s) inconnue(s) "
                   + ", ".join(unknown))
    asset_ids = {str(a.get("id")) for a in assets
                 if isinstance(a, dict)}
    out: dict[str, Any] = {}
    if patch.get("genre") is not None:
        genre = patch["genre"]
        if genre not in GENRE_PROFILES:
            raise _bad(f"production.genre hors {GENRE_IDS}.")
        out["genre_plan"] = _genre_plan(
            genre, patch.get("genre_options") or {})
    elif patch.get("genre_options") is not None:
        raise _bad("production.genre requis avec genre_options.")
    if patch.get("shooting_log") is not None:  # 1124
        entries, seen = [], set()
        for entry in _list(patch["shooting_log"], "shooting_log",
                           1000):
            if not isinstance(entry, dict):
                raise _bad("shooting_log[] : objet attendu.")
            scene = _str(entry.get("scene"), "log.scene", 40, True)
            shot = _str(entry.get("shot"), "log.shot", 40, True)
            take_no = _num(entry.get("take_no"), "log.take_no", 1,
                           999, integer=True)
            if (scene, shot, take_no) in seen:
                raise _bad(f"Journal : doublon {scene}/{shot} "
                           f"prise {take_no}.")
            seen.add((scene, shot, take_no))
            status = entry.get("status") or "ok"
            if status not in _TAKE_STATUS:
                raise _bad(f"shooting_log.status hors "
                           f"{_TAKE_STATUS}.")
            asset_id = entry.get("asset_id")
            if asset_id is not None:
                asset_id = _str(asset_id, "log.asset_id", 128, True)
                if asset_ids and asset_id not in asset_ids:
                    raise ProductionError(
                        "asset_not_found",
                        f"Journal lié à un média absent : "
                        f"{asset_id}.")
            entries.append({
                "scene": scene, "shot": shot, "take_no": take_no,
                "status": status, "asset_id": asset_id,
                "circled": status == "circled",
                "note": _str(entry.get("note"), "log.note", 500),
                "camera": _str(entry.get("camera"), "log.camera",
                               40),
                "lens_mm": (_num(entry["lens_mm"], "log.lens_mm",
                                 4, 2000)
                            if entry.get("lens_mm") is not None
                            else None)})
        # Trous de numérotation par scène/plan (continuité).
        gaps = []
        by_shot: dict[tuple, list] = {}
        for e in entries:
            by_shot.setdefault((e["scene"], e["shot"]),
                               []).append(e["take_no"])
        for (scene, shot), numbers in sorted(by_shot.items()):
            missing = [n for n in range(1, max(numbers) + 1)
                       if n not in numbers]
            if missing:
                gaps.append({"scene": scene, "shot": shot,
                             "missing_take_numbers": missing})
        out["shooting_log"] = {
            "entries": entries, "total": len(entries),
            "circled": sum(1 for e in entries if e["circled"]),
            "numbering_gaps": gaps,
            "unlinked_entries": sum(
                1 for e in entries if not e["asset_id"])}
    if patch.get("script_text") is not None:  # 1125
        text = patch["script_text"]
        if not isinstance(text, str) or not text.strip() \
                or len(text) > 200_000:
            raise _bad("production.script_text : texte Fountain "
                       "de 200 000 caractères max.")
        out["script"] = {
            "sha256": hashlib.sha256(
                text.encode("utf-8")).hexdigest(),
            "breakdown": _script_breakdown(text)}
    if patch.get("takes") is not None:  # 1130/1131
        takes = _normalize_takes(patch["takes"], asset_ids)
        out["takes"] = takes
        out["best_takes"] = best_takes(takes)
    if patch.get("supports") is not None:  # 1141
        supports = []
        for entry in _list(patch["supports"], "supports", 200):
            if not isinstance(entry, dict):
                raise _bad("supports[] : objet attendu.")
            kind = entry.get("kind")
            if kind not in ("lto", "disk", "nas", "tape", "cloud",
                            "ssd"):
                raise _bad("supports.kind : lto|disk|nas|tape|"
                           "cloud|ssd.")
            supports.append({
                "support_id": _str(entry.get("support_id"),
                                   "supports.support_id", 128, True),
                "kind": kind,
                "label": _str(entry.get("label"), "supports.label",
                              200, True),
                "location": _str(entry.get("location"),
                                 "supports.location", 200),
                "last_verified_at": (
                    _num(entry["last_verified_at"],
                         "supports.last_verified_at", 0, 4102444800,
                         integer=True)
                    if entry.get("last_verified_at") is not None
                    else None)})
        out["supports"] = supports
    if patch.get("archive") is not None:  # 1140
        archive = patch["archive"]
        if not isinstance(archive, dict):
            raise _bad("production.archive : {support_id, "
                       "asset_ids}.")
        wanted = archive.get("asset_ids")
        if wanted is None:
            wanted = sorted(asset_ids)
        wanted = [_str(a, "archive.asset_ids[]", 128, True)
                  for a in _list(wanted, "archive.asset_ids", 1000)]
        by_id = {str(a.get("id")): a for a in assets
                 if isinstance(a, dict)}
        manifest, missing, mismatched = [], [], []
        for asset_id in wanted:
            asset = by_id.get(asset_id)
            if asset is None:
                missing.append(asset_id)
                continue
            declared = asset.get("sha256")
            actual, size = None, None
            paths = asset.get("paths") or []
            if bundle_root is not None and paths:
                candidate = Path(bundle_root) / str(paths[0])
                # Confinement : jamais hors du bundle.
                try:
                    candidate.resolve().relative_to(
                        Path(bundle_root).resolve())
                except ValueError:
                    candidate = None
                if candidate is not None and candidate.is_file() \
                        and not candidate.is_symlink():
                    data = candidate.read_bytes()
                    actual = hashlib.sha256(data).hexdigest()
                    size = len(data)
            verified = bool(actual and declared
                            and actual == declared)
            if actual and declared and actual != declared:
                mismatched.append(asset_id)
            manifest.append({
                "asset_id": asset_id, "sha256_declared": declared,
                "sha256_actual": actual, "size_bytes": size,
                "verified": verified,
                "online": actual is not None})
        complete = bool(manifest) and not missing \
            and not mismatched \
            and all(m["verified"] for m in manifest)
        out["archive"] = {
            "support_id": _str(archive.get("support_id"),
                               "archive.support_id", 128),
            "manifest": manifest, "missing_asset_ids": missing,
            "mismatched_asset_ids": mismatched,
            "complete_verified": complete,
            "delete_originals_allowed": complete,
            "note_fr": ("Manifeste revérifié sur les fichiers du "
                        "bundle ; suppression des originaux "
                        "interdite tant que l'archive n'est pas "
                        "complète et vérifiée.") }
    if patch.get("monitoring_lut") is not None:  # 1165
        lut = patch["monitoring_lut"]
        if not isinstance(lut, dict):
            raise _bad("production.monitoring_lut : {target, "
                       "lut_name|asset_id, bypass}.")
        target = lut.get("target") or "programme"
        if target not in ("reference", "programme", "sdi", "hdmi",
                          "preview"):
            raise _bad("monitoring_lut.target inconnue.")
        asset_id = lut.get("asset_id")
        if asset_id is not None:
            asset_id = _str(asset_id, "lut.asset_id", 128, True)
            asset = next((a for a in assets
                          if str(a.get("id")) == asset_id), None)
            if asset is None:
                raise ProductionError(
                    "asset_not_found",
                    f"LUT monitoring : média absent {asset_id}.")
            paths = [str(p).lower() for p in asset.get("paths")
                     or []]
            if paths and not any(p.endswith(".cube")
                                 for p in paths):
                raise _bad("monitoring_lut.asset_id : fichier "
                           ".cube attendu.")
        out["monitoring_lut"] = {
            "target": target, "asset_id": asset_id,
            "lut_name": _str(lut.get("lut_name"), "lut.lut_name",
                             200),
            "bypass": bool(lut.get("bypass")),
            "intensity": _num(lut.get("intensity", 1.0),
                              "lut.intensity", 0, 1),
            "burned_into_export": False,
            "note_fr": "LUT d'affichage seulement, jamais gravée "
                       "dans l'export ; sortie SDI/HDMI réelle = "
                       "matériel requis (non promis)."}
        if not asset_id and not out["monitoring_lut"]["lut_name"]:
            raise _bad("monitoring_lut : lut_name ou asset_id "
                       "requis.")
    if patch.get("intl_audio") is not None:  # 1169
        tracks = []
        for entry in _list(patch["intl_audio"], "intl_audio", 64):
            if not isinstance(entry, dict):
                raise _bad("intl_audio[] : objet attendu.")
            role = entry.get("role")
            if role not in ("full", "me", "dialogue", "dub",
                            "commentary", "described"):
                raise _bad("intl_audio.role : full|me|dialogue|"
                           "dub|commentary|described.")
            language = _str(entry.get("language"),
                            "intl_audio.language", 16, True)
            if not re.fullmatch(r"[a-z]{2,3}(-[A-Z]{2})?",
                                language):
                raise _bad("intl_audio.language : code ex. fr, "
                           "en-US.")
            tracks.append({
                "track": _str(entry.get("track"), "intl_audio.track",
                              16, True),
                "language": language, "role": role,
                "loudness_target_lufs": _num(
                    entry.get("loudness_target_lufs", -23.0),
                    "intl_audio.loudness", -40, -5)})
        out["intl_audio"] = {
            "tracks": tracks,
            "languages": sorted({t["language"] for t in tracks}),
            "has_me": any(t["role"] == "me" for t in tracks)}
    if patch.get("variants") is not None:  # 1170
        variants = []
        for entry in _list(patch["variants"], "variants", 32):
            if not isinstance(entry, dict):
                raise _bad("variants[] : objet attendu.")
            kind = entry.get("kind")
            if kind not in ("censored", "uncensored", "broadcast",
                            "online"):
                raise _bad("variants.kind : censored|uncensored|"
                           "broadcast|online.")
            cuts = []
            for cut in _list(entry.get("cuts") or [],
                             "variants.cuts", 500):
                if not isinstance(cut, dict):
                    raise _bad("variants.cuts[] : objet attendu.")
                start = _num(cut.get("start_ms"), "cut.start_ms", 0,
                             86_400_000, integer=True)
                end = _num(cut.get("end_ms"), "cut.end_ms", 0,
                           86_400_000, integer=True)
                if end <= start:
                    raise _bad("variants.cuts : fin <= début.")
                cuts.append({"start_ms": start, "end_ms": end,
                             "reason": _str(cut.get("reason"),
                                            "cut.reason", 200)})
            variants.append({
                "variant_id": _str(entry.get("variant_id"),
                                   "variants.variant_id", 128, True),
                "kind": kind, "cuts": sorted(
                    cuts, key=lambda c: c["start_ms"]),
                "removed_ms": sum(c["end_ms"] - c["start_ms"]
                                  for c in cuts)})
        out["variants"] = variants
    if patch.get("immersive") is not None:
        out["immersive"] = _normalize_immersive(patch["immersive"])
    if patch.get("immersive360_execute") is not None:
        # Lot wave5 deg360 (1174-1190) : spec validé ici, exécution
        # ffmpeg réelle seulement à l'écriture approuvée
        # (media_tools._execute_organize), résultat mesuré stocké
        # dans production.immersive360_result.
        from yourcut.mcp.immersive360_wave5 import (
            Immersive360Error, normalize_immersive360)
        try:
            out["immersive360_execute"] = normalize_immersive360(
                patch["immersive360_execute"], asset_ids=asset_ids)
        except Immersive360Error as exc:
            raise ProductionError(exc.code, exc.message_fr) from None
    if patch.get("restauration_execute") is not None:
        # Lot wave6 restauration (330,331,332,343,643,645,647,648) :
        # spec validé ici, exécution ffmpeg/stdlib réelle non-IA
        # seulement à l'écriture approuvée (media_tools), résultat
        # mesuré dans production.restauration_result.
        from yourcut.mcp.restauration_wave6 import (
            RestaurationError, normalize_restauration)
        try:
            out["restauration_execute"] = normalize_restauration(
                patch["restauration_execute"], asset_ids=asset_ids)
        except RestaurationError as exc:
            raise ProductionError(exc.code, exc.message_fr) from None
    if patch.get("vision_execute") is not None:
        # Lot wave6 VISION (624,625,626,627,629,640,641,642,644) :
        # spec validé ici (625/626 refusés typés engine_unavailable
        # sans modèle réel, avant approbation), exécution locale
        # classique seulement à l'écriture approuvée
        # (media_tools._execute_organize), résultat mesuré stocké
        # dans production.vision_result.
        from yourcut.mcp.vision_wave6 import (
            VisionError, normalize_vision)
        try:
            out["vision_execute"] = normalize_vision(
                patch["vision_execute"], asset_ids=asset_ids)
        except VisionError as exc:
            raise ProductionError(exc.code, exc.message_fr) from None
    if patch.get("video_output") is not None:
        # 1162/1163/1164 wave2-z15 : fallback local fichier
        # clean-feed mesuré ; vraie sortie = matériel requis.
        from yourcut.mcp.local_fallback_z15 import (
            FallbackError, video_output_entry)
        spec = patch["video_output"]
        if not isinstance(spec, dict):
            raise _bad("production.video_output : objet attendu.")
        unknown_vo = sorted(set(spec) - {
            "target", "fallback", "width", "height", "fps",
            "pattern"})
        if unknown_vo:
            raise _bad("production.video_output : clé(s) "
                       "inconnue(s) " + ", ".join(unknown_vo))
        if spec.get("fallback") != "local":
            raise _bad(
                "production.video_output : sortie moniteur de "
                "référence/SDI/HDMI réelle = matériel + pilote "
                "+ clean feed requis (non promis) ; fallback="
                "local écrit une image clean-feed en fichier "
                "local mesuré, rien envoyé au matériel.")
        try:
            entry = video_output_entry(
                spec.get("target"),
                _num(spec.get("width", 1920), "video_output.width",
                     64, 3840, integer=True),
                _num(spec.get("height", 1080),
                     "video_output.height", 64, 2160,
                     integer=True),
                _num(spec.get("fps", 25), "video_output.fps",
                     1, 120),
                spec.get("pattern") or "color_bars")
        except FallbackError as exc:
            raise _bad(str(exc)) from None
        out["video_outputs"] = {entry["target"]: entry}
    if patch.get("dolby_vision") is not None:
        # 1167 wave2-z15 : sidecar HDR générique mesuré ;
        # encodage/apply Dolby Vision = licence requise.
        from yourcut.mcp.local_fallback_z15 import (
            FallbackError, hdr_sidecar_entry)
        spec = patch["dolby_vision"]
        if not isinstance(spec, dict):
            raise _bad("production.dolby_vision : objet attendu.")
        unknown_dv = sorted(set(spec) - {
            "fallback", "asset_id", "mode", "profile"})
        if unknown_dv:
            raise _bad("production.dolby_vision : clé(s) "
                       "inconnue(s) " + ", ".join(unknown_dv))
        mode = spec.get("mode") or "metadata_sidecar"
        profile = _num(spec.get("profile", 8),
                       "dolby_vision.profile", 4, 8, integer=True)
        if profile not in (4, 5, 7, 8):
            raise _bad("production.dolby_vision.profile : "
                       "4|5|7|8.")
        if mode in ("encode", "apply"):
            raise _bad(
                "production.dolby_vision : encodage/application "
                "Dolby Vision = licence Dolby requise et non "
                "vérifiée ; fallback=local "
                "mode=metadata_sidecar écrit un sidecar HDR "
                "générique mesuré, pas un RPU Dolby Vision.")
        if mode != "metadata_sidecar":
            raise _bad("production.dolby_vision.mode : "
                       "metadata_sidecar (fallback local) ; "
                       "encode/apply refusés sans licence.")
        if spec.get("fallback") != "local":
            raise _bad(
                "production.dolby_vision : fallback=local "
                "requis (sidecar HDR générique mesuré) ; "
                "métadonnées Dolby Vision réelles = licence "
                "Dolby requise.")
        if profile == 5:
            raise _bad(
                "production.dolby_vision : profil 5 sans couche "
                "de base refusé (lecture/sidecar impossibles "
                "sans licence Dolby).")
        asset_id = _str(spec.get("asset_id"),
                        "dolby_vision.asset_id", 128, True)
        asset = next((a for a in assets
                      if str(a.get("id")) == asset_id), None)
        if asset is None:
            raise ProductionError(
                "asset_not_found",
                f"Dolby Vision sidecar : média absent {asset_id}.")
        data = None
        if bundle_root is not None:
            for rel in asset.get("paths") or []:
                candidate = Path(bundle_root) / str(rel)
                try:
                    candidate.resolve().relative_to(
                        Path(bundle_root).resolve())
                except ValueError:
                    continue
                if candidate.is_file() \
                        and not candidate.is_symlink():
                    data = candidate.read_bytes()
                    break
        if data is None:
            raise ProductionError(
                "asset_not_found",
                "Dolby Vision sidecar : fichier asset absent "
                "ou hors ligne dans le bundle.")
        try:
            out["dolby_vision"] = hdr_sidecar_entry(
                asset_id, profile, data)
        except FallbackError as exc:
            raise _bad(
                "production.dolby_vision : mesure locale sur "
                f"image PNG seulement ({exc}).") from None
    return out


# ---------------------------------------------------------------------------
# Lecture : requête production (timeline_analyze)
# ---------------------------------------------------------------------------

_VIEWS = ("all", "genre", "shooting_log", "script", "takes",
          "best_takes", "archive", "supports", "monitoring_lut",
          "intl_audio", "variants", "immersive", "catalogue",
          "broadcast_gate", "conform", "sync", "video_output",
          "dolby_vision")


def validate_production_query(query) -> dict:
    if query is None:
        return {}
    if not isinstance(query, dict):
        raise _bad("production : objet de requête attendu.")
    unknown = sorted(set(query) - {
        "view", "sync_asset_ids", "sync_sources", "ltc_asset_id",
        "ltc_fps", "conform_format", "conform_text",
        "broadcast_gate", "catalogue_query", "immersive_asset_id",
        "camera_at_ms", "spatial_metadata"})
    if unknown:
        raise _bad("production (requête) : clé(s) inconnue(s) "
                   + ", ".join(unknown))
    view = query.get("view") or "all"
    if view not in _VIEWS:
        raise _bad(f"production.view hors {_VIEWS}.")
    out = {"view": view}
    if query.get("sync_asset_ids") is not None:
        out["sync_asset_ids"] = [
            _str(a, "sync_asset_ids[]", 128, True)
            for a in _list(query["sync_asset_ids"],
                           "sync_asset_ids", 16)]
        if len(out["sync_asset_ids"]) < 2:
            raise _bad("sync_asset_ids : 2 rushes minimum.")
    if query.get("sync_sources") is not None:
        sources = []
        for entry in _list(query["sync_sources"], "sync_sources",
                           64):
            if not isinstance(entry, dict):
                raise _bad("sync_sources[] : objet attendu.")
            sources.append({
                "asset_id": _str(entry.get("asset_id"),
                                 "sync.asset_id", 128, True),
                "recorder_id": _str(entry.get("recorder_id"),
                                    "sync.recorder_id", 64),
                "source_tc_ms": (
                    _num(entry["source_tc_ms"], "sync.source_tc_ms",
                         0, 86_400_000, integer=True)
                    if entry.get("source_tc_ms") is not None
                    else None),
                "drift_ppm": _num(entry.get("drift_ppm", 0),
                                  "sync.drift_ppm", -10000, 10000),
                "duration_ms": _num(entry.get("duration_ms", 0),
                                    "sync.duration_ms", 0,
                                    86_400_000, integer=True)})
        out["sync_sources"] = sources
    if query.get("ltc_asset_id") is not None:
        out["ltc_asset_id"] = _str(query["ltc_asset_id"],
                                   "ltc_asset_id", 128, True)
        out["ltc_fps"] = _num(query.get("ltc_fps", 25), "ltc_fps",
                              12, 60)
    if query.get("conform_format") is not None:
        if query["conform_format"] not in ("edl", "xml"):
            raise _bad("conform_format : edl|xml.")
        text = query.get("conform_text")
        if not isinstance(text, str) or not text.strip() \
                or len(text) > 500_000:
            raise _bad("conform_text requis (500 000 max).")
        out["conform_format"] = query["conform_format"]
        out["conform_text"] = text
    if query.get("broadcast_gate") is not None:
        gate = query["broadcast_gate"]
        if not isinstance(gate, dict):
            raise _bad("broadcast_gate : objet de mesures.")
        clean = {}
        for key, lo, hi in (("loudness_lufs", -60, 0),
                            ("true_peak_dbtp", -30, 3),
                            ("duration_s", 0, 86400)):
            if gate.get(key) is not None:
                clean[key] = _num(gate[key], f"gate.{key}", lo, hi)
        out["broadcast_gate"] = clean
    if query.get("catalogue_query") is not None:
        out["catalogue_query"] = _str(query["catalogue_query"],
                                      "catalogue_query", 200)
    if query.get("immersive_asset_id") is not None:
        out["immersive_asset_id"] = _str(
            query["immersive_asset_id"], "immersive_asset_id", 128,
            True)
    if query.get("camera_at_ms") is not None:
        out["camera_at_ms"] = _num(query["camera_at_ms"],
                                   "camera_at_ms", 0, 86_400_000,
                                   integer=True)
    if query.get("spatial_metadata"):
        out["spatial_metadata"] = True
    return out


def _tc_label(ms: int, fps: float) -> str:
    frames_total = round(ms / 1000.0 * fps)
    fps_int = max(1, round(fps))
    frames = frames_total % fps_int
    seconds = frames_total // fps_int
    return (f"{seconds // 3600:02d}:{seconds % 3600 // 60:02d}:"
            f"{seconds % 60:02d}:{frames:02d}")


def _sync_plan(sources: list, fps: float) -> dict:
    """1128/1129 : offsets par timecode externe + dérive mesurée."""
    with_tc = [s for s in sources if s.get("source_tc_ms")
               is not None]
    if not with_tc:
        return {"sources": sources, "common_window_ms": None,
                "note_fr": "Aucun timecode externe fourni : "
                           "utiliser sync_asset_ids (forme "
                           "d'onde) ou fournir source_tc_ms."}
    reference_tc = min(s["source_tc_ms"] for s in with_tc)
    planned = []
    for source in sources:
        if source.get("source_tc_ms") is None:
            planned.append({**source, "offset_ms": None,
                            "reason_fr": "pas de timecode externe"})
            continue
        offset = source["source_tc_ms"] - reference_tc
        drift_total = round(source.get("drift_ppm", 0)
                            * source.get("duration_ms", 0)
                            / 1_000_000.0, 3)
        planned.append({
            **source, "offset_ms": offset,
            "timeline_start_ms": offset,
            "source_tc": _tc_label(source["source_tc_ms"], fps),
            "drift_total_ms": drift_total,
            "drift_correction_fr": (
                f"étirer/comprimer de {-drift_total} ms sur "
                f"{source.get('duration_ms', 0)} ms"
                if drift_total else "aucune dérive déclarée")})
    starts = [p["offset_ms"] for p in planned
              if p.get("offset_ms") is not None]
    ends = [p["offset_ms"] + p.get("duration_ms", 0)
            for p in planned if p.get("offset_ms") is not None
            and p.get("duration_ms")]
    common = None
    if starts and ends:
        common = {"start_ms": max(starts), "end_ms": min(ends),
                  "duration_ms": max(0, min(ends) - max(starts))}
    recorders = sorted({s["recorder_id"] for s in sources
                        if s.get("recorder_id")})
    return {"reference_tc_ms": reference_tc, "sources": planned,
            "common_window_ms": common,
            "recorders": recorders,
            "recorder_count": len(recorders),
            "note_fr": "Offsets calculés depuis les timecodes "
                       "externes fournis (1128) ; dérive corrigée "
                       "seulement si drift_ppm mesuré fourni "
                       "(1129), jamais supposée."}


def parse_conform(fmt: str, text: str, assets: list,
                  timeline_clips: list) -> dict:
    """1134/1135 : plan de conformation EDL/XML (relink relu)."""
    events = []
    losses = []
    if fmt == "edl":
        for line in text.splitlines():
            match = re.match(
                r"^(\d{3,})\s+(\S+)\s+([VA])\s+(\w)\s+"
                r"(\d{2}:\d{2}:\d{2}:\d{2})\s+"
                r"(\d{2}:\d{2}:\d{2}:\d{2})\s+"
                r"(\d{2}:\d{2}:\d{2}:\d{2})\s+"
                r"(\d{2}:\d{2}:\d{2}:\d{2})", line.strip())
            if match:
                events.append({
                    "event": int(match.group(1)),
                    "reel": match.group(2),
                    "track": match.group(3),
                    "transition": match.group(4),
                    "source_in_tc": match.group(5),
                    "source_out_tc": match.group(6),
                    "record_in_tc": match.group(7),
                    "record_out_tc": match.group(8),
                    "clip_name": None})
            elif line.strip().startswith("* FROM CLIP NAME:"):
                name = line.split(":", 1)[1].strip()
                if events:
                    events[-1]["clip_name"] = name
            elif line.strip() and not line.strip().startswith(
                    ("TITLE:", "FCM:")):
                losses.append(line.strip()[:120])
        if not events:
            raise _bad("EDL : aucun événement CMX3600 reconnu.")
    else:
        try:
            root_el = ET.fromstring(text)
        except ET.ParseError as exc:
            raise _bad(f"XML illisible : {exc}") from None
        # FCPXML : asset-clip / clip ; xmeml : clipitem.
        for el in root_el.iter():
            tag = el.tag.rsplit("}", 1)[-1]
            if tag in ("asset-clip", "clip", "clipitem"):
                name = el.get("name")
                if name is None:
                    name_el = el.find("name")
                    name = name_el.text if name_el is not None \
                        else None
                events.append({
                    "event": len(events) + 1, "clip_name": name,
                    "start": el.get("start"),
                    "duration": el.get("duration"),
                    "ref": el.get("ref")})
            elif tag in ("effect", "filter", "transition"):
                losses.append(f"{tag} non conformé (rapporté)")
        if not events:
            raise _bad("XML : aucun clip FCPXML/xmeml reconnu.")
    names = {}
    for asset in assets:
        for path in asset.get("paths") or []:
            names[Path(str(path)).stem.casefold()] = asset.get("id")
            names[Path(str(path)).name.casefold()] = asset.get("id")
        if asset.get("name"):
            names[str(asset["name"]).casefold()] = asset.get("id")
    matched, missing = [], []
    for event in events:
        key = (event.get("clip_name") or event.get("reel")
               or "").casefold()
        asset_id = names.get(key) or names.get(
            Path(key).stem) if key else None
        if asset_id:
            matched.append({**event, "asset_id": asset_id})
        else:
            missing.append(event)
    return {"format": fmt, "events_total": len(events),
            "matched": matched, "missing": missing,
            "losses_fr": losses[:50],
            "timeline_clips_existing": len(timeline_clips),
            "applied": False,
            "note_fr": "Plan de conformation relu (relink par nom "
                       "de clip/bobine vers les assets du "
                       "projet) ; rien n'est appliqué sans "
                       "approbation d'écriture séparée."}


def spatial_metadata_xml(immersive: Mapping[str, Any]) -> str:
    """1195 : métadonnées sphériques GSpherical (XML généré)."""
    projection = immersive.get("projection", "equirect")
    stereo = {"mono": "mono", "sbs": "left-right",
              "tb": "top-bottom"}.get(immersive.get("layout",
                                                   "mono"), "mono")
    return (
        '<?xpacket begin="\ufeff" id="W5M0MpCehiHzreSzNTczkc9d"?>\n'
        '<x:xmpmeta xmlns:x="adobe:ns:meta/">\n'
        ' <rdf:RDF xmlns:rdf="http://www.w3.org/1999/02/22-rdf-'
        'syntax-ns#">\n'
        '  <rdf:Description rdf:about="" '
        'xmlns:GSpherical="http://ns.google.com/videos/1.0/'
        'spherical/">\n'
        '   <GSpherical:Spherical>true</GSpherical:Spherical>\n'
        '   <GSpherical:Stitched>true</GSpherical:Stitched>\n'
        f'   <GSpherical:ProjectionType>{projection}'
        '</GSpherical:ProjectionType>\n'
        f'   <GSpherical:StereoMode>{stereo}'
        '</GSpherical:StereoMode>\n'
        '  </rdf:Description>\n </rdf:RDF>\n</x:xmpmeta>\n'
        '<?xpacket end="w"?>')


def _classify_immersive(asset: Optional[dict]) -> dict:
    """1171/1191 : classification 360 depuis le probe réel."""
    if asset is None:
        return {"classified": False,
                "reason_fr": "immersive_asset_id absent du projet"}
    probe = asset.get("probe") or {}
    width = probe.get("width") or asset.get("width")
    height = probe.get("height") or asset.get("height")
    spherical = bool(probe.get("spherical")
                     or probe.get("projection"))
    ratio = (width / height) if width and height else None
    equirect = bool(ratio and abs(ratio - 2.0) < 0.02)
    return {"asset_id": asset.get("id"), "width": width,
            "height": height,
            "ratio": round(ratio, 4) if ratio else None,
            "spherical_metadata": spherical,
            "likely_equirect_360": equirect or spherical,
            "equirect_valid": equirect,
            "confidence_fr": (
                "métadonnée sphérique présente" if spherical else
                "heuristique ratio 2:1 seulement, confirmation "
                "humaine requise" if equirect else
                "pas un média 360 équirectangulaire détecté")}


def _camera_at(keyframes: list, at_ms: int) -> Optional[dict]:
    """1180 : interpolation linéaire yaw/pitch/fov à at_ms."""
    if not keyframes:
        return None
    if at_ms <= keyframes[0]["at_ms"]:
        return {**keyframes[0], "at_ms": at_ms}
    if at_ms >= keyframes[-1]["at_ms"]:
        return {**keyframes[-1], "at_ms": at_ms}
    for prev, nxt in zip(keyframes, keyframes[1:]):
        if prev["at_ms"] <= at_ms <= nxt["at_ms"]:
            span = nxt["at_ms"] - prev["at_ms"] or 1
            t = (at_ms - prev["at_ms"]) / span
            # Yaw : plus court chemin angulaire (couture).
            delta = (nxt["yaw_deg"] - prev["yaw_deg"] + 180) % 360 \
                - 180
            return {"at_ms": at_ms,
                    "yaw_deg": round(prev["yaw_deg"] + delta * t, 3),
                    "pitch_deg": round(
                        prev["pitch_deg"]
                        + (nxt["pitch_deg"] - prev["pitch_deg"]) * t,
                        3),
                    "fov_deg": round(
                        prev["fov_deg"]
                        + (nxt["fov_deg"] - prev["fov_deg"]) * t, 3)}
    return None


def production_view(*, doc: Mapping[str, Any], query: Mapping[str, Any],
                    assets: list, timeline_clips: list,
                    issues: list, duration_s: float, fps: float,
                    asset_path, bundle_root=None) -> dict:
    """Assemble la section production relue (timeline_analyze).

    ``asset_path(asset_id) -> Path|None`` : chemin confiné du
    fichier asset dans le bundle (sync forme d'onde / LTC réels).
    """
    stored = doc.get("production") \
        if isinstance(doc.get("production"), dict) else {}
    view = query.get("view") or "all"
    out: dict[str, Any] = {"stored_keys": sorted(stored)}
    if view in ("all", "genre"):
        out["genre_profiles"] = [
            {"genre": gid, **{k: p[k] for k in (
                "id_matrice", "name_fr", "fps", "loudness_lufs",
                "ratio", "duration_s", "sections_fr")}}
            for gid, p in GENRE_PROFILES.items()]
        out["genre_plan"] = stored.get("genre_plan")
    if view in ("all", "shooting_log"):
        out["shooting_log"] = stored.get("shooting_log")
    if view in ("all", "script"):
        out["script"] = stored.get("script")
    if view in ("all", "takes", "best_takes"):
        out["takes"] = stored.get("takes") or []
        out["best_takes"] = stored.get("best_takes") or best_takes(
            stored.get("takes") or [])
    if view in ("all", "archive"):
        out["archive"] = stored.get("archive")
    if view in ("all", "supports"):
        out["supports"] = stored.get("supports") or []
    if view in ("all", "monitoring_lut"):
        out["monitoring_lut"] = stored.get("monitoring_lut")
    if view in ("all", "video_output"):
        # 1162/1163/1164 : relecture mesurée sur disque.
        outputs = {}
        for target, entry in (stored.get("video_outputs")
                              or {}).items():
            checked = dict(entry) if isinstance(entry, dict) \
                else {}
            sha_on_disk = None
            if bundle_root is not None and checked.get("file"):
                candidate = Path(bundle_root) / str(
                    checked["file"])
                try:
                    candidate.resolve().relative_to(
                        Path(bundle_root).resolve())
                except ValueError:
                    candidate = None
                if candidate is not None and candidate.is_file() \
                        and not candidate.is_symlink():
                    sha_on_disk = hashlib.sha256(
                        candidate.read_bytes()).hexdigest()
            checked["sha256_on_disk"] = sha_on_disk
            checked["verified_on_disk"] = bool(
                sha_on_disk and sha_on_disk == checked.get("sha256"))
            outputs[target] = checked
        out["video_outputs"] = outputs
    if view in ("all", "dolby_vision"):
        out["dolby_vision"] = stored.get("dolby_vision")
    if view in ("all", "intl_audio"):
        out["intl_audio"] = stored.get("intl_audio")
    if view in ("all", "variants"):
        variants = stored.get("variants") or []
        out["variants"] = variants
        if len(variants) >= 2:
            out["variants_diff"] = {
                "removed_ms_by_variant": {
                    v["variant_id"]: v["removed_ms"]
                    for v in variants},
                "note_fr": "Coupes par variante ; sous-titres/"
                           "audio à resynchroniser à l'export."}
    if view in ("all", "immersive") or query.get(
            "immersive_asset_id") or query.get("spatial_metadata"):
        immersive = stored.get("immersive") or {}
        section = dict(immersive)
        section["preview_plan"] = {  # 1172/1190
            "mode": "spherique_draggable",
            "filter": immersive.get("preview_filter"),
            "webxr": "si l'appareil le supporte, sinon aperçu "
                     "plat draggable (jamais écran noir)",
            "yaw_deg": immersive.get("yaw_deg", 0),
            "pitch_deg": immersive.get("pitch_deg", 0),
            "fov_deg": immersive.get("fov_deg", 90)}
        section["edit_plan"] = {  # 1173/1193/1194
            "projection": immersive.get("projection", "equirect"),
            "layout": immersive.get("layout", "mono"),
            "correct_filter": immersive.get("recenter_filter"),
            "convert_filter": (  # 1192
                "v360=equirect:cubemap" if immersive.get(
                    "projection") == "equirect" else
                "v360=cubemap:equirect"),
            "note_fr": "Timeline consciente 360 : métadonnées à "
                       "préserver à l'export ; rendu via "
                       "render_create."}
        if query.get("camera_at_ms") is not None:
            section["camera_at"] = _camera_at(
                immersive.get("camera_keyframes") or [],
                query["camera_at_ms"])
        if query.get("immersive_asset_id"):
            asset = next((a for a in assets
                          if str(a.get("id"))
                          == query["immersive_asset_id"]), None)
            section["classification"] = _classify_immersive(asset)
        if query.get("spatial_metadata"):
            section["spatial_metadata_xml"] = \
                spatial_metadata_xml(immersive)
            section["spatial_metadata_note_fr"] = (
                "XML GSpherical généré (1195) ; injection dans le "
                "MP4 à l'export, reconnaissance lecteur à "
                "vérifier.")
        out["immersive"] = section
    if view in ("all", "catalogue") \
            or query.get("catalogue_query") is not None:
        needle = (query.get("catalogue_query") or "").casefold()
        items, by_hash = [], {}
        for asset in assets:
            org = asset.get("organization") or {}
            haystack = " ".join(str(v) for v in (
                asset.get("id"), asset.get("name"),
                asset.get("kind"), asset.get("sha256"),
                org.get("folder"), " ".join(org.get("tags") or []),
                " ".join(org.get("collections") or []))).casefold()
            if asset.get("sha256"):
                by_hash.setdefault(asset["sha256"], []).append(
                    asset.get("id"))
            if not needle or needle in haystack:
                items.append({
                    "asset_id": asset.get("id"),
                    "kind": asset.get("kind"),
                    "sha256": asset.get("sha256"),
                    "folder": org.get("folder"),
                    "tags": org.get("tags") or []})
        out["catalogue"] = {  # 1196 (index du projet, relu)
            "query": query.get("catalogue_query"),
            "items": items, "total": len(items),
            "duplicates_by_sha256": {
                h: ids for h, ids in by_hash.items()
                if len(ids) > 1},
            "note_fr": "Catalogue indexé sur les assets du "
                       "projet (hash/tags/dossiers) ; scan de "
                       "dossiers hors projet non fait sans "
                       "consentement."}
    if view in ("all", "broadcast_gate") \
            or query.get("broadcast_gate") is not None:
        gate_in = query.get("broadcast_gate") or {}
        plan = stored.get("genre_plan") or {}
        checks = []
        missing = [i for i in issues
                   if i.get("kind") in ("asset_missing",
                                        "asset_offline")]
        checks.append({"check": "medias_en_ligne",
                       "pass": not missing,
                       "detail_fr": f"{len(missing)} média(s) "
                                    "absent/hors ligne"})
        target_lufs = plan.get("loudness_lufs", -23.0)
        if gate_in.get("loudness_lufs") is not None:
            delta = abs(gate_in["loudness_lufs"] - target_lufs)
            checks.append({
                "check": "loudness", "pass": delta <= 0.5,
                "measured_lufs": gate_in["loudness_lufs"],
                "target_lufs": target_lufs,
                "detail_fr": f"écart {round(delta, 2)} LU "
                             "(tolérance 0,5)"})
        else:
            checks.append({"check": "loudness", "pass": None,
                           "detail_fr": "non mesuré : fournir "
                                        "broadcast_gate."
                                        "loudness_lufs (QA fichier)"})
        if gate_in.get("true_peak_dbtp") is not None:
            checks.append({
                "check": "true_peak",
                "pass": gate_in["true_peak_dbtp"] <= -1.0,
                "measured_dbtp": gate_in["true_peak_dbtp"]})
        target_dur = plan.get("duration_target_s")
        if target_dur:
            measured = gate_in.get("duration_s", duration_s)
            frame = 1.0 / fps if fps else 0.04
            checks.append({
                "check": "duree_exacte",
                "pass": abs(measured - target_dur) <= frame,
                "measured_s": measured,
                "target_s": target_dur})
        failed = [c for c in checks if c["pass"] is False]
        unmeasured = [c for c in checks if c["pass"] is None]
        out["broadcast_gate"] = {  # 1161
            "decision": ("no_go" if failed else
                         "go_sous_reserve_mesures"
                         if unmeasured else "go"),
            "checks": checks,
            "note_fr": "Porte go/no-go sur mesures fournies + "
                       "état réel de la timeline ; aucun envoi "
                       "diffusion sans accord explicite."}
    if query.get("conform_format"):
        out["conform"] = parse_conform(
            query["conform_format"], query["conform_text"],
            assets, timeline_clips)
    if query.get("sync_sources") or query.get("sync_asset_ids") \
            or query.get("ltc_asset_id"):
        sync: dict[str, Any] = {}
        if query.get("sync_sources"):
            sync["timecode_externe"] = _sync_plan(
                query["sync_sources"], fps)
        if query.get("sync_asset_ids"):
            # 1126 : corrélation forme d'onde réelle (multicam).
            from yourcut.mcp.multicam_ops import (
                MulticamError, audio_envelope, waveform_lag)
            ids = query["sync_asset_ids"]
            paths = [asset_path(a) for a in ids]
            if any(p is None for p in paths):
                raise ProductionError(
                    "asset_not_found",
                    "Sync rushes : un asset est absent ou hors "
                    "ligne dans le bundle.")
            try:
                reference = audio_envelope(paths[0])
                lags = [{"asset_id": ids[0], "lag_ms": 0,
                         "score": 1.0, "reference": True}]
                for asset_id, path in zip(ids[1:], paths[1:]):
                    result = waveform_lag(
                        reference, audio_envelope(path))
                    lags.append({"asset_id": asset_id, **result})
            except MulticamError as exc:
                raise ProductionError(exc.code, exc.message) \
                    from None
            sync["rushes_forme_onde"] = {
                "lags": lags,
                "method_fr": "corrélation d'enveloppe RMS "
                             "(±25 ms), même moteur que "
                             "multicam_create",
                "reliable": all(
                    lag["score"] >= 0.5 for lag in lags)}
        if query.get("ltc_asset_id"):
            path = asset_path(query["ltc_asset_id"])
            if path is None:
                raise ProductionError(
                    "asset_not_found",
                    "LTC : asset absent ou hors ligne.")
            sync["ltc"] = decode_ltc_asset(
                path, query.get("ltc_fps") or 25)
        out["sync"] = sync
    return out


# ---------------------------------------------------------------------------
# LTC (1127) : décodage biphase réel d'un signal propre
# ---------------------------------------------------------------------------

def decode_ltc_asset(path: Path, fps: float) -> dict:
    """Décode le timecode LTC d'une piste audio (ffmpeg -> PCM).

    Biphase-mark : transition à chaque frontière de bit, transition
    supplémentaire au milieu si bit=1. Trame 80 bits, mot de sync
    bits 64-79. Signal propre attendu (enregistrement LTC réel non
    dégradé) ; aucun timecode inventé si le sync est introuvable.
    """
    from yourcut.engines._proc import ProcError, run_bounded
    sample_rate = 48000
    try:
        proc = run_bounded(
            ["ffmpeg", "-hide_banner", "-nostdin",
             "-protocol_whitelist", "file", "-i", str(path),
             "-map", "0:a:0", "-vn", "-ac", "1",
             "-ar", str(sample_rate), "-t", "10",
             "-f", "s16le", "pipe:1"],
            timeout_s=60, binary=True,
            max_stdout_bytes=sample_rate * 10 * 2 + 4096)
    except (OSError, ProcError) as exc:
        raise ProductionError(
            "engine_unavailable",
            f"Décodage LTC impossible (ffmpeg) : {exc}") from None
    raw = proc.stdout if isinstance(proc.stdout, bytes) else b""
    if proc.returncode != 0 or len(raw) < sample_rate // 2:
        raise ProductionError(
            "media_unreadable",
            "LTC : piste audio absente ou trop courte.")
    count = len(raw) // 2
    samples = struct.unpack(f"<{count}h", raw[:count * 2])
    # Transitions (changements de signe, hystérésis simple).
    # Frontière virtuelle à l'échantillon 0 : la première cellule
    # de bit est ainsi mesurée comme les suivantes.
    transitions, sign = ([0] if abs(samples[0]) > 1000 else []), 0
    for index, value in enumerate(samples):
        current = 1 if value > 1000 else -1 if value < -1000 else 0
        if current and sign and current != sign:
            transitions.append(index)
        if current:
            sign = current
    if len(transitions) < 160:
        raise ProductionError(
            "ltc_not_found",
            "LTC : trop peu de transitions, pas un signal LTC.")
    intervals = [b - a for a, b in zip(transitions,
                                       transitions[1:])]
    # Demi-bit = plus petit intervalle fréquent ; bit = 2 demi-bits.
    half = sorted(intervals)[max(0, len(intervals) // 100)]
    if half <= 0:
        raise ProductionError("ltc_not_found", "LTC illisible.")
    # Reconstruire les bits : entre deux transitions, 1 demi-bit
    # signifie milieu de bit (bit=1 en cours), 2 demi-bits = bit 0
    # complet... on parcourt en cellules de demi-bit.
    bits: list[int] = []
    # Phase : la première transition est une frontière ou un milieu ;
    # on essaie les deux alignements et on garde celui dont le mot
    # de sync apparaît.
    sync_pattern = [0, 0, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 0, 1]

    def bits_for_offset(offset: int) -> list[int]:
        cells = []
        for interval in intervals[offset:]:
            cells.append(max(1, round(interval / half)))
        out_bits, i = [], 0
        while i < len(cells):
            if cells[i] >= 2:  # bit 0 : pas de transition médiane
                out_bits.append(0)
                i += 1
            elif i + 1 < len(cells) and cells[i + 1] == 1:
                out_bits.append(1)  # deux demi-bits
                i += 2
            else:
                break
        return out_bits

    frames = []
    for offset in (0, 1):
        candidate = bits_for_offset(offset)
        for start in range(0, max(0, len(candidate) - 79)):
            window = candidate[start:start + 80]
            if window[64:80] == sync_pattern:
                frames.append(window)
                break
        if frames:
            bits = candidate
            break
    if not frames:
        raise ProductionError(
            "ltc_not_found",
            "LTC : mot de synchronisation introuvable (signal "
            "dégradé ou pas du LTC) ; aucun timecode deviné.")
    frame = frames[0]

    def bcd(positions) -> int:
        return sum(frame[p] << i for i, p in enumerate(positions))

    frames_no = bcd([0, 1, 2, 3]) + 10 * bcd([8, 9])
    seconds = bcd([16, 17, 18, 19]) + 10 * bcd([24, 25, 26])
    minutes = bcd([32, 33, 34, 35]) + 10 * bcd([40, 41, 42])
    hours = bcd([48, 49, 50, 51]) + 10 * bcd([56, 57])
    drop = bool(frame[10])
    total_ms = round(((hours * 3600 + minutes * 60 + seconds)
                      + frames_no / fps) * 1000)
    return {"timecode": (f"{hours:02d}:{minutes:02d}:"
                         f"{seconds:02d}:{frames_no:02d}"),
            "hours": hours, "minutes": minutes,
            "seconds": seconds, "frames": frames_no,
            "fps_assumed": fps, "drop_frame": drop,
            "total_ms": total_ms,
            "half_bit_samples": half,
            "note_fr": "LTC décodé sur le signal audio réel de "
                       "l'asset (biphase, mot de sync vérifié) ; "
                       "signal dégradé = refus typé."}
