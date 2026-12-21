"""Adaptateur Craft : exécute un appel sémantique allowlisté en sous-processus.

Chaînon entre la couche sémantique (``yourcut.core.semantic``, qui autorise)
et les moteurs Craft (qui exécutent), tâche 33b vague 4, sur la base de
``docs/taches20/t15-a.md`` : jamais d'exposition brute ``command_run``
{id libre}, seuls les outils ``yourcut.*`` traduits en commandes allowlistées
atteignent un moteur.

Garanties :

- **Entrée unique** : un :class:`~yourcut.core.semantic.CraftCall`. Il est
  *revalidé* contre le registre à l'exécution (reconstruction via
  ``Registry.build_call`` + égalité des champs) : un descripteur forgé —
  commande interdite/inconnue, paramètre appelant ``path``/``force``,
  approbation minorée — est refusé avant tout lancement. L'attestation
  d'approbation du plan exact (hash/révision) reste celle de la couche plan
  qui a construit l'appel ; l'adaptateur ne la réémet pas et ne
  s'auto-approuve jamais : toute écriture (et tout appel ``plan``/``enhanced``) n'est exécutée
  que si le ``approval_gate`` injecté (vérificateur signé de la couche
  plan, p. ex. ``AgentLoop.craft_approval_gate``) retourne ``True``
  pour cet appel précis. Sans gate, gate en échec ou exception :
  refus fail-closed avant tout lancement. Les lectures ``none``
  n'exigent pas de gate.
- **Processus séparé, args en tableau** : ``subprocess`` sans shell
  (``shell=False`` explicite), argv ``list[str]`` construit ici, jamais de
  chaîne de commande, stdin fermé (``DEVNULL`` : aucun script par stdin),
  jamais les sous-commandes ``mcp``/``script``/``run <fichier>``/``--bridge``
  des CLI. Syntaxes réelles lues dans les sources importées :
  ``filmcraft-cli [--project P] exec <id> '<json>' [--save] --compact``,
  ``effectcraft-cli [--project P] exec <id> --params '<json>' [--save] --json``,
  ``soundcraft-cli run --cmd '<id>=<json>' [--in P] [--save P --in-place]``.
- **Timeout dur** : borné à la construction et par appel ; à expiration le
  groupe de processus entier est tué (``start_new_session`` + ``killpg``),
  pas seulement le fils direct.
- **Confinement racines** (``yourcut.core.confinement``) : sans racine du
  bon sens (lecture pour un read, écriture pour un write) tout est refusé,
  sans repli non confiné. Le projet et chaque chemin résolu côté serveur
  (``path``/``paths``) doivent passer ``Confinement.check_path`` — donc être
  strictement sous une racine, sans symlink traversé — avant lancement.
  ``cwd`` du fils = une racine, ``HOME``/``TMPDIR`` confinés dedans,
  environnement expurgé (aucun jeton hérité, ex. ``FILMCRAFT_CONTROL_TOKEN``
  qui ouvrirait le canal bridge). Le binaire doit être un chemin absolu
  exécutable portant le nom exact de la CLI du moteur, hors des racines
  d'écriture (un binaire déposé dans un dossier writable n'est pas lancé).
- **Sorties bornées et expurgées** : stdout/stderr plafonnés, JSON parsé
  (préfixe ``<id>: `` de SoundCraft retiré), les chemins des racines sont
  remplacés par ``<confined>`` dans le résultat et les erreurs — aucun
  chemin serveur ne ressort vers la couche MCP.
- **Traduction moteur** (:func:`translate_engine_call`) : les noms de
  paramètres du registre sont ceux du côté YourCut (``clip_id``,
  ``at_seconds``…) ; pour les commandes du tableau de traduction, ils sont
  convertis vers le schéma réel du moteur FilmCraft lu dans ses sources
  (``clip`` numérique, ``time``/``mediaTime`` en ticks à
  254 016 000 000/s, ``strip``/``lane`` du mixeur…). Un identifiant non
  numérique là où le moteur exige un id est refusé avant lancement plutôt
  qu'envoyé en silence. ``effects.addKeyframe`` (YourCut : point + valeur)
  se traduit en ``effects.setParam`` avec ``keyframe: true`` — la commande
  moteur ``effects.addKeyframe`` ne prend pas de valeur, elle bascule un
  point existant ; les deux ids sont allowlistés sous le même outil et le
  résultat porte les deux (``command_id`` YourCut, ``engine_command_id``
  réellement exécuté) pour que le journal reste honnête. Toute commande
  hors tableau passe inchangée (compatibilité), ce qui ne prouve pas que
  son schéma moteur accepte ces noms : voir les écarts documentés dans
  ``craft_adapter_operations.REGISTRY_GAPS``.

Limites assumées, honnêtes :

- Les CLI ``exec``/``run`` headless n'acceptent pas
  ``--automation-read-root``/``--automation-write-root`` (seul leur mode
  ``mcp`` les prend, et ce mode expose ``command_run`` : écarté). Le
  confinement est donc appliqué par cet adaptateur avant lancement
  (couche 1 de t19-a) ; la couche 2 côté moteur attend l'ajout des racines
  aux CLI FilmCraft (t19-a) et leur extension à ``exec``/``run``. Entre le
  ``check_path`` et l'ouverture par le moteur, la course TOCTOU contre un
  autre programme local reste théoriquement possible (même limite que
  ``asset_path_for_engine``).
- Un appel = un processus = une ouverture de projet : les écritures sont
  sauvées dans le projet (``--save``) à chaque appel, donc un lot est
  séquentiel et chaque étape voit la précédente. Pas de sélection partagée
  entre appels : les cibles explicites par ID du registre sont requises.
- Une écriture sans projet configuré est refusée (``no_project``) plutôt
  que perdue en silence dans une session éphémère.
- Le plafond de sortie borne la mémoire après lecture complète par
  ``communicate`` ; un moteur qui inonde stdout sans fin est arrêté par le
  timeout, pas par le plafond.
"""

from __future__ import annotations

import json
import math
import os
import signal
import subprocess
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable, Mapping, Optional, Sequence

from yourcut.core.confinement import Confinement, ConfinementError
from yourcut.core.semantic import CraftCall, Registry, SemanticError
from yourcut.mcp.guard import is_raw_dispatch_name, raw_argument_key

__all__ = [
    "CraftAdapter",
    "CraftAdapterError",
    "CraftResult",
    "ENGINES",
    "TICKS_PER_SECOND",
    "seconds_to_ticks",
    "translate_engine_call",
]

ENGINES = ("filmcraft", "effectcraft", "soundcraft")
# filmcraft-time : Tick à 254 016 000 000/s (même base que Premiere).
TICKS_PER_SECOND = 254_016_000_000
_BINARY_NAMES = {engine: engine + "-cli" for engine in ENGINES}
_DEFAULT_TIMEOUT_S = 120.0
_MAX_TIMEOUT_S = 3600.0
_DEFAULT_MAX_OUTPUT = 16 * 1024 * 1024
_STDERR_TAIL = 2000


class CraftAdapterError(RuntimeError):
    """Refus ou échec d'exécution typé. ``code`` est stable, sans chemin."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code
        # Résultats déjà obtenus quand execute_many s'arrête sur un échec.
        self.completed: tuple = ()


@dataclass(frozen=True)
class CraftResult:
    """Résultat interne d'un appel exécuté (jamais exposé tel quel au MCP)."""

    engine: str
    command_id: str
    exit_code: int
    result: Any = None
    stderr_tail: str = ""
    # Id réellement exécuté après traduction (== command_id sauf tableau
    # de traduction, ex. effects.addKeyframe -> effects.setParam).
    engine_command_id: str = ""

    def to_public_dict(self) -> dict:
        """Vue journalisable : ni stderr brut, ni chemin (déjà expurgés)."""
        return {
            "engine": self.engine,
            "command_id": self.command_id,
            "engine_command_id": self.engine_command_id or self.command_id,
            "exit_code": self.exit_code,
            "result": self.result,
        }


def _fail(code: str, message: str) -> CraftAdapterError:
    return CraftAdapterError(code, message)


def seconds_to_ticks(seconds: object) -> int:
    """Secondes (timeline ou média selon la commande) → ticks FilmCraft."""
    if isinstance(seconds, bool) or not isinstance(seconds, (int, float)) \
            or not math.isfinite(seconds) or seconds < 0:
        raise _fail("bad_param", "temps en secondes invalide: %r" % (seconds,))
    return int(round(float(seconds) * TICKS_PER_SECOND))


def _engine_id(value: object, name: str) -> int:
    """Id numérique moteur : int > 0, ou chaîne de chiffres convertie."""
    if isinstance(value, bool):
        raise _fail("bad_param", "%s: id numérique requis" % name)
    if isinstance(value, int) and value > 0:
        return value
    if isinstance(value, str) and value.isdigit() and int(value) > 0:
        return int(value)
    raise _fail(
        "bad_param",
        "%s: id numérique Craft requis (reçu %r) ; un id sémantique "
        "non numérique doit être résolu côté serveur avant l'adaptateur"
        % (name, value),
    )


def _strip_ref(value: object, name: str) -> object:
    """Référence de piste/strip : ``A1``/``C1``/``Mix`` ou id numérique."""
    if isinstance(value, str) and value and not value.isdigit():
        return value
    return _engine_id(value, name)


def translate_engine_call(call: CraftCall) -> tuple:
    """Traduit (commande, paramètres YourCut) → schéma réel du moteur.

    Retourne ``(engine_command_id, engine_params)``. Seules les commandes
    du tableau ci-dessous sont traduites ; les autres passent inchangées.
    Lève ``CraftAdapterError(bad_param)`` si une valeur ne peut pas être
    traduite fidèlement (jamais de perte silencieuse : ex. les ``values``
    d'étalonnage de ``lumetri.setSection`` ne sont pas jetées, elles
    doivent passer par ``effects.setParam`` sur l'effet ``lumetri``).
    """
    params = dict(call.params)
    if call.engine != "filmcraft":
        return call.command_id, params
    cid = call.command_id

    def need(name):
        if name not in params:
            raise _fail("bad_param", "%s: paramètre %s manquant" % (cid, name))
        return params[name]

    if cid == "effects.apply":
        return cid, {"clips": [_engine_id(need("clip_id"), "clip_id")],
                     "effect": need("effect_id")}
    if cid == "effects.setParam":
        return cid, {"clip": _engine_id(need("clip_id"), "clip_id"),
                     "effect": need("effect_id"), "param": need("param"),
                     "value": need("value")}
    if cid == "effects.addKeyframe":
        # Moteur : addKeyframe bascule un point sans valeur ; écrire un
        # point typé (temps timeline + valeur) = setParam keyframe:true.
        return "effects.setParam", {
            "clip": _engine_id(need("clip_id"), "clip_id"),
            "effect": need("effect_id"), "param": need("param"),
            "value": need("value"),
            "time": seconds_to_ticks(need("at_seconds")),
            "keyframe": True,
        }
    if cid == "effects.setInterpolation":
        # mediaTime = temps média (source), pas timeline : l'appelant
        # sémantique fournit at_seconds déjà converti en temps média.
        return cid, {"clip": _engine_id(need("clip_id"), "clip_id"),
                     "effect": need("effect_id"), "param": need("param"),
                     "mediaTime": seconds_to_ticks(need("at_seconds")),
                     "interpolation": need("mode")}
    if cid == "captions.add":
        start, end = need("start_seconds"), need("end_seconds")
        seconds_to_ticks(start)
        if isinstance(end, bool) or not isinstance(end, (int, float)) \
                or not math.isfinite(end) or end <= start:
            raise _fail("bad_param", "captions.add: end_seconds <= start_seconds")
        return cid, {"track": _strip_ref(need("track_id"), "track_id"),
                     "text": need("text"), "seconds": float(start),
                     "durationSeconds": float(end) - float(start)}
    if cid == "captions.setText":
        return cid, {"caption": _engine_id(need("caption_id"), "caption_id"),
                     "text": need("text")}
    if cid == "captions.split":
        return cid, {"caption": _engine_id(need("caption_id"), "caption_id"),
                     "time": seconds_to_ticks(need("at_seconds"))}
    if cid == "captions.merge":
        ids = need("caption_ids")
        if not isinstance(ids, (list, tuple)) or not ids:
            raise _fail("bad_param", "captions.merge: caption_ids non vide requis")
        return cid, {"captions": [_engine_id(i, "caption_ids") for i in ids]}
    if cid == "lumetri.setSection":
        values = params.get("values") or {}
        if not isinstance(values, Mapping) or set(values) - {"on"}:
            raise _fail(
                "bad_param",
                "lumetri.setSection ne prend que section/on côté moteur ; "
                "les valeurs d'étalonnage passent par effects.setParam "
                "(effect_id=lumetri), pas par values=%r" % (values,),
            )
        return cid, {"clip": _engine_id(need("clip_id"), "clip_id"),
                     "section": need("section"),
                     "on": bool(values.get("on", True))}
    if cid == "mixer.addInsert":
        return cid, {"strip": _strip_ref(need("track_id"), "track_id"),
                     "effect": need("effect_id")}
    if cid == "mixer.addSend":
        return cid, {"strip": _strip_ref(need("track_id"), "track_id"),
                     "target": _strip_ref(need("bus_id"), "bus_id"),
                     "levelDb": need("level_db")}
    if cid == "mixer.setValue":
        return cid, {"strip": _strip_ref(need("track_id"), "track_id"),
                     "lane": need("param"), "value": need("value")}
    if cid == "captions.setTimes":
        return cid, {"caption": _engine_id(need("caption_id"), "caption_id"),
                     "startSeconds": float(need("start_seconds")),
                     "endSeconds": float(need("end_seconds"))}
    # Commandes réelles pas encore allowlistées (voir REGISTRY_GAPS dans
    # craft_adapter_operations) : traduction prête pour le jour où la
    # zone registre les ajoute ; l'allowlist reste la seule porte.
    if cid in ("sequence.applyVideoTransition",
               "sequence.applyAudioTransition"):
        duration, fps = need("duration_seconds"), params.get("fps", 25.0)
        if isinstance(duration, bool) \
                or not isinstance(duration, (int, float)) \
                or isinstance(fps, bool) \
                or not isinstance(fps, (int, float)) or fps <= 0:
            raise _fail("bad_param", "%s: duration_seconds/fps invalides" % cid)
        return cid, {"clip": _engine_id(need("clip_id"), "clip_id"),
                     "effect": need("transition"),
                     "frames": max(1, int(round(duration * fps))),
                     "edge": params.get("edge", "out"),
                     "align": params.get("align", "center"),
                     "reverse": bool(params.get("reverse", False))}
    if cid == "clip.speedDuration":
        return cid, {"clips": [_engine_id(need("clip_id"), "clip_id")],
                     "speed": need("speed_percent"),
                     "reverse": bool(params.get("reverse", False)),
                     "ripple": bool(params.get("ripple", False)),
                     "maintainPitch": bool(params.get("maintain_pitch", True)),
                     "interpolation": params.get("interpolation",
                                                 "frameSampling")}
    if cid == "graphics.newText":
        out = {"text": need("text"),
               "seconds": float(need("duration_seconds")),
               "time": seconds_to_ticks(need("start_seconds"))}
        if params.get("track_index") is not None:
            out["track"] = params["track_index"]
        if params.get("font_size") is not None:
            out["size"] = params["font_size"]
        if params.get("position") is not None:
            out["position"] = params["position"]
        return cid, out
    if cid == "graphics.setText":
        return cid, {"clip": _engine_id(need("clip_id"), "clip_id"),
                     "text": need("text")}
    if cid == "graphics.set":
        return cid, {"clip": _engine_id(need("clip_id"), "clip_id"),
                     "props": need("props")}
    if cid == "scopes.read":
        return cid, {"seconds": float(need("at_seconds")),
                     "scopes": params.get("scopes"),
                     "colorSpace": params.get("color_space", "auto"),
                     "columns": params.get("columns", 8),
                     "peaks": params.get("peaks", 8)}
    if cid == "essentialSound.setType":
        return cid, {"clips": [_engine_id(need("clip_id"), "clip_id")],
                     "type": need("audio_type")}
    if cid == "essentialSound.set":
        return cid, {"clips": [_engine_id(need("clip_id"), "clip_id")],
                     "values": need("values")}
    if cid == "essentialSound.generateDucking":
        return cid, {"clips": [_engine_id(need("clip_id"), "clip_id")]}
    if cid == "mixer.setInsert":
        return cid, {"strip": _strip_ref(need("track_id"), "track_id"),
                     "slot": need("slot"), "params": need("values")}
    if cid == "mixer.setStrip":
        values = need("values")
        allowed = {"name", "volumeDb", "pan", "muted", "solo", "recordArm",
                   "soloSafe", "mode", "output", "inputMap", "channels"}
        if not isinstance(values, Mapping) or not values \
                or set(values) - allowed:
            raise _fail(
                "bad_param",
                "mixer.setStrip: values hors schéma moteur %r"
                % (sorted(set(values) - allowed) if isinstance(values, Mapping)
                   else values,),
            )
        return cid, {"strip": _strip_ref(need("track_id"), "track_id"),
                     **dict(values)}
    return cid, params


class CraftAdapter:
    """Exécute des :class:`CraftCall` via les CLI Craft, un processus/appel.

    ``binaries`` : moteur → chemin absolu de sa CLI (``filmcraft-cli``…).
    ``project_paths`` : moteur → fichier projet, obligatoirement sous les
    racines du confinement ; requis pour toute écriture.
    """

    def __init__(
        self,
        registry: Registry,
        confinement: Confinement,
        binaries: Mapping[str, object],
        project_paths: Optional[Mapping[str, object]] = None,
        *,
        timeout_s: float = _DEFAULT_TIMEOUT_S,
        max_output_bytes: int = _DEFAULT_MAX_OUTPUT,
        approval_gate: Optional[Callable[[CraftCall], bool]] = None,
    ) -> None:
        # Gate d'approbation signée injecté par la couche plan ; il
        # doit revérifier l'assertion signée (signature, hash exact,
        # expiration) à chaque appel et être idempotent (execute_many
        # pré-valide puis exécute). None = aucune écriture approuvée.
        if approval_gate is not None and not callable(approval_gate):
            raise _fail("config", "approval_gate doit être callable ou None")
        self._approval_gate = approval_gate
        if not isinstance(registry, Registry):
            raise _fail("config", "registry doit être un Registry sémantique")
        if not isinstance(confinement, Confinement):
            raise _fail("config", "confinement doit être un Confinement")
        self._registry = registry
        self._confinement = confinement
        self._timeout_s = self._check_timeout(timeout_s)
        if (
            not isinstance(max_output_bytes, int)
            or isinstance(max_output_bytes, bool)
            or max_output_bytes <= 0
        ):
            raise _fail("config", "max_output_bytes doit être un entier > 0")
        self._max_output = max_output_bytes

        self._binaries: dict = {}
        for engine, raw in (binaries or {}).items():
            if engine not in ENGINES:
                raise _fail("config", "moteur inconnu: %r" % (engine,))
            self._binaries[engine] = self._check_binary(engine, raw)
        if not self._binaries:
            raise _fail("config", "aucun binaire Craft configuré")

        self._projects: dict = {}
        for engine, raw in (project_paths or {}).items():
            if engine not in ENGINES:
                raise _fail("config", "moteur inconnu: %r" % (engine,))
            if not isinstance(raw, (str, os.PathLike)) or not str(raw):
                raise _fail("config", "chemin projet invalide pour %s" % engine)
            # Le confinement est vérifié à chaque exécution (racines et
            # identité revérifiées), pas figé ici.
            self._projects[engine] = str(raw)

    # -- configuration -------------------------------------------------------
    @staticmethod
    def _check_timeout(value: object) -> float:
        if (
            isinstance(value, bool)
            or not isinstance(value, (int, float))
            or not math.isfinite(value)
            or value <= 0
            or value > _MAX_TIMEOUT_S
        ):
            raise _fail(
                "config",
                "timeout doit être dans ]0, %g] secondes" % _MAX_TIMEOUT_S,
            )
        return float(value)

    def _check_binary(self, engine: str, raw: object) -> str:
        if not isinstance(raw, (str, os.PathLike)) or not str(raw):
            raise _fail("binary_invalid", "binaire %s invalide" % engine)
        path = Path(raw)
        expected = {_BINARY_NAMES[engine], _BINARY_NAMES[engine] + ".exe"}
        if not path.is_absolute() or path.name not in expected:
            raise _fail(
                "binary_invalid",
                "binaire %s : chemin absolu nommé %s exigé"
                % (engine, _BINARY_NAMES[engine]),
            )
        if not path.is_file() or not os.access(path, os.X_OK):
            raise _fail("binary_missing", "binaire %s absent ou non exécutable" % engine)
        # Un binaire sous une racine d'écriture a pu y être déposé par un
        # export/import : ne jamais l'exécuter.
        _read, write_roots = self._confinement.roots_for_engine()
        resolved = path.resolve()
        for root in write_roots:
            if resolved == root or root in resolved.parents:
                raise _fail(
                    "binary_invalid",
                    "binaire %s sous une racine d'écriture : refusé" % engine,
                )
        return str(path)

    # -- revalidation ---------------------------------------------------------
    def _revalidate(self, call: object) -> CraftCall:
        if not isinstance(call, CraftCall):
            raise _fail(
                "not_allowlisted",
                "seul un CraftCall sémantique est exécutable (jamais un id libre)",
            )
        # Garde allowlist (guard.py, docs/securite-command-run.md §3.5) :
        # familles brutes refusées même si le registre était corrompu
        # et les contenait. Défense en profondeur, avant le registre.
        if is_raw_dispatch_name(call.tool) \
                or is_raw_dispatch_name(call.command_id):
            raise _fail(
                "not_allowlisted",
                "commande brute refusée (profil YourCut, raw vide)",
            )
        params = call.params
        server_names = set(call.server_param_names)
        caller = {k: v for k, v in params.items() if k not in server_names}
        if raw_argument_key(caller) is not None:
            raise _fail(
                "forbidden_param",
                "paramètre d'exécution brute refusé, y compris imbriqué",
            )
        server = {k: params[k] for k in server_names}
        # Aucune auto-approbation : le niveau déclaré par le
        # descripteur ne prouve rien. Seul le gate signé injecté
        # atteste l'approbation du plan exact pour cet appel.
        approved = enhanced = False
        if call.access == "write" or call.approval in ("plan", "enhanced"):
            gate_ok = False
            if self._approval_gate is not None:
                try:
                    gate_ok = self._approval_gate(call) is True
                except Exception:
                    gate_ok = False
            if not gate_ok:
                raise _fail(
                    "enhanced_approval_required"
                    if call.approval == "enhanced"
                    else "approval_required",
                    "%s exige une approbation signée vérifiée "
                    "(gate absent ou refus) : rien lancé" % call.tool,
                )
            approved = True
            enhanced = call.approval == "enhanced"
        try:
            rebuilt = self._registry.build_call(
                call.tool,
                call.engine,
                call.command_id,
                caller,
                server,
                # Approbation attestée par le gate signé ci-dessus,
                # jamais par l'adaptateur lui-même.
                approved=approved,
                enhanced_approval=enhanced,
            )
        except SemanticError as exc:
            raise _fail(exc.code, str(exc)) from None
        if (
            rebuilt.tool != call.tool
            or rebuilt.engine != call.engine
            or rebuilt.command_id != call.command_id
            or rebuilt.access != call.access
            or rebuilt.approval != call.approval
        ):
            raise _fail(
                "not_allowlisted",
                "descripteur incohérent avec le registre : refusé",
            )
        return rebuilt

    # -- confinement ------------------------------------------------------------
    def _confined_roots(self, access: str) -> tuple:
        read_roots, write_roots = self._confinement.roots_for_engine()
        needed = read_roots if access == "read" else write_roots
        if not needed:
            raise _fail(
                "not_confined",
                "aucune racine %s : exécution refusée (fail-closed)"
                % ("lecture" if access == "read" else "écriture"),
            )
        return read_roots, write_roots

    def _check_server_paths(self, call: CraftCall) -> None:
        params = call.params
        for name in call.server_param_names:
            value = params[name]
            values = value if isinstance(value, (list, tuple)) else (value,)
            for item in values:
                # Direction inconnue au niveau adaptateur (import = lecture
                # d'asset, export = écriture) : le chemin doit être sous une
                # racine, lecture ou écriture, contrôles symlink/deny_write
                # du confinement appliqués dans les deux sens essayés.
                errors = []
                for access in ("write", "read"):
                    try:
                        self._confinement.check_path(access, item)
                        break
                    except ConfinementError as exc:
                        errors.append(exc.code)
                else:
                    raise _fail(
                        "outside_roots",
                        "chemin serveur %r hors racines confinées" % name,
                    ) from None

    def _project_for(self, call: CraftCall) -> Optional[str]:
        project = self._projects.get(call.engine)
        if project is None:
            if call.access == "write":
                raise _fail(
                    "no_project",
                    "écriture %s sans projet configuré : refusée plutôt que perdue"
                    % call.engine,
                )
            return None
        accesses = ("write",) if call.access == "write" else ("read", "write")
        for access in accesses:
            try:
                self._confinement.check_path(access, project)
                return project
            except ConfinementError:
                continue
        raise _fail(
            "outside_roots",
            "projet %s hors racines confinées" % call.engine,
        ) from None

    # -- argv ---------------------------------------------------------------------
    def _build_argv(self, call: CraftCall, project: Optional[str]) -> list:
        binary = self._binaries.get(call.engine)
        if binary is None:
            raise _fail("binary_missing", "aucun binaire configuré pour %s" % call.engine)
        engine_command_id, engine_params = translate_engine_call(call)
        try:
            params_json = json.dumps(
                engine_params,
                ensure_ascii=False,
                separators=(",", ":"),
                sort_keys=True,
                allow_nan=False,
            )
        except (TypeError, ValueError) as exc:
            raise _fail("bad_param", "paramètres non JSON : %s" % exc) from None
        write = call.access == "write"
        if call.engine == "filmcraft":
            argv = [binary]
            if project:
                argv += ["--project", project]
            argv += ["exec", engine_command_id, params_json]
            if write:
                argv.append("--save")
            argv.append("--compact")
            return argv
        if call.engine == "effectcraft":
            argv = [binary]
            if project:
                argv += ["--project", project]
            argv += ["exec", engine_command_id, "--params", params_json]
            if write:
                argv.append("--save")
            argv.append("--json")
            return argv
        # soundcraft : `run --cmd id=json`, jamais `script <fichier>`.
        argv = [binary, "run", "--cmd", "%s=%s" % (engine_command_id, params_json)]
        if project:
            argv += ["--in", project]
            if write:
                argv += ["--save", project, "--in-place"]
        return argv

    # -- expurgation ----------------------------------------------------------------
    def _redact(self, text: str, roots: Sequence[Path]) -> str:
        for root in roots:
            text = text.replace(str(root) + os.sep, "<confined>/")
            text = text.replace(str(root), "<confined>")
        return text

    def _redact_value(self, value: Any, roots: Sequence[Path]) -> Any:
        if isinstance(value, str):
            return self._redact(value, roots)
        if isinstance(value, list):
            return [self._redact_value(item, roots) for item in value]
        if isinstance(value, dict):
            return {k: self._redact_value(v, roots) for k, v in value.items()}
        return value

    # -- exécution ---------------------------------------------------------------------
    def execute(
        self, call: CraftCall, *, timeout_s: Optional[float] = None
    ) -> CraftResult:
        """Exécute un appel allowlisté ; lève :class:`CraftAdapterError` sinon."""
        timeout = self._timeout_s if timeout_s is None else self._check_timeout(timeout_s)
        call = self._revalidate(call)
        read_roots, write_roots = self._confined_roots(call.access)
        self._check_server_paths(call)
        project = self._project_for(call)
        argv = self._build_argv(call, project)
        all_roots = tuple(read_roots) + tuple(write_roots)
        cwd = str(write_roots[0] if call.access == "write" else read_roots[0])
        # Environnement minimal : aucun jeton/secret hérité, HOME et TMPDIR
        # confinés dans la racine de travail.
        env = {
            "PATH": os.environ.get("PATH", "/usr/bin:/bin"),
            "LANG": "C.UTF-8",
            "LC_ALL": "C.UTF-8",
            "HOME": cwd,
            "TMPDIR": cwd,
        }
        try:
            proc = subprocess.Popen(
                argv,
                shell=False,
                stdin=subprocess.DEVNULL,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                cwd=cwd,
                env=env,
                start_new_session=True,
            )
        except OSError as exc:
            raise _fail(
                "spawn_failed",
                "lancement %s impossible : %s" % (call.engine, exc.strerror or exc),
            ) from None
        try:
            stdout_b, stderr_b = proc.communicate(timeout=timeout)
        except subprocess.TimeoutExpired:
            self._kill_group(proc)
            raise _fail(
                "timeout",
                "%s/%s dépassé %gs : groupe de processus tué"
                % (call.engine, call.command_id, timeout),
            ) from None
        if len(stdout_b) > self._max_output or len(stderr_b) > self._max_output:
            raise _fail(
                "output_too_large",
                "%s/%s : sortie au-delà du plafond (%d octets)"
                % (call.engine, call.command_id, self._max_output),
            )
        stdout = stdout_b.decode("utf-8", errors="replace")
        stderr_tail = self._redact(
            stderr_b.decode("utf-8", errors="replace")[-_STDERR_TAIL:], all_roots
        )
        if proc.returncode != 0:
            detail = stderr_tail.strip().splitlines()
            raise _fail(
                "engine_failed",
                "%s/%s exit %d%s"
                % (
                    call.engine,
                    call.command_id,
                    proc.returncode,
                    (": " + detail[-1]) if detail else "",
                ),
            )
        result = self._parse_output(call, stdout)
        return CraftResult(
            engine=call.engine,
            command_id=call.command_id,
            exit_code=proc.returncode,
            result=self._redact_value(result, all_roots),
            stderr_tail=stderr_tail,
            engine_command_id=translate_engine_call(call)[0],
        )

    @staticmethod
    def _kill_group(proc: subprocess.Popen) -> None:
        try:
            os.killpg(proc.pid, signal.SIGKILL)
        except (ProcessLookupError, PermissionError, OSError):
            try:
                proc.kill()
            except OSError:
                pass
        try:
            proc.communicate(timeout=10)
        except Exception:
            pass

    def _parse_output(self, call: CraftCall, stdout: str) -> Any:
        text = stdout.strip()
        if call.engine == "soundcraft":
            # `run` imprime `<id>: <json>` par commande, puis d'éventuelles
            # lignes de fin (save/bounce) : seule la première compte.
            first = text.splitlines()[0] if text else ""
            prefix = call.command_id + ": "
            if not first.startswith(prefix):
                raise _fail(
                    "bad_output",
                    "soundcraft/%s : sortie sans préfixe attendu" % call.command_id,
                )
            text = first[len(prefix):]
        if not text:
            raise _fail(
                "bad_output", "%s/%s : sortie vide" % (call.engine, call.command_id)
            )
        try:
            return json.loads(text)
        except ValueError:
            raise _fail(
                "bad_output",
                "%s/%s : sortie non JSON" % (call.engine, call.command_id),
            ) from None

    def execute_many(
        self, calls: Sequence[CraftCall], *, timeout_s: Optional[float] = None
    ) -> tuple:
        """Exécute séquentiellement, un processus par appel.

        Tous les appels sont **pré-validés avant la première exécution**
        (docs/securite-command-run.md §3.4) : un lot contenant un appel
        brut/forgé/hors allowlist est rejeté en entier, zéro processus
        lancé — pas d'exécution partielle avant le refus. Un échec
        d'exécution en cours de lot (moteur) s'arrête au premier échec :
        l'erreur levée porte ``completed``, les résultats déjà obtenus
        (chaque écriture précédente est sauvée dans le projet, rien
        n'est annulé en silence).
        """
        for call in calls:
            self._revalidate(call)
        results = []
        for call in calls:
            try:
                results.append(self.execute(call, timeout_s=timeout_s))
            except CraftAdapterError as exc:
                exc.completed = tuple(results)
                raise
        return tuple(results)
