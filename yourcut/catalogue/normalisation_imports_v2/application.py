"""Application sûre du plan de normalisation — prototype v2, dry-run strict.

La v1 (``normalisation_imports/plan.py``) produit un plan AST et une
simulation en mémoire. La v2 ajoute ce qui manquait avant de pouvoir
appliquer un jour sans risque (plan-tests-ci §3, étapes 1-3) :

1. **Manifeste hash** : empreinte SHA-256 de chaque fichier ``.py`` et de
   la liste des dossiers de la racine scannée (hors dossiers outils
   exclus et ``__pycache__``). C'est exactement le périmètre dont le plan
   dépend ; les fichiers non-Python (``spec.json``…) n'affectent ni les
   imports ni la découverte, ils sont hors manifeste pour éviter les
   refus à faux positifs quand une zone parallèle y écrit.
2. **Refus si l'arbre a changé** : ``prepare()`` prend le manifeste
   *avant* de planifier, puis le re-vérifie ; ``application_refusals()``
   re-hache l'arbre au moment de l'appel. Tout écart (fichier modifié,
   ajouté, supprimé, dossier ajouté/supprimé) rend l'application
   refusée : il faut re-planifier, jamais appliquer un plan périmé.
   Un futur applicateur devra en plus re-vérifier le hash attendu de
   chaque fichier juste avant son écriture (fenêtre TOCTOU) et basculer
   en rollback au premier écart — les hash attendus sont dans le
   manifeste et dans les entrées de rollback.
3. **Rollback planifié et simulé** : pour chaque fichier modifié, une
   entrée ``restore_file`` (hash attendu après application, hash et
   texte d'origine) ; pour chaque ``__init__.py`` créé, une entrée
   ``delete_created`` (hash du contenu créé : on ne supprime que si le
   fichier est toujours celui qu'on a créé). ``simulate_rollback()``
   applique l'inverse à l'état simulé en mémoire et prouve le retour
   exact aux hash du manifeste.
4. **Importabilité simulée sans toucher le catalogue** :
   ``simulate_importability()`` lance un sous-processus Python isolé où
   un finder mémoire sert l'arbre *virtuel* (instantané des textes du
   manifeste, capturé dans la même passe que les hash, + modifications
   simulées + ``__init__.py`` créés ; le disque n'est pas relu)
   sous les noms qualifiés ``yourcut.catalogue.…``. Un dossier sans
   ``__init__.py`` dans l'arbre virtuel est non importable (package
   régulier, pas de namespace PEP 420 qui masquerait le problème), un
   import bare d'un module du catalogue est bloqué, et aucun chemin du
   vrai catalogue n'est dans ``sys.path``. Chaque module ``test_*.py``
   est importé et ses cas comptés (loader seul, aucun test exécuté) :
   c'est la preuve de l'étape 3 du plan, obtenue avant application.
   Avec ``prepared=None``, l'arbre virtuel est l'arbre réel non
   normalisé : la même preuve doit alors échouer (contrôle négatif).

Rien ici n'écrit dans le catalogue : aucune fonction d'application,
lecture seule + sous-processus à finder mémoire.
``PYTHONDONTWRITEBYTECODE=1`` est forcé dans le sous-processus.
"""

from __future__ import annotations

import hashlib
import json
import os
import subprocess
import sys
from dataclasses import dataclass, field
from pathlib import Path

from ..normalisation_imports.plan import (
    DEFAULT_PREFIX,
    Plan,
    Simulation,
    build_plan,
    simulate,
)

# v1 s'exclut elle-même ; la v2 exclut les deux outils, sinon elle se
# planifierait elle-même et compterait ses propres tests.
EXCLUDED_DIRS = frozenset(
    {"normalisation_imports", "normalisation_imports_v2", "__pycache__"}
)


def _sha256_text(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


# ---------------------------------------------------------------- manifeste


@dataclass(frozen=True)
class ManifestEntry:
    path: str  # relatif à la racine, séparateurs "/"
    sha256: str
    size: int


@dataclass(frozen=True)
class Manifest:
    root: str
    directories: tuple[str, ...]  # "." = racine
    entries: tuple[ManifestEntry, ...]
    tree_hash: str

    def entry(self, path: str) -> ManifestEntry | None:
        for item in self.entries:
            if item.path == path:
                return item
        return None


def _scan(root: Path, excluded: frozenset[str]) -> tuple[list[str], list[Path]]:
    directories: list[str] = ["."]
    python_files: list[Path] = []
    for current, dirnames, filenames in os.walk(root):
        dirnames[:] = sorted(
            name
            for name in dirnames
            if name not in excluded and not name.startswith(".")
        )
        current_path = Path(current)
        for name in dirnames:
            directories.append(
                (current_path / name).relative_to(root).as_posix()
            )
        for name in sorted(filenames):
            if name.endswith(".py"):
                python_files.append(current_path / name)
    return sorted(directories), sorted(python_files)


def _manifest_and_texts(
    root: str | Path, excluded_dirs: frozenset[str]
) -> tuple[Manifest, dict[str, str]]:
    root_path = Path(root)
    if not root_path.is_dir():
        raise FileNotFoundError(f"racine catalogue introuvable : {root}")
    directories, python_files = _scan(root_path, excluded_dirs)
    entries = []
    texts: dict[str, str] = {}
    for path in python_files:
        data = path.read_bytes()
        relative = path.relative_to(root_path).as_posix()
        entries.append(
            ManifestEntry(
                path=relative,
                sha256=hashlib.sha256(data).hexdigest(),
                size=len(data),
            )
        )
        texts[relative] = data.decode("utf-8")
    digest = hashlib.sha256()
    for directory in directories:
        digest.update(f"dir\0{directory}\n".encode("utf-8"))
    for entry in entries:
        digest.update(
            f"file\0{entry.path}\0{entry.sha256}\0{entry.size}\n".encode("utf-8")
        )
    manifest = Manifest(
        root=str(root),
        directories=tuple(directories),
        entries=tuple(entries),
        tree_hash=digest.hexdigest(),
    )
    return manifest, texts


def build_manifest(
    root: str | Path, excluded_dirs: frozenset[str] = EXCLUDED_DIRS
) -> Manifest:
    """Empreinte de l'arbre dont le plan dépend (lecture seule)."""
    return _manifest_and_texts(root, excluded_dirs)[0]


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


# ------------------------------------------------------------------ rollback


@dataclass(frozen=True)
class RollbackEntry:
    """Inverse d'une écriture planifiée, avec garde par hash.

    ``expected_sha256`` : état exigé au moment du rollback (après
    application) — si le fichier a encore bougé, on ne l'écrase pas.
    ``restored_sha256`` : hash d'origine (``""`` = fichier absent).
    ``original_text`` reste en mémoire pour la simulation ; il n'est
    jamais sérialisé dans le rapport JSON.
    """

    kind: str  # "restore_file" | "delete_created"
    path: str
    expected_sha256: str
    restored_sha256: str
    original_text: str = field(default="", repr=False)


@dataclass(frozen=True)
class RollbackSimulation:
    restored_files: int
    deleted_inits: int
    mismatches: tuple[str, ...] = ()

    @property
    def clean(self) -> bool:
        return not self.mismatches


# --------------------------------------------------------------- préparation


@dataclass(frozen=True)
class PreparedApplication:
    manifest: Manifest
    plan: Plan
    simulation: Simulation
    rollback: tuple[RollbackEntry, ...]
    # Textes exacts du manifeste, capturés dans la même passe que les
    # hash : la preuve d'importabilité porte sur cet instantané, même
    # si le disque bouge ensuite (le gate refuse alors l'application).
    snapshot_texts: dict[str, str] = field(default_factory=dict, repr=False)
    # Écarts constatés entre le manifeste initial et la fin de prepare().
    tree_diffs_during_prepare: tuple[str, ...] = ()
    prepare_errors: tuple[str, ...] = ()

    @property
    def created_inits(self) -> dict[str, str]:
        return {
            action.path: action.after
            for action in self.plan.actions
            if action.kind == "create_init"
        }


def prepare(
    root: str | Path,
    prefix: str = DEFAULT_PREFIX,
    excluded_dirs: frozenset[str] = EXCLUDED_DIRS,
) -> PreparedApplication:
    """Manifeste → plan v1 → simulation → rollback. Aucune écriture."""
    root_path = Path(root)
    manifest, snapshot_texts = _manifest_and_texts(root_path, excluded_dirs)
    errors: list[str] = []
    plan = build_plan(root_path, prefix=prefix, excluded_dirs=excluded_dirs)
    try:
        simulation = simulate(plan)
    except OSError as error:  # arbre bougé sous la simulation
        simulation = Simulation(parse_errors=(f"simulation impossible : {error}",))
        errors.append(f"simulation impossible : {error}")

    rollback: list[RollbackEntry] = []
    for relative, text in sorted(simulation.modified_texts.items()):
        original = manifest.entry(relative)
        if original is None:
            errors.append(f"fichier modifié hors manifeste : {relative}")
            continue
        rollback.append(
            RollbackEntry(
                kind="restore_file",
                path=relative,
                expected_sha256=_sha256_text(text),
                restored_sha256=original.sha256,
                original_text=snapshot_texts[relative],
            )
        )
    for action in plan.actions:
        if action.kind != "create_init":
            continue
        if manifest.entry(action.path) is not None:
            errors.append(f"create_init sur fichier existant : {action.path}")
            continue
        rollback.append(
            RollbackEntry(
                kind="delete_created",
                path=action.path,
                expected_sha256=_sha256_text(action.after),
                restored_sha256="",
            )
        )

    diffs = diff_manifests(manifest, build_manifest(root_path, excluded_dirs))
    return PreparedApplication(
        manifest=manifest,
        plan=plan,
        simulation=simulation,
        rollback=tuple(rollback),
        snapshot_texts=snapshot_texts,
        tree_diffs_during_prepare=diffs,
        prepare_errors=tuple(errors),
    )


def simulate_rollback(prepared: PreparedApplication) -> RollbackSimulation:
    """Applique l'inverse à l'état simulé ; prouve le retour au manifeste."""
    state: dict[str, str] = dict(prepared.simulation.modified_texts)
    state.update(prepared.created_inits)
    mismatches: list[str] = []
    restored = deleted = 0
    for entry in prepared.rollback:
        current = state.get(entry.path)
        if current is None:
            mismatches.append(f"rollback : {entry.path} absent de l'état simulé")
            continue
        if _sha256_text(current) != entry.expected_sha256:
            mismatches.append(
                f"rollback : {entry.path} hash inattendu, suppression/restauration refusée"
            )
            continue
        if entry.kind == "restore_file":
            if _sha256_text(entry.original_text) != entry.restored_sha256:
                mismatches.append(f"rollback : texte d'origine incohérent {entry.path}")
                continue
            state[entry.path] = entry.original_text
            restored += 1
        else:
            del state[entry.path]
            deleted += 1
    for path, text in state.items():
        original = prepared.manifest.entry(path)
        if original is None or _sha256_text(text) != original.sha256:
            mismatches.append(f"rollback : état final différent du manifeste {path}")
    return RollbackSimulation(
        restored_files=restored, deleted_inits=deleted, mismatches=tuple(mismatches)
    )


def application_refusals(
    prepared: PreparedApplication,
    excluded_dirs: frozenset[str] = EXCLUDED_DIRS,
) -> tuple[str, ...]:
    """Gate d'application : re-hache l'arbre maintenant, refuse au moindre écart."""
    refusals: list[str] = list(prepared.prepare_errors)
    refusals += [
        f"plan v1 : {refusal.path} {refusal.reason} {refusal.detail}".rstrip()
        for refusal in prepared.plan.refusals
    ]
    if not prepared.simulation.clean:
        refusals.append(
            "simulation mémoire non propre : "
            f"bare={prepared.simulation.residual_bare} "
            f"hacks={prepared.simulation.residual_hacks} "
            f"parse={list(prepared.simulation.parse_errors)}"
        )
    seen_diffs = set(prepared.tree_diffs_during_prepare)
    refusals += [
        f"arbre changé pendant la préparation : {diff}"
        for diff in prepared.tree_diffs_during_prepare
    ]
    try:
        current = build_manifest(prepared.manifest.root, excluded_dirs)
    except OSError as error:
        refusals.append(f"arbre illisible au contrôle : {error}")
    else:
        refusals += [
            f"arbre changé depuis le manifeste : {diff}"
            for diff in diff_manifests(prepared.manifest, current)
            if diff not in seen_diffs
        ]
    return tuple(refusals)


# ------------------------------------------------------- importabilité simulée

_CHILD_CODE = r"""
import importlib.abc
import importlib.machinery
import json
import os
import sys
import unittest

payload = json.load(sys.stdin)
root = payload["root"]
prefix = payload["prefix"]

# Aucun chemin réel du catalogue (ni le cwd) ne doit résoudre un import.
sys.path = [p for p in sys.path if p not in ("", os.getcwd())]

# Arbre virtuel = instantané exact envoyé par le parent (textes du
# manifeste + simulation v1) : le disque n'est pas relu, donc un arbre
# qui bouge pendant la preuve ne la rend pas incohérente (le gate
# manifeste refuse alors l'application, pas la preuve).
virtual = payload["virtual_texts"]

# Carte nom qualifié -> (chemin virtuel, est_package). Un dossier sans
# __init__.py dans l'arbre virtuel n'apparaît pas : non importable,
# comme sous discover -t . (pas de namespace PEP 420).
modules = {}
parts_prefix = prefix.split(".")
for i in range(1, len(parts_prefix)):
    modules[".".join(parts_prefix[:i])] = (None, True)
for rel in sorted(virtual):
    parts = rel[:-3].split("/")
    if parts[-1] == "__init__":
        name = ".".join(parts_prefix + parts[:-1])
        modules[name] = (rel, True)
    else:
        name = ".".join(parts_prefix + parts)
        modules[name] = (rel, False)

catalogue_stems = {
    rel.rsplit("/", 1)[-1][:-3]
    for rel in virtual
    if not rel.endswith("__init__.py")
} - set(sys.stdlib_module_names)


class VirtualLoader(importlib.abc.Loader):
    def __init__(self, rel):
        self.rel = rel

    def create_module(self, spec):
        return None

    def exec_module(self, module):
        text = "" if self.rel is None else virtual[self.rel]
        # __file__ = chemin réel qu'aura le fichier après application :
        # les modules qui le lisent à l'import (agent_095, p1_interface)
        # se comportent comme en vrai, en lecture seule.
        if self.rel is None:
            module.__file__ = os.path.join(
                os.path.dirname(root), module.__name__.replace(".", "/"),
                "__init__.py",
            )
        else:
            module.__file__ = os.path.join(root, *self.rel.split("/"))
        exec(compile(text, module.__file__, "exec"), module.__dict__)


class VirtualFinder(importlib.abc.MetaPathFinder):
    def find_spec(self, fullname, path=None, target=None):
        if fullname in modules:
            rel, is_package = modules[fullname]
            spec = importlib.machinery.ModuleSpec(
                fullname, VirtualLoader(rel), is_package=is_package
            )
            if is_package:
                spec.submodule_search_locations = []
            return spec
        if fullname == prefix or fullname.startswith(prefix + "."):
            raise ModuleNotFoundError(
                f"{fullname} absent de l'arbre virtuel "
                "(dossier sans __init__.py ou module inexistant)"
            )
        if "." not in fullname and fullname in catalogue_stems:
            raise ModuleNotFoundError(
                f"import bare bloqué dans la simulation : {fullname}"
            )
        return None


sys.meta_path.insert(0, VirtualFinder())

# Découvrabilité : chaque test_*.py exige un __init__.py virtuel dans
# chaque dossier de la racine à son dossier (discover -s … -t .).
blocked = []
test_modules = []
for rel in sorted(virtual):
    name = rel.rsplit("/", 1)[-1]
    if not (name.startswith("test_") and name.endswith(".py")):
        continue
    dirs = rel.split("/")[:-1]
    chain = ["__init__.py"] + [
        "/".join(dirs[: i + 1]) + "/__init__.py" for i in range(len(dirs))
    ]
    if any(init not in virtual for init in chain):
        blocked.append(rel)
    test_modules.append(".".join(parts_prefix + rel[:-3].split("/")))

failures = []
imported = 0
cases = 0
loader = unittest.TestLoader()
for name in test_modules:
    try:
        module = __import__(name, fromlist=["__name__"])
        cases += loader.loadTestsFromModule(module).countTestCases()
        imported += 1
    except BaseException as error:  # rapporté, jamais masqué
        failures.append([name, f"{type(error).__name__}: {error}"])

print(json.dumps({
    "test_modules": len(test_modules),
    "imported_ok": imported,
    "test_cases": cases,
    "blocked_missing_init": blocked,
    "failures": failures,
}))
"""


@dataclass(frozen=True)
class Importability:
    """Preuve loader sur arbre virtuel ; aucun test exécuté."""

    normalized: bool  # True = plan appliqué virtuellement, False = arbre brut
    test_modules: int
    imported_ok: int
    test_cases: int
    blocked_missing_init: tuple[str, ...] = ()
    failures: tuple[tuple[str, str], ...] = ()

    @property
    def clean(self) -> bool:
        return (
            self.imported_ok == self.test_modules
            and not self.failures
            and not self.blocked_missing_init
        )


def simulate_importability(
    root: str | Path,
    prefix: str = DEFAULT_PREFIX,
    prepared: PreparedApplication | None = None,
    excluded_dirs: frozenset[str] = EXCLUDED_DIRS,
    timeout: int = 600,
) -> Importability:
    """Importe les tests de l'arbre virtuel en sous-processus isolé.

    ``prepared`` fourni : arbre normalisé virtuellement. ``None`` :
    arbre réel brut (contrôle négatif, doit échouer avant normalisation).
    Le catalogue n'est jamais modifié (lecture seule, bytecode coupé).
    """
    root_path = Path(root).resolve()
    if prepared is not None:
        # Instantané capturé par prepare() dans la même passe que les
        # hash du manifeste : la preuve porte sur l'arbre du plan,
        # même si le disque a bougé depuis (gate séparé).
        if prepared.prepare_errors:
            raise RuntimeError(
                "préparation incohérente, preuve refusée : "
                + "; ".join(prepared.prepare_errors)
            )
        virtual_texts = dict(prepared.snapshot_texts)
        virtual_texts.update(prepared.simulation.modified_texts)
        virtual_texts.update(prepared.created_inits)
    else:
        _, python_files = _scan(root_path, excluded_dirs)
        virtual_texts = {
            path.relative_to(root_path).as_posix(): path.read_text(encoding="utf-8")
            for path in python_files
        }
    payload = {
        "root": str(root_path),
        "prefix": prefix,
        "virtual_texts": virtual_texts,
    }
    env = dict(os.environ, PYTHONDONTWRITEBYTECODE="1")
    completed = subprocess.run(
        [sys.executable, "-c", _CHILD_CODE],
        input=json.dumps(payload),
        capture_output=True,
        text=True,
        timeout=timeout,
        env=env,
        cwd="/tmp",
    )
    if completed.returncode != 0:
        raise RuntimeError(
            "sous-processus d'importabilité en échec "
            f"(code {completed.returncode}) : {completed.stderr.strip()[-2000:]}"
        )
    result = json.loads(completed.stdout.strip().splitlines()[-1])
    return Importability(
        normalized=prepared is not None,
        test_modules=result["test_modules"],
        imported_ok=result["imported_ok"],
        test_cases=result["test_cases"],
        blocked_missing_init=tuple(result["blocked_missing_init"]),
        failures=tuple(tuple(item) for item in result["failures"]),
    )
