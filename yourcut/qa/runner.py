"""Lancement FFmpeg/ffprobe sécurisé : jamais de shell, arguments typés,
environnement minimal allowlist, timeout et plafonds stdout/stderr
appliqués pendant l'exécution (streaming borné, kill du groupe de
processus) via yourcut.engines._proc — audit Notion 1709a71."""
import math
from types import SimpleNamespace

from ..engines._proc import ProcOutputTooLarge, ProcTimeout, run_bounded


class QaError(Exception):
    """Échec d'environnement (binaire absent, timeout), pas un verdict."""


class Runner:
    def __init__(self, ffmpeg="ffmpeg", ffprobe="ffprobe", timeout=600,
                 max_output_bytes=8 * 1024 * 1024):
        # Bornes finies strictement positives : inf/nan désactiverait
        # silencieusement timeout et plafonds dans run_bounded.
        for name, value in (("timeout", timeout),
                            ("max_output_bytes", max_output_bytes)):
            if isinstance(value, bool) \
                    or not isinstance(value, (int, float)) \
                    or not math.isfinite(value) or value <= 0:
                raise QaError(f"{name} doit être fini et > 0")
        self.ffmpeg = ffmpeg
        self.ffprobe = ffprobe
        self.timeout = timeout
        self.max_output_bytes = max_output_bytes

    def run(self, binary, args):
        # Per-stream caps during execution; the historical combined cap
        # is kept as a post-check so callers see the same bound.
        try:
            proc = run_bounded(
                [binary, *args], timeout_s=self.timeout, binary=True,
                max_stdout_bytes=self.max_output_bytes,
                max_stderr_bytes=self.max_output_bytes)
        except FileNotFoundError as exc:
            raise QaError(f"binaire introuvable: {binary}") from exc
        except ProcTimeout as exc:
            raise QaError(f"timeout après {self.timeout}s: {binary}") from exc
        except ProcOutputTooLarge as exc:
            raise QaError("sortie FFmpeg au-delà du plafond") from exc
        except ValueError as exc:
            raise QaError(f"arguments refusés: {exc}") from exc
        stdout, stderr = proc.stdout, proc.stderr  # bytes, untouched
        if len(stdout) + len(stderr) > self.max_output_bytes:
            raise QaError("sortie FFmpeg au-delà du plafond")
        # Callers decode .stdout/.stderr as bytes (historical API).
        return SimpleNamespace(returncode=proc.returncode,
                               stdout=stdout, stderr=stderr)
