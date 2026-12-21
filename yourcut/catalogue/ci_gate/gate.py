"""Garde CI du catalogue — logique pure AST, lecture seule.

Prototype selon ``docs/catalogue/plan-tests-ci.md`` (§2 convention cible,
§5 garde anti-saut-silencieux). Il compte, sans jamais importer ni exécuter
le code scanné et sans rien écrire :

- les dossiers sous la racine (racine incluse) et ceux sans ``__init__.py`` ;
- les fichiers ``test_*.py`` et leurs fonctions ``def test_*`` (AST) ;
- les imports « bare » : un module frère (même dossier) importé sans préfixe
  de package, ex. ``from workspace_prefs import …`` au lieu de
  ``from yourcut.catalogue.agent_NNN.workspace_prefs import …`` ;
- les hacks ``sys.path.insert/append`` (interdits par le plan §2.3) ;
- les fichiers Python illisibles par ``ast.parse`` (échec, jamais ignorés).

Le plancher par défaut est 1300 fonctions de test (plan §5 : 1300 < 1375
mesurés à la rédaction, pour que la perte silencieuse d'un dossier casse la
CI sans que chaque ajout de test la casse).

Le dossier ``ci_gate`` lui-même est exclu du scan : l'outil ne doit pas
gonfler le plancher qu'il surveille avec ses propres tests.
"""

from __future__ import annotations

import ast
import os
from dataclasses import dataclass
from pathlib import Path

DEFAULT_FLOOR = 1300
DEFAULT_EXCLUDED_DIRS = frozenset({"ci_gate", "__pycache__"})


@dataclass(frozen=True)
class BareImport:
    """Un import bare : chemin relatif à la racine, ligne, module visé."""

    path: str
    line: int
    module: str
    kind: str  # "from" ou "import"


@dataclass(frozen=True)
class ParseError:
    """Un fichier Python que ``ast.parse`` (ou le décodage UTF-8) rejette."""

    path: str
    line: int | None
    message: str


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

    @property
    def bare_import_count(self) -> int:
        return len(self.bare_imports)

    @property
    def bare_import_files(self) -> int:
        return len({item.path for item in self.bare_imports})


@dataclass(frozen=True)
class GateResult:
    passed: bool
    floor: int
    strict: bool
    failures: tuple[str, ...]


def _is_excluded(name: str, excluded: frozenset[str]) -> bool:
    return name in excluded or name.startswith(".")


def _collect(root: Path, excluded: frozenset[str]) -> tuple[list[Path], list[Path]]:
    """Dossiers (racine incluse) et fichiers .py, triés, exclusions élaguées."""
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


def _sibling_modules(
    directory: Path,
    python_files: list[Path],
    directories: list[Path],
    excluded: frozenset[str],
) -> set[str]:
    """Noms importables en bare depuis ``directory`` : modules et sous-dossiers frères."""
    names = {
        path.stem
        for path in python_files
        if path.parent == directory and path.stem != "__init__"
    }
    names |= {
        path.name
        for path in directories
        if path.parent == directory and not _is_excluded(path.name, excluded)
    }
    return names


def _is_sys_path_hack(node: ast.Call) -> bool:
    func = node.func
    if not (isinstance(func, ast.Attribute) and func.attr in ("insert", "append")):
        return False
    value = func.value
    return (
        isinstance(value, ast.Attribute)
        and value.attr == "path"
        and isinstance(value.value, ast.Name)
        and value.value.id == "sys"
    )


def scan(
    root: str | Path,
    excluded_dirs: frozenset[str] = DEFAULT_EXCLUDED_DIRS,
) -> GateReport:
    """Scanne ``root`` en lecture seule (AST uniquement, aucun import du code scanné).

    Lève ``FileNotFoundError``/``NotADirectoryError`` si la racine est invalide :
    un garde qui ne trouve pas le catalogue doit échouer, pas passer en silence.
    """
    root_path = Path(root)
    if not root_path.exists():
        raise FileNotFoundError(f"racine catalogue introuvable : {root_path}")
    if not root_path.is_dir():
        raise NotADirectoryError(f"racine catalogue pas un dossier : {root_path}")

    directories, python_files = _collect(root_path, excluded_dirs)
    missing_init = tuple(
        "." if directory == root_path else directory.relative_to(root_path).as_posix()
        for directory in directories
        if not (directory / "__init__.py").is_file()
    )

    siblings_by_dir = {
        directory: _sibling_modules(directory, python_files, directories, excluded_dirs)
        for directory in directories
    }

    test_files = 0
    test_functions = 0
    bare_imports: list[BareImport] = []
    sys_path_hacks: list[str] = []
    parse_errors: list[ParseError] = []

    for path in python_files:
        relative = path.relative_to(root_path).as_posix()
        is_test_file = path.name.startswith("test_")
        if is_test_file:
            test_files += 1
        try:
            tree = ast.parse(path.read_text(encoding="utf-8"), filename=relative)
        except SyntaxError as error:
            parse_errors.append(
                ParseError(relative, error.lineno, error.msg or "syntaxe invalide")
            )
            continue
        except UnicodeDecodeError as error:
            parse_errors.append(ParseError(relative, None, f"UTF-8 invalide : {error}"))
            continue

        siblings = siblings_by_dir[path.parent] - {path.stem}
        for node in ast.walk(tree):
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                if is_test_file and node.name.startswith("test_"):
                    test_functions += 1
            elif isinstance(node, ast.ImportFrom):
                if node.level == 0 and node.module:
                    if node.module.split(".")[0] in siblings:
                        bare_imports.append(
                            BareImport(relative, node.lineno, node.module, "from")
                        )
            elif isinstance(node, ast.Import):
                for alias in node.names:
                    if alias.name.split(".")[0] in siblings:
                        bare_imports.append(
                            BareImport(relative, node.lineno, alias.name, "import")
                        )
            elif isinstance(node, ast.Call) and _is_sys_path_hack(node):
                sys_path_hacks.append(f"{relative}:{node.lineno}")

    bare_imports.sort(key=lambda item: (item.path, item.line, item.module))
    return GateReport(
        root=str(root_path),
        directories=len(directories),
        missing_init=missing_init,
        python_files=len(python_files),
        test_files=test_files,
        test_functions=test_functions,
        bare_imports=tuple(bare_imports),
        sys_path_hacks=tuple(sorted(sys_path_hacks)),
        parse_errors=tuple(parse_errors),
    )


def evaluate(
    report: GateReport,
    floor: int = DEFAULT_FLOOR,
    strict: bool = True,
) -> GateResult:
    """Verdict du garde.

    Toujours : plancher de fonctions de test et zéro erreur de parse.
    En mode strict (défaut, convention cible du plan §2) s'ajoutent :
    zéro ``__init__.py`` manquant, zéro import bare, zéro hack ``sys.path``.
    ``strict=False`` = garde plancher seul du plan §5, à brancher en CI une
    fois la normalisation faite.
    """
    failures: list[str] = []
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
    )
