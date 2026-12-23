"""STATUT VAGUE 9 (2026-12-23) : branché dans ``audio_bounce_create``
(validation avant approbation + artefacts confinés + verdict QA dans
``measurements.qa`` + re-mesure du fichier produit avant publication
et ``compare_measurements`` en mode mix) ; ``plan_stem_names`` reste
une brique non exposée (noms moteur), jamais comptée capacité.

Validation bounce/stems SoundCraft + QA loudness BS.1770 (module disjoint).

Vague 2, agent 04 (2026-12-23). Ce module ne touche ni le registre MCP, ni
les scopes, ni ``soundcraft_tools.py`` : il fournit les briques pures que le
coordinateur branchera dans ``audio_bounce_create``. Il corrige, côté
validation, les trous relevés par l'audit agent-03 :

- ``loudness_preset`` / ``normalize`` acceptés puis **silencieusement
  ignorés** en mode stems -> refus typé ici, jamais un faux succès ;
- ``bit_depth`` invalide retombant silencieusement sur 24 bits côté moteur
  (``cmd/file.rs`` : tout ce qui n'est pas 16/32/32f devient Int24) -> refus ;
- bounce silencieux présenté comme succès -> verdict ``silent`` explicite ;
- mesures moteur jamais comparées à une re-mesure du fichier publié ->
  :func:`compare_measurements` (tolérances agent-03 : 0,3 LU / 0,3 dB) ;
- stems homonymes écrasés -> :func:`plan_stem_names` déduplique ;
- chemins libres : aucun paramètre de chemin n'est accepté de l'appelant
  (:data:`FORBIDDEN_PATH_KEYS`), et les artefacts produits doivent rester
  confinés dans le dossier de travail interne
  (:func:`validate_bounce_artifacts`, symlinks compris).

Cibles loudness = celles du moteur (``crates/engine/src/io.rs``
``LoudnessPreset``), ni plus ni moins : gain **linéaire unique, aucun
limiteur** ; si le plafond true-peak empêche d'atteindre la cible, le gain
est plafonné et le verdict le déclare (``limited_by_true_peak``).
Mesure de référence : ITU-R BS.1770 / EBU R128, integrated gated
(seuil absolu -70 LUFS, relatif -10 LU), true peak suréchantillonné 4x —
c'est le meter moteur ; ce module juge des mesures, il ne mesure pas.
"""
from __future__ import annotations

import math
import re
from pathlib import Path
from typing import Any, Mapping, Optional, Sequence

__all__ = [
    "BounceQaError", "LOUDNESS_PRESETS", "FORMATS", "BIT_DEPTHS",
    "MP3_BITRATE_KBPS",
    "FORBIDDEN_PATH_KEYS", "MAX_RANGE_S", "SILENCE_LUFS",
    "validate_bounce_request", "plan_loudness_gain", "qa_loudness",
    "compare_measurements", "plan_stem_names",
    "validate_bounce_artifacts",
]

# Miroir exact de LoudnessPreset (io.rs) : cible, tolérance, plafond TP.
LOUDNESS_PRESETS: dict[str, dict[str, float]] = {
    "shorts-youtube": {"target_lufs": -14.0, "tolerance_lu": 1.0,
                       "true_peak_max_dbtp": -1.0},
    "podcast": {"target_lufs": -16.0, "tolerance_lu": 1.0,
                "true_peak_max_dbtp": -1.0},
    "broadcast-ebu-r128": {"target_lufs": -23.0, "tolerance_lu": 0.5,
                           "true_peak_max_dbtp": -1.0},
}

# Le moteur n'écrit que wav/aiff/flac ; mp3 (vague 13) = bounce
# moteur wav transcodé ffmpeg libmp3lame 320 kbps, déclaré dans le
# résultat (jamais présenté comme écrit par le moteur). ogg non exposé.
FORMATS = ("wav", "aiff", "flac", "mp3")
MP3_BITRATE_KBPS = 320
# 32 = float32 côté moteur ("32"/"32f" -> Float32) ; pas d'entier 32 bits.
BIT_DEPTHS = (16, 24, 32)
MODES = ("mix", "stems")

MAX_RANGE_S = 4 * 3600.0        # limite moteur : 4 h de bounce
SILENCE_LUFS = -70.0            # seuil absolu du gating BS.1770
_TP_MEASURE_TOL_DB = 0.05       # tolérance de re-mesure fichier (agent-03)

# Aucun chemin ne vient de l'appelant : le bounce écrit dans le bundle /
# dossier de travail interne, l'import passe par un asset_id résolu.
FORBIDDEN_PATH_KEYS = frozenset({
    "path", "dir", "directory", "output", "output_path", "out", "file",
    "filename", "file_name", "source", "bus", "destination", "dest",
    "url", "uri", "work_dir", "bundle", "session_path",
})
_ALLOWED_KEYS = frozenset({
    "mode", "format", "bit_depth", "loudness_preset", "normalize",
    "start_s", "end_s", "dither", "fold_down",
})


class BounceQaError(Exception):
    """Refus typé, sans chemin serveur dans le message (comme SoundcraftError)."""

    def __init__(self, code: str, message_fr: str):
        super().__init__(message_fr)
        self.code = code
        self.message_fr = message_fr


def _invalid(msg: str) -> BounceQaError:
    return BounceQaError("invalid_argument", msg)


def _is_number(value: Any) -> bool:
    return (isinstance(value, (int, float))
            and not isinstance(value, bool) and math.isfinite(value))


def validate_bounce_request(params: Mapping[str, Any]) -> dict[str, Any]:
    """Valide une demande de bounce typée ; retourne la forme normalisée.

    Refuse (jamais de coercition silencieuse) : clés de chemin libres, clés
    inconnues, mode/format/bit_depth hors catalogue moteur, combinaisons
    que le moteur ignorerait (preset/normalize en stems, preset+normalize
    en mix), plage vide/inversée ou > 4 h, types non stricts (``"16"``,
    ``True`` comme nombre...). ``bit_depth`` 32 est déclaré float32.
    """
    if not isinstance(params, Mapping):
        raise _invalid("Demande de bounce : objet attendu.")
    keys = set(params)
    free = keys & FORBIDDEN_PATH_KEYS
    if free:
        raise BounceQaError(
            "free_path_refused",
            "Chemin libre refusé (" + ", ".join(sorted(free)) + ") : le "
            "bounce écrit uniquement dans le bundle du projet, aucun "
            "chemin n'est accepté de l'appelant.")
    unknown = keys - _ALLOWED_KEYS
    if unknown:
        raise _invalid("Paramètres de bounce inconnus : "
                       + ", ".join(sorted(unknown)) + ".")

    mode = params.get("mode", "mix")
    if mode not in MODES:
        raise _invalid("mode doit valoir mix ou stems.")
    fmt = params.get("format", "wav")
    if fmt not in FORMATS:
        raise _invalid("format doit valoir wav, aiff, flac ou mp3 "
                       "(mp3 = transcodage ffmpeg du bounce wav, "
                       "320 kbps ; ogg non exposé).")
    bit_depth = params.get("bit_depth", 24)
    if bit_depth == "32f":
        bit_depth = 32
    if (not isinstance(bit_depth, int) or isinstance(bit_depth, bool)
            or bit_depth not in BIT_DEPTHS):
        raise _invalid("bit_depth doit valoir 16, 24 ou 32 (32 = float32) ; "
                       "toute autre valeur est refusée, pas convertie en 24.")
    normalize = params.get("normalize", False)
    if not isinstance(normalize, bool):
        raise _invalid("normalize doit être un booléen.")
    dither = params.get("dither", True)
    if not isinstance(dither, bool):
        raise _invalid("dither doit être un booléen.")
    fold_down = params.get("fold_down")
    if fold_down not in (None, "stereo"):
        raise _invalid("fold_down ne peut valoir que stereo (fold-down "
                       "ITU surround vers stéréo) ou être absent.")
    preset = params.get("loudness_preset")
    if preset is not None and preset not in LOUDNESS_PRESETS:
        raise _invalid("loudness_preset doit valoir shorts-youtube "
                       "(-14 LUFS), podcast (-16) ou broadcast-ebu-r128 "
                       "(-23), plafond -1 dBTP dans les trois cas.")

    if mode == "stems" and (preset is not None or normalize):
        # Agent-03 §2.3 : file.bounce_stems n'applique ni preset ni
        # normalize ; les accepter serait un faux succès par omission.
        raise BounceQaError(
            "unsupported_combination",
            "En mode stems, loudness_preset et normalize ne sont pas "
            "appliqués par le moteur (chaque stem sort au niveau de la "
            "session) : demande refusée plutôt qu'ignorée en silence. "
            "Utiliser mode=mix pour une cible LUFS.")
    if mode == "mix" and preset is not None and normalize:
        raise BounceQaError(
            "unsupported_combination",
            "normalize (pic -0,1 dBFS) et loudness_preset (cible LUFS) "
            "sont deux normalisations différentes : en choisir une.")

    start_s, end_s = params.get("start_s"), params.get("end_s")
    for label, value in (("start_s", start_s), ("end_s", end_s)):
        if value is not None and (not _is_number(value) or value < 0):
            raise _invalid(f"{label} doit être un nombre de secondes >= 0.")
    if start_s is not None and end_s is not None and end_s <= start_s:
        raise _invalid("Plage de bounce vide : end_s doit dépasser start_s.")
    if (start_s is not None and end_s is not None
            and end_s - start_s > MAX_RANGE_S):
        raise _invalid("Plage de bounce > 4 h : limite du moteur.")
    if end_s is not None and end_s > MAX_RANGE_S and start_s is None:
        raise _invalid("Plage de bounce > 4 h : limite du moteur.")

    return {
        "mode": mode, "format": fmt, "bit_depth": bit_depth,
        "bit_depth_is_float": bit_depth == 32,
        "loudness_preset": preset, "normalize": normalize,
        "start_s": None if start_s is None else float(start_s),
        "end_s": None if end_s is None else float(end_s),
        "dither": dither, "fold_down": fold_down,
        "loudness_target": (dict(LOUDNESS_PRESETS[preset])
                            if preset else None),
    }


def plan_loudness_gain(measured_lufs: Any, measured_true_peak_dbtp: Any,
                       preset_id: str) -> dict[str, Any]:
    """Gain linéaire unique vers la cible, plafonné au true peak.

    Miroir de ``LoudnessPreset::gain_db`` (io.rs) : aucun limiteur, donc
    si le plafond mord, la cible n'est pas atteinte et c'est déclaré.
    Silence / mesure non finie -> ``applicable: False``, jamais un gain
    inventé.
    """
    preset = LOUDNESS_PRESETS.get(preset_id)
    if preset is None:
        raise _invalid("loudness_preset inconnu : " + str(preset_id) + ".")
    if (not _is_number(measured_lufs) or measured_lufs <= SILENCE_LUFS
            or not _is_number(measured_true_peak_dbtp)):
        return {"applicable": False, "preset": preset_id,
                "reason": "silent_or_unmeasured",
                "message_fr": "Loudness non mesurable (silence ou plage "
                              "trop courte pour le gating BS.1770) : "
                              "aucun gain appliqué, verdict à déclarer."}
    wanted = preset["target_lufs"] - float(measured_lufs)
    ceiling = preset["true_peak_max_dbtp"] - float(measured_true_peak_dbtp)
    applied = min(wanted, ceiling)
    predicted_lufs = float(measured_lufs) + applied
    return {
        "applicable": True, "preset": preset_id,
        "target_lufs": preset["target_lufs"],
        "tolerance_lu": preset["tolerance_lu"],
        "true_peak_max_dbtp": preset["true_peak_max_dbtp"],
        "applied_gain_db": round(applied, 3),
        "limited_by_true_peak": ceiling < wanted,
        "predicted_lufs": round(predicted_lufs, 3),
        "predicted_true_peak_dbtp": round(
            float(measured_true_peak_dbtp) + applied, 3),
        "within_tolerance": (abs(predicted_lufs - preset["target_lufs"])
                             <= preset["tolerance_lu"]),
        "method_fr": "Gain linéaire unique BS.1770, aucun limiteur : si "
                     "le plafond -1 dBTP mord, la cible LUFS n'est pas "
                     "atteinte et le verdict le dit.",
    }


def _measure(measurements: Mapping[str, Any], *names: str) -> Optional[float]:
    for name in names:
        value = measurements.get(name)
        if _is_number(value):
            return float(value)
    return None


def qa_loudness(measurements: Mapping[str, Any],
                preset_id: Optional[str] = None,
                bit_depth: Optional[int] = None) -> dict[str, Any]:
    """Verdict QA honnête sur des mesures de bounce (moteur ou re-mesure).

    Statuts : ``pass`` / ``warn`` / ``fail`` / ``silent`` / ``unmeasured``.
    Sans mesure LUFS+TP finie, jamais ``pass``. Sans preset, seule la
    sécurité (silence, true peak, clipping entier) est jugée et l'absence
    de cible est déclarée. Le plafond TP tolère +0,05 dB de re-mesure en
    ``warn`` (agent-03), au-delà c'est ``fail``.
    """
    if preset_id is not None and preset_id not in LOUDNESS_PRESETS:
        raise _invalid("loudness_preset inconnu : " + str(preset_id) + ".")
    preset = LOUDNESS_PRESETS.get(preset_id) if preset_id else None
    ceiling = preset["true_peak_max_dbtp"] if preset else -1.0
    lufs = _measure(measurements, "lufs", "integrated_lufs", "loudness_lufs")
    true_peak = _measure(measurements, "true_peak_db", "true_peak_dbtp",
                         "true_peak")
    peak = _measure(measurements, "peak_db", "peak_dbfs")
    reasons: list[str] = []
    out: dict[str, Any] = {
        "preset": preset_id, "lufs": lufs, "true_peak_dbtp": true_peak,
        "peak_db": peak, "true_peak_max_dbtp": ceiling,
        "target_lufs": preset["target_lufs"] if preset else None,
        "tolerance_lu": preset["tolerance_lu"] if preset else None,
        "delta_lu": (round(lufs - preset["target_lufs"], 3)
                     if preset and lufs is not None else None),
        "limited_by_true_peak": bool(
            measurements.get("limited_by_true_peak")),
        "standard": "ITU-R BS.1770 / EBU R128 (integrated gated, "
                    "true peak 4x)",
    }
    if lufs is None or true_peak is None:
        out.update(status="unmeasured", reasons=[
            "Mesure LUFS/true-peak absente ou non finie : aucun verdict "
            "de conformité ne peut être émis."])
        return out
    if lufs <= SILENCE_LUFS:
        out.update(status="silent", reasons=[
            f"LUFS intégré {lufs:.1f} <= {SILENCE_LUFS:.0f} : bounce "
            "silencieux (ou trop court pour le gating), pas un succès."])
        return out

    status = "pass"
    if true_peak > ceiling + _TP_MEASURE_TOL_DB:
        status = "fail"
        reasons.append(f"True peak {true_peak:.2f} dBTP au-dessus du "
                       f"plafond {ceiling:.1f} dBTP.")
    elif true_peak > ceiling:
        status = "warn"
        reasons.append(f"True peak {true_peak:.2f} dBTP dans la "
                       "tolérance de re-mesure (+0,05 dB) au-dessus du "
                       f"plafond {ceiling:.1f} dBTP.")
    if peak is not None and bit_depth in (16, 24) and peak >= 0.0:
        status = "fail"
        reasons.append(f"Pic {peak:.2f} dBFS >= 0 en entier {bit_depth} "
                       "bits : clipping à l'encodage.")
    if preset:
        delta = abs(lufs - preset["target_lufs"])
        if delta > preset["tolerance_lu"] + 1.0:
            status = "fail"
            reasons.append(
                f"LUFS {lufs:.2f} hors cible {preset['target_lufs']:.0f} "
                f"±{preset['tolerance_lu']} (écart {delta:.2f} LU).")
        elif delta > preset["tolerance_lu"]:
            if status == "pass":
                status = "warn"
            reasons.append(
                f"LUFS {lufs:.2f} à {delta:.2f} LU de la cible "
                f"{preset['target_lufs']:.0f} (tolérance "
                f"±{preset['tolerance_lu']}).")
        if out["limited_by_true_peak"] and delta > preset["tolerance_lu"]:
            reasons.append("Gain plafonné par le true peak (aucun "
                           "limiteur) : cible LUFS non atteignable sans "
                           "écrêtage, déclaré tel quel.")
    else:
        reasons.append("Aucun loudness_preset : pas de cible LUFS jugée, "
                       "seuls silence/true-peak/clipping sont vérifiés.")
    if not reasons:
        reasons.append("LUFS dans la tolérance et true peak sous le "
                       "plafond.")
    out.update(status=status, reasons=reasons)
    return out


def compare_measurements(engine: Mapping[str, Any],
                         remeasured: Mapping[str, Any],
                         tol_lufs: float = 0.3,
                         tol_true_peak_db: float = 0.3) -> dict[str, Any]:
    """Compare mesures moteur (pendant écriture) et re-mesure du fichier.

    Agent-03 §3.2.3 : |ΔLUFS| <= 0,3 et |ΔTP| <= 0,3 dB, sinon échec QA
    déclaré (dither/quantification/encodage non revérifiés sinon).
    """
    pairs = {}
    for label, names, tol in (
            ("lufs", ("lufs", "integrated_lufs"), tol_lufs),
            ("true_peak_dbtp", ("true_peak_db", "true_peak_dbtp"),
             tol_true_peak_db)):
        a, b = _measure(engine, *names), _measure(remeasured, *names)
        pairs[label] = {"engine": a, "remeasured": b,
                        "delta": (round(b - a, 3)
                                  if a is not None and b is not None
                                  else None),
                        "tolerance": tol}
    if any(p["delta"] is None for p in pairs.values()):
        status = "unmeasured"
    elif all(abs(p["delta"]) <= p["tolerance"] for p in pairs.values()):
        status = "pass"
    else:
        status = "fail"
    return {"status": status, "comparisons": pairs,
            "message_fr": {
                "pass": "Re-mesure du fichier cohérente avec le moteur.",
                "fail": "Écart moteur/re-mesure au-delà des tolérances : "
                        "QA du fichier publié en échec, à déclarer.",
                "unmeasured": "Mesure manquante d'un côté : cohérence "
                              "non prouvée.",
            }[status]}


_UNSAFE_NAME = re.compile(r"[/\\\x00-\x1f\x7f]+")


def plan_stem_names(session_name: str, track_names: Sequence[str],
                    fmt: str) -> list[str]:
    """Noms de stems ``<session> - <piste>.<ext>`` sans écrasement.

    Miroir du nommage moteur, plus déduplication déterministe des pistes
    homonymes (agent-03 §3.3.5 : deux « Kick » -> deux fichiers) et
    neutralisation des séparateurs de chemin dans les noms de pistes.
    """
    if fmt not in FORMATS:
        raise _invalid("format doit valoir wav, aiff, flac ou mp3.")
    session = _UNSAFE_NAME.sub("-", str(session_name)).strip(" .-") \
        or "session"
    seen: dict[str, int] = {}
    names: list[str] = []
    for raw in track_names:
        track = _UNSAFE_NAME.sub("-", str(raw)).strip(" .-") or "piste"
        base = f"{session} - {track}"
        count = seen.get(base.casefold(), 0) + 1
        seen[base.casefold()] = count
        names.append(f"{base}.{fmt}" if count == 1
                     else f"{base} ({count}).{fmt}")
    return names


def validate_bounce_artifacts(files: Sequence[Path | str], work_dir: Path,
                              *, mode: str, fmt: str) -> list[Path]:
    """Vérifie les fichiers produits avant publication dans le bundle.

    Confinement strict dans ``work_dir`` (résolution des symlinks : une
    sortie qui pointe dehors est un chemin libre déguisé), extension
    conforme au format demandé, taille > 0, pas de ``.part`` résiduel
    (écriture moteur interrompue), mix = exactement 1 fichier, stems >= 1,
    aucun nom en double (écrasement homonyme).
    """
    if mode not in MODES or fmt not in FORMATS:
        raise _invalid("mode/format hors catalogue bounce.")
    root = Path(work_dir).resolve()
    if not files:
        raise BounceQaError("engine_error",
                            "Bounce sans fichier produit : rien publié.")
    if mode == "mix" and len(files) != 1:
        raise BounceQaError(
            "engine_error",
            f"Bounce mix : 1 fichier attendu, {len(files)} produits.")
    resolved: list[Path] = []
    seen: set[str] = set()
    for entry in files:
        path = Path(entry)
        real = path.resolve()
        if real.parent != root:
            raise BounceQaError(
                "free_path_refused",
                "Artefact de bounce hors du dossier de travail interne "
                "refusé (chemin libre ou symlink sortant).")
        if path.name.endswith(".part") or real.suffix == ".part":
            raise BounceQaError(
                "engine_error",
                "Fichier .part résiduel : écriture interrompue, bounce "
                "non publiable.")
        if real.suffix.lower() != f".{fmt}":
            raise BounceQaError(
                "engine_error",
                f"Extension {real.suffix} incohérente avec le format "
                f"{fmt} demandé.")
        if not real.is_file() or real.stat().st_size == 0:
            raise BounceQaError("engine_error",
                                "Artefact de bounce vide ou absent.")
        if real.name.casefold() in seen:
            raise BounceQaError(
                "engine_error",
                "Deux stems portent le même nom : écrasement refusé.")
        seen.add(real.name.casefold())
        resolved.append(real)
    return resolved
