"""Wave6 ID 1004 — scripts Python réellement exécutés, confinés.

Le script fourni via MCP (``automation_workflow_validate``
kind="python", approbation renforcée) est exécuté dans une bulle
bubblewrap (``bwrap``) : seul un répertoire de travail temporaire
est visible en écriture (``/work`` : script.py + input.json en
entrée, output.json en sortie), le système est en lecture seule
(/usr, /lib), aucun réseau (namespace réseau séparé, aucune
interface), aucun accès au bundle ni au reste du disque, HOME et
TMPDIR confinés, environnement vide, limites ulimit (CPU, mémoire
virtuelle, taille de fichier) et délai dur.

Si ``bwrap`` est absent ou si la bulle ne démarre pas, refus typé
``sandbox_unavailable`` : jamais d'exécution non confinée de
repli. Le contexte projet est passé en JSON borné (input.json,
refus typé au-delà de la borne, jamais de troncature) ; le
résultat est stdout/stderr drainés en mémoire bornée +
output.json relu seulement si c'est un fichier régulier confiné
au répertoire de travail (symlink refusé, jamais suivi).
"""
from __future__ import annotations

import ast
import codecs
import hashlib
import json
import os
import shutil
import stat
import subprocess
import tempfile
import threading
import time
from pathlib import Path

MAX_SCRIPT_CHARS = 16000
MAX_STDOUT = 65536
MAX_OUTPUT_BYTES = 262144
MAX_INPUT_BYTES = MAX_OUTPUT_BYTES


class PythonSandboxError(Exception):
    def __init__(self, code: str, message_fr: str):
        super().__init__(message_fr)
        self.code = code
        self.message_fr = message_fr


def validate_python_script(script_text: str) -> dict:
    """Syntaxe relue par ast (aucune exécution) + bornes."""
    if not isinstance(script_text, str) or not script_text.strip():
        raise PythonSandboxError(
            "invalid_argument",
            "kind=python : script_text Python non vide requis.")
    if len(script_text) > MAX_SCRIPT_CHARS:
        raise PythonSandboxError(
            "invalid_argument",
            f"script_text : {MAX_SCRIPT_CHARS} caractères maximum.")
    try:
        tree = ast.parse(script_text)
    except SyntaxError as exc:
        raise PythonSandboxError(
            "invalid_argument",
            f"Script Python illisible ligne {exc.lineno} : "
            f"{exc.msg}. Rien n'est exécuté.") from None
    return {"lines": script_text.count("\n") + 1,
            "statements": len(tree.body),
            "sha256": hashlib.sha256(
                script_text.encode("utf-8")).hexdigest()}


def _bwrap_command(work: Path, timeout_s: int) -> list[str]:
    bwrap = shutil.which("bwrap")
    if bwrap is None:
        raise PythonSandboxError(
            "sandbox_unavailable",
            "bubblewrap (bwrap) absent : script Python refusé, "
            "aucune exécution non confinée de repli.")
    cmd = [bwrap, "--die-with-parent", "--new-session",
           "--unshare-user", "--unshare-net", "--unshare-pid",
           "--unshare-ipc", "--unshare-uts", "--clearenv",
           "--setenv", "PATH", "/usr/bin:/bin",
           "--setenv", "HOME", "/work",
           "--setenv", "TMPDIR", "/tmp",
           "--setenv", "PYTHONDONTWRITEBYTECODE", "1",
           "--setenv", "PYTHONNOUSERSITE", "1",
           "--ro-bind", "/usr", "/usr"]
    for link, target in (("/bin", "usr/bin"), ("/lib", "usr/lib"),
                         ("/lib64", "usr/lib64"),
                         ("/sbin", "usr/sbin")):
        if Path(link).is_symlink():
            cmd += ["--symlink", target, link]
        elif Path(link).is_dir():
            cmd += ["--ro-bind", link, link]
    cmd += ["--dev", "/dev", "--tmpfs", "/tmp",
            "--bind", str(work), "/work", "--chdir", "/work",
            "/usr/bin/sh", "-c",
            f"ulimit -t {timeout_s + 2}; ulimit -v 1048576; "
            "ulimit -f 4096; "
            "exec /usr/bin/python3 -I -B /work/script.py"]
    return cmd


def _encode_context(context: dict) -> bytes:
    """input.json borné en octets, jamais tronqué : au-delà de la
    borne (ou non sérialisable), refus typé avant exécution."""
    try:
        raw = json.dumps(context, ensure_ascii=False).encode("utf-8")
    except (TypeError, ValueError):
        raise PythonSandboxError(
            "invalid_argument",
            "Contexte projet non sérialisable en JSON : "
            "rien n'est exécuté.") from None
    if len(raw) > MAX_INPUT_BYTES:
        raise PythonSandboxError(
            "invalid_argument",
            f"Contexte projet trop grand ({len(raw)} octets, "
            f"{MAX_INPUT_BYTES} maximum) : rien n'est exécuté, "
            "aucune troncature.")
    return raw


def _drain_bounded(stream, sink: list) -> None:
    """Draine un tuyau en ne gardant que MAX_STDOUT caractères ;
    le surplus est lu et jeté, mémoire du parent bornée."""
    decoder = codecs.getincrementaldecoder("utf-8")(
        errors="replace")
    kept_len = 0
    while True:
        chunk = stream.read1(65536)
        if not chunk:
            break
        if kept_len < MAX_STDOUT:
            text = decoder.decode(chunk)
            piece = text[:MAX_STDOUT - kept_len]
            sink.append(piece)
            kept_len += len(piece)
    if kept_len < MAX_STDOUT:
        tail = decoder.decode(b"", final=True)
        sink.append(tail[:MAX_STDOUT - kept_len])


def _read_output(work: Path):
    """output.json relu seulement si fichier régulier confiné à
    ``work`` : symlink (même vers l'hôte), FIFO, répertoire et
    tout chemin résolu hors de ``work`` sont refusés sans lecture.
    Lecture bornée à MAX_OUTPUT_BYTES, ouverture sans suivi."""
    out_file = work / "output.json"
    try:
        mode = out_file.lstat().st_mode
    except OSError:
        return None
    if not stat.S_ISREG(mode):
        return None
    if out_file.resolve().parent != work.resolve():
        return None
    flags = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) \
        | getattr(os, "O_NONBLOCK", 0)
    try:
        fd = os.open(out_file, flags)
    except OSError:
        return None
    with os.fdopen(fd, "rb") as handle:
        info = os.fstat(handle.fileno())
        if not stat.S_ISREG(info.st_mode) \
                or info.st_size > MAX_OUTPUT_BYTES:
            return None
        raw = handle.read(MAX_OUTPUT_BYTES + 1)
    if len(raw) > MAX_OUTPUT_BYTES:
        return None
    try:
        return json.loads(raw.decode("utf-8"))
    except (ValueError, UnicodeDecodeError):
        return None


def run_python_script(script_text: str, context: dict,
                      timeout_s: int = 5) -> dict:
    """Exécute le script confiné ; retour mesuré, jamais de chemin."""
    info = validate_python_script(script_text)
    if not isinstance(timeout_s, int) \
            or isinstance(timeout_s, bool) \
            or not 1 <= timeout_s <= 10:
        raise PythonSandboxError(
            "invalid_argument", "timeout_s : entier 1 à 10 requis.")
    input_raw = _encode_context(context)
    started = time.monotonic()
    with tempfile.TemporaryDirectory(
            prefix="yc-py-sandbox-") as tmp:
        work = Path(tmp)
        (work / "script.py").write_text(script_text,
                                        encoding="utf-8")
        (work / "input.json").write_bytes(input_raw)
        try:
            proc = subprocess.Popen(
                _bwrap_command(work, timeout_s),
                stdin=subprocess.DEVNULL,
                stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        except OSError as exc:
            raise PythonSandboxError(
                "sandbox_unavailable",
                "Bulle bubblewrap impossible à lancer "
                f"({type(exc).__name__}) : rien n'est exécuté."
            ) from None
        captured: dict[str, list] = {"stdout": [], "stderr": []}
        drains = [threading.Thread(
                      target=_drain_bounded,
                      args=(proc.stdout, captured["stdout"]),
                      daemon=True),
                  threading.Thread(
                      target=_drain_bounded,
                      args=(proc.stderr, captured["stderr"]),
                      daemon=True)]
        for drain in drains:
            drain.start()
        timed_out = False
        try:
            proc.wait(timeout=timeout_s + 5)
        except subprocess.TimeoutExpired:
            timed_out = True
            proc.kill()
            proc.wait()
        for drain, stream in zip(drains,
                                 (proc.stdout, proc.stderr)):
            drain.join(timeout=2)
            if not drain.is_alive():
                stream.close()
        if not timed_out and proc.returncode in (137, 152, -9, -24) \
                and time.monotonic() - started >= timeout_s + 2:
            # Tué par la limite CPU ulimit -t (timeout_s + 2) avant
            # le délai parent : c'est un dépassement de délai.
            timed_out = True
        if timed_out:
            return {"executed": True, "timed_out": True,
                    "exit_code": None, "stdout": "", "stderr": "",
                    "output": None, "script": info,
                    "duration_ms": round(
                        (time.monotonic() - started) * 1000),
                    "sandbox": _sandbox_flags()}
        stdout = "".join(list(captured["stdout"]))[:MAX_STDOUT]
        stderr = "".join(list(captured["stderr"]))[:MAX_STDOUT]
        if proc.returncode != 0 and stderr.startswith("bwrap:"):
            raise PythonSandboxError(
                "sandbox_unavailable",
                "Bulle bubblewrap refusée par le système : "
                "script non exécuté, aucun repli non confiné.")
        return {"executed": True, "timed_out": False,
                "exit_code": proc.returncode,
                "stdout": stdout,
                "stderr": stderr, "output": _read_output(work),
                "script": info,
                "duration_ms": round(
                    (time.monotonic() - started) * 1000),
                "sandbox": _sandbox_flags()}


def _sandbox_flags() -> dict:
    return {"engine": "bubblewrap+python3", "network": False,
            "filesystem": "work_only", "home": "/work",
            "bundle_access": False, "env": "empty"}
