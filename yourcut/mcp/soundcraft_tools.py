"""SoundCraft (DAW Craft) branché en outils typés YourCut MCP.

Objectif (Nlox, 2026-12-23) : une IA comme Claude édite
professionnellement musique et son dans YourCut, via le MCP Quantum
unique. Le moteur est SoundCraft (``craft/soundcraft``, MIT/Apache,
524 commandes, 32 plugins built-in) exécuté en sous-processus
``soundcraft-cli run --cmd '<id>=<json>'`` sur une session ``.scraft``
confinée au bundle du projet (``<bundle>/audio/session.scraft``).

Jamais de dispatch brut : Claude envoie des **opérations typées**
(``audio_session_update`` : lot ordonné, une approbation signée pour
le lot exact) traduites ici vers une allowlist fermée de commandes
moteur. Les chemins ne viennent jamais de l'appelant : import =
asset du bundle résolu par l'appelant (registry_tools), bounce =
artefact du bundle. Commandes dangereuses (quit, setup, plugins
tiers, chemins libres, record micro) : absentes de l'allowlist.

Binaire : ``YOURCUT_SOUNDCRAFT_BIN`` (hôte), sinon
``craft/soundcraft/target/{release,debug}/soundcraft-cli`` du dépôt,
sinon ``/usr/local/bin/soundcraft-cli`` (image cloud), sinon PATH.
Absent = ``engine_unavailable`` honnête, aucun faux succès.
"""
from __future__ import annotations

import json
import math
import os
import re
import shutil
import subprocess
from pathlib import Path
from typing import Any, Mapping, Optional, Sequence

__all__ = [
    "SoundcraftError", "find_binary", "engine_info", "plugin_catalog",
    "command_catalog", "create_session", "inspect_session",
    "apply_operations", "bounce", "OPERATION_KINDS", "PROCESS_KINDS",
]

_TIMEOUT_S = 300.0
_MAX_OUTPUT = 8 * 1024 * 1024

# Processus AudioSuite hors-ligne (destructifs sur le clip, undo moteur).
PROCESS_KINDS = (
    "normalize", "reverse", "invert", "gain", "duplicate",
    "time_stretch", "pitch_shift", "varispeed", "speed_ramp",
    "signal_generator",
)

# Opérations typées -> commandes moteur allowlistées (voir _translate).
OPERATION_KINDS = (
    "track_create", "track_mix", "track_input", "bus_create",
    "clip_import", "clip_gain", "fade_create",
    "insert_create", "insert_update", "insert_delete",
    "send_create", "send_update",
    "automation_set", "tempo_set", "marker_create",
    "midi_clip_create", "midi_note_create", "process_apply",
    "undo", "redo",
)

_TRACK_KINDS = ("audio", "aux", "master", "midi", "instrument", "vca",
                "folder")
_FADE_SHAPES = ("linear", "equal power", "s-curve", "exponential",
                "logarithmic")


class SoundcraftError(Exception):
    """Refus/échec typé, sans chemin serveur dans le message."""

    def __init__(self, code: str, message_fr: str):
        super().__init__(message_fr)
        self.code = code
        self.message_fr = message_fr


def _invalid(msg: str) -> SoundcraftError:
    return SoundcraftError("invalid_argument", msg)


def find_binary() -> Optional[Path]:
    """Binaire soundcraft-cli de l'hôte, jamais choisi par l'appelant."""
    env = os.environ.get("YOURCUT_SOUNDCRAFT_BIN")
    candidates: list[Path] = []
    if env:
        candidates.append(Path(env))
    repo = Path(__file__).resolve().parents[2]
    for profile in ("release", "debug"):
        candidates.append(repo / "craft" / "soundcraft" / "target"
                          / profile / "soundcraft-cli")
    candidates.append(Path("/usr/local/bin/soundcraft-cli"))
    found = shutil.which("soundcraft-cli")
    if found:
        candidates.append(Path(found))
    for cand in candidates:
        if cand.is_file() and os.access(cand, os.X_OK) \
                and not cand.is_symlink():
            return cand
    return None


def _binary() -> Path:
    binary = find_binary()
    if binary is None:
        raise SoundcraftError(
            "engine_unavailable",
            "Moteur SoundCraft absent sur cet appareil "
            "(soundcraft-cli introuvable) : édition audio pro "
            "indisponible ici, rien n'a été exécuté.")
    return binary


def _run_cli(args: Sequence[str], *, cwd: Path) -> str:
    env = {k: v for k, v in os.environ.items()
           if k in ("PATH", "HOME", "TMPDIR", "LANG", "LC_ALL")}
    try:
        proc = subprocess.run(
            [str(_binary()), *args], cwd=str(cwd), env=env,
            stdin=subprocess.DEVNULL, capture_output=True, text=True,
            timeout=_TIMEOUT_S, shell=False)
    except subprocess.TimeoutExpired:
        raise SoundcraftError(
            "engine_timeout",
            "SoundCraft n'a pas répondu dans le délai imparti.") from None
    except OSError as exc:
        raise SoundcraftError(
            "engine_unavailable",
            f"SoundCraft non lançable : {type(exc).__name__}.") from None
    if len(proc.stdout) > _MAX_OUTPUT:
        raise SoundcraftError("engine_output_too_large",
                              "Sortie SoundCraft trop volumineuse.")
    if proc.returncode != 0:
        detail = (proc.stderr or proc.stdout or "").strip()
        # Jamais de chemin serveur vers l'appelant.
        detail = re.sub(r"/[^\s'\"]+", "<confined>", detail)[:400]
        raise SoundcraftError(
            "engine_error",
            f"SoundCraft a refusé l'opération : {detail or 'erreur'}")
    return proc.stdout


def _parse_run_output(stdout: str) -> list[dict]:
    """Lignes ``id: {json}`` + inspect final éventuel (JSON seul)."""
    results: list[dict] = []
    for line in stdout.splitlines():
        line = line.strip()
        if not line:
            continue
        match = re.match(r"^([a-z0-9_.]+): ([\{\[].*[\}\]])$", line)
        if match:
            try:
                results.append({"command": match.group(1),
                                "result": json.loads(match.group(2))})
                continue
            except ValueError:
                pass
        if line.startswith("{"):
            try:
                results.append({"command": "_inspect",
                                "result": json.loads(line)})
            except ValueError:
                continue
    return results


def _session_path(bundle: Path) -> Path:
    return bundle / "audio" / "session.scraft"


def engine_info() -> dict:
    binary = find_binary()
    return {"engine": "soundcraft", "available": binary is not None,
            "binary_name": binary.name if binary else None}


def plugin_catalog(bundle: Path) -> dict:
    """32 plugins built-in + paramètres (engine.plugins)."""
    out = _run_cli(["run", "--cmd", "engine.plugins={}"],
                   cwd=bundle)
    parsed = _parse_run_output(out)
    plugins: Any = parsed[0]["result"] if parsed else []
    if isinstance(plugins, dict):
        plugins = plugins.get("plugins", plugins)
    return {"engine": "soundcraft", "plugins": plugins,
            "total": len(plugins) if isinstance(plugins, list) else None,
            "note_fr": "Plugins built-in SoundCraft (EQ, dynamics, "
                       "reverb, delay, modulation, harmonic, pitch, "
                       "instruments). Insérer via audio_session_update "
                       "op insert_create, régler via insert_update."}


def command_catalog(bundle: Path, query: str = "",
                    limit: int = 100) -> dict:
    """Catalogue moteur complet (lecture) + opérations typées offertes."""
    out = _run_cli(["commands", "--json"], cwd=bundle)
    try:
        commands = json.loads(out)
    except ValueError:
        commands = []
    if isinstance(commands, dict):
        commands = commands.get("commands", [])
    needle = query.strip().lower()
    filtered = [c for c in commands
                if not needle
                or needle in json.dumps(c, ensure_ascii=False).lower()]
    return {
        "engine": "soundcraft",
        "engine_commands_total": len(commands),
        "engine_commands": filtered[:limit],
        "truncated": len(filtered) > limit,
        "typed_operations": list(OPERATION_KINDS),
        "process_kinds": list(PROCESS_KINDS),
        "note_fr": "Catalogue moteur en lecture seule : l'exécution "
                   "passe par les opérations typées de "
                   "audio_session_update (allowlist), jamais par un "
                   "id de commande libre.",
    }


def create_session(bundle: Path, *, name: str, sample_rate: int,
                   bit_depth: int, replace: bool) -> dict:
    session = _session_path(bundle)
    if session.is_file() and not replace:
        raise SoundcraftError(
            "session_exists",
            "Une session audio existe déjà dans ce projet : "
            "replace=true requis pour la recréer (perte de la "
            "session actuelle).")
    session.parent.mkdir(parents=True, exist_ok=True)
    params = {"name": name, "sample_rate": sample_rate,
              "bit_depth": bit_depth}
    out = _run_cli(
        ["run", "--cmd", "session.new=" + json.dumps(params),
         "--save", str(session), "--inspect", "--compact"],
        cwd=bundle)
    return {"session": _summarize(out, bundle),
            "message_fr": "Session SoundCraft créée dans le projet. "
                          "Ajouter pistes/clips/plugins via "
                          "audio_session_update, exporter via "
                          "audio_bounce_create."}


def inspect_session(bundle: Path) -> dict:
    session = _session_path(bundle)
    if not session.is_file():
        return {"exists": False,
                "message_fr": "Aucune session audio dans ce projet : "
                              "créer avec audio_session_create."}
    out = _run_cli(["run", "--in", str(session),
                    "--inspect", "--compact"], cwd=bundle)
    return {"exists": True, "session": _summarize(out, bundle)}


def _summarize(stdout: str, bundle: Path) -> dict:
    parsed = _parse_run_output(stdout)
    inspect = next((p["result"] for p in reversed(parsed)
                    if p["command"] == "_inspect"), {})
    tracks = []
    for track in inspect.get("tracks", []) if isinstance(
            inspect, dict) else []:
        if not isinstance(track, dict):
            continue
        tracks.append({
            "id": track.get("id"), "name": track.get("name"),
            "kind": track.get("kind"), "format": track.get("format"),
            "volume_db": track.get("volume_db"),
            "pan": track.get("pan"), "mute": track.get("mute"),
            "solo": track.get("solo"),
            "clips": [{
                "id": c.get("id"), "name": c.get("name"),
                "start": c.get("start"), "length": c.get("length"),
            } for c in track.get("clips", []) if isinstance(c, dict)],
            "inserts": track.get("inserts", []),
            "sends": track.get("sends", []),
        })
    return {
        "name": inspect.get("name") if isinstance(inspect, dict) else None,
        "sample_rate": inspect.get("sample_rate")
        if isinstance(inspect, dict) else None,
        "bit_depth": inspect.get("bit_depth")
        if isinstance(inspect, dict) else None,
        "tempo": inspect.get("tempo") if isinstance(inspect, dict) else None,
        "length_samples": inspect.get("length_samples")
        if isinstance(inspect, dict) else None,
        "tracks": tracks,
        "markers": inspect.get("markers", [])
        if isinstance(inspect, dict) else [],
    }


# -- validation des opérations typées -------------------------------------

def _num(op: Mapping, key: str, lo: float, hi: float,
         *, required: bool = False) -> Optional[float]:
    value = op.get(key)
    if value is None:
        if required:
            raise _invalid(f"op {op.get('kind')}.{key} requis")
        return None
    if isinstance(value, bool) or not isinstance(value, (int, float)) \
            or not math.isfinite(value) or not lo <= value <= hi:
        raise _invalid(f"op {op.get('kind')}.{key} hors bornes "
                       f"[{lo}, {hi}]")
    return value


def _int(op: Mapping, key: str, lo: int, hi: int,
         *, required: bool = False) -> Optional[int]:
    value = _num(op, key, lo, hi, required=required)
    if value is None:
        return None
    if int(value) != value:
        raise _invalid(f"op {op.get('kind')}.{key} : entier requis")
    return int(value)


def _str(op: Mapping, key: str, *, required: bool = False,
         max_len: int = 128) -> Optional[str]:
    value = op.get(key)
    if value is None:
        if required:
            raise _invalid(f"op {op.get('kind')}.{key} requis")
        return None
    if not isinstance(value, str) or not value.strip() \
            or len(value) > max_len:
        raise _invalid(f"op {op.get('kind')}.{key} : chaîne requise")
    return value


def _params_obj(op: Mapping, key: str = "params") -> dict:
    value = op.get(key) or {}
    if not isinstance(value, Mapping) or len(value) > 64:
        raise _invalid(f"op {op.get('kind')}.{key} : objet requis")
    clean = {}
    for k, v in value.items():
        if not isinstance(k, str) or not re.fullmatch(
                r"[a-z][a-z0-9_]*", k):
            raise _invalid(f"paramètre plugin invalide : {k!r}")
        if isinstance(v, bool) or not isinstance(v, (int, float)) \
                or not math.isfinite(v):
            raise _invalid(f"paramètre {k} : nombre fini requis")
        clean[k] = v
    return clean


def _translate(op: Mapping, asset_paths: Mapping[str, Path]) -> tuple:
    """Op typée -> (commande moteur allowlistée, params JSON)."""
    kind = op.get("kind")
    if kind not in OPERATION_KINDS:
        raise _invalid(f"opération inconnue : {kind!r} "
                       f"(catalogue : {', '.join(OPERATION_KINDS)})")
    if kind == "track_create":
        track_kind = _str(op, "track_kind", required=True)
        if track_kind not in _TRACK_KINDS:
            raise _invalid(f"track_kind hors catalogue : {track_kind}")
        params: dict[str, Any] = {"kind": track_kind}
        if op.get("name"):
            params["name"] = _str(op, "name")
        fmt = op.get("format")
        if fmt is not None:
            if fmt not in ("mono", "stereo"):
                raise _invalid("format : mono|stereo")
            params["format"] = fmt
        if op.get("instrument"):
            params["instrument"] = _str(op, "instrument")
        return "track.new", params
    if kind == "track_mix":
        # Une op = un réglage ; volume/pan/mute/solo combinables ici
        # en plusieurs commandes via apply_operations (liste).
        raise _invalid("track_mix interne")  # géré en amont
    if kind == "track_input":
        return "track.input", {
            "tracks": [_int(op, "track_id", 1, 10 ** 6, required=True)],
            "input": _str(op, "input", required=True)}
    if kind == "bus_create":
        params = {"name": _str(op, "name", required=True)}
        if op.get("format") in ("mono", "stereo"):
            params["format"] = op["format"]
        return "mix.new_bus", params
    if kind == "clip_import":
        asset_id = _str(op, "asset_id", required=True)
        path = asset_paths.get(asset_id)
        if path is None:
            raise _invalid(f"clip_import : asset inconnu {asset_id}")
        params = {"path": str(path), "new_tracks": False,
                  "track": _int(op, "track_id", 1, 10 ** 6,
                                required=True)}
        at = _num(op, "at_s", 0, 86400)
        if at is not None:
            params["at"] = at
        return "file.import_audio", params
    if kind == "clip_gain":
        return "clip.gain", {
            "clips": [_int(op, "clip_id", 1, 10 ** 6, required=True)],
            "db": _num(op, "gain_db", -60, 36, required=True)}
    if kind == "fade_create":
        side = _str(op, "side", required=True)
        if side not in ("in", "out"):
            raise _invalid("fade side : in|out")
        shape = op.get("shape") or "equal power"
        if shape not in _FADE_SHAPES:
            raise _invalid(f"fade shape hors catalogue : {shape}")
        return "edit.fades_create", {
            "clip": _int(op, "clip_id", 1, 10 ** 6, required=True),
            "side": side,
            "length": _int(op, "length_samples", 1, 48000 * 60,
                           required=True),
            "shape": shape}
    if kind == "insert_create":
        params = {"track": _int(op, "track_id", 1, 10 ** 6,
                                required=True),
                  "slot": _int(op, "slot", 0, 9) or 0,
                  "plugin": _str(op, "plugin_id", required=True)}
        plugin_params = _params_obj(op)
        if plugin_params:
            params["params"] = plugin_params
        return "mix.insert", params
    if kind == "insert_update":
        params = {"track": _int(op, "track_id", 1, 10 ** 6,
                                required=True),
                  "slot": _int(op, "slot", 0, 9, required=True),
                  "params": _params_obj(op)}
        if not params["params"]:
            raise _invalid("insert_update : params vide")
        return "mix.insert_params", params
    if kind == "insert_delete":
        return "mix.insert_remove", {
            "track": _int(op, "track_id", 1, 10 ** 6, required=True),
            "slot": _int(op, "slot", 0, 9, required=True)}
    if kind == "send_create":
        return "mix.send", {
            "track": _int(op, "track_id", 1, 10 ** 6, required=True),
            "slot": _int(op, "slot", 0, 9) or 0,
            "bus": _str(op, "bus", required=True),
            "level_db": _num(op, "level_db", -144, 12) or -12.0,
            "pre_fader": bool(op.get("pre_fader"))}
    if kind == "send_update":
        return "mix.send_level", {
            "track": _int(op, "track_id", 1, 10 ** 6, required=True),
            "slot": _int(op, "slot", 0, 9, required=True),
            "level_db": _num(op, "level_db", -144, 12, required=True)}
    if kind == "automation_set":
        param = _str(op, "param", required=True)
        if param not in ("volume", "pan", "mute", "send_a_level") \
                and not re.fullmatch(r"plugin:[a-j]:[a-z0-9_]+", param):
            raise _invalid(f"automation param hors catalogue : {param}")
        return "automation.set_point", {
            "track": _int(op, "track_id", 1, 10 ** 6, required=True),
            "param": param,
            "at": _int(op, "at_samples", 0, 48000 * 86400,
                       required=True),
            "value": _num(op, "value", -144, 1000, required=True)}
    if kind == "tempo_set":
        return "event.tempo", {
            "bpm": _num(op, "bpm", 20, 400, required=True),
            "at": _num(op, "at_s", 0, 86400) or 0}
    if kind == "marker_create":
        return "markers.add", {
            "name": _str(op, "name", required=True),
            "at": _num(op, "at_s", 0, 86400) or 0}
    if kind == "midi_clip_create":
        return "midi.new_clip", {
            "track": _int(op, "track_id", 1, 10 ** 6, required=True),
            "start": _int(op, "start_samples", 0, 48000 * 86400) or 0,
            "length": _int(op, "length_samples", 1, 48000 * 3600,
                           required=True)}
    if kind == "midi_note_create":
        return "midi.note_add", {
            "clip": _int(op, "clip_id", 1, 10 ** 6, required=True),
            "pitch": _int(op, "pitch", 0, 127, required=True),
            "start_ticks": _int(op, "start_ticks", 0, 10 ** 7,
                                required=True),
            "length_ticks": _int(op, "length_ticks", 1, 10 ** 6) or 480,
            "velocity": _int(op, "velocity", 1, 127) or 100,
            "channel": _int(op, "channel", 0, 15) or 0}
    if kind == "process_apply":
        process = _str(op, "process", required=True)
        # Plugin built-in ou processus AudioSuite fermé ; le moteur
        # valide le plugin, les params inconnus sont refusés ici
        # seulement en forme (clés/nombres), jamais de chemin.
        if not re.fullmatch(r"[a-z][a-z0-9_]*", process):
            raise _invalid(f"process invalide : {process}")
        return "audiosuite.process", {
            "process": process,
            "clips": [_int(op, "clip_id", 1, 10 ** 6, required=True)],
            "params": _params_obj(op)}
    if kind in ("undo", "redo"):
        return f"edit.{kind}", {}
    raise _invalid(f"opération non traduite : {kind}")


def _expand(op: Mapping, asset_paths: Mapping[str, Path]) -> list:
    """track_mix se déplie en volume/pan/mute/solo (commandes réelles)."""
    if op.get("kind") != "track_mix":
        return [_translate(op, asset_paths)]
    track = _int(op, "track_id", 1, 10 ** 6, required=True)
    commands = []
    if op.get("volume_db") is not None:
        commands.append(("mix.volume", {
            "tracks": [track],
            "db": _num(op, "volume_db", -144, 12, required=True)}))
    if op.get("pan") is not None:
        pan = _num(op, "pan", -1, 1, required=True)
        # Stéréo : index obligatoire (0=L, 1=R) — pan symétrique.
        commands.append(("mix.pan", {"tracks": [track], "pan": pan,
                                     "index": 0}))
        commands.append(("mix.pan", {"tracks": [track], "pan": pan,
                                     "index": 1}))
    if op.get("mute") is not None:
        if not isinstance(op["mute"], bool):
            raise _invalid("track_mix.mute : booléen requis")
        commands.append(("mix.mute", {"tracks": [track],
                                      "value": op["mute"]}))
    if op.get("solo") is not None:
        if not isinstance(op["solo"], bool):
            raise _invalid("track_mix.solo : booléen requis")
        commands.append(("mix.solo", {"tracks": [track],
                                      "value": op["solo"]}))
    if not commands:
        raise _invalid("track_mix : aucun réglage "
                       "(volume_db/pan/mute/solo)")
    return commands


def validate_operations(operations: Any) -> list:
    if not isinstance(operations, list) or not operations \
            or len(operations) > 200:
        raise _invalid("operations : liste de 1 à 200 opérations "
                       "typées requise")
    for op in operations:
        if not isinstance(op, Mapping):
            raise _invalid("operations : chaque opération est un objet")
        # Validation de forme sans assets (clip_import revérifié à
        # l'exécution avec les chemins résolus du bundle).
        _expand(op, {op.get("asset_id"): Path("/confined")}
                if op.get("kind") == "clip_import" else {})
    return operations


def apply_operations(bundle: Path, operations: Sequence[Mapping],
                     asset_paths: Mapping[str, Path]) -> dict:
    session = _session_path(bundle)
    if not session.is_file():
        raise SoundcraftError(
            "session_not_found",
            "Aucune session audio : créer d'abord avec "
            "audio_session_create.")
    commands: list[tuple] = []
    for op in operations:
        commands.extend(_expand(op, asset_paths))
    args = ["run", "--in", str(session)]
    for command_id, params in commands:
        args += ["--cmd", f"{command_id}={json.dumps(params)}"]
    args += ["--save", str(session), "--in-place",
             "--inspect", "--compact"]
    out = _run_cli(args, cwd=bundle)
    parsed = [p for p in _parse_run_output(out)
              if p["command"] != "_inspect"]
    return {
        "operations_applied": len(operations),
        "engine_commands": parsed,
        "session": _summarize(out, bundle),
        "message_fr": "Lot SoundCraft appliqué et session sauvée. "
                      "Exporter le mix avec audio_bounce_create.",
    }


def bounce(bundle: Path, *, mode: str, fmt: str, bit_depth: Any,
           loudness_preset: Optional[str], normalize: bool,
           start_s: Optional[float], end_s: Optional[float],
           work_dir: Path) -> dict:
    """Bounce mix ou stems dans work_dir (publication par l'appelant)."""
    session = _session_path(bundle)
    if not session.is_file():
        raise SoundcraftError(
            "session_not_found",
            "Aucune session audio : créer d'abord avec "
            "audio_session_create.")
    work_dir.mkdir(parents=True, exist_ok=True)
    if mode == "stems":
        params: dict[str, Any] = {"dir": str(work_dir), "format": fmt,
                                  "bit_depth": bit_depth}
        command = "file.bounce_stems"
    else:
        params = {"path": str(work_dir / f"bounce.{fmt}"),
                  "format": fmt, "bit_depth": bit_depth,
                  "normalize": normalize}
        if loudness_preset:
            params["loudness_preset"] = loudness_preset
        command = "file.bounce_mix"
    if start_s is not None:
        params["start"] = start_s
    if end_s is not None:
        params["end"] = end_s
    out = _run_cli(["run", "--in", str(session), "--cmd",
                    f"{command}={json.dumps(params)}"], cwd=bundle)
    parsed = _parse_run_output(out)
    result = parsed[0]["result"] if parsed else {}
    files = sorted(p for p in work_dir.iterdir()
                   if p.is_file() and p.stat().st_size > 0)
    if not files:
        raise SoundcraftError(
            "engine_error",
            "Bounce SoundCraft sans fichier produit : rien publié.")
    result = {k: v for k, v in result.items() if k not in ("path", "files", "dir")}
    return {"result": result, "files": files}
