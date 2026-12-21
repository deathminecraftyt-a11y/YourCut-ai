"""Allowlisted, versioned bpy templates — the only scripts Blender runs.

A template is identified by id, pinned by SHA-256 and statically audited
(AST) before every launch. The AI can pick an id; it can never supply,
edit or substitute script code. Changing a template means a new version
entry with a new hash, reviewed like code.
"""
import ast
import hashlib
from dataclasses import dataclass
from pathlib import Path

TEMPLATES_DIR = Path(__file__).resolve().parent / "bpy_templates"


class TemplateError(RuntimeError):
    pass


@dataclass(frozen=True)
class Template:
    id: str
    version: int
    filename: str
    sha256: str
    description: str

    @property
    def path(self) -> Path:
        return TEMPLATES_DIR / self.filename


TEMPLATES = {
    "title-3d-alpha": Template(
        id="title-3d-alpha", version=1,
        filename="title_3d_alpha_v1.py",
        sha256="a6ce60e1503578cf3659fdfa1daec50d87a7dff47a44218c4376e16a84358bca",
        description="Titre 3D extrudé animé, fond transparent (alpha)"),
    "lower-third-alpha": Template(
        id="lower-third-alpha", version=1,
        filename="lower_third_alpha_v1.py",
        sha256="b66258ef024cdc210563182326d055e18e52dbd110133467d58f98198c14cf19",
        description="Bandeau nom/fonction qui glisse, fond transparent (alpha)"),
}


def get_template(template_id: str) -> Template:
    template = TEMPLATES.get(template_id)
    if template is None:
        raise TemplateError("unknown template_id (allowlist only)")
    return template


# -- static audit ---------------------------------------------------------
_ALLOWED_IMPORTS = {"bpy", "json", "math", "sys", "pathlib"}
_BANNED_NAMES = {"eval", "exec", "compile", "__import__", "input",
                 "globals", "locals", "vars", "getattr", "setattr",
                 "delattr", "breakpoint", "memoryview"}
# Attribute names that reach code execution, files, network or add-ons.
_BANNED_ATTRS = {"system", "popen", "execv", "execve", "spawnl", "spawnv",
                 "open_mainfile", "save_as_mainfile", "save_mainfile",
                 "handlers", "libraries", "addon_utils", "preferences",
                 "urlopen", "socket", "connect", "write_text",
                 "write_bytes", "unlink", "rmtree", "remove", "rename"}
# ...except removing scene objects, the one legitimate removal.
_ALLOWED_REMOVE = "bpy.data.objects.remove"
_ALLOWED_OPS = {"bpy.ops.render.render", "bpy.ops.mesh.primitive_cube_add"}


def _dotted(node) -> str:
    parts = []
    while isinstance(node, ast.Attribute):
        parts.append(node.attr)
        node = node.value
    if isinstance(node, ast.Name):
        parts.append(node.id)
    return ".".join(reversed(parts))


def audit_template_source(source: str) -> None:
    """Raise TemplateError if a template leaves the sandbox contract."""
    try:
        tree = ast.parse(source)
    except SyntaxError as exc:
        raise TemplateError(f"template does not parse: {exc.msg}") from exc
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                if alias.name.split(".")[0] not in _ALLOWED_IMPORTS:
                    raise TemplateError(f"import not allowed: {alias.name}")
        elif isinstance(node, ast.ImportFrom):
            if (node.module or "").split(".")[0] not in _ALLOWED_IMPORTS:
                raise TemplateError(f"import not allowed: {node.module}")
        elif isinstance(node, ast.Name) and node.id in _BANNED_NAMES:
            raise TemplateError(f"banned name in template: {node.id}")
        elif isinstance(node, ast.Attribute):
            dotted = _dotted(node)
            if dotted.startswith("bpy.ops.") and dotted not in _ALLOWED_OPS \
                    and not any(dotted.startswith(op + ".")
                                for op in _ALLOWED_OPS):
                # Only the two audited operators; no wm/object/script ops.
                if len(dotted.split(".")) >= 4:
                    raise TemplateError(f"operator not allowed: {dotted}")
            if node.attr in _BANNED_ATTRS and dotted != _ALLOWED_REMOVE:
                raise TemplateError(f"banned attribute in template: {node.attr}")
        elif isinstance(node, ast.Constant) and isinstance(node.value, str):
            if ".blend" in node.value:
                raise TemplateError("template must not reference .blend files")


def verify_template(template: Template) -> Path:
    """Hash + audit + confinement check, run before every launch."""
    path = template.path
    resolved = path.resolve()
    if not resolved.is_relative_to(TEMPLATES_DIR.resolve()):
        raise TemplateError("template escapes its directory")
    if path.is_symlink() or not resolved.is_file():
        raise TemplateError("template file missing or symlinked")
    if resolved.stat().st_size > 1024**2:
        raise TemplateError("template file oversized")
    with open(resolved, "rb") as handle:
        data = handle.read(1024**2 + 1)
    if len(data) > 1024**2:
        raise TemplateError("template file oversized")
    if hashlib.sha256(data).hexdigest() != template.sha256:
        raise TemplateError(
            "template hash mismatch: file changed without a version bump")
    audit_template_source(data.decode("utf-8"))
    return resolved
