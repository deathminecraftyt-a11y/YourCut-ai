"""P0 captions burn-in + voix : logique pure du runner bout en bout IA.

Aucune I/O, aucun chemin, aucun shell, aucun secret : l'IA fournit des
ids d'assets, l'hôte résout les fichiers et exécute les moteurs
(``yourcut/captions``, ``yourcut/engines/voice``, ``engines/ffmpeg``),
que ce module ne touche ni n'importe. Ici vivent uniquement :

- le contrat de job (validation stricte, champs inconnus refusés) ;
- la porte de consentement clonage (portée/forme, fail-closed ; la
  vérification cryptographique de signature reste à
  ``engines/voice/consent.py``, seule autorité) ;
- la géométrie zone sûre Shorts (skill captions : encre <= 68 % au pic
  du pop 1,06, centre des capitales à 71,5 %, haut >= 8 %, bas <= 75 %) ;
- la QA LUFS (voix -16 LUFS, mix final -14 LUFS, true peak <= -1 dBTP,
  alignés sur ``engines/ffmpeg`` ducking/dialogue) ;
- le plan d'exécution ordonné pour l'IA (étapes, gates, approbations) ;
- la génération ASS pure pour le burn-in (texte échappé, jamais de
  commande shell : argv à placeholders d'ids résolus par l'hôte) ;
- la machine à états du job et le verdict de publication.

Contrat documenté dans ``docs/catalogue/p0-captions-voix.md``.
"""
from __future__ import annotations

import math
import re
from datetime import datetime

SCHEMA_JOB = "yourcut.p0-captions-voix/1"
CONSENT_SCHEMA = "yourcut.voice-consent/2"
LEGACY_CONSENT_SCHEMA = "yourcut.voice-consent/1"

_ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_-]{0,127}$")
_SHA256 = re.compile(r"^[0-9a-f]{64}$")
_LANGUAGE = re.compile(r"^[a-z]{2}(?:-[A-Z]{2})?$")

MODES = ("voice_then_captions_burn_in", "captions_burn_in", "voice_only")
VOICE_ENGINES = ("kokoro", "pocket", "none")
PURPOSES = ("narration", "dialogue", "podcast", "accessibility")
KOKORO_VOICES = ("ff_siwis", "af_heart", "am_michael", "am_adam")
MAX_TEXT_CHARS = 10_000

# Style captions (skill captions / captions_job.py).
ANCHOR_Y_PCT = 71.5
FONT_SIZE_PCT = 3.2
MAX_INK_WIDTH_PCT = 68.0
POP_PEAK = 1.06
MIN_SHRINK = 0.75          # ne jamais réduire la police de plus de 25 %
OUTLINE_PX = 12            # contour 3 px/côté + ombre, à l'échelle 1080
SAFE_TOP_PCT = 8.0         # zone sûre Shorts : haut 8 %
SAFE_BOTTOM_PCT = 75.0     # bas 25 % réservé (UI Shorts)
SAFE_RIGHT_PCT = 84.0      # droite 16 % réservée (boutons Shorts)

# QA loudness (engines/ffmpeg : ducking -14 final, dialogue -16 voix).
VOICE_TARGET_LUFS = -16.0
FINAL_TARGET_LUFS = -14.0
LUFS_TOLERANCE = 1.0
TRUE_PEAK_MAX_DBTP = -1.0

_JOB_FIELDS = {
    "schema", "job_id", "mode", "language", "purpose", "commercial_use",
    "text", "script_asset_id", "video_asset_id", "audio_asset_id",
    "voice", "frame", "style", "ai_disclosure",
}
_VOICE_FIELDS = {"engine", "voice_id", "voice_profile_id",
                 "reference_asset_id", "reference_audio_sha256", "consent"}
_FRAME_FIELDS = {"width", "height", "fps"}
_STYLE_FIELDS = {"anchor_y_pct", "font_size_pct", "max_ink_width_pct",
                 "pop_peak", "uppercase"}


class JobError(ValueError):
    """Refus bloquant du job. ``code`` stable pour UI/MCP, sans écho
    de la valeur fautive (jamais de donnée personnelle ni de chemin)."""

    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code


def _fail(code: str, message: str):
    raise JobError(code, message)


def _check_id(value, field: str) -> str:
    if not isinstance(value, str) or not _ID.match(value):
        _fail("invalid_id", f"{field} must be an asset/job id, not a path")
    return value


def _check_unknown(obj: dict, allowed: set, where: str) -> None:
    if not isinstance(obj, dict):
        _fail("invalid_job", f"{where} must be an object")
    extra = set(obj) - allowed
    if extra:
        _fail("unknown_field", f"unknown field in {where}")


def _num(value, field: str, lo: float, hi: float) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)) \
            or not math.isfinite(value) or not lo <= value <= hi:
        _fail("invalid_number", f"{field} out of range [{lo}, {hi}]")
    return float(value)


# ---------------------------------------------------------------- job

def validate_job(job: dict) -> dict:
    """Valide et normalise un job P0. Retourne une copie normalisée
    (défauts de style posés) ; lève JobError sinon. Fail-closed :
    tout champ inconnu, id-avec-chemin ou incohérence mode/voix
    bloque avant qu'un moteur soit atteint."""
    _check_unknown(job, _JOB_FIELDS, "job")
    if job.get("schema") != SCHEMA_JOB:
        _fail("invalid_schema", f"schema must be {SCHEMA_JOB}")
    mode = job.get("mode")
    if mode not in MODES:
        _fail("invalid_mode", "unknown mode")
    language = job.get("language")
    if not isinstance(language, str) or not _LANGUAGE.match(language):
        _fail("invalid_language", "language must look like fr or fr-BE")
    purpose = job.get("purpose", "narration")
    if purpose not in PURPOSES:
        _fail("invalid_purpose", "unknown purpose")
    commercial = job.get("commercial_use", False)
    if not isinstance(commercial, bool):
        _fail("invalid_job", "commercial_use must be boolean")

    text = job.get("text")
    script_asset_id = job.get("script_asset_id")
    if text is not None and script_asset_id is not None:
        _fail("ambiguous_text", "give text or script_asset_id, not both")
    if text is not None:
        if not isinstance(text, str) or not text.strip() \
                or len(text) > MAX_TEXT_CHARS \
                or any(ord(c) < 0x20 and c not in "\n\t" for c in text):
            _fail("invalid_text", "text empty, too long or control chars")
    if script_asset_id is not None:
        _check_id(script_asset_id, "script_asset_id")

    voice = job.get("voice") or {"engine": "none"}
    _check_unknown(voice, _VOICE_FIELDS, "voice")
    engine = voice.get("engine")
    if engine not in VOICE_ENGINES:
        _fail("invalid_voice_engine", "unknown voice engine")
    needs_voice = mode in ("voice_then_captions_burn_in", "voice_only")
    if needs_voice and engine == "none":
        _fail("voice_required", "this mode requires a voice engine")
    if mode == "captions_burn_in" and engine != "none":
        _fail("voice_forbidden",
              "captions_burn_in burns captions on existing audio")
    if needs_voice and text is None and script_asset_id is None:
        _fail("text_required", "voice synthesis needs text or script")

    if engine == "kokoro":
        # Voix prédéfinies seulement : clonage structurellement exclu.
        if voice.get("voice_id") not in KOKORO_VOICES:
            _fail("unknown_voice", "kokoro voice_id outside closed catalog")
        for forbidden in ("voice_profile_id", "reference_asset_id",
                          "reference_audio_sha256", "consent"):
            if voice.get(forbidden) is not None:
                _fail("cloning_forbidden",
                      f"kokoro job must not carry {forbidden}")
    elif engine == "pocket":
        if voice.get("voice_id") is not None:
            _fail("invalid_voice", "pocket has no predefined voice_id")
        _check_id(voice.get("voice_profile_id"), "voice_profile_id")
        _check_id(voice.get("reference_asset_id"), "reference_asset_id")
        if not isinstance(voice.get("reference_audio_sha256"), str) \
                or not _SHA256.match(voice["reference_audio_sha256"]):
            _fail("invalid_reference_hash",
                  "reference_audio_sha256 must be lowercase sha256 hex")
        if voice.get("consent") is None:
            _fail("consent_required",
                  "pocket cloning requires a consent document")
    else:  # none
        if any(voice.get(k) is not None for k in _VOICE_FIELDS - {"engine"}):
            _fail("voice_forbidden", "engine none carries no voice fields")

    video_asset_id = job.get("video_asset_id")
    audio_asset_id = job.get("audio_asset_id")
    if mode in ("voice_then_captions_burn_in", "captions_burn_in"):
        _check_id(video_asset_id, "video_asset_id")
    elif video_asset_id is not None:
        _fail("video_forbidden", "voice_only produces audio, no video")
    if mode == "captions_burn_in":
        _check_id(audio_asset_id, "audio_asset_id")
    elif audio_asset_id is not None:
        _fail("audio_forbidden",
              "audio comes from synthesis in this mode")

    frame = job.get("frame") or {"width": 1080, "height": 1920, "fps": 30}
    _check_unknown(frame, _FRAME_FIELDS, "frame")
    width, height, fps = frame.get("width"), frame.get("height"), frame.get("fps")
    for name, value, lo, hi in (("width", width, 144, 7680),
                                ("height", height, 144, 7680),
                                ("fps", fps, 12, 120)):
        if isinstance(value, bool) or not isinstance(value, int) \
                or not lo <= value <= hi:
            _fail("invalid_frame", f"frame.{name} out of range")
    if mode != "voice_only" and height <= width:
        _fail("invalid_frame", "burn-in target must be vertical (Shorts)")

    style_in = job.get("style") or {}
    _check_unknown(style_in, _STYLE_FIELDS, "style")
    style = {
        "anchor_y_pct": _num(style_in.get("anchor_y_pct", ANCHOR_Y_PCT),
                             "anchor_y_pct", SAFE_TOP_PCT, SAFE_BOTTOM_PCT),
        "font_size_pct": _num(style_in.get("font_size_pct", FONT_SIZE_PCT),
                              "font_size_pct", 1.0, 8.0),
        "max_ink_width_pct": _num(
            style_in.get("max_ink_width_pct", MAX_INK_WIDTH_PCT),
            "max_ink_width_pct", 10.0, MAX_INK_WIDTH_PCT),
        "pop_peak": _num(style_in.get("pop_peak", POP_PEAK),
                         "pop_peak", 1.0, 1.25),
        "uppercase": style_in.get("uppercase", True),
    }
    if not isinstance(style["uppercase"], bool):
        _fail("invalid_style", "uppercase must be boolean")

    disclosure = job.get("ai_disclosure", False)
    if engine != "none" and disclosure is not True:
        _fail("disclosure_required",
              "synthetic voice requires ai_disclosure=true")
    if not isinstance(disclosure, bool):
        _fail("invalid_job", "ai_disclosure must be boolean")

    return {
        "schema": SCHEMA_JOB,
        "job_id": _check_id(job.get("job_id"), "job_id"),
        "mode": mode,
        "language": language,
        "purpose": purpose,
        "commercial_use": commercial,
        "text": text,
        "script_asset_id": script_asset_id,
        "video_asset_id": video_asset_id,
        "audio_asset_id": audio_asset_id,
        "voice": dict(voice),
        "frame": {"width": width, "height": height, "fps": fps},
        "style": style,
        "ai_disclosure": disclosure,
    }


# ----------------------------------------------------------- consent

_ATTESTATIONS = ("is_voice_owner_or_authorized",
                 "understands_synthetic_cloning",
                 "acknowledges_ai_disclosure")


def _parse_dt(value, field: str) -> datetime:
    if not isinstance(value, str):
        _fail("consent_invalid", f"consent {field} must be ISO-8601")
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        _fail("consent_invalid", f"consent {field} must be ISO-8601")
    if parsed.tzinfo is None:
        _fail("consent_invalid", f"consent {field} needs a timezone")
    return parsed


def consent_gate(job: dict, now: datetime) -> dict:
    """Porte de consentement avant tout clonage Pocket.

    Vérifie forme et portée (profil, enregistrement exact par sha256,
    finalité, langue, usage commercial, fenêtre de validité,
    attestations, présence d'un bloc signature). Ne vérifie PAS la
    signature cryptographique : ``engines/voice/consent.py`` reste
    l'autorité et doit valider avant que le runner soit atteint.
    Kokoro/none : aucun consentement requis ni accepté.
    Retourne une provenance sans donnée personnelle."""
    engine = job["voice"]["engine"]
    if engine != "pocket":
        return {"required": False, "engine": engine, "authorized": True}
    doc = job["voice"].get("consent")
    if not isinstance(doc, dict):
        _fail("consent_required", "pocket cloning requires consent")
    if doc.get("schema") == LEGACY_CONSENT_SCHEMA:
        _fail("consent_unauthenticated",
              "legacy v1 consent never authorizes cloning; re-sign as v2")
    if doc.get("schema") != CONSENT_SCHEMA:
        _fail("consent_invalid", f"consent schema must be {CONSENT_SCHEMA}")
    if doc.get("status") != "granted" or doc.get("revoked_at") is not None:
        _fail("consent_revoked", "consent is not granted / is revoked")
    if doc.get("voice_profile_id") != job["voice"]["voice_profile_id"]:
        _fail("consent_scope", "consent profile does not match job")
    if doc.get("reference_audio_sha256") \
            != job["voice"]["reference_audio_sha256"]:
        _fail("consent_scope",
              "consent is bound to a different reference recording")
    purposes = doc.get("purposes")
    if not isinstance(purposes, list) or job["purpose"] not in purposes:
        _fail("consent_scope", "purpose outside consent scope")
    languages = doc.get("languages")
    if not isinstance(languages, list):
        _fail("consent_scope", "language outside consent scope")
    if job["language"] not in languages \
            and job["language"].split("-")[0] not in languages:
        _fail("consent_scope", "language outside consent scope")
    if job["commercial_use"] and doc.get("commercial_use") is not True:
        _fail("consent_scope", "commercial use not consented")
    attestations = doc.get("attestations") or {}
    if any(attestations.get(k) is not True for k in _ATTESTATIONS):
        _fail("consent_invalid", "all attestations must be true")
    signature = doc.get("signature") or {}
    if signature.get("algorithm") not in ("ed25519", "hmac-sha256") \
            or not signature.get("signer_id") \
            or not signature.get("key_id") \
            or not signature.get("signature"):
        _fail("consent_unauthenticated", "signed consent block required")
    granted = _parse_dt(doc.get("granted_at"), "granted_at")
    expires = _parse_dt(doc.get("expires_at"), "expires_at")
    if now.tzinfo is None:
        _fail("consent_invalid", "now needs a timezone")
    if granted > now:
        _fail("consent_not_yet_valid", "consent granted in the future")
    if expires <= now:
        _fail("consent_expired", "consent expired")
    if expires <= granted:
        _fail("consent_invalid", "consent expiry before grant")
    return {
        "required": True,
        "engine": engine,
        "authorized": True,
        "consent_id": doc.get("consent_id"),
        "signer_id": signature["signer_id"],
        "key_id": signature["key_id"],
        "algorithm": signature["algorithm"],
        "expires_at": doc["expires_at"],
        "signature_verified_by": "yourcut.engines.voice.consent",
    }


# --------------------------------------------------------- zone sûre

def caption_layout(*, frame_width: int, frame_height: int,
                   ink_width_px: float, cap_height_px: float,
                   style: dict | None = None) -> dict:
    """Géométrie d'une caption centrée : portée de l'encre au pic du
    pop, haut/bas en % de hauteur, facteur de réduction éventuel
    (borné à -25 %, sinon la caption doit être re-découpée) et
    verdict zone sûre Shorts. Mêmes constantes que captions_job."""
    style = style or {}
    anchor = style.get("anchor_y_pct", ANCHOR_Y_PCT)
    max_pct = style.get("max_ink_width_pct", MAX_INK_WIDTH_PCT)
    pop = style.get("pop_peak", POP_PEAK)
    if frame_width <= 0 or frame_height <= 0 or ink_width_px < 0 \
            or cap_height_px <= 0:
        _fail("invalid_geometry", "frame/ink dimensions must be positive")
    outline = OUTLINE_PX * frame_width / 1080.0
    reach = (ink_width_px + outline) * pop / frame_width * 100.0
    shrink = 1.0
    if reach > max_pct:
        shrink = (frame_width * (max_pct - 0.1) / 100.0 / pop) \
            / (ink_width_px + outline)
    effective_reach = reach * min(shrink, 1.0)
    half_cap_pct = (cap_height_px * min(shrink, 1.0) * pop / 2.0) \
        / frame_height * 100.0
    top_pct = anchor - half_cap_pct
    bottom_pct = anchor + half_cap_pct
    # Caption centrée : le bord droit ne doit pas entrer dans les 16 %
    # réservés aux boutons Shorts.
    right_pct = 50.0 + effective_reach / 2.0
    blockers = []
    if shrink < MIN_SHRINK:
        blockers.append("caption_too_wide_resplit")
    if top_pct < SAFE_TOP_PCT:
        blockers.append("above_safe_zone")
    if bottom_pct > SAFE_BOTTOM_PCT:
        blockers.append("below_safe_zone")
    if right_pct > SAFE_RIGHT_PCT:
        blockers.append("into_shorts_buttons")
    return {
        "ink_width_pct": round(effective_reach, 2),
        "shrink": round(min(shrink, 1.0), 4),
        "top_pct": round(top_pct, 2),
        "bottom_pct": round(bottom_pct, 2),
        "right_pct": round(right_pct, 2),
        "safe_zone": not blockers,
        "blockers": blockers,
    }


def captions_qa(captions: list[dict]) -> dict:
    """QA piste captions : zéro warning zone sûre, zéro chevauchement,
    timings croissants et positifs exigés (miroir captions_job)."""
    blockers, overlaps = [], 0
    prev_end = None
    for cap in captions:
        if cap.get("safe_zone") is not True:
            blockers.append("caption_outside_safe_zone")
        start, end = cap.get("start_s"), cap.get("end_s")
        if not isinstance(start, (int, float)) \
                or not isinstance(end, (int, float)) or end <= start \
                or start < 0:
            blockers.append("caption_bad_timing")
            continue
        if prev_end is not None and start < prev_end:
            overlaps += 1
        prev_end = max(prev_end or 0.0, end)
    if overlaps:
        blockers.append("caption_overlap")
    if not captions:
        blockers.append("captions_empty")
    return {"count": len(captions), "overlaps": overlaps,
            "blockers": sorted(set(blockers)),
            "passed": not blockers}


# ------------------------------------------------------------ QA LUFS

def lufs_qa(*, integrated_lufs, true_peak_dbtp,
            stage: str = "final") -> dict:
    """Verdict loudness fail-closed : mesure absente = échec, jamais
    un passage silencieux. Cibles : voix -16, final -14 LUFS
    (±1), true peak <= -1 dBTP. ``gain_needed_db`` est le gain
    linéaire qui atteindrait la cible ; s'il ferait dépasser le
    true peak, un limiteur est requis (loudnorm 2 passes côté hôte)."""
    if stage not in ("voice", "final"):
        _fail("invalid_stage", "stage must be voice or final")
    target = VOICE_TARGET_LUFS if stage == "voice" else FINAL_TARGET_LUFS
    for value in (integrated_lufs, true_peak_dbtp):
        if value is not None and (isinstance(value, bool)
                                  or not isinstance(value, (int, float))
                                  or not math.isfinite(value)):
            _fail("invalid_measurement", "LUFS/TP must be finite numbers")
    if integrated_lufs is None or true_peak_dbtp is None:
        return {"stage": stage, "target_lufs": target, "passed": False,
                "blockers": ["loudness_unmeasurable"],
                "gain_needed_db": None, "limiter_required": False}
    blockers = []
    if abs(integrated_lufs - target) > LUFS_TOLERANCE:
        blockers.append("lufs_off_target")
    if true_peak_dbtp > TRUE_PEAK_MAX_DBTP:
        blockers.append("true_peak_over")
    gain = round(target - integrated_lufs, 2)
    return {
        "stage": stage,
        "target_lufs": target,
        "integrated_lufs": integrated_lufs,
        "true_peak_dbtp": true_peak_dbtp,
        "passed": not blockers,
        "blockers": blockers,
        "gain_needed_db": gain,
        "limiter_required": true_peak_dbtp + gain > TRUE_PEAK_MAX_DBTP,
    }


# ------------------------------------------------------- plan runner

def runner_plan(job: dict) -> list[dict]:
    """Plan d'exécution ordonné pour l'IA. Chaque étape nomme l'outil
    hôte, ses gates et si une approbation humaine est requise. Aucun
    chemin ni shell : l'hôte résout les ids d'assets. Toute étape en
    échec arrête le job (``on_failure: stop``), aucun partiel publié."""
    mode, engine = job["mode"], job["voice"]["engine"]
    steps: list[dict] = []

    def step(step_id, tool, gates=(), approval=False, produces=None):
        steps.append({"step": step_id, "tool": tool,
                      "gates": list(gates),
                      "requires_approval": approval,
                      "produces": produces, "on_failure": "stop"})

    step("validate_job", "yourcut.p0.validate_job",
         gates=["schema", "ids_only_no_paths"])
    if engine == "pocket":
        step("consent_gate", "yourcut.voice.consent_authorize",
             gates=["consent_v2_signed", "scope", "not_expired",
                    "signature_verified_by_engine"],
             approval=True)
    if engine != "none":
        step("synthesize_voice", f"yourcut.voice.{engine}_synthesize",
             gates=["ai_disclosure"] if engine == "kokoro"
             else ["consent_gate_passed", "ai_disclosure"],
             produces="voice_audio_asset")
        step("voice_lufs_qa", "yourcut.qa.lufs",
             gates=["voice_-16_lufs_pm1", "true_peak_<=-1_dbtp"])
    if mode == "voice_only":
        step("deliver_audio", "yourcut.assets.register",
             gates=["voice_lufs_qa_passed"], produces="audio_asset")
        return steps
    step("transcribe_align", "yourcut.captions.transcribe",
         gates=["script_alignment>=0.55"], produces="words_asset")
    step("chunk_captions", "yourcut.captions.chunk",
         gates=["2-3_words", "never_glue_word_ending",
                "frame_quantized_no_overlap"],
         produces="captions_asset")
    step("safe_zone_qa", "yourcut.qa.captions_safe_zone",
         gates=["zero_safe_zone_warnings", "zero_overlaps",
                "ink<=68pct_at_pop_peak"])
    step("render_ass", "yourcut.captions.render_ass",
         gates=["text_escaped"], produces="ass_asset")
    step("burn_in", "yourcut.ffmpeg.burn_in_captions",
         gates=["safe_zone_qa_passed"], produces="video_asset")
    step("mix_loudnorm", "yourcut.ffmpeg.ducking_loudnorm",
         gates=["loudnorm_2_pass_measured"], produces="video_asset")
    step("final_qa", "yourcut.qa.final",
         gates=["final_-14_lufs_pm1", "true_peak_<=-1_dbtp",
                "captions_burned_visible", "ai_disclosure_present"])
    step("deliver_video", "yourcut.assets.register",
         gates=["final_qa_passed"], approval=True,
         produces="video_asset")
    return steps


def burn_in_argv(job: dict) -> list[str]:
    """argv FFmpeg du burn-in, en placeholders d'ids ``{asset:<id>}``
    résolus par l'hôte dans son registre confiné. Jamais une chaîne
    shell, jamais un chemin fourni par l'IA. Le filtre subtitles
    reçoit le fichier ASS produit par :func:`ass_document`."""
    if job["mode"] == "voice_only":
        _fail("invalid_mode", "voice_only has no burn-in")
    frame = job["frame"]
    return [
        "ffmpeg", "-nostdin", "-hide_banner",
        "-i", "{asset:" + job["video_asset_id"] + "}",
        # {ass} sans ':' : dans un filtergraph, ':' sépare les options ;
        # l'hôte substitue le chemin confiné échappé pour le filtre.
        "-vf", "subtitles={ass}:original_size="
               f"{frame['width']}x{frame['height']}",
        "-c:v", "libx264", "-pix_fmt", "yuv420p",
        "-r", str(frame["fps"]),
        "-c:a", "copy",
        "{output:video}",
    ]


# ------------------------------------------------------------- ASS

def _ass_time(seconds: float) -> str:
    if seconds < 0 or not math.isfinite(seconds):
        _fail("invalid_timing", "caption time must be >= 0")
    cs = int(round(seconds * 100))
    h, cs = divmod(cs, 360_000)
    m, cs = divmod(cs, 6_000)
    s, cs = divmod(cs, 100)
    return f"{h}:{m:02d}:{s:02d}.{cs:02d}"


def _ass_escape(text: str) -> str:
    # Neutralise les balises override ASS et les sauts de ligne :
    # le texte d'une caption ne doit jamais devenir du code de style.
    return text.replace("\\", "\\\\").replace("{", "\\{") \
        .replace("}", "\\}").replace("\r", " ").replace("\n", "\\N")


def ass_document(job: dict, captions: list[dict]) -> str:
    """Document ASS pur pour le burn-in : PlayRes = frame du job,
    police = font_size_pct de la hauteur, alignement centré bas avec
    marge basse déduite de l'ancre 71,5 % (centre des capitales),
    marges latérales dans la zone sûre. Lève si une caption est hors
    zone sûre ou mal timée : on ne grave jamais une piste refusée."""
    qa = captions_qa(captions)
    if not qa["passed"]:
        _fail("captions_qa_failed",
              "refusing to render ASS: " + ",".join(qa["blockers"]))
    frame, style = job["frame"], job["style"]
    width, height = frame["width"], frame["height"]
    font_px = max(1, round(height * style["font_size_pct"] / 100.0))
    # Marge basse ASS = distance du bas du texte au bas de l'image.
    # Ancre = centre des capitales ; demi-hauteur de capitale ~0,35 em.
    anchor_px = height * style["anchor_y_pct"] / 100.0
    margin_v = max(0, round(height - anchor_px - font_px * 0.35))
    margin_side = round(width * (100.0 - style["max_ink_width_pct"])
                        / 200.0)
    lines = [
        "[Script Info]",
        "ScriptType: v4.00+",
        f"PlayResX: {width}",
        f"PlayResY: {height}",
        "WrapStyle: 2",
        "ScaledBorderAndShadow: yes",
        "",
        "[V4+ Styles]",
        "Format: Name, Fontname, Fontsize, PrimaryColour, "
        "SecondaryColour, OutlineColour, BackColour, Bold, Italic, "
        "Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, "
        "BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, "
        "MarginV, Encoding",
        f"Style: YourCut,Inter,{font_px},&H00FFFFFF,&H00FFFFFF,"
        f"&H00000000,&H64000000,-1,0,0,0,100,100,0,0,1,3,1,2,"
        f"{margin_side},{margin_side},{margin_v},1",
        "",
        "[Events]",
        "Format: Layer, Start, End, Style, Name, MarginL, MarginR, "
        "MarginV, Effect, Text",
    ]
    for cap in captions:
        text = str(cap.get("text", "")).strip()
        if not text:
            _fail("captions_qa_failed", "empty caption text")
        if style["uppercase"]:
            text = text.upper()
        lines.append(
            f"Dialogue: 0,{_ass_time(cap['start_s'])},"
            f"{_ass_time(cap['end_s'])},YourCut,,0,0,0,,"
            f"{_ass_escape(text)}")
    return "\n".join(lines) + "\n"


# ------------------------------------------------- états et verdict

TRANSITIONS = {
    "queued": {"validating", "failed"},
    "validating": {"synthesizing", "transcribing", "blocked", "failed"},
    "synthesizing": {"transcribing", "delivering", "failed"},
    "transcribing": {"captioning", "failed"},
    "captioning": {"burning", "failed"},
    "burning": {"mixing", "failed"},
    "mixing": {"qa", "failed"},
    "qa": {"delivering", "failed"},
    "delivering": {"done", "failed"},
    "blocked": set(),   # consentement refusé : terminal, zéro audio
    "done": set(),
    "failed": set(),
}


def transition(state: str, next_state: str) -> str:
    if state not in TRANSITIONS or next_state not in TRANSITIONS[state]:
        _fail("invalid_transition", f"{state} -> {next_state} not allowed")
    return next_state


def publication_verdict(*, job: dict, consent: dict,
                        captions: list[dict] | None,
                        voice_lufs: dict | None,
                        final_lufs: dict | None) -> dict:
    """Verdict bout en bout : publiable seulement si consentement,
    zone sûre, LUFS voix/final et divulgation IA passent tous.
    Chaque blocage porte un code stable ; rien n'est implicite."""
    blockers: list[str] = []
    if consent.get("required") and not consent.get("authorized"):
        blockers.append("consent_not_authorized")
    if job["voice"]["engine"] != "none" and not job["ai_disclosure"]:
        blockers.append("ai_disclosure_missing")
    if job["mode"] != "voice_only":
        qa = captions_qa(captions or [])
        blockers += qa["blockers"]
        if final_lufs is None or not final_lufs.get("passed"):
            blockers += (final_lufs or {}).get(
                "blockers", ["final_lufs_missing"])
    if job["voice"]["engine"] != "none":
        if voice_lufs is None or not voice_lufs.get("passed"):
            blockers += (voice_lufs or {}).get(
                "blockers", ["voice_lufs_missing"])
    blockers = sorted(set(blockers))
    return {"ready_to_publish": not blockers, "blockers": blockers,
            "mode": job["mode"], "job_id": job["job_id"]}
