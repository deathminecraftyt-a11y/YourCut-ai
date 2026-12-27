"""Import d'asset confiné ``yourcut.asset_import`` (lot import, 2026-12-21).

Flux en deux gestes, aucun chemin libre côté IA :

1. **Dépôt par l'utilisateur** (CLI locale ``yourcut import deposit``,
   geste équivalent au sélecteur de fichier) : le fichier choisi est
   copié par hash dans le registre confiné du noyau
   (``yourcut.core.assets.AssetRegistry``, sous
   ``<root>/.yourcut-mcp/asset-registry/``) — type sondé par contenu,
   exécutables/archives refusés, limites de taille par kind, aucun
   chemin stocké ni renvoyé. L'utilisateur reçoit ``asset_id``
   opaque + ``kind`` + ``sha256`` à transmettre à l'IA.
2. **Enregistrement dans le projet** par l'outil MCP
   ``yourcut.asset_import`` (approbation renforcée signée, comme
   ``render_create``) : validation complète **avant** le dépôt de la
   demande (projet, révision, asset déposé pour ce projet, kind et
   hash exacts), puis, après approbation humaine hors MCP, copie
   content-addressed dans ``<bundle>/media/<sha256>.<ext>`` et
   entrée ``assets[]`` du document. Le résultat ne contient aucun
   chemin.

La révision du bundle n'est **pas** incrémentée par l'enregistrement :
elle est synchronisée au journal WritePath (``agent_loop._sync``) et
l'état documentaire (clips/captions/effets) ne change pas ; incrémenter
ici rendrait toute écriture de plan ultérieure « bundle_diverged ».
L'import est journalisé dans ``history.operations`` à révision égale.
Un ré-import du même asset (même id, même hash) est un no-op honnête
``already_imported`` ; même id avec un autre contenu = refus typé.

Kinds bundle (``core.bundle``) ↔ registre : ``video``/``audio``/
``image``/``lut`` identiques, ``texte`` = ``captions`` du registre
(SRT/WebVTT, plus ASS et transcription horodatée texte/JSON depuis
le lot parité 58/59 : parse complet borné au dépôt, résumé des cues
— compte, bornes, locuteurs, pertes — renvoyé au dépôt et persisté
dans le ``probe`` de l'entrée bundle, sans le texte des cues).
Lot 29 (2026-12-27, ids 42/51/61/70/71, aucun nouvel outil) :
``asset_import`` étendu — import multiple tout-ou-rien (``assets``
1..100), Illustrator .ai PDF rasterisé borné (pdftoppm, jamais
PostScript), polices TTF/OTF/WOFF/WOFF2 (kind ``police``, licence
déclarée exigée), URL sans aucun réseau (``source_url`` https
publique anti-SSRF, fichier déjà déposé en confiné avec preuve
rights portant exactement cette URL, sinon refus typé), et
glisser-déposer (``origin=drag_drop`` : l'UI dépose en confiné,
le MCP classe par contenu sondé et importe le lot).
Lot wave2-z05 (2026-12-27, ids 66/67/69) : origines locales
``phone``/``camera``/``cloud_download`` — le fichier a déjà été
transféré ou téléchargé par l'utilisateur puis déposé en
confiné ; aucun accès appareil, aucun compte, aucun réseau,
provenance persistée sur l'asset. ``source_url`` reste réservé
à ``origin=url``.
"""

from __future__ import annotations

import copy
import hashlib
import json
import os
import re
import shutil
import subprocess
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Mapping, Optional

from yourcut.core.assets import (
    AssetError, AssetRegistry, ImportApproval,
    _validate_binary_payload)
from yourcut.core.captions_import import (
    CaptionsImportError, parse_ass, parse_transcript, summarize_cues)
from yourcut.core.licence_guards import (
    LicenceGuardError, enforce_licence_guards)
from yourcut.core.rights import (
    RightsError, credits_block, proof_export, proof_markdown,
    validate_rights)
from yourcut.mcp.agent_loop import INBOX_DIRNAME
from yourcut.mcp.registry_tools import CanonicalToolError, _find_bundle

__all__ = [
    "AssetImportError", "BUNDLE_KINDS", "deposit", "list_deposited",
    "validate_import", "execute_import", "project_credits",
    "project_proof", "frame_rate_analysis",
    "probe_asset_frame_rate",
]

#: Kinds du document bundle acceptés par la spec asset_import.
BUNDLE_KINDS = ("video", "audio", "image", "texte", "lut", "police",
                "transition", "modele",
                "modele3d", "plugin")  # 63/64 + 65 z06 + z14
_BUNDLE_TO_REGISTRY = {
    "video": "video", "audio": "audio", "image": "image",
    "lut": "lut", "texte": "captions",
    # Ids 63/64 : preset JSON de transition / modèle graphique JSON,
    # validés par schéma fermé au dépôt et à l'import (jamais .mogrt).
    "transition": "preset", "modele": "template",
    "police": "font", "modele3d": "model_3d",
    # Lot wave2-z14 : manifeste plugin déclaratif JSON fermé.
    "plugin": "plugin",

    # L18 : depot kind lottie pour yourcut.lottie_import seulement ;
    # asset_import (media timeline) refuse ce kind (validate_import).
    "lottie": "lottie",
}
_REGISTRY_TO_BUNDLE = {v: k for k, v in _BUNDLE_TO_REGISTRY.items()}
_REGISTRY_DIRNAME = "asset-registry"
_EXT_RE = re.compile(r"^\.[a-z0-9]{2,5}$")
_SHA_RE = re.compile(r"^(?:sha256:)?([0-9a-f]{64})$")


class AssetImportError(Exception):
    """Refus/erreur typé : ``code`` stable + message FR, sans chemin."""

    def __init__(self, code: str, message_fr: str):
        super().__init__(message_fr)
        self.code = code
        self.message_fr = message_fr


def _registry(root: str | Path) -> AssetRegistry:
    return AssetRegistry(Path(root) / INBOX_DIRNAME / _REGISTRY_DIRNAME)


def _public(asset, *, bundle_kind: Optional[str] = None) -> dict[str, Any]:
    return {
        "asset_id": asset.asset_id,
        "project_id": asset.project_id,
        "kind": bundle_kind or _REGISTRY_TO_BUNDLE.get(asset.kind),
        "format": asset.format,
        "sha256": asset.sha256,
        "size_bytes": asset.size,
        "display_name": asset.display_name,
        # Son seul, image interdite (P1-7) : explicite partout.
        "audio_only": bool(getattr(asset, "audio_only", False)),
        # Preuve de licence (§2) : source/URL/auteur/licence/crédit/date.
        "rights": dict(asset.rights) if getattr(asset, "rights", None)
                  else None,
        # Probe/décodage mesurés dès le dépôt (L14) ; None explicite
        # pour texte/lut et les dépôts antérieurs au lot. La liste ne
        # re-sonde jamais (pas de N×ffprobe) : probe + compte seuls.
        "probe": copy.deepcopy(asset.probe)
                 if getattr(asset, "probe", None) else None,
        "waveform_peaks": len(asset.waveform["peaks"])
                          if getattr(asset, "waveform", None) else 0,
    }


_CAPTIONS_PARSED_FORMATS = ("ass", "transcript-txt", "transcript-json")


def _captions_summary(fmt: str, stored: str | Path) -> Optional[dict]:
    """Résumé des cues parsées (ids 58/59), ou None hors ces formats.

    Relit le fichier confiné déjà hash-vérifié ; un parse qui échoue
    ici (contenu altéré depuis le dépôt) est un refus typé, jamais un
    résumé inventé. Aucun texte de cue n'est renvoyé.
    """
    if fmt not in _CAPTIONS_PARSED_FORMATS:
        return None
    try:
        text = Path(stored).read_bytes().decode("utf-8")
        parsed = parse_ass(text) if fmt == "ass" \
            else parse_transcript(text)
    except (OSError, UnicodeDecodeError, CaptionsImportError):
        raise AssetImportError(
            "asset_undecodable",
            "Asset sous-titres/transcription illisible au parse "
            "complet : rien n'est importé.") from None
    return summarize_cues(parsed)


def _probe_audio_stream(source: str | Path) -> dict[str, Any]:
    """Vérifie (ffprobe, sans shell) qu'un flux audio existe vraiment.

    Import audio-only depuis un mp4 : sans flux audio, l'asset serait
    inutilisable en A1 ; avec flux vidéo, il est noté ``ignored`` —
    le verrou de piste garantit qu'il n'atteindra jamais l'écran.
    ffprobe absent/illisible = refus typé, jamais un faux import.
    """
    ffprobe = shutil.which("ffprobe")
    if ffprobe is None:
        raise AssetImportError(
            "write_not_available",
            "Import audio-only : ffprobe introuvable, flux audio "
            "non vérifiable ; rien n'est déposé.")
    try:
        proc = subprocess.run(
            [ffprobe, "-v", "error", "-show_entries",
             "stream=codec_type,codec_name", "-of", "json",
             str(source)],
            capture_output=True, text=True, timeout=60, check=False)
        streams = json.loads(proc.stdout or "{}").get("streams") or []
    except (OSError, ValueError, subprocess.TimeoutExpired):
        streams = []
    kinds = [st.get("codec_type") for st in streams
             if isinstance(st, dict)]
    if "audio" not in kinds:
        raise AssetImportError(
            "asset_kind_mismatch",
            "Import audio-only refusé : aucun flux audio détecté "
            "dans le conteneur (ffprobe). Rien n'est déposé.")
    return {"audio_stream": True,
            "video_stream_ignored": "video" in kinds}


def _ratio(value: Any) -> Optional[float]:
    try:
        num, _, den = str(value).partition("/")
        result = float(num) / float(den or 1)
    except (TypeError, ValueError, ZeroDivisionError):
        return None
    return round(result, 4) if result > 0 else None


def _int_or_none(value: Any) -> Optional[int]:
    if isinstance(value, bool):
        return None
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def _safe_codec(value: Any) -> Optional[str]:
    """Nom de codec/conteneur publiable, sinon omis (jamais un chemin)."""
    if isinstance(value, str) and re.match(
            r"^[A-Za-z0-9][A-Za-z0-9_,.\-]{0,127}$", value):
        return value
    return None


def frame_rate_analysis(source: str | Path, *,
                        avg_frame_rate: Any = None,
                        r_frame_rate: Any = None) -> dict[str, Any]:
    """Lot36 (825 VFR) : verdict VFR/CFR mesuré sur les deltas PTS.

    ``avg_frame_rate`` seul ne distingue pas un flux variable d'un
    flux constant : on lit les PTS des paquets vidéo (borné à
    5000 paquets par ``-read_intervals``), on trie (ordre de
    décodage != ordre d'affichage avec B-frames), puis deltas.
    Verdict ``vfr`` si l'écart relatif des deltas dépasse 20 % de
    la médiane (hors jitter d'arrondi < 2 ms), ``cfr`` sinon,
    ``unknown`` si moins de 3 PTS lisibles — jamais deviné.
    Le plan de normalisation propose un CFR cible (fps moyen
    arrondi à un taux standard proche) à appliquer via
    render_create fps_num/fps_den après approbation : rien n'est
    converti ici (lecture seule).
    """
    avg = _ratio(avg_frame_rate)
    r_rate = _ratio(r_frame_rate)
    base: dict[str, Any] = {
        "avg_frame_rate": avg, "r_frame_rate": r_rate,
        "verdict": "unknown", "sampled_packets": 0,
        "method_fr": "deltas PTS des paquets vidéo (ffprobe, "
                     "borné 5000), triés en ordre d'affichage"}
    ffprobe = shutil.which("ffprobe")
    if ffprobe is None:
        base["error"] = "ffprobe_absent"
        return base
    try:
        proc = subprocess.run(
            [ffprobe, "-v", "error", "-protocol_whitelist", "file",
             "-read_intervals", "%+#5000",
             "-select_streams", "v:0",
             "-show_entries", "packet=pts_time",
             "-of", "csv=p=0", str(source)],
            capture_output=True, text=True, timeout=60, check=False)
    except (OSError, subprocess.TimeoutExpired):
        base["error"] = "ffprobe_echec"
        return base
    if proc.returncode != 0:
        base["error"] = "ffprobe_echec"
        return base
    pts = []
    for line in (proc.stdout or "").splitlines():
        try:
            pts.append(float(line.strip().split(",")[0]))
        except ValueError:
            continue
    pts = sorted(set(pts))
    base["sampled_packets"] = len(pts)
    if len(pts) < 3:
        return base
    deltas = [round(b - a, 6) for a, b in zip(pts, pts[1:])
              if b > a]
    if len(deltas) < 2:
        return base
    ordered = sorted(deltas)
    median = ordered[len(ordered) // 2]
    if median <= 0:
        return base
    spread = (ordered[-1] - ordered[0]) / median
    distinct = sorted({round(d, 3) for d in deltas})
    verdict = "vfr" if spread > 0.20 and (
        ordered[-1] - ordered[0]) > 0.002 else "cfr"
    measured_fps = round(1.0 / median, 4)
    target = avg or measured_fps
    standards = (12, 15, 20, 24, 25, 30, 48, 50, 60, 120)
    nearest = min(standards, key=lambda s: abs(s - target))
    if abs(nearest - target) / max(target, 1) > 0.08:
        nearest = max(1, round(target))
    base.update({
        "verdict": verdict,
        "pts_delta_s": {
            "min": ordered[0], "median": median,
            "max": ordered[-1],
            "distinct_rounded_ms": [round(d * 1000, 1)
                                    for d in distinct[:12]],
            "spread_ratio": round(spread, 4)},
        "measured_median_fps": measured_fps,
        "normalization_plan": {
            "needed": verdict == "vfr",
            "target_cfr_fps": nearest,
            "via_fr": "render_create avec fps_num="
                      f"{nearest}, fps_den=1 (approbation "
                      "renforcée) ; le rendu ré-échantillonne "
                      "en CFR, l'original n'est pas modifié"
            if verdict == "vfr" else
            "flux constant : aucune normalisation requise"},
    })
    return base


def probe_asset_frame_rate(root: str | Path, project_id: str,
                           asset_id: str) -> Optional[dict]:
    """Analyse VFR live d'un asset du bundle (825), confinée.

    Retourne None si l'asset est hors ligne/introuvable (le probe
    stocké reste alors la seule source, dit par l'appelant).
    Aucun chemin n'est renvoyé.
    """
    try:
        bundle, doc = _bundle(Path(root), project_id)
    except AssetImportError:
        return None
    asset = next((a for a in doc.get("assets") or []
                  if isinstance(a, dict)
                  and a.get("id") == asset_id), None)
    if asset is None:
        return None
    base = bundle.resolve()
    for relative in asset.get("paths") or []:
        if not isinstance(relative, str) or not relative \
                or relative.startswith("/") or "\\" in relative \
                or any(p in ("", ".", "..")
                       for p in relative.split("/")):
            continue
        target = bundle / relative
        if target.is_symlink() or not target.is_file():
            continue
        if not target.resolve().is_relative_to(base):
            continue
        stored = asset.get("probe") if isinstance(
            asset.get("probe"), dict) else {}
        stored_fr = stored.get("frame_rate") if isinstance(
            stored.get("frame_rate"), dict) else {}
        return frame_rate_analysis(
            target,
            avg_frame_rate=stored_fr.get("avg_frame_rate")
            or stored.get("fps"),
            r_frame_rate=stored_fr.get("r_frame_rate"))
    return None


def _probe_media(source: str | Path, *, kind: Optional[str] = None,
                 audio_only: bool = False,
                 probe_source: str = "ffprobe_deposit") -> dict[str, Any]:
    """Probe réel ffprobe durci (L14, agent-19 §4.1).

    Mesuré dès le dépôt sur le fichier confiné relu par hash (à
    l'import pour les assets antérieurs au lot). Le probe naïf
    déclarait ``measured`` sur des fichiers corrompus : code retour
    ignoré, dimensions 0×0 acceptées, troncature invisible. Ici :
    retour ≠ 0 = échec même si du JSON partiel est parsable, timeout
    distinct, sémantique selon kind (flux requis, dimensions > 0,
    canaux/sample_rate), frames lues vs déclarées comparées avec
    tolérance (priming AAC : 94/95 sain). Échec honnête :
    ``probe_status=unavailable`` + ``probe_error`` typé ; le gate
    ``_gate_decodable`` décide du refus, ``ffprobe_absent`` et
    ``ffprobe_timeout`` restent non bloquants signalés.
    """
    ffprobe = shutil.which("ffprobe")
    if ffprobe is None:
        return {"probe_status": "unavailable",
                "probe_error": "ffprobe_absent",
                "probe_source": probe_source}
    try:
        proc = subprocess.run(
            [ffprobe, "-v", "error", "-count_frames",
             "-show_entries",
             "stream=codec_type,codec_name,width,height,"
             "avg_frame_rate,r_frame_rate,duration,nb_frames,"
             "nb_read_frames,channels,sample_rate",
             "-show_entries", "stream_tags=rotate",
             "-show_entries", "stream_side_data=rotation",
             "-show_entries", "format=format_name,duration",
             "-of", "json", str(source)],
            capture_output=True, text=True, timeout=120, check=False)
    except subprocess.TimeoutExpired:
        return {"probe_status": "unavailable",
                "probe_error": "ffprobe_timeout",
                "probe_source": probe_source}
    except OSError:
        return {"probe_status": "unavailable",
                "probe_error": "ffprobe_echec",
                "probe_source": probe_source}
    if proc.returncode != 0:
        return {"probe_status": "unavailable",
                "probe_error": "ffprobe_echec",
                "probe_source": probe_source}
    try:
        data = json.loads(proc.stdout or "{}")
    except ValueError:
        return {"probe_status": "unavailable",
                "probe_error": "ffprobe_echec",
                "probe_source": probe_source}
    streams = [s for s in data.get("streams") or []
               if isinstance(s, dict)]
    if not streams:
        return {"probe_status": "unavailable",
                "probe_error": "aucun_flux",
                "probe_source": probe_source}
    video = next((s for s in streams
                  if s.get("codec_type") == "video"), None)
    audio = next((s for s in streams
                  if s.get("codec_type") == "audio"), None)
    fmt = data.get("format") or {}
    out: dict[str, Any] = {
        "probe_status": "measured",
        "probe_source": probe_source,
        "container": _safe_codec(fmt.get("format_name")),
        "has_video": video is not None,
        "has_audio": audio is not None,
    }
    try:
        duration = float(fmt["duration"])
        if duration >= 0:
            out["duration_s"] = round(duration, 3)
    except (KeyError, TypeError, ValueError):
        pass
    frames = frames_declared = None
    if video is not None:
        width = _int_or_none(video.get("width"))
        height = _int_or_none(video.get("height"))
        rotation = 0
        for side in video.get("side_data_list") or []:
            if isinstance(side, dict) and "rotation" in side:
                rotation = (_int_or_none(side["rotation"]) or 0) % 360
        if not rotation:
            rotation = (_int_or_none(
                (video.get("tags") or {}).get("rotate")) or 0) % 360
        frames = _int_or_none(video.get("nb_read_frames"))
        frames_declared = _int_or_none(video.get("nb_frames"))
        fps = _ratio(video.get("avg_frame_rate")) \
            or _ratio(video.get("r_frame_rate"))
        if fps is not None and fps > 1000:
            fps = None  # hors borne publiable : omis, jamais inventé
        disp_w, disp_h = width, height
        if rotation in (90, 270) and width and height:
            disp_w, disp_h = height, width
        orientation = None
        if disp_w and disp_h:
            orientation = ("portrait" if disp_h > disp_w else
                           "landscape" if disp_w > disp_h else "square")
        out.update({
            "video_codec": _safe_codec(video.get("codec_name")),
            "width": width, "height": height,
            "display_width": disp_w, "display_height": disp_h,
            "rotation_degrees": rotation,
            "orientation": orientation,
            "fps": fps,
            "frame_count": frames,
            "frame_count_declared": frames_declared,
            "animated": bool(frames and frames > 1),
        })
        # Lot36 (825) : verdict VFR/CFR mesuré dès le dépôt.
        if frames and frames > 1:
            out["frame_rate"] = frame_rate_analysis(
                source,
                avg_frame_rate=video.get("avg_frame_rate"),
                r_frame_rate=video.get("r_frame_rate"))
    audio_frames = audio_frames_declared = None
    channels = sample_rate = None
    if audio is not None:
        channels = _int_or_none(audio.get("channels"))
        sample_rate = _int_or_none(audio.get("sample_rate"))
        audio_frames = _int_or_none(audio.get("nb_read_frames"))
        audio_frames_declared = _int_or_none(audio.get("nb_frames"))
        out.update({
            "audio_codec": _safe_codec(audio.get("codec_name")),
            "channels": channels,
            "sample_rate": sample_rate,
            "audio_frame_count": audio_frames,
            "audio_frame_count_declared": audio_frames_declared,
        })
        try:
            audio_duration = float(audio["duration"])
            if audio_duration >= 0:
                out["audio_duration_s"] = round(audio_duration, 3)
        except (KeyError, TypeError, ValueError):
            pass
    out = {k: v for k, v in out.items() if v is not None}
    # Sémantique selon kind + troncature (tolérances agent-19 §4.1 ;
    # déclarées N/A — MKV, MP3 — pas de comparaison, les autres
    # contrôles prennent le relais).
    error = None
    if audio_only or kind == "audio":
        if audio is None:
            error = "flux_requis_absent"
        elif not channels or channels < 1 \
                or not sample_rate or sample_rate <= 0:
            error = "decodage_invalide"
    if error is None and kind in ("video", "image"):
        if video is None:
            error = "flux_requis_absent"
        elif not out.get("width") or not out.get("height"):
            error = "decodage_invalide"
        elif kind == "image" and frames is not None and frames < 1:
            error = "decodage_invalide"
    if error is None and kind is None and video is not None \
            and (not out.get("width") or not out.get("height")):
        error = "decodage_invalide"
    if error is None and not audio_only \
            and kind in (None, "video", "image") \
            and frames is not None and frames_declared \
            and frames < frames_declared - max(1, frames_declared // 100):
        error = "decodage_tronque"
    if error is None and kind in (None, "video", "audio") \
            and audio_frames is not None and audio_frames_declared \
            and audio_frames < audio_frames_declared - max(
                2, audio_frames_declared // 50):
        error = "decodage_tronque"
    if error is not None:
        out["probe_status"] = "unavailable"
        out["probe_error"] = error
    return out


_DECODER_ABSENT_MARKERS = (
    "decoder not found", "unknown decoder", "no decoder found",
    "not found for input stream")


def _decode_check(source: str | Path, kind: Optional[str],
                  audio_only: bool = False) -> dict[str, Any]:
    """Vrai contrôle de décodage ``ffmpeg -xerror`` (agent-19 §4.2).

    Sans ``-xerror``, ffmpeg sort 0 même tronqué : un contrôle sans
    ce flag ne prouve rien. Absence d'outil/décodeur et timeout =
    non bloquants signalés (un build sans librsvg/HEVC ou un gros
    fichier légitime n'est pas un fichier corrompu) ; tout autre
    échec = ``failed`` bloquant au gate.
    """
    ffmpeg = shutil.which("ffmpeg")
    if ffmpeg is None:
        return {"decode_status": "unavailable",
                "decode_error": "ffmpeg_absent"}
    from yourcut.engines._proc import (
        ProcError, ProcOutputTooLarge, ProcTimeout, run_bounded)
    if kind == "image":
        maps = ["-map", "0:v:0", "-frames:v", "1"]
    elif audio_only or kind == "audio":
        maps = ["-map", "0:a:0"]
    elif kind == "video":
        maps = ["-map", "0:v:0", "-map", "0:a?"]
    else:
        maps = []
    try:
        proc = run_bounded(
            [ffmpeg, "-hide_banner", "-nostdin", "-v", "error",
             "-xerror", "-protocol_whitelist", "file",
             "-i", str(source), *maps, "-f", "null", "-"],
            timeout_s=120, max_stdout_bytes=64 * 1024,
            max_stderr_bytes=256 * 1024)
    except ProcTimeout:
        return {"decode_status": "timeout",
                "decode_error": "ffmpeg_timeout"}
    except ProcOutputTooLarge:
        # Flux d'erreurs de décodage au-delà du plafond sous -v error.
        return {"decode_status": "failed",
                "decode_error": "decodage_echec"}
    except (OSError, ProcError, ValueError):
        return {"decode_status": "unavailable",
                "decode_error": "ffmpeg_absent"}
    if proc.returncode == 0:
        return {"decode_status": "verified"}
    stderr = proc.stderr if isinstance(proc.stderr, str) else ""
    if any(marker in stderr.lower()
           for marker in _DECODER_ABSENT_MARKERS):
        return {"decode_status": "unavailable",
                "decode_error": "decodeur_absent"}
    return {"decode_status": "failed", "decode_error": "decodage_echec"}


def _waveform_measure(source: str | Path, buckets: int = 1000,
                      ) -> tuple[Optional[list[float]],
                                 Optional[float], str]:
    """Waveform mesurée : ``(peaks, durée décodée s, statut)``.

    Décodage mono 8 kHz borné avec ``-xerror`` (protocole file seul,
    sans shell). Statut explicite, fini le ``None`` silencieux :
    ``generated`` / ``unavailable`` (outil absent, timeout) /
    ``truncated_1h`` (plafond stdout, média > 1 h, non bloquant) /
    ``failed``. La durée décodée sert au croisement anti-troncature
    audio (MP3 streamable tronqué : ``-xerror`` sort 0, seul ce
    croisement le détecte).
    """
    ffmpeg = shutil.which("ffmpeg")
    if ffmpeg is None:
        return None, None, "unavailable"
    from yourcut.engines._proc import (
        ProcError, ProcOutputTooLarge, ProcTimeout, run_bounded)
    try:
        proc = run_bounded(
            [ffmpeg, "-hide_banner", "-nostdin", "-v", "error",
             "-xerror", "-protocol_whitelist", "file",
             "-i", str(source),
             "-vn", "-map", "0:a:0", "-ac", "1", "-ar", "8000",
             "-f", "s16le", "-"],
            timeout_s=120, binary=True,
            max_stdout_bytes=8000 * 2 * 3600,
            max_stderr_bytes=256 * 1024)
    except ProcOutputTooLarge:
        return None, None, "truncated_1h"
    except ProcTimeout:
        return None, None, "unavailable"
    except (OSError, ProcError, ValueError):
        return None, None, "unavailable"
    raw = proc.stdout if isinstance(proc.stdout, (bytes, bytearray)) \
        else b""
    if proc.returncode != 0 or len(raw) < 2:
        stderr = proc.stderr if isinstance(proc.stderr, str) else ""
        if any(marker in stderr.lower()
               for marker in _DECODER_ABSENT_MARKERS):
            return None, None, "unavailable"
        return None, None, "failed"
    import array as _array
    samples = _array.array("h")
    samples.frombytes(bytes(raw[:len(raw) - len(raw) % 2]))
    if not samples:
        return None, None, "failed"
    decoded_s = round(len(samples) / 8000.0, 3)
    count = min(buckets, len(samples))
    step = len(samples) / count
    peaks = []
    for i in range(count):
        chunk = samples[int(i * step):max(int((i + 1) * step),
                                          int(i * step) + 1)]
        peaks.append(round(max(abs(v) for v in chunk) / 32768.0, 4))
    return peaks, decoded_s, "generated"


def _waveform_peaks(source: str | Path, buckets: int = 1000,
                    ) -> Optional[list[float]]:
    """Peaks waveform (vague 8) ; ``None`` honnête si échec."""
    peaks, _decoded_s, _status = _waveform_measure(source, buckets)
    return peaks


def _measure_media(source: str | Path, kind: str,
                   audio_only: bool = False,
                   probe_source: str = "ffprobe_deposit",
                   ) -> tuple[dict[str, Any], Optional[dict[str, Any]]]:
    """Probe + décodage + waveform fusionnés (agent-19 §4.2).

    Waveform tentée découplée du probe (ffprobe absent mais ffmpeg
    présent : la waveform prouve l'audio), sauf vidéo mesurée sans
    audio / image (``absent``). Si le probe ou le décodage a expiré,
    les passes restantes sont sautées : pire cas borné à ~120 s.
    Croisement durée décodée vs durée audio déclarée : refus de
    troncature audio streamable, tolérant priming/padding. Référence
    = durée du flux audio quand connue (une piste audio plus courte
    que la vidéo est légitime), sinon durée conteneur pour un kind
    audio pur seulement.
    """
    probe = _probe_media(source, kind=kind, audio_only=audio_only,
                         probe_source=probe_source)
    timed_out = probe.get("probe_error") == "ffprobe_timeout"
    if timed_out:
        probe.update({"decode_status": "timeout",
                      "decode_error": "ffmpeg_timeout"})
    else:
        probe.update(_decode_check(source, kind, audio_only))
    waveform = None
    if kind == "image" or (kind == "video"
                           and probe.get("probe_status") == "measured"
                           and probe.get("has_audio") is False):
        probe["waveform_status"] = "absent"
    elif timed_out or probe.get("decode_status") == "timeout":
        probe["waveform_status"] = "unavailable"
    elif kind in ("audio", "video") or audio_only:
        peaks, decoded_s, status = _waveform_measure(source)
        probe["waveform_status"] = status
        if peaks:
            waveform = {
                "peaks": peaks,
                "source": ("generated_at_deposit"
                           if probe_source == "ffprobe_deposit"
                           else "generated_at_import"),
            }
            if decoded_s is not None:
                probe["audio_decoded_duration_s"] = decoded_s
                reference = probe.get("audio_duration_s")
                if reference is None and kind == "audio" \
                        and not audio_only:
                    reference = probe.get("duration_s")
                if reference and reference <= 3600 and decoded_s < min(
                        0.95 * reference, reference - 1.0):
                    probe["decode_status"] = "failed"
                    probe["decode_error"] = "decodage_tronque"
    else:
        probe["waveform_status"] = "absent"
    # Id 91 : couleur dominante mesurée dès le dépôt (image/vidéo
    # décodable) pour la recherche par couleur de asset_list, qui
    # reste en lecture pure sans exécution.
    if kind in ("image", "video") \
            and probe.get("decode_status") == "verified":
        dominant = _dominant_color(source)
        if dominant is not None:
            probe["dominant_color"] = dominant
    return probe, waveform


#: Motifs de probe bloquants au gate (agent-19 §4.2). Non bloquants
#: signalés : ffprobe_absent, ffprobe_timeout, decode unavailable/timeout.
_BLOCKING_PROBE_ERRORS = frozenset({
    "ffprobe_echec", "aucun_flux", "decodage_invalide",
    "decodage_tronque", "flux_requis_absent"})


# ---------------------------------------------------------------------------
# Lot wave03 : couleur dominante (91), transition (63), modèle (64),
# séquence d'images (48)
# ---------------------------------------------------------------------------

def _dominant_color(source: str | Path) -> dict[str, Any] | None:
    """Couleur dominante mesurée : 1 frame réduite 48×48, mode quantifié.

    Retourne ``{hex, r, g, b, share}`` (moyenne réelle des pixels du
    bin dominant, part des pixels) ou None honnête si ffmpeg absent
    ou frame illisible — jamais une couleur inventée.
    """
    ffmpeg = shutil.which("ffmpeg")
    if ffmpeg is None:
        return None
    from yourcut.engines._proc import ProcError, run_bounded
    try:
        proc = run_bounded(
            [ffmpeg, "-hide_banner", "-nostdin", "-v", "error",
             "-protocol_whitelist", "file", "-i", str(source),
             "-map", "0:v:0", "-frames:v", "1",
             "-vf", "scale=48:48", "-f", "rawvideo",
             "-pix_fmt", "rgb24", "-"],
            timeout_s=60, binary=True,
            max_stdout_bytes=48 * 48 * 3,
            max_stderr_bytes=64 * 1024)
    except (OSError, ProcError, ValueError):
        return None
    raw = proc.stdout if isinstance(proc.stdout, (bytes, bytearray)) \
        else b""
    if proc.returncode != 0 or len(raw) < 3:
        return None
    bins: dict[tuple[int, int, int], list[int]] = {}
    total = len(raw) // 3
    for i in range(total):
        r, g, b = raw[i * 3], raw[i * 3 + 1], raw[i * 3 + 2]
        acc = bins.setdefault((r >> 4, g >> 4, b >> 4), [0, 0, 0, 0])
        acc[0] += r; acc[1] += g; acc[2] += b; acc[3] += 1
    if not bins:
        return None
    _key, acc = max(bins.items(), key=lambda item: item[1][3])
    r, g, b = (round(acc[i] / acc[3]) for i in range(3))
    return {"hex": f"#{r:02X}{g:02X}{b:02X}", "r": r, "g": g, "b": b,
            "share": round(acc[3] / total, 4)}


_SLUG_RE = re.compile(r"^[a-z0-9][a-z0-9_\-]{1,63}$")
_HEX_RE = re.compile(r"^#[0-9A-Fa-f]{6}$")


def _payload_doc(stored: str | Path, kind: str) -> dict[str, Any]:
    try:
        doc = json.loads(Path(stored).read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, ValueError):
        raise AssetImportError(
            "invalid_argument",
            f"Import {kind} refusé : JSON illisible, rien n'est "
            "importé (.mogrt et formats propriétaires non pris en "
            "charge).") from None
    if not isinstance(doc, dict):
        raise AssetImportError(
            "invalid_argument",
            f"Import {kind} refusé : objet JSON attendu.")
    return doc


def _validate_transition_payload(doc: Mapping[str, Any]) -> dict:
    """Schéma fermé yourcut.transition/1 (id 63)."""
    from yourcut.core.operations import TRANSITION_KINDS
    allowed = {"schema", "id", "name_fr", "name", "transition_kind",
               "duration_ms", "direction", "color"}
    unknown = sorted(set(doc) - allowed)
    if unknown or doc.get("schema") != "yourcut.transition/1":
        raise AssetImportError(
            "invalid_argument",
            "Transition refusée : schéma yourcut.transition/1 "
            "attendu, champs fermés"
            + (f" (inconnus : {', '.join(unknown)})" if unknown
               else "") + ".")
    slug, name = doc.get("id"), doc.get("name_fr") or doc.get("name")
    tkind, duration = doc.get("transition_kind"), doc.get("duration_ms")
    if not isinstance(slug, str) or not _SLUG_RE.match(slug) \
            or not isinstance(name, str) or not 1 <= len(name) <= 120 \
            or tkind not in TRANSITION_KINDS \
            or isinstance(duration, bool) \
            or not isinstance(duration, int) \
            or not 0 <= duration <= 10_000 \
            or (tkind == "cut") != (duration == 0):
        raise AssetImportError(
            "invalid_argument",
            "Transition refusée : id slug, nom, transition_kind du "
            "catalogue fermé et duration_ms 0..10000 requis "
            "(cut = 0, sinon > 0).")
    direction, color = doc.get("direction"), doc.get("color")
    if tkind in ("wipe", "slide"):
        if direction not in ("left", "right", "up", "down"):
            raise AssetImportError(
                "invalid_argument",
                f"Transition {tkind} : direction left/right/up/down "
                "requise.")
    elif direction is not None:
        raise AssetImportError(
            "invalid_argument",
            f"Transition {tkind} : direction interdite.")
    if tkind == "dip_to_color":
        if not isinstance(color, str) or not _HEX_RE.match(color):
            raise AssetImportError(
                "invalid_argument",
                "Transition dip_to_color : color #RRGGBB requise.")
        color = color.upper()
    elif color is not None:
        raise AssetImportError(
            "invalid_argument",
            f"Transition {tkind} : color interdite.")
    summary = {"id": slug, "name_fr": name, "transition_kind": tkind,
               "duration_ms": duration}
    if direction:
        summary["direction"] = direction
    if color:
        summary["color"] = color
    return summary


def _validate_modele_payload(doc: Mapping[str, Any]) -> dict:
    """Schéma fermé yourcut.graphic-template/1 (id 64, jamais .mogrt)."""
    allowed = {"schema", "id", "name_fr", "name", "category", "width",
               "height", "background", "elements"}
    unknown = sorted(set(doc) - allowed)
    if unknown or doc.get("schema") != "yourcut.graphic-template/1":
        raise AssetImportError(
            "invalid_argument",
            "Modèle graphique refusé : schéma "
            "yourcut.graphic-template/1 attendu, champs fermés"
            + (f" (inconnus : {', '.join(unknown)})" if unknown
               else "") + " ; .mogrt non pris en charge.")
    slug, name = doc.get("id"), doc.get("name_fr") or doc.get("name")
    width, height = doc.get("width"), doc.get("height")
    background = doc.get("background", "#000000")
    elements = doc.get("elements")
    if not isinstance(slug, str) or not _SLUG_RE.match(slug) \
            or not isinstance(name, str) or not 1 <= len(name) <= 120 \
            or isinstance(width, bool) or not isinstance(width, int) \
            or not 16 <= width <= 7680 \
            or isinstance(height, bool) \
            or not isinstance(height, int) \
            or not 16 <= height <= 7680 \
            or not isinstance(background, str) \
            or not _HEX_RE.match(background) \
            or not isinstance(elements, list) \
            or not 1 <= len(elements) <= 200:
        raise AssetImportError(
            "invalid_argument",
            "Modèle refusé : id slug, nom, width/height 16..7680, "
            "background #RRGGBB et 1..200 éléments requis.")
    clean_elements = []
    for index, element in enumerate(elements):
        if not isinstance(element, dict):
            raise AssetImportError(
                "invalid_argument",
                f"Modèle refusé : élément {index} non objet.")
        bad_keys = [k for k in element
                    if any(tok in k.lower() for tok in
                           ("url", "href", "script", "src", "path"))]
        kind = element.get("kind")
        coords = [element.get(k) for k in ("x", "y", "w", "h")]
        if bad_keys or kind not in ("text", "shape") or any(
                isinstance(v, bool) or not isinstance(v, (int, float))
                or not 0 <= v <= 1 for v in coords) \
                or coords[2] <= 0 or coords[3] <= 0 \
                or coords[0] + coords[2] > 1.001 \
                or coords[1] + coords[3] > 1.001:
            raise AssetImportError(
                "invalid_argument",
                f"Modèle refusé : élément {index} kind text|shape et "
                "x/y/w/h normalisés 0..1 dans le cadre requis, "
                "aucune ressource externe.")
        fill = element.get("fill", "#FFFFFF")
        if not isinstance(fill, str) or not _HEX_RE.match(fill):
            raise AssetImportError(
                "invalid_argument",
                f"Modèle refusé : élément {index} fill #RRGGBB "
                "requis.")
        clean = {"kind": kind, "x": coords[0], "y": coords[1],
                 "w": coords[2], "h": coords[3],
                 "fill": fill.upper()}
        if kind == "shape":
            shape = element.get("shape", "rect")
            if shape not in ("rect", "ellipse"):
                raise AssetImportError(
                    "invalid_argument",
                    f"Modèle refusé : élément {index} shape "
                    "rect|ellipse.")
            clean["shape"] = shape
        else:
            text = element.get("text")
            font_size = element.get("font_size", 48)
            if not isinstance(text, str) or not 1 <= len(text) <= 500 \
                    or isinstance(font_size, bool) \
                    or not isinstance(font_size, (int, float)) \
                    or not 8 <= font_size <= 400:
                raise AssetImportError(
                    "invalid_argument",
                    f"Modèle refusé : élément {index} text 1..500 "
                    "et font_size 8..400 requis.")
            clean["text"] = text
            clean["font_size"] = font_size
        clean_elements.append(clean)
    category = doc.get("category", "graphique")
    if not isinstance(category, str) or not _SLUG_RE.match(category):
        raise AssetImportError(
            "invalid_argument", "Modèle refusé : category slug.")
    return {"id": slug, "name_fr": name, "category": category,
            "width": width, "height": height,
            "background": background.upper(),
            "elements": clean_elements,
            "elements_count": len(clean_elements)}


def _payload_summary(kind: str, stored: str | Path) -> dict:
    doc = _payload_doc(stored, kind)
    if kind == "transition":
        return _validate_transition_payload(doc)
    if kind == "plugin":
        # Lot wave2-z14 (62/290/291) : manifeste déclaratif fermé,
        # jamais de code tiers ni de binaire VST/OpenFX.
        from yourcut.mcp.declarative_plugin_host_z14 import (
            DeclarativePluginError, manifest_summary)
        try:
            return manifest_summary(doc)
        except DeclarativePluginError as exc:
            raise AssetImportError(
                "invalid_argument",
                f"Plugin déclaratif refusé : {exc}. Rien n'est "
                "importé, aucun code tiers n'est chargé.") from None
    return _validate_modele_payload(doc)


def _gate_decodable(probe: Optional[Mapping[str, Any]]) -> None:
    """Refus typé ``asset_undecodable`` si décodage prouvé impossible.

    Pas de flag ``allow_unprobed`` dans ce lot : l'échappatoire
    honnête existante est l'absence d'outil, signalée non bloquante.
    """
    if not probe:
        return
    motif = None
    if probe.get("probe_error") in _BLOCKING_PROBE_ERRORS:
        motif = probe["probe_error"]
    elif probe.get("decode_status") == "failed":
        motif = probe.get("decode_error") or "decodage_echec"
    if motif is not None:
        raise AssetImportError(
            "asset_undecodable",
            f"Asset non décodable ({motif}) : refusé avant toute "
            "demande d'approbation, rien n'est enregistré. "
            "Redéposer un fichier sain.")

# --- Lot 29 : Illustrator / police / URL -------------------------------

def _illustrator_info(stored: str | Path) -> dict[str, Any]:
    """Infos PDF Illustrator mesurées (pages, MediaBox), sans rendu."""
    data = Path(stored).read_bytes()
    if not _validate_binary_payload("illustrator", data):
        raise AssetImportError(
            "asset_undecodable",
            "Fichier Illustrator invalide (PDF Illustrator borné, "
            "sans JavaScript) : rien n'est importé.")
    pages = len(re.findall(rb"/Type\s*/Page(?![sA-Za-z])", data))
    box = re.search(
        rb"/(?:MediaBox|CropBox)\s*\[\s*([\d.\-]+)\s+([\d.\-]+)"
        rb"\s+([\d.\-]+)\s+([\d.\-]+)\s*\]", data)
    info: dict[str, Any] = {"pages": max(pages, 1)}
    if box:
        x0, y0, x1, y1 = (float(v) for v in box.groups())
        info["page_width_pt"] = round(abs(x1 - x0), 2)
        info["page_height_pt"] = round(abs(y1 - y0), 2)
    return info


def _rasterize_illustrator(stored: str | Path) -> tuple[bytes, dict]:
    """Rasterise la 1re page .ai en PNG borné (pdftoppm, sans shell).

    Échelle bornée à 2048 px, timeout, protocole fichier seul par
    construction (argument chemin local confiné). Rasteriseur
    absent ou échec = refus typé, jamais un faux import.
    """
    pdftoppm = shutil.which("pdftoppm")
    if pdftoppm is None:
        raise AssetImportError(
            "write_not_available",
            "Import Illustrator : pdftoppm introuvable, "
            "rasterisation non vérifiable ; rien n'est importé.")
    info = _illustrator_info(stored)
    with tempfile.TemporaryDirectory(prefix="yc-ai-") as tmp:
        prefix = Path(tmp) / "page"
        try:
            proc = subprocess.run(
                [pdftoppm, "-png", "-singlefile", "-f", "1",
                 "-l", "1", "-scale-to", "2048",
                 "-hide-annotations", str(stored), str(prefix)],
                capture_output=True, text=True, timeout=120,
                check=False)
        except (OSError, subprocess.TimeoutExpired):
            proc = None
        png = prefix.with_suffix(".png")
        if proc is None or proc.returncode != 0 or not png.is_file():
            raise AssetImportError(
                "asset_undecodable",
                "Rasterisation Illustrator échouée (page 1) : "
                "rien n'est importé.")
        data = png.read_bytes()
    if not data.startswith(b"\x89PNG\r\n\x1a\n") or len(data) < 24:
        raise AssetImportError(
            "asset_undecodable",
            "Rasterisation Illustrator illisible : rien n'est importé.")
    width = int.from_bytes(data[16:20], "big")
    height = int.from_bytes(data[20:24], "big")
    if not (1 <= width <= 2048 and 1 <= height <= 2048):
        raise AssetImportError(
            "asset_undecodable",
            "Rasterisation Illustrator hors bornes : refusée.")
    info.update({"raster_width": width, "raster_height": height,
                 "raster_sha256": hashlib.sha256(data).hexdigest(),
                 "raster_size_bytes": len(data)})
    return data, info


def _font_family(stored: str | Path, fmt: str) -> Optional[str]:
    """Famille lue dans la table name sfnt (TTF/OTF), sinon None."""
    if fmt not in ("ttf", "otf"):
        return None
    data = Path(stored).read_bytes()
    if data[:4] == b"ttcf" and len(data) >= 16:
        offset = int.from_bytes(data[12:16], "big")
        data = data[offset:]
    if len(data) < 12:
        return None
    num_tables = int.from_bytes(data[4:6], "big")
    name_rec = None
    for i in range(min(num_tables, 200)):
        rec = data[12 + 16 * i:12 + 16 * (i + 1)]
        if len(rec) < 16:
            return None
        if rec[:4] == b"name":
            name_rec = (int.from_bytes(rec[8:12], "big"),
                        int.from_bytes(rec[12:16], "big"))
    if name_rec is None:
        return None
    offset, length = name_rec
    table = data[offset:offset + length]
    if len(table) < 6:
        return None
    count = int.from_bytes(table[2:4], "big")
    storage = int.from_bytes(table[4:6], "big")
    best = None
    for i in range(min(count, 512)):
        rec = table[6 + 12 * i:6 + 12 * (i + 1)]
        if len(rec) < 12:
            break
        platform = int.from_bytes(rec[0:2], "big")
        name_id = int.from_bytes(rec[6:8], "big")
        size = int.from_bytes(rec[8:10], "big")
        pos = storage + int.from_bytes(rec[10:12], "big")
        if name_id != 1 or pos + size > len(table) or size == 0:
            continue
        raw = table[pos:pos + size]
        try:
            text = raw.decode("utf-16-be" if platform in (0, 3)
                              else "latin-1").strip("\x00 ").strip()
        except UnicodeDecodeError:
            continue
        if text and len(text) <= 200 and all(
                ord(c) >= 0x20 for c in text):
            if platform in (0, 3):
                return text
            best = best or text
    return best


def _validate_source_url(url: Any) -> str:
    """URL d'import (id 70) : https publique anti-SSRF, zéro réseau.

    Aucun fetch n'est jamais fait par ce serveur : l'URL sert de
    provenance à confronter au dépôt confiné + preuve rights.
    Localhost, IP privée/loopback/link-local, identifiants et
    schémas non-https sont refusés typés avant approbation.
    """
    import ipaddress
    from urllib.parse import urlparse
    if not isinstance(url, str) or not url or len(url) > 2048:
        raise AssetImportError(
            "invalid_argument", "source_url : URL https requise.")
    parsed = urlparse(url)
    host = (parsed.hostname or "").lower()
    if (parsed.scheme != "https" or not host
            or parsed.username or parsed.password
            or parsed.port not in (None, 443)
            or host == "localhost" or host.endswith(".local")
            or "." not in host):
        raise AssetImportError(
            "url_refused",
            "source_url refusée : https publique sans identifiant "
            "requise (aucun réseau n'est contacté).")
    try:
        ip = ipaddress.ip_address(host)
    except ValueError:
        ip = None
    if ip is not None and not ip.is_global:
        raise AssetImportError(
            "url_refused",
            "source_url refusée : adresse IP non publique "
            "(anti-SSRF, aucun réseau n'est contacté).")
    return url


def deposit(root: str | Path, project_id: str, source: str | Path,
            *, kind: Optional[str] = None,
            audio_only: bool = False,
            rights: Optional[Mapping[str, Any]] = None) -> dict[str, Any]:
    """Geste utilisateur local : dépose un fichier dans le registre confiné.

    ``kind`` est le kind bundle déclaré (optionnel si le contenu est
    sans ambiguïté). Retourne les métadonnées publiques à donner à
    l'IA pour ``yourcut.asset_import`` ; jamais de chemin.
    ``audio_only=True`` (P1-7) : import explicite « son seul, image
    interdite » depuis un conteneur type mp4 — kind ``audio``
    forcé, flux audio vérifié par ffprobe, flag porté par l'asset ;
    placement verrouillé sur piste audio A1/A2… (core.audio_only).
    ``rights`` (§2) : preuve de licence de l'asset externe (source,
    URL, auteur, licence exacte, crédit, date) — validée avant dépôt,
    persistée au registre puis dans le bundle à l'enregistrement.
    Média (video/audio/image, L14) : probe + contrôle de décodage
    ``ffmpeg -xerror`` + waveform dès le dépôt, sur le fichier
    confiné relu par hash, persistés au registre ; asset prouvé non
    décodable refusé typé ``asset_undecodable`` (nouvel asset
    révoqué, rien d'utilisable ne reste déposé) ; ``ffprobe_absent``
    signalé non bloquant dans le probe.
    """
    clean_rights = None
    if rights is not None:
        try:
            clean_rights = validate_rights(dict(rights))
        except RightsError as exc:
            raise AssetImportError(exc.code, str(exc)) from None
        # Garde-fous licence §3 à l'import : NC/ND/SA/Restricted/
        # source en pause refusés avant tout dépôt (warn toléré).
        try:
            enforce_licence_guards(clean_rights, phase="import")
        except LicenceGuardError as exc:
            raise AssetImportError(
                "licence_refused", str(exc)) from None
    audio_probe_info = None
    if audio_only:
        if kind not in (None, "audio"):
            raise AssetImportError(
                "invalid_argument",
                "audio_only exige kind=audio (son seul, image "
                "interdite).")
        kind = "audio"
        audio_probe_info = _probe_audio_stream(source)
    registry_kind = None
    if kind is not None:
        registry_kind = _BUNDLE_TO_REGISTRY.get(kind)
        if registry_kind is None:
            raise AssetImportError(
                "invalid_argument",
                f"kind inconnu : {kind!r} (attendu : "
                + "/".join(BUNDLE_KINDS) + ").")
    registry = _registry(root)
    try:
        existing_ids = {a.asset_id for a in registry.list_assets(
            project_id=project_id, include_revoked=True)}
        asset = registry.import_asset(
            source, project_id=project_id,
            approval=ImportApproval.by_user(rights=clean_rights),
            kind=registry_kind,
            audio_only=audio_only)
    except AssetError as exc:
        raise AssetImportError(exc.code, str(exc)) from None
    if asset.kind not in _REGISTRY_TO_BUNDLE:
        raise AssetImportError(
            "kind_mismatch",
            f"Contenu de kind registre {asset.kind!r} sans équivalent "
            "asset de bundle : dépôt refusé pour asset_import.")
    bundle_kind = _REGISTRY_TO_BUNDLE[asset.kind]
    waveform = None
    if bundle_kind in ("video", "audio", "image"):
        persisted = getattr(asset, "probe", None) or {}
        if persisted.get("probe_status") == "measured" \
                and persisted.get("decode_status") == "verified":
            # Dédupliqué déjà prouvé : réutiliser sans re-sonder.
            waveform = copy.deepcopy(asset.waveform) \
                if getattr(asset, "waveform", None) else None
            _gate_decodable(persisted)
        else:
            try:
                stored = registry.resolve_for_engine(
                    asset.asset_id, project_id=project_id)
            except AssetError as exc:
                raise AssetImportError(exc.code, str(exc)) from None
            if asset.format == "illustrator":
                # Id 51 : preuve par rasterisation réelle bornée
                # dès le dépôt (PNG jeté, dimensions persistées).
                _png, ai_info = _rasterize_illustrator(stored)
                probe = {
                    "probe_status": "measured",
                    "probe_source": "illustrator_deposit",
                    "container": "illustrator-pdf",
                    "has_video": True, "has_audio": False,
                    "width": ai_info["raster_width"],
                    "height": ai_info["raster_height"],
                    "display_width": ai_info["raster_width"],
                    "display_height": ai_info["raster_height"],
                    "decode_status": "verified",
                    "waveform_status": "absent"}
                waveform = None
            else:
                probe, waveform = _measure_media(
                    stored, bundle_kind, audio_only)
            if audio_probe_info is not None:
                probe.update(audio_probe_info)
            try:
                asset = registry.attach_probe(
                    asset.asset_id, project_id=project_id,
                    probe=probe, waveform=waveform)
            except AssetError as exc:
                raise AssetImportError(exc.code, str(exc)) from None
            try:
                _gate_decodable(probe)
            except AssetImportError:
                if asset.asset_id not in existing_ids:
                    # Nouvel asset prouvé inutilisable : révoqué,
                    # list_deposited ne le montre pas. Un asset
                    # préexistant (déduplication legacy) n'est pas
                    # révoqué — un bundle peut déjà le référencer ;
                    # le gate de validate_import empêchera l'import.
                    try:
                        registry.revoke(asset.asset_id,
                                        project_id=project_id)
                    except AssetError:
                        pass
                raise
    payload = _public(asset)
    if bundle_kind in ("transition", "modele", "plugin"):
        # Ids 63/64 : schéma fermé validé dès le dépôt sur le fichier
        # confiné ; invalide = refus typé, nouvel asset révoqué.
        try:
            stored_payload = registry.resolve_for_engine(
                asset.asset_id, project_id=project_id)
            payload[bundle_kind] = _payload_summary(
                bundle_kind, stored_payload)
        except AssetImportError:
            if asset.asset_id not in existing_ids:
                try:
                    registry.revoke(asset.asset_id,
                                    project_id=project_id)
                except AssetError:
                    pass
            raise
        except AssetError as exc:
            raise AssetImportError(exc.code, str(exc)) from None
    if bundle_kind == "modele3d":
        # Id 65 : résumé mesuré du modèle parsé localement.
        from yourcut.core.model3d import parse_model3d
        try:
            stored_model = registry.resolve_for_engine(
                asset.asset_id, project_id=project_id)
            model = parse_model3d(stored_model.read_bytes(),
                                  asset.format)
        except AssetError as exc:
            raise AssetImportError(exc.code, str(exc)) from None
        payload["model3d"] = {
            "format": model["format"],
            "vertices": model["vertex_count"],
            "faces": model["face_count"],
            "bbox_min": model["bbox_min"],
            "bbox_max": model["bbox_max"]}
    if bundle_kind == "police":
        # Id 61 : famille lue dans la police déposée, licence à
        # déclarer à l'import (font_licence ou preuve rights).
        try:
            stored_font = registry.resolve_for_engine(
                asset.asset_id, project_id=project_id)
        except AssetError as exc:
            raise AssetImportError(exc.code, str(exc)) from None
        payload["font"] = {
            "format": asset.format,
            "family": _font_family(stored_font, asset.format),
            "licence_declared": bool(
                clean_rights and clean_rights.get("licence"))}
    if asset.format == "illustrator":
        try:
            stored_ai = registry.resolve_for_engine(
                asset.asset_id, project_id=project_id)
        except AssetError as exc:
            raise AssetImportError(exc.code, str(exc)) from None
        payload["illustrator"] = _illustrator_info(stored_ai)

    if asset.format in _CAPTIONS_PARSED_FORMATS:
        # ASS / transcription (ids 58/59) : preuve de parse dès le
        # dépôt, sur le fichier confiné relu par hash.
        try:
            stored_captions = registry.resolve_for_engine(
                asset.asset_id, project_id=project_id)
        except AssetError as exc:
            raise AssetImportError(exc.code, str(exc)) from None
        payload["captions"] = _captions_summary(
            asset.format, stored_captions)
    if audio_probe_info is not None and payload.get("probe"):
        payload["probe"].update(audio_probe_info)
    if waveform:
        # L'IA voit durée/dimensions/peaks avant approbation.
        payload["waveform"] = copy.deepcopy(waveform)
    if asset.kind == "lottie":
        payload["next_step_fr"] = (
            "Transmettre asset_id et sha256 à l'IA, qui appelle "
            "yourcut.lottie_import (approbation renforcée signée) "
            "pour importer l'animation dans le projet EffectCraft "
            "du bundle.")
    else:
        payload["next_step_fr"] = (
            "Transmettre asset_id, kind et sha256 à l'IA, qui appelle "
            "yourcut.asset_import (approbation renforcée signée) pour "
            "enregistrer l'asset dans le projet.")
    return payload


def list_deposited(root: str | Path,
                   project_id: str) -> list[dict[str, Any]]:
    """Assets déposés pour un projet (métadonnées publiques seulement)."""
    try:
        assets = _registry(root).list_assets(project_id=project_id)
    except AssetError as exc:
        raise AssetImportError(exc.code, str(exc)) from None
    return [_public(a) for a in assets
            if a.kind in _REGISTRY_TO_BUNDLE]


def _bundle(root: Path, project_id: str) -> tuple[Path, dict]:
    try:
        return _find_bundle(root, project_id)
    except CanonicalToolError as exc:
        raise AssetImportError(exc.code, exc.message_fr) from None


def _validate_one(root: Path, doc: dict, project_id: str,
                  item: Mapping[str, Any]) -> tuple[dict, Any]:
    """Valide un asset déposé ; retourne (item figé, asset registre)."""
    asset_id = item.get("asset_id")
    kind = item.get("kind")
    if not isinstance(asset_id, str) or not asset_id:
        raise AssetImportError(
            "invalid_argument", "asset_id requis pour chaque asset.")
    match = _SHA_RE.match(str(item.get("sha256") or ""))
    if match is None:
        raise AssetImportError(
            "invalid_argument", "sha256 : 64 hexadécimaux requis.")
    sha256 = match.group(1)
    if kind == "lottie":
        raise AssetImportError(
            "invalid_argument",
            "yourcut.asset_import ne prend pas kind=lottie (pas un "
            "média timeline) : utiliser yourcut.lottie_import.")
    registry_kind = _BUNDLE_TO_REGISTRY.get(kind)
    if registry_kind is None:
        raise AssetImportError(
            "invalid_argument", f"kind inconnu : {kind!r}.")
    audio_only = item.get("audio_only", False)
    if not isinstance(audio_only, bool) or (audio_only
                                              and kind != "audio"):
        raise AssetImportError(
            "invalid_argument",
            "audio_only : booléen requis, kind=audio obligatoire "
            "(son seul, image interdite).")
    auto_proxy = item.get("auto_proxy")
    if auto_proxy is not None and not isinstance(auto_proxy, bool):
        raise AssetImportError(
            "invalid_argument", "auto_proxy : booléen attendu.")
    if auto_proxy and (kind != "video" or audio_only):
        raise AssetImportError(
            "proxy_not_applicable",
            "auto_proxy : un proxy ne s'applique qu'à une vidéo "
            "(kind=video, pas audio_only). Rien n'est importé, "
            "aucune approbation n'est demandée.")
    frozen_effective = item.get("auto_proxy_effective")
    if frozen_effective is not None and not isinstance(
            frozen_effective, bool):
        raise AssetImportError(
            "invalid_argument", "auto_proxy_effective invalide.")

    existing = next(
        (a for a in doc.get("assets") or []
         if isinstance(a, dict) and a.get("id") == asset_id), None)
    if existing is not None and (
            existing.get("kind") != kind
            or bool(existing.get("audio_only")) is not audio_only
            or str(existing.get("sha256") or "").removeprefix(
                "sha256:") != sha256):
        raise AssetImportError(
            "asset_conflict",
            f"Asset {asset_id} déjà présent dans le projet avec un "
            "autre kind/hash : refusé plutôt qu'écrasé.")
    try:
        asset = _registry(root).get(asset_id, project_id=project_id)
    except AssetError:
        raise AssetImportError(
            "asset_not_found",
            f"Asset {asset_id} non déposé pour ce projet : "
            "l'utilisateur dépose d'abord le fichier en confiné "
            "(yourcut import deposit, glisser-déposer UI ou "
            "téléchargement manuel pour une URL). Aucun réseau "
            "n'est contacté, rien n'est importé, aucune "
            "approbation n'est demandée.") from None
    if asset.revoked:
        raise AssetImportError(
            "asset_not_found",
            f"Asset {asset_id} révoqué ou introuvable pour ce "
            "projet : rien n'est importé.")
    if asset.kind != registry_kind:
        raise AssetImportError(
            "asset_kind_mismatch",
            f"Asset {asset_id} déposé en kind "
            f"{_REGISTRY_TO_BUNDLE.get(asset.kind, asset.kind)!r}, "
            f"déclaré {kind!r} : refusé.")
    if bool(getattr(asset, "audio_only", False)) is not audio_only:
        raise AssetImportError(
            "asset_kind_mismatch",
            f"Asset {asset_id} déposé "
            f"{'audio-only (son seul)' if asset.audio_only else 'normal'}, "
            f"déclaré audio_only={audio_only} : refusé, le flag "
            "d'import ne se change pas à l'enregistrement.")
    if asset.sha256 != sha256:
        raise AssetImportError(
            "asset_hash_mismatch",
            f"Hash déclaré différent du contenu déposé pour "
            f"{asset_id} : refusé, rien n'est importé.")
    if asset.format == "illustrator":
        # Id 51 : rasteriseur présent + PDF Illustrator valide,
        # avant approbation (preuve de rendu faite au dépôt).
        if shutil.which("pdftoppm") is None:
            raise AssetImportError(
                "write_not_available",
                "Import Illustrator : pdftoppm introuvable ; "
                "rien n'est importé, aucune approbation demandée.")
        try:
            stored_ai = _registry(root).resolve_for_engine(
                asset_id, project_id=project_id)
        except AssetError:
            raise AssetImportError(
                "asset_not_found",
                f"Asset {asset_id} indisponible : rien n'est "
                "importé.") from None
        _illustrator_info(stored_ai)
    elif kind in ("video", "audio", "image"):
        probe = getattr(asset, "probe", None)
        if not probe or probe.get("probe_status") != "measured" \
                or probe.get("decode_status") != "verified":
            try:
                stored = _registry(root).resolve_for_engine(
                    asset_id, project_id=project_id)
            except AssetError:
                raise AssetImportError(
                    "asset_not_found",
                    f"Asset {asset_id} indisponible : rien n'est "
                    "importé, aucune approbation n'est demandée."
                ) from None
            probe, _waveform = _measure_media(
                stored, kind, audio_only,
                probe_source="ffprobe_import")
        _gate_decodable(probe)
    settings = doc.get("settings") if isinstance(
        doc.get("settings"), dict) else {}
    effective = frozen_effective if frozen_effective is not None \
        else auto_proxy if auto_proxy is not None \
        else bool(settings.get("proxy_auto_on_import")
                  and kind == "video" and not audio_only)
    # Ids 63/64 : payload JSON revalidé avant approbation, résumé
    # figé dans l'empreinte approuvée.
    payload_summary = None
    if kind in ("transition", "modele", "plugin"):
        try:
            stored_payload = _registry(root).resolve_for_engine(
                asset_id, project_id=project_id)
        except AssetError:
            raise AssetImportError(
                "asset_not_found",
                f"Asset {asset_id} indisponible : rien n'est "
                "importé.") from None
        payload_summary = _payload_summary(kind, stored_payload)
    # Id 48 : séquence d'images — asset_id = première image,
    # sequence_asset_ids = toutes les images déposées dans l'ordre.
    sequence = None
    if item.get("sequence_asset_ids") is not None:
        sequence = _validate_sequence(root, project_id, asset_id, kind, item)
    elif item.get("sequence_fps") is not None:
        raise AssetImportError(
            "invalid_argument",
            "sequence_fps sans sequence_asset_ids : refusé.")
    clean_item = {"asset_id": asset_id, "kind": kind,
                  "sha256": sha256}
    if audio_only:
        clean_item["audio_only"] = True
    if payload_summary is not None:
        clean_item["payload_summary"] = payload_summary
    if sequence is not None:
        clean_item.update(sequence)
    if auto_proxy is not None:
        clean_item["auto_proxy"] = auto_proxy
    if effective:
        clean_item["auto_proxy_effective"] = True
    return clean_item, asset


def validate_import(root: str | Path,
                    params: Mapping[str, Any]) -> dict[str, Any]:
    """Validation métier complète avant toute demande d'approbation.

    Retourne les paramètres exacts figés dans la demande signée.
    Lève :class:`AssetImportError` typée ; rien n'est modifié.
    Lot 29 : ``assets`` (lot tout-ou-rien 1..100, ids 42/71),
    ``origin`` (deposit/drag_drop/url, plus phone/camera/
    cloud_download wave2-z05 : fichier local déjà déposé),
    ``source_url`` (id 70,
    zéro réseau, provenance confrontée au dépôt confiné) et
    ``font_licence`` (id 61, licence déclarée pour kind=police).
    """
    root = Path(root)
    project_id = params["project_id"]
    origin = params.get("origin")
    if origin not in (None, "deposit", "drag_drop", "url",
                      "phone", "camera", "cloud_download"):
        raise AssetImportError(
            "invalid_argument",
            "origin : deposit, drag_drop, url, phone, camera "
            "ou cloud_download (fichier déjà transféré/"
            "téléchargé localement et déposé en confiné).")
    source_url = params.get("source_url")
    if source_url is not None:
        source_url = _validate_source_url(source_url)
        origin = origin or "url"
        if origin != "url":
            raise AssetImportError(
                "invalid_argument",
                "source_url exige origin=url (ou absent).")
    font_licence = params.get("font_licence")
    if font_licence is not None and (
            not isinstance(font_licence, str)
            or not font_licence.strip()
            or len(font_licence) > 200
            or any(ord(c) < 0x20 for c in font_licence)):
        raise AssetImportError(
            "invalid_argument",
            "font_licence : licence déclarée texte borné requise.")
    batch = params.get("assets")
    single = {k: params.get(k) for k in
              ("asset_id", "kind", "sha256", "audio_only",
               "auto_proxy", "auto_proxy_effective",
               "sequence_asset_ids", "sequence_fps")
              if params.get(k) is not None}
    if batch is not None and single:
        raise AssetImportError(
            "invalid_argument",
            "Donne soit asset_id/kind/sha256, soit assets (lot), "
            "pas les deux.")
    if batch is None and not single:
        raise AssetImportError(
            "invalid_argument",
            "asset_id/kind/sha256 requis, ou assets pour un lot "
            "(import multiple / glisser-déposer).")
    if source_url is not None and batch is not None:
        raise AssetImportError(
            "invalid_argument",
            "source_url : un seul asset à la fois (provenance "
            "exacte par fichier).")
    items: list[Mapping[str, Any]]
    if batch is not None:
        if not isinstance(batch, list) or not 1 <= len(batch) <= 100:
            raise AssetImportError(
                "invalid_argument",
                "assets : liste de 1 à 100 assets déposés.")
        if not all(isinstance(i, dict) for i in batch):
            raise AssetImportError(
                "invalid_argument",
                "assets : chaque entrée est un objet "
                "{asset_id, kind, sha256}.")
        ids = [i.get("asset_id") for i in batch]
        shas = [str(i.get("sha256") or "").removeprefix("sha256:")
                for i in batch]
        if len(set(ids)) != len(ids) or len(set(shas)) != len(shas):
            raise AssetImportError(
                "invalid_argument",
                "assets : doublon asset_id/sha256 dans le lot, "
                "refusé plutôt que dédupliqué en silence.")
        items = batch
    else:
        items = [single]
    _bundle_dir, doc = _bundle(root, project_id)
    if doc.get("revision") != params["expected_revision"]:
        raise AssetImportError(
            "revision_conflict",
            f"Révision du projet {doc.get('revision')!r} différente "
            f"de expected_revision {params['expected_revision']} : "
            "relire le projet et refaire la demande.")
    # Tout-ou-rien : chaque asset du lot est validé avant toute
    # demande d'approbation ; un seul refus bloque le lot entier.
    validated = [_validate_one(root, doc, project_id, item)
                 for item in items]
    for clean_item, asset in validated:
        if clean_item["kind"] == "police":
            declared = font_licence or (
                (getattr(asset, "rights", None) or {}).get("licence"))
            if not declared:
                raise AssetImportError(
                    "licence_required",
                    "Import de police : licence déclarée requise "
                    "(font_licence ou preuve rights au dépôt) ; "
                    "rien n'est importé, aucune approbation "
                    "n'est demandée.")
    if source_url is not None:
        _item, asset = validated[0]
        rights_url = (getattr(asset, "rights", None)
                      or {}).get("source_url")
        if rights_url != source_url:
            raise AssetImportError(
                "url_provenance_mismatch",
                "source_url ne correspond pas à la preuve rights "
                "du fichier déposé en confiné : aucun réseau "
                "n'est contacté, rien n'est importé. Déposer le "
                "fichier téléchargé avec sa preuve (source_url "
                "exacte), puis réappeler.")
    if batch is not None:
        clean = {
            "project_id": project_id,
            "expected_revision": params["expected_revision"],
            "assets": [item for item, _a in validated],
        }
    else:
        item = validated[0][0]
        clean = {
            "project_id": project_id,
            "asset_id": item["asset_id"],
            "kind": item["kind"],
            "sha256": item["sha256"],
            "expected_revision": params["expected_revision"],
        }
        for extra in ("audio_only", "payload_summary",
                      "sequence_asset_ids", "sequence_fps",
                      "sequence_signature", "sequence_report",
                      "auto_proxy", "auto_proxy_effective"):
            if item.get(extra) is not None:
                clean[extra] = item[extra]
    # Seulement si présents : l'empreinte legacy ne bouge pas.
    if origin is not None:
        clean["origin"] = origin
    if source_url is not None:
        clean["source_url"] = source_url
    if font_licence is not None:
        clean["font_licence"] = font_licence.strip()

    return clean


def _validate_sequence(root: Path, project_id: str, asset_id: str,
                       kind: str, params: Mapping[str, Any]) -> dict:
    """Validation séquence d'images (id 48) avant approbation."""
    if kind != "image":
        raise AssetImportError(
            "invalid_argument",
            "Séquence d'images : kind=image requis (asset_id = "
            "première image).")
    ids = params.get("sequence_asset_ids")
    fps = params.get("sequence_fps", 30)
    if not isinstance(ids, list) or not 2 <= len(ids) <= 1000 \
            or any(not isinstance(i, str) or not i for i in ids) \
            or len(set(ids)) != len(ids) or ids[0] != asset_id \
            or isinstance(fps, bool) or not isinstance(fps, int) \
            or not 1 <= fps <= 120:
        raise AssetImportError(
            "invalid_argument",
            "Séquence refusée : sequence_asset_ids 2..1000 ids "
            "uniques commençant par asset_id et sequence_fps "
            "entier 1..120 requis.")
    frames, dims, numbers = [], set(), []
    for frame_id in ids:
        try:
            frame = _registry(root).get(
                frame_id, project_id=project_id)
        except AssetError:
            raise AssetImportError(
                "asset_not_found",
                f"Image de séquence {frame_id} non déposée pour ce "
                "projet : rien n'est importé.") from None
        if frame.revoked or frame.kind != "image":
            raise AssetImportError(
                "asset_kind_mismatch",
                f"Image de séquence {frame_id} révoquée ou non "
                "image : refusée.")
        probe = getattr(frame, "probe", None) or {}
        if probe.get("width") and probe.get("height"):
            dims.add((probe["width"], probe["height"]))
        match = re.search(r"(\d+)(?:\.[A-Za-z0-9]+)?$",
                          frame.display_name or "")
        numbers.append(int(match.group(1)) if match else None)
        frames.append(frame)
    if len(dims) > 1:
        raise AssetImportError(
            "invalid_argument",
            f"Séquence refusée : dimensions d'images différentes "
            f"{sorted(dims)}.")
    gaps: list[int] = []
    if all(n is not None for n in numbers):
        present = set(numbers)
        if len(present) != len(numbers):
            raise AssetImportError(
                "invalid_argument",
                "Séquence refusée : numéros d'images en double "
                f"{sorted(numbers)}.")
        gaps = [n for n in range(min(present), max(present) + 1)
                if n not in present][:100]
    signature = hashlib.sha256(
        ("|".join(f.sha256 for f in frames)
         + f"|fps={fps}").encode()).hexdigest()
    width, height = next(iter(dims), (None, None))
    return {
        "sequence_asset_ids": list(ids), "sequence_fps": fps,
        "sequence_signature": signature,
        "sequence_report": {
            "frame_count": len(ids), "fps": fps,
            "width": width, "height": height,
            "duration_s": round(len(ids) / fps, 3),
            "frame_numbers": numbers, "gaps": gaps}}


def _sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _publish_media(bundle: Path, source: Path, sha256: str,
                   ext: str) -> str:
    """Copie content-addressed dans media/, jamais d'écrasement."""
    media_dir = bundle / "media"
    if media_dir.is_symlink():
        raise AssetImportError(
            "invalid_bundle", "Dossier media du bundle symbolique : refusé.")
    media_dir.mkdir(parents=True, exist_ok=True)
    if media_dir.is_symlink() or not media_dir.is_dir():
        raise AssetImportError(
            "invalid_bundle", "Dossier media du bundle invalide : refusé.")
    final = media_dir / f"{sha256}{ext}"
    if final.is_symlink():
        raise AssetImportError(
            "invalid_bundle", "Média cible symbolique dans le bundle : refusé.")
    if final.is_file():
        if _sha256_file(final) != sha256:
            raise AssetImportError(
                "asset_hash_mismatch",
                "Média déjà présent dans le bundle avec un hash "
                "différent de son nom : refusé plutôt qu'écrasé.")
        return f"media/{final.name}"
    fd, tmp_name = tempfile.mkstemp(dir=str(media_dir),
                                    prefix=".import-", suffix=".tmp")
    try:
        with os.fdopen(fd, "wb") as out, source.open("rb") as inp:
            shutil.copyfileobj(inp, out, length=1 << 20)
            out.flush()
            os.fsync(out.fileno())
        if _sha256_file(Path(tmp_name)) != sha256:
            raise AssetImportError(
                "asset_hash_mismatch",
                "Copie d'import altérée (hash différent) : refusée.")
        try:
            os.link(tmp_name, final)  # jamais d'écrasement
        except FileExistsError:
            if _sha256_file(final) != sha256:
                raise AssetImportError(
                    "asset_hash_mismatch",
                    "Média cible apparu pendant l'import avec un "
                    "hash différent : refusé.") from None
    finally:
        try:
            os.unlink(tmp_name)
        except OSError:
            pass
    return f"media/{final.name}"


def _atomic_write_json(path: Path, payload: Mapping[str, Any]) -> None:
    data = (json.dumps(payload, ensure_ascii=False, indent=2,
                       sort_keys=True, allow_nan=False) + "\n"
            ).encode("utf-8")
    fd, tmp_name = tempfile.mkstemp(dir=str(path.parent),
                                    prefix=f".{path.name}.",
                                    suffix=".tmp")
    try:
        os.fchmod(fd, 0o600)
        with os.fdopen(fd, "wb") as handle:
            handle.write(data)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(tmp_name, path)
    except BaseException:
        try:
            os.unlink(tmp_name)
        except OSError:
            pass
        raise



def _finish_auto_proxy(root: Path, clean: Mapping[str, Any],
                       result: dict) -> dict:
    """Lot wave04 (108) : persiste le réglage auto à l'import si
    demandé explicitement, puis crée le proxy 540p dans la même
    approbation (échec proxy rapporté honnêtement, import conservé)."""
    if "auto_proxy" in clean:
        bundle, doc = _bundle(root, clean["project_id"])
        settings = doc.get("settings")
        if not isinstance(settings, dict):
            settings = {}
            doc = {**doc, "settings": settings}
        if settings.get("proxy_auto_on_import") is not clean["auto_proxy"]:
            out = copy.deepcopy(doc)
            out.setdefault("settings", {})[
                "proxy_auto_on_import"] = clean["auto_proxy"]
            _atomic_write_json(bundle / "yourcut.json", out)
    result["auto_proxy"] = bool(clean.get("auto_proxy_effective"))
    result["proxy_auto_on_import"] = (
        clean["auto_proxy"] if "auto_proxy" in clean else None)
    if clean.get("auto_proxy_effective"):
        from yourcut.mcp.asset_proxy import ProxyError, execute_create
        try:
            result["proxy"] = execute_create(root, {
                "project_id": clean["project_id"],
                "asset_id": clean["asset_id"],
                "preset": "proxy-540p",
                "expected_revision": clean["expected_revision"]})
        except ProxyError as exc:
            result["proxy"] = None
            result["proxy_error"] = {
                "code": exc.code, "message_fr": exc.message_fr}
    return result


def execute_import(root: str | Path,
                   clean: Mapping[str, Any]) -> dict[str, Any]:
    """Exécuteur post-approbation signée : enregistre l'asset déposé.

    Revalide tout (l'état a pu changer entre demande et approbation),
    copie le média dans le bundle et ajoute l'entrée ``assets[]`` à
    révision égale (voir docstring du module). Aucun chemin renvoyé.
    """
    root = Path(root)
    clean = validate_import(root, clean)
    if clean.get("sequence_asset_ids"):
        return _execute_sequence(root, clean)
    if clean.get("assets") is not None:
        # Lot tout-ou-rien déjà validé en entier ci-dessus ; chaque
        # asset est ensuite enregistré par le même chemin unitaire
        # (revalidation par asset, révision inchangée).
        results = []
        for item in clean["assets"]:
            results.append(execute_import(root, {
                "project_id": clean["project_id"],
                "expected_revision": clean["expected_revision"],
                **item,
                **({"origin": clean["origin"]}
                   if clean.get("origin") else {}),
                **({"font_licence": clean["font_licence"]}
                   if clean.get("font_licence") else {})}))
        return {
            "project_id": clean["project_id"],
            "revision": clean["expected_revision"],
            "origin": clean.get("origin") or "deposit",
            "imported": results,
            "total": len(results),
            "already_imported": all(
                r["already_imported"] for r in results),
            "message_fr": (
                f"{len(results)} asset(s) enregistré(s) en lot "
                "tout-ou-rien (import multiple / glisser-déposer "
                "confiné) : visibles via asset_list."),
        }

    bundle, doc = _bundle(root, clean["project_id"])
    try:
        asset = _registry(root).get(
            clean["asset_id"], project_id=clean["project_id"])
        stored = _registry(root).resolve_for_engine(
            clean["asset_id"], project_id=clean["project_id"])
    except AssetError as exc:
        raise AssetImportError(
            "asset_not_found",
            f"Asset {clean['asset_id']} indisponible au moment de "
            "l'exécution : rien n'est importé.") from exc
    ext = stored.suffix.lower()
    if not _EXT_RE.match(ext):
        raise AssetImportError(
            "invalid_bundle", "Extension canonique du dépôt invalide.")
    # Probe/waveform persistés au dépôt réutilisés (L14, hash déjà
    # revérifié) ; legacy sans preuve concluant : mesurés ici.
    # Gate AVANT publication : un média corrompu legacy n'entre
    # jamais dans media/ du bundle.
    measured: dict[str, Any] = {}
    peaks = None
    waveform_source = "generated_at_import"
    illustrator = None
    raster_relative = None
    if asset.format == "illustrator":
        # Id 51 : raster PNG borné publié en premier chemin
        # (utilisable en timeline), .ai original conservé ensuite.
        png, illustrator = _rasterize_illustrator(stored)
        measured = {
            "probe_status": "measured",
            "probe_source": "illustrator_import",
            "container": "illustrator-pdf",
            "has_video": True, "has_audio": False,
            "width": illustrator["raster_width"],
            "height": illustrator["raster_height"],
            "display_width": illustrator["raster_width"],
            "display_height": illustrator["raster_height"],
            "decode_status": "verified",
            "waveform_status": "absent",
            "illustrator": illustrator}
        with tempfile.NamedTemporaryFile(
                suffix=".png", delete=False) as tmp_png:
            tmp_png.write(png)
            tmp_png_path = Path(tmp_png.name)
        try:
            raster_relative = _publish_media(
                bundle, tmp_png_path,
                illustrator["raster_sha256"], ".png")
        finally:
            tmp_png_path.unlink(missing_ok=True)
    elif clean["kind"] == "police":
        # Id 61 : famille + licence déclarée persistées au probe.
        measured = {
            "font_family": _font_family(stored, asset.format),
            "font_licence": clean.get("font_licence") or (
                (getattr(asset, "rights", None) or {})
                .get("licence"))}
    elif clean["kind"] in ("video", "audio", "image"):
        persisted = getattr(asset, "probe", None) or {}
        if persisted.get("probe_status") == "measured" \
                and persisted.get("decode_status") == "verified":
            measured = copy.deepcopy(persisted)
            if getattr(asset, "waveform", None):
                peaks = list(asset.waveform["peaks"])
                waveform_source = asset.waveform["source"]
        else:
            measured, waveform_rec = _measure_media(
                stored, clean["kind"], bool(clean.get("audio_only")),
                probe_source="ffprobe_import")
            if waveform_rec:
                peaks = waveform_rec["peaks"]
                waveform_source = waveform_rec["source"]
        _gate_decodable(measured)
    # ASS / transcription (ids 58/59) : re-parse complet avant
    # publication ; résumé persisté dans le probe de l'entrée.
    captions_summary = _captions_summary(asset.format, stored)
    if captions_summary is not None:
        measured = {**measured, "captions": captions_summary}
    if clean["kind"] in ("transition", "modele", "plugin"):
        measured = {clean["kind"]: clean["payload_summary"]}
    elif clean["kind"] in ("image", "video") \
            and not measured.get("dominant_color"):
        # Id 91 : assets déposés avant la mesure de couleur.
        dominant = _dominant_color(stored)
        if dominant is not None:
            measured = {**measured, "dominant_color": dominant}
    relative = _publish_media(bundle, stored, clean["sha256"], ext)
    already_imported = any(
        isinstance(a, dict) and a.get("id") == clean["asset_id"]
        for a in doc.get("assets") or [])
    result = {
        "project_id": clean["project_id"],
        "asset_id": clean["asset_id"],
        "kind": clean["kind"],
        "format": asset.format,
        "sha256": clean["sha256"],
        "size_bytes": asset.size,
        "revision": doc.get("revision"),
        "already_imported": already_imported,
        "audio_only": bool(clean.get("audio_only")),
        "rights": dict(asset.rights) if getattr(asset, "rights", None)
                  else None,
    }
    result["probe"] = measured or None
    result["origin"] = clean.get("origin") or "deposit"
    if result["origin"] in ("phone", "camera", "cloud_download"):
        # Fallback local wave2-z05 : ni appareil ni cloud
        # contactés, le fichier déposé en confiné fait foi.
        result["local_fallback"] = True
        result["network_fetched"] = False
        result["device_accessed"] = False
    if clean.get("source_url"):
        result["source_url"] = clean["source_url"]
        result["network_fetched"] = False
    if illustrator is not None:
        result["illustrator"] = illustrator
    if clean["kind"] == "police":
        result["font"] = measured
    result["captions"] = captions_summary
    result["waveform_peaks"] = len(peaks) if peaks else 0
    if already_imported:
        # Preuve rafraîchie au dépôt (réimport même contenu) : le
        # bundle suit, sinon il garderait une preuve périmée.
        # Idem probe/waveform absents (assets importés avant vague 8).
        out = copy.deepcopy(doc)
        changed = False
        for entry in out.get("assets") or []:
            if isinstance(entry, dict) \
                    and entry.get("id") == clean["asset_id"]:
                if getattr(asset, "rights", None):
                    entry["rights"] = {
                        **asset.rights, "sha256": clean["sha256"],
                        "imported_at": asset.imported_at}
                    changed = True
                if measured and (not (entry.get("probe") or {}).get(
                        "probe_status")
                        or (measured.get("dominant_color") and not
                            (entry.get("probe") or {}).get(
                                "dominant_color"))):
                    entry.setdefault("probe", {}).update(measured)
                    changed = True
                if peaks and not entry.get("waveform"):
                    entry["waveform"] = {
                        "peaks": peaks,
                        "source": waveform_source}
                    changed = True
        if changed:
            _atomic_write_json(bundle / "yourcut.json", out)
        if clean["kind"] == "transition":
            _publish_transition_catalog(
                bundle, clean["payload_summary"], clean["asset_id"])
            result["transition"] = clean["payload_summary"]
        if clean["kind"] == "modele":
            result["modele"] = clean["payload_summary"]
        if clean["kind"] == "plugin":
            _publish_plugin_catalog(
                bundle, clean["payload_summary"], clean["asset_id"])
            result["plugin"] = clean["payload_summary"]
        result["message_fr"] = (
            "Asset déjà enregistré dans le projet (même id, même "
            "hash) : aucun doublon créé.")
        return _finish_auto_proxy(root, clean, result)
    out = copy.deepcopy(doc)
    assets = out.get("assets")
    if not isinstance(assets, list):
        assets = []
        out["assets"] = assets
    entry = {
        "id": clean["asset_id"],
        "kind": clean["kind"],
        # Nom/date au niveau asset : recherche par nom et par date
        # (asset_list) sans fouiller la preuve rights.
        "display_name": asset.display_name,
        "imported_at": asset.imported_at,
        # Provenance au niveau asset (wave2-z05 : phone/camera/
        # cloud_download = fichier local déposé, zéro réseau).
        "origin": clean.get("origin") or "deposit",
        "sha256": clean["sha256"],
        "paths": ([raster_relative, relative]
                  if raster_relative else [relative]),
        "probe": {"format": asset.format, "size_bytes": asset.size,
                  "source": "asset_import",
                  "origin": clean.get("origin") or "deposit",
                  **({"source_url": clean["source_url"]}
                     if clean.get("source_url") else {}),
                  **measured},
        # Preuve complète persistée dans le bundle (§2) : elle voyage
        # avec le projet, exportable pour contester un Content ID.
        "rights": ({**asset.rights, "sha256": clean["sha256"],
                    "imported_at": asset.imported_at}
                   if getattr(asset, "rights", None)
                   else {"licence": asset.licence} if asset.licence
                   else {}),
    }
    if peaks:
        entry["waveform"] = {"peaks": peaks,
                             "source": waveform_source}
    if clean.get("audio_only"):
        # Verrou porté par le document (P1-7) : validation bundle,
        # plan et rendu refusent tout placement hors piste audio.
        entry["audio_only"] = True
        entry["probe"].update({"audio_only": True,
                                "video_forbidden": True})
    if clean["kind"] == "modele":
        preview_rel, preview_info = _render_modele_preview(
            bundle, clean["payload_summary"])
        entry["paths"].append(preview_rel)
        entry["probe"]["preview"] = preview_info
        result["modele"] = clean["payload_summary"]
        result["preview"] = preview_info
    if clean["kind"] == "transition":
        _publish_transition_catalog(
            bundle, clean["payload_summary"], clean["asset_id"])
        result["transition"] = clean["payload_summary"]
    if clean["kind"] == "plugin":
        _publish_plugin_catalog(
            bundle, clean["payload_summary"], clean["asset_id"])
        result["plugin"] = clean["payload_summary"]
    assets.append(entry)
    history = out.get("history")
    if isinstance(history, dict):
        operations = history.get("operations")
        if not isinstance(operations, list):
            operations = []
            history["operations"] = operations
        operations.append({
            "id": f"op_import_{clean['asset_id'][-12:]}",
            "revision_after": doc.get("revision"),
            "label": f"Import asset {clean['asset_id']} "
                     f"({clean['kind']})",
            "created_at": datetime.now(timezone.utc).isoformat(),
        })
    _atomic_write_json(bundle / "yourcut.json", out)
    result["message_fr"] = (
        "Asset enregistré dans le projet : visible via asset_list / "
        "asset_probe, utilisable par clip.add (plan approuvé).")
    return _finish_auto_proxy(root, clean, result)


def _publish_plugin_catalog(bundle: Path, summary: Mapping,
                            asset_id: str) -> None:
    """Fusionne le plugin déclaratif importé (z14) dans
    catalogs/plugins.json, remplacement par id+version."""
    catalog_dir = bundle / "catalogs"
    if catalog_dir.is_symlink():
        raise AssetImportError(
            "invalid_bundle", "Dossier catalogs symbolique : refusé.")
    catalog_dir.mkdir(parents=True, exist_ok=True)
    target = catalog_dir / "plugins.json"
    entries = None
    if target.is_file() and not target.is_symlink():
        try:
            stored = json.loads(target.read_text(encoding="utf-8"))
            entries = stored.get("entries") \
                if isinstance(stored, dict) else stored
        except (OSError, ValueError):
            entries = None
    if not isinstance(entries, list):
        entries = []
    entry = {**copy.deepcopy(dict(summary)),
             "imported_asset_id": asset_id}
    entries = [e for e in entries
               if not (isinstance(e, dict)
                       and e.get("id") == summary["id"]
                       and e.get("version") == summary["version"])]
    entries.append(entry)
    _atomic_write_json(target, {"entries": entries})


def _publish_transition_catalog(bundle: Path, summary: Mapping,
                                asset_id: str) -> None:
    """Fusionne la transition importée dans catalogs/transitions.json.

    Le catalogue bundle remplace l'intégré à la lecture : on part de
    l'existant ou de l'intégré pour ne jamais perdre les transitions
    de base. Remplacement par id (réimport = même entrée).
    """
    from yourcut.core.read_tools import DEFAULT_TRANSITION_CATALOG
    catalog_dir = bundle / "catalogs"
    if catalog_dir.is_symlink():
        raise AssetImportError(
            "invalid_bundle", "Dossier catalogs symbolique : refusé.")
    catalog_dir.mkdir(parents=True, exist_ok=True)
    target = catalog_dir / "transitions.json"
    entries = None
    if target.is_file() and not target.is_symlink():
        try:
            stored = json.loads(target.read_text(encoding="utf-8"))
            entries = stored.get("entries") \
                if isinstance(stored, dict) else stored
        except (OSError, ValueError):
            entries = None
    if not isinstance(entries, list) or not entries:
        entries = copy.deepcopy(DEFAULT_TRANSITION_CATALOG)
    entry = {"id": summary["id"], "name_fr": summary["name_fr"],
             "category": "importee",
             "transition_kind": summary["transition_kind"],
             "duration_ms": summary["duration_ms"],
             "imported_asset_id": asset_id,
             "params": [{"name": "duration_ticks",
                         "type": "integer", "min": 0}]}
    for key in ("direction", "color"):
        if summary.get(key):
            entry[key] = summary[key]
    entries = [e for e in entries
               if not (isinstance(e, dict)
                       and e.get("id") == summary["id"])]
    entries.append(entry)
    _atomic_write_json(target, {"entries": entries})


def _render_modele_preview(bundle: Path, summary: Mapping):
    """Aperçu PNG réel du modèle importé (PIL, borné 1280 px)."""
    try:
        from PIL import Image, ImageDraw, ImageFont
    except ImportError:
        raise AssetImportError(
            "write_not_available",
            "Aperçu modèle : PIL indisponible, rien n'est importé."
        ) from None
    width, height = summary["width"], summary["height"]
    scale = min(1.0, 1280 / max(width, height))
    pw, ph = max(16, round(width * scale)), max(16, round(height * scale))
    image = Image.new("RGB", (pw, ph), summary["background"])
    draw = ImageDraw.Draw(image)
    for element in summary["elements"]:
        x0, y0 = element["x"] * pw, element["y"] * ph
        x1 = (element["x"] + element["w"]) * pw
        y1 = (element["y"] + element["h"]) * ph
        if element["kind"] == "shape":
            if element.get("shape") == "ellipse":
                draw.ellipse([x0, y0, x1, y1], fill=element["fill"])
            else:
                draw.rectangle([x0, y0, x1, y1], fill=element["fill"])
        else:
            size = max(8, round(element["font_size"] * scale))
            try:
                font = ImageFont.load_default(size=size)
            except TypeError:
                font = ImageFont.load_default()
            draw.text((x0, y0), element["text"],
                      fill=element["fill"], font=font)
    media_dir = bundle / "media"
    media_dir.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(dir=str(media_dir),
                                    prefix=".modele-", suffix=".png")
    os.close(fd)
    try:
        image.save(tmp_name, format="PNG")
        digest = _sha256_file(Path(tmp_name))
        relative = _publish_media(bundle, Path(tmp_name), digest,
                                  ".png")
    finally:
        try:
            os.unlink(tmp_name)
        except OSError:
            pass
    return relative, {"sha256": digest, "width": pw, "height": ph}


def _execute_sequence(root: Path, clean: Mapping[str, Any]) -> dict:
    """Assemble la séquence d'images en asset vidéo du bundle (id 48).

    ffmpeg concat démuxeur (ordre approuvé, fps approuvé), encodage
    déterministe threads=1 ; id d'asset dérivé de la signature des
    images+fps : réimport = no-op honnête, jamais un doublon.
    """
    bundle, doc = _bundle(root, clean["project_id"])
    signature = clean["sequence_signature"]
    seq_id = f"asset_seq_{signature[:24]}"
    report = clean["sequence_report"]
    existing = next((a for a in doc.get("assets") or []
                     if isinstance(a, dict) and a.get("id") == seq_id),
                    None)
    if existing is not None:
        return {"project_id": clean["project_id"],
                "asset_id": seq_id, "kind": "video",
                "format": "mp4", "sha256": existing.get("sha256"),
                "revision": doc.get("revision"),
                "already_imported": True, "sequence": report,
                "probe": existing.get("probe"),
                "message_fr": "Séquence déjà assemblée dans le "
                              "projet : aucun doublon créé."}
    ffmpeg = shutil.which("ffmpeg")
    if ffmpeg is None:
        raise AssetImportError(
            "write_not_available",
            "Séquence d'images : ffmpeg indisponible, rien n'est "
            "assemblé.")
    stored_frames = []
    for frame_id in clean["sequence_asset_ids"]:
        try:
            stored_frames.append(_registry(root).resolve_for_engine(
                frame_id, project_id=clean["project_id"]))
        except AssetError:
            raise AssetImportError(
                "asset_not_found",
                f"Image de séquence {frame_id} indisponible à "
                "l'exécution : rien n'est assemblé.") from None
    fps = clean["sequence_fps"]
    with tempfile.TemporaryDirectory(prefix="yc-seq-") as tmp:
        listing = Path(tmp) / "frames.txt"
        lines = []
        for frame in stored_frames:
            lines.append(f"file '{frame}'")
            lines.append(f"duration {1 / fps:.6f}")
        lines.append(f"file '{stored_frames[-1]}'")
        listing.write_text("\n".join(lines) + "\n", encoding="utf-8")
        output = Path(tmp) / "sequence.mp4"
        from yourcut.engines._proc import ProcError, run_bounded
        try:
            proc = run_bounded(
                [ffmpeg, "-hide_banner", "-nostdin", "-v", "error",
                 "-xerror", "-protocol_whitelist", "file,concat",
                 "-f", "concat", "-safe", "0", "-i", str(listing),
                 "-vf", "pad=ceil(iw/2)*2:ceil(ih/2)*2",
                 "-r", str(fps), "-frames:v",
                 str(len(stored_frames)),
                 "-c:v", "libx264", "-preset",
                 "veryfast", "-crf", "18", "-pix_fmt", "yuv420p",
                 "-threads", "1", "-movflags", "+faststart",
                 str(output)],
                timeout_s=300, max_stdout_bytes=64 * 1024,
                max_stderr_bytes=256 * 1024)
        except (OSError, ProcError, ValueError) as exc:
            raise AssetImportError(
                "asset_undecodable",
                f"Séquence non assemblable : {exc}") from None
        if proc.returncode != 0 or not output.is_file():
            raise AssetImportError(
                "asset_undecodable",
                "Séquence non assemblable par ffmpeg : rien n'est "
                "importé.")
        digest = _sha256_file(output)
        size = output.stat().st_size
        measured, _waveform = _measure_media(
            output, "video", probe_source="ffprobe_import")
        _gate_decodable(measured)
        relative = _publish_media(bundle, output, digest, ".mp4")
    out = copy.deepcopy(doc)
    assets = out.get("assets")
    if not isinstance(assets, list):
        assets = []
        out["assets"] = assets
    first = _registry(root).get(
        clean["asset_id"], project_id=clean["project_id"])
    entry = {
        "id": seq_id, "kind": "video",
        "display_name": f"Séquence {first.display_name} "
                        f"({report['frame_count']} images)",
        "imported_at": datetime.now(timezone.utc).isoformat(),
        "sha256": digest, "paths": [relative],
        "probe": {"format": "mp4", "size_bytes": size,
                  "source": "asset_import_sequence",
                  "sequence": report, **measured},
        "rights": {},
    }
    assets.append(entry)
    history = out.get("history")
    if isinstance(history, dict):
        operations = history.get("operations")
        if not isinstance(operations, list):
            operations = []
            history["operations"] = operations
        operations.append({
            "id": f"op_import_seq_{signature[:12]}",
            "revision_after": doc.get("revision"),
            "label": f"Import séquence d'images {seq_id} "
                     f"({report['frame_count']} images à {fps} ips)",
            "created_at": datetime.now(timezone.utc).isoformat()})
    _atomic_write_json(bundle / "yourcut.json", out)
    return {"project_id": clean["project_id"], "asset_id": seq_id,
            "kind": "video", "format": "mp4", "sha256": digest,
            "size_bytes": size, "revision": doc.get("revision"),
            "already_imported": False, "sequence": report,
            "probe": entry["probe"],
            "message_fr": "Séquence assemblée en vidéo du projet : "
                          "visible via asset_list, utilisable par "
                          "clip.add (plan approuvé)."}


def _project_entries(root: str | Path, project_id: str) -> list[dict]:
    _bundle_dir, doc = _bundle(Path(root), project_id)
    return [a for a in doc.get("assets") or [] if isinstance(a, dict)]


def project_credits(root: str | Path, project_id: str) -> dict[str, Any]:
    """Bloc crédits de description généré depuis les preuves (§2)."""
    entries = _project_entries(root, project_id)
    block = credits_block(entries)
    return {"project_id": project_id, "credits_block": block,
            "assets_with_proof": sum(
                1 for a in entries
                if (a.get("rights") or {}).get("source_url"))}


def project_proof(root: str | Path, project_id: str,
                  *, asset_id: Optional[str] = None) -> dict[str, Any]:
    """Dossier de preuve Content ID du projet (JSON + markdown)."""
    entries = _project_entries(root, project_id)
    if asset_id is not None:
        entries = [a for a in entries if a.get("id") == asset_id]
        if not entries:
            raise AssetImportError(
                "asset_not_found",
                f"Asset {asset_id} absent du projet : aucune preuve "
                "à exporter.")
    proof = proof_export(project_id, entries)
    return {**proof, "markdown": proof_markdown(proof)}
