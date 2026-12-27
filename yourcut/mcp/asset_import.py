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
``police`` n'a aucun sniff dans le registre : refus
typé avant approbation, jamais un faux import.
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

from yourcut.core.assets import AssetError, AssetRegistry, ImportApproval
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
    "project_proof",
]

#: Kinds du document bundle acceptés par la spec asset_import.
BUNDLE_KINDS = ("video", "audio", "image", "texte", "lut", "police")
_BUNDLE_TO_REGISTRY = {
    "video": "video", "audio": "audio", "image": "image",
    "lut": "lut", "texte": "captions",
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
    return probe, waveform


#: Motifs de probe bloquants au gate (agent-19 §4.2). Non bloquants
#: signalés : ffprobe_absent, ffprobe_timeout, decode unavailable/timeout.
_BLOCKING_PROBE_ERRORS = frozenset({
    "ffprobe_echec", "aucun_flux", "decodage_invalide",
    "decodage_tronque", "flux_requis_absent"})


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
        if kind == "police":
            raise AssetImportError(
                "write_not_available",
                "Import de police non branché : aucun sniff de police "
                "dans le registre d'assets du noyau.")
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


def validate_import(root: str | Path,
                    params: Mapping[str, Any]) -> dict[str, Any]:
    """Validation métier complète avant toute demande d'approbation.

    Retourne les paramètres exacts figés dans la demande signée.
    Lève :class:`AssetImportError` typée ; rien n'est modifié.
    """
    root = Path(root)
    project_id = params["project_id"]
    asset_id = params["asset_id"]
    kind = params["kind"]
    match = _SHA_RE.match(str(params.get("sha256") or ""))
    if match is None:
        raise AssetImportError(
            "invalid_argument", "sha256 : 64 hexadécimaux requis.")
    sha256 = match.group(1)
    if kind == "police":
        raise AssetImportError(
            "write_not_available",
            "yourcut.asset_import kind=police : aucun sniff de "
            "police dans le registre d'assets ; rien n'est importé, "
            "aucune approbation n'est demandée.")
    if kind == "lottie":
        raise AssetImportError(
            "invalid_argument",
            "yourcut.asset_import ne prend pas kind=lottie (pas un "
            "média timeline) : utiliser yourcut.lottie_import.")
    registry_kind = _BUNDLE_TO_REGISTRY.get(kind)
    if registry_kind is None:
        raise AssetImportError(
            "invalid_argument", f"kind inconnu : {kind!r}.")
    audio_only = params.get("audio_only", False)
    if not isinstance(audio_only, bool) or (audio_only
                                              and kind != "audio"):
        raise AssetImportError(
            "invalid_argument",
            "audio_only : booléen requis, kind=audio obligatoire "
            "(son seul, image interdite).")
    _bundle_dir, doc = _bundle(root, project_id)
    if doc.get("revision") != params["expected_revision"]:
        raise AssetImportError(
            "revision_conflict",
            f"Révision du projet {doc.get('revision')!r} différente "
            f"de expected_revision {params['expected_revision']} : "
            "relire le projet et refaire la demande.")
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
        # Forgé, d'un autre projet, jamais déposé : même refus
        # générique (pas d'énumération), aucune demande déposée.
        raise AssetImportError(
            "asset_not_found",
            f"Asset {asset_id} non déposé pour ce projet : "
            "l'utilisateur dépose d'abord le fichier via la CLI "
            "locale (yourcut import deposit). Rien n'est importé, "
            "aucune approbation n'est demandée.") from None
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
    if kind in ("video", "audio", "image"):
        # Gate décodage avant toute demande d'approbation (L14) :
        # probe persisté mesuré+vérifié réutilisé ; legacy sans probe
        # ou probe non concluant (déposé sans ffprobe) re-mesuré en
        # lecture seule sur le fichier confiné — rien n'est modifié.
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
    # Pas de flag d'état ici : ces paramètres sont figés dans
    # l'empreinte d'approbation/idempotence, un rejeu après import
    # doit produire exactement les mêmes.
    clean = {
        "project_id": project_id,
        "asset_id": asset_id,
        "kind": kind,
        "sha256": sha256,
        "expected_revision": params["expected_revision"],
    }
    if audio_only:
        # Seulement si vrai : l'empreinte des imports legacy ne bouge pas.
        clean["audio_only"] = True
    return clean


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


def execute_import(root: str | Path,
                   clean: Mapping[str, Any]) -> dict[str, Any]:
    """Exécuteur post-approbation signée : enregistre l'asset déposé.

    Revalide tout (l'état a pu changer entre demande et approbation),
    copie le média dans le bundle et ajoute l'entrée ``assets[]`` à
    révision égale (voir docstring du module). Aucun chemin renvoyé.
    """
    root = Path(root)
    clean = validate_import(root, clean)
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
    if clean["kind"] in ("video", "audio", "image"):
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
                if measured and not (entry.get("probe") or {}).get(
                        "probe_status"):
                    entry.setdefault("probe", {}).update(measured)
                    changed = True
                if peaks and not entry.get("waveform"):
                    entry["waveform"] = {
                        "peaks": peaks,
                        "source": waveform_source}
                    changed = True
        if changed:
            _atomic_write_json(bundle / "yourcut.json", out)
        result["message_fr"] = (
            "Asset déjà enregistré dans le projet (même id, même "
            "hash) : aucun doublon créé.")
        return result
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
        "sha256": clean["sha256"],
        "paths": [relative],
        "probe": {"format": asset.format, "size_bytes": asset.size,
                  "source": "asset_import", **measured},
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
    return result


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
