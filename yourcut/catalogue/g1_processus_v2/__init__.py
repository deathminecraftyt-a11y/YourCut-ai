"""G1 processus v2 : prototype de validation pure, écarts QA fermés.

Voir ``docs/catalogue/g1-processus-v2-prototype.md``. Le prototype v1
``g1_processus`` et les zones ``engines/`` ne sont pas touchés ;
rien n'est branché en production par cette tranche.
"""
from .validation import (  # noqa: F401
    DEFAULT_MAX_INPUT_BYTES, DEFAULT_MAX_OUTPUT_FILE_BYTES,
    DEFAULT_MAX_STDERR_BYTES, DEFAULT_MAX_STDOUT_BYTES, DEFAULT_TIMEOUT_S,
    MAX_CAP_BYTES, MAX_INPUT_BYTES, MAX_OUTPUT_FILE_BYTES,
    MAX_STREAM_BYTES, MAX_TIMEOUT_S, PROBE_MAX_STREAM_BYTES, ProcessSpec,
    StreamCaps, ValidatedRun, ValidationError, build_child_env,
    check_input_size, check_output_size, make_deadline, remaining_s,
    validate_cap, validate_run_request, validate_timeout,
    validate_watch_files,
)
