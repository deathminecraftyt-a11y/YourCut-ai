"""SoundCraft session/pistes/clips — couche typée corrigée (vague 2, agent 01).

Module **disjoint** : il ne modifie ni ``soundcraft_tools.py`` ni le
registre/scopes/serveur/manifeste. L'intégrateur peut brancher
``apply_operations_v2`` / ``inspect_session_v2`` / ``create_session_v2``
/ ``bounce_v2`` à la place des fonctions homonymes de
``soundcraft_tools`` (mêmes conventions : bundle confiné, asset_id
résolu par l'appelant, aucune commande moteur libre, aucun chemin
fourni par l'appelant).

Corrige les défauts prouvés du rapport
``docs/catalogue/agents-20261223/agent-01-soundcraft-session.md`` :

1. Positions : le moteur lit un nombre brut comme des **samples**
   (``position_param``, ``crates/engine/src/cmd.rs``) ; les secondes
   passent en ``{"seconds": x}`` (clip_import, tempo, marqueur,
   bounce, automation, MIDI, move/trim/split).
2. Pan : mono = un seul panner (index 0) ; stéréo = balance à largeur
   préservée (``pan=-0.5`` -> ``[-1.0, 0.5]``, ``pan=0`` -> ``[-1, 1]``)
   ou ``pan_left``/``pan_right`` explicites. Le format réel est lu
   dans l'inspect de la session avant expansion.
3. ``or <défaut>`` supprimés : ``level_db=0``, ``slot=0``, ``at_s=0``,
   ``channel=0`` etc. sont honorés (tests ``is not None``).
4. ``undo``/``redo`` retirés des opérations : la pile moteur est en
   mémoire d'un processus CLI, un undo entre lots échoue toujours.
   À la place : snapshot avant ``replace`` (``audio/history/``) et
   ``session_revision`` (sha256 du ``.scraft``).
5. Nom de session : le moteur renomme la session d'après le stem du
   fichier à la sauvegarde (``session.scraft`` -> ``"session"``) ;
   le nom demandé est conservé en sidecar ``audio/session.meta.json``
   et relu comme ``display_name``. ``bit_depth`` normalisé en entier
   (``"Int24"`` -> ``24``).
6. Validation avant exécution contre le catalogue réel : plugin,
   processus AudioSuite, instrument et paramètres plugin (id +
   bornes min/max du catalogue) ; ``track_input``/``track_output``/
   send limités à ``none``/``main``/bus **existant** (ou créé plus tôt
   dans le même lot) — le moteur créerait sinon un bus au nom libre
   (prouvé : ``input="Microphone USB"`` crée un bus de ce nom).
7. ``send_update`` : le moteur attend ``db`` (pas ``level_db``, qui
   était silencieusement ignoré — prouvé) ; pan/mute/pre_fader ajoutés.

Opérations ajoutées (toutes vérifiées sur le moteur réel, voir le
rapport vague2) : ``clip_move`` (to_s/by_s/track_id/copy),
``clip_trim``, ``clip_split``, ``clip_delete``, ``clip_mute``
(idempotent : l'engine toggle, on ne bascule que si nécessaire),
``clip_duplicate`` (count, copies contiguës), ``clip_rename``,
``clip_loop``, ``fade_delete``, ``track_rename``, ``track_delete``,
``track_duplicate``, ``track_move``, ``track_output``,
``send_delete``, ``insert_bypass``.

Garde-fous d'édition : un déplacement/duplication/loop dont la
destination recouvre un clip existant de la piste cible est refusé
avant exécution (le moteur écraserait le clip recouvert — prouvé) ;
un ``clip_split`` hors de tout clip est refusé (le moteur répondrait
``separated: 0`` en silence). Limite assumée : pas de référence
intra-lot aux IDs créés par le même lot (piste/clip créés puis
utilisés dans le lot) — seuls les bus créés dans le lot sont
référençables par nom ; le reste exige un lot suivant après relecture.
"""
from __future__ import annotations

import hashlib
import json
import math
import re
import shutil
from pathlib import Path
from typing import Any, Mapping, Optional, Sequence

from .soundcraft_tools import (
    PROCESS_KINDS, SoundcraftError, _int, _invalid, _num,
    _params_obj, _parse_run_output, _run_cli, _session_path, _str,
    find_binary,
)

__all__ = [
    "OPERATION_KINDS_V2", "SessionContext", "normalize_bit_depth",
    "summarize_session", "session_revision", "inspect_session_v2",
    "create_session_v2", "load_validation_context",
    "validate_operations_v2", "expand_operations", "apply_operations_v2",
    "bounce_v2", "pan_commands",
]

_TRACK_KINDS = ("audio", "aux", "master", "midi", "instrument", "vca",
                "folder")
_FADE_SHAPES = ("linear", "equal power", "s-curve", "exponential",
                "logarithmic")
_MAX_S = 86400.0

OPERATION_KINDS_V2 = (
    # existantes, corrigées (undo/redo retirés, voir docstring)
    "track_create", "track_mix", "track_input", "bus_create",
    "clip_import", "clip_gain", "fade_create",
    "insert_create", "insert_update", "insert_delete",
    "send_create", "send_update",
    "automation_set", "tempo_set", "marker_create",
    "midi_clip_create", "midi_note_create", "process_apply",
    # nouvelles : pistes
    "track_rename", "track_delete", "track_duplicate", "track_move",
    "track_output", "send_delete", "insert_bypass",
    # nouvelles : clips
    "clip_move", "clip_trim", "clip_split", "clip_delete",
    "clip_mute", "clip_duplicate", "clip_rename", "clip_loop",
    "fade_delete",
)


def _seconds(value: float) -> dict:
    return {"seconds": value}


def normalize_bit_depth(value: Any) -> Optional[int]:
    """``"Int24"``/``"Float32"``/24 -> 24/32/24 ; inconnu -> None."""
    if isinstance(value, bool):
        return None
    if isinstance(value, int):
        return value
    if isinstance(value, str):
        match = re.search(r"(\d+)", value)
        if match:
            return int(match.group(1))
    return None


def session_revision(bundle: Path) -> Optional[str]:
    """sha256 du fichier de session (None si absente)."""
    session = _session_path(bundle)
    if not session.is_file():
        return None
    return hashlib.sha256(session.read_bytes()).hexdigest()


def _route(value: Any, bus_names: Mapping[int, str]) -> Any:
    """Route inspect -> forme lisible par une IA (bus résolu par nom)."""
    if value is None or value == "None":
        return {"kind": "none"}
    if value == "Main":
        return {"kind": "main"}
    if isinstance(value, Mapping):
        if "Bus" in value:
            bus_id = value["Bus"]
            return {"kind": "bus", "id": bus_id,
                    "name": bus_names.get(bus_id)}
        if "Hardware" in value:
            return {"kind": "hardware", "name": value["Hardware"]}
    return value


def summarize_session(inspect: Mapping, *, detail: str = "summary",
                      revision: Optional[str] = None,
                      display_name: Optional[str] = None) -> dict:
    """Résumé riche : tout ce qu'une IA doit vérifier après un lot."""
    if detail not in ("summary", "full"):
        raise _invalid("detail : summary|full")
    bus_names = {b.get("id"): b.get("name")
                 for b in inspect.get("busses", [])
                 if isinstance(b, Mapping)}
    tracks = []
    for track in inspect.get("tracks", []):
        if not isinstance(track, Mapping):
            continue
        clips = [{
            "id": c.get("id"), "name": c.get("name"),
            "start": c.get("start"), "end": c.get("end"),
            "length": c.get("length"),
            "start_time": c.get("start_time"),
            "gain_db": c.get("gain_db"), "muted": c.get("muted"),
            "fade_in": c.get("fade_in"), "fade_out": c.get("fade_out"),
            "locked": c.get("locked"), "source": c.get("source"),
            "offset": c.get("offset"),
        } for c in track.get("clips", []) if isinstance(c, Mapping)]
        inserts = []
        for ins in track.get("inserts", []):
            if not isinstance(ins, Mapping):
                continue
            entry = {"slot": ins.get("slot"), "plugin": ins.get("plugin"),
                     "bypass": ins.get("bypass")}
            if detail == "full":
                entry["params"] = ins.get("params")
            inserts.append(entry)
        sends = [{
            "slot": s.get("slot"), "level_db": s.get("level_db"),
            "pan": s.get("pan"), "mute": s.get("mute"),
            "pre_fader": s.get("pre_fader"),
            "target": _route(s.get("target"), bus_names),
        } for s in track.get("sends", []) if isinstance(s, Mapping)]
        tracks.append({
            "id": track.get("id"), "name": track.get("name"),
            "kind": track.get("kind"), "format": track.get("format"),
            "volume_db": track.get("volume_db"), "pan": track.get("pan"),
            "mute": track.get("mute"), "solo": track.get("solo"),
            "input": _route(track.get("input"), bus_names),
            "output": _route(track.get("output"), bus_names),
            "automation_mode": track.get("automation_mode"),
            "record_arm": track.get("record_arm"),
            "hidden": track.get("hidden"),
            "inactive": track.get("inactive"),
            "playlist": track.get("playlist"),
            "playlists": track.get("playlists"),
            "automation": track.get("automation", []),
            "clips": clips, "inserts": inserts, "sends": sends,
        })
    summary = {
        "name": inspect.get("name"),
        "display_name": display_name,
        "sample_rate": inspect.get("sample_rate"),
        "bit_depth": normalize_bit_depth(inspect.get("bit_depth")),
        "tempo": inspect.get("tempo"),
        "meter": inspect.get("meter"),
        "frame_rate": inspect.get("frame_rate"),
        "main_format": inspect.get("main_format"),
        "length_samples": inspect.get("length_samples"),
        "busses": inspect.get("busses", []),
        "groups": inspect.get("groups", []),
        "sources": inspect.get("sources", []),
        "tracks": tracks,
        "markers": inspect.get("markers", []),
        "session_revision": revision,
    }
    return summary


def _meta_path(bundle: Path) -> Path:
    return bundle / "audio" / "session.meta.json"


def _display_name(bundle: Path) -> Optional[str]:
    meta = _meta_path(bundle)
    if meta.is_file():
        try:
            data = json.loads(meta.read_text(encoding="utf-8"))
            name = data.get("display_name")
            return name if isinstance(name, str) and name else None
        except (ValueError, OSError):
            return None
    return None


def _inspect_raw(bundle: Path, detail: str = "full") -> dict:
    session = _session_path(bundle)
    out = _run_cli(
        ["run", "--in", str(session), "--cmd",
         "session.inspect=" + json.dumps({"detail": detail})],
        cwd=bundle)
    parsed = _parse_run_output(out)
    for entry in parsed:
        if entry["command"] == "session.inspect" \
                and isinstance(entry["result"], Mapping):
            return dict(entry["result"])
    raise SoundcraftError("engine_error",
                          "Inspect SoundCraft illisible.")


def inspect_session_v2(bundle: Path, *, detail: str = "full",
                       track_id: Optional[int] = None,
                       clip_id: Optional[int] = None) -> dict:
    session = _session_path(bundle)
    if not session.is_file():
        return {"exists": False,
                "message_fr": "Aucune session audio dans ce projet : "
                              "créer avec audio_session_create."}
    raw = _inspect_raw(bundle, detail)
    summary = summarize_session(
        raw, detail=detail, revision=session_revision(bundle),
        display_name=_display_name(bundle))
    if track_id is not None:
        summary["tracks"] = [t for t in summary["tracks"]
                             if t["id"] == track_id]
        if not summary["tracks"]:
            raise _invalid(f"piste inconnue : {track_id}")
    if clip_id is not None:
        found = [c for t in summary["tracks"] for c in t["clips"]
                 if c["id"] == clip_id]
        if not found:
            raise _invalid(f"clip inconnu : {clip_id}")
        summary["clip"] = found[0]
    return {"exists": True, "session": summary}


def create_session_v2(bundle: Path, *, name: str, sample_rate: int,
                      bit_depth: int, replace: bool) -> dict:
    session = _session_path(bundle)
    snapshot = None
    if session.is_file():
        if not replace:
            raise SoundcraftError(
                "session_exists",
                "Une session audio existe déjà dans ce projet : "
                "replace=true requis pour la recréer (un snapshot "
                "sera conservé dans audio/history/).")
        history = bundle / "audio" / "history"
        history.mkdir(parents=True, exist_ok=True)
        revision = session_revision(bundle) or "inconnue"
        snapshot_path = history / f"session-{revision[:12]}.scraft"
        if not snapshot_path.is_file():
            shutil.copyfile(session, snapshot_path)
        snapshot = f"audio/history/{snapshot_path.name}"
    session.parent.mkdir(parents=True, exist_ok=True)
    params = {"name": name, "sample_rate": sample_rate,
              "bit_depth": bit_depth}
    _run_cli(["run", "--cmd", "session.new=" + json.dumps(params),
              "--save", str(session)], cwd=bundle)
    _meta_path(bundle).write_text(
        json.dumps({"display_name": name}, ensure_ascii=False),
        encoding="utf-8")
    result = inspect_session_v2(bundle)
    return {"session": result["session"], "snapshot": snapshot,
            "message_fr": "Session SoundCraft créée dans le projet. "
                          "Ajouter pistes/clips/plugins via "
                          "audio_session_update, exporter via "
                          "audio_bounce_create."}


class SessionContext:
    """État réel de la session + catalogue, pour valider/expanser.

    Mutable pendant l'expansion d'un lot : bus créés dans le lot,
    état mute des clips, suppressions — pour que les ops suivantes
    du même lot soient jugées sur l'état résultant.
    """

    def __init__(self, inspect: Optional[Mapping] = None,
                 plugins: Optional[Sequence[Mapping]] = None):
        self.inspect = dict(inspect or {})
        self.sample_rate = self.inspect.get("sample_rate") or 48000
        self.tracks: dict[int, dict] = {}
        self.clips: dict[int, tuple[int, dict]] = {}
        for track in self.inspect.get("tracks", []):
            if not isinstance(track, Mapping):
                continue
            track = dict(track)
            self.tracks[track.get("id")] = track
            for clip in track.get("clips", []):
                if isinstance(clip, Mapping):
                    self.clips[clip.get("id")] = (track.get("id"),
                                                   dict(clip))
        self.bus_names = {b.get("name") for b in
                          self.inspect.get("busses", [])
                          if isinstance(b, Mapping)}
        self.plugins: Optional[dict[str, dict]] = None
        if plugins is not None:
            self.plugins = {p["id"]: p for p in plugins
                            if isinstance(p, Mapping) and "id" in p}

    def track(self, track_id: int) -> Optional[dict]:
        return self.tracks.get(track_id)

    def clip(self, clip_id: int) -> Optional[tuple[int, dict]]:
        return self.clips.get(clip_id)


def load_validation_context(bundle: Path) -> SessionContext:
    """Catalogue plugins réel + inspect réel (pour l'approbation)."""
    out = _run_cli(["run", "--cmd", "engine.plugins={}"], cwd=bundle)
    parsed = _parse_run_output(out)
    plugins: Any = parsed[0]["result"] if parsed else []
    if isinstance(plugins, Mapping):
        plugins = plugins.get("plugins", [])
    inspect = _inspect_raw(bundle, "full") \
        if _session_path(bundle).is_file() else {}
    return SessionContext(inspect, plugins if isinstance(plugins, list)
                          else [])


# -- validation catalogue / routage ----------------------------------------

def _check_plugin_params(ctx: SessionContext, plugin_id: str,
                         params: Mapping) -> None:
    if ctx.plugins is None:
        return
    plugin = ctx.plugins.get(plugin_id)
    if plugin is None:
        raise _invalid(f"plugin inconnu au catalogue : {plugin_id}")
    specs = {p["id"]: p for p in plugin.get("params", [])
             if isinstance(p, Mapping) and "id" in p}
    for key, value in params.items():
        spec = specs.get(key)
        if spec is None:
            raise _invalid(
                f"paramètre inconnu pour {plugin_id} : {key}")
        lo, hi = spec.get("min"), spec.get("max")
        if lo is not None and value < lo or hi is not None and value > hi:
            raise _invalid(
                f"paramètre {plugin_id}.{key}={value} hors bornes "
                f"catalogue [{lo}, {hi}]")


def _check_route(ctx: Optional[SessionContext], value: str, *,
                 allow_main: bool, field: str) -> str:
    lowered = value.strip().lower()
    if lowered == "none":
        return "none"
    if allow_main and lowered == "main":
        return "main"
    if ctx is not None and value not in ctx.bus_names:
        raise _invalid(
            f"{field} : {value!r} n'est pas un bus existant "
            f"(bus connus : {sorted(ctx.bus_names) or 'aucun'} ; "
            "le routage matériel libre est refusé)")
    return value


def _bool(op: Mapping, key: str, *, required: bool = False
          ) -> Optional[bool]:
    value = op.get(key)
    if value is None:
        if required:
            raise _invalid(f"op {op.get('kind')}.{key} requis")
        return None
    if not isinstance(value, bool):
        raise _invalid(f"op {op.get('kind')}.{key} : booléen requis")
    return value


def _slot(op: Mapping, *, required: bool = False) -> int:
    value = _int(op, "slot", 0, 9, required=required)
    return 0 if value is None else value


def pan_commands(track_id: int, fmt: Optional[str], *,
                 pan: Optional[float] = None,
                 pan_left: Optional[float] = None,
                 pan_right: Optional[float] = None) -> list:
    """Pan typé -> commandes mix.pan selon le format réel de la piste."""
    if pan_left is not None or pan_right is not None:
        if pan is not None:
            raise _invalid("track_mix : pan ou pan_left/pan_right, "
                           "pas les deux")
        if fmt is not None and fmt.lower() == "mono" \
                and pan_right is not None:
            raise _invalid("track_mix : piste mono, pan_right "
                           "impossible (utiliser pan)")
        commands = []
        if pan_left is not None:
            commands.append(("mix.pan", {"tracks": [track_id],
                                         "pan": pan_left, "index": 0}))
        if pan_right is not None:
            commands.append(("mix.pan", {"tracks": [track_id],
                                         "pan": pan_right, "index": 1}))
        return commands
    if pan is None:
        return []
    if fmt is not None and fmt.lower() == "mono":
        return [("mix.pan", {"tracks": [track_id], "pan": pan,
                             "index": 0})]
    # Stéréo (ou format inconnu en validation de forme) : balance à
    # largeur préservée depuis la position par défaut [-1, +1].
    left = max(-1.0, min(1.0, -1.0 + pan))
    right = max(-1.0, min(1.0, 1.0 + pan))
    return [("mix.pan", {"tracks": [track_id], "pan": left, "index": 0}),
            ("mix.pan", {"tracks": [track_id], "pan": right, "index": 1})]


def _check_overlap(ctx: SessionContext, track_id: int, start: float,
                   end: float, *, ignore_clip: Optional[int] = None,
                   what: str = "destination") -> None:
    """Refuse d'écraser un clip existant (le moteur le ferait)."""
    for clip_id, (clip_track, clip) in ctx.clips.items():
        if clip_track != track_id or clip_id == ignore_clip:
            continue
        c_start, c_end = clip.get("start"), clip.get("end")
        if c_start is None or c_end is None:
            continue
        if start < c_end and c_start < end:
            raise _invalid(
                f"{what} [{start}, {end}) recouvre le clip "
                f"{clip_id} [{c_start}, {c_end}) sur la piste "
                f"{track_id} : refusé pour ne pas l'écraser")


# -- expansion des opérations ----------------------------------------------

def _expand_one(op: Mapping, asset_paths: Mapping[str, Path],
                ctx: Optional[SessionContext]) -> list:
    kind = op.get("kind")
    if kind in ("undo", "redo"):
        raise _invalid(
            f"op {kind} retirée : la pile undo du moteur ne survit "
            "pas entre deux lots (processus CLI distincts) ; utiliser "
            "le snapshot audio/history/ ou réémettre l'opération "
            "inverse")
    if kind not in OPERATION_KINDS_V2:
        raise _invalid(f"opération inconnue : {kind!r} "
                       f"(catalogue : {', '.join(OPERATION_KINDS_V2)})")
    sr = ctx.sample_rate if ctx else 48000

    if kind == "track_create":
        track_kind = _str(op, "track_kind", required=True)
        if track_kind not in _TRACK_KINDS:
            raise _invalid(f"track_kind hors catalogue : {track_kind}")
        params: dict[str, Any] = {"kind": track_kind}
        if op.get("name") is not None:
            params["name"] = _str(op, "name")
        fmt = op.get("format")
        if fmt is not None:
            if fmt not in ("mono", "stereo"):
                raise _invalid("format : mono|stereo")
            params["format"] = fmt
        if op.get("instrument") is not None:
            instrument = _str(op, "instrument")
            if ctx is not None and ctx.plugins is not None:
                plugin = ctx.plugins.get(instrument)
                if plugin is None or not plugin.get("instrument"):
                    raise _invalid(
                        f"instrument inconnu au catalogue : {instrument}")
            params["instrument"] = instrument
        return [("track.new", params)]

    if kind == "track_mix":
        track_id = _int(op, "track_id", 1, 10 ** 6, required=True)
        commands = []
        if op.get("volume_db") is not None:
            commands.append(("mix.volume", {
                "tracks": [track_id],
                "db": _num(op, "volume_db", -144, 12, required=True)}))
        fmt = None
        if ctx is not None:
            track = ctx.track(track_id)
            fmt = track.get("format") if track else None
        commands += pan_commands(
            track_id, fmt,
            pan=_num(op, "pan", -1, 1),
            pan_left=_num(op, "pan_left", -1, 1),
            pan_right=_num(op, "pan_right", -1, 1))
        for field, command in (("mute", "mix.mute"),
                               ("solo", "mix.solo")):
            value = _bool(op, field)
            if value is not None:
                commands.append((command, {"tracks": [track_id],
                                           "value": value}))
        if not commands:
            raise _invalid("track_mix : aucun réglage "
                           "(volume_db/pan/pan_left/pan_right/"
                           "mute/solo)")
        return commands

    if kind == "track_input":
        value = _str(op, "input", required=True)
        return [("track.input", {
            "tracks": [_int(op, "track_id", 1, 10 ** 6, required=True)],
            "input": _check_route(ctx, value, allow_main=False,
                                  field="track_input.input")})]

    if kind == "track_output":
        value = _str(op, "output", required=True)
        return [("track.output", {
            "tracks": [_int(op, "track_id", 1, 10 ** 6, required=True)],
            "output": _check_route(ctx, value, allow_main=True,
                                   field="track_output.output")})]

    if kind == "track_rename":
        return [("track.rename", {
            "track": _int(op, "track_id", 1, 10 ** 6, required=True),
            "name": _str(op, "name", required=True)})]

    if kind == "track_delete":
        track_id = _int(op, "track_id", 1, 10 ** 6, required=True)
        if ctx is not None:
            ctx.tracks.pop(track_id, None)
            for clip_id in [cid for cid, (tid, _) in ctx.clips.items()
                            if tid == track_id]:
                ctx.clips.pop(clip_id, None)
        return [("track.delete", {"tracks": [track_id]})]

    if kind == "track_duplicate":
        params = {"tracks": [_int(op, "track_id", 1, 10 ** 6,
                                  required=True)]}
        for field in ("playlists", "automation", "inserts", "sends"):
            value = _bool(op, field)
            if value is not None:
                params[field] = value
        return [("track.duplicate", params)]

    if kind == "track_move":
        params = {"track": _int(op, "track_id", 1, 10 ** 6,
                                required=True),
                  "to": _int(op, "to_index", 0, 10 ** 4, required=True)}
        if op.get("folder_id") is not None:
            params["folder"] = _int(op, "folder_id", 1, 10 ** 6)
        return [("track.move", params)]

    if kind == "bus_create":
        params = {"name": _str(op, "name", required=True)}
        if params["name"].strip().lower() in (
                "none", "no input", "no output", "main", "out 1-2",
                "master"):
            raise _invalid("bus_create : nom réservé au routage")
        if op.get("format") is not None:
            if op["format"] not in ("mono", "stereo"):
                raise _invalid("format : mono|stereo")
            params["format"] = op["format"]
        if ctx is not None:
            ctx.bus_names.add(params["name"])
        return [("mix.new_bus", params)]

    if kind == "clip_import":
        asset_id = _str(op, "asset_id", required=True)
        path = asset_paths.get(asset_id)
        if path is None:
            raise _invalid(f"clip_import : asset inconnu {asset_id}")
        params = {"path": str(path), "new_tracks": False,
                  "track": _int(op, "track_id", 1, 10 ** 6,
                                required=True)}
        at_s = _num(op, "at_s", 0, _MAX_S)
        at_samples = _int(op, "at_samples", 0, 48000 * 86400)
        if at_s is not None and at_samples is not None:
            raise _invalid("clip_import : at_s ou at_samples, "
                           "pas les deux")
        if at_s is not None:
            params["at"] = _seconds(at_s)
        elif at_samples is not None:
            params["at"] = at_samples
        return [("file.import_audio", params)]

    if kind == "clip_gain":
        return [("clip.gain", {
            "clips": [_int(op, "clip_id", 1, 10 ** 6, required=True)],
            "db": _num(op, "gain_db", -60, 36, required=True)})]

    if kind == "clip_rename":
        return [("clip.rename", {
            "clip": _int(op, "clip_id", 1, 10 ** 6, required=True),
            "name": _str(op, "name", required=True)})]

    if kind == "clip_mute":
        clip_id = _int(op, "clip_id", 1, 10 ** 6, required=True)
        muted = _bool(op, "muted", required=True)
        if ctx is not None:
            found = ctx.clip(clip_id)
            if found is None:
                raise _invalid(f"clip_mute : clip inconnu {clip_id}")
            if bool(found[1].get("muted")) == muted:
                return []  # déjà dans l'état demandé (idempotent)
            found[1]["muted"] = muted
        return [("edit.mute_clips", {"clips": [clip_id]})]

    if kind == "clip_delete":
        clip_id = _int(op, "clip_id", 1, 10 ** 6, required=True)
        if ctx is not None:
            if ctx.clip(clip_id) is None:
                raise _invalid(f"clip_delete : clip inconnu {clip_id}")
            ctx.clips.pop(clip_id, None)
        return [("clip.clear", {"clips": [clip_id]})]

    if kind == "clip_move":
        clip_id = _int(op, "clip_id", 1, 10 ** 6, required=True)
        to_s = _num(op, "to_s", 0, _MAX_S)
        by_s = _num(op, "by_s", -_MAX_S, _MAX_S)
        if (to_s is None) == (by_s is None):
            raise _invalid("clip_move : exactement un de to_s/by_s")
        copy = _bool(op, "copy") or False
        params: dict[str, Any] = {"clips": [clip_id]}
        if to_s is not None:
            params["to"] = _seconds(to_s)
        else:
            params["by"] = _seconds(by_s)
        target_track = _int(op, "track_id", 1, 10 ** 6)
        if target_track is not None:
            params["track"] = target_track
        if copy:
            params["copy"] = True
        if ctx is not None:
            found = ctx.clip(clip_id)
            if found is None:
                raise _invalid(f"clip_move : clip inconnu {clip_id}")
            src_track, clip = found
            dest_track = target_track if target_track is not None \
                else src_track
            dest_start = to_s * sr if to_s is not None \
                else clip["start"] + by_s * sr
            if dest_start < 0:
                raise _invalid("clip_move : destination avant 0")
            _check_overlap(ctx, dest_track, dest_start,
                           dest_start + clip["length"],
                           ignore_clip=None if copy else clip_id,
                           what="clip_move")
            if not copy:
                clip["start"] = int(round(dest_start))
                clip["end"] = clip["start"] + clip["length"]
                ctx.clips[clip_id] = (dest_track, clip)
        return [("edit.move_clips", params)]

    if kind == "clip_trim":
        clip_id = _int(op, "clip_id", 1, 10 ** 6, required=True)
        start_s = _num(op, "start_s", 0, _MAX_S)
        end_s = _num(op, "end_s", 0, _MAX_S)
        if start_s is None and end_s is None:
            raise _invalid("clip_trim : start_s et/ou end_s requis")
        if start_s is not None and end_s is not None \
                and end_s <= start_s:
            raise _invalid("clip_trim : end_s doit dépasser start_s")
        params = {"clip": clip_id}
        if start_s is not None:
            params["start"] = _seconds(start_s)
        if end_s is not None:
            params["end"] = _seconds(end_s)
        if ctx is not None:
            found = ctx.clip(clip_id)
            if found is None:
                raise _invalid(f"clip_trim : clip inconnu {clip_id}")
            clip = found[1]
            if start_s is not None:
                clip["start"] = int(round(start_s * sr))
            if end_s is not None:
                clip["end"] = int(round(end_s * sr))
            clip["length"] = clip["end"] - clip["start"]
        return [("edit.trim_clip", params)]

    if kind == "clip_split":
        at_s = _num(op, "at_s", 0, _MAX_S, required=True)
        clip_id = _int(op, "clip_id", 1, 10 ** 6)
        track_id = _int(op, "track_id", 1, 10 ** 6)
        if (clip_id is None) == (track_id is None):
            raise _invalid("clip_split : exactement un de "
                           "clip_id/track_id")
        if ctx is not None:
            at = at_s * sr
            if clip_id is not None:
                found = ctx.clip(clip_id)
                if found is None:
                    raise _invalid(
                        f"clip_split : clip inconnu {clip_id}")
                track_id, clip = found
                if not clip["start"] < at < clip["end"]:
                    raise _invalid(
                        "clip_split : at_s hors du clip "
                        f"[{clip['start'] / sr}, {clip['end'] / sr}) s")
            else:
                inside = any(
                    tid == track_id and c["start"] < at < c["end"]
                    for tid, c in ctx.clips.values())
                if not inside:
                    raise _invalid(
                        "clip_split : aucun clip à couper à at_s "
                        "sur cette piste")
        return [("edit.separate", {"tracks": [track_id],
                                   "at": _seconds(at_s)})]

    if kind == "clip_duplicate":
        clip_id = _int(op, "clip_id", 1, 10 ** 6, required=True)
        count = _int(op, "count", 1, 64) or 1
        to_s = _num(op, "to_s", 0, _MAX_S)
        target_track = _int(op, "track_id", 1, 10 ** 6)
        if ctx is None:
            raise _invalid("clip_duplicate : contexte session requis "
                           "(longueur du clip lue dans l'inspect)")
        found = ctx.clip(clip_id)
        if found is None:
            raise _invalid(f"clip_duplicate : clip inconnu {clip_id}")
        src_track, clip = found
        dest_track = target_track if target_track is not None \
            else src_track
        first = to_s * sr if to_s is not None else clip["end"]
        commands = []
        for i in range(count):
            start = first + i * clip["length"]
            _check_overlap(ctx, dest_track, start,
                           start + clip["length"],
                           what="clip_duplicate")
            params: dict[str, Any] = {
                "clips": [clip_id], "to": _seconds(start / sr),
                "copy": True}
            if target_track is not None:
                params["track"] = target_track
            commands.append(("edit.move_clips", params))
        return commands

    if kind == "clip_loop":
        clip_id = _int(op, "clip_id", 1, 10 ** 6, required=True)
        count = _int(op, "count", 2, 999)
        length_s = _num(op, "length_s", 0, _MAX_S)
        if (count is None) == (length_s is None):
            raise _invalid("clip_loop : exactement un de "
                           "count/length_s")
        params = {"clips": [clip_id]}
        if count is not None:
            params["count"] = count
            if ctx is not None:
                found = ctx.clip(clip_id)
                if found is None:
                    raise _invalid(
                        f"clip_loop : clip inconnu {clip_id}")
                track_id, clip = found
                _check_overlap(
                    ctx, track_id, clip["end"],
                    clip["start"] + count * clip["length"],
                    ignore_clip=clip_id, what="clip_loop")
        else:
            params["length"] = int(round(length_s * sr))
        return [("clip.loop", params)]

    if kind == "fade_create":
        side = _str(op, "side", required=True)
        if side not in ("in", "out"):
            raise _invalid("fade side : in|out")
        shape = op.get("shape") if op.get("shape") is not None \
            else "equal power"
        if shape not in _FADE_SHAPES:
            raise _invalid(f"fade shape hors catalogue : {shape}")
        length_samples = _int(op, "length_samples", 1, 48000 * 600)
        length_s = _num(op, "length_s", 0, 600)
        if (length_samples is None) == (length_s is None):
            raise _invalid("fade_create : exactement un de "
                           "length_samples/length_s")
        length = length_samples if length_samples is not None \
            else int(round(length_s * sr))
        if length < 1:
            raise _invalid("fade_create : longueur trop courte")
        params = {"clip": _int(op, "clip_id", 1, 10 ** 6,
                               required=True),
                  "side": side, "length": length, "shape": shape}
        curvature = _num(op, "curvature", -1, 1)
        if curvature is not None:
            params["curvature"] = curvature
        return [("edit.fades_create", params)]

    if kind == "fade_delete":
        clip_id = _int(op, "clip_id", 1, 10 ** 6, required=True)
        if ctx is None:
            raise _invalid("fade_delete : contexte session requis "
                           "(plage du clip lue dans l'inspect)")
        found = ctx.clip(clip_id)
        if found is None:
            raise _invalid(f"fade_delete : clip inconnu {clip_id}")
        track_id, clip = found
        return [("edit.fades_delete", {
            "tracks": [track_id],
            "start": _seconds(clip["start"] / sr),
            "end": _seconds(clip["end"] / sr)})]

    if kind == "insert_create":
        plugin_id = _str(op, "plugin_id", required=True)
        plugin_params = _params_obj(op)
        if ctx is not None:
            _check_plugin_params(ctx, plugin_id, plugin_params)
        params = {"track": _int(op, "track_id", 1, 10 ** 6,
                                required=True),
                  "slot": _slot(op), "plugin": plugin_id}
        if plugin_params:
            params["params"] = plugin_params
        return [("mix.insert", params)]

    if kind == "insert_update":
        plugin_params = _params_obj(op)
        if not plugin_params:
            raise _invalid("insert_update : params vide")
        track_id = _int(op, "track_id", 1, 10 ** 6, required=True)
        slot = _slot(op, required=True)
        if ctx is not None and ctx.plugins is not None:
            track = ctx.track(track_id)
            current = next(
                (i for i in (track or {}).get("inserts", [])
                 if isinstance(i, Mapping) and i.get("slot") == slot),
                None)
            if current is not None:
                _check_plugin_params(ctx, current.get("plugin"),
                                     plugin_params)
        return [("mix.insert_params", {"track": track_id, "slot": slot,
                                       "params": plugin_params})]

    if kind == "insert_delete":
        return [("mix.insert_remove", {
            "track": _int(op, "track_id", 1, 10 ** 6, required=True),
            "slot": _slot(op, required=True)})]

    if kind == "insert_bypass":
        return [("mix.insert_bypass", {
            "track": _int(op, "track_id", 1, 10 ** 6, required=True),
            "slot": _slot(op, required=True),
            "value": _bool(op, "bypass", required=True)})]

    if kind == "send_create":
        bus = _str(op, "bus", required=True)
        if ctx is not None:
            bus = _check_route(ctx, bus, allow_main=False,
                               field="send_create.bus")
        level = _num(op, "level_db", -144, 12)
        return [("mix.send", {
            "track": _int(op, "track_id", 1, 10 ** 6, required=True),
            "slot": _slot(op), "bus": bus,
            "level_db": -12.0 if level is None else level,
            "pre_fader": _bool(op, "pre_fader") or False})]

    if kind == "send_update":
        params: dict[str, Any] = {
            "track": _int(op, "track_id", 1, 10 ** 6, required=True),
            "slot": _slot(op, required=True)}
        level = _num(op, "level_db", -144, 12)
        if level is not None:
            params["db"] = level  # le moteur attend `db`, pas level_db
        pan = _num(op, "pan", -1, 1)
        if pan is not None:
            params["pan"] = pan
        for field in ("mute", "pre_fader"):
            value = _bool(op, field)
            if value is not None:
                params[field] = value
        if len(params) == 2:
            raise _invalid("send_update : aucun réglage "
                           "(level_db/pan/mute/pre_fader)")
        return [("mix.send_level", params)]

    if kind == "send_delete":
        return [("mix.send_remove", {
            "track": _int(op, "track_id", 1, 10 ** 6, required=True),
            "slot": _slot(op, required=True)})]

    if kind == "automation_set":
        param = _str(op, "param", required=True)
        if param not in ("volume", "pan", "mute", "send_a_level") \
                and not re.fullmatch(r"plugin:[a-j]:[a-z0-9_]+", param):
            raise _invalid(f"automation param hors catalogue : {param}")
        at_s = _num(op, "at_s", 0, _MAX_S)
        at_samples = _int(op, "at_samples", 0, 48000 * 86400)
        if (at_s is None) == (at_samples is None):
            raise _invalid("automation_set : exactement un de "
                           "at_s/at_samples")
        return [("automation.set_point", {
            "track": _int(op, "track_id", 1, 10 ** 6, required=True),
            "param": param,
            "at": _seconds(at_s) if at_s is not None else at_samples,
            "value": _num(op, "value", -144, 1000, required=True)})]

    if kind == "tempo_set":
        at_s = _num(op, "at_s", 0, _MAX_S)
        return [("event.tempo", {
            "bpm": _num(op, "bpm", 20, 400, required=True),
            "at": _seconds(0.0 if at_s is None else at_s)})]

    if kind == "marker_create":
        at_s = _num(op, "at_s", 0, _MAX_S)
        return [("markers.add", {
            "name": _str(op, "name", required=True),
            "at": _seconds(0.0 if at_s is None else at_s)})]

    if kind == "midi_clip_create":
        start_s = _num(op, "start_s", 0, _MAX_S)
        start_samples = _int(op, "start_samples", 0, 48000 * 86400)
        if start_s is not None and start_samples is not None:
            raise _invalid("midi_clip_create : start_s ou "
                           "start_samples, pas les deux")
        length_s = _num(op, "length_s", 0, 3600)
        length_samples = _int(op, "length_samples", 1, 48000 * 3600)
        if (length_s is None) == (length_samples is None):
            raise _invalid("midi_clip_create : exactement un de "
                           "length_s/length_samples")
        return [("midi.new_clip", {
            "track": _int(op, "track_id", 1, 10 ** 6, required=True),
            "start": _seconds(start_s) if start_s is not None
                     else (0 if start_samples is None else start_samples),
            "length": int(round(length_s * sr))
                      if length_s is not None else length_samples})]

    if kind == "midi_note_create":
        length_ticks = _int(op, "length_ticks", 1, 10 ** 6)
        velocity = _int(op, "velocity", 1, 127)
        channel = _int(op, "channel", 0, 15)
        return [("midi.note_add", {
            "clip": _int(op, "clip_id", 1, 10 ** 6, required=True),
            "pitch": _int(op, "pitch", 0, 127, required=True),
            "start_ticks": _int(op, "start_ticks", 0, 10 ** 7,
                                required=True),
            "length_ticks": 480 if length_ticks is None
                            else length_ticks,
            "velocity": 100 if velocity is None else velocity,
            "channel": 0 if channel is None else channel})]

    if kind == "process_apply":
        process = _str(op, "process", required=True)
        plugin_params = _params_obj(op)
        if ctx is not None and ctx.plugins is not None:
            if process in PROCESS_KINDS:
                pass
            elif process in ctx.plugins:
                _check_plugin_params(ctx, process, plugin_params)
            else:
                raise _invalid(
                    f"process inconnu au catalogue : {process} "
                    f"(processus : {', '.join(PROCESS_KINDS)} ou id "
                    "de plugin built-in)")
        elif process not in PROCESS_KINDS \
                and not re.fullmatch(r"[a-z][a-z0-9_]*", process):
            raise _invalid(f"process invalide : {process}")
        return [("audiosuite.process", {
            "process": process,
            "clips": [_int(op, "clip_id", 1, 10 ** 6, required=True)],
            "params": plugin_params})]

    raise _invalid(f"opération non traduite : {kind}")


def expand_operations(operations: Sequence[Mapping],
                      asset_paths: Mapping[str, Path],
                      ctx: Optional[SessionContext]) -> list:
    """Lot typé -> commandes moteur, validé entièrement avant exécution."""
    commands: list = []
    for op in operations:
        if not isinstance(op, Mapping):
            raise _invalid("operations : chaque opération est un objet")
        commands.extend(_expand_one(op, asset_paths, ctx))
    return commands


def validate_operations_v2(
        operations: Any, *,
        ctx: Optional[SessionContext] = None) -> list:
    """Validation avant approbation.

    Sans ``ctx`` : forme seulement. Avec ``ctx`` (voir
    ``load_validation_context``) : catalogue plugins/processus et
    routage bus vérifiés — c'est ce que l'intégrateur doit passer à
    l'approbation pour que l'humain n'approuve pas un lot voué à
    échouer. Les ops exigeant l'état de session (clip_duplicate,
    fade_delete) sont validées en forme ici et pleinement à
    l'exécution, où le contexte est toujours chargé.
    """
    if not isinstance(operations, list) or not operations \
            or len(operations) > 200:
        raise _invalid("operations : liste de 1 à 200 opérations "
                       "typées requise")
    for op in operations:
        if not isinstance(op, Mapping):
            raise _invalid("operations : chaque opération est un objet")
        asset_paths = {op.get("asset_id"): Path("/confined")} \
            if op.get("kind") == "clip_import" else {}
        try:
            _expand_one(op, asset_paths, ctx)
        except SoundcraftError as exc:
            if ctx is None and "contexte session requis" \
                    in exc.message_fr:
                continue
            raise
    return operations


def apply_operations_v2(bundle: Path, operations: Sequence[Mapping],
                        asset_paths: Mapping[str, Path], *,
                        expected_session_revision: Optional[str] = None
                        ) -> dict:
    session = _session_path(bundle)
    if not session.is_file():
        raise SoundcraftError(
            "session_not_found",
            "Aucune session audio : créer d'abord avec "
            "audio_session_create.")
    revision_before = session_revision(bundle)
    if expected_session_revision is not None \
            and expected_session_revision != revision_before:
        raise SoundcraftError(
            "session_revision_conflict",
            "La session audio a changé depuis la lecture "
            "(révision différente) : relire avec audio_session_get "
            "avant de réémettre le lot.")
    ctx = load_validation_context(bundle)
    commands = expand_operations(operations, asset_paths, ctx)
    if not commands:
        result = inspect_session_v2(bundle)
        return {"operations_applied": len(operations),
                "engine_commands": [], "no_op": True,
                "session": result["session"],
                "message_fr": "Lot déjà satisfait (aucun changement "
                              "moteur nécessaire)."}
    args = ["run", "--in", str(session)]
    for command_id, params in commands:
        args += ["--cmd", f"{command_id}={json.dumps(params)}"]
    args += ["--save", str(session), "--in-place"]
    out = _run_cli(args, cwd=bundle)
    parsed = _parse_run_output(out)
    result = inspect_session_v2(bundle)
    return {
        "operations_applied": len(operations),
        "engine_commands": parsed,
        "session": result["session"],
        "message_fr": "Lot SoundCraft appliqué et session sauvée. "
                      "Exporter le mix avec audio_bounce_create.",
    }


def bounce_v2(bundle: Path, *, mode: str, fmt: str, bit_depth: Any,
              loudness_preset: Optional[str], normalize: bool,
              start_s: Optional[float], end_s: Optional[float],
              work_dir: Path) -> dict:
    """Bounce corrigé : start_s/end_s en secondes (``{"seconds": x}``)."""
    session = _session_path(bundle)
    if not session.is_file():
        raise SoundcraftError(
            "session_not_found",
            "Aucune session audio : créer d'abord avec "
            "audio_session_create.")
    for label, value in (("start_s", start_s), ("end_s", end_s)):
        if value is not None and (isinstance(value, bool)
                                  or not isinstance(value, (int, float))
                                  or not math.isfinite(value)
                                  or not 0 <= value <= _MAX_S):
            raise _invalid(f"bounce.{label} hors bornes [0, {_MAX_S}]")
    if start_s is not None and end_s is not None and end_s <= start_s:
        raise _invalid("bounce : end_s doit dépasser start_s")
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
        params["start"] = _seconds(start_s)
    if end_s is not None:
        params["end"] = _seconds(end_s)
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
    result = {k: v for k, v in result.items()
              if k not in ("path", "files", "dir")}
    return {"result": result, "files": files}
