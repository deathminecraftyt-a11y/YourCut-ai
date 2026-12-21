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
  qui a construit l'appel ; l'adaptateur ne la réémet pas.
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
from typing import Any, Mapping, Optional, Sequence

from yourcut.core.confinement import Confinement, ConfinementError
from yourcut.core.semantic import CraftCall, Registry, SemanticError
from yourcut.mcp.guard import is_raw_dispatch_name, raw_argument_key

__all__ = [
    "CraftAdapter",
    "CraftAdapterError",
    "CraftResult",
    "ENGINES",
]

ENGINES = ("filmcraft", "effectcraft", "soundcraft")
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

    def to_public_dict(self) -> dict:
        """Vue journalisable : ni stderr brut, ni chemin (déjà expurgés)."""
        return {
            "engine": self.engine,
            "command_id": self.command_id,
            "exit_code": self.exit_code,
            "result": self.result,
        }


def _fail(code: str, message: str) -> CraftAdapterError:
    return CraftAdapterError(code, message)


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
    ) -> None:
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
        try:
            rebuilt = self._registry.build_call(
                call.tool,
                call.engine,
                call.command_id,
                caller,
                server,
                # L'approbation du plan exact a été attestée à la construction
                # (couche plan) ; ici on revérifie allowlist, paramètres et
                # cohérence, puis l'égalité des champs ci-dessous refuse un
                # descripteur dont l'approbation aurait été minorée.
                approved=True,
                enhanced_approval=True,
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
        try:
            params_json = json.dumps(
                call.params,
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
            argv += ["exec", call.command_id, params_json]
            if write:
                argv.append("--save")
            argv.append("--compact")
            return argv
        if call.engine == "effectcraft":
            argv = [binary]
            if project:
                argv += ["--project", project]
            argv += ["exec", call.command_id, "--params", params_json]
            if write:
                argv.append("--save")
            argv.append("--json")
            return argv
        # soundcraft : `run --cmd id=json`, jamais `script <fichier>`.
        argv = [binary, "run", "--cmd", "%s=%s" % (call.command_id, params_json)]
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
