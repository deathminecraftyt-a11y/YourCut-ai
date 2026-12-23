"""Validation typée SoundCraft : mixer / automation / inserts (zone agent 02).

Module **disjoint** (vague 2, 2026-12-23) : il ne touche ni au registre,
ni aux scopes, ni au serveur, ni à ``soundcraft_tools.py``. Il fournit la
couche de validation fail-closed qui manquait entre les opérations typées
MCP et les commandes moteur réelles de ``craft/soundcraft``
(``crates/engine/src/cmd/mix.rs`` + ``crates/dsp/src/plugins/``) :

- **Allowlist fermée de plugins** de la zone mixer/inserts : EQ
  (``eq_7band``, ``eq_1band``), ``compressor``, ``de_esser``,
  ``room_reverb``, ``plate_reverb``, ``mod_delay``, ``maximizer``
  (alias MCP ``limiter`` → ``maximizer``). Tout autre id — plugin libre,
  CLAP/VST tiers, chemin — est **refusé**, jamais transmis au moteur.
- **Paramètres bornés** : bornes = bornes moteur ``ParamInfo``,
  resserrées quand le moteur est dangereux pour une IA (rapport
  ``docs/catalogue/agents-20261223/agent-02-soundcraft-mixer-inserts.md``
  §3). Hors bornes = refus typé, **jamais de clamp silencieux** (le clamp
  moteur reste un filet, pas le contrat).
- NaN / infini / booléen à la place d'un nombre / champ inconnu /
  paramètre inconnu : refusés partout.
- ``de_esser.listen=true`` refusé (sidechain audible en rendu final) ;
  ``compressor.limiter=true`` refusé (passer par ``limiter``/maximizer,
  ceiling borné ≤ −0,3 dB, aligné cible crête ≤ −1 dBFS du skill
  ``video-sound-design``).
- Automation bornée **par lane** : le moteur ``automation.set_point`` ne
  borne pas ``value`` (trou P0 du rapport) ; ici volume −60..+12 dB,
  pan −1..1, mute 0/1, send level −60..+6, paramètre de plugin aux
  bornes du catalogue ci-dessus. La lane plugin exige le plugin typé
  (``plugin`` + ``param``) pour connaître ses bornes : pas de chaîne
  libre ``plugin:a:<id>`` acceptée de l'appelant.
- Aucun sidechain externe n'est promis : le compresseur moteur n'a qu'un
  HPF de sidechain interne ; le ducking voix passe par
  ``automation.ducking`` (automation de volume écrite par le moteur).

Sortie : ``translate_mixer_operation(op)`` → ``{"commands": [(id, params),
...], "warnings": [...]}`` où chaque ``id`` est une commande moteur réelle
allowlistée (``mix.*`` / ``automation.*``). L'exécution, l'approbation du
plan et les scopes restent la responsabilité de l'intégrateur (voir
rapport vague2-agent-02) : ce module ne lance aucun processus.
"""
from __future__ import annotations

import math
from typing import Any, Mapping, Optional

__all__ = [
    "MixerOpsError", "PLUGIN_CATALOG", "PLUGIN_ALIASES", "OPERATION_KINDS",
    "AUTOMATION_MODES", "plugin_catalog", "validate_plugin_params",
    "translate_mixer_operation",
]


class MixerOpsError(Exception):
    """Refus typé de validation, sans chemin serveur dans le message."""

    def __init__(self, code: str, message_fr: str):
        super().__init__(message_fr)
        self.code = code
        self.message_fr = message_fr


def _invalid(msg: str) -> MixerOpsError:
    return MixerOpsError("invalid_argument", msg)


# -- catalogue plugins (bornes MCP resserrées, défauts moteur) --------------
# kind: "float" (lo, hi, défaut, unité) | "toggle" (bool) |
#       "slope" (6/12/18/24 dB/oct -> index moteur 0..3) |
#       "eq1_type" (nom -> index moteur) | "forbidden_true" (toggle refusé si vrai)

def _f(lo, hi, default, unit):
    return {"kind": "float", "min": lo, "max": hi,
            "default": default, "unit": unit}


def _t(default=False):
    return {"kind": "toggle", "default": default}


_SLOPE = {"kind": "slope", "choices_db_per_oct": (6, 12, 18, 24),
          "default": 12}
_EQ1_TYPES = ("peak", "low_shelf", "high_shelf", "high_pass",
              "low_pass", "notch", "band_pass")

PLUGIN_CATALOG: dict = {
    "eq_7band": {
        "input_gain": _f(-12, 12, 0, "dB"),          # moteur ±24
        "hpf_on": _t(False),
        "hpf_freq": _f(10, 2000, 80, "Hz"),
        "hpf_slope": dict(_SLOPE),
        "low_shelf_freq": _f(20, 1000, 100, "Hz"),
        "low_shelf_gain": _f(-18, 18, 0, "dB"),      # moteur ±24
        "low_shelf_q": _f(0.3, 2, 0.707, ""),
        "low_mid_freq": _f(20, 2000, 250, "Hz"),
        "low_mid_gain": _f(-18, 18, 0, "dB"),
        "low_mid_q": _f(0.3, 10, 1, ""),             # moteur 0.1..10
        "mid_freq": _f(100, 8000, 1000, "Hz"),
        "mid_gain": _f(-18, 18, 0, "dB"),
        "mid_q": _f(0.3, 10, 1, ""),
        "high_mid_freq": _f(500, 20000, 4000, "Hz"),
        "high_mid_gain": _f(-18, 18, 0, "dB"),
        "high_mid_q": _f(0.3, 10, 1, ""),
        "high_shelf_freq": _f(1000, 20000, 8000, "Hz"),
        "high_shelf_gain": _f(-18, 18, 0, "dB"),
        "high_shelf_q": _f(0.3, 2, 0.707, ""),
        "lpf_on": _t(False),
        "lpf_freq": _f(1000, 20000, 18000, "Hz"),
        "lpf_slope": dict(_SLOPE),
        "output_gain": _f(-12, 12, 0, "dB"),
    },
    "eq_1band": {
        "type": {"kind": "eq1_type", "choices": _EQ1_TYPES,
                 "default": "peak"},
        "freq": _f(20, 20000, 1000, "Hz"),
        "gain": _f(-18, 18, 0, "dB"),                # moteur ±24
        "q": _f(0.3, 10, 1, ""),
        "output_gain": _f(-12, 12, 0, "dB"),
    },
    "compressor": {
        "threshold": _f(-48, 0, -20, "dB"),          # moteur −60..0
        "ratio": _f(1, 20, 4, ":1"),                 # moteur 1..100
        "attack": _f(0.1, 300, 10, "ms"),            # moteur 0.01..300
        "release": _f(10, 1000, 100, "ms"),          # moteur 5..3000
        "knee": _f(0, 24, 6, "dB"),
        "makeup": _f(0, 24, 0, "dB"),                # moteur 0..40
        "sc_hpf_on": _t(False),
        "sc_hpf_freq": _f(20, 500, 100, "Hz"),
        # Limiter du compresseur : refusé ici, utiliser "limiter"
        # (maximizer, ceiling borné). False explicite toléré.
        "limiter": {"kind": "forbidden_true",
                    "hint": "utiliser le plugin limiter (maximizer)"},
        "lookahead": _f(0, 10, 0, "ms"),
        "mix": _f(0, 100, 100, "%"),
    },
    "de_esser": {
        "freq": _f(3000, 12000, 6000, "Hz"),         # moteur 2000..16000
        "range": _f(0, 20, 10, "dB"),                # moteur 0..40
        "threshold": _f(-48, 0, -30, "dB"),          # moteur −60..0
        "listen": {"kind": "forbidden_true",
                   "hint": "listen rend le sidechain audible : interdit"},
    },
    "room_reverb": {
        "mix": _f(0, 100, 25, "%"),
        "pre_delay": _f(0, 250, 10, "ms"),
        "decay": _f(0.1, 10, 1.2, "s"),              # moteur 0.1..20
        "size": _f(0, 100, 50, "%"),
        "damping": _f(1000, 20000, 6000, "Hz"),
        "diffusion": _f(0, 100, 70, "%"),
        "width": _f(0, 100, 100, "%"),
        "low_cut": _f(20, 1000, 20, "Hz"),
    },
    "plate_reverb": {
        "mix": _f(0, 100, 30, "%"),
        "pre_delay": _f(0, 250, 20, "ms"),
        "decay": _f(0.1, 10, 2.5, "s"),
        "size": _f(0, 100, 50, "%"),
        "damping": _f(1000, 20000, 10000, "Hz"),
        "diffusion": _f(0, 100, 85, "%"),
        "width": _f(0, 100, 100, "%"),
        "low_cut": _f(20, 1000, 20, "Hz"),
    },
    "mod_delay": {
        "time": _f(1, 2000, 250, "ms"),
        "feedback": _f(-90, 90, 30, "%"),            # moteur ±99
        "mix": _f(0, 100, 30, "%"),
        "mod_rate": _f(0.01, 10, 0.5, "Hz"),
        "mod_depth": _f(0, 100, 0, "%"),
        "lpf": _f(500, 20000, 12000, "Hz"),
    },
    "maximizer": {
        "threshold": _f(-24, 0, 0, "dB"),            # moteur −30..0
        # Ceiling jamais au-dessus de −0,3 dB ; défaut MCP conseillé −1,0
        # (cible crête ≤ −1 dBFS du skill), défaut moteur −0,3 conservé
        # dans le catalogue, avertissement si > −1.
        "ceiling": _f(-12, -0.3, -0.3, "dB"),
        "release": _f(1, 1000, 50, "ms"),
    },
}

# Alias MCP unique du rapport §3 : "limiter" -> maximizer (brickwall).
PLUGIN_ALIASES = {"limiter": "maximizer"}

AUTOMATION_MODES = ("off", "read", "touch", "latch", "touch/latch",
                    "write", "trim")

OPERATION_KINDS = (
    "strip_update", "insert_create", "insert_update", "insert_delete",
    "insert_bypass", "insert_move", "send_create", "send_update",
    "send_delete", "automation_set", "automation_write_range",
    "automation_clear", "automation_ducking",
)

_MAX_AT_SAMPLES = 48000 * 86400  # 24 h à 48 kHz, borne de sanité


def plugin_catalog() -> dict:
    """Catalogue lisible (lecture seule) : ids + params + bornes MCP."""
    return {
        "plugins": {pid: {name: dict(spec) for name, spec in params.items()}
                    for pid, params in PLUGIN_CATALOG.items()},
        "aliases": dict(PLUGIN_ALIASES),
    }


# -- helpers de validation ---------------------------------------------------

def _check_keys(op: Mapping, allowed: set, ctx: str) -> None:
    unknown = set(op) - allowed
    if unknown:
        raise _invalid(f"{ctx} : champ(s) inconnu(s) "
                       f"{sorted(map(str, unknown))} "
                       f"(autorisés : {sorted(allowed)})")


def _num(value: Any, lo: float, hi: float, ctx: str) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)) \
            or not math.isfinite(value) or not lo <= value <= hi:
        raise _invalid(f"{ctx} : nombre fini dans [{lo}, {hi}] requis "
                       f"(reçu {value!r})")
    return value


def _int(value: Any, lo: int, hi: int, ctx: str) -> int:
    _num(value, lo, hi, ctx)
    if int(value) != value:
        raise _invalid(f"{ctx} : entier requis (reçu {value!r})")
    return int(value)


def _bool(value: Any, ctx: str) -> bool:
    if not isinstance(value, bool):
        raise _invalid(f"{ctx} : booléen requis (reçu {value!r})")
    return value


def _track(op: Mapping, ctx: str, key: str = "track_id") -> int:
    if key not in op:
        raise _invalid(f"{ctx}.{key} requis (id de piste entier)")
    return _int(op[key], 1, 10 ** 6, f"{ctx}.{key}")


def _slot(op: Mapping, ctx: str, key: str = "slot",
          required: bool = True) -> Optional[int]:
    if key not in op or op[key] is None:
        if required:
            raise _invalid(f"{ctx}.{key} requis (entier 0..9)")
        return None
    return _int(op[key], 0, 9, f"{ctx}.{key}")


def _resolve_plugin(plugin_id: Any, ctx: str) -> str:
    if not isinstance(plugin_id, str) or not plugin_id:
        raise _invalid(f"{ctx} : plugin_id (chaîne) requis")
    resolved = PLUGIN_ALIASES.get(plugin_id, plugin_id)
    if resolved not in PLUGIN_CATALOG:
        raise _invalid(
            f"{ctx} : plugin {plugin_id!r} refusé — allowlist fermée "
            f"{sorted(PLUGIN_CATALOG)} + alias {sorted(PLUGIN_ALIASES)} ; "
            "aucun plugin libre/tiers n'est transmis au moteur")
    return resolved


def validate_plugin_params(plugin_id: Any, params: Any,
                           ctx: str = "insert") -> tuple:
    """(plugin moteur, params moteur nettoyés, warnings). Fail-closed."""
    plugin = _resolve_plugin(plugin_id, ctx)
    if params is None:
        params = {}
    if not isinstance(params, Mapping):
        raise _invalid(f"{ctx}.params : objet requis")
    specs = PLUGIN_CATALOG[plugin]
    clean: dict = {}
    warnings: list = []
    for name, value in params.items():
        spec = specs.get(name)
        if spec is None:
            raise _invalid(f"{ctx} : {plugin} n'a pas de paramètre "
                           f"{name!r} (catalogue : {sorted(specs)})")
        kind = spec["kind"]
        pctx = f"{ctx}.params.{name}"
        if kind == "float":
            clean[name] = _num(value, spec["min"], spec["max"], pctx)
        elif kind == "toggle":
            clean[name] = 1 if _bool(value, pctx) else 0
        elif kind == "forbidden_true":
            if _bool(value, pctx):
                raise _invalid(f"{pctx}=true refusé : {spec['hint']}")
            clean[name] = 0
        elif kind == "slope":
            slope = _int(value, 6, 24, pctx)
            if slope not in spec["choices_db_per_oct"]:
                raise _invalid(f"{pctx} : pente 6|12|18|24 dB/oct requise")
            clean[name] = spec["choices_db_per_oct"].index(slope)
        elif kind == "eq1_type":
            if value not in spec["choices"]:
                raise _invalid(f"{pctx} : type parmi "
                               f"{list(spec['choices'])} requis")
            clean[name] = spec["choices"].index(value)
        else:  # pragma: no cover - catalogue interne
            raise _invalid(f"{pctx} : type de paramètre interne inconnu")
    # Avertissements métier (skill : mesurer, ne pas salir le mix).
    if plugin in ("room_reverb", "plate_reverb", "mod_delay") \
            and clean.get("mix", 0) > 50:
        warnings.append(
            f"{plugin} en insert avec mix {clean['mix']} % > 50 : "
            "préférer un send vers un bus (mix 100 % sur le bus)")
    if plugin in ("room_reverb", "plate_reverb") \
            and "low_cut" in clean and clean["low_cut"] < 150:
        warnings.append(
            f"{plugin} low_cut {clean['low_cut']} Hz < 150 Hz : risque "
            "de salir les graves (recette ≥ 150 Hz)")
    if plugin == "eq_7band":
        positive = sum(v for k, v in clean.items()
                       if k.endswith("_gain") and k not in
                       ("input_gain", "output_gain") and v > 0)
        if positive > 12:
            warnings.append(
                f"eq_7band : cumul de gains positifs {positive:g} dB "
                "> 12 dB, risque de saturation (baisser output_gain)")
    if plugin == "maximizer" and clean.get("ceiling", -1) > -1:
        warnings.append(
            f"maximizer ceiling {clean['ceiling']} dB > −1 dB : cible "
            "crête ≤ −1 dBFS du skill non tenue (−1,0 conseillé)")
    return plugin, clean, warnings


# -- strip / inserts / sends -------------------------------------------------

def _strip_update(op: Mapping, pan_len: Optional[int] = None) -> tuple:
    ctx = "strip_update"
    _check_keys(op, {"kind", "track_id", "volume_db", "trim_db", "pan",
                     "pan_index", "mute", "solo", "solo_safe",
                     "phase_invert", "automation_mode"}, ctx)
    track = _track(op, ctx)
    commands: list = []
    if "volume_db" in op:
        commands.append(("mix.volume", {
            "tracks": [track],
            "db": _num(op["volume_db"], -60, 12, f"{ctx}.volume_db")}))
    if "trim_db" in op:
        commands.append(("mix.trim", {
            "tracks": [track],
            "db": _num(op["trim_db"], -24, 24, f"{ctx}.trim_db")}))
    if "pan" in op:
        pan = _num(op["pan"], -1, 1, f"{ctx}.pan")
        if "pan_index" in op:
            index = _int(op["pan_index"], 0, 1, f"{ctx}.pan_index")
            if pan_len == 1 and index == 1:
                raise _invalid(f"{ctx}.pan_index : piste mono, "
                               "seul l'index 0 existe")
            commands.append(("mix.pan", {"tracks": [track], "pan": pan,
                                         "index": index}))
        elif pan_len == 2:
            # Balance stéréo à largeur préservée, même convention que
            # track_mix (_pan_commands) : pan=0 -> [-1, +1],
            # pan=-0.5 -> [-1, 0], pan=+1 -> [+1, +1].
            left = -1.0 + 2.0 * max(pan, 0.0)
            right = 1.0 + 2.0 * min(pan, 0.0)
            commands.append(("mix.pan", {"tracks": [track],
                                         "pan": left, "index": 0}))
            commands.append(("mix.pan", {"tracks": [track],
                                         "pan": right, "index": 1}))
        elif pan_len is not None and pan_len > 2:
            raise _invalid(f"{ctx}.pan : format surround non supporté "
                           "sans pan_index (mono/stéréo seulement)")
        else:
            # Mono, ou forme seulement sans session lue (pan_len
            # None) : un seul panner index 0. Le pré-vol
            # d'apply_operations régénère les commandes avec le
            # format réel avant toute exécution.
            commands.append(("mix.pan", {"tracks": [track],
                                         "pan": pan, "index": 0}))
    elif "pan_index" in op:
        raise _invalid(f"{ctx}.pan_index sans pan")
    for field, command in (("mute", "mix.mute"), ("solo", "mix.solo"),
                           ("solo_safe", "mix.solo_safe"),
                           ("phase_invert", "mix.phase_invert")):
        if field in op:
            commands.append((command, {
                "tracks": [track],
                "value": _bool(op[field], f"{ctx}.{field}")}))
    if "automation_mode" in op:
        mode = op["automation_mode"]
        if mode not in AUTOMATION_MODES:
            raise _invalid(f"{ctx}.automation_mode : parmi "
                           f"{list(AUTOMATION_MODES)} requis")
        commands.append(("mix.automation_mode",
                         {"tracks": [track], "mode": mode}))
    if not commands:
        raise _invalid(f"{ctx} : aucun réglage fourni")
    return commands, []


def _insert_create(op: Mapping) -> tuple:
    ctx = "insert_create"
    _check_keys(op, {"kind", "track_id", "slot", "plugin_id", "params"}, ctx)
    plugin, params, warnings = validate_plugin_params(
        op.get("plugin_id"), op.get("params"), ctx)
    command: dict = {"track": _track(op, ctx), "plugin": plugin}
    slot = _slot(op, ctx, required=False)
    if slot is not None:
        command["slot"] = slot
    if params:
        command["params"] = params
    return [("mix.insert", command)], warnings


def _insert_update(op: Mapping) -> tuple:
    ctx = "insert_update"
    _check_keys(op, {"kind", "track_id", "slot", "plugin_id", "params",
                     "bypass"}, ctx)
    # plugin_id exigé : sans lui, impossible de borner les params.
    plugin, params, warnings = validate_plugin_params(
        op.get("plugin_id"), op.get("params"), ctx)
    track, slot = _track(op, ctx), _slot(op, ctx)
    commands: list = []
    if params:
        commands.append(("mix.insert_params",
                         {"track": track, "slot": slot, "params": params}))
    if "bypass" in op:
        commands.append(("mix.insert_bypass", {
            "track": track, "slot": slot,
            "value": _bool(op["bypass"], f"{ctx}.bypass")}))
    if not commands:
        raise _invalid(f"{ctx} : params ou bypass requis")
    _ = plugin  # bornes vérifiées ; le moteur relit le plugin du slot
    return commands, warnings


def _insert_delete(op: Mapping) -> tuple:
    ctx = "insert_delete"
    _check_keys(op, {"kind", "track_id", "slot"}, ctx)
    return [("mix.insert_remove",
             {"track": _track(op, ctx), "slot": _slot(op, ctx)})], []


def _insert_bypass(op: Mapping) -> tuple:
    ctx = "insert_bypass"
    _check_keys(op, {"kind", "track_id", "slot", "bypass"}, ctx)
    if "bypass" not in op:
        raise _invalid(f"{ctx}.bypass requis (booléen explicite, "
                       "pas de bascule implicite)")
    return [("mix.insert_bypass", {
        "track": _track(op, ctx), "slot": _slot(op, ctx),
        "value": _bool(op["bypass"], f"{ctx}.bypass")})], []


def _insert_move(op: Mapping) -> tuple:
    ctx = "insert_move"
    _check_keys(op, {"kind", "track_id", "from_slot", "to_slot"}, ctx)
    src = _slot(op, ctx, "from_slot")
    dst = _slot(op, ctx, "to_slot")
    if src == dst:
        raise _invalid(f"{ctx} : from_slot == to_slot ({src})")
    return [("mix.insert_move", {"track": _track(op, ctx),
                                 "from": src, "to": dst})], []


def _bus_name(op: Mapping, ctx: str) -> str:
    bus = op.get("bus")
    if not isinstance(bus, str) or not bus.strip() or len(bus) > 64 \
            or any(ord(c) < 32 for c in bus):
        raise _invalid(f"{ctx}.bus : nom de bus existant requis "
                       "(chaîne 1..64, sans caractère de contrôle)")
    return bus


def _send_create(op: Mapping) -> tuple:
    ctx = "send_create"
    _check_keys(op, {"kind", "track_id", "slot", "bus", "level_db",
                     "pre_fader"}, ctx)
    command: dict = {"track": _track(op, ctx), "bus": _bus_name(op, ctx)}
    slot = _slot(op, ctx, required=False)
    if slot is not None:
        command["slot"] = slot
    if "level_db" in op:
        command["level_db"] = _num(op["level_db"], -60, 6,
                                   f"{ctx}.level_db")
    if "pre_fader" in op:
        command["pre_fader"] = _bool(op["pre_fader"], f"{ctx}.pre_fader")
    return [("mix.send", command)], []


def _send_update(op: Mapping) -> tuple:
    ctx = "send_update"
    _check_keys(op, {"kind", "track_id", "slot", "level_db", "pan",
                     "mute", "pre_fader"}, ctx)
    command: dict = {"track": _track(op, ctx), "slot": _slot(op, ctx)}
    if "level_db" in op:
        command["db"] = _num(op["level_db"], -60, 6, f"{ctx}.level_db")
    if "pan" in op:
        command["pan"] = _num(op["pan"], -1, 1, f"{ctx}.pan")
    if "mute" in op:
        command["mute"] = _bool(op["mute"], f"{ctx}.mute")
    if "pre_fader" in op:
        command["pre_fader"] = _bool(op["pre_fader"], f"{ctx}.pre_fader")
    if len(command) == 2:
        raise _invalid(f"{ctx} : aucun réglage fourni")
    return [("mix.send_level", command)], []


def _send_delete(op: Mapping) -> tuple:
    ctx = "send_delete"
    _check_keys(op, {"kind", "track_id", "slot"}, ctx)
    return [("mix.send_remove",
             {"track": _track(op, ctx), "slot": _slot(op, ctx)})], []


# -- automation bornée par lane ----------------------------------------------

def _lane(op: Mapping, ctx: str) -> tuple:
    """(param moteur, (lo, hi) | 'binary', warnings) depuis une lane typée.

    Formes acceptées (jamais de chaîne libre) :
    ``{"lane": "volume"|"pan"|"mute"}``,
    ``{"lane": "send_level"|"send_pan"|"send_mute", "slot": 0..9}``,
    ``{"lane": "plugin", "slot": 0..9, "plugin_id": ..., "param": ...}``.
    """
    lane = op.get("lane")
    if lane == "volume":
        _check_keys(op, {"kind", "track_id", "lane", "points", "value",
                         "start_samples", "end_samples"}, ctx)
        return "volume", (-60.0, 12.0), []
    if lane == "pan":
        _check_keys(op, {"kind", "track_id", "lane", "points", "value",
                         "start_samples", "end_samples"}, ctx)
        return "pan", (-1.0, 1.0), []
    if lane == "mute":
        _check_keys(op, {"kind", "track_id", "lane", "points", "value",
                         "start_samples", "end_samples"}, ctx)
        return "mute", "binary", []
    if lane in ("send_level", "send_pan", "send_mute"):
        _check_keys(op, {"kind", "track_id", "lane", "slot", "points",
                         "value", "start_samples", "end_samples"}, ctx)
        slot = _slot(op, ctx)
        letter = chr(ord("a") + slot)
        suffix = {"send_level": "level", "send_pan": "pan",
                  "send_mute": "mute"}[lane]
        bounds = {"send_level": (-60.0, 6.0), "send_pan": (-1.0, 1.0),
                  "send_mute": "binary"}[lane]
        return f"send_{letter}_{suffix}", bounds, []
    if lane == "plugin":
        _check_keys(op, {"kind", "track_id", "lane", "slot", "plugin_id",
                         "param", "points", "value", "start_samples",
                         "end_samples"}, ctx)
        slot = _slot(op, ctx)
        plugin = _resolve_plugin(op.get("plugin_id"), ctx)
        param = op.get("param")
        spec = PLUGIN_CATALOG[plugin].get(param) \
            if isinstance(param, str) else None
        if spec is None:
            raise _invalid(f"{ctx}.param : paramètre de {plugin} requis "
                           f"(catalogue : {sorted(PLUGIN_CATALOG[plugin])})")
        if spec["kind"] == "float":
            bounds: Any = (float(spec["min"]), float(spec["max"]))
        elif spec["kind"] == "toggle":
            bounds = "binary"
        else:
            raise _invalid(f"{ctx}.param : {param} ({spec['kind']}) non "
                           "automatisable par cette couche")
        letter = chr(ord("a") + slot)
        return f"plugin:{letter}:{param}", bounds, []
    raise _invalid(f"{ctx}.lane : volume|pan|mute|send_level|send_pan|"
                   "send_mute|plugin requis (lane typée, pas de chaîne "
                   "libre)")


def _lane_value(value: Any, bounds: Any, ctx: str) -> float:
    if bounds == "binary":
        if isinstance(value, bool):
            return 1.0 if value else 0.0
        return float(_int(value, 0, 1, ctx))
    return _num(value, bounds[0], bounds[1], ctx)


def _automation_set(op: Mapping) -> tuple:
    ctx = "automation_set"
    param, bounds, warnings = _lane(op, ctx)
    track = _track(op, ctx)
    points = op.get("points")
    if not isinstance(points, list) or not 1 <= len(points) <= 512:
        raise _invalid(f"{ctx}.points : liste de 1 à 512 points requise")
    commands: list = []
    previous = -1
    for i, point in enumerate(points):
        if not isinstance(point, Mapping):
            raise _invalid(f"{ctx}.points[{i}] : objet requis")
        _check_keys(point, {"at_samples", "value"}, f"{ctx}.points[{i}]")
        if "at_samples" not in point or "value" not in point:
            raise _invalid(f"{ctx}.points[{i}] : at_samples et value requis")
        at = _int(point["at_samples"], 0, _MAX_AT_SAMPLES,
                  f"{ctx}.points[{i}].at_samples")
        if at <= previous:
            raise _invalid(f"{ctx}.points : at_samples strictement "
                           f"croissants requis ({at} après {previous})")
        previous = at
        commands.append(("automation.set_point", {
            "track": track, "param": param, "at": at,
            "value": _lane_value(point["value"], bounds,
                                 f"{ctx}.points[{i}].value")}))
    return commands, warnings


def _automation_write_range(op: Mapping) -> tuple:
    ctx = "automation_write_range"
    param, bounds, warnings = _lane(op, ctx)
    if "value" not in op:
        raise _invalid(f"{ctx}.value requis")
    command: dict = {"track": _track(op, ctx), "param": param,
                     "value": _lane_value(op["value"], bounds,
                                          f"{ctx}.value")}
    start = end = None
    if "start_samples" in op:
        start = _int(op["start_samples"], 0, _MAX_AT_SAMPLES,
                     f"{ctx}.start_samples")
        command["start"] = start
    if "end_samples" in op:
        end = _int(op["end_samples"], 0, _MAX_AT_SAMPLES,
                   f"{ctx}.end_samples")
        command["end"] = end
    if start is not None and end is not None and end < start:
        raise _invalid(f"{ctx} : end_samples < start_samples")
    return [("automation.write_range", command)], warnings


def _automation_clear(op: Mapping) -> tuple:
    ctx = "automation_clear"
    _check_keys(op, {"kind", "track_id", "lane", "slot", "plugin_id",
                     "param", "start_samples", "end_samples"}, ctx)
    command: dict = {"track": _track(op, ctx)}
    if "lane" in op:
        param, _bounds, _w = _lane(op, ctx)
        command["param"] = param
    start = end = None
    if "start_samples" in op:
        start = _int(op["start_samples"], 0, _MAX_AT_SAMPLES,
                     f"{ctx}.start_samples")
        command["start"] = start
    if "end_samples" in op:
        end = _int(op["end_samples"], 0, _MAX_AT_SAMPLES,
                   f"{ctx}.end_samples")
        command["end"] = end
    if start is not None and end is not None and end < start:
        raise _invalid(f"{ctx} : end_samples < start_samples")
    return [("automation.clear", command)], []


def _automation_ducking(op: Mapping) -> tuple:
    ctx = "automation_ducking"
    _check_keys(op, {"kind", "track_id", "voice_track_id", "amount_db",
                     "attack_ms", "release_ms", "merge_gap_ms"}, ctx)
    track = _track(op, ctx)
    voice = _track(op, ctx, "voice_track_id")
    if track == voice:
        raise _invalid(f"{ctx} : track_id == voice_track_id ({track})")
    command: dict = {"track": track, "voice_track": voice}
    # Bornes rapport §3 (moteur : amount 0..24, attack 0..5000,
    # release/merge 0..10000) ; défauts moteur 10 dB/100/400/250 ms
    # (≈ ducking voix −10 dB du skill) si absents.
    if "amount_db" in op:
        command["amount_db"] = _num(op["amount_db"], 0, 24,
                                    f"{ctx}.amount_db")
    if "attack_ms" in op:
        command["attack_ms"] = _num(op["attack_ms"], 1, 1000,
                                    f"{ctx}.attack_ms")
    if "release_ms" in op:
        command["release_ms"] = _num(op["release_ms"], 10, 5000,
                                     f"{ctx}.release_ms")
    if "merge_gap_ms" in op:
        command["merge_gap_ms"] = _num(op["merge_gap_ms"], 0, 5000,
                                       f"{ctx}.merge_gap_ms")
    return [("automation.ducking", command)], []


_HANDLERS = {
    "strip_update": _strip_update,
    "insert_create": _insert_create,
    "insert_update": _insert_update,
    "insert_delete": _insert_delete,
    "insert_bypass": _insert_bypass,
    "insert_move": _insert_move,
    "send_create": _send_create,
    "send_update": _send_update,
    "send_delete": _send_delete,
    "automation_set": _automation_set,
    "automation_write_range": _automation_write_range,
    "automation_clear": _automation_clear,
    "automation_ducking": _automation_ducking,
}


def translate_mixer_operation(op: Any,
                              pan_len: Optional[int] = None) -> dict:
    """Opération typée mixer/automation/insert → commandes moteur réelles.

    Refus fail-closed (``MixerOpsError`` code ``invalid_argument``) pour
    toute forme hors contrat ; rien n'est exécuté ici.
    ``pan_len`` = nombre de panners de la piste visée (1 mono, 2
    stéréo), fourni par le pré-vol de l'intégrateur pour
    ``strip_update`` ; ``None`` = validation de forme seulement.
    """
    if not isinstance(op, Mapping):
        raise _invalid("opération : objet requis")
    kind = op.get("kind")
    handler = _HANDLERS.get(kind) if isinstance(kind, str) else None
    if handler is None:
        raise _invalid(f"opération inconnue : {kind!r} "
                       f"(catalogue : {', '.join(OPERATION_KINDS)})")
    if kind == "strip_update":
        commands, warnings = _strip_update(op, pan_len)
    else:
        commands, warnings = handler(op)
    return {"kind": kind, "commands": commands, "warnings": warnings}
