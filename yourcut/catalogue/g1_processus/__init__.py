"""G1 processus : prototype de validation pure (timeout/env/plafonds).

Voir ``docs/catalogue/g1-processus-prototype.md`` pour le mapping vers
``engines/_proc.py``, ``engines/mlt/runner.py`` et
``mcp/craft_adapter.py`` (zones non touchées par ce prototype).
"""
from .validation import (  # noqa: F401
    DEFAULT_MAX_INPUT_BYTES, DEFAULT_MAX_OUTPUT_FILE_BYTES,
    DEFAULT_MAX_STDERR_BYTES, DEFAULT_MAX_STDOUT_BYTES, DEFAULT_TIMEOUT_S,
    MAX_INPUT_BYTES, MAX_OUTPUT_FILE_BYTES, MAX_STREAM_BYTES,
    MAX_TIMEOUT_S, PROBE_MAX_STREAM_BYTES, ProcessSpec, StreamCaps,
    ValidatedRun, ValidationError, build_child_env, check_input_size,
    check_output_size, make_deadline, remaining_s, validate_cap,
    validate_run_request, validate_timeout, validate_watch_files,
)
