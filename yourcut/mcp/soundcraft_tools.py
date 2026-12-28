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

Correctifs P0 vague 2 (2026-12-23, audit agent 01) : positions
``at_s``/``start_s``/``end_s`` envoyées en ``{"seconds": x}`` (un
nombre brut = samples côté moteur) ; pan mono = 1 panner, pan stéréo
= balance à largeur préservée (+ ``pan_left``/``pan_right``
explicites, à ajouter au schéma registre) ; aucun ``or <défaut>``
(``level_db=0`` reste 0 dB) ; undo/redo entre lots par snapshots
``audio/history/`` (la pile moteur meurt avec chaque processus CLI) ;
nom de session conservé (fichier ``<nom>.scraft`` + pointeur
``audio/session.pointer.json``, repli legacy ``session.scraft``) ;
validation avant approbation contre le catalogue plugins réel
(id + bornes min/max), processus fermés, champs inconnus refusés,
``track_input`` limité à ``none`` + bus existants (pré-vol sur
l'état réel de la session avant toute commande du lot).
"""
from __future__ import annotations

import copy
import json
import math
import os
import re
import shutil
import subprocess
import threading
from pathlib import Path
from typing import Any, Mapping, Optional, Sequence

__all__ = [
    "SoundcraftError", "find_binary", "engine_info", "plugin_catalog",
    "command_catalog", "create_session", "inspect_session",
    "apply_operations", "bounce", "OPERATION_KINDS", "PROCESS_KINDS",
]

_TIMEOUT_S = 300.0
_MAX_OUTPUT = 8 * 1024 * 1024
# Vague 10 : cap lanceur. Au plus 2 processus moteur simultanés dans
# ce processus (lectures coûteuses comprises : inspect, catalogues,
# bounce) ; attente bornée puis refus typé `engine_busy`, jamais une
# file illimitée qui sature la machine. Plafond de taille des
# arguments (un lot d'opérations géant est refusé avant lancement).
_MAX_ENGINE_PROCS = 2
_ENGINE_WAIT_S = 30.0
_MAX_ARGS_BYTES = 1024 * 1024
_ENGINE_SEMAPHORE = threading.BoundedSemaphore(_MAX_ENGINE_PROCS)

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
    # Vague 3 : ops MIDI/mixer des modules disjoints vague 2,
    # branchées ici (une seule implémentation par sujet ; les
    # doublons insert_*/send_*/automation_set restent ceux-ci).
    "strip_update", "insert_bypass", "insert_move", "send_delete",
    "automation_write_range", "automation_clear",
    "automation_ducking",
    "midi_notes_create", "midi_step_pattern_create",
    "midi_note_edit", "midi_notes_delete", "midi_notes_move",
    "midi_notes_velocity", "midi_quantize", "midi_transpose",
    "midi_velocity_change", "midi_duration_change",
    "midi_remove_duplicates", "midi_split_notes",
    "instrument_set", "instrument_param_set", "instrument_transfer",
    "sampler_load", "sampler_clear",
    "meter_set", "key_change_create", "midi_import",
    "ducking_automation_create",
    # Vague 9 : midi_export branché, destination = artefact confiné
    # fourni par l'intégrateur (jamais un chemin de l'appelant).
    "midi_export",
)
_MIXER_KINDS = frozenset({
    "strip_update", "insert_bypass", "insert_move", "send_delete",
    "automation_write_range", "automation_clear",
    "automation_ducking"})
_MIDI_KINDS = frozenset({
    "midi_notes_create", "midi_step_pattern_create",
    "midi_note_edit", "midi_notes_delete", "midi_notes_move",
    "midi_notes_velocity", "midi_quantize", "midi_transpose",
    "midi_velocity_change", "midi_duration_change",
    "midi_remove_duplicates", "midi_split_notes",
    "instrument_set", "instrument_param_set", "instrument_transfer",
    "sampler_load", "sampler_clear", "meter_set",
    "key_change_create", "midi_import",
    "ducking_automation_create", "midi_export"})

_TRACK_KINDS = ("audio", "aux", "master", "midi", "instrument", "vca",
                "folder")
_FADE_SHAPES = ("linear", "equal power", "s-curve", "exponential",
                "logarithmic")
_LOUDNESS_PRESETS = ("shorts-youtube", "podcast", "broadcast-ebu-r128")
_HISTORY_MAX = 50

# Champs acceptés par opération typée : tout le reste est refusé
# (fail-closed) plutôt qu'ignoré silencieusement.
_ALLOWED_FIELDS = {
    "track_create": {"kind", "track_kind", "name", "format",
                     "instrument"},
    "track_mix": {"kind", "track_id", "volume_db", "pan", "pan_left",
                  "pan_right", "mute", "solo"},
    "track_input": {"kind", "track_id", "input"},
    "bus_create": {"kind", "name", "format"},
    "clip_import": {"kind", "asset_id", "track_id", "at_s"},
    "clip_gain": {"kind", "clip_id", "gain_db"},
    "fade_create": {"kind", "clip_id", "side", "length_samples",
                    "shape"},
    "insert_create": {"kind", "track_id", "slot", "plugin_id",
                      "params"},
    "insert_update": {"kind", "track_id", "slot", "params"},
    "insert_delete": {"kind", "track_id", "slot"},
    "send_create": {"kind", "track_id", "slot", "bus", "level_db",
                    "pre_fader"},
    "send_update": {"kind", "track_id", "slot", "level_db"},
    "automation_set": {"kind", "track_id", "param", "at_samples",
                       "value"},
    "tempo_set": {"kind", "bpm", "at_s"},
    "marker_create": {"kind", "name", "at_s"},
    "midi_clip_create": {"kind", "track_id", "start_samples",
                         "length_samples"},
    "midi_note_create": {"kind", "clip_id", "pitch", "start_ticks",
                         "length_ticks", "velocity", "channel"},
    "process_apply": {"kind", "process", "clip_id", "params"},
    "undo": {"kind"},
    "redo": {"kind"},
}

# Paramètres fermés des processus AudioSuite non-plugin (bornes =
# clamps moteur de crates/engine/src/cmd/audiosuite.rs, resserrées
# quand le moteur ne borne pas, ex. normalize target_db).
_PROCESS_PARAMS = {
    "normalize": {"target_db": (-60.0, 0.0)},
    "reverse": {},
    "invert": {},
    "duplicate": {},
    "gain": {"db": (-60.0, 36.0)},
    "time_stretch": {"ratio": (0.25, 4.0)},
    "pitch_shift": {"semitones": (-24.0, 24.0)},
    "varispeed": {"speed": (0.25, 4.0)},
    "speed_ramp": {"change": (0.0, 1.0), "selection": (0.0, 1.0),
                   "fades": (0.0, 1.0)},
}

# Bornes par lane d'automation (le moteur ne borne pas `value`).
_AUTOMATION_BOUNDS = {
    "volume": (-144.0, 12.0),
    "pan": (-1.0, 1.0),
    "mute": (0.0, 1.0),
    "send_a_level": (-144.0, 12.0),
}

# Cache du catalogue plugins (clé : binaire + mtime + taille).
_CATALOG_CACHE: dict = {}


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
    if sum(len(a.encode("utf-8")) for a in args) > _MAX_ARGS_BYTES:
        raise SoundcraftError(
            "invalid_argument",
            "Lot SoundCraft trop volumineux : découpez les "
            "opérations en lots plus petits, rien n'a été exécuté.")
    env = {k: v for k, v in os.environ.items()
           if k in ("PATH", "HOME", "TMPDIR", "LANG", "LC_ALL")}
    if not _ENGINE_SEMAPHORE.acquire(timeout=_ENGINE_WAIT_S):
        raise SoundcraftError(
            "engine_busy",
            "SoundCraft déjà saturé (cap de processus simultanés "
            "atteint) : réessayez dans un instant, rien n'a été "
            "exécuté.")
    try:
        try:
            proc = subprocess.run(
                [str(_binary()), *args], cwd=str(cwd), env=env,
                stdin=subprocess.DEVNULL, capture_output=True, text=True,
                timeout=_TIMEOUT_S, shell=False)
        except subprocess.TimeoutExpired:
            raise SoundcraftError(
                "engine_timeout",
                "SoundCraft n'a pas répondu dans le délai imparti."
            ) from None
        except OSError as exc:
            raise SoundcraftError(
                "engine_unavailable",
                f"SoundCraft non lançable : {type(exc).__name__}."
            ) from None
    finally:
        _ENGINE_SEMAPHORE.release()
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


def _audio_dir(bundle: Path) -> Path:
    return bundle / "audio"


def _pointer_path(bundle: Path) -> Path:
    return _audio_dir(bundle) / "session.pointer.json"


def _read_pointer(bundle: Path) -> Optional[dict]:
    """Pointeur {file, name} écrit par create_session, sinon None."""
    try:
        data = json.loads(_pointer_path(bundle).read_text(
            encoding="utf-8"))
    except (OSError, ValueError):
        return None
    if not isinstance(data, dict):
        return None
    file_name = data.get("file")
    if not isinstance(file_name, str) \
            or Path(file_name).name != file_name \
            or not file_name.endswith(".scraft") \
            or file_name.startswith("."):
        return None
    name = data.get("name")
    return {"file": file_name,
            "name": name if isinstance(name, str) and name else None}


def _session_path(bundle: Path) -> Path:
    """Fichier session courant : pointeur, sinon legacy session.scraft.

    Le moteur renomme la session d'après le stem du fichier sauvé :
    create_session nomme donc le fichier d'après le nom demandé et
    pose le pointeur. Les sessions d'avant ce correctif
    (``session.scraft`` sans pointeur) restent lisibles.
    """
    pointer = _read_pointer(bundle)
    legacy = _audio_dir(bundle) / "session.scraft"
    if pointer is not None:
        target = _audio_dir(bundle) / pointer["file"]
        if target.is_file() or not legacy.is_file():
            return target
    return legacy


def _session_file_name(name: str) -> str:
    """Nom de fichier sûr portant le nom de session demandé."""
    cleaned = "".join(
        ch if (ch.isalnum() or ch in " -_.") else "-"
        for ch in name.strip())
    cleaned = re.sub(r"\s+", " ", cleaned).strip(" .-_")[:80]
    cleaned = cleaned.strip(" .-_")
    if not cleaned or cleaned.upper() in (
            "CON", "PRN", "AUX", "NUL",
            *(f"COM{i}" for i in range(1, 10)),
            *(f"LPT{i}" for i in range(1, 10))):
        cleaned = (cleaned + "-session") if cleaned else "session"
    return cleaned + ".scraft"


# -- historique undo/redo entre lots (snapshots du .scraft) ---------------
# Le .scraft est léger (médias dans audio/Audio Files/, référencés) :
# un snapshot par lot appliqué, restauré par copie atomique. Les
# médias créés par un lot défait restent orphelins dans le bundle
# (inoffensifs, jamais référencés par la session restaurée).

def _history_dir(bundle: Path, stack: str) -> Path:
    return _audio_dir(bundle) / "history" / stack


def _history_files(bundle: Path, stack: str) -> list:
    folder = _history_dir(bundle, stack)
    if not folder.is_dir():
        return []
    return sorted(p for p in folder.glob("*.scraft") if p.is_file())


def _history_counts(bundle: Path) -> dict:
    return {"undo_available": len(_history_files(bundle, "undo")),
            "redo_available": len(_history_files(bundle, "redo"))}


def _history_push(bundle: Path, stack: str, session: Path) -> Path:
    folder = _history_dir(bundle, stack)
    folder.mkdir(parents=True, exist_ok=True)
    seqs = [int(p.stem) for p in _history_files(bundle, stack)
            if p.stem.isdigit()]
    target = folder / f"{(max(seqs) + 1) if seqs else 1:06d}.scraft"
    tmp = folder / (target.name + ".tmp")
    shutil.copyfile(session, tmp)
    os.replace(tmp, target)
    files = _history_files(bundle, stack)
    for old in files[:-_HISTORY_MAX]:
        old.unlink(missing_ok=True)
    return target


def _history_clear(bundle: Path, stack: Optional[str] = None) -> None:
    for name in (stack,) if stack else ("undo", "redo"):
        for path in _history_files(bundle, name):
            path.unlink(missing_ok=True)


def engine_info() -> dict:
    binary = find_binary()
    return {"engine": "soundcraft", "available": binary is not None,
            "binary_name": binary.name if binary else None}


def _plugins_cached() -> list:
    """Catalogue plugins réel du moteur, mis en cache par binaire."""
    binary = _binary()
    stat = binary.stat()
    key = (str(binary), stat.st_mtime_ns, stat.st_size)
    if _CATALOG_CACHE.get("key") != key:
        repo = Path(__file__).resolve().parents[2]
        out = _run_cli(["run", "--cmd", "engine.plugins={}"], cwd=repo)
        parsed = _parse_run_output(out)
        plugins: Any = parsed[0]["result"] if parsed else []
        if isinstance(plugins, dict):
            plugins = plugins.get("plugins", plugins)
        if not isinstance(plugins, list) or not plugins:
            raise SoundcraftError(
                "engine_error",
                "Catalogue plugins SoundCraft illisible : "
                "validation impossible, rien n'a été exécuté.")
        _CATALOG_CACHE.update(key=key, plugins=plugins)
    return _CATALOG_CACHE["plugins"]


def _plugin_by_id(plugin_id: str) -> Optional[dict]:
    for plugin in _plugins_cached():
        if isinstance(plugin, dict) and plugin.get("id") == plugin_id:
            return plugin
    return None


def plugin_catalog(bundle: Path) -> dict:
    """32 plugins built-in + paramètres (engine.plugins)."""
    plugins = copy.deepcopy(_plugins_cached())
    return {"engine": "soundcraft", "plugins": plugins,
            "total": len(plugins),
            "aliases": dict(PLUGIN_ALIASES),
            "alias_note_fr": "limiter = alias documenté du plugin "
                             "maximizer (brickwall, ceiling borné) : "
                             "insert_create plugin_id=limiter "
                             "l'insère comme maximizer.",
            "formats": {
                # Lot wave6 GPU/licences (556) : porte AAX fermée
                # explicite, jamais un support simulé.
                "aax": {"supported": False, "promotable": False,
                        "licensed": False,
                        "licence_required_fr":
                            "SDK/licence Avid AAX (Pro Tools "
                            "propriétaire)",
                        "note_fr": "Aucun binaire .aax chargé ni "
                                   "exécuté ; non promu sans "
                                   "preuve de licence et "
                                   "d'hébergement réel."},
                "built_in": {"supported": True,
                             "note_fr": "Plugins SoundCraft "
                                        "ci-dessous, seuls "
                                        "insérables via MCP."},
                "declarative": {"supported": True,
                                "note_fr": "Hôte déclaratif "
                                           "local (plugin_list), "
                                           "aucun code tiers."}},
            "note_fr": "Plugins built-in SoundCraft (EQ, dynamics, "
                       "reverb, delay, modulation, harmonic, pitch, "
                       "instruments). Insérer via audio_session_update "
                       "op insert_create, régler via insert_update. "
                       "AAX (556) non supporté : licence Avid "
                       "requise, voir formats.aax."}


def _commands_cached(bundle: Path) -> list:
    """Catalogue commandes moteur, cache par binaire (vague 10).

    Lecture coûteuse (lancement moteur + 524 commandes) : avant, chaque
    appel relançait le moteur. Même clé que le catalogue plugins.
    """
    binary = _binary()
    stat = binary.stat()
    key = (str(binary), stat.st_mtime_ns, stat.st_size)
    if _CATALOG_CACHE.get("commands_key") != key:
        out = _run_cli(["commands", "--json"], cwd=bundle)
        try:
            commands = json.loads(out)
        except ValueError:
            commands = []
        if isinstance(commands, dict):
            commands = commands.get("commands", [])
        if not isinstance(commands, list):
            commands = []
        _CATALOG_CACHE["commands_key"] = key
        _CATALOG_CACHE["commands"] = commands
    return _CATALOG_CACHE["commands"]


def command_catalog(bundle: Path, query: str = "",
                    limit: int = 100) -> dict:
    """Catalogue moteur complet (lecture) + opérations typées offertes."""
    commands = _commands_cached(bundle)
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
    if not isinstance(name, str) or not name.strip() \
            or len(name) > 128:
        raise _invalid("name : chaîne de 1 à 128 caractères requise")
    if sample_rate not in (44100, 48000, 88200, 96000):
        raise _invalid("sample_rate hors catalogue "
                       "(44100|48000|88200|96000)")
    if bit_depth not in (16, 24, 32):
        raise _invalid("bit_depth hors catalogue (16|24|32)")
    if not isinstance(replace, bool):
        raise _invalid("replace : booléen requis")
    existing = _session_path(bundle)
    if existing.is_file() and not replace:
        raise SoundcraftError(
            "session_exists",
            "Une session audio existe déjà dans ce projet : "
            "replace=true requis pour la recréer (perte de la "
            "session actuelle).")
    # Le moteur renomme la session d'après le stem du fichier sauvé :
    # le fichier porte le nom demandé, le pointeur garde le nom exact
    # (caractères non sûrs en nom de fichier compris).
    session = _audio_dir(bundle) / _session_file_name(name)
    session.parent.mkdir(parents=True, exist_ok=True)
    params = {"name": name, "sample_rate": sample_rate,
              "bit_depth": bit_depth}
    out = _run_cli(
        ["run", "--cmd", "session.new=" + json.dumps(params),
         "--save", str(session), "--inspect", "--compact"],
        cwd=bundle)
    try:
        pointer_tmp = _pointer_path(bundle).with_suffix(".json.tmp")
        pointer_tmp.write_text(json.dumps(
            {"file": session.name, "name": name}, ensure_ascii=False),
            encoding="utf-8")
        os.replace(pointer_tmp, _pointer_path(bundle))
        if existing.is_file() and existing != session:
            existing.unlink(missing_ok=True)
        _history_clear(bundle)
    except OSError:
        raise SoundcraftError(
            "engine_error",
            "Session créée mais pointeur/historique non "
            "inscriptible dans le bundle : vérifier les droits, "
            "puis replace=true.") from None
    return {"session": _summarize(out, bundle),
            "message_fr": "Session SoundCraft créée dans le projet. "
                          "Ajouter pistes/clips/plugins via "
                          "audio_session_update, exporter via "
                          "audio_bounce_create."}


def inspect_session(bundle: Path, *, midi_clip_id: Any = None,
                    include_time_ops: Any = False) -> dict:
    """Lecture session + relecture MIDI optionnelle (cycle 6).

    ``midi_clip_id`` relit les notes du clip (``midi.notes``) avec
    analyse jointe ; ``include_time_ops`` relit la carte
    tempo/meter (``event.time_ops_window``). Lecture seule : aucun
    ``--save``, session jamais modifiée. Clip inconnu ou non MIDI :
    refus typé avant l'appel moteur (jamais des notes vides muettes
    pour un id deviné).
    """
    if midi_clip_id is not None and (
            isinstance(midi_clip_id, bool)
            or not isinstance(midi_clip_id, int)
            or not 1 <= midi_clip_id <= 10 ** 6):
        raise _invalid("midi_clip_id : entier 1..1000000 requis "
                       "(id retourné par audio_session_get).")
    if not isinstance(include_time_ops, bool):
        raise _invalid("include_time_ops : booléen requis.")
    session = _session_path(bundle)
    if not session.is_file():
        if midi_clip_id is not None or include_time_ops:
            raise SoundcraftError(
                "session_not_found",
                "Aucune session audio : créer d'abord avec "
                "audio_session_create avant de relire le MIDI.")
        return {"exists": False,
                "message_fr": "Aucune session audio dans ce projet : "
                              "créer avec audio_session_create."}
    out = _run_cli(["run", "--in", str(session),
                    "--inspect", "--compact"], cwd=bundle)
    summary = _summarize(out, bundle)
    result: dict = {"exists": True, "session": summary}
    if midi_clip_id is None and not include_time_ops:
        return result
    from yourcut.mcp.soundcraft_midi_ops import (
        MidiOpError, analyse_midi_notes, translate_midi_read_op)
    commands = []
    if midi_clip_id is not None:
        owner = next(
            (t for t in summary["tracks"]
             if any(c.get("id") == midi_clip_id
                    for c in t.get("clips", []))), None)
        if owner is None:
            raise _invalid(
                f"midi_clip_id {midi_clip_id} introuvable dans la "
                "session : relire les ids via audio_session_get, "
                "jamais devinés.")
        if str(owner.get("kind", "")).lower() not in (
                "instrument", "midi"):
            raise _invalid(
                f"midi_clip_id {midi_clip_id} est un clip "
                f"{owner.get('kind')} (piste {owner.get('name')}), "
                "pas un clip MIDI : notes non relues.")
        commands.append(translate_midi_read_op(
            {"kind": "midi_notes_list", "clip_id": midi_clip_id}))
    if include_time_ops:
        commands.append(translate_midi_read_op(
            {"kind": "time_ops_get"}))
    args = ["run", "--in", str(session)]
    for command_id, params in commands:
        args += ["--cmd", f"{command_id}={json.dumps(params)}"]
    try:
        parsed = _parse_run_output(_run_cli(args, cwd=bundle))
    except MidiOpError as exc:  # pragma: no cover - validé ci-dessus
        raise SoundcraftError(exc.code, exc.message_fr) from exc
    by_command = {p["command"]: p["result"] for p in parsed}
    if midi_clip_id is not None:
        notes = by_command.get("midi.notes", {}).get("notes")
        if not isinstance(notes, list):
            raise SoundcraftError(
                "engine_error",
                "Relecture MIDI illisible : le moteur n'a pas "
                "retourné de liste de notes, rien n'est inventé.")
        result["midi_notes"] = {
            "clip_id": midi_clip_id, "notes": notes,
            "analysis": analyse_midi_notes(notes)}
    if include_time_ops:
        time_ops = by_command.get("event.time_ops_window")
        if not isinstance(time_ops, dict):
            raise SoundcraftError(
                "engine_error",
                "Carte tempo/meter illisible : le moteur n'a rien "
                "retourné d'exploitable, rien n'est inventé.")
        result["time_ops"] = time_ops
    return result


def _inspect_raw(bundle: Path) -> dict:
    """Inspect moteur complet (pré-vol validation, jamais exposé tel quel)."""
    session = _session_path(bundle)
    out = _run_cli(["run", "--in", str(session),
                    "--inspect", "--compact"], cwd=bundle)
    parsed = _parse_run_output(out)
    inspect = next((p["result"] for p in reversed(parsed)
                    if p["command"] == "_inspect"
                    and isinstance(p["result"], dict)
                    and "tracks" in p["result"]), None)
    if inspect is None:
        raise SoundcraftError(
            "engine_error",
            "Session SoundCraft illisible : rien n'a été exécuté.")
    return inspect


def _bit_depth_int(value: Any) -> Optional[int]:
    """Moteur : "Int16"/"Int24"/"Float32" -> 16/24/32."""
    if isinstance(value, int) and not isinstance(value, bool):
        return value
    if isinstance(value, str):
        digits = re.search(r"(16|24|32)", value)
        if digits:
            return int(digits.group(1))
    return None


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
    inspect = inspect if isinstance(inspect, dict) else {}
    pointer = _read_pointer(bundle)
    name = inspect.get("name")
    if pointer is not None and pointer["name"] \
            and (_audio_dir(bundle) / pointer["file"]).is_file():
        name = pointer["name"]
    return {
        "name": name,
        "sample_rate": inspect.get("sample_rate"),
        "bit_depth": _bit_depth_int(inspect.get("bit_depth")),
        "tempo": inspect.get("tempo"),
        "length_samples": inspect.get("length_samples"),
        "tracks": tracks,
        "busses": [{
            "id": b.get("id"), "name": b.get("name"),
            "format": b.get("format"),
        } for b in inspect.get("busses", []) if isinstance(b, dict)],
        "markers": inspect.get("markers", []),
        "history": _history_counts(bundle),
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
    value = op.get(key)
    if value is None:
        value = {}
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


def _check_fields(op: Mapping) -> str:
    kind = op.get("kind")
    if kind not in OPERATION_KINDS:
        raise _invalid(f"opération inconnue : {kind!r} "
                       f"(catalogue : {', '.join(OPERATION_KINDS)})")
    unknown = set(op) - _ALLOWED_FIELDS[kind]
    if unknown:
        raise _invalid(
            f"op {kind} : champ(s) inconnu(s) "
            f"{', '.join(sorted(str(u) for u in unknown))} "
            f"(acceptés : {', '.join(sorted(_ALLOWED_FIELDS[kind]))})")
    return kind


def _bool_field(op: Mapping, key: str, *,
                default: Optional[bool] = None) -> Optional[bool]:
    value = op.get(key)
    if value is None:
        return default
    if not isinstance(value, bool):
        raise _invalid(f"op {op.get('kind')}.{key} : booléen requis")
    return value


def _seconds(value: float) -> dict:
    """Position moteur en secondes (un nombre brut = samples)."""
    return {"seconds": value}


def _validate_plugin_params(plugin: Mapping, params: Mapping,
                            *, context: str) -> None:
    """Chaque param existe dans le catalogue et tient dans [min, max]."""
    specs = {p.get("id"): p for p in plugin.get("params", [])
             if isinstance(p, dict)}
    for key, value in params.items():
        spec = specs.get(key)
        if spec is None:
            raise _invalid(
                f"{context} : paramètre {key!r} inconnu pour le "
                f"plugin {plugin.get('id')} (catalogue : "
                f"{', '.join(sorted(specs)) or 'aucun'})")
        lo, hi = spec.get("min"), spec.get("max")
        if isinstance(lo, (int, float)) and isinstance(hi, (int, float)):
            # Tolérance float32 du catalogue (ex. min 0.10000000149).
            tol = 1e-6 * max(1.0, abs(lo), abs(hi))
            if not lo - tol <= value <= hi + tol:
                raise _invalid(
                    f"{context} : paramètre {key}={value} hors "
                    f"bornes catalogue [{lo}, {hi}] "
                    f"({plugin.get('id')})")
        if spec.get("unit") in ("Choice", "Toggle") \
                and int(value) != value:
            raise _invalid(
                f"{context} : paramètre {key} : entier requis "
                f"(choix du catalogue {plugin.get('id')})")
    # De-esser en écoute sidechain = signal de détection dans le
    # rendu final : interdit via MCP (audit agent 02).
    if plugin.get("id") == "de_esser" and params.get("listen"):
        raise _invalid(f"{context} : de_esser listen=1 interdit "
                       f"(sidechain audible dans le rendu)")


PLUGIN_ALIASES = {"limiter": "maximizer"}


def _require_plugin(plugin_id: str, *, context: str,
                    instrument: Optional[bool] = None) -> dict:
    # Alias documenté vague 8 : limiter -> maximizer (brickwall).
    # Avant ce correctif, l'alias n'existait que dans la validation
    # mixer_ops : insert_create plugin_id=limiter était refusé.
    plugin_id = PLUGIN_ALIASES.get(plugin_id, plugin_id)
    plugin = _plugin_by_id(plugin_id)
    if plugin is None:
        raise _invalid(
            f"{context} : plugin inconnu {plugin_id!r} "
            f"(catalogue audio_plugin_list, "
            f"{len(_plugins_cached())} plugins built-in)")
    if instrument is not None \
            and bool(plugin.get("instrument")) is not instrument:
        raise _invalid(
            f"{context} : {plugin_id} "
            + ("n'est pas un instrument" if instrument
               else "est un instrument, pas un effet insérable"))
    return plugin


def _ctx_track(ctx: Optional[dict], track_id: int, kind: str) -> Optional[dict]:
    """Pré-vol : la piste visée existe dans la session réelle."""
    if ctx is None:
        return None
    track = ctx["tracks"].get(track_id)
    if track is None:
        raise _invalid(
            f"op {kind} : piste {track_id} inconnue dans la session "
            f"(ids retournés par audio_session_get, jamais devinés)")
    return track


def _ctx_clip(ctx: Optional[dict], clip_id: int, kind: str) -> None:
    if ctx is not None and clip_id not in ctx["clips"]:
        raise _invalid(
            f"op {kind} : clip {clip_id} inconnu dans la session "
            f"(ids retournés par audio_session_get, jamais devinés)")


def _translate(op: Mapping, asset_paths: Mapping[str, Path],
               ctx: Optional[dict] = None) -> tuple:
    """Op typée -> (commande moteur allowlistée, params JSON).

    ``ctx`` (pré-vol apply_operations, état réel de la session)
    active les contrôles dépendants de la session : ids existants,
    bus existants, plugin déjà inséré, bornes sample-rate. Sans ctx
    (validation avant approbation), forme + catalogue plugins.
    """
    kind = _check_fields(op)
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
            if track_kind != "instrument":
                raise _invalid(
                    "track_create.instrument : seulement pour "
                    "track_kind=instrument")
            _require_plugin(instrument, context="track_create",
                            instrument=True)
            params["instrument"] = instrument
        return "track.new", params
    if kind == "track_mix":
        # Une op = plusieurs commandes via _expand (volume/pan/...).
        raise _invalid("track_mix interne")  # géré en amont
    if kind == "track_input":
        track_id = _int(op, "track_id", 1, 10 ** 6, required=True)
        _ctx_track(ctx, track_id, kind)
        source = _str(op, "input", required=True)
        # Jamais de périphérique matériel ni MIDI libre via MCP :
        # "none" ou un bus existant (créé avant dans le même lot
        # accepté, simulation du pré-vol). Sans ctx, le contrôle
        # bus se fait au pré-vol, avant toute commande du lot.
        if ctx is not None and source != "none" \
                and source not in ctx["busses"]:
            raise _invalid(
                f"track_input : entrée {source!r} refusée "
                f"(accepté : none ou bus existant "
                f"{sorted(ctx['busses']) or 'aucun'} ; matériel/MIDI "
                f"hors allowlist MCP)")
        return "track.input", {"tracks": [track_id], "input": source}
    if kind == "bus_create":
        params = {"name": _str(op, "name", required=True)}
        fmt = op.get("format")
        if fmt is not None:
            if fmt not in ("mono", "stereo"):
                raise _invalid("bus_create.format : mono|stereo")
            params["format"] = fmt
        return "mix.new_bus", params
    if kind == "clip_import":
        asset_id = _str(op, "asset_id", required=True)
        path = asset_paths.get(asset_id)
        if path is None:
            raise _invalid(f"clip_import : asset inconnu {asset_id}")
        if ctx is not None and not ctx.get("validate_only") \
                and not Path(path).is_file():
            raise _invalid(f"clip_import : asset {asset_id} "
                           f"introuvable dans le bundle")
        track_id = _int(op, "track_id", 1, 10 ** 6, required=True)
        _ctx_track(ctx, track_id, kind)
        params = {"path": str(path), "new_tracks": False,
                  "track": track_id}
        at = _num(op, "at_s", 0, 86400)
        if at is not None:
            params["at"] = _seconds(at)
        return "file.import_audio", params
    if kind == "clip_gain":
        clip_id = _int(op, "clip_id", 1, 10 ** 6, required=True)
        _ctx_clip(ctx, clip_id, kind)
        return "clip.gain", {
            "clips": [clip_id],
            "db": _num(op, "gain_db", -60, 36, required=True)}
    if kind == "fade_create":
        clip_id = _int(op, "clip_id", 1, 10 ** 6, required=True)
        _ctx_clip(ctx, clip_id, kind)
        side = _str(op, "side", required=True)
        if side not in ("in", "out"):
            raise _invalid("fade side : in|out")
        shape = op.get("shape")
        if shape is None:
            shape = "equal power"
        if shape not in _FADE_SHAPES:
            raise _invalid(f"fade shape hors catalogue : {shape}")
        length = _int(op, "length_samples", 1, 192000 * 60,
                      required=True)
        if ctx is not None and length > 60 * ctx["sample_rate"]:
            raise _invalid(
                f"fade_create.length_samples={length} > 60 s à "
                f"{ctx['sample_rate']} Hz")
        return "edit.fades_create", {
            "clip": clip_id, "side": side, "length": length,
            "shape": shape}
    if kind == "insert_create":
        track_id = _int(op, "track_id", 1, 10 ** 6, required=True)
        _ctx_track(ctx, track_id, kind)
        plugin_id = _str(op, "plugin_id", required=True)
        plugin = _require_plugin(plugin_id, context="insert_create",
                                 instrument=False)
        plugin_params = _params_obj(op)
        _validate_plugin_params(plugin, plugin_params,
                                context="insert_create")
        slot = _int(op, "slot", 0, 9)
        params = {"track": track_id,
                  "slot": 0 if slot is None else slot,
                  "plugin": plugin.get("id") or plugin_id}
        if plugin_params:
            params["params"] = plugin_params
        return "mix.insert", params
    if kind == "insert_update":
        track_id = _int(op, "track_id", 1, 10 ** 6, required=True)
        track = _ctx_track(ctx, track_id, kind)
        slot = _int(op, "slot", 0, 9, required=True)
        plugin_params = _params_obj(op)
        if not plugin_params:
            raise _invalid("insert_update : params vide")
        if track is not None:
            plugin_id = track["inserts"].get(slot)
            if plugin_id is None:
                raise _invalid(
                    f"insert_update : aucun insert au slot {slot} "
                    f"de la piste {track_id}")
            plugin = _require_plugin(plugin_id,
                                     context="insert_update")
            _validate_plugin_params(plugin, plugin_params,
                                    context="insert_update")
        return "mix.insert_params", {
            "track": track_id, "slot": slot, "params": plugin_params}
    if kind == "insert_delete":
        track_id = _int(op, "track_id", 1, 10 ** 6, required=True)
        track = _ctx_track(ctx, track_id, kind)
        slot = _int(op, "slot", 0, 9, required=True)
        if track is not None and slot not in track["inserts"]:
            raise _invalid(
                f"insert_delete : aucun insert au slot {slot} "
                f"de la piste {track_id}")
        return "mix.insert_remove", {"track": track_id, "slot": slot}
    if kind == "send_create":
        track_id = _int(op, "track_id", 1, 10 ** 6, required=True)
        _ctx_track(ctx, track_id, kind)
        bus = _str(op, "bus", required=True)
        if ctx is not None and bus not in ctx["busses"]:
            raise _invalid(
                f"send_create : bus {bus!r} inconnu "
                f"(bus existants : {sorted(ctx['busses']) or 'aucun'}"
                f" ; créer avant dans le lot avec bus_create)")
        slot = _int(op, "slot", 0, 9)
        level = _num(op, "level_db", -144, 12)
        return "mix.send", {
            "track": track_id,
            "slot": 0 if slot is None else slot,
            "bus": bus,
            # Défaut documenté -12 dB si absent ; 0 reste 0 dB.
            "level_db": -12.0 if level is None else level,
            "pre_fader": _bool_field(op, "pre_fader", default=False)}
    if kind == "send_update":
        track_id = _int(op, "track_id", 1, 10 ** 6, required=True)
        track = _ctx_track(ctx, track_id, kind)
        slot = _int(op, "slot", 0, 9, required=True)
        if track is not None and slot not in track["sends"]:
            raise _invalid(
                f"send_update : aucun send au slot {slot} "
                f"de la piste {track_id}")
        return "mix.send_level", {
            "track": track_id, "slot": slot,
            "level_db": _num(op, "level_db", -144, 12, required=True)}
    if kind == "automation_set":
        track_id = _int(op, "track_id", 1, 10 ** 6, required=True)
        track = _ctx_track(ctx, track_id, kind)
        param = _str(op, "param", required=True)
        value = _num(op, "value", -10 ** 6, 10 ** 6, required=True)
        plugin_match = re.fullmatch(r"plugin:([a-j]):([a-z0-9_]+)",
                                    param)
        if param in _AUTOMATION_BOUNDS:
            lo, hi = _AUTOMATION_BOUNDS[param]
            if not lo <= value <= hi:
                raise _invalid(
                    f"automation_set {param}={value} hors bornes "
                    f"[{lo}, {hi}]")
            if param == "mute" and value not in (0, 1):
                raise _invalid("automation_set mute : 0 ou 1")
        elif plugin_match:
            if track is not None:
                slot = ord(plugin_match.group(1)) - ord("a")
                plugin_id = track["inserts"].get(slot)
                if plugin_id is None:
                    raise _invalid(
                        f"automation_set : aucun insert au slot "
                        f"{slot} de la piste {track_id}")
                plugin = _require_plugin(
                    plugin_id, context="automation_set")
                _validate_plugin_params(
                    plugin, {plugin_match.group(2): value},
                    context="automation_set")
        else:
            raise _invalid(f"automation param hors catalogue : {param}")
        at = _int(op, "at_samples", 0, 192000 * 86400, required=True)
        if ctx is not None and at > 86400 * ctx["sample_rate"]:
            raise _invalid(
                f"automation_set.at_samples={at} > 24 h à "
                f"{ctx['sample_rate']} Hz")
        return "automation.set_point", {
            "track": track_id, "param": param, "at": at,
            "value": value}
    if kind == "tempo_set":
        at = _num(op, "at_s", 0, 86400)
        return "event.tempo", {
            "bpm": _num(op, "bpm", 20, 400, required=True),
            "at": _seconds(0 if at is None else at)}
    if kind == "marker_create":
        at = _num(op, "at_s", 0, 86400)
        return "markers.add", {
            "name": _str(op, "name", required=True),
            "at": _seconds(0 if at is None else at)}
    if kind == "midi_clip_create":
        track_id = _int(op, "track_id", 1, 10 ** 6, required=True)
        _ctx_track(ctx, track_id, kind)
        start = _int(op, "start_samples", 0, 192000 * 86400)
        length = _int(op, "length_samples", 1, 192000 * 3600,
                      required=True)
        if ctx is not None:
            if start is not None \
                    and start > 86400 * ctx["sample_rate"]:
                raise _invalid("midi_clip_create.start_samples "
                               "> 24 h au sample-rate de la session")
            if length > 3600 * ctx["sample_rate"]:
                raise _invalid("midi_clip_create.length_samples "
                               "> 1 h au sample-rate de la session")
        return "midi.new_clip", {
            "track": track_id,
            "start": 0 if start is None else start,
            "length": length}
    if kind == "midi_note_create":
        clip_id = _int(op, "clip_id", 1, 10 ** 6, required=True)
        _ctx_clip(ctx, clip_id, kind)
        length_ticks = _int(op, "length_ticks", 1, 10 ** 6)
        velocity = _int(op, "velocity", 1, 127)
        channel = _int(op, "channel", 0, 15)
        return "midi.note_add", {
            "clip": clip_id,
            "pitch": _int(op, "pitch", 0, 127, required=True),
            "start_ticks": _int(op, "start_ticks", 0, 10 ** 7,
                                required=True),
            "length_ticks": 480 if length_ticks is None
            else length_ticks,
            "velocity": 100 if velocity is None else velocity,
            "channel": 0 if channel is None else channel}
    if kind == "process_apply":
        clip_id = _int(op, "clip_id", 1, 10 ** 6, required=True)
        _ctx_clip(ctx, clip_id, kind)
        process = _str(op, "process", required=True)
        plugin_params = _params_obj(op)
        if process in _PROCESS_PARAMS:
            specs = _PROCESS_PARAMS[process]
            for key, value in plugin_params.items():
                if key not in specs:
                    raise _invalid(
                        f"process_apply {process} : paramètre "
                        f"{key!r} inconnu (acceptés : "
                        f"{', '.join(sorted(specs)) or 'aucun'})")
                lo, hi = specs[key]
                if not lo <= value <= hi:
                    raise _invalid(
                        f"process_apply {process}.{key}={value} "
                        f"hors bornes [{lo}, {hi}]")
                if process == "speed_ramp" and value not in (0, 1):
                    raise _invalid(
                        f"process_apply speed_ramp.{key} : 0 ou 1")
        else:
            # Plugin built-in hors-ligne (signal_generator,
            # dc_offset_removal, EQ...) : catalogue réel, bornes
            # réelles, jamais un instrument ni un id libre.
            plugin = _require_plugin(process,
                                     context="process_apply",
                                     instrument=False)
            _validate_plugin_params(plugin, plugin_params,
                                    context="process_apply")
        return "audiosuite.process", {
            "process": process, "clips": [clip_id],
            "params": plugin_params}
    if kind in ("undo", "redo"):
        # Jamais dispatché au moteur (pile en mémoire du processus,
        # vide à chaque lot) : snapshots history/, voir
        # apply_operations. Ici, validation de forme seulement.
        return f"edit.{kind}", {}
    raise _invalid(f"opération non traduite : {kind}")


def _pan_commands(op: Mapping, track_id: int,
                  track: Optional[dict]) -> list:
    """Pan mono/stéréo correct (audit agent 01, défaut 2).

    ``pan`` seul : mono -> son unique panner ; stéréo -> balance à
    largeur préservée (pan=-0.5 -> [-1, 0], pan=0 -> [-1, +1],
    pan=+1 -> [+1, +1]), jamais les deux canaux au même endroit.
    ``pan_left``/``pan_right`` : panners explicites par canal.
    Sans ctx (validation avant approbation), forme seulement ; le
    format réel est tranché au pré-vol d'apply_operations.
    """
    pan = _num(op, "pan", -1, 1)
    pan_left = _num(op, "pan_left", -1, 1)
    pan_right = _num(op, "pan_right", -1, 1)
    if pan is not None and (pan_left is not None
                            or pan_right is not None):
        raise _invalid("track_mix : pan exclusif de "
                       "pan_left/pan_right")
    if pan is None and pan_left is None and pan_right is None:
        return []
    pan_len = track["pan_len"] if track is not None else None
    if pan_len is not None and pan_len > 2:
        raise _invalid(
            "track_mix pan : format surround non supporté par "
            "l'opération typée (mono/stéréo seulement)")
    commands = []
    if pan is not None:
        if pan_len == 1:
            commands.append(("mix.pan", {"tracks": [track_id],
                                         "pan": pan, "index": 0}))
        elif pan_len == 2:
            left = -1.0 + 2.0 * max(pan, 0.0)
            right = 1.0 + 2.0 * min(pan, 0.0)
            commands.append(("mix.pan", {"tracks": [track_id],
                                         "pan": left, "index": 0}))
            commands.append(("mix.pan", {"tracks": [track_id],
                                         "pan": right, "index": 1}))
        else:
            # Forme seulement (pas de session lue) : le pré-vol
            # régénérera les commandes avec le format réel.
            commands.append(("mix.pan", {"tracks": [track_id],
                                         "pan": pan, "index": 0}))
        return commands
    if pan_left is not None:
        commands.append(("mix.pan", {"tracks": [track_id],
                                     "pan": pan_left, "index": 0}))
    if pan_right is not None:
        if pan_len == 1:
            raise _invalid(
                "track_mix pan_right : piste mono, un seul panner "
                "(utiliser pan ou pan_left)")
        commands.append(("mix.pan", {"tracks": [track_id],
                                     "pan": pan_right, "index": 1}))
    return commands


def _expand(op: Mapping, asset_paths: Mapping[str, Path],
            ctx: Optional[dict] = None) -> list:
    """track_mix se déplie en volume/pan/mute/solo (commandes réelles)."""
    kind = op.get("kind")
    if kind in _MIDI_KINDS:
        from yourcut.mcp.soundcraft_midi_ops import (
            MidiOpError, translate_midi_op)
        paths = dict(asset_paths)
        if isinstance(op.get("asset_id"), str) \
                and op["asset_id"] not in paths:
            # Validation de forme avant approbation ; l'exécution
            # revérifie avec le chemin confiné résolu du bundle.
            paths[op["asset_id"]] = Path("/confined")
        export_path = None
        if kind == "midi_export":
            # Destination confinée fournie par l'intégrateur via ctx
            # (apply_operations) ; en validation de forme, factice.
            export_dir = (ctx or {}).get("midi_export_dir")
            if export_dir is None:
                export_path = Path("/confined.mid")
            else:
                exports = ctx.setdefault("midi_export_files", [])
                export_path = Path(export_dir) / (
                    f"midi-export-{len(exports) + 1}.mid")
                exports.append(export_path)
        try:
            return translate_midi_op(op, paths,
                                     export_path=export_path)
        except MidiOpError as exc:
            raise SoundcraftError(exc.code, exc.message_fr) from exc
    if kind in _MIXER_KINDS:
        from yourcut.mcp.soundcraft_mixer_ops import (
            MixerOpsError, translate_mixer_operation)
        pan_len = None
        if kind == "strip_update" and ctx is not None:
            tid = op.get("track_id")
            if isinstance(tid, int) and not isinstance(tid, bool):
                # Pré-vol : piste inconnue refusée ici (comme
                # track_mix), format pan réel transmis au handler.
                pan_len = _ctx_track(ctx, tid, kind)["pan_len"]
        try:
            return translate_mixer_operation(
                op, pan_len=pan_len)["commands"]
        except MixerOpsError as exc:
            raise SoundcraftError(exc.code, exc.message_fr) from exc
    if kind != "track_mix":
        return [_translate(op, asset_paths, ctx)]
    _check_fields(op)
    track_id = _int(op, "track_id", 1, 10 ** 6, required=True)
    track = _ctx_track(ctx, track_id, "track_mix")
    commands = []
    if op.get("volume_db") is not None:
        commands.append(("mix.volume", {
            "tracks": [track_id],
            "db": _num(op, "volume_db", -144, 12, required=True)}))
    commands.extend(_pan_commands(op, track_id, track))
    mute = _bool_field(op, "mute")
    if mute is not None:
        commands.append(("mix.mute", {"tracks": [track_id],
                                      "value": mute}))
    solo = _bool_field(op, "solo")
    if solo is not None:
        commands.append(("mix.solo", {"tracks": [track_id],
                                      "value": solo}))
    if not commands:
        raise _invalid("track_mix : aucun réglage "
                       "(volume_db/pan/pan_left/pan_right/mute/solo)")
    return commands


def validate_operations(operations: Any,
                        bundle: Optional[Path] = None) -> list:
    """Validation avant approbation : forme + catalogue réel.

    Avec ``bundle`` (à brancher côté registre, une ligne), les
    contrôles dépendants de l'état de session (bus/piste/clip
    existants, format pan, plugin inséré) sont aussi faits avant
    approbation. Sans bundle, ils sont refaits en pré-vol par
    apply_operations, avant toute commande du lot.
    """
    if not isinstance(operations, list) or not operations \
            or len(operations) > 200:
        raise _invalid("operations : liste de 1 à 200 opérations "
                       "typées requise")
    ctx = None
    if bundle is not None and _session_path(bundle).is_file():
        ctx = _preflight_ctx(bundle)
        ctx["validate_only"] = True
    for op in operations:
        if not isinstance(op, Mapping):
            raise _invalid("operations : chaque opération est un objet")
        # Validation sans assets réels (clip_import revérifié à
        # l'exécution avec les chemins résolus du bundle).
        _expand(op, {op.get("asset_id"): Path("/confined")}
                if op.get("kind") == "clip_import" else {}, ctx)
        if ctx is not None:
            _simulate(ctx, op)
    kinds = [op.get("kind") for op in operations]
    if any(k in ("undo", "redo") for k in kinds) and len(kinds) > 1:
        raise _invalid(
            "undo/redo : opération seule dans son lot (restaure le "
            "snapshot du lot précédent, pas une op du même lot)")
    return operations


def _preflight_ctx(bundle: Path) -> dict:
    """État réel de la session pour valider le lot avant exécution."""
    inspect = _inspect_raw(bundle)
    tracks = {}
    clips = set()
    for track in inspect.get("tracks", []):
        if not isinstance(track, dict) or track.get("id") is None:
            continue
        pan = track.get("pan")
        tracks[track["id"]] = {
            "format": track.get("format"),
            "pan_len": len(pan) if isinstance(pan, list) else None,
            "inserts": {i["slot"]: i.get("plugin")
                        for i in track.get("inserts", [])
                        if isinstance(i, dict)
                        and i.get("slot") is not None},
            "sends": {s["slot"] for s in track.get("sends", [])
                      if isinstance(s, dict)
                      and s.get("slot") is not None},
        }
        for clip in track.get("clips", []):
            if isinstance(clip, dict) and clip.get("id") is not None:
                clips.add(clip["id"])
    sample_rate = inspect.get("sample_rate")
    return {
        "tracks": tracks,
        "clips": clips,
        "busses": {b["name"] for b in inspect.get("busses", [])
                   if isinstance(b, dict) and b.get("name")},
        "sample_rate": sample_rate
        if isinstance(sample_rate, int) and sample_rate > 0 else 48000,
    }


def _simulate(ctx: dict, op: Mapping) -> None:
    """Met à jour l'état simulé après une op du lot (bus/insert/send
    créés plus haut dans le même lot utilisables ensuite)."""
    kind = op.get("kind")
    if kind == "bus_create" and op.get("name"):
        ctx["busses"].add(op["name"])
    elif kind == "insert_create":
        track = ctx["tracks"].get(op.get("track_id"))
        if track is not None:
            slot = op.get("slot")
            track["inserts"][0 if slot is None else slot] = \
                op.get("plugin_id")
    elif kind == "insert_delete":
        track = ctx["tracks"].get(op.get("track_id"))
        if track is not None:
            track["inserts"].pop(op.get("slot"), None)
    elif kind == "send_create":
        track = ctx["tracks"].get(op.get("track_id"))
        if track is not None:
            slot = op.get("slot")
            track["sends"].add(0 if slot is None else slot)


def _history_restore(bundle: Path, direction: str) -> dict:
    """Undo/redo entre lots par snapshot (pile moteur éphémère)."""
    session = _session_path(bundle)
    stack = "undo" if direction == "undo" else "redo"
    opposite = "redo" if direction == "undo" else "undo"
    files = _history_files(bundle, stack)
    if not files:
        raise SoundcraftError(
            f"nothing_to_{direction}",
            "Rien à défaire : aucun lot précédent dans "
            "l'historique de la session." if direction == "undo"
            else "Rien à refaire : aucun undo récent dans "
                 "l'historique de la session.")
    snapshot = files[-1]
    pushed = _history_push(bundle, opposite, session)
    tmp = session.with_name(".restore-check.scraft")
    try:
        shutil.copyfile(snapshot, tmp)
        # Snapshot vérifié lisible par le moteur avant remplacement :
        # un snapshot corrompu ne doit jamais écraser la session.
        _run_cli(["run", "--in", str(tmp), "--inspect", "--compact"],
                 cwd=bundle)
        os.replace(tmp, session)
    except (OSError, SoundcraftError):
        tmp.unlink(missing_ok=True)
        pushed.unlink(missing_ok=True)
        raise SoundcraftError(
            "engine_error",
            "Restauration de session impossible (snapshot "
            "illisible) : session inchangée.") from None
    snapshot.unlink(missing_ok=True)
    return {
        "operations_applied": 1,
        "engine_commands": [{
            "command": f"edit.{direction}",
            "result": {"restored": True,
                       "source": "history_snapshot"}}],
        "session": inspect_session(bundle)["session"],
        "message_fr": ("Lot précédent défait (snapshot restauré)."
                       if direction == "undo" else
                       "Lot refait (snapshot restauré)."),
    }


def _scrub_paths(value: Any) -> Any:
    """Retire les chemins serveur des résultats moteur renvoyés."""
    if isinstance(value, dict):
        return {k: _scrub_paths(v) for k, v in value.items()
                if k not in ("path", "dir", "directory", "file")}
    if isinstance(value, list):
        return [_scrub_paths(v) for v in value]
    return value


def apply_operations(bundle: Path, operations: Sequence[Mapping],
                     asset_paths: Mapping[str, Path],
                     midi_export_dir: Optional[Path] = None) -> dict:
    operations = list(operations)
    session = _session_path(bundle)
    if not session.is_file():
        raise SoundcraftError(
            "session_not_found",
            "Aucune session audio : créer d'abord avec "
            "audio_session_create.")
    validate_operations(operations)
    if len(operations) == 1 \
            and operations[0].get("kind") in ("undo", "redo"):
        return _history_restore(bundle, operations[0]["kind"])
    # Pré-vol sur l'état réel : tout le lot est validé (ids, bus,
    # format pan, plugin inséré, bornes) avant la 1re commande.
    ctx = _preflight_ctx(bundle)
    if any(op.get("kind") == "midi_export" for op in operations):
        # Artefact(s) .mid confinés : dossier fourni par le registre
        # (publication bundle ensuite), sinon dossier interne bundle.
        if midi_export_dir is None:
            import tempfile as _tempfile
            midi_export_dir = Path(_tempfile.mkdtemp(
                dir=bundle, prefix=".midi-export-"))
        else:
            midi_export_dir = Path(midi_export_dir)
            midi_export_dir.mkdir(parents=True, exist_ok=True)
        ctx["midi_export_dir"] = midi_export_dir
    commands: list[tuple] = []
    for op in operations:
        commands.extend(_expand(op, asset_paths, ctx))
        _simulate(ctx, op)
    # Snapshot pré-lot = undo entre lots. Échec du lot : snapshot
    # retiré, session et redo inchangés (fichier moteur atomique).
    try:
        snapshot = _history_push(bundle, "undo", session)
    except OSError:
        raise SoundcraftError(
            "engine_error",
            "Historique de session non inscriptible : lot non "
            "exécuté (undo garanti avant toute modification).") \
            from None
    args = ["run", "--in", str(session)]
    for command_id, params in commands:
        args += ["--cmd", f"{command_id}={json.dumps(params)}"]
    args += ["--save", str(session), "--in-place",
             "--inspect", "--compact"]
    try:
        out = _run_cli(args, cwd=bundle)
    except SoundcraftError:
        snapshot.unlink(missing_ok=True)
        raise
    _history_clear(bundle, "redo")
    parsed = [_scrub_paths(p) for p in _parse_run_output(out)
              if p["command"] != "_inspect"]
    result = {
        "operations_applied": len(operations),
        "engine_commands": parsed,
        "session": _summarize(out, bundle),
        "message_fr": "Lot SoundCraft appliqué et session sauvée. "
                      "Exporter le mix avec audio_bounce_create.",
    }
    exports = ctx.get("midi_export_files") or []
    if exports:
        # Vérification avant publication : fichier confiné, non
        # symlink, en-tête MIDI standard MThd, taille > 0.
        verified = []
        for path in exports:
            ok = (path.is_file() and not path.is_symlink()
                  and path.stat().st_size > 14
                  and path.read_bytes()[:4] == b"MThd")
            if not ok:
                raise SoundcraftError(
                    "engine_error",
                    "midi_export : artefact .mid absent ou invalide "
                    "après exécution moteur, rien publié.")
            verified.append(str(path))
        # Chemins internes seulement : le registre publie les
        # artefacts dans le bundle et retire cette clé du résultat.
        result["midi_export_files"] = verified
    return result


def _remeasure_audio_file(path: Path) -> Optional[dict]:
    """Re-mesure LUFS/TP du fichier produit (ffmpeg loudnorm).

    Vague 9 : le fichier publié est re-mesuré, pas seulement jugé
    sur les mesures moteur pendant écriture. ``None`` si ffmpeg
    absent/échec (déclaré, jamais un faux succès) ; silence =
    ``lufs=None, silent=True`` (input_i=-inf).
    """
    ffmpeg = shutil.which("ffmpeg")
    if not ffmpeg:
        return None
    try:
        proc = subprocess.run(
            [ffmpeg, "-nostdin", "-v", "info", "-i", str(path),
             "-map", "0:a:0", "-af", "loudnorm=print_format=json",
             "-f", "null", "-"],
            capture_output=True, text=True, timeout=_TIMEOUT_S,
            shell=False)
    except (OSError, subprocess.TimeoutExpired):
        return None
    stderr = proc.stderr or ""
    # loudnorm imprime un bloc JSON indenté en fin de stderr.
    block = None
    decoder = json.JSONDecoder()
    for idx in range(len(stderr)):
        if stderr[idx] != "{":
            continue
        try:
            # raw_decode : le bloc est suivi de lignes de log ffmpeg.
            candidate, _end = decoder.raw_decode(stderr[idx:])
        except ValueError:
            continue
        if isinstance(candidate, dict) and "input_i" in candidate:
            block = candidate
    if block is None:
        return None

    def _num(key):
        try:
            value = float(block.get(key))
        except (TypeError, ValueError):
            return None
        return value if math.isfinite(value) else None

    lufs = _num("input_i")
    return {
        "file_name": path.name,
        "lufs": lufs,
        "true_peak_dbtp": _num("input_tp"),
        "lra": _num("input_lra"),
        "threshold_lufs": _num("input_thresh"),
        "silent": lufs is None,
        "method": "ffmpeg loudnorm (BS.1770)",
    }


def _transcode_bounce_mp3(files: list[Path],
                          work_dir: Path) -> list[Path]:
    """Transcode les wav du bounce en mp3 320 kbps (vague 13).

    Chaque sortie est vérifiée (codec mp3 relu ffprobe, taille > 0,
    confinée) avant suppression du wav intermédiaire ; tout échec
    refuse le bounce entier, rien n'est publié à moitié."""
    from yourcut.mcp.soundcraft_bounce_qa import MP3_BITRATE_KBPS
    ffmpeg = shutil.which("ffmpeg")
    ffprobe = shutil.which("ffprobe")
    if not ffmpeg or not ffprobe:
        raise SoundcraftError(
            "engine_unavailable",
            "ffmpeg/ffprobe absent : transcodage mp3 impossible, "
            "bounce refusé plutôt que wav renommé.")
    out_files: list[Path] = []
    for source in files:
        target = work_dir / (source.stem + ".mp3")
        if target.exists() or target.is_symlink():
            raise SoundcraftError(
                "engine_error",
                "Cible mp3 déjà présente dans le dossier de travail "
                ": refus (aucun écrasement).")
        try:
            proc = subprocess.run(
                [ffmpeg, "-nostdin", "-v", "error",
                 "-protocol_whitelist", "file", "-i", str(source),
                 "-map", "0:a:0", "-c:a", "libmp3lame",
                 "-b:a", f"{MP3_BITRATE_KBPS}k",
                 "-map_metadata", "-1", str(target)],
                capture_output=True, text=True, timeout=_TIMEOUT_S,
                shell=False)
        except (OSError, subprocess.TimeoutExpired) as exc:
            raise SoundcraftError(
                "engine_error",
                f"Transcodage mp3 échoué : {exc}") from exc
        if proc.returncode != 0 or not target.is_file() \
                or target.stat().st_size == 0:
            raise SoundcraftError(
                "engine_error",
                "Transcodage mp3 échoué : sortie absente ou vide, "
                "rien publié.")
        probe = subprocess.run(
            [ffprobe, "-v", "error", "-select_streams", "a:0",
             "-show_entries", "stream=codec_name", "-of",
             "csv=p=0", str(target)],
            capture_output=True, text=True, timeout=60, shell=False)
        if probe.stdout.strip() != "mp3":
            raise SoundcraftError(
                "engine_error",
                "Sortie mp3 non relue comme codec mp3 par ffprobe "
                ": rien publié.")
        out_files.append(target)
    for source in files:
        source.unlink()
    return out_files


def bounce(bundle: Path, *, mode: str, fmt: str, bit_depth: Any,
           loudness_preset: Optional[str], normalize: bool,
           start_s: Optional[float], end_s: Optional[float],
           work_dir: Path) -> dict:
    """Bounce mix ou stems dans work_dir (publication par l'appelant).

    Vague 5 : validation/QA = ``soundcraft_bounce_qa`` (source unique,
    plus de doublon ici) — combinaisons ignorées par le moteur
    refusées, plage > 4 h refusée, artefacts confinés vérifiés avant
    publication, verdict QA loudness joint aux mesures.
    """
    from yourcut.mcp.soundcraft_bounce_qa import (
        BounceQaError, compare_measurements, qa_loudness,
        validate_bounce_artifacts, validate_bounce_request)
    try:
        req = validate_bounce_request({
            "mode": mode, "format": fmt, "bit_depth": bit_depth,
            "loudness_preset": loudness_preset,
            "normalize": normalize,
            "start_s": start_s, "end_s": end_s})
    except BounceQaError as exc:
        raise SoundcraftError(exc.code, exc.message_fr) from exc
    mode, fmt = req["mode"], req["format"]
    # Vague 13 : mp3 non écrit par le moteur — bounce wav interne
    # puis transcodage ffmpeg déclaré (voir plus bas).
    engine_fmt = "wav" if fmt == "mp3" else fmt
    bit_depth, normalize = req["bit_depth"], req["normalize"]
    loudness_preset = req["loudness_preset"]
    start_s, end_s = req["start_s"], req["end_s"]
    session = _session_path(bundle)
    if not session.is_file():
        raise SoundcraftError(
            "session_not_found",
            "Aucune session audio : créer d'abord avec "
            "audio_session_create.")
    work_dir.mkdir(parents=True, exist_ok=True)
    if mode == "stems":
        params: dict[str, Any] = {"dir": str(work_dir),
                                  "format": engine_fmt,
                                  "bit_depth": bit_depth}
        command = "file.bounce_stems"
    else:
        params = {"path": str(work_dir / f"bounce.{engine_fmt}"),
                  "format": engine_fmt, "bit_depth": bit_depth,
                  "normalize": normalize}
        if loudness_preset is not None:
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
    produced = sorted(p for p in work_dir.iterdir() if p.is_file())
    try:
        # Confinement/symlink/extension/.part/homonymes avant toute
        # publication ; un fichier vide ou en trop = refus, pas tri
        # silencieux.
        files = validate_bounce_artifacts(
            produced, work_dir, mode=mode, fmt=engine_fmt)
    except BounceQaError as exc:
        raise SoundcraftError(exc.code, exc.message_fr) from exc
    if fmt == "mp3":
        files = _transcode_bounce_mp3(files, work_dir)
    result = {k: v for k, v in result.items()
              if k not in ("path", "files", "dir")}
    if isinstance(result.get("lufs"), (int, float)):
        # Silence déclaré, jamais un faux succès (moteur : -144).
        result["silent"] = result["lufs"] <= -100
    # Verdict QA honnête (pass/warn/fail/silent/unmeasured) sur les
    # mesures moteur, PLUS re-mesure du/des fichier(s) produit(s)
    # avant publication (vague 9) et comparaison moteur/re-mesure
    # en mode mix (tolérances 0,3 LU / 0,3 dB, compare_measurements).
    result["qa"] = qa_loudness(
        result, preset_id=loudness_preset, bit_depth=bit_depth)
    remeasured = [_remeasure_audio_file(path) for path in files]
    result["qa"]["remeasured_file"] = bool(remeasured) and all(
        entry is not None for entry in remeasured)
    result["qa"]["remeasured"] = remeasured
    if mode == "mix" and remeasured and remeasured[0] is not None:
        result["qa"]["comparison"] = compare_measurements(
            result, remeasured[0])
    elif mode == "stems":
        result["qa"]["comparison"] = {
            "status": "unmeasured",
            "message_fr": "Stems : re-mesure par fichier jointe, "
                          "pas de mesure moteur par stem à comparer."}
    else:
        result["qa"]["comparison"] = {
            "status": "unmeasured",
            "message_fr": "Re-mesure du fichier impossible "
                          "(ffmpeg absent ou échec) : cohérence "
                          "non prouvée, déclaré tel quel."}
    if fmt == "mp3":
        from yourcut.mcp.soundcraft_bounce_qa import MP3_BITRATE_KBPS
        result["format"] = "mp3"
        result["mp3_bitrate_kbps"] = MP3_BITRATE_KBPS
        result["mp3_source_format"] = "wav"
        result["bit_depth_applies"] = False
        result["message_fr"] = (
            "MP3 : bounce moteur wav transcodé ffmpeg libmp3lame "
            f"{MP3_BITRATE_KBPS} kbps (le moteur n'écrit pas le "
            "mp3) ; bit_depth sans effet sur le mp3, loudness "
            "appliquée avant transcodage et re-mesurée sur le mp3.")
    return {"result": result, "files": files}
