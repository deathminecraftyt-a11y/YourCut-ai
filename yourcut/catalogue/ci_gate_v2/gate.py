"""Garde CI du catalogue v2 — logique pure, lecture seule, arbre gelé exigé.

Prototype selon ``docs/catalogue/plan-tests-ci.md`` (§2 convention cible,
§3 ordre d'exécution, §5 garde anti-saut-silencieux) et
``docs/catalogue/normalisation-imports-v2.md`` (manifeste hash, refus si
l'arbre a changé). Il succède au prototype ``ci_gate`` (v1 : comptages AST
+ plancher 1300) en ajoutant ce qui manquait pour brancher la CI :

1. **Loader discover simulé** : ``simulate_discover()`` modélise, sans
   importer ni exécuter aucun code du catalogue, ce que ferait
   ``python3 -m unittest discover -s yourcut/catalogue -t .`` :
   racine sans ``__init__.py`` = ``ImportError`` « Start directory is not
   importable » (plan §1.2), dossier sans ``__init__.py`` = descente
   silencieusement sautée, import bare sans hack ``sys.path`` = échec
   d'import prédit (``_FailedTest``), bare dans un ``try`` = fragile
   (fallback, cas ``agent_091``). Le plancher s'applique donc aussi aux
   cas *découverts simulés*, pas seulement aux ``def test_*`` comptés :
   c'est la garde anti-faux-vert du plan §1.2/§5.
2. **Refus si l'arbre bouge** : manifeste SHA-256 (dossiers + fichiers
   ``.py``, hors dossiers outils et non-Python, même périmètre que la
   normalisation v2) pris dans la même passe que le scan, puis re-hashé
   après la mesure. Tout écart (modifié/ajouté/supprimé, dossier
   ajouté/supprimé) refuse le verdict : une mesure prise sur un arbre en
   mouvement mélange deux états et ne prouve rien. En CI (checkout figé)
   le refus ne doit jamais se déclencher ; en local, avec des zones
   parallèles qui écrivent, il est attendu — c'est son rôle.
3. **Step CI séparé + timeout proposé** : ``propose_ci_step()`` calcule,
   depuis la durée mesurée du garde, le YAML de deux steps séparés
   (garde strict, puis discover), leurs ``timeout-minutes`` et le
   timeout de job suggéré (plan §3 étape 5 : relever le job plutôt que
   déplacer le step après les builds Rust).

Comptages repris de la v1, mêmes définitions (réconciliation plan §1.1 :
105 imports bare / 99 fichiers, 5 hacks) : dossiers et ``__init__.py``
manquants, fichiers/fonctions de test AST, imports bare de module frère,
hacks ``sys.path`` (v2 : ``insert``/``append``/``extend``/``+=``),
erreurs de parse bloquantes. Les dossiers outils (``ci_gate``,
``ci_gate_v2``, ``normalisation_imports{,_v2}``) sont exclus du scan :
un garde ne gonfle pas le plancher qu'il surveille avec ses propres
tests, et le manifeste ne refuse pas sur ses propres écritures.

Rien ici n'écrit, n'importe le code scanné, ni ne lance de test.
"""

from __future__ import annotations

import ast
import hashlib
import math
import os
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable

DEFAULT_FLOOR = 1300
EXCLUDED_DIRS = frozenset(
    {
        "ci_gate",
        "ci_gate_v2",
        "normalisation_imports",
        "normalisation_imports_v2",
        "__pycache__",
    }
)
DISCOVER_COMMAND = (
    "python3 -m unittest discover -s yourcut/catalogue -t . -p 'test_*.py'"
)


# ------------------------------------------------------------------ rapport


@dataclass(frozen=True)
class BareImport:
    """Import bare : chemin relatif, ligne, module visé, forme, dans un try."""

    path: str
    line: int
    module: str
    kind: str  # "from" ou "import"
    in_try: bool = False


@dataclass(frozen=True)
class ParseError:
    path: str
    line: int | None
    message: str


@dataclass(frozen=True)
class TestFileInfo:
    """Ce que la simulation discover doit savoir d'un fichier de test."""

    path: str
    test_functions: int
    bare_imports: int = 0
    bare_outside_try: int = 0
    sys_path_hacks: int = 0
    parse_error: bool = False


@dataclass(frozen=True)
class GateReport:
    """Comptages bruts d'un scan. ``missing_init`` utilise ``"."`` pour la racine."""

    root: str
    directories: int
    missing_init: tuple[str, ...]
    python_files: int
    test_files: int
    test_functions: int
    bare_imports: tuple[BareImport, ...]
    sys_path_hacks: tuple[str, ...]  # "chemin:ligne"
    parse_errors: tuple[ParseError, ...]
    test_file_infos: tuple[TestFileInfo, ...] = ()

    @property
    def bare_import_count(self) -> int:
        return len(self.bare_imports)

    @property
    def bare_import_files(self) -> int:
        return len({item.path for item in self.bare_imports})


# ----------------------------------------------------------------- manifeste


@dataclass(frozen=True)
class ManifestEntry:
    path: str
    sha256: str
    size: int


@dataclass(frozen=True)
class Manifest:
    directories: tuple[str, ...]  # "." = racine
    entries: tuple[ManifestEntry, ...]
    tree_hash: str


def diff_manifests(before: Manifest, after: Manifest) -> tuple[str, ...]:
    """Écarts entre deux manifestes ; vide = arbre inchangé."""
    diffs: list[str] = []
    old_dirs, new_dirs = set(before.directories), set(after.directories)
    diffs += [f"dossier ajouté : {d}" for d in sorted(new_dirs - old_dirs)]
    diffs += [f"dossier supprimé : {d}" for d in sorted(old_dirs - new_dirs)]
    old = {entry.path: entry for entry in before.entries}
    new = {entry.path: entry for entry in after.entries}
    diffs += [f"fichier ajouté : {p}" for p in sorted(new.keys() - old.keys())]
    diffs += [f"fichier supprimé : {p}" for p in sorted(old.keys() - new.keys())]
    diffs += [
        f"fichier modifié : {p}"
        for p in sorted(old.keys() & new.keys())
        if old[p].sha256 != new[p].sha256
    ]
    return tuple(diffs)


# ---------------------------------------------------------------------- scan


def _is_excluded(name: str, excluded: frozenset[str]) -> bool:
    return name in excluded or name.startswith(".")


def _collect(
    root: Path, excluded: frozenset[str]
) -> tuple[list[Path], list[Path]]:
    directories: list[Path] = []
    python_files: list[Path] = []
    for current, dir_names, file_names in os.walk(root):
        dir_names[:] = sorted(
            name for name in dir_names if not _is_excluded(name, excluded)
        )
        current_path = Path(current)
        directories.append(current_path)
        for name in sorted(file_names):
            if name.endswith(".py"):
                python_files.append(current_path / name)
    directories.sort()
    python_files.sort()
    return directories, python_files


def _check_root(root: str | Path) -> Path:
    root_path = Path(root)
    if not root_path.exists():
        raise FileNotFoundError(f"racine catalogue introuvable : {root_path}")
    if not root_path.is_dir():
        raise NotADirectoryError(f"racine catalogue pas un dossier : {root_path}")
    return root_path


def _manifest_of(
    root_path: Path,
    directories: list[Path],
    hashed: list[tuple[str, str, int]],
) -> Manifest:
    dir_names = tuple(
        sorted(
            "."
            if directory == root_path
            else directory.relative_to(root_path).as_posix()
            for directory in directories
        )
    )
    entries = tuple(
        ManifestEntry(path=path, sha256=sha, size=size)
        for path, sha, size in sorted(hashed)
    )
    digest = hashlib.sha256()
    for directory in dir_names:
        digest.update(f"dir\0{directory}\n".encode("utf-8"))
    for entry in entries:
        digest.update(
            f"file\0{entry.path}\0{entry.sha256}\0{entry.size}\n".encode("utf-8")
        )
    return Manifest(
        directories=dir_names, entries=entries, tree_hash=digest.hexdigest()
    )


def build_manifest(
    root: str | Path, excluded_dirs: frozenset[str] = EXCLUDED_DIRS
) -> Manifest:
    """Empreinte de l'arbre dont le verdict dépend (lecture seule, hash seul)."""
    root_path = _check_root(root)
    directories, python_files = _collect(root_path, excluded_dirs)
    hashed = []
    for path in python_files:
        data = path.read_bytes()
        hashed.append(
            (
                path.relative_to(root_path).as_posix(),
                hashlib.sha256(data).hexdigest(),
                len(data),
            )
        )
    return _manifest_of(root_path, directories, hashed)


def _is_sys_path_hack_call(node: ast.Call) -> bool:
    func = node.func
    if not (
        isinstance(func, ast.Attribute)
        and func.attr in ("insert", "append", "extend")
    ):
        return False
    value = func.value
    return (
        isinstance(value, ast.Attribute)
        and value.attr == "path"
        and isinstance(value.value, ast.Name)
        and value.value.id == "sys"
    )


def _is_sys_path_augassign(node: ast.AugAssign) -> bool:
    target = node.target
    return (
        isinstance(target, ast.Attribute)
        and target.attr == "path"
        and isinstance(target.value, ast.Name)
        and target.value.id == "sys"
    )


def _walk_with_try(node: ast.AST, in_try: bool = False):
    """Parcours AST en sachant si le nœud est dans le corps d'un ``try``."""
    yield node, in_try
    child_in_try = in_try or isinstance(node, ast.Try)
    for child in ast.iter_child_nodes(node):
        # Les handlers/else/finally d'un Try ne sont pas le corps protégé :
        # un bare là n'a pas de fallback, il casse comme un bare normal.
        if isinstance(node, ast.Try) and child not in node.body:
            yield from _walk_with_try(child, in_try)
        else:
            yield from _walk_with_try(child, child_in_try)


@dataclass(frozen=True)
class Snapshot:
    """Scan + manifeste pris dans la même passe (mêmes octets lus)."""

    report: GateReport
    manifest: Manifest


def snapshot(
    root: str | Path, excluded_dirs: frozenset[str] = EXCLUDED_DIRS
) -> Snapshot:
    """Scanne ``root`` en lecture seule : AST uniquement, aucun import.

    Lève ``FileNotFoundError``/``NotADirectoryError`` si la racine est
    invalide : un garde qui ne trouve pas le catalogue échoue, il ne
    passe jamais en silence.
    """
    root_path = _check_root(root)
    directories, python_files = _collect(root_path, excluded_dirs)
    missing_init = tuple(
        "." if directory == root_path else directory.relative_to(root_path).as_posix()
        for directory in directories
        if not (directory / "__init__.py").is_file()
    )

    siblings_by_dir: dict[Path, set[str]] = {}
    for directory in directories:
        names = {
            path.stem
            for path in python_files
            if path.parent == directory and path.stem != "__init__"
        }
        names |= {
            path.name
            for path in directories
            if path.parent == directory and not _is_excluded(path.name, excluded_dirs)
        }
        siblings_by_dir[directory] = names

    hashed: list[tuple[str, str, int]] = []
    test_files = 0
    test_functions = 0
    bare_imports: list[BareImport] = []
    sys_path_hacks: list[str] = []
    parse_errors: list[ParseError] = []
    infos: list[TestFileInfo] = []

    for path in python_files:
        relative = path.relative_to(root_path).as_posix()
        data = path.read_bytes()
        hashed.append((relative, hashlib.sha256(data).hexdigest(), len(data)))
        is_test_file = path.name.startswith("test_")
        if is_test_file:
            test_files += 1
        file_functions = file_bare = file_bare_outside = file_hacks = 0
        file_parse_error = False
        try:
            tree = ast.parse(data.decode("utf-8"), filename=relative)
        except SyntaxError as error:
            parse_errors.append(
                ParseError(relative, error.lineno, error.msg or "syntaxe invalide")
            )
            file_parse_error = True
            tree = None
        except UnicodeDecodeError as error:
            parse_errors.append(ParseError(relative, None, f"UTF-8 invalide : {error}"))
            file_parse_error = True
            tree = None

        if tree is not None:
            siblings = siblings_by_dir[path.parent] - {path.stem}
            for node, in_try in _walk_with_try(tree):
                if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                    if is_test_file and node.name.startswith("test_"):
                        file_functions += 1
                elif isinstance(node, ast.ImportFrom):
                    if node.level == 0 and node.module:
                        if node.module.split(".")[0] in siblings:
                            bare_imports.append(
                                BareImport(
                                    relative, node.lineno, node.module, "from", in_try
                                )
                            )
                            file_bare += 1
                            file_bare_outside += 0 if in_try else 1
                elif isinstance(node, ast.Import):
                    for alias in node.names:
                        if alias.name.split(".")[0] in siblings:
                            bare_imports.append(
                                BareImport(
                                    relative, node.lineno, alias.name, "import", in_try
                                )
                            )
                            file_bare += 1
                            file_bare_outside += 0 if in_try else 1
                elif isinstance(node, ast.Call) and _is_sys_path_hack_call(node):
                    sys_path_hacks.append(f"{relative}:{node.lineno}")
                    file_hacks += 1
                elif isinstance(node, ast.AugAssign) and _is_sys_path_augassign(node):
                    sys_path_hacks.append(f"{relative}:{node.lineno}")
                    file_hacks += 1
        test_functions += file_functions
        if is_test_file:
            infos.append(
                TestFileInfo(
                    path=relative,
                    test_functions=file_functions,
                    bare_imports=file_bare,
                    bare_outside_try=file_bare_outside,
                    sys_path_hacks=file_hacks,
                    parse_error=file_parse_error,
                )
            )

    bare_imports.sort(key=lambda item: (item.path, item.line, item.module))
    report = GateReport(
        root=str(root_path),
        directories=len(directories),
        missing_init=missing_init,
        python_files=len(python_files),
        test_files=test_files,
        test_functions=test_functions,
        bare_imports=tuple(bare_imports),
        sys_path_hacks=tuple(sorted(sys_path_hacks)),
        parse_errors=tuple(parse_errors),
        test_file_infos=tuple(infos),
    )
    return Snapshot(report=report, manifest=_manifest_of(root_path, directories, hashed))


def scan(
    root: str | Path, excluded_dirs: frozenset[str] = EXCLUDED_DIRS
) -> GateReport:
    """Comptages seuls (voir ``snapshot`` pour scan + manifeste cohérents)."""
    return snapshot(root, excluded_dirs).report


# ------------------------------------------------------- discover simulé pur


@dataclass(frozen=True)
class DiscoverSimulation:
    """Ce que ``discover -s <racine> -t .`` ferait, sans rien importer.

    ``discovered_cases`` est un proxy AST (``def test_*`` des fichiers
    découverts et importables prédits), pas un comptage ``unittest``
    réel : ``subTest``/génération dynamique peuvent créer un écart,
    d'où le plancher avec marge (plan §5).
    """

    start_not_importable: bool  # racine sans __init__.py : discover lève
    discovered_files: tuple[str, ...]
    undiscovered_files: tuple[str, ...]  # sautés en silence (dossier sans __init__)
    predicted_failed_files: tuple[str, ...]  # _FailedTest prédits
    fragile_files: tuple[str, ...]  # bare dans un try (fallback) ou hack sys.path
    discovered_cases: int


def simulate_discover(report: GateReport) -> DiscoverSimulation:
    missing = set(report.missing_init)
    if "." in missing:
        return DiscoverSimulation(
            start_not_importable=True,
            discovered_files=(),
            undiscovered_files=tuple(info.path for info in report.test_file_infos),
            predicted_failed_files=(),
            fragile_files=(),
            discovered_cases=0,
        )
    discovered: list[str] = []
    undiscovered: list[str] = []
    predicted_failed: list[str] = []
    fragile: list[str] = []
    cases = 0
    for info in report.test_file_infos:
        parts = info.path.split("/")[:-1]
        chain = ["/".join(parts[: i + 1]) for i in range(len(parts))]
        if any(directory in missing for directory in chain):
            undiscovered.append(info.path)
            continue
        discovered.append(info.path)
        # Un hack sys.path rend le bare résoluble (au prix d'une pollution
        # sys.modules, plan §4) : pas d'échec prédit, mais fragile.
        bare_breaks = info.bare_outside_try > 0 and info.sys_path_hacks == 0
        if info.parse_error or bare_breaks:
            predicted_failed.append(info.path)
            continue
        if info.bare_imports or info.sys_path_hacks:
            fragile.append(info.path)
        cases += info.test_functions
    return DiscoverSimulation(
        start_not_importable=False,
        discovered_files=tuple(discovered),
        undiscovered_files=tuple(undiscovered),
        predicted_failed_files=tuple(predicted_failed),
        fragile_files=tuple(fragile),
        discovered_cases=cases,
    )


# ------------------------------------------------------------------- verdict


@dataclass(frozen=True)
class GateResult:
    passed: bool
    floor: int
    strict: bool
    failures: tuple[str, ...]
    tree_diffs: tuple[str, ...] = ()

    @property
    def tree_moved(self) -> bool:
        return bool(self.tree_diffs)


def evaluate(
    report: GateReport,
    simulation: DiscoverSimulation | None = None,
    floor: int = DEFAULT_FLOOR,
    strict: bool = True,
    tree_diffs: tuple[str, ...] = (),
) -> GateResult:
    """Verdict du garde.

    Toujours : plancher AST, zéro erreur de parse, arbre inchangé pendant
    la mesure (sinon refus : la mesure mélange deux états).
    En strict (défaut, convention cible plan §2) s'ajoutent : plancher sur
    les cas découverts simulés, zéro ``__init__.py`` manquant, zéro import
    bare, zéro hack ``sys.path``, discover simulé sans racine non
    importable, sans fichier sauté en silence, sans échec prédit.
    ``strict=False`` = plancher seul (plan §5), pour prouver avant
    normalisation que le catalogue existe et n'est pas vide — il ne
    prouve pas qu'il est découvrable, le rapport le dit.
    """
    if simulation is None:
        simulation = simulate_discover(report)
    failures: list[str] = []
    if tree_diffs:
        failures.append(
            f"arbre en mouvement pendant la mesure : {len(tree_diffs)} écart(s), "
            "verdict refusé (geler l'arbre ou relancer, plan §3 étape 0)"
        )
    if report.test_functions < floor:
        failures.append(
            f"plancher non atteint : {report.test_functions} fonctions de test "
            f"< {floor} (découverte catalogue incomplète ?)"
        )
    if report.parse_errors:
        failures.append(
            f"{len(report.parse_errors)} fichier(s) Python illisible(s) par AST"
        )
    if strict:
        if simulation.discovered_cases < floor:
            failures.append(
                f"plancher découvert simulé non atteint : "
                f"{simulation.discovered_cases} cas < {floor} "
                "(discover sauterait le catalogue, faux vert plan §1.2)"
            )
        if simulation.start_not_importable:
            failures.append(
                "discover simulé : racine sans __init__.py, "
                "« Start directory is not importable »"
            )
        if simulation.undiscovered_files and not simulation.start_not_importable:
            failures.append(
                f"{len(simulation.undiscovered_files)} fichier(s) de test "
                "sauté(s) en silence par discover (dossier sans __init__.py)"
            )
        if simulation.predicted_failed_files:
            failures.append(
                f"{len(simulation.predicted_failed_files)} échec(s) d'import "
                "prédit(s) par discover simulé (_FailedTest)"
            )
        if report.missing_init:
            failures.append(
                f"{len(report.missing_init)} dossier(s) sans __init__.py "
                f"(sur {report.directories})"
            )
        if report.bare_imports:
            failures.append(
                f"{report.bare_import_count} import(s) bare dans "
                f"{report.bare_import_files} fichier(s)"
            )
        if report.sys_path_hacks:
            failures.append(f"{len(report.sys_path_hacks)} hack(s) sys.path")
    return GateResult(
        passed=not failures,
        floor=floor,
        strict=strict,
        failures=tuple(failures),
        tree_diffs=tuple(tree_diffs),
    )


# ------------------------------------------------- step CI séparé + timeouts


@dataclass(frozen=True)
class CiStepProposal:
    """YAML proposé (non appliqué) : garde et discover en steps séparés."""

    yaml: str
    gate_timeout_minutes: int
    discover_timeout_minutes: int
    job_timeout_minutes: int
    warnings: tuple[str, ...] = field(default_factory=tuple)


def propose_ci_step(
    gate_seconds: float,
    floor: int = DEFAULT_FLOOR,
    discover_seconds: float | None = None,
) -> CiStepProposal:
    """Timeouts déduits des durées mesurées, jamais devinés en silence.

    Garde : ×4 la durée mesurée + 1 min, borné [3, 10] (runner CI plus
    lent ou plus rapide que la VM locale, arbre qui grandit).
    Discover : ×2 + 2 min, borné [5, 20] si la durée est mesurée
    (plan §3 étape 4) ; sinon 10 min (plan §3 étape 5) avec avertissement
    explicite. Job : somme des deux steps + 5 min pour checkout et steps
    existants — relever le job plutôt que déplacer le step après les
    builds Rust (plan §3 étape 5).
    """
    warnings: list[str] = []
    gate_timeout = min(10, max(3, math.ceil(gate_seconds * 4 / 60) + 1))
    if gate_seconds > 120:
        warnings.append(
            f"garde lent en local ({gate_seconds:.0f} s) : re-mesurer sur le "
            "runner avant de figer le timeout"
        )
    if discover_seconds is None:
        discover_timeout = 10
        warnings.append(
            "durée discover non mesurée (plan §3 étape 4 pas encore faite) : "
            "timeout 10 min par défaut, à ajuster après mesure locale"
        )
    else:
        discover_timeout = min(20, max(5, math.ceil(discover_seconds * 2 / 60) + 2))
    job_timeout = gate_timeout + discover_timeout + 5
    if job_timeout > 10:
        warnings.append(
            f"timeout du job check à relever à {job_timeout} min "
            "(10 min actuels) plutôt que déplacer le step après les builds Rust"
        )
    yaml = (
        "      - name: Garde catalogue 1320 (plancher, imports, discover simulé)\n"
        f"        timeout-minutes: {gate_timeout}\n"
        "        run: |\n"
        "          set -euo pipefail\n"
        '          echo "[heartbeat $(date -u +%H:%M:%S) UTC] garde catalogue"\n'
        f"          python3 -m yourcut.catalogue.ci_gate_v2 --floor {floor}\n"
        "\n"
        "      - name: Tests catalogue 1320 (unittest discover)\n"
        f"        timeout-minutes: {discover_timeout}\n"
        "        run: |\n"
        "          set -euo pipefail\n"
        '          echo "[heartbeat $(date -u +%H:%M:%S) UTC] tests catalogue"\n'
        f"          {DISCOVER_COMMAND}\n"
    )
    return CiStepProposal(
        yaml=yaml,
        gate_timeout_minutes=gate_timeout,
        discover_timeout_minutes=discover_timeout,
        job_timeout_minutes=job_timeout,
        warnings=tuple(warnings),
    )


# ----------------------------------------------------------------- contrôle


@dataclass(frozen=True)
class GateCheck:
    report: GateReport
    simulation: DiscoverSimulation
    result: GateResult
    tree_hash: str
    duration_seconds: float


def check(
    root: str | Path,
    floor: int = DEFAULT_FLOOR,
    strict: bool = True,
    excluded_dirs: frozenset[str] = EXCLUDED_DIRS,
    between: Callable[[], None] | None = None,
) -> GateCheck:
    """Mesure complète : snapshot, simulation, re-hash, verdict.

    ``between`` (tests seulement) est appelé entre la mesure et la
    re-vérification du manifeste pour prouver le refus sur arbre bougé.
    """
    started = time.monotonic()
    snap = snapshot(root, excluded_dirs)
    simulation = simulate_discover(snap.report)
    if between is not None:
        between()
    try:
        after = build_manifest(root, excluded_dirs)
        tree_diffs = diff_manifests(snap.manifest, after)
    except OSError as error:
        tree_diffs = (f"arbre illisible à la re-vérification : {error}",)
    result = evaluate(
        snap.report,
        simulation,
        floor=floor,
        strict=strict,
        tree_diffs=tree_diffs,
    )
    return GateCheck(
        report=snap.report,
        simulation=simulation,
        result=result,
        tree_hash=snap.manifest.tree_hash,
        duration_seconds=time.monotonic() - started,
    )
