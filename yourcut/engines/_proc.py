"""Borned external-process execution shared by the ffmpeg/scenes/silences/
blender engines and the QA runner (audit Notion 1709a71).

Replaces bare ``subprocess.run(capture_output=True)``, which inherited the
full parent environment (API keys, tokens, LD_PRELOAD, ...) and buffered
stdout/stderr without any cap until the process ended -- a hostile or
pathological media file could exhaust memory via ffmpeg's stderr, or fill
the disk via an output file whose size was only checked after the encode.

Guarantees here, enforced *during* execution:
- minimal allowlisted environment (no inherited secrets / loader hooks);
- no shell, stdin closed unless an explicit small input is supplied;
- hard timeout, process-group kill (children included) on expiry;
- stdout/stderr streamed in chunks with byte caps: exceeding a cap kills
  the process group immediately instead of buffering without bound;
- optional watched output files/directories: exceeding the size limit
  mid-encode kills the process instead of being discovered after it
  finishes (a directory cap bounds the *aggregate*, e.g. Blender frames
  or a captions job dir, not each file separately);
- no descendant outlives the run: the process group is killed on
  timeout/cap *and* after a normal exit, so a grandchild that closed
  its pipes cannot keep writing outputs behind the caller's back.
  On Linux the job runs under a tiny supervisor that registers as a
  child subreaper (``PR_SET_CHILD_SUBREAPER``), so even a descendant
  that calls ``setsid()``/double-forks is reparented to the supervisor,
  tracked via /proc (pid + starttime, immune to pid reuse) and killed
  before the call returns. On Windows the child is created suspended,
  assigned to a Job Object with ``KILL_ON_JOB_CLOSE`` and resumed, so
  closing the job handle after the run reaps surviving descendants;
  ``taskkill /T`` remains the timeout/cap path. Other POSIX systems
  (no subreaper) keep the process-group guarantee only.
- watched outputs are confined: a symlink, hardlink (nlink > 1), FIFO
  or device appearing in a watched directory (or as a watched file)
  fails the run and kills the job, instead of letting the worker write
  through it outside the job dir unbounded. Detection is polled, so a
  write through a fresh symlink is bounded in time (~one poll), not
  prevented byte-for-byte -- there is no mount namespace here.
"""
import json
import math
import os
import signal
import stat as stat_mod
import subprocess
import sys
import threading
import time
from dataclasses import dataclass
from pathlib import Path

# Only what ffmpeg/ffprobe and the Python sidecar need to start and find
# their binaries/temp dirs. Everything else (secrets, LD_*/DYLD_* loader
# hooks, PYTHONPATH, proxy variables, ...) is dropped on purpose.
_ENV_ALLOWLIST = (
    "PATH", "PATHEXT", "COMSPEC", "SystemRoot", "WINDIR",
    "TEMP", "TMP", "TMPDIR", "LANG", "LC_ALL", "LC_CTYPE",
)

DEFAULT_MAX_STDOUT_BYTES = 8 * 1024**2
DEFAULT_MAX_STDERR_BYTES = 16 * 1024**2
MAX_INPUT_BYTES = 1024**2  # stdin payloads are small JSON requests
_CHUNK = 64 * 1024
_POLL_S = 0.05

# env_extra must never reintroduce loader/interpreter hooks the allowlist
# exists to drop (a caller passing them through would defeat the point).
_ENV_EXTRA_FORBIDDEN_PREFIXES = ("LD_", "DYLD_")
_ENV_EXTRA_FORBIDDEN = frozenset({
    "PYTHONPATH", "PYTHONHOME", "PYTHONSTARTUP", "NODE_OPTIONS",
    "PERL5LIB", "RUBYLIB", "CLASSPATH", "JAVA_TOOL_OPTIONS",
    "_JAVA_OPTIONS", "JDK_JAVA_OPTIONS",
})


class ProcError(RuntimeError):
    """Base for bounded-execution failures (timeout / caps)."""


class ProcTimeout(ProcError):
    pass


class ProcOutputTooLarge(ProcError):
    """stdout, stderr or a watched output file exceeded its byte cap."""


class ProcConfinementError(ProcError):
    """A watched output escaped confinement (symlink/hardlink/special
    file in the job dir): the job is killed, output must be discarded."""


@dataclass(frozen=True)
class ProcResult:
    returncode: int
    stdout: str  # bytes when run_bounded(binary=True)
    stderr: str  # bytes when run_bounded(binary=True)


def minimal_env(extra=None):
    """Allowlisted slice of os.environ, plus explicit caller additions.

    Additions naming a loader/interpreter hook are rejected, not silently
    dropped, so a caller cannot reintroduce one by accident.
    """
    env = {name: os.environ[name] for name in _ENV_ALLOWLIST
           if name in os.environ}
    if extra:
        for name, value in extra.items():
            if not isinstance(name, str) or not name or "=" in name \
                    or "\x00" in name or not isinstance(value, str) \
                    or "\x00" in value:
                raise ValueError("env_extra keys/values must be clean strings")
            if name in _ENV_EXTRA_FORBIDDEN or name.startswith(
                    _ENV_EXTRA_FORBIDDEN_PREFIXES):
                raise ValueError(f"env_extra may not set {name}")
        env.update(extra)
    return env


def validate_positive_finite(name, value):
    """Refuse bool/str/NaN/inf/<=0 bounds: they would silently disable
    a timeout or a cap (every comparison against NaN is False).
    Shared by the engine constructors so a bad bound fails fast at
    construction, not mid-job."""
    if not isinstance(value, (int, float)) or isinstance(value, bool) \
            or not math.isfinite(value) or value <= 0:
        raise ValueError(f"{name} must be a positive finite number")
    return value


def _windows_kill_tree(pid):
    """taskkill /T kills descendants too; proc.kill() alone would
    orphan them (CREATE_NEW_PROCESS_GROUP does not reap children)."""
    try:
        subprocess.run(
            ["taskkill", "/PID", str(int(pid)), "/T", "/F"],
            stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL, timeout=10, env=minimal_env())
        return True
    except (OSError, ValueError, subprocess.TimeoutExpired):
        return False


def _kill_group(proc):
    """Kill the whole process group so grandchildren cannot outlive us."""
    try:
        if os.name == "posix":
            os.killpg(proc.pid, signal.SIGKILL)
        elif not _windows_kill_tree(proc.pid):
            proc.kill()
    except (ProcessLookupError, PermissionError, OSError):
        try:
            proc.kill()
        except OSError:
            pass


# --- Windows Job Object -------------------------------------------------
# CREATE_NEW_PROCESS_GROUP + taskkill /T only reaps the tree while the
# parent is alive; a descendant surviving a clean parent exit escaped.
# A Job Object with KILL_ON_JOB_CLOSE reaps every assigned descendant
# when the last handle closes, whenever that happens. The child is
# created suspended so it cannot spawn before assignment, then resumed
# with NtResumeProcess (Popen does not expose the thread handle).
_CREATE_SUSPENDED = 0x00000004
_JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE = 0x00002000
_JOB_OBJECT_EXTENDED_LIMIT_INFORMATION = 9


def _windows_job_structs(ctypes_mod):
    class _BasicLimit(ctypes_mod.Structure):
        _fields_ = [("PerProcessUserTimeLimit", ctypes_mod.c_int64),
                    ("PerJobUserTimeLimit", ctypes_mod.c_int64),
                    ("LimitFlags", ctypes_mod.c_uint32),
                    ("MinimumWorkingSetSize", ctypes_mod.c_size_t),
                    ("MaximumWorkingSetSize", ctypes_mod.c_size_t),
                    ("ActiveProcessLimit", ctypes_mod.c_uint32),
                    ("Affinity", ctypes_mod.c_size_t),
                    ("PriorityClass", ctypes_mod.c_uint32),
                    ("SchedulingClass", ctypes_mod.c_uint32)]

    class _IoCounters(ctypes_mod.Structure):
        _fields_ = [(name, ctypes_mod.c_uint64) for name in (
            "ReadOperationCount", "WriteOperationCount",
            "OtherOperationCount", "ReadTransferCount",
            "WriteTransferCount", "OtherTransferCount")]

    class _ExtendedLimit(ctypes_mod.Structure):
        _fields_ = [("BasicLimitInformation", _BasicLimit),
                    ("IoInfo", _IoCounters),
                    ("ProcessMemoryLimit", ctypes_mod.c_size_t),
                    ("JobMemoryLimit", ctypes_mod.c_size_t),
                    ("PeakProcessMemoryUsed", ctypes_mod.c_size_t),
                    ("PeakJobMemoryUsed", ctypes_mod.c_size_t)]

    return _ExtendedLimit


def _windows_job_create(kernel32=None):
    """Job handle with KILL_ON_JOB_CLOSE, or None if unavailable.
    Never raises: the caller falls back to taskkill /T semantics."""
    try:
        import ctypes
        kernel32 = kernel32 or ctypes.windll.kernel32
        handle = kernel32.CreateJobObjectW(None, None)
        if not handle:
            return None
        info = _windows_job_structs(ctypes)()
        info.BasicLimitInformation.LimitFlags = \
            _JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE
        ok = kernel32.SetInformationJobObject(
            handle, _JOB_OBJECT_EXTENDED_LIMIT_INFORMATION,
            ctypes.byref(info), ctypes.sizeof(info))
        if not ok:
            kernel32.CloseHandle(handle)
            return None
        return handle
    except Exception:
        return None


def _windows_job_assign(handle, proc, kernel32=None):
    try:
        import ctypes
        kernel32 = kernel32 or ctypes.windll.kernel32
        return bool(kernel32.AssignProcessToJobObject(handle, proc._handle))
    except Exception:
        return False


def _windows_resume(proc, ntdll=None):
    """Resume a CREATE_SUSPENDED child. Must always be attempted, even
    if job assignment failed, or the child would hang forever."""
    try:
        import ctypes
        ntdll = ntdll or ctypes.windll.ntdll
        return ntdll.NtResumeProcess(proc._handle) == 0
    except Exception:
        return False


def _windows_job_close(handle, kernel32=None):
    """Closing the last job handle kills surviving descendants."""
    if not handle:
        return
    try:
        import ctypes
        kernel32 = kernel32 or ctypes.windll.kernel32
        kernel32.CloseHandle(handle)
    except Exception:
        pass


# --- Linux supervisor ---------------------------------------------------
# Self-contained (stdlib only), run as ``sys.executable -c <code>``.
# argv: control_fd, parent_pid, "--", job argv...  The job inherits
# stdin/stdout/stderr directly (caps are enforced by the parent's
# readers); the supervisor only reports {returncode} or
# {spawn_errno, spawn_msg} as one JSON line on the control fd.
_SUPERVISOR_CODE = r"""
import ctypes, json, os, signal, sys, time
ctl_fd, parent_pid = int(sys.argv[1]), int(sys.argv[2])
args = sys.argv[4:]
libc = ctypes.CDLL(None, use_errno=True)
PR_SET_PDEATHSIG, PR_SET_CHILD_SUBREAPER = 1, 36
libc.prctl(PR_SET_PDEATHSIG, signal.SIGTERM, 0, 0, 0)
libc.prctl(PR_SET_CHILD_SUBREAPER, 1, 0, 0, 0)
term = []
signal.signal(signal.SIGTERM, lambda *a: term.append(1))
signal.signal(signal.SIGINT, lambda *a: term.append(1))

def report(text):
    try:
        os.write(ctl_fd, text.encode())
    except OSError:
        pass

if os.getppid() != parent_pid:  # parent died before PDEATHSIG was set
    report('{"returncode": 127}'); sys.exit(127)

# No periodic /proc scan needed: as subreaper, every orphaned
# descendant reparents to us, and every non-orphan is chained under
# the child -- both are found by the final scan in kill_all().
os.set_inheritable(ctl_fd, False)  # job must not inherit the control fd
sup_pid = os.getpid()
child_pid = os.fork()
if child_pid == 0:
    try:
        os.setsid()
        libc.prctl(PR_SET_PDEATHSIG, signal.SIGKILL, 0, 0, 0)
        if os.getppid() != sup_pid:  # supervisor died already
            os._exit(127)
        os.execvpe(args[0], args, os.environ)
    except OSError as exc:
        report(json.dumps({"spawn_errno": exc.errno or 127,
                           "spawn_msg": exc.strerror or str(exc),
                           "spawn_file": (exc.filename.decode("utf-8", "replace")
                                         if isinstance(exc.filename, bytes)
                                         else exc.filename)}))
        os._exit(127)

def proc_table():
    table = {}
    try:
        names = os.listdir("/proc")
    except OSError:
        return table
    for name in names:
        if not name.isdigit():
            continue
        try:
            with open("/proc/" + name + "/stat", "rb") as fh:
                raw = fh.read()
            rest = raw[raw.rindex(b")") + 2:].split()
            # rest[0]=state, rest[1]=ppid, rest[19]=starttime (field 22)
            table[int(name)] = (rest[0].decode(), int(rest[1]),
                                int(rest[19]))
        except (OSError, ValueError, IndexError):
            continue
    return table

recorded = {}  # pid -> starttime, every descendant seen while killing

def kill_all():
    # Repeat: killing a parent reparents its children to us (subreaper),
    # and a dying process may fork once more; both are caught next round.
    for _ in range(100):
        table = proc_table()
        frontier, seen = [os.getpid()], set()
        while frontier:
            cur = frontier.pop()
            for pid, (_st, ppid, start) in table.items():
                if ppid == cur and pid not in seen:
                    seen.add(pid); frontier.append(pid)
                    recorded[pid] = start
        alive = []
        for pid, start in list(recorded.items()):
            entry = table.get(pid)
            if entry is None or entry[2] != start:
                recorded.pop(pid, None); continue
            state, ppid, _s = entry
            if state == "Z":
                if ppid == os.getpid() and pid != child_pid:
                    try: os.waitpid(pid, os.WNOHANG)
                    except OSError: pass
                    recorded.pop(pid, None)
                continue
            alive.append(pid)
        if not alive:
            return
        for pid in alive:
            try: os.kill(pid, signal.SIGKILL)
            except OSError: pass
        time.sleep(0.02)

rc = None
while rc is None and not term:
    done, status = os.waitpid(child_pid, os.WNOHANG)
    if done:
        rc = (os.WEXITSTATUS(status) if os.WIFEXITED(status)
              else -os.WTERMSIG(status))
    else:
        time.sleep(0.01)
kill_all()  # child too if term; surviving descendants either way
if rc is None:
    _done, status = os.waitpid(child_pid, 0)
    rc = (os.WEXITSTATUS(status) if os.WIFEXITED(status)
          else -os.WTERMSIG(status))
report(json.dumps({"returncode": rc}))
"""


def _use_supervisor():
    return (sys.platform.startswith("linux")
            and os.path.isdir("/proc")
            and not getattr(sys, "frozen", False)
            and bool(sys.executable))


_MAX_WATCHED_ENTRIES = 10_000  # a watched dir flooding inodes is a cap hit


def _watch_dir_failure(path, limit):
    """None, or the ProcError a watched directory currently violates.

    Aggregate size over ``limit`` is a cap hit; any symlink, hardlink
    (nlink > 1), FIFO/device/socket, or a symlinked root itself is a
    confinement hit -- writing through it would escape the job dir
    without the aggregate ever growing. Directories count toward the
    entry cap too (an inode flood needs no files)."""
    try:
        root_stat = os.lstat(path)
    except OSError:
        return None  # not created yet (or already cleaned up)
    if stat_mod.S_ISLNK(root_stat.st_mode):
        return ProcConfinementError(
            f"watched directory is a symlink: {path}")
    if not stat_mod.S_ISDIR(root_stat.st_mode):
        return ProcConfinementError(
            f"watched directory is not a directory: {path}")
    total, seen = 0, 0
    for root, dirs, files in os.walk(path, followlinks=False):
        for name in dirs:
            seen += 1
            if seen > _MAX_WATCHED_ENTRIES:
                return ProcOutputTooLarge(
                    f"output directory exceeded {_MAX_WATCHED_ENTRIES} "
                    "entries")
            try:
                mode = os.lstat(os.path.join(root, name)).st_mode
            except OSError:
                continue  # vanished mid-scan
            if stat_mod.S_ISLNK(mode):
                return ProcConfinementError(
                    "symlink inside watched directory: "
                    f"{os.path.join(root, name)}")
        for name in files:
            seen += 1
            if seen > _MAX_WATCHED_ENTRIES:
                return ProcOutputTooLarge(
                    f"output directory exceeded {_MAX_WATCHED_ENTRIES} "
                    "entries")
            full = os.path.join(root, name)
            try:
                st = os.lstat(full)
            except OSError:
                continue  # vanished mid-scan
            if stat_mod.S_ISLNK(st.st_mode):
                return ProcConfinementError(
                    f"symlink inside watched directory: {full}")
            if not stat_mod.S_ISREG(st.st_mode):
                return ProcConfinementError(
                    f"special file inside watched directory: {full}")
            if st.st_nlink > 1:
                return ProcConfinementError(
                    f"hardlink inside watched directory: {full}")
            total += st.st_size
            if total > limit:
                return ProcOutputTooLarge(
                    f"output directory exceeded {limit} bytes")
    return None


def _watch_file_failure(path, limit):
    """None, or the ProcError a watched file currently violates.
    lstat, not stat: a watched output replaced by a symlink must fail
    confinement, not report the target's size."""
    try:
        st = os.lstat(path)
    except OSError:
        return None  # not created yet (or already cleaned up)
    if stat_mod.S_ISLNK(st.st_mode):
        return ProcConfinementError(f"watched file is a symlink: {path}")
    if not stat_mod.S_ISREG(st.st_mode):
        return ProcConfinementError(
            f"watched file is not a regular file: {path}")
    if st.st_nlink > 1:
        return ProcConfinementError(f"watched file is a hardlink: {path}")
    if st.st_size > limit:
        return ProcOutputTooLarge(
            f"output file exceeded {limit} bytes")
    return None


def _dir_size_over(path, limit):
    """Back-compat wrapper: True if the watched dir violates its cap."""
    failure = _watch_dir_failure(path, limit)
    return isinstance(failure, ProcOutputTooLarge)


_MAX_ARGS = 4096
_MAX_ARGS_BYTES = 1024**2
_MAX_ENV_EXTRA = 128


def run_bounded(args, *, timeout_s, input_text=None,
                max_stdout_bytes=DEFAULT_MAX_STDOUT_BYTES,
                max_stderr_bytes=DEFAULT_MAX_STDERR_BYTES,
                watch_files=(), watch_dirs=(), env_extra=None, cwd=None,
                binary=False):
    """Run ``args`` (list, no shell) under timeout + streaming byte caps.

    ``watch_files`` / ``watch_dirs`` are iterables of ``(path,
    max_bytes)`` checked before, during and after the run (a dir cap
    is on the aggregate size under it; symlinks/hardlinks/special
    files inside are confinement failures). Returns ProcResult with
    decoded stdout/stderr. Raises ProcTimeout / ProcOutputTooLarge /
    ProcConfinementError (job killed first); OSError from spawning
    (missing binary, ...) propagates unchanged. No descendant --
    ``setsid()`` included on Linux, Job Object on Windows -- survives
    the call.
    """
    validate_positive_finite("timeout_s", timeout_s)
    for cap in (max_stdout_bytes, max_stderr_bytes):
        validate_positive_finite("output caps", cap)
    if isinstance(args, (str, bytes)) or not hasattr(args, "__iter__"):
        raise ValueError("args must be a list of strings")
    args = [str(a) for a in args]
    if not args or len(args) > _MAX_ARGS or any("\x00" in a for a in args) \
            or sum(len(a.encode("utf-8", "surrogatepass"))
                   for a in args) > _MAX_ARGS_BYTES:
        raise ValueError("args must be a bounded non-empty list "
                         "without NUL bytes")
    watched = [(Path(p), limit) for p, limit in watch_files]
    watched_dirs = [(Path(p), limit) for p, limit in watch_dirs]
    for _path, limit in (*watched, *watched_dirs):
        validate_positive_finite("watch limits", limit)
    if env_extra is not None and len(env_extra) > _MAX_ENV_EXTRA:
        raise ValueError("env_extra has too many entries")
    if input_text is not None:
        if not isinstance(input_text, str):
            raise ValueError("input_text must be a string")
        if len(input_text.encode("utf-8")) > MAX_INPUT_BYTES:
            raise ValueError(f"input_text exceeds {MAX_INPUT_BYTES} bytes")

    def _watch_failure():
        for path, limit in watched:
            failure = _watch_file_failure(path, limit)
            if failure:
                return failure
        for path, limit in watched_dirs:
            failure = _watch_dir_failure(path, limit)
            if failure:
                return failure
        return None

    # Pre-spawn: a pre-existing symlink/hardlink/oversize output must
    # refuse the run before any worker can write through it. (A plain
    # oversize pre-existing file keeps the old during-run semantics
    # only if it does not exist yet; existing oversize refuses fast.)
    pre_failure = _watch_failure()
    if pre_failure is not None:
        raise pre_failure

    supervised = _use_supervisor()
    job_handle = _windows_job_create() if os.name == "nt" else None
    ctl_r = ctl_w = None
    kwargs = {}
    spawn_args = args
    if supervised:
        ctl_r, ctl_w = os.pipe()
        spawn_args = [sys.executable, "-c", _SUPERVISOR_CODE,
                      str(ctl_w), str(os.getpid()), "--", *args]
        kwargs = {"start_new_session": True, "pass_fds": (ctl_w,)}
    elif os.name == "posix":
        kwargs["start_new_session"] = True
    elif os.name == "nt":
        flags = subprocess.CREATE_NEW_PROCESS_GROUP
        if job_handle:
            flags |= _CREATE_SUSPENDED
        kwargs["creationflags"] = flags
    try:
        proc = subprocess.Popen(
            spawn_args,
            stdin=(subprocess.PIPE if input_text is not None
                   else subprocess.DEVNULL),
            stdout=subprocess.PIPE, stderr=subprocess.PIPE,
            env=minimal_env(env_extra),
            cwd=str(cwd) if cwd is not None else None, **kwargs)
    except BaseException:
        _windows_job_close(job_handle)
        for fd in (ctl_r, ctl_w):
            if fd is not None:
                try:
                    os.close(fd)
                except OSError:
                    pass
        raise
    if ctl_w is not None:
        os.close(ctl_w)
        ctl_w = None
    if job_handle:
        # Assign while suspended: no descendant can exist yet. Resume
        # unconditionally, even if assignment failed (taskkill path).
        assigned = _windows_job_assign(job_handle, proc)
        if not _windows_resume(proc):
            _windows_kill_tree(proc.pid)
            proc.wait()
            _windows_job_close(job_handle)
            raise OSError("cannot resume suspended child process")
        if not assigned:
            _windows_job_close(job_handle)
            job_handle = None

    ctl_data = bytearray()

    def drain_ctl():
        try:
            while len(ctl_data) <= 64 * 1024:
                chunk = os.read(ctl_r, 4096)
                if not chunk:
                    return
                ctl_data.extend(chunk)
        except OSError:
            return

    ctl_thread = None
    if ctl_r is not None:
        ctl_thread = threading.Thread(target=drain_ctl, daemon=True)
        ctl_thread.start()

    kill_requested = threading.Event()

    def request_kill():
        """Ask the job to die (non-blocking, idempotent). The
        supervisor then kills every tracked descendant; direct POSIX
        kills the group; Windows kills the tree + job close later."""
        if kill_requested.is_set():
            return
        kill_requested.set()
        if supervised:
            try:
                os.kill(proc.pid, signal.SIGTERM)
            except OSError:
                pass
        else:
            _kill_group(proc)

    buffers = {"stdout": bytearray(), "stderr": bytearray()}
    caps = {"stdout": max_stdout_bytes, "stderr": max_stderr_bytes}
    overflow = []  # stream name that first exceeded its cap

    def drain(stream, name):
        try:
            while True:
                chunk = stream.read1(_CHUNK)
                if not chunk:
                    return
                buffers[name] += chunk
                if len(buffers[name]) > caps[name]:
                    if not overflow:
                        overflow.append(name)
                    request_kill()
                    return
        except (OSError, ValueError):
            return

    readers = [threading.Thread(target=drain, args=(proc.stdout, "stdout"),
                                 daemon=True),
               threading.Thread(target=drain, args=(proc.stderr, "stderr"),
                                 daemon=True)]
    for reader in readers:
        reader.start()

    if input_text is not None:
        def feed():
            try:
                proc.stdin.write(input_text.encode("utf-8"))
                proc.stdin.close()
            except (BrokenPipeError, OSError, ValueError):
                pass
        threading.Thread(target=feed, daemon=True).start()

    deadline = time.monotonic() + timeout_s
    failure = None
    try:
        while proc.poll() is None:
            if overflow:
                failure = ProcOutputTooLarge(
                    f"{overflow[0]} exceeded {caps[overflow[0]]} bytes")
                break
            failure = _watch_failure()
            if failure:
                break
            if time.monotonic() >= deadline:
                failure = ProcTimeout(f"timed out after {timeout_s:g}s")
                break
            time.sleep(_POLL_S)
    except BaseException:
        request_kill()
        try:
            proc.wait(timeout=10)
        except subprocess.TimeoutExpired:
            _kill_group(proc)
            proc.wait()
        _windows_job_close(job_handle)
        raise

    if failure is not None:
        request_kill()
    try:
        proc.wait(timeout=10)
    except subprocess.TimeoutExpired:
        # Supervisor/job did not die on request: hard-kill what we can
        # reach (supervisor group / process tree). Descendants of a
        # SIGKILLed supervisor may escape -- this is the last resort.
        _kill_group(proc)
        proc.wait()
    if not supervised and os.name == "posix":
        # Direct POSIX: reap the group even on clean exit (a grandchild
        # with closed pipes must not keep writing). The supervisor and
        # the Windows job already guarantee this on their platforms.
        _kill_group(proc)
    # Closing the job handle kills any Windows descendant that
    # survived a clean parent exit.
    _windows_job_close(job_handle)
    for reader in readers:
        reader.join(timeout=2)
    if any(reader.is_alive() for reader in readers):
        _kill_group(proc)
        for reader in readers:
            reader.join(timeout=2)
    for stream in (proc.stdin, proc.stdout, proc.stderr):
        if stream is not None:
            try:
                stream.close()
            except OSError:
                pass

    returncode = proc.returncode
    if ctl_thread is not None:
        ctl_thread.join(timeout=2)
        try:
            os.close(ctl_r)
        except OSError:
            pass
        # The forked child may report a spawn error and the supervisor
        # then reports its 127 exit too: parse every object, spawn
        # errors win.
        report = {}
        try:
            text = bytes(ctl_data).decode("utf-8").strip()
            decoder = json.JSONDecoder()
            while text:
                obj, end = decoder.raw_decode(text)
                if isinstance(obj, dict) and (
                        "spawn_errno" in obj or not report):
                    report = obj
                text = text[end:].strip()
        except (ValueError, UnicodeDecodeError):
            report = {}
        if "spawn_errno" in report:
            raise OSError(report["spawn_errno"],
                          report.get("spawn_msg") or "cannot spawn job",
                          report.get("spawn_file"))
        if isinstance(report.get("returncode"), int):
            returncode = report["returncode"]

    # A cap may have been hit in the final chunk while we were polling.
    if failure is None and overflow:
        failure = ProcOutputTooLarge(
            f"{overflow[0]} exceeded {caps[overflow[0]]} bytes")
    if failure is None:
        failure = _watch_failure()
    if failure is not None:
        raise failure
    if binary:  # e.g. raw RGBA frames on stdout: never decode those
        return ProcResult(returncode=returncode,
                          stdout=bytes(buffers["stdout"]),
                          stderr=bytes(buffers["stderr"]))
    return ProcResult(
        returncode=returncode,
        stdout=bytes(buffers["stdout"]).decode("utf-8", "replace"),
        stderr=bytes(buffers["stderr"]).decode("utf-8", "replace"))
