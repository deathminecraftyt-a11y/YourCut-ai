"""Plan de normalisation des imports du catalogue — dry-run, logique pure AST.

Prototype selon ``docs/catalogue/plan-tests-ci.md`` (§2 convention cible,
§3 étapes 1-2, §4 collisions) et le garde ``yourcut/catalogue/ci_gate/``
(mêmes définitions de comptage). Ce module **planifie**, il n'applique rien :
aucune fonction d'écriture, aucun import ni exécution du code scanné,
lecture seule. Le plan produit est une liste d'actions textuelles
(chemin, lignes, avant, après) qu'un futur applicateur pourra exécuter
après relecture — ou refuser si le plan contient des refus.

Actions planifiées :

- ``create_init`` : ``__init__.py`` manquant (docstring seule à la racine,
  vide ailleurs ; plan §2.1/§2.4) ;
- ``rewrite_import`` : import bare d'un module frère vers l'absolu
  ``yourcut.catalogue.<dossier>.<module>`` (formes ``from X import …``,
  ``from X import *``, ``from X.sub import …``, ``import X [as …]``,
  y compris dans une fonction, indentation préservée) ;
- ``remove_sys_path`` : ligne ``sys.path.insert/append`` autonome au
  niveau module (plan §2.3) ;
- ``trim_unused_import`` : import devenu inutile parce qu'il ne servait
  qu'au hack supprimé (``sys``/``os``/``pathlib``/``Path``…), vérifié
  par AST ; un nom encore utilisé ailleurs est conservé ;
- ``remove_fallback`` : ``try: from X import … / except ImportError:
  from yourcut.catalogue.…X import …`` réduit à l'import absolu seul,
  seulement si les deux branches sont strictement équivalentes ;
- ``fix_docstring`` : commande de lancement bare dans la docstring du
  module remplacée par la forme qualifiée.

Refus (plan non applicable, intervention manuelle) plutôt que deviner :

- collision module/package (``X.py`` et ``X/`` dans le même dossier),
  noms frères ne différant que par la casse, dossier non-identifiant ;
- import bare d'un nom qui masque la stdlib (``json.py`` frère +
  ``import json`` : cible ambiguë) ;
- import bare sans frère mais homonyme ailleurs dans le catalogue
  (résolution possible vers le mauvais module via ``sys.path`` pollué) ;
- double liaison du même nom au niveau module (cibles différentes ou
  doublon redondant) ;
- ``import X.Y`` bare sans alias (la réécriture ne garantirait pas
  l'attribut ``X.Y``), import bare dans un ``try`` qui n'est pas le
  fallback reconnu, fallback non équivalent, hack ``sys.path`` non
  autonome ou imbriqué, erreur de parse.

Les homonymes entre dossiers différents (plan §4 : ``export_plan.py``
×3, ``test_animation.py`` ×3…) sont rapportés comme collisions
bénignes : inoffensives sous noms qualifiés (``discover -t .``),
destructrices en noms bare — c'est précisément ce que la réécriture
supprime. Elles ne bloquent pas le plan.

Le dossier ``normalisation_imports`` lui-même est exclu du scan,
comme ``ci_gate`` s'exclut du sien : l'outil ne se planifie pas
lui-même. ``ci_gate`` est en revanche scanné (déjà propre : 0 action).
"""

from __future__ import annotations

import ast
import os
import re
import sys
from dataclasses import dataclass, field
from pathlib import Path

DEFAULT_PREFIX = "yourcut.catalogue"
DEFAULT_EXCLUDED_DIRS = frozenset({"normalisation_imports", "__pycache__"})
ROOT_INIT_CONTENT = '"""Catalogue 1320 de YourCut (package régulier, plan-tests-ci §2)."""\n'


@dataclass(frozen=True)
class Action:
    """Une modification planifiée, jamais appliquée par ce module.

    ``start_line``/``end_line`` sont 1-based inclusifs dans le fichier
    d'origine (0/0 pour une création). ``before``/``after`` sont le texte
    exact des lignes concernées (``after`` vide = suppression).
    """

    kind: str
    path: str  # relatif à la racine scannée
    start_line: int
    end_line: int
    before: str
    after: str
    detail: str = ""


@dataclass(frozen=True)
class Refusal:
    """Un cas que le plan refuse de traiter automatiquement."""

    path: str
    line: int | None
    reason: str
    detail: str = ""


@dataclass(frozen=True)
class BenignCollision:
    """Nom de module présent dans plusieurs dossiers (plan §4)."""

    stem: str
    paths: tuple[str, ...]


@dataclass(frozen=True)
class Plan:
    root: str
    prefix: str
    directories: int
    python_files: int
    missing_init: tuple[str, ...]  # "." = racine
    bare_imports: int
    bare_files: int
    actions: tuple[Action, ...]
    refusals: tuple[Refusal, ...]
    benign_collisions: tuple[BenignCollision, ...]
    excluded_dirs: tuple[str, ...] = ()

    @property
    def applicable(self) -> bool:
        return not self.refusals

    def count(self, kind: str) -> int:
        return sum(1 for action in self.actions if action.kind == kind)

    @property
    def files_to_modify(self) -> int:
        return len(
            {a.path for a in self.actions if a.kind != "create_init"}
        )


@dataclass(frozen=True)
class Simulation:
    """Résultat de l'application du plan **en mémoire seulement**."""

    modified_texts: dict[str, str] = field(default_factory=dict)
    created_inits: tuple[str, ...] = ()
    residual_bare: int = 0
    residual_hacks: int = 0
    parse_errors: tuple[str, ...] = ()

    @property
    def clean(self) -> bool:
        return (
            self.residual_bare == 0
            and self.residual_hacks == 0
            and not self.parse_errors
        )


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


class _FilePlan:
    """Accumulateur d'actions/refus pour un fichier."""

    def __init__(self, relative: str, lines: list[str]) -> None:
        self.relative = relative
        self.lines = lines
        self.actions: list[Action] = []
        self.refusals: list[Refusal] = []

    def segment(self, node: ast.AST) -> str:
        return "\n".join(self.lines[node.lineno - 1 : node.end_lineno])

    def add(self, kind: str, node: ast.AST, after: str, detail: str = "") -> None:
        self.actions.append(
            Action(
                kind=kind,
                path=self.relative,
                start_line=node.lineno,
                end_line=node.end_lineno,
                before=self.segment(node),
                after=after,
                detail=detail,
            )
        )

    def refuse(self, line: int | None, reason: str, detail: str = "") -> None:
        self.refusals.append(Refusal(self.relative, line, reason, detail))


def _is_sys_path_call(node: ast.AST) -> bool:
    if not isinstance(node, ast.Call):
        return False
    func = node.func
    return (
        isinstance(func, ast.Attribute)
        and func.attr in ("insert", "append")
        and isinstance(func.value, ast.Attribute)
        and func.value.attr == "path"
        and isinstance(func.value.value, ast.Name)
        and func.value.value.id == "sys"
    )


def _is_sys_path_augassign(node: ast.AST) -> bool:
    return (
        isinstance(node, ast.AugAssign)
        and isinstance(node.target, ast.Attribute)
        and node.target.attr == "path"
        and isinstance(node.target.value, ast.Name)
        and node.target.value.id == "sys"
    )


def _bound_names(node: ast.Import | ast.ImportFrom) -> list[tuple[str, str]]:
    """(nom lié, cible) pour chaque alias d'un import de niveau module."""
    bound: list[tuple[str, str]] = []
    if isinstance(node, ast.Import):
        for alias in node.names:
            bound.append(
                (alias.asname or alias.name.split(".")[0], alias.name)
            )
    elif node.module and not any(a.name == "*" for a in node.names):
        for alias in node.names:
            bound.append(
                (alias.asname or alias.name, f"{node.module}.{alias.name}")
            )
    return bound


def _alias_text(alias: ast.alias) -> str:
    return alias.name + (f" as {alias.asname}" if alias.asname else "")


_DOCSTRING_CMD = re.compile(r"python3 -m unittest(?: [A-Za-z0-9_./'*=-]+)+")


def _fix_docstring_text(text: str, qualified_module: str) -> str | None:
    """Remplace une commande de lancement bare par la forme qualifiée."""
    changed = False

    def replace(match: re.Match[str]) -> str:
        nonlocal changed
        command = match.group(0).strip()
        bare_discover = "discover" in command and "-t" not in command.split()
        bare_module = re.fullmatch(
            r"python3 -m unittest test_\w+( -v)?", command
        )
        if bare_discover or bare_module:
            changed = True
            return f"python3 -m unittest {qualified_module} -v"
        return match.group(0)

    fixed = _DOCSTRING_CMD.sub(replace, text)
    if changed:
        fixed = fixed.replace(" (ici)", "")
    return fixed if changed else None


def build_plan(
    root: str | Path,
    prefix: str = DEFAULT_PREFIX,
    excluded_dirs: frozenset[str] = DEFAULT_EXCLUDED_DIRS,
) -> Plan:
    """Construit le plan de normalisation de ``root``, en lecture seule.

    ``prefix`` est le nom de package de la racine (``yourcut.catalogue``
    pour le vrai catalogue). Lève si la racine est invalide : un plan
    qui ne trouve pas le catalogue doit échouer, pas passer en silence.
    """
    root_path = Path(root)
    if not root_path.exists():
        raise FileNotFoundError(f"racine catalogue introuvable : {root_path}")
    if not root_path.is_dir():
        raise NotADirectoryError(f"racine catalogue pas un dossier : {root_path}")
    if not all(part.isidentifier() for part in prefix.split(".")):
        raise ValueError(f"préfixe de package invalide : {prefix!r}")

    directories, python_files = _collect(root_path, excluded_dirs)
    actions: list[Action] = []
    refusals: list[Refusal] = []

    def relative(path: Path) -> str:
        return path.relative_to(root_path).as_posix()

    # --- Frères importables par dossier + collisions structurelles ---
    siblings_by_dir: dict[Path, set[str]] = {}
    ambiguous_by_dir: dict[Path, set[str]] = {}
    for directory in directories:
        modules = {
            p.stem
            for p in python_files
            if p.parent == directory and p.stem != "__init__"
        }
        subdirs = {
            p.name for p in directories if p.parent == directory
        }
        siblings_by_dir[directory] = modules | subdirs
        ambiguous_by_dir[directory] = modules & subdirs
        # Noms frères ne différant que par la casse (FS insensible).
        seen: dict[str, str] = {}
        for name in sorted(modules | subdirs):
            lowered = name.lower()
            if lowered in seen and seen[lowered] != name:
                refusals.append(
                    Refusal(
                        relative(directory) if directory != root_path else ".",
                        None,
                        "collision de casse entre frères",
                        f"{seen[lowered]!r} vs {name!r}",
                    )
                )
            seen[lowered] = name
        for name in sorted(ambiguous_by_dir[directory]):
            refusals.append(
                Refusal(
                    relative(directory) if directory != root_path else ".",
                    None,
                    "collision module/package",
                    f"{name}.py et {name}/ coexistent : cible bare ambiguë",
                )
            )

    # --- __init__.py manquants ---
    missing_init: list[str] = []
    for directory in directories:
        rel_dir = "." if directory == root_path else relative(directory)
        parts = () if directory == root_path else directory.relative_to(root_path).parts
        if not all(part.isidentifier() for part in parts):
            refusals.append(
                Refusal(rel_dir, None, "dossier non-identifiant",
                        "ne peut pas devenir un segment de package")
            )
            continue
        init_path = directory / "__init__.py"
        if init_path.is_file():
            continue
        if init_path.exists():
            refusals.append(
                Refusal(rel_dir, None, "__init__.py existe mais n'est pas un fichier")
            )
            continue
        missing_init.append(rel_dir)
        target = "__init__.py" if rel_dir == "." else f"{rel_dir}/__init__.py"
        actions.append(
            Action(
                kind="create_init",
                path=target,
                start_line=0,
                end_line=0,
                before="",
                after=ROOT_INIT_CONTENT if rel_dir == "." else "",
                detail="docstring seule (racine)" if rel_dir == "." else "vide",
            )
        )

    # --- Homonymes bénins entre dossiers (plan §4) ---
    stems: dict[str, list[str]] = {}
    for path in python_files:
        if path.stem != "__init__":
            stems.setdefault(path.stem, []).append(relative(path))
    benign = tuple(
        BenignCollision(stem, tuple(sorted(paths)))
        for stem, paths in sorted(stems.items())
        if len({str(Path(p).parent) for p in paths}) > 1
    )
    all_stems = set(stems)

    bare_imports = 0
    bare_files: set[str] = set()

    for path in python_files:
        rel = relative(path)
        try:
            source = path.read_text(encoding="utf-8")
            tree = ast.parse(source, filename=rel)
        except SyntaxError as error:
            refusals.append(
                Refusal(rel, error.lineno, "erreur de parse", error.msg or "")
            )
            continue
        except UnicodeDecodeError as error:
            refusals.append(Refusal(rel, None, "UTF-8 invalide", str(error)))
            continue

        lines = source.split("\n")
        file_plan = _FilePlan(rel, lines)
        parent = path.parent
        rel_parts = (
            () if parent == root_path else parent.relative_to(root_path).parts
        )
        package = ".".join((prefix, *rel_parts))
        siblings = siblings_by_dir[parent] - {path.stem}
        ambiguous = ambiguous_by_dir[parent]

        top_level = {id(node): node for node in tree.body}
        consumed: set[int] = set()  # nœuds déjà traités (fallback)

        # --- Fallback try/except ImportError (niveau module) ---
        for node in tree.body:
            if not isinstance(node, ast.Try):
                continue
            handler_ok = (
                len(node.handlers) == 1
                and isinstance(node.handlers[0].type, ast.Name)
                and node.handlers[0].type.id in ("ImportError", "ModuleNotFoundError")
                and not node.orelse
                and not node.finalbody
            )
            body_bare = (
                len(node.body) == 1
                and isinstance(node.body[0], ast.ImportFrom)
                and node.body[0].level == 0
                and bool(node.body[0].module)
                and node.body[0].module.split(".")[0] in siblings
            )
            if not body_bare:
                continue
            bare_node = node.body[0]
            consumed.add(id(bare_node))
            bare_imports += 1
            bare_files.add(rel)
            expected_module = f"{package}.{bare_node.module}"
            handler_body = node.handlers[0].body if handler_ok else []
            equivalent = (
                handler_ok
                and len(handler_body) == 1
                and isinstance(handler_body[0], ast.ImportFrom)
                and handler_body[0].level == 0
                and handler_body[0].module == expected_module
                and [(a.name, a.asname) for a in handler_body[0].names]
                == [(a.name, a.asname) for a in bare_node.names]
            )
            if equivalent:
                absolute = handler_body[0]
                segment = file_plan.segment(absolute)
                dedented = "\n".join(
                    line[absolute.col_offset:] if line.strip() else line
                    for line in segment.split("\n")
                )
                file_plan.add(
                    "remove_fallback", node, dedented,
                    "branche bare supprimée, import absolu conservé",
                )
                consumed.add(id(absolute))
            else:
                file_plan.refuse(
                    node.lineno,
                    "fallback try/except non équivalent",
                    "la branche absolue ne correspond pas strictement à la branche bare",
                )

        # --- Hacks sys.path ---
        hack_nodes: list[ast.Expr] = []
        for node in ast.walk(tree):
            if _is_sys_path_augassign(node):
                file_plan.refuse(
                    node.lineno, "hack sys.path non autonome",
                    "sys.path += … : suppression manuelle",
                )
            elif _is_sys_path_call(node):
                parent_expr = None
                for candidate in tree.body:
                    if isinstance(candidate, ast.Expr) and candidate.value is node:
                        parent_expr = candidate
                        break
                if parent_expr is not None:
                    hack_nodes.append(parent_expr)
                else:
                    file_plan.refuse(
                        node.lineno, "hack sys.path non autonome ou imbriqué",
                        "seule une ligne autonome au niveau module est supprimable",
                    )
        for hack in hack_nodes:
            file_plan.add("remove_sys_path", hack, "", "plan §2.3")

        # Noms qui ne servent qu'aux hacks supprimés -> imports à élaguer.
        hack_ids = {id(hack) for hack in hack_nodes}
        used_in_hack: set[str] = set()
        for hack in hack_nodes:
            for sub in ast.walk(hack):
                if isinstance(sub, ast.Name):
                    used_in_hack.add(sub.id)
        import_node_ids = {
            id(node)
            for node in ast.walk(tree)
            if isinstance(node, (ast.Import, ast.ImportFrom))
        }
        # Usages hors hacks supprimés et hors instructions d'import.
        used_elsewhere: set[str] = set()

        def collect_used(node: ast.AST) -> None:
            if id(node) in hack_ids or id(node) in import_node_ids:
                return
            if isinstance(node, ast.Name):
                used_elsewhere.add(node.id)
            for child in ast.iter_child_nodes(node):
                collect_used(child)

        collect_used(tree)
        string_mentions = {
            name
            for node in ast.walk(tree)
            if isinstance(node, ast.Constant) and isinstance(node.value, str)
            for name in used_in_hack
            if re.search(rf"\b{re.escape(name)}\b", node.value)
        }
        trimmable = used_in_hack - used_elsewhere - string_mentions

        # --- Liaisons de niveau module (collisions de noms liés) ---
        bindings: dict[str, tuple[str, int]] = {}
        for node in tree.body:
            if isinstance(node, (ast.Import, ast.ImportFrom)) and id(node) not in consumed:
                for name, target in _bound_names(node):
                    # Cible normalisée : un bare et son absolu sont la même cible.
                    normalized = (
                        f"{package}.{target}"
                        if target.split(".")[0] in siblings
                        and not target.startswith(prefix)
                        else target
                    )
                    if name in bindings:
                        previous_target, previous_line = bindings[name]
                        reason = (
                            "doublon d'import redondant"
                            if previous_target == normalized
                            else "collision de nom lié"
                        )
                        file_plan.refuse(
                            node.lineno, reason,
                            f"{name!r} déjà lié ligne {previous_line} "
                            f"vers {previous_target!r}, ici vers {normalized!r}",
                        )
                    else:
                        bindings[name] = (normalized, node.lineno)

        # --- Imports bare, élagage, homonymes sans frère ---
        # Ancêtres Try pour refuser un bare dans un try non reconnu.
        in_try: set[int] = set()
        for node in ast.walk(tree):
            if isinstance(node, ast.Try):
                for sub in ast.walk(node):
                    if sub is not node:
                        in_try.add(id(sub))

        for node in ast.walk(tree):
            if id(node) in consumed:
                continue
            if isinstance(node, ast.ImportFrom) and node.level == 0 and node.module:
                head = node.module.split(".")[0]
                if head in siblings:
                    bare_imports += 1
                    bare_files.add(rel)
                    if head in ambiguous:
                        file_plan.refuse(
                            node.lineno, "cible bare ambiguë",
                            f"{head}.py et {head}/ coexistent",
                        )
                    elif head in sys.stdlib_module_names:
                        file_plan.refuse(
                            node.lineno, "import bare masquant la stdlib",
                            f"{head!r} est aussi un module stdlib",
                        )
                    elif id(node) in in_try:
                        file_plan.refuse(
                            node.lineno, "import bare dans un try non reconnu",
                            "seul le fallback équivalent est traité",
                        )
                    else:
                        segment = file_plan.segment(node)
                        indent = " " * node.col_offset
                        body = segment[node.col_offset:] if segment.startswith(indent) else segment.lstrip()
                        rewritten = re.sub(
                            r"^from\s+" + re.escape(node.module) + r"(?=\s)",
                            f"from {package}.{node.module}",
                            body,
                            count=1,
                        )
                        if rewritten == body:
                            file_plan.refuse(
                                node.lineno, "réécriture impossible",
                                "forme d'import non reconnue textuellement",
                            )
                        else:
                            file_plan.add(
                                "rewrite_import", node, indent + rewritten,
                                f"{node.module} -> {package}.{node.module}",
                            )
                elif (
                    head in all_stems
                    and head not in sys.stdlib_module_names
                    and not node.module.startswith(prefix)
                    and head != prefix.split(".")[0]
                ):
                    file_plan.refuse(
                        node.lineno,
                        "import bare sans frère, homonyme ailleurs",
                        f"{head!r} existe dans un autre dossier du catalogue",
                    )
                elif id(node) in top_level and trimmable:
                    # Élagage d'un from-import devenu inutile (ex. Path).
                    kept = [
                        alias for alias in node.names
                        if (alias.asname or alias.name) not in trimmable
                    ]
                    if len(kept) != len(node.names):
                        after = (
                            ""
                            if not kept
                            else "from {} import {}".format(
                                "." * node.level + (node.module or ""),
                                ", ".join(_alias_text(a) for a in kept),
                            )
                        )
                        file_plan.add(
                            "trim_unused_import", node, after,
                            "ne servait qu'au hack sys.path supprimé",
                        )
            elif isinstance(node, ast.Import):
                bare_aliases = [
                    a for a in node.names if a.name.split(".")[0] in siblings
                ]
                homonym_aliases = [
                    a for a in node.names
                    if a.name.split(".")[0] not in siblings
                    and a.name.split(".")[0] in all_stems
                    and a.name.split(".")[0] not in sys.stdlib_module_names
                    and a.name.split(".")[0] != prefix.split(".")[0]
                ]
                for alias in homonym_aliases:
                    file_plan.refuse(
                        node.lineno,
                        "import bare sans frère, homonyme ailleurs",
                        f"{alias.name.split('.')[0]!r} existe dans un autre dossier",
                    )
                trim_aliases = []
                if id(node) in top_level and trimmable:
                    trim_aliases = [
                        a for a in node.names
                        if a not in bare_aliases
                        and (a.asname or a.name.split(".")[0]) in trimmable
                    ]
                if not bare_aliases and not trim_aliases:
                    continue
                if bare_aliases:
                    bare_imports += len(bare_aliases)
                    bare_files.add(rel)
                problems = []
                for alias in bare_aliases:
                    head = alias.name.split(".")[0]
                    if head in ambiguous:
                        problems.append(f"cible bare ambiguë : {head}")
                    elif head in sys.stdlib_module_names:
                        problems.append(f"import bare masquant la stdlib : {head}")
                    elif "." in alias.name and not alias.asname:
                        problems.append(
                            f"import {alias.name} sans alias : "
                            "l'attribut sous-module n'est pas garanti"
                        )
                if problems:
                    for problem in problems:
                        file_plan.refuse(node.lineno, problem)
                    continue
                if bare_aliases and id(node) in in_try:
                    file_plan.refuse(
                        node.lineno, "import bare dans un try non reconnu",
                        "seul le fallback équivalent est traité",
                    )
                    continue
                indent = " " * node.col_offset
                replacement: list[str] = []
                kept = [
                    a for a in node.names
                    if a not in bare_aliases and a not in trim_aliases
                ]
                if kept:
                    replacement.append(
                        indent + "import " + ", ".join(_alias_text(a) for a in kept)
                    )
                for alias in bare_aliases:
                    if "." in alias.name:
                        parent_module, _, leaf = alias.name.rpartition(".")
                        replacement.append(
                            f"{indent}from {package}.{parent_module} "
                            f"import {leaf} as {alias.asname}"
                        )
                    else:
                        suffix = f" as {alias.asname}" if alias.asname else ""
                        replacement.append(
                            f"{indent}from {package} import {alias.name}{suffix}"
                        )
                kind = "rewrite_import" if bare_aliases else "trim_unused_import"
                detail = (
                    "; ".join(
                        f"{a.name} -> {package}.{a.name}" for a in bare_aliases
                    )
                    if bare_aliases
                    else "ne servait qu'au hack sys.path supprimé"
                )
                file_plan.add(kind, node, "\n".join(replacement), detail)

        # --- Docstring de lancement bare ---
        if (
            tree.body
            and isinstance(tree.body[0], ast.Expr)
            and isinstance(tree.body[0].value, ast.Constant)
            and isinstance(tree.body[0].value.value, str)
        ):
            doc_node = tree.body[0]
            segment = file_plan.segment(doc_node)
            qualified = f"{package}.{path.stem}"
            fixed = _fix_docstring_text(segment, qualified)
            if fixed is not None:
                file_plan.add(
                    "fix_docstring", doc_node, fixed,
                    f"lancement qualifié : {qualified}",
                )

        # --- Chevauchements d'actions (défense) ---
        ordered = sorted(file_plan.actions, key=lambda a: a.start_line)
        for previous, current in zip(ordered, ordered[1:]):
            if current.start_line <= previous.end_line:
                file_plan.refuse(
                    current.start_line, "actions planifiées chevauchantes",
                    f"{previous.kind} lignes {previous.start_line}-{previous.end_line} "
                    f"vs {current.kind} lignes {current.start_line}-{current.end_line}",
                )

        actions.extend(file_plan.actions)
        refusals.extend(file_plan.refusals)

    actions.sort(key=lambda a: (a.path, a.start_line, a.kind))
    refusals.sort(key=lambda r: (r.path, r.line or 0, r.reason))
    return Plan(
        root=str(root_path),
        prefix=prefix,
        directories=len(directories),
        python_files=len(python_files),
        missing_init=tuple(missing_init),
        bare_imports=bare_imports,
        bare_files=len(bare_files),
        actions=tuple(actions),
        refusals=tuple(refusals),
        benign_collisions=benign,
        excluded_dirs=tuple(sorted(excluded_dirs)),
    )


def simulate(plan: Plan) -> Simulation:
    """Applique le plan en mémoire et re-compte bare/hacks résiduels.

    Ne touche aucun fichier. Les textes modifiés sont retournés pour
    permettre un test d'idempotence (re-planifier l'arbre simulé doit
    donner un plan vide).
    """
    root_path = Path(plan.root)
    by_path: dict[str, list[Action]] = {}
    created: list[str] = []
    for action in plan.actions:
        if action.kind == "create_init":
            created.append(action.path)
        else:
            by_path.setdefault(action.path, []).append(action)

    # Frères par dossier, même définition que build_plan.
    excluded = frozenset(plan.excluded_dirs) or DEFAULT_EXCLUDED_DIRS
    directories, python_files = _collect(root_path, excluded)
    siblings_by_dir = {
        directory: (
            {p.stem for p in python_files if p.parent == directory and p.stem != "__init__"}
            | {p.name for p in directories if p.parent == directory}
        )
        for directory in directories
    }

    modified: dict[str, str] = {}
    residual_bare = 0
    residual_hacks = 0
    parse_errors: list[str] = []

    for rel, file_actions in sorted(by_path.items()):
        source = (root_path / rel).read_text(encoding="utf-8")
        lines = source.split("\n")
        for action in sorted(file_actions, key=lambda a: a.start_line, reverse=True):
            replacement = action.after.split("\n") if action.after else []
            lines[action.start_line - 1 : action.end_line] = replacement
        text = "\n".join(lines)
        modified[rel] = text
        try:
            tree = ast.parse(text, filename=rel)
        except SyntaxError as error:
            parse_errors.append(f"{rel}:{error.lineno} {error.msg}")
            continue
        directory = (root_path / rel).parent
        siblings = siblings_by_dir.get(directory, set()) - {Path(rel).stem}
        for node in ast.walk(tree):
            if isinstance(node, ast.ImportFrom) and node.level == 0 and node.module:
                if node.module.split(".")[0] in siblings:
                    residual_bare += 1
            elif isinstance(node, ast.Import):
                residual_bare += sum(
                    1 for a in node.names if a.name.split(".")[0] in siblings
                )
            elif _is_sys_path_call(node) or _is_sys_path_augassign(node):
                residual_hacks += 1

    return Simulation(
        modified_texts=modified,
        created_inits=tuple(sorted(created)),
        residual_bare=residual_bare,
        residual_hacks=residual_hacks,
        parse_errors=tuple(parse_errors),
    )
