"""Agent 131 — logique pure livraison pro (ids 1145-1152), non branchée.

DCP/IMF/broadcast/HDR/SDR/international/normes/niveaux vidéo.
Fail-closed, aucun chemin libre, aucun secret (KDM/certificat refusés en
paramètre : ils vivent au coffre, jamais dans un plan IA), aucun shell.
Les profils décrivent une *intention validée*, pas un export prouvé :
DCP/IMF exigent un moteur séparé (JPEG 2000 XYZ, CPL/PKL) absent du dépôt.
"""
from __future__ import annotations
import math, re
from dataclasses import dataclass, field

_ID = re.compile(r"^(project|asset|timeline)_[A-Za-z0-9_-]{1,64}$")
_LOCALE = re.compile(r"^[a-z]{2,3}(-[A-Z]{2})?$")
FORBIDDEN_KEYS = {"path", "output_path", "command", "shell", "kdm", "certificate",
                  "private_key", "password", "token", "secret"}

def _check_clean(params: dict) -> None:
    bad = FORBIDDEN_KEYS & set(params)
    if bad:
        raise ValueError(f"paramètres interdits (chemin libre/secret): {sorted(bad)}")

def _check_id(value: str, kind: str) -> str:
    if not isinstance(value, str) or not _ID.match(value) or not value.startswith(kind + "_"):
        raise ValueError(f"{kind}_id invalide: {value!r}")
    return value

# --- Normes de diffusion (1151) -------------------------------------------
# Cibles loudness publiques connues ; tolérances en LU/LKFS.
STANDARDS = {
    "ebu_r128":      {"loudness": -23.0, "tolerance": 0.5, "true_peak_max": -1.0, "unit": "LUFS"},
    "atsc_a85":      {"loudness": -24.0, "tolerance": 2.0, "true_peak_max": -2.0, "unit": "LKFS"},
    "arib_tr_b32":   {"loudness": -24.0, "tolerance": 1.0, "true_peak_max": -1.0, "unit": "LUFS"},
    "streaming_-14": {"loudness": -14.0, "tolerance": 1.0, "true_peak_max": -1.0, "unit": "LUFS"},
}

def check_standard(standard_id: str, *, loudness: float, true_peak_dbtp: float) -> dict:
    """1151: verdict norme, jamais d'arrondi complaisant (fail-closed NaN)."""
    if standard_id not in STANDARDS:
        raise ValueError(f"norme inconnue: {standard_id!r} (catalogue fermé {sorted(STANDARDS)})")
    if not (math.isfinite(loudness) and math.isfinite(true_peak_dbtp)):
        raise ValueError("mesures non finies refusées")
    s = STANDARDS[standard_id]
    violations = []
    if abs(loudness - s["loudness"]) > s["tolerance"]:
        violations.append(f"loudness {loudness} {s['unit']} hors {s['loudness']}±{s['tolerance']}")
    if true_peak_dbtp > s["true_peak_max"]:
        violations.append(f"true peak {true_peak_dbtp} dBTP > {s['true_peak_max']}")
    return {"standard": standard_id, "pass": not violations, "violations": violations}

# --- Niveaux vidéo légaux (1152) ------------------------------------------
LEGAL_RANGE = {8: (16, 235), 10: (64, 940), 12: (256, 3760)}  # luma limited range

def check_video_levels(*, bit_depth: int, luma_min: int, luma_max: int,
                       pct_below_black: float = 0.0, pct_above_white: float = 0.0,
                       max_excursion_pct: float = 0.0) -> dict:
    """1152: niveaux légaux broadcast (limited range), excursions tolérées ≤0,1 %."""
    if bit_depth not in LEGAL_RANGE:
        raise ValueError(f"bit_depth non supporté: {bit_depth}")
    lo, hi = LEGAL_RANGE[bit_depth]
    for v in (pct_below_black, pct_above_white, max_excursion_pct):
        if not math.isfinite(v) or not 0.0 <= v <= 100.0:
            raise ValueError("pourcentage d'excursion invalide")
    violations = []
    if luma_min < lo: violations.append(f"luma_min {luma_min} < noir légal {lo} ({bit_depth}-bit)")
    if luma_max > hi: violations.append(f"luma_max {luma_max} > blanc légal {hi} ({bit_depth}-bit)")
    if pct_below_black > 0.1: violations.append(f"{pct_below_black}% sous le noir (>0,1%)")
    if pct_above_white > 0.1: violations.append(f"{pct_above_white}% au-dessus du blanc (>0,1%)")
    return {"legal_range": [lo, hi], "pass": not violations, "violations": violations}

# --- Plans de livraison (1145-1150) ---------------------------------------
@dataclass(frozen=True)
class DeliveryPlan:
    kind: str
    project_id: str
    engine: str            # "separate" = moteur absent du dépôt, jamais promis
    requires_approval: bool = True
    blockers: tuple = ()
    spec: dict = field(default_factory=dict)

_DCP_CONTAINERS = {(2048, 1080), (1998, 1080), (1852, 1080), (4096, 2160), (3996, 2160), (3704, 2160)}

def plan_dcp(project_id: str, *, width: int, height: int, fps: float,
             audio_sample_rate: int = 48000, encrypted: bool = False, **kw) -> DeliveryPlan:
    """1145 DCP: conteneur 2K/4K DCI, 24/25/30/48/50/60 ips, audio 48/96 kHz."""
    _check_clean(kw); _check_id(project_id, "project")
    if (width, height) not in _DCP_CONTAINERS:
        raise ValueError(f"conteneur DCI invalide: {width}x{height}")
    if fps not in (24, 25, 30, 48, 50, 60):
        raise ValueError(f"fps DCP invalide: {fps}")
    if audio_sample_rate not in (48000, 96000):
        raise ValueError("audio DCP: 48000 ou 96000 Hz")
    blockers = ["moteur DCP séparé absent (JPEG 2000 XYZ 12-bit, CPL/PKL/ASSETMAP, validation)"]
    if encrypted:
        blockers.append("chiffrement KDM: certificat/coffre + licence, jamais un paramètre IA")
    return DeliveryPlan("dcp", project_id, "separate", True, tuple(blockers),
                        {"width": width, "height": height, "fps": fps,
                         "color": "XYZ", "codec": "jpeg2000", "bit_depth": 12,
                         "audio_sample_rate": audio_sample_rate, "encrypted": encrypted})

def plan_imf(project_id: str, *, application: str = "app2e", width: int = 3840,
             height: int = 2160, fps: float = 24, **kw) -> DeliveryPlan:
    """1146 IMF: App#2e (diffusion) / App#5 (ACES), MXF JPEG 2000, CPL."""
    _check_clean(kw); _check_id(project_id, "project")
    if application not in ("app2e", "app5"):
        raise ValueError(f"application IMF inconnue: {application!r}")
    if fps not in (23.976, 24, 25, 29.97, 30, 48, 50, 59.94, 60):
        raise ValueError(f"fps IMF invalide: {fps}")
    if width <= 0 or height <= 0 or width % 2 or height % 2:
        raise ValueError("dimensions IMF paires positives requises")
    return DeliveryPlan("imf", project_id, "separate", True,
                        ("moteur IMF séparé absent (MXF JPEG 2000, CPL, Supplemental/OV, validation)",),
                        {"application": application, "width": width, "height": height,
                         "fps": fps, "container": "mxf", "codec": "jpeg2000"})

def plan_broadcast(project_id: str, *, standard_id: str = "ebu_r128",
                   container: str = "mxf_op1a", codec: str = "dnxhr_hqx",
                   width: int = 1920, height: int = 1080, fps: float = 25,
                   interlaced: bool = False, **kw) -> DeliveryPlan:
    """1147 master broadcast: norme fermée, MXF OP1a/DNxHR/ProRes/XDCAM."""
    _check_clean(kw); _check_id(project_id, "project")
    if standard_id not in STANDARDS or standard_id.startswith("streaming"):
        raise ValueError(f"norme broadcast invalide: {standard_id!r}")
    if container not in ("mxf_op1a", "mov") or codec not in ("dnxhr_hqx", "prores_422_hq", "xdcam_hd422"):
        raise ValueError("conteneur/codec broadcast hors catalogue fermé")
    if (width, height) not in {(1920, 1080), (1280, 720), (3840, 2160)}:
        raise ValueError(f"format broadcast invalide: {width}x{height}")
    if fps not in (23.976, 24, 25, 29.97, 30, 50, 59.94, 60):
        raise ValueError(f"fps broadcast invalide: {fps}")
    return DeliveryPlan("broadcast", project_id, "filmcraft+soundcraft", True,
                        ("aucun preset broadcast/QC AS-11 branché; loudness EBU R128 SoundCraft seul prouvé en code",),
                        {"standard": standard_id, "container": container, "codec": codec,
                         "width": width, "height": height, "fps": fps, "interlaced": interlaced,
                         "loudness_target": STANDARDS[standard_id]["loudness"]})

def plan_hdr(project_id: str, *, transfer: str = "pq", primaries: str = "rec2020",
             bit_depth: int = 10, max_cll: int | None = None, max_fall: int | None = None, **kw) -> DeliveryPlan:
    """1148 master HDR: PQ/HLG + Rec.2020 + ≥10-bit; PQ exige métadonnées statiques."""
    _check_clean(kw); _check_id(project_id, "project")
    if transfer not in ("pq", "hlg"): raise ValueError("transfert HDR: pq|hlg")
    if primaries != "rec2020": raise ValueError("master HDR: primaires rec2020 requises")
    if bit_depth < 10: raise ValueError("master HDR: 10-bit minimum (8-bit refusé)")
    if transfer == "pq" and (not max_cll or not max_fall or max_fall > max_cll):
        raise ValueError("PQ: MaxCLL/MaxFALL cohérents requis (0<MaxFALL≤MaxCLL)")
    return DeliveryPlan("hdr", project_id, "filmcraft", True,
                        ("lecture PQ/HLG FilmCraft en code, aucun preset master HDR ni écriture mdcv/clli prouvés",),
                        {"transfer": transfer, "primaries": primaries, "bit_depth": bit_depth,
                         "max_cll": max_cll, "max_fall": max_fall})

def plan_sdr(project_id: str, *, source_is_hdr: bool = False, tone_map: bool = False,
             bit_depth: int = 10, **kw) -> DeliveryPlan:
    """1149 master SDR: Rec.709; source HDR sans tone-mapping = refus (pas de clip silencieux)."""
    _check_clean(kw); _check_id(project_id, "project")
    if source_is_hdr and not tone_map:
        raise ValueError("source HDR vers SDR: tone_map explicite requis")
    if bit_depth not in (8, 10, 12): raise ValueError("bit_depth SDR: 8|10|12")
    return DeliveryPlan("sdr", project_id, "filmcraft", True,
                        ("bundle par défaut rec709 + preset ProRes existants; aucun preset master SDR dédié prouvé",),
                        {"primaries": "rec709", "transfer": "gamma_2.4", "bit_depth": bit_depth,
                         "tone_map": tone_map})

def plan_international(project_id: str, *, versions: list[dict], **kw) -> DeliveryPlan:
    """1150 versions internationales: chaque locale = sous-titres OU doublage+M&E."""
    _check_clean(kw); _check_id(project_id, "project")
    if not versions: raise ValueError("au moins une version requise")
    seen, out = set(), []
    for v in versions:
        _check_clean(v)
        locale = v.get("locale", "")
        if not _LOCALE.match(locale or ""): raise ValueError(f"locale invalide: {locale!r}")
        if locale in seen: raise ValueError(f"locale dupliquée: {locale}")
        seen.add(locale)
        subs, dub, me = bool(v.get("captions_asset_id")), bool(v.get("dub_asset_id")), bool(v.get("me_stem_asset_id"))
        if subs: _check_id(v["captions_asset_id"], "asset")
        if dub:
            _check_id(v["dub_asset_id"], "asset")
            if not me: raise ValueError(f"{locale}: doublage sans stem M&E refusé")
            _check_id(v["me_stem_asset_id"], "asset")
        if not (subs or dub): raise ValueError(f"{locale}: ni sous-titres ni doublage")
        out.append({"locale": locale, "captions": subs, "dub": dub, "me_stem": me})
    return DeliveryPlan("international", project_id, "captions+export", True,
                        ("captions par langue + sidecar SRT existants; aucun orchestrateur multi-versions/M&E branché",),
                        {"versions": out})
