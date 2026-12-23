"""Ops typées SoundCraft MIDI / instruments / ducking (module disjoint).

Vague 2, agent 03 (2026-12-23), à partir des audits agent-03 (MIDI /
bounce) et agent-04 (analyse / ducking). Cause racine des manques :
le moteur SoundCraft expose déjà 524 commandes (édition MIDI complète,
3 instruments, ``automation.ducking``), mais la couche MCP
(``soundcraft_tools.OPERATION_KINDS``, fichier partagé non touché ici)
n'en traduisait qu'une fraction : pas de lecture de notes, pas
d'édition, sampler inutilisable, 1 note = 1 op.

Ce module est **disjoint** : il ne modifie ni registry, ni scopes, ni
server, ni manifeste, ni ``soundcraft_tools.py``. Il fournit la
validation stricte + la traduction op typée -> commandes moteur
allowlistées, prête à brancher par l'intégrateur dans
``audio_session_update`` (écritures, approbation signée du lot) et un
outil de lecture pour ``midi_notes_list``.

Règles de validation (plus strictes que le moteur, qui clamp/ignore
silencieusement) :

- clés inconnues refusées (un ``path`` glissé dans ``sampler_load``
  est un refus, jamais ignoré) ;
- booléens refusés là où un nombre est attendu ;
- instruments built-in seulement (``clap:``/``vst3:``/``au:`` tiers
  hors allowlist, comme décidé dans ``soundcraft_tools``) ;
- paramètres d'instrument validés contre les plages réelles du
  catalogue moteur ``engine.plugins`` (relevées le 2026-12-23) ;
- chemins jamais fournis par l'appelant : import/sampler = ``asset_id``
  résolu par l'appelant (``asset_paths``), export MIDI = chemin
  confiné fourni par l'intégrateur (``export_path``), pas par l'op ;
- positions en secondes envoyées en ``{"seconds": x}`` explicite : un
  flottant nu est interprété par le moteur via ``to_samples`` (ambigu).

Ducking / analyse sans doublon :

- ``ducking_automation_create`` branche la commande moteur réelle
  ``automation.ducking`` (automation volume de la piste musique sous
  les clips de la piste voix) — distinct du ducking ffmpeg détaché
  ``audio_ducking_create`` et de l'enveloppe timeline
  ``craft_adapter_operations.ducking_envelope``.
- ``plan_ducking_windows`` corrige, côté calcul pur, le constat P0
  agent-04 (fenêtre voix codée en dur à 0-1 s côté MCP) : détecte la
  fenêtre voix la plus énergique et une fenêtre calme dans une série
  RMS, à brancher par l'intégrateur dans ``registry_tools``.
- ``analyse_midi_notes`` : analyse des notes relues (densité,
  doublons, chevauchements, classes de hauteur) — aucun équivalent
  existant ; ``music_analyze`` reste l'analyse audio.
"""
from __future__ import annotations

import math
import re
from collections import Counter
from pathlib import Path
from typing import Any, Mapping, Optional, Sequence

__all__ = [
    "MidiOpError", "MIDI_OPERATION_KINDS", "MIDI_READ_KINDS",
    "INSTRUMENT_PARAMS", "MAX_NOTES_PER_OP", "PPQ",
    "translate_midi_op", "translate_midi_operations",
    "translate_midi_read_op", "validate_midi_operations",
    "analyse_midi_notes", "plan_ducking_windows",
]

PPQ = 960  # ticks par noire, moteur SoundCraft (crates/midi)
MAX_NOTES_PER_OP = 512
_MAX_ID = 10 ** 6
_MAX_TICKS = 10 ** 7

MIDI_OPERATION_KINDS = (
    "midi_notes_create", "midi_step_pattern_create",
    "midi_note_edit", "midi_notes_delete", "midi_notes_move",
    "midi_notes_velocity", "midi_quantize", "midi_transpose",
    "midi_velocity_change", "midi_duration_change",
    "midi_remove_duplicates", "midi_split_notes",
    "instrument_set", "instrument_param_set", "instrument_transfer",
    "sampler_load", "sampler_clear",
    "meter_set", "key_change_create",
    "midi_import", "midi_export",
    "ducking_automation_create",
)

MIDI_READ_KINDS = ("midi_notes_list", "time_ops_get")

# Plages réelles engine.plugins (2026-12-23) : param -> (min, max).
INSTRUMENT_PARAMS: dict[str, dict[str, tuple[float, float]]] = {
    "subtractive_synth": {
        "osc1_wave": (0, 3), "osc2_wave": (0, 3),
        "osc2_semitones": (-24, 24), "osc2_detune": (-100, 100),
        "osc_mix": (0, 100), "cutoff": (20, 20000),
        "resonance": (0, 100), "filter_env_amount": (-100, 100),
        "amp_attack": (0.5, 5000), "amp_decay": (1, 5000),
        "amp_sustain": (0, 100), "amp_release": (1, 10000),
        "filter_attack": (0.5, 5000), "filter_decay": (1, 5000),
        "filter_sustain": (0, 100), "filter_release": (1, 10000),
        "glide": (0, 1000), "velocity": (0, 100), "level": (-48, 6),
    },
    "drum_synth": {
        "level": (-48, 6), "kick_tune": (-12, 12),
        "kick_decay": (50, 2000), "snare_tune": (-12, 12),
        "snare_snappy": (0, 100), "snare_decay": (50, 1000),
        "hat_decay": (20, 500), "open_hat_decay": (100, 3000),
        "tom_tune": (-12, 12), "tom_decay": (50, 2000),
        "cymbal_decay": (200, 6000),
    },
    "sampler": {
        "root_note": (0, 127), "transpose": (-48, 48),
        "fine_tune": (-100, 100), "key_track": (0, 1),
        "key_low": (0, 127), "key_high": (0, 127),
        "vel_low": (1, 127), "vel_high": (1, 127),
        "velocity": (0, 100), "attack": (0.1, 5000),
        "decay": (1, 10000), "sustain": (0, 100),
        "release": (1, 10000), "play_mode": (0, 1),
        "start": (0, 100), "loop_mode": (0, 2),
        "loop_start": (0, 100), "loop_end": (0, 100),
        "level": (-48, 12),
    },
}

# Grilles acceptées par event.quantize (grid_ticks moteur) ; "1/16"
# vaut le défaut moteur 240 ticks à PPQ 960.
_GRIDS = ("1/1", "1/2", "1/4", "1/4t", "1/8", "1/8t", "1/16",
          "1/16t", "1/32", "1/64")
_KEY_RE = re.compile(r"^[A-G](?:#|b)? (?:major|minor)$")


class MidiOpError(Exception):
    """Refus typé, même forme que SoundcraftError (code, message_fr).

    Volontairement sans import de ``soundcraft_tools`` : l'intégrateur
    pourra importer ce module depuis ``soundcraft_tools`` sans cycle.
    """

    def __init__(self, code: str, message_fr: str):
        super().__init__(message_fr)
        self.code = code
        self.message_fr = message_fr


def _invalid(msg: str) -> MidiOpError:
    return MidiOpError("invalid_argument", msg)


# -- validation de base ----------------------------------------------------

def _check_keys(op: Mapping, allowed: set) -> None:
    extra = set(op) - allowed - {"kind"}
    if extra:
        raise _invalid(
            f"op {op.get('kind')} : clés inconnues "
            f"{sorted(extra)} (autorisées : {sorted(allowed)})")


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


def _bool(op: Mapping, key: str, default: bool = False) -> bool:
    value = op.get(key, default)
    if not isinstance(value, bool):
        raise _invalid(f"op {op.get('kind')}.{key} : booléen requis")
    return value


def _id_list(op: Mapping, key: str, *, max_len: int = 64) -> list:
    value = op.get(key)
    if not isinstance(value, list) or not value \
            or len(value) > max_len:
        raise _invalid(f"op {op.get('kind')}.{key} : liste de 1 à "
                       f"{max_len} identifiants requise")
    out = []
    for item in value:
        if isinstance(item, bool) or not isinstance(item, int) \
                or not 1 <= item <= _MAX_ID:
            raise _invalid(f"op {op.get('kind')}.{key} : "
                           "identifiants entiers positifs requis")
        out.append(item)
    if len(set(out)) != len(out):
        raise _invalid(f"op {op.get('kind')}.{key} : doublons refusés")
    return out


def _indices(op: Mapping) -> list:
    value = op.get("indices")
    if not isinstance(value, list) or not value \
            or len(value) > MAX_NOTES_PER_OP:
        raise _invalid(f"op {op.get('kind')}.indices : liste de 1 à "
                       f"{MAX_NOTES_PER_OP} indices requise")
    out = []
    for item in value:
        if isinstance(item, bool) or not isinstance(item, int) \
                or not 0 <= item <= _MAX_TICKS:
            raise _invalid(f"op {op.get('kind')}.indices : "
                           "indices entiers >= 0 requis")
        out.append(item)
    if len(set(out)) != len(out):
        raise _invalid(f"op {op.get('kind')}.indices : doublons refusés")
    return out


def _instrument_params(op: Mapping, instrument: str) -> dict:
    value = op.get("params") or {}
    if not isinstance(value, Mapping) or len(value) > 32:
        raise _invalid(f"op {op.get('kind')}.params : objet requis")
    ranges = INSTRUMENT_PARAMS[instrument]
    clean = {}
    for key, val in value.items():
        if key not in ranges:
            raise _invalid(
                f"paramètre {key!r} inconnu pour {instrument} "
                f"(catalogue : {sorted(ranges)})")
        lo, hi = ranges[key]
        if isinstance(val, bool) \
                or not isinstance(val, (int, float)) \
                or not math.isfinite(val) or not lo <= val <= hi:
            raise _invalid(f"paramètre {key} hors bornes "
                           f"[{lo}, {hi}] pour {instrument}")
        clean[key] = val
    # Cohérence sampler : plages inversées = silence garanti, refusées.
    for low_key, high_key in (("key_low", "key_high"),
                              ("vel_low", "vel_high"),
                              ("loop_start", "loop_end")):
        if low_key in clean and high_key in clean \
                and clean[low_key] > clean[high_key]:
            raise _invalid(f"params {low_key} > {high_key} refusés")
    return clean


def _note(op_kind: str, note: Any) -> dict:
    if not isinstance(note, Mapping):
        raise _invalid(f"op {op_kind}.notes : chaque note est un objet")
    _check_keys({**note, "kind": op_kind},
                {"pitch", "start_ticks", "length_ticks",
                 "velocity", "channel"})
    wrapped = {**note, "kind": op_kind}
    return {
        "pitch": _int(wrapped, "pitch", 0, 127, required=True),
        "start_ticks": _int(wrapped, "start_ticks", 0, _MAX_TICKS,
                            required=True),
        "length_ticks": _int(wrapped, "length_ticks", 1, _MAX_TICKS)
        or 480,
        "velocity": _int(wrapped, "velocity", 1, 127) or 100,
        "channel": _int(wrapped, "channel", 0, 15) or 0,
    }


def _asset_path(op: Mapping, asset_paths: Mapping[str, Path]) -> Path:
    asset_id = _str(op, "asset_id", required=True)
    path = asset_paths.get(asset_id)
    if path is None:
        raise _invalid(f"op {op.get('kind')} : asset inconnu "
                       f"{asset_id}")
    return Path(path)


def _at_seconds(op: Mapping) -> Optional[dict]:
    at = _num(op, "at_s", 0, 86400)
    return {"seconds": at} if at is not None else None


# -- traduction ------------------------------------------------------------

def translate_midi_op(
        op: Mapping,
        asset_paths: Optional[Mapping[str, Path]] = None,
        *, export_path: Optional[Path] = None) -> list:
    """Op typée -> liste de (commande moteur allowlistée, params).

    ``asset_paths`` : asset_id -> chemin confiné du bundle (résolu par
    l'appelant). ``export_path`` : destination confinée de
    ``midi_export``, fournie par l'intégrateur, jamais par l'op.
    """
    if not isinstance(op, Mapping):
        raise _invalid("opération : objet requis")
    asset_paths = asset_paths or {}
    kind = op.get("kind")
    if kind not in MIDI_OPERATION_KINDS:
        raise _invalid(
            f"opération MIDI inconnue : {kind!r} (catalogue : "
            f"{', '.join(MIDI_OPERATION_KINDS)})")

    if kind == "midi_notes_create":
        _check_keys(op, {"clip_id", "notes"})
        clip = _int(op, "clip_id", 1, _MAX_ID, required=True)
        notes = op.get("notes")
        if not isinstance(notes, list) or not notes \
                or len(notes) > MAX_NOTES_PER_OP:
            raise _invalid(
                f"midi_notes_create.notes : 1 à {MAX_NOTES_PER_OP} "
                "notes requises (1 lot approuvé, pas 1 op par note)")
        return [("midi.note_add", {"clip": clip, **_note(kind, n)})
                for n in notes]

    if kind == "midi_step_pattern_create":
        _check_keys(op, {"clip_id", "pitch", "steps", "step_ticks",
                         "start_ticks", "length_ticks", "velocity",
                         "velocities", "channel", "repeat"})
        clip = _int(op, "clip_id", 1, _MAX_ID, required=True)
        pitch = _int(op, "pitch", 0, 127, required=True)
        steps = op.get("steps")
        if isinstance(steps, str):
            if not steps or len(steps) > 256 \
                    or set(steps) - {"x", "."}:
                raise _invalid(
                    "midi_step_pattern_create.steps : chaîne de "
                    "'x'/'.' (1 à 256 pas) requise")
            hits = [c == "x" for c in steps]
        elif isinstance(steps, list) and steps \
                and len(steps) <= 256 \
                and all(isinstance(s, bool) for s in steps):
            hits = list(steps)
        else:
            raise _invalid(
                "midi_step_pattern_create.steps : chaîne 'x'/'.' "
                "ou liste de booléens requise")
        if not any(hits):
            raise _invalid("midi_step_pattern_create : aucun pas actif")
        step_ticks = _int(op, "step_ticks", 1, PPQ * 4) or 240
        start = _int(op, "start_ticks", 0, _MAX_TICKS) or 0
        length = _int(op, "length_ticks", 1, _MAX_TICKS) or step_ticks
        velocity = _int(op, "velocity", 1, 127) or 100
        channel = _int(op, "channel", 0, 15) or 0
        repeat = _int(op, "repeat", 1, 64) or 1
        velocities = op.get("velocities")
        if velocities is not None:
            if not isinstance(velocities, list) \
                    or len(velocities) != len(hits) \
                    or any(isinstance(v, bool)
                           or not isinstance(v, int)
                           or not 1 <= v <= 127 for v in velocities):
                raise _invalid(
                    "midi_step_pattern_create.velocities : une "
                    "vélocité 1-127 par pas requise")
        total = sum(hits) * repeat
        if total > MAX_NOTES_PER_OP:
            raise _invalid(
                f"midi_step_pattern_create : {total} notes > "
                f"{MAX_NOTES_PER_OP} par op")
        commands = []
        for rep in range(repeat):
            base = start + rep * len(hits) * step_ticks
            for i, hit in enumerate(hits):
                if hit:
                    commands.append(("midi.note_add", {
                        "clip": clip, "pitch": pitch,
                        "start_ticks": base + i * step_ticks,
                        "length_ticks": length,
                        "velocity": velocities[i]
                        if velocities else velocity,
                        "channel": channel}))
        return commands

    if kind == "midi_note_edit":
        _check_keys(op, {"clip_id", "index", "pitch", "start_ticks",
                         "length_ticks", "velocity"})
        params: dict[str, Any] = {
            "clip": _int(op, "clip_id", 1, _MAX_ID, required=True),
            "index": _int(op, "index", 0, _MAX_TICKS, required=True)}
        for key, lo, hi in (("pitch", 0, 127),
                            ("start_ticks", 0, _MAX_TICKS),
                            ("length_ticks", 1, _MAX_TICKS),
                            ("velocity", 1, 127)):
            value = _int(op, key, lo, hi)
            if value is not None:
                params[key] = value
        if len(params) == 2:
            raise _invalid("midi_note_edit : aucun champ à modifier")
        return [("midi.note_edit", params)]

    if kind == "midi_notes_delete":
        _check_keys(op, {"clip_id", "indices"})
        return [("midi.note_delete", {
            "clip": _int(op, "clip_id", 1, _MAX_ID, required=True),
            "indices": _indices(op)})]

    if kind == "midi_notes_move":
        _check_keys(op, {"clip_id", "indices", "ticks", "semitones"})
        ticks = _int(op, "ticks", -_MAX_TICKS, _MAX_TICKS) or 0
        semitones = _int(op, "semitones", -127, 127) or 0
        if not ticks and not semitones:
            raise _invalid("midi_notes_move : ticks ou semitones "
                           "non nul requis")
        return [("midi.notes_move", {
            "clip": _int(op, "clip_id", 1, _MAX_ID, required=True),
            "indices": _indices(op), "ticks": ticks,
            "semitones": semitones})]

    if kind == "midi_notes_velocity":
        _check_keys(op, {"clip_id", "indices", "set", "add", "values"})
        indices = _indices(op)
        chosen = [k for k in ("set", "add", "values")
                  if op.get(k) is not None]
        if len(chosen) != 1:
            raise _invalid("midi_notes_velocity : exactement un de "
                           "set/add/values requis")
        params = {"clip": _int(op, "clip_id", 1, _MAX_ID,
                               required=True),
                  "indices": indices}
        if chosen[0] == "set":
            params["set"] = _int(op, "set", 1, 127, required=True)
        elif chosen[0] == "add":
            params["add"] = _int(op, "add", -127, 127, required=True)
        else:
            values = op["values"]
            if not isinstance(values, list) \
                    or len(values) != len(indices) \
                    or any(isinstance(v, bool)
                           or not isinstance(v, int)
                           or not 1 <= v <= 127 for v in values):
                raise _invalid("midi_notes_velocity.values : une "
                               "vélocité 1-127 par indice requise")
            params["values"] = values
        return [("midi.notes_velocity", params)]

    if kind == "midi_quantize":
        _check_keys(op, {"clip_ids", "grid", "grid_ticks",
                         "strength", "swing"})
        if op.get("grid") is not None \
                and op.get("grid_ticks") is not None:
            raise _invalid("midi_quantize : grid ou grid_ticks, "
                           "pas les deux")
        params = {"clips": _id_list(op, "clip_ids"),
                  "strength": _num(op, "strength", 0, 100),
                  "swing": _num(op, "swing", 0, 100)}
        params = {k: v for k, v in params.items() if v is not None}
        if op.get("grid") is not None:
            if op["grid"] not in _GRIDS:
                raise _invalid(f"midi_quantize.grid hors catalogue "
                               f"{_GRIDS} : {op['grid']!r}")
            params["grid"] = op["grid"]
        elif op.get("grid_ticks") is not None:
            params["grid"] = _int(op, "grid_ticks", 1, PPQ * 16,
                                  required=True)
        return [("event.quantize", params)]

    if kind == "midi_transpose":
        _check_keys(op, {"clip_ids", "semitones"})
        semitones = _int(op, "semitones", -127, 127, required=True)
        if semitones == 0:
            raise _invalid("midi_transpose.semitones non nul requis")
        return [("event.transpose",
                 {"clips": _id_list(op, "clip_ids"),
                  "semitones": semitones})]

    if kind == "midi_velocity_change":
        _check_keys(op, {"clip_ids", "set", "add", "scale",
                         "min", "max"})
        chosen = [k for k in ("set", "add", "scale")
                  if op.get(k) is not None]
        limit = op.get("min") is not None or op.get("max") is not None
        if len(chosen) + bool(limit) != 1:
            raise _invalid("midi_velocity_change : exactement un de "
                           "set/add/scale ou min+max requis")
        params = {"clips": _id_list(op, "clip_ids")}
        if chosen == ["set"]:
            params["set"] = _int(op, "set", 1, 127, required=True)
        elif chosen == ["add"]:
            params["add"] = _int(op, "add", -127, 127, required=True)
        elif chosen == ["scale"]:
            params["scale"] = _num(op, "scale", 0, 10, required=True)
        else:
            low = _int(op, "min", 1, 127) or 1
            high = _int(op, "max", 1, 127) or 127
            if low > high:
                raise _invalid("midi_velocity_change : min > max")
            params.update({"min": low, "max": high})
        return [("event.change_velocity", params)]

    if kind == "midi_duration_change":
        _check_keys(op, {"clip_ids", "set_ticks", "add_ticks",
                         "scale", "legato_gap_ticks"})
        chosen = [k for k in ("set_ticks", "add_ticks", "scale",
                              "legato_gap_ticks")
                  if op.get(k) is not None]
        if len(chosen) != 1:
            raise _invalid("midi_duration_change : exactement un de "
                           "set_ticks/add_ticks/scale/"
                           "legato_gap_ticks requis")
        params = {"clips": _id_list(op, "clip_ids")}
        if chosen == ["set_ticks"]:
            params["set"] = _int(op, "set_ticks", 1, _MAX_TICKS,
                                 required=True)
        elif chosen == ["add_ticks"]:
            params["add"] = _int(op, "add_ticks", -_MAX_TICKS,
                                 _MAX_TICKS, required=True)
        elif chosen == ["scale"]:
            params["scale"] = _num(op, "scale", 0.01, 100,
                                   required=True)
        else:
            params["legato"] = _int(op, "legato_gap_ticks", 0,
                                    _MAX_TICKS, required=True)
        return [("event.change_duration", params)]

    if kind == "midi_remove_duplicates":
        _check_keys(op, {"clip_ids"})
        return [("event.remove_duplicate_notes",
                 {"clips": _id_list(op, "clip_ids")})]

    if kind == "midi_split_notes":
        _check_keys(op, {"clip_ids", "pitch_from", "pitch_to",
                         "action"})
        low = _int(op, "pitch_from", 0, 127) or 0
        high = _int(op, "pitch_to", 0, 127)
        high = 127 if high is None else high
        if low > high:
            raise _invalid("midi_split_notes : pitch_from > pitch_to")
        action = op.get("action") or "split"
        if action not in ("select", "split"):
            raise _invalid("midi_split_notes.action : select|split")
        return [("event.select_split_notes", {
            "clips": _id_list(op, "clip_ids"), "pitch_from": low,
            "pitch_to": high, "action": action})]

    if kind == "instrument_set":
        _check_keys(op, {"track_id", "instrument_id", "params"})
        instrument = _str(op, "instrument_id", required=True)
        if instrument not in INSTRUMENT_PARAMS:
            raise _invalid(
                f"instrument hors allowlist built-in : {instrument} "
                f"(catalogue : {sorted(INSTRUMENT_PARAMS)} ; "
                "plugins tiers clap/vst3/au exclus)")
        params: dict[str, Any] = {
            "track": _int(op, "track_id", 1, _MAX_ID, required=True),
            "plugin": instrument}
        clean = _instrument_params(op, instrument)
        if clean:
            params["params"] = clean
        return [("mix.instrument", params)]

    if kind == "instrument_param_set":
        _check_keys(op, {"track_id", "instrument_id", "param",
                         "value"})
        instrument = _str(op, "instrument_id", required=True)
        if instrument not in INSTRUMENT_PARAMS:
            raise _invalid(f"instrument hors allowlist : {instrument}")
        param = _str(op, "param", required=True)
        ranges = INSTRUMENT_PARAMS[instrument]
        if param not in ranges:
            raise _invalid(f"paramètre {param!r} inconnu pour "
                           f"{instrument}")
        lo, hi = ranges[param]
        return [("mix.instrument_param", {
            "track": _int(op, "track_id", 1, _MAX_ID, required=True),
            "param": param,
            "value": _num(op, "value", lo, hi, required=True)})]

    if kind == "instrument_transfer":
        _check_keys(op, {"track_id", "to_track_id", "copy"})
        track = _int(op, "track_id", 1, _MAX_ID, required=True)
        to_track = _int(op, "to_track_id", 1, _MAX_ID, required=True)
        if track == to_track:
            raise _invalid("instrument_transfer : pistes identiques")
        return [("mix.instrument_transfer", {
            "track": track, "to_track": to_track,
            "copy": _bool(op, "copy")})]

    if kind == "sampler_load":
        _check_keys(op, {"track_id", "asset_id", "params"})
        params = {"track": _int(op, "track_id", 1, _MAX_ID,
                                required=True),
                  "path": str(_asset_path(op, asset_paths))}
        clean = _instrument_params(op, "sampler")
        if clean:
            params["params"] = clean
        return [("mix.sampler_load", params)]

    if kind == "sampler_clear":
        _check_keys(op, {"track_id"})
        return [("mix.sampler_clear", {
            "track": _int(op, "track_id", 1, _MAX_ID, required=True)})]

    if kind == "meter_set":
        _check_keys(op, {"numerator", "denominator", "at_s"})
        denominator = _int(op, "denominator", 1, 64, required=True)
        if denominator & (denominator - 1):
            raise _invalid("meter_set.denominator : puissance de 2 "
                           "requise (1, 2, 4, 8, 16, 32, 64)")
        params = {"numerator": _int(op, "numerator", 1, 64,
                                    required=True),
                  "denominator": denominator}
        at = _at_seconds(op)
        if at is not None:
            params["at"] = at
        return [("event.meter", params)]

    if kind == "key_change_create":
        _check_keys(op, {"key", "at_s"})
        key = _str(op, "key", required=True, max_len=16)
        if not _KEY_RE.match(key):
            raise _invalid("key_change_create.key : forme "
                           "'C major' / 'F# minor' requise")
        params: dict[str, Any] = {"key": key}
        at = _at_seconds(op)
        if at is not None:
            params["at"] = at
        return [("event.add_key_change", params)]

    if kind == "midi_import":
        _check_keys(op, {"asset_id", "at_s"})
        params = {"path": str(_asset_path(op, asset_paths))}
        at = _at_seconds(op)
        if at is not None:
            params["at"] = at
        return [("file.import_midi", params)]

    if kind == "midi_export":
        _check_keys(op, {"track_ids"})
        if export_path is None:
            raise MidiOpError(
                "export_path_required",
                "midi_export : destination confinée à fournir par "
                "l'intégrateur (artefact du bundle), jamais par "
                "l'appelant.")
        params = {"path": str(export_path)}
        if op.get("track_ids") is not None:
            params["tracks"] = _id_list(op, "track_ids")
        return [("file.export_midi", params)]

    if kind == "ducking_automation_create":
        _check_keys(op, {"track_id", "voice_track_id", "amount_db",
                         "attack_ms", "release_ms", "merge_gap_ms"})
        track = _int(op, "track_id", 1, _MAX_ID, required=True)
        voice = _int(op, "voice_track_id", 1, _MAX_ID, required=True)
        if track == voice:
            raise _invalid("ducking_automation_create : piste "
                           "musique et piste voix identiques")
        # Bornes exactes du moteur (cmd/mix/ducking.rs) ; les clés
        # absentes restent absentes (null serait refusé par le moteur).
        params = {"track": track, "voice_track": voice}
        for key, hi in (("amount_db", 24), ("attack_ms", 5000),
                        ("release_ms", 10000),
                        ("merge_gap_ms", 10000)):
            value = _num(op, key, 0, hi)
            if value is not None:
                params[key] = value
        return [("automation.ducking", params)]

    raise _invalid(f"opération non traduite : {kind}")


def translate_midi_read_op(op: Mapping) -> tuple:
    """Op de lecture -> (commande moteur, params). Aucune écriture."""
    if not isinstance(op, Mapping):
        raise _invalid("opération de lecture : objet requis")
    kind = op.get("kind")
    if kind == "midi_notes_list":
        _check_keys(op, {"clip_id"})
        return ("midi.notes", {
            "clip": _int(op, "clip_id", 1, _MAX_ID, required=True)})
    if kind == "time_ops_get":
        _check_keys(op, set())
        return ("event.time_ops_window", {})
    raise _invalid(f"lecture MIDI inconnue : {kind!r} (catalogue : "
                   f"{', '.join(MIDI_READ_KINDS)})")


def translate_midi_operations(
        operations: Sequence[Mapping],
        asset_paths: Optional[Mapping[str, Path]] = None,
        *, export_path: Optional[Path] = None) -> list:
    """Lot d'ops -> liste plate de commandes moteur, ordre préservé."""
    commands: list = []
    for op in operations:
        commands.extend(translate_midi_op(
            op, asset_paths, export_path=export_path))
    return commands


def validate_midi_operations(operations: Any) -> list:
    """Validation de forme d'un lot (sans assets réels).

    Les ops à asset sont validées avec un chemin confiné factice,
    revérifiées à l'exécution avec les chemins résolus du bundle —
    même convention que ``soundcraft_tools.validate_operations``.
    ``midi_export`` est validé avec une destination factice.
    """
    if not isinstance(operations, list) or not operations \
            or len(operations) > 200:
        raise _invalid("operations : liste de 1 à 200 opérations "
                       "typées requise")
    for op in operations:
        if not isinstance(op, Mapping):
            raise _invalid("operations : chaque opération est un objet")
        fake = ({op["asset_id"]: Path("/confined")}
                if isinstance(op.get("asset_id"), str) else {})
        translate_midi_op(op, fake, export_path=Path("/confined.mid"))
    return operations


# -- analyse MIDI (notes relues via midi_notes_list) ------------------------

def analyse_midi_notes(notes: Sequence[Mapping], *,
                       ppq: int = PPQ,
                       beats_per_bar: int = 4) -> dict:
    """Analyse déterministe des notes d'un clip (forme ``midi.notes``).

    Accepte les clés moteur (``start``/``length``) ou typées
    (``start_ticks``/``length_ticks``). Aucun jugement musical : des
    comptes mesurés (doublons, chevauchements même hauteur/canal,
    densité par mesure) pour que l'IA vérifie ce qu'elle a écrit.
    """
    if isinstance(ppq, bool) or not isinstance(ppq, int) or ppq < 1:
        raise _invalid("analyse_midi_notes.ppq : entier >= 1 requis")
    if isinstance(beats_per_bar, bool) \
            or not isinstance(beats_per_bar, int) \
            or not 1 <= beats_per_bar <= 64:
        raise _invalid("analyse_midi_notes.beats_per_bar : 1-64 requis")
    clean = []
    for note in notes:
        if not isinstance(note, Mapping):
            raise _invalid("analyse_midi_notes : notes objets requises")
        wrapped = {
            "kind": "analyse_midi_notes",
            "pitch": note.get("pitch"),
            "start_ticks": note.get("start_ticks", note.get("start")),
            "length_ticks": note.get("length_ticks",
                                     note.get("length")),
            "velocity": note.get("velocity", 100),
            "channel": note.get("channel", 0),
        }
        clean.append(_note("analyse_midi_notes", {
            k: v for k, v in wrapped.items() if k != "kind"}))
    if not clean:
        return {"total": 0, "warnings": ["clip sans note"]}
    pitches = [n["pitch"] for n in clean]
    velocities = [n["velocity"] for n in clean]
    start = min(n["start_ticks"] for n in clean)
    end = max(n["start_ticks"] + n["length_ticks"] for n in clean)
    bar_ticks = ppq * beats_per_bar
    keys = Counter((n["pitch"], n["start_ticks"], n["channel"])
                   for n in clean)
    duplicates = sum(c - 1 for c in keys.values() if c > 1)
    overlaps = 0
    by_pitch: dict = {}
    for n in clean:
        by_pitch.setdefault((n["pitch"], n["channel"]), []).append(n)
    for group in by_pitch.values():
        group.sort(key=lambda n: n["start_ticks"])
        furthest_end = -1
        for n in group:
            if n["start_ticks"] < furthest_end:
                overlaps += 1
            furthest_end = max(
                furthest_end, n["start_ticks"] + n["length_ticks"])
    pitch_classes = [0] * 12
    for pitch in pitches:
        pitch_classes[pitch % 12] += 1
    warnings = []
    if duplicates:
        warnings.append(f"{duplicates} note(s) en double "
                        "(même hauteur/début/canal)")
    if overlaps:
        warnings.append(f"{overlaps} chevauchement(s) même hauteur")
    return {
        "total": len(clean),
        "pitch_min": min(pitches), "pitch_max": max(pitches),
        "pitch_mean": round(sum(pitches) / len(pitches), 2),
        "velocity_min": min(velocities),
        "velocity_max": max(velocities),
        "velocity_mean": round(sum(velocities) / len(velocities), 2),
        "start_ticks": start, "end_ticks": end,
        "span_bars": round((end - start) / bar_ticks, 3),
        "notes_per_bar": round(
            len(clean) * bar_ticks / max(end - start, 1), 2),
        "channels": sorted({n["channel"] for n in clean}),
        "pitch_classes": pitch_classes,
        "top_pitches": [
            {"pitch": pitch, "count": count}
            for pitch, count in Counter(pitches).most_common(8)],
        "duplicate_notes": duplicates,
        "overlapping_notes": overlaps,
        "warnings": warnings,
    }


# -- fenêtres de mesure ducking (constat P0 agent-04) -----------------------

def plan_ducking_windows(rms_db: Sequence[Optional[float]], *,
                         hop_s: float, window_s: float = 1.0,
                         silence_db: float = -60.0) -> dict:
    """Fenêtres voix/calme mesurées, pas codées en dur à 0-1 s.

    ``rms_db`` : RMS dBFS par tranche de ``hop_s`` secondes de l'asset
    voix (``None`` = silence). Retourne la fenêtre de ``window_s`` la
    plus énergique (voix) et la moins énergique non chevauchante
    (calme), en ``(start_s, duration_s)`` directement utilisables
    comme ``voice_window``/``quiet_window`` du moteur ducking ffmpeg,
    plus les moyennes et des warnings honnêtes (silence total, pas de
    fenêtre calme distincte). Calcul pur, aucun doublon : aucun
    équivalent n'existe dans ``engines/ffmpeg/ducking.py`` ni côté MCP.
    """
    if isinstance(hop_s, bool) or not isinstance(hop_s, (int, float)) \
            or not math.isfinite(hop_s) or hop_s <= 0:
        raise _invalid("plan_ducking_windows.hop_s : > 0 requis")
    if isinstance(window_s, bool) \
            or not isinstance(window_s, (int, float)) \
            or not math.isfinite(window_s) or window_s <= 0:
        raise _invalid("plan_ducking_windows.window_s : > 0 requis")
    if not isinstance(rms_db, Sequence) or isinstance(rms_db, str) \
            or not rms_db:
        raise _invalid("plan_ducking_windows.rms_db : série non vide "
                       "requise")
    width = max(1, round(window_s / hop_s))
    if width > len(rms_db):
        width = len(rms_db)
    powers = []
    for value in rms_db:
        if value is None:
            powers.append(0.0)
        elif isinstance(value, bool) \
                or not isinstance(value, (int, float)) \
                or not math.isfinite(value) or value > 0:
            raise _invalid("plan_ducking_windows.rms_db : dBFS <= 0 "
                           "ou None requis")
        else:
            powers.append(10 ** (value / 10))
    means = [sum(powers[i:i + width]) / width
             for i in range(len(powers) - width + 1)]

    def to_db(power: float) -> Optional[float]:
        return round(10 * math.log10(power), 2) if power > 0 else None

    voice_idx = max(range(len(means)), key=lambda i: means[i])
    voice_db = to_db(means[voice_idx])
    duration = round(width * hop_s, 3)
    if voice_db is None or voice_db <= silence_db:
        return {"voice_window": None, "quiet_window": None,
                "voice_mean_db": voice_db, "quiet_mean_db": None,
                "warnings": ["voix silencieuse : aucune fenêtre de "
                             "mesure honnête, ducking non prouvable"]}
    quiet_candidates = [i for i in range(len(means))
                        if i + width <= voice_idx
                        or i >= voice_idx + width]
    quiet_idx = min(quiet_candidates, key=lambda i: means[i]) \
        if quiet_candidates else None
    quiet_db = to_db(means[quiet_idx]) if quiet_idx is not None \
        else None
    warnings = []
    quiet_window = None
    if quiet_idx is None or quiet_db is None \
            or voice_db - quiet_db < 3.0:
        warnings.append("pas de fenêtre calme distincte "
                        "(< 3 dB sous la fenêtre voix) : preuve "
                        "hors-voix indisponible")
        quiet_db = quiet_db if quiet_idx is not None else None
    else:
        quiet_window = (round(quiet_idx * hop_s, 3), duration)
    return {
        "voice_window": (round(voice_idx * hop_s, 3), duration),
        "quiet_window": quiet_window,
        "voice_mean_db": voice_db,
        "quiet_mean_db": quiet_db,
        "warnings": warnings,
    }
