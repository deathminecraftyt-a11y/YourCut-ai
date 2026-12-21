"""Runner réel Kokoro pour VoiceEngine (hôte).

Branche le moteur typé sur le sidecar ``kokoro_worker.py`` exécuté
par le python du venv dédié provisionné par l'hôte (kokoro-onnx).
Fail-closed : python absent, poids absents, voix inconnue, Pocket
demandé ici (aucun runner Pocket provisionné : le clonage reste
bloqué même avec consentement, jamais de repli silencieux) =
VoiceError, aucun audio.
"""
import json
from pathlib import Path

from .._proc import ProcError, run_bounded, validate_positive_finite
from .engine import VoiceError
from .types import MAX_OUTPUT_BYTES, EngineKind

_WORKER = Path(__file__).resolve().with_name("kokoro_worker.py")


def make_kokoro_runner(python_bin, *, timeout_s=1800):
    """Retourne un callable(SynthesisRequest) pour VoiceEngine."""
    validate_positive_finite("timeout_s", timeout_s)
    python_bin = str(python_bin) if python_bin else None

    def runner(request):
        if request.engine is not EngineKind.KOKORO:
            raise VoiceError(
                "pocket runner not provisioned on this host: cloning "
                "refused (fail-closed, no silent fallback)")
        if not python_bin or not Path(python_bin).is_file():
            raise VoiceError(
                "venv kokoro non provisionné: python_bin manquant "
                "(rien n'est installé ni téléchargé)")
        if request.model_dir is None:
            raise VoiceError("kokoro model dir not configured")
        payload = json.dumps({
            "blocks": list(request.blocks),
            "voice_id": request.voice_id,
            "language": request.language,
            "speed": request.speed,
            "model_dir": str(request.model_dir),
            "output_path": str(request.output_path),
        })
        try:
            # -I: isolated mode, le dossier du worker (types.py du
            # package voix) ne shadow pas la stdlib du sidecar.
            output = Path(request.output_path)
            proc = run_bounded(
                [python_bin, "-I", str(_WORKER)], timeout_s=timeout_s,
                input_text=payload,
                # Worker writes .tmp.wav then renames: watch both so
                # the aggregate on disk stays bounded during synthesis.
                watch_files=[(output, MAX_OUTPUT_BYTES),
                             (output.with_suffix(".tmp.wav"),
                              MAX_OUTPUT_BYTES)])
        except (ProcError, OSError) as exc:
            raise VoiceError(
                f"kokoro worker impossible: {type(exc).__name__}"
            ) from None
        if proc.returncode != 0:
            tail = (proc.stderr or "").strip()[-300:]
            raise VoiceError(
                f"kokoro worker refusé (code {proc.returncode}): {tail}")
        if not Path(request.output_path).is_file():
            raise VoiceError("kokoro worker produced no audio")

    return runner
