"""Closed catalog of Kokoro predefined voices + model specs.

Weights are NEVER bundled with YourCut and never auto-downloaded:
``weights_bundled`` is False for every engine, the host points the
engine at a user-managed external directory, and the user is
responsible for obtaining the weights under their upstream licence.
"""
from dataclasses import dataclass

from .types import EngineKind

CATALOG_VERSION = 1


@dataclass(frozen=True)
class PredefinedVoice:
    voice_id: str
    language: str          # primary language of the voice
    label: str


# Kokoro-82M predefined voices (subset). Adding a voice = catalog bump.
KOKORO_VOICES = {
    v.voice_id: v for v in (
        PredefinedVoice("ff_siwis", "fr", "Siwis (français)"),
        PredefinedVoice("af_heart", "en", "Heart (English)"),
        PredefinedVoice("am_michael", "en", "Michael (English)"),
        PredefinedVoice("am_adam", "en", "Adam (English)"),
    )
}


@dataclass(frozen=True)
class ModelSpec:
    engine: EngineKind
    weights_bundled: bool
    # Files the host-provided external model dir must contain, when the
    # upstream layout is fixed. Empty = the host runner resolves its
    # own weights inside that directory; YourCut still never ships or
    # downloads them.
    expected_files: tuple
    licence_note: str


MODEL_SPECS = {
    EngineKind.KOKORO: ModelSpec(
        engine=EngineKind.KOKORO,
        weights_bundled=False,
        expected_files=("kokoro-v1.0.onnx", "voices-v1.0.bin"),
        licence_note="Kokoro weights are user-obtained under their "
                     "upstream licence; not redistributed by YourCut.",
    ),
    EngineKind.POCKET: ModelSpec(
        engine=EngineKind.POCKET,
        weights_bundled=False,
        expected_files=(),
        licence_note="Pocket TTS weights are user-obtained under their "
                     "upstream licence; not redistributed by YourCut. "
                     "Cloning additionally requires complete consent.",
    ),
}


def get_kokoro_voice(voice_id):
    voice = KOKORO_VOICES.get(voice_id) if isinstance(voice_id, str) else None
    if voice is None:
        raise ValueError("unknown kokoro voice_id")
    return voice
