"""Aperçus QA MCP YourCut : planche-contact, paires avant/après, zones sûres.

Spécification : ``docs/audit-craft/etape8-qa-apercus.md`` §3 (avant/après),
§4 (planche-contact), §7 (zones sûres). Skill ``in-this-town-qa-video`` :
les aperçus ne remplacent jamais le visionnage complet, le champ
``unverified`` est obligatoire et non vide dans chaque résultat, aucune
publication n'est faite ici.

Principes, alignés sur le reste du noyau (``core/assets.py``, ``qa/``) :

- FFmpeg/ffprobe en processus séparés, jamais de shell, arguments construits
  depuis des nombres validés et bornés, environnement nettoyé, timeout.
- Chaque image produite est référencée par un ``id`` opaque (``art_…``) et
  son SHA-256. Le chemin réel ne sort que dans ``PreviewBundle.paths``,
  interne au noyau/MCP : ``to_public_dict()`` n'en contient aucun.
- Plafonds durs : 12 paires avant/après, 60 vignettes de planche-contact.
  Demander plus plafonne (et le dit), jamais l'inverse.
- Les zones sûres sont des fractions configurables versionnées, dessinées
  uniquement sur des copies d'aperçu (``drawbox``), jamais sur un export.
- Extraction déterministe : les timestamps sont calculés ici, chaque image
  est extraite à son instant exact, puis assemblée (``tile``/``hstack``).
  Aucun échantillonnage approximatif par le filtre ``fps``.
"""
from __future__ import annotations

import copy
import hashlib
import json
import math
import os
import re
import secrets
import shutil
import subprocess
import tempfile
from dataclasses import dataclass, field
from fractions import Fraction
from pathlib import Path

from yourcut.engines._confinement import reject_nested_manifest

__all__ = [
    "MAX_PAIRS",
    "MAX_TILES",
    "SAFE_ZONE_PROFILES",
    "SAFE_ZONE_VERSION",
    "BASE_UNVERIFIED",
    "PreviewError",
    "ArtifactRef",
    "PreviewBundle",
    "Previews",
    "safe_zone_profile",
    "check_safe_zones",
    "select_moments",
    "sheet_timestamps",
    "ensure_unverified",
]

MAX_PAIRS = 12          # plafond dur §3 : paires avant/après par plan
MAX_TILES = 60          # plafond dur §4 : vignettes par planche-contact
SAFE_ZONE_VERSION = 1   # version des fractions ci-dessous (§7, à revalider)

# Fractions de la largeur/hauteur recouvertes par l'interface des apps.
# Valeurs de départ prudentes de la spécification §7, pas des mesures :
# les apps évoluent, d'où le rappel permanent dans ``unverified``.
SAFE_ZONE_PROFILES = {
    "shorts": {"top": 0.10, "bottom": 0.22, "right": 0.12, "left": 0.04},
    "tiktok": {"top": 0.12, "bottom": 0.25, "right": 0.14, "left": 0.04},
    "reels": {"top": 0.12, "bottom": 0.28, "right": 0.14, "left": 0.04},
    "youtube": {"top": 0.05, "bottom": 0.10, "right": 0.05, "left": 0.05},
}

BASE_UNVERIFIED = (
    "Visionnage complet de la vidéo (les aperçus ne le remplacent pas)",
    "Zones sûres non revalidées sur les apps réelles (elles évoluent)",
    "Lisibilité sur l'appareil réel de Nlox",
    "Visages/texte hors boîtes fournies : aucune détection automatique",
)

_ART_ID_RE = re.compile(r"^art_[0-9a-f]{24}$")
_TEXT_KINDS = ("text", "subtitle", "title", "caption")
_MIN_TEXT_HEIGHT = 0.025  # §5.5 : < 2,5 % de la hauteur = illisible en petit


class PreviewError(Exception):
    """Échec d'environnement ou entrée invalide, pas un verdict QA."""


def ensure_unverified(result, extra=()):
    """Garantit ``result["unverified"]`` non vide (règle du skill QA).

    Fusionne la base obligatoire, l'existant et ``extra``, sans doublon.
    Même un appelant qui passe une liste vide obtient la base.
    """
    merged = []
    existing = result.get("unverified") if isinstance(result, dict) else None
    for item in (*BASE_UNVERIFIED, *(existing or ()), *(extra or ())):
        if isinstance(item, str) and item and item not in merged:
            merged.append(item)
    result["unverified"] = merged
    return result


@dataclass(frozen=True)
class ArtifactRef:
    """Référence publique d'une image d'aperçu : id + hash, aucun chemin."""

    id: str
    sha256: str
    kind: str
    mime: str
    width: int
    height: int
    bytes: int

    def to_public_dict(self):
        return {"id": self.id, "sha256": self.sha256, "kind": self.kind,
                "mime": self.mime, "width": self.width,
                "height": self.height, "bytes": self.bytes}


@dataclass
class PreviewBundle:
    """Résultat MCP-ready + correspondance interne id -> chemin.

    ``paths`` sert au noyau pour servir/stocker les images ; il ne doit
    jamais être sérialisé vers l'IA. ``to_public_dict()`` est la seule
    sortie publique et contient toujours ``unverified`` non vide.
    """

    result: dict
    paths: dict = field(default_factory=dict)

    def to_public_dict(self):
        return ensure_unverified(copy.deepcopy(self.result))


def _num(value, name, lo, hi):
    if isinstance(value, bool) or not isinstance(value, (int, float)) \
            or not math.isfinite(value) or not (lo <= value <= hi):
        raise PreviewError(f"{name} hors bornes [{lo}, {hi}]")
    return float(value)


def _int(value, name, lo, hi):
    if isinstance(value, bool) or not isinstance(value, int) \
            or not (lo <= value <= hi):
        raise PreviewError(f"{name} hors bornes [{lo}, {hi}]")
    return value


def safe_zone_profile(name):
    """Profil de zones sûres (copie) + rectangle sûr normalisé."""
    if not isinstance(name, str) or name not in SAFE_ZONE_PROFILES:
        raise PreviewError(
            f"profil de zones sûres inconnu: {name!r} "
            f"(connus: {', '.join(sorted(SAFE_ZONE_PROFILES))})")
    zones = dict(SAFE_ZONE_PROFILES[name])
    return {
        "name": name,
        "version": SAFE_ZONE_VERSION,
        "zones": zones,
        "safe_rect": {
            "x": zones["left"], "y": zones["top"],
            "w": round(1 - zones["left"] - zones["right"], 6),
            "h": round(1 - zones["top"] - zones["bottom"], 6),
        },
    }


def _validate_box(box, index):
    if not isinstance(box, dict):
        raise PreviewError(f"boîte {index}: objet attendu")
    x = _num(box.get("x"), f"boîte {index}.x", 0, 1)
    y = _num(box.get("y"), f"boîte {index}.y", 0, 1)
    w = _num(box.get("w"), f"boîte {index}.w", 0.001, 1)
    h = _num(box.get("h"), f"boîte {index}.h", 0.001, 1)
    if x + w > 1.001 or y + h > 1.001:
        raise PreviewError(f"boîte {index}: dépasse l'image")
    box_id = box.get("id", f"box_{index}")
    if not isinstance(box_id, str) or not box_id or len(box_id) > 64:
        raise PreviewError(f"boîte {index}: id invalide")
    kind = box.get("kind", "text")
    if not isinstance(kind, str) or len(kind) > 32:
        raise PreviewError(f"boîte {index}: kind invalide")
    return {"id": box_id, "kind": kind, "x": x, "y": y, "w": w, "h": h}


def check_safe_zones(boxes, profile="shorts", at_s=None):
    """Intersecte des boîtes normalisées (0..1) avec les zones du profil.

    Toute intersection est un ``warn`` avec la fraction de la boîte
    recouverte ; un texte plus bas que 2,5 % de la hauteur est aussi un
    ``warn`` (lisibilité téléphone, §5.5). Ne juge aucun contenu.
    """
    prof = safe_zone_profile(profile)
    zones = prof["zones"]
    if boxes is None:
        boxes = []
    if not isinstance(boxes, (list, tuple)) or len(boxes) > 200:
        raise PreviewError("boîtes: liste de 200 maximum attendue")
    if at_s is not None:
        at_s = _num(at_s, "at_s", 0, 86400)
    risks = []
    for index, raw in enumerate(boxes):
        box = _validate_box(raw, index)
        hit = []
        if box["y"] < zones["top"]:
            hit.append("top")
        if box["y"] + box["h"] > 1 - zones["bottom"]:
            hit.append("bottom")
        if box["x"] < zones["left"]:
            hit.append("left")
        if box["x"] + box["w"] > 1 - zones["right"]:
            hit.append("right")
        if hit:
            safe = prof["safe_rect"]
            ix = max(0.0, min(box["x"] + box["w"], safe["x"] + safe["w"])
                     - max(box["x"], safe["x"]))
            iy = max(0.0, min(box["y"] + box["h"], safe["y"] + safe["h"])
                     - max(box["y"], safe["y"]))
            covered = 1.0 - (ix * iy) / (box["w"] * box["h"])
            risk = {
                "code": "safe_zone_text" if box["kind"] in _TEXT_KINDS
                        else "safe_zone_box",
                "severity": "warn",
                "box_id": box["id"],
                "zones": hit,
                "covered_fraction": round(min(max(covered, 0.0), 1.0), 3),
                "detail_fr": (
                    f"« {box['id']} » recouvert par la zone "
                    f"{'/'.join(hit)} du profil {profile}"),
            }
            if at_s is not None:
                risk["at_s"] = round(at_s, 3)
            risks.append(risk)
        if box["kind"] in _TEXT_KINDS and box["h"] < _MIN_TEXT_HEIGHT:
            risk = {
                "code": "text_too_small", "severity": "warn",
                "box_id": box["id"],
                "detail_fr": (
                    f"« {box['id']} » : hauteur {box['h'] * 100:.1f} % de "
                    f"l'image, illisible en petit format"),
            }
            if at_s is not None:
                risk["at_s"] = round(at_s, 3)
            risks.append(risk)
    return ensure_unverified({
        "profile": prof, "checked": len(boxes), "risks": risks,
    })


def select_moments(moments, duration_s, max_pairs=MAX_PAIRS,
                   include_first_last=True, end_margin_s=0.05):
    """Choisit au plus ``max_pairs`` (plafond dur 12) instants avant/après.

    Priorité aux plus gros changements (``priority`` décroissante),
    première et dernière image toujours réservées si demandé (§3),
    doublons à moins de 0,2 s fusionnés en gardant la plus forte priorité,
    instants bornés à ``duration_s - end_margin_s`` (la dernière image
    commence avant la fin du conteneur, surtout à bas fps). Renvoie
    ``(sélection triée par temps, nombre écarté)`` ; chaque élément porte
    ``clamped`` si borné.
    """
    duration_s = _num(duration_s, "duration_s", 0.05, 86400)
    end_margin_s = _num(end_margin_s, "end_margin_s", 0, 5)
    if isinstance(max_pairs, bool) or not isinstance(max_pairs, int) \
            or max_pairs < 1:
        raise PreviewError("max_pairs: entier >= 1 attendu")
    cap = min(max_pairs, MAX_PAIRS)
    last_t = max(duration_s - end_margin_s, 0.0)
    cleaned = []
    for index, raw in enumerate(moments or []):
        if not isinstance(raw, dict) or "at_s" not in raw:
            raise PreviewError(f"moment {index}: objet avec at_s attendu")
        at = _num(raw["at_s"], f"moment {index}.at_s", -86400, 86400)
        priority = _num(raw.get("priority", 0), f"moment {index}.priority",
                        -1e6, 1e6)
        reason = raw.get("reason", "")
        if not isinstance(reason, str) or len(reason) > 200:
            raise PreviewError(f"moment {index}: reason invalide")
        clamped = not (0.0 <= at <= last_t)
        cleaned.append({"at_s": round(min(max(at, 0.0), last_t), 3),
                        "priority": priority, "reason": reason,
                        "clamped": clamped})
    # Dédoublonnage : tri par priorité, on garde le premier de chaque grappe.
    kept = []
    for moment in sorted(cleaned, key=lambda m: -m["priority"]):
        if all(abs(moment["at_s"] - other["at_s"]) >= 0.2 - 1e-9
               for other in kept):
            kept.append(moment)
    dropped = len(cleaned) - len(kept)
    # Première/dernière image exactes, toujours réservées ; les moments
    # trop proches d'elles sont écartés plutôt que de les remplacer.
    reserved = []
    if include_first_last and cap >= 2:
        reserved = [
            {"at_s": 0.0, "priority": 0.0, "reason": "première image",
             "clamped": False},
            {"at_s": round(last_t, 3), "priority": 0.0,
             "reason": "dernière image", "clamped": False},
        ]
    rest = [m for m in kept
            if all(abs(m["at_s"] - r["at_s"]) >= 0.2 - 1e-9
                   for r in reserved)]
    dropped += len(kept) - len(rest)
    rest.sort(key=lambda m: -m["priority"])
    slots = max(cap - len(reserved), 0)
    selected = reserved + rest[:slots]
    dropped += max(len(rest) - slots, 0)
    selected.sort(key=lambda m: m["at_s"])
    return selected, dropped


def sheet_timestamps(duration_s, interval_s, max_tiles=MAX_TILES,
                     end_margin_s=0.05):
    """Instants des vignettes + intervalle effectif (plafond dur 60).

    Si l'intervalle demandé produirait plus de vignettes que le plafond,
    il est élargi pour couvrir toute la durée avec ``max_tiles`` images.
    """
    duration_s = _num(duration_s, "duration_s", 0.05, 86400)
    interval_s = _num(interval_s, "interval_s", 0.05, 3600)
    end_margin_s = _num(end_margin_s, "end_margin_s", 0, 5)
    if isinstance(max_tiles, bool) or not isinstance(max_tiles, int) \
            or max_tiles < 1:
        raise PreviewError("max_tiles: entier >= 1 attendu")
    cap = min(max_tiles, MAX_TILES)
    effective = interval_s
    if math.ceil(duration_s / effective) > cap:
        effective = duration_s / cap
    if duration_s <= effective:
        return [round(duration_s / 2, 3)], effective
    count = min(cap, math.ceil(duration_s / effective))
    last_t = max(duration_s - end_margin_s, 0.0)
    return [round(min(i * effective, last_t), 3)
            for i in range(count)], effective


def _even(value):
    value = int(round(value))
    return max(2, value - value % 2)


def _timecode_label(at_s):
    minutes, seconds = divmod(at_s, 60)
    return f"{int(minutes):02d}:{seconds:04.1f}"


class Previews:
    """Fabrique d'aperçus dans un dossier de sortie interne au noyau."""

    def __init__(self, out_dir, ffmpeg="ffmpeg", ffprobe="ffprobe",
                 timeout=180):
        self.out_dir = os.path.abspath(str(out_dir))
        os.makedirs(self.out_dir, exist_ok=True)
        self.ffmpeg = ffmpeg
        self.ffprobe = ffprobe
        self.timeout = _int(timeout, "timeout", 1, 3600)

    # -- infrastructure -------------------------------------------------
    def _run(self, binary, args):
        env = {"PATH": os.environ.get("PATH", "/usr/bin:/bin")}
        try:
            proc = subprocess.run(
                [binary, *args], stdin=subprocess.DEVNULL,
                stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                timeout=self.timeout, env=env, check=False)
        except FileNotFoundError as exc:
            raise PreviewError(f"binaire introuvable: {binary}") from exc
        except subprocess.TimeoutExpired as exc:
            raise PreviewError(
                f"timeout après {self.timeout}s: {binary}") from exc
        if len(proc.stdout) + len(proc.stderr) > 8 * 1024 * 1024:
            raise PreviewError("sortie FFmpeg au-delà du plafond")
        return proc

    def _probe(self, path):
        path = os.path.abspath(str(path))
        if not os.path.isfile(path):
            raise PreviewError("vidéo introuvable")
        # Confinement HLS/MLT : une playlist/manifest (même renommé)
        # ferait ouvrir par ffmpeg des segments hors du bundle, voire
        # distants. Refus avant tout décodage, comme les moteurs.
        try:
            reject_nested_manifest(Path(path))
        except ValueError:
            raise PreviewError(
                "playlist/manifest refusé comme source d'aperçu "
                "(références imbriquées hors confinement)") from None
        proc = self._run(self.ffprobe, [
            "-v", "error", "-protocol_whitelist", "file", "-show_entries",
            "stream=codec_type,width,height,avg_frame_rate,duration",
            "-show_entries", "format=duration", "-of", "json", path])
        try:
            data = json.loads(proc.stdout.decode("utf-8", "replace"))
            video = next(s for s in data["streams"]
                         if s.get("codec_type") == "video")
            width, height = int(video["width"]), int(video["height"])
            duration = float(data.get("format", {}).get("duration")
                             or video.get("duration"))
        except (ValueError, KeyError, TypeError, StopIteration) as exc:
            raise PreviewError("ffprobe n'a pas pu lire la vidéo") from exc
        if width <= 0 or height <= 0 or not math.isfinite(duration) \
                or duration <= 0:
            raise PreviewError("vidéo sans image ou sans durée")
        try:
            fps = Fraction(video.get("avg_frame_rate") or "0/1")
            if fps <= 0:
                fps = None
        except (ValueError, ZeroDivisionError):
            fps = None
        return {"path": path, "width": width, "height": height,
                "duration_s": duration, "fps": fps}

    def _source_public(self, probe):
        fps = probe["fps"]
        return {"width": probe["width"], "height": probe["height"],
                "duration_s": round(probe["duration_s"], 3),
                "fps": ({"num": fps.numerator, "den": fps.denominator}
                        if fps else None)}

    def _ref(self, path, kind, mime):
        digest = hashlib.sha256()
        with open(path, "rb") as fh:
            for chunk in iter(lambda: fh.read(1 << 20), b""):
                digest.update(chunk)
        proc = self._run(self.ffprobe, [
            "-v", "error", "-protocol_whitelist", "file",
            "-show_entries", "stream=width,height",
            "-of", "json", path])
        try:
            stream = json.loads(
                proc.stdout.decode("utf-8", "replace"))["streams"][0]
            width, height = int(stream["width"]), int(stream["height"])
        except (ValueError, KeyError, IndexError, TypeError) as exc:
            raise PreviewError("image produite illisible") from exc
        art_id = "art_" + secrets.token_hex(12)
        assert _ART_ID_RE.match(art_id)
        return ArtifactRef(id=art_id, sha256=digest.hexdigest(), kind=kind,
                           mime=mime, width=width, height=height,
                           bytes=os.path.getsize(path))

    def _publish(self, tmp_path, kind, mime, ext):
        """Déplace l'image finie sous son nom d'artefact, renvoie (ref, chemin)."""
        ref = self._ref(tmp_path, kind, mime)
        final = os.path.join(self.out_dir, ref.id + ext)
        os.replace(tmp_path, final)
        return ref, final

    def _safe_zone_filters(self, profile_name, width, height):
        zones = safe_zone_profile(profile_name)["zones"]

        def box(x, y, w, h, color, thickness="fill"):
            return (f"drawbox=x={x}:y={y}:w={max(w, 1)}:h={max(h, 1)}"
                    f":color={color}:t={thickness}")

        top = int(height * zones["top"])
        bottom = int(height * zones["bottom"])
        left = int(width * zones["left"])
        right = int(width * zones["right"])
        border = max(2, width // 180)
        return [
            box(0, 0, width, top, "red@0.30"),
            box(0, height - bottom, width, bottom, "red@0.30"),
            box(0, 0, left, height, "red@0.30"),
            box(width - right, 0, right, height, "red@0.30"),
            box(left, top, width - left - right, height - top - bottom,
                "lime@0.9", border),
        ]

    def _label_filter(self, text, width):
        escaped = text.replace("\\", "\\\\").replace(":", "\\:") \
                      .replace("'", "\\'")
        fontsize = max(12, width // 14)
        return (f"drawtext=text='{escaped}':x=6:y=6:fontsize={fontsize}"
                f":fontcolor=white:box=1:boxcolor=black@0.55:boxborderw=4")

    def _extract_frame(self, probe, at_s, width, out_path, extra_filters=()):
        height = _even(width * probe["height"] / probe["width"])
        filters = [f"scale={width}:{height}", *extra_filters]
        proc = self._run(self.ffmpeg, [
            "-v", "error", "-y", "-protocol_whitelist", "file",
            "-ss", f"{at_s:.3f}", "-i", probe["path"],
            "-frames:v", "1", "-vf", ",".join(filters), out_path])
        if proc.returncode != 0 or not os.path.isfile(out_path) \
                or os.path.getsize(out_path) == 0:
            raise PreviewError(
                "extraction d'image échouée: "
                + proc.stderr.decode("utf-8", "replace")[:200])
        return height

    @staticmethod
    def _end_margin(probe):
        # La dernière image commence ~1/fps avant la fin du conteneur ;
        # chercher après elle ne rend aucune image (prouvé à 10 fps).
        fps = probe["fps"]
        return max(0.05, 1.5 / float(fps)) if fps else 0.1

    # -- aperçu unique ----------------------------------------------------
    def preview_frame(self, video, at_s=0.0, width=540, safe_zone=None,
                      boxes=None):
        """Une image à ``at_s`` (borné à la durée), zones sûres en option."""
        probe = self._probe(video)
        at_s = _num(at_s, "at_s", 0, 86400)
        width = _even(_int(width, "width", 90, 2160))
        last_t = max(probe["duration_s"] - self._end_margin(probe), 0.0)
        clamped = at_s > last_t
        at = min(at_s, last_t)
        height = _even(width * probe["height"] / probe["width"])
        filters = []
        if safe_zone is not None:
            filters += self._safe_zone_filters(safe_zone, width, height)
        tmp = os.path.join(self.out_dir, f".tmp-{secrets.token_hex(6)}.png")
        try:
            self._extract_frame(probe, at, width, tmp, filters)
            ref, final = self._publish(tmp, "preview_frame", "image/png",
                                       ".png")
        finally:
            if os.path.exists(tmp):
                os.remove(tmp)
        risks = (check_safe_zones(boxes, safe_zone or "shorts", at_s=at)
                 ["risks"] if boxes else [])
        result = ensure_unverified({
            "kind": "preview_frame",
            "frame": ref.to_public_dict(),
            "at_s": round(at, 3), "clamped": clamped,
            "safe_zone_profile": safe_zone,
            "source": self._source_public(probe),
            "risks": risks,
        })
        return PreviewBundle(result=result, paths={ref.id: final})

    # -- planche-contact --------------------------------------------------
    def contact_sheet(self, video, interval_s=2.0, max_tiles=MAX_TILES,
                      columns=None, tile_width=270, flags=None,
                      safe_zone=None):
        """Grille de vignettes horodatées résumant toute la timeline (§4).

        ``flags`` : intervalles QA ``{start_s, end_s, severity}`` ; la
        vignette dont l'instant tombe dedans reçoit une bordure rouge
        (``fail``) ou orange (``warn``).
        """
        probe = self._probe(video)
        tile_width = _even(_int(tile_width, "tile_width", 60, 1080))
        timestamps, effective = sheet_timestamps(
            probe["duration_s"], interval_s, max_tiles=max_tiles,
            end_margin_s=self._end_margin(probe))
        cols = (_int(columns, "columns", 1, 12) if columns is not None
                else min(6, max(1, math.ceil(math.sqrt(len(timestamps))))))
        rows = math.ceil(len(timestamps) / cols)
        # Échelle adaptée (§4) : planche bornée à ~6 Mpx pour rester
        # légère à transmettre (~2 Mo JPEG), vignettes réduites si besoin.
        while tile_width > 90 and cols * rows * tile_width * _even(
                tile_width * probe["height"] / probe["width"]) > 6_000_000:
            tile_width = _even(tile_width * 0.85)
        tile_height = _even(tile_width * probe["height"] / probe["width"])
        flag_map = self._flag_map(flags, timestamps)
        zone_filters = (self._safe_zone_filters(safe_zone, tile_width,
                                                tile_height)
                        if safe_zone is not None else [])
        extra_unverified = ["Plans entre les vignettes non montrés"]
        try:
            ref, final = self._build_sheet(
                probe, timestamps, cols, rows, tile_width, flag_map,
                zone_filters, labels=True)
        except PreviewError:
            # Police/drawtext indisponible : planche sans timecodes
            # incrustés plutôt qu'aucune planche, et on le dit.
            ref, final = self._build_sheet(
                probe, timestamps, cols, rows, tile_width, flag_map,
                zone_filters, labels=False)
            extra_unverified.append(
                "Timecodes non incrustés (drawtext/police indisponible)")
        result = ensure_unverified({
            "kind": "contact_sheet",
            "sheet": ref.to_public_dict(),
            "tile_count": len(timestamps), "columns": cols, "rows": rows,
            "tile_width": tile_width, "tile_height": tile_height,
            "interval_s": round(effective, 3),
            "timestamps_s": timestamps,
            "flagged": [{"index": i, "at_s": timestamps[i],
                         "severity": sev}
                        for i, sev in sorted(flag_map.items())],
            "safe_zone_profile": safe_zone,
            "source": self._source_public(probe),
            "risks": [],
        }, extra=extra_unverified)
        return PreviewBundle(result=result, paths={ref.id: final})

    def _flag_map(self, flags, timestamps):
        flag_map = {}
        for index, raw in enumerate(flags or []):
            if not isinstance(raw, dict):
                raise PreviewError(f"flag {index}: objet attendu")
            start = _num(raw.get("start_s"), f"flag {index}.start_s",
                         0, 86400)
            end = _num(raw.get("end_s"), f"flag {index}.end_s", 0, 86400)
            severity = raw.get("severity", "warn")
            if severity not in ("warn", "fail") or end < start:
                raise PreviewError(f"flag {index}: sévérité/intervalle invalide")
            for i, at in enumerate(timestamps):
                if start <= at <= end and (
                        flag_map.get(i) != "fail" or severity == "fail"):
                    flag_map[i] = severity
        return flag_map

    def _build_sheet(self, probe, timestamps, cols, rows, tile_width,
                     flag_map, zone_filters, labels):
        work = tempfile.mkdtemp(prefix=".sheet-", dir=self.out_dir)
        try:
            for i, at in enumerate(timestamps):
                filters = list(zone_filters)
                if i in flag_map:
                    color = "red" if flag_map[i] == "fail" else "orange"
                    height = _even(tile_width * probe["height"]
                                   / probe["width"])
                    thick = max(3, tile_width // 45)
                    filters.append(
                        f"drawbox=x=0:y=0:w={tile_width}:h={height}"
                        f":color={color}:t={thick}")
                if labels:
                    filters.append(self._label_filter(
                        _timecode_label(at), tile_width))
                self._extract_frame(
                    probe, at, tile_width,
                    os.path.join(work, f"frame_{i:03d}.png"), filters)
            tmp = os.path.join(work, "sheet.jpg")
            proc = self._run(self.ffmpeg, [
                "-v", "error", "-y", "-protocol_whitelist", "file",
                "-framerate", "1",
                "-i", os.path.join(work, "frame_%03d.png"),
                "-vf", f"tile={cols}x{rows}:margin=4:padding=4",
                "-frames:v", "1", "-q:v", "4", tmp])
            if proc.returncode != 0 or not os.path.isfile(tmp):
                raise PreviewError(
                    "assemblage planche-contact échoué: "
                    + proc.stderr.decode("utf-8", "replace")[:200])
            return self._publish(tmp, "contact_sheet", "image/jpeg", ".jpg")
        finally:
            shutil.rmtree(work, ignore_errors=True)

    # -- paires avant/après ----------------------------------------------
    def before_after_pairs(self, before_video, after_video, moments=None,
                           max_pairs=MAX_PAIRS, width=540, safe_zone=None,
                           boxes=None, include_first_last=True):
        """Paires avant/après au même instant, plafond dur 12 (§3).

        Chaque paire donne trois refs id+hash : avant, après, et l'image
        combinée côte à côte étiquetée AVANT/APRES (approbation téléphone).
        ``changed`` compare les hash des deux images extraites.
        """
        before = self._probe(before_video)
        after = self._probe(after_video)
        width = _even(_int(width, "width", 90, 2160))
        common = min(before["duration_s"], after["duration_s"])
        if moments is None:
            moments = [{"at_s": common * i / 5, "reason": "échantillon régulier"}
                       for i in range(6)]
        selected, dropped = select_moments(
            moments, common, max_pairs=max_pairs,
            include_first_last=include_first_last,
            end_margin_s=max(self._end_margin(before),
                             self._end_margin(after)))
        height = _even(width * after["height"] / after["width"])
        zone_filters = (self._safe_zone_filters(safe_zone, width, height)
                        if safe_zone is not None else [])
        fps = after["fps"] or before["fps"]
        pairs, paths, risks = [], {}, []
        labels_ok = True
        work = tempfile.mkdtemp(prefix=".pairs-", dir=self.out_dir)
        try:
            for index, moment in enumerate(selected):
                at = moment["at_s"]
                before_png = os.path.join(work, f"b{index}.png")
                after_png = os.path.join(work, f"a{index}.png")
                self._extract_frame(before, at, width, before_png)
                self._extract_frame(after, at, width, after_png,
                                    zone_filters)
                before_ref, before_final = self._publish(
                    before_png, "before_frame", "image/png", ".png")
                after_ref, after_final = self._publish(
                    after_png, "after_frame", "image/png", ".png")
                paths.update({before_ref.id: before_final,
                              after_ref.id: after_final})
                common_height = max(
                    _even(width * before["height"] / before["width"]),
                    height)
                combined_ref, combined_final, used_labels = \
                    self._combine_pair(before_final, after_final, width,
                                       common_height, work, index, labels_ok)
                labels_ok = labels_ok and used_labels
                paths.update({before_ref.id: before_final,
                              after_ref.id: after_final,
                              combined_ref.id: combined_final})
                pairs.append({
                    "at_s": at,
                    "timecode_frames": (round(at * float(fps))
                                        if fps else None),
                    "fps": ({"num": fps.numerator, "den": fps.denominator}
                            if fps else None),
                    "reason": moment["reason"],
                    "clamped": moment["clamped"],
                    "changed": before_ref.sha256 != after_ref.sha256,
                    "before": before_ref.to_public_dict(),
                    "after": after_ref.to_public_dict(),
                    "combined": combined_ref.to_public_dict(),
                })
                if boxes:
                    risks += check_safe_zones(
                        boxes, safe_zone or "shorts", at_s=at)["risks"]
        except BaseException:
            # Aucun artefact orphelin si une paire échoue en cours de route.
            for final in paths.values():
                if os.path.exists(final):
                    os.remove(final)
            raise
        finally:
            shutil.rmtree(work, ignore_errors=True)
        extra = []
        if not labels_ok:
            extra.append("Étiquettes AVANT/APRES non incrustées "
                         "(drawtext/police indisponible)")
        if dropped:
            extra.append(f"{dropped} instant(s) écarté(s) par le plafond "
                         f"de {MAX_PAIRS} paires / dédoublonnage")
        result = ensure_unverified({
            "kind": "before_after_pairs",
            "pairs": pairs,
            "pair_count": len(pairs),
            "dropped_moments": dropped,
            "max_pairs": min(max_pairs, MAX_PAIRS),
            "safe_zone_profile": safe_zone,
            "before_source": self._source_public(before),
            "after_source": self._source_public(after),
            "risks": risks,
        }, extra=extra)
        return PreviewBundle(result=result, paths=paths)

    def _combine_pair(self, before_png, after_png, width, height, work,
                      index, labels):
        # Ratios avant/après différents (recadrage) : pad à hauteur commune,
        # sinon hstack refuse.
        tmp = os.path.join(work, f"pair{index}.jpg")
        for use_labels in ((True, False) if labels else (False,)):
            left = self._label_filter("AVANT", width) if use_labels else "null"
            right = self._label_filter("APRES", width) if use_labels else "null"
            pad = f"pad={width}:{height}:0:(oh-ih)/2"
            proc = self._run(self.ffmpeg, [
                "-v", "error", "-y", "-protocol_whitelist", "file",
                "-i", before_png, "-protocol_whitelist", "file",
                "-i", after_png,
                "-filter_complex",
                f"[0:v]{pad},{left}[a];[1:v]{pad},{right}[b];"
                f"[a][b]hstack=inputs=2",
                "-frames:v", "1", "-q:v", "4", tmp])
            if proc.returncode == 0 and os.path.isfile(tmp) \
                    and os.path.getsize(tmp) > 0:
                ref, final = self._publish(tmp, "before_after_pair",
                                           "image/jpeg", ".jpg")
                return ref, final, use_labels
        raise PreviewError("assemblage avant/après échoué")
