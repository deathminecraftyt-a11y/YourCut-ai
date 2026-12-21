"""Lancement FFmpeg/ffprobe sécurisé : jamais de shell, arguments typés,
environnement nettoyé, timeout et plafond de sortie."""
import os
import subprocess


class QaError(Exception):
    """Échec d'environnement (binaire absent, timeout), pas un verdict."""


class Runner:
    def __init__(self, ffmpeg="ffmpeg", ffprobe="ffprobe", timeout=600,
                 max_output_bytes=8 * 1024 * 1024):
        self.ffmpeg = ffmpeg
        self.ffprobe = ffprobe
        self.timeout = timeout
        self.max_output_bytes = max_output_bytes

    def run(self, binary, args):
        env = {"PATH": os.environ.get("PATH", "/usr/bin:/bin")}
        try:
            proc = subprocess.run(
                [binary, *args], stdin=subprocess.DEVNULL,
                stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                timeout=self.timeout, env=env, check=False)
        except FileNotFoundError as exc:
            raise QaError(f"binaire introuvable: {binary}") from exc
        except subprocess.TimeoutExpired as exc:
            raise QaError(f"timeout après {self.timeout}s: {binary}") from exc
        if len(proc.stdout) + len(proc.stderr) > self.max_output_bytes:
            raise QaError("sortie FFmpeg au-delà du plafond")
        return proc
