"""Lot wave6 GPU (2026-12-27) — IDs 767, 857, 859, 992, 1107,
1109, 1110, 556, 802, via l'outil EXISTANT
yourcut.system_capability_list (include_gpu_wave6=true, 0 nouvel
outil, plafond 169 inchangé).

Détection RÉELLE de cette machine, jamais déduite d'une liste :
- encodeurs matériels ffmpeg : catalogue fermé ci-dessous, chaque
  encodeur listé par ``ffmpeg -encoders`` est sondé par un
  micro-encodage réel (3 frames testsrc2) ; listé != utilisable ;
- appareils GPU : /sys/class/drm (vendeur, pilote, busy %, VRAM
  si exposée), nœuds /dev/dri, nvidia-smi si présent ;
- surveillance GPU (992) : le snapshot perf existant est réutilisé
  (null honnête sans GPU mesurable, aucune estimation) ;
- repli logiciel mesuré : micro-encodage libx264 réel chronométré,
  hardware_used=false dit tel quel ;
- compatibilités 1107 NVIDIA / 1109 Intel / 1110 ARM64 : verdict
  par exécution réelle sur CETTE machine seulement ;
- licences 556 AAX / 802 Dolby Atmos : portes fermées explicites,
  supported=false, promotable=false, aucun contournement.

Aucun ID n'est promu par ce rapport : promotable=true seulement
si la preuve matérielle/licence a réellement eu lieu ici (encodeur
matériel utilisable, utilisation GPU numérique, processus ARM64).
Sur une machine sans GPU, tout reste non promu et dit tel quel.
"""
from __future__ import annotations

import platform
import re
import shutil
import subprocess
import time
from pathlib import Path
from typing import Any, Callable, Optional

__all__ = ["MATRIX_IDS", "HARDWARE_CATALOGUE", "gpu_wave6_report"]

MATRIX_IDS = (767, 857, 859, 992, 1107, 1109, 1110, 556, 802)

# Catalogue fermé : (encodeur, vendeur, codec). Aucun nom libre
# n'atteint jamais ffmpeg. wired = présent dans la table fermée
# yourcut/engines/ffmpeg/encoders.py (CANDIDATES) ; VAAPI/AMF sont
# détectés et sondés mais NON branchés au rendu (graphes hwupload
# hors contrat preset fermé, décision wave47/1108 maintenue).
HARDWARE_CATALOGUE = (
    ("h264_nvenc", "nvidia", "h264"),
    ("hevc_nvenc", "nvidia", "hevc"),
    ("av1_nvenc", "nvidia", "av1"),
    ("h264_qsv", "intel", "h264"),
    ("hevc_qsv", "intel", "hevc"),
    ("av1_qsv", "intel", "av1"),
    ("h264_videotoolbox", "apple", "h264"),
    ("hevc_videotoolbox", "apple", "hevc"),
    ("h264_vaapi", "vaapi", "h264"),
    ("hevc_vaapi", "vaapi", "hevc"),
    ("av1_vaapi", "vaapi", "av1"),
    ("h264_amf", "amd", "h264"),
    ("hevc_amf", "amd", "hevc"),
    ("av1_amf", "amd", "av1"),
)

_VENDOR_IDS = {"0x10de": "nvidia", "0x8086": "intel",
               "0x1002": "amd", "0x106b": "apple"}


def _wired_encoders() -> frozenset:
    from yourcut.engines.ffmpeg.encoders import HARDWARE_ENCODERS
    return HARDWARE_ENCODERS


def _listed_encoders(ffmpeg: Optional[str]) -> frozenset:
    if not ffmpeg:
        return frozenset()
    from yourcut.engines.ffmpeg.encoders import available_encoders
    return available_encoders(ffmpeg)


def _reason(stderr: str) -> str:
    lines = [ln.strip() for ln in (stderr or "").splitlines()
             if ln.strip()]
    picked = ""
    for ln in lines:
        low = ln.lower()
        if any(k in low for k in ("cannot load", "error creating",
                                  "failed", "no such device",
                                  "not supported", "invalid")):
            picked = ln
            break
    if not picked and lines:
        picked = lines[-1]
    picked = re.sub(r"(?:[A-Za-z]:)?(?:/[\w.\-]+)+", "<chemin>",
                    picked)
    picked = re.sub(r"\s*@\s*0x[0-9a-fA-F]+", "", picked)
    return picked[:160]


def _probe_unwired(encoder: str, ffmpeg: str) -> tuple:
    """Sonde réelle des encodeurs détectés mais non branchés
    (VAAPI hwupload / AMF / VideoToolbox hors table)."""
    cmd = [ffmpeg, "-hide_banner", "-nostdin", "-v", "error"]
    if encoder.endswith("_vaapi"):
        render = Path("/dev/dri/renderD128")
        if not render.exists():
            return (False, "aucun nœud /dev/dri/renderD128 "
                           "(VAAPI inutilisable ici)")
        cmd += ["-vaapi_device", str(render)]
    cmd += ["-f", "lavfi", "-i",
            "testsrc2=size=320x240:rate=10", "-frames:v", "3"]
    if encoder.endswith("_vaapi"):
        cmd += ["-vf", "format=nv12,hwupload"]
    else:
        cmd += ["-pix_fmt", "yuv420p"]
    cmd += ["-c:v", encoder, "-f", "null", "-"]
    try:
        proc = subprocess.run(cmd, capture_output=True, text=True,
                              timeout=15)
    except (OSError, subprocess.TimeoutExpired) as exc:
        return (False, f"sonde impossible : {type(exc).__name__}")
    if proc.returncode == 0:
        return (True, "")
    return (False, _reason(proc.stderr)
            or f"ffmpeg rc={proc.returncode}")


def _probe(encoder: str, ffmpeg: str, wired: frozenset) -> tuple:
    if encoder in wired:
        from yourcut.engines.ffmpeg.encoders import probe_usable
        return probe_usable(encoder, ffmpeg)
    return _probe_unwired(encoder, ffmpeg)


def _drm_devices() -> list:
    devices = []
    for card in sorted(Path("/sys/class/drm").glob("card[0-9]*")):
        device = card / "device"
        if not device.is_dir():
            continue
        entry: dict[str, Any] = {"card": card.name,
                                 "vendor_id": None,
                                 "vendor": None,
                                 "device_id": None,
                                 "driver": None,
                                 "gpu_busy_percent": None,
                                 "vram_used_bytes": None,
                                 "vram_total_bytes": None}
        for key, filename in (("vendor_id", "vendor"),
                              ("device_id", "device")):
            try:
                entry[key] = (device / filename).read_text(
                    encoding="utf-8").strip() or None
            except OSError:
                pass
        if entry["vendor_id"]:
            entry["vendor"] = _VENDOR_IDS.get(
                entry["vendor_id"].lower())
        try:
            entry["driver"] = (device / "driver").resolve().name
        except OSError:
            pass
        try:
            entry["gpu_busy_percent"] = float(
                (device / "gpu_busy_percent").read_text(
                    encoding="utf-8").strip())
        except (OSError, ValueError):
            pass
        for key, filename in (
                ("vram_used_bytes", "mem_info_vram_used"),
                ("vram_total_bytes", "mem_info_vram_total")):
            try:
                entry[key] = int((device / filename).read_text(
                    encoding="utf-8").strip())
            except (OSError, ValueError):
                pass
        devices.append(entry)
    return devices


def _nvidia_smi_devices() -> list:
    smi = shutil.which("nvidia-smi")
    if not smi:
        return []
    try:
        proc = subprocess.run(
            [smi, "--query-gpu=name,utilization.gpu,memory.used,"
                  "memory.total",
             "--format=csv,noheader,nounits"],
            capture_output=True, text=True, timeout=5)
    except (OSError, subprocess.TimeoutExpired):
        return []
    devices = []
    for line in proc.stdout.splitlines():
        fields = [f.strip() for f in line.split(",")]
        if len(fields) == 4:
            try:
                devices.append({
                    "name": fields[0],
                    "utilization_percent": float(fields[1]),
                    "memory_used_mib": float(fields[2]),
                    "memory_total_mib": float(fields[3])})
            except ValueError:
                continue
    return devices


def _software_fallback(ffmpeg: Optional[str],
                       listed: frozenset) -> dict:
    """Repli logiciel prouvé par micro-encodage réel chronométré."""
    if not ffmpeg or "libx264" not in listed:
        return {"encoder": "libx264", "works": False,
                "hardware_used": False, "frames": 0,
                "duration_ms": None, "fps": None,
                "reason_fr": "ffmpeg/libx264 absent sur cette "
                             "machine : repli logiciel non prouvé."}
    started = time.perf_counter()
    try:
        proc = subprocess.run(
            [ffmpeg, "-hide_banner", "-nostdin", "-v", "error",
             "-f", "lavfi", "-i",
             "testsrc2=size=320x240:rate=10", "-frames:v", "10",
             "-pix_fmt", "yuv420p", "-c:v", "libx264",
             "-preset", "veryfast", "-f", "null", "-"],
            capture_output=True, text=True, timeout=30)
        rc, stderr = proc.returncode, proc.stderr
    except (OSError, subprocess.TimeoutExpired) as exc:
        rc, stderr = -1, type(exc).__name__
    duration_ms = round((time.perf_counter() - started) * 1000, 1)
    works = rc == 0
    return {"encoder": "libx264", "works": works,
            "hardware_used": False,
            "frames": 10 if works else 0,
            "duration_ms": duration_ms,
            "fps": round(10 / (duration_ms / 1000), 1)
            if works and duration_ms > 0 else None,
            "reason_fr": ("" if works else _reason(stderr)),
            "note_fr": "Repli logiciel CPU mesuré ; "
                       "hardware_used=false dit tel quel, ce "
                       "n'est pas un encodage GPU."}


def gpu_wave6_report(*, perf_gpu: Optional[dict] = None,
                     listed: Optional[frozenset] = None,
                     probe: Optional[Callable] = None,
                     devices: Optional[list] = None,
                     architecture: Optional[str] = None,
                     system: Optional[str] = None,
                     fallback: Optional[dict] = None) -> dict:
    """Rapport GPU wave6 mesuré. Paramètres injectables pour les
    tests (listed/probe/devices/architecture/fallback) ; par défaut
    tout est sondé pour de vrai sur cette machine."""
    ffmpeg = shutil.which("ffmpeg")
    if listed is None:
        listed = _listed_encoders(ffmpeg)
    wired = _wired_encoders()
    rows = []
    for encoder, vendor, codec in HARDWARE_CATALOGUE:
        is_listed = encoder in listed
        if not is_listed:
            usable, reason = False, "non listé par ffmpeg -encoders"
        elif probe is not None:
            usable, reason = probe(encoder)
        elif ffmpeg:
            usable, reason = _probe(encoder, ffmpeg, wired)
        else:
            usable, reason = False, "ffmpeg absent"
        rows.append({
            "encoder": encoder, "vendor": vendor, "codec": codec,
            "listed": is_listed, "usable": bool(usable),
            "wired_closed_table": encoder in wired,
            "reason": "" if usable else str(reason)[:160]})
    if devices is None:
        devices = _drm_devices()
    smi_devices = _nvidia_smi_devices() if devices is not None \
        and probe is None else []
    render_nodes = sorted(p.name for p in
                          Path("/dev/dri").glob("renderD*")) \
        if Path("/dev/dri").is_dir() else []
    arch = architecture or platform.machine()
    is_arm64 = arch.lower() in ("aarch64", "arm64")
    if fallback is None:
        fallback = _software_fallback(ffmpeg, listed)
    gpu_perf = perf_gpu or {
        "available": False, "utilization_percent": None,
        "devices": [],
        "reason_fr": "Surveillance non échantillonnée dans cet "
                     "appel : include_perf=true pour la mesure "
                     "(992), null honnête sans GPU."}
    usable_wired = [r["encoder"] for r in rows
                    if r["usable"] and r["wired_closed_table"]]
    hardware_proven = bool(usable_wired)

    def vendor_status(vendor: str) -> dict:
        enc = [r for r in rows if r["vendor"] == vendor]
        proven = [r["encoder"] for r in enc if r["usable"]]
        detected = any(d.get("vendor") == vendor for d in devices) \
            or (vendor == "nvidia" and bool(smi_devices))
        return {
            "status": "encode_proven" if proven else "not_proven",
            "device_detected": bool(detected),
            "usable_encoders": proven,
            "listed_encoders": [r["encoder"] for r in enc
                                if r["listed"]],
            "note_fr": "encode_proven seulement si un micro-"
                       "encodage réel a réussi ici ; not_proven "
                       "ne prouve ni l'absence du GPU ni "
                       "l'incompatibilité d'une autre machine."}

    vendors = {v: vendor_status(v)
               for v in ("nvidia", "intel", "apple", "amd", "vaapi")}
    surveillance_numeric = isinstance(
        gpu_perf.get("utilization_percent"), (int, float))
    licence_gates = {
        "aax": {
            "matrix_id": 556, "supported": False,
            "promotable": False, "licensed": False,
            "licence_required_fr": "SDK/licence Avid AAX "
                                   "(format Pro Tools "
                                   "propriétaire)",
            "fallback_fr": "Plugins built-in SoundCraft "
                           "(audio_plugin_list) et hôte "
                           "déclaratif local ; aucun binaire "
                           ".aax chargé ni exécuté.",
            "note_fr": "Non promu sans preuve de licence Avid "
                       "et d'hébergement AAX réel."},
        "dolby_atmos": {
            "matrix_id": 802, "supported": False,
            "promotable": False, "licensed": False,
            "licence_required_fr": "Licence Dolby + moteur "
                                   "Atmos séparé",
            "fallback_fr": "audio_bounce_create "
                           "source_kind=spatial : WAV 5.1 local "
                           "mesuré par canal, jamais étiqueté "
                           "Atmos ; source_kind=atmos = refus "
                           "typé engine_unavailable.",
            "note_fr": "Non promu sans preuve de licence Dolby "
                       "et de moteur Atmos réel."},
    }
    ids = [
        {"matrix_id": 767, "label_fr": "Rendu par GPU",
         "promotable": False,
         "evidence_fr": "Encodage matériel sondé ci-dessus ; le "
                        "rendu 3D GPU (EEVEE/GL) n'est pas "
                        "exécuté par ce rapport et aucun GPU "
                        "mesurable ne le prouve ici. Refus typé "
                        "existant : fallback.kind=render_gpu.",
         "next_fr": "Machine GPU réelle : rendu EEVEE mesuré "
                    "vs CPU, repli CPU automatique."},
        {"matrix_id": 857, "label_fr": "Encodage matériel",
         "promotable": hardware_proven,
         "evidence_fr": ("Encodeur(s) matériel(s) utilisable(s) "
                         "prouvé(s) par micro-encodage réel : "
                         + ", ".join(usable_wired)
                         if hardware_proven else
                         "Aucun encodeur matériel utilisable "
                         "prouvé sur cette machine (listés mais "
                         "inutilisables ou absents, voir "
                         "encoders) ; repli logiciel mesuré."),
         "next_fr": "Prouver sur appareil NVIDIA/Apple/QSV "
                    "réel, fallback explicite sinon."},
        {"matrix_id": 859, "label_fr": "Encodage GPU",
         "promotable": hardware_proven,
         "evidence_fr": ("Idem 857, table fermée branchée "
                         "(h264/hevc/av1 nvenc/qsv, hevc/h264 "
                         "videotoolbox) ; VAAPI/AMF détectés "
                         "mais non branchés (hwupload)."
                         if hardware_proven else
                         "Aucun encodage GPU prouvé ici ; "
                         "render_create encoder_preference=gpu/"
                         "hardware = refus typé, cpu/software "
                         "= libx264 mesuré."),
         "next_fr": "GPU réel : vitesse/qualité vs CPU "
                    "mesurées, fallback logiciel annoncé."},
        {"matrix_id": 992, "label_fr": "Surveillance GPU",
         "promotable": bool(surveillance_numeric),
         "evidence_fr": ("Utilisation GPU numérique mesurée "
                         f"({gpu_perf.get('utilization_percent')} "
                         "%) via "
                         f"{gpu_perf.get('source') or 'driver'}."
                         if surveillance_numeric else
                         "Aucune utilisation GPU numérique "
                         "mesurable ici : null honnête, série "
                         "via include_perf+perf_samples."),
         "next_fr": "Valider sur GPU réel (nvidia-smi ou "
                    "gpu_busy_percent), sinon null explicite."},
        {"matrix_id": 1107,
         "label_fr": "Compatibilité GPU NVIDIA",
         "promotable": vendors["nvidia"]["status"]
         == "encode_proven",
         "evidence_fr": "Sondes h264/hevc/av1_nvenc réelles "
                        "ci-dessus ; appareil détecté="
                        f"{vendors['nvidia']['device_detected']}.",
         "next_fr": "Machine NVIDIA réelle : encodage NVENC "
                    "+ QA ffprobe, gain mesuré."},
        {"matrix_id": 1109, "label_fr": "Compatibilité GPU Intel",
         "promotable": vendors["intel"]["status"]
         == "encode_proven",
         "evidence_fr": "Sondes h264/hevc/av1_qsv réelles "
                        "ci-dessus ; appareil détecté="
                        f"{vendors['intel']['device_detected']}.",
         "next_fr": "GPU Intel réel (UHD/Iris/Arc) : QSV "
                    "bout en bout + repli logiciel prouvé."},
        {"matrix_id": 1110, "label_fr": "Compatibilité ARM64",
         "promotable": bool(is_arm64),
         "evidence_fr": f"Architecture du processus : {arch} "
                        f"({system or platform.system()}) ; "
                        + ("processus ARM64 réel."
                           if is_arm64 else
                           "machine non ARM64, compatibilité "
                           "ARM64 non prouvée ici."),
         "next_fr": "Builds+tests linux aarch64 / windows "
                    "arm64, essai Apple Silicon/Snapdragon ; "
                    "ne pas annoncer ARM64 global avant preuve."},
        {"matrix_id": 556, "label_fr": "Plugins AAX",
         "promotable": False,
         "evidence_fr": licence_gates["aax"]["note_fr"],
         "next_fr": "Décision licence Avid/AAX SDK, sinon "
                    "non-support documenté + built-in/"
                    "déclaratif."},
        {"matrix_id": 802, "label_fr": "Dolby Atmos",
         "promotable": False,
         "evidence_fr": licence_gates["dolby_atmos"]["note_fr"],
         "next_fr": "Décision licence Dolby + moteur Atmos "
                    "séparé ; en attendant 5.1/stéréo "
                    "explicite, jamais étiqueté Atmos."},
    ]
    return {
        "matrix_ids": list(MATRIX_IDS),
        "machine": {"system": system or platform.system(),
                    "architecture": arch, "is_arm64": is_arm64,
                    "arm64_status": ("running_on_arm64"
                                     if is_arm64 else
                                     "not_arm64_machine")},
        "ffmpeg_present": bool(ffmpeg),
        "devices": devices,
        "nvidia_smi_devices": smi_devices,
        "render_nodes": render_nodes,
        "gpu_device_detected": bool(devices or smi_devices
                                    or render_nodes),
        "encoders": rows,
        "listed_not_usable": [r["encoder"] for r in rows
                              if r["listed"] and not r["usable"]],
        "usable_wired_encoders": usable_wired,
        "hardware_proven": hardware_proven,
        "vendors": vendors,
        "surveillance_gpu": gpu_perf,
        "fallback_software": fallback,
        "licence_gates": licence_gates,
        "ids": ids,
        "note_fr": "Détection réelle de cette machine par "
                   "micro-encodages ffmpeg exécutés ; listé par "
                   "ffmpeg -encoders ne veut pas dire GPU "
                   "utilisable. Aucun ID promu sans preuve "
                   "matérielle/licence réelle ici.",
    }
