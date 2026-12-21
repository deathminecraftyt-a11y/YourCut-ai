"""Journal durable YourCut : append-only, chaîné par hash, WAL.

Chaque ligne JSONL : {seq, type, tx, payload, prev_hash, event_hash}.
Types : tx.prepared / tx.committed / tx.aborted / event.
Commit = append + fsync fichier + fsync dossier avant réponse.
Rejeu : une transaction prepared sans committed/aborted est rapportée
comme inconnue (jamais devinée), queue tronquée distinguée d'une
corruption au milieu (chaîne cassée = lecture seule, JournalCorrupt).
"""
from __future__ import annotations

import hashlib
import json
import os
import threading
import uuid
from pathlib import Path

ZERO_HASH = "sha256:" + "0" * 64
_TYPES = {"tx.prepared", "tx.committed", "tx.aborted", "event"}


class JournalError(Exception):
    code = "journal_error"


class JournalCorrupt(JournalError):
    code = "journal_corrupt"


def _canonical(value) -> bytes:
    return json.dumps(value, sort_keys=True, separators=(",", ":"),
                      ensure_ascii=False, allow_nan=False).encode("utf-8")


def _event_hash(record: dict) -> str:
    body = {k: record[k] for k in ("seq", "type", "tx", "payload", "prev_hash")}
    return "sha256:" + hashlib.sha256(_canonical(body)).hexdigest()


def _fsync_dir(path: Path) -> None:
    try:
        fd = os.open(path, os.O_RDONLY)
    except OSError:
        return
    try:
        os.fsync(fd)
    except OSError:
        pass
    finally:
        os.close(fd)


class Journal:
    def __init__(self, path):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.Lock()
        self._records, self.tail_truncated = self._read_all()
        self._seq = self._records[-1]["seq"] if self._records else 0
        self._head = self._records[-1]["event_hash"] if self._records else ZERO_HASH

    def _read_all(self):
        if not self.path.exists():
            return [], False
        raw = self.path.read_bytes()
        if not raw:
            return [], False
        lines = raw.split(b"\n")
        truncated = False
        if lines and lines[-1] == b"":
            lines.pop()
        elif lines:
            truncated = True  # last line has no newline: possible crash tail
        records = []
        prev = ZERO_HASH
        for i, line in enumerate(lines):
            try:
                rec = json.loads(line.decode("utf-8"))
            except (UnicodeDecodeError, json.JSONDecodeError):
                if i == len(lines) - 1 and truncated:
                    return records, True
                raise JournalCorrupt(f"journal corrompu ligne {i + 1}") from None
            if (not isinstance(rec, dict) or rec.get("seq") != i + 1
                    or rec.get("type") not in _TYPES
                    or rec.get("prev_hash") != prev
                    or rec.get("event_hash") != _event_hash(rec)):
                if i == len(lines) - 1 and truncated:
                    return records, True
                raise JournalCorrupt(f"chaîne de hash cassée ligne {i + 1}")
            prev = rec["event_hash"]
            records.append(rec)
        return records, truncated and bool(lines) and records != [] and False

    def _append(self, type_: str, tx, payload) -> dict:
        with self._lock:
            rec = {"seq": self._seq + 1, "type": type_, "tx": tx,
                   "payload": payload, "prev_hash": self._head}
            rec["event_hash"] = _event_hash(rec)
            line = _canonical(rec) + b"\n"
            with open(self.path, "ab") as fh:
                fh.write(line)
                fh.flush()
                os.fsync(fh.fileno())
            _fsync_dir(self.path.parent)
            self._seq = rec["seq"]
            self._head = rec["event_hash"]
            self._records.append(rec)
            return dict(rec)

    def append_event(self, payload) -> dict:
        return self._append("event", None, payload)

    def prepare(self, payload, tx: str | None = None) -> str:
        tx = tx or uuid.uuid4().hex
        self._append("tx.prepared", tx, payload)
        return tx

    def commit(self, tx: str, payload=None) -> dict:
        return self._append("tx.committed", tx, payload or {})

    def abort(self, tx: str, reason: str = "") -> dict:
        return self._append("tx.aborted", tx, {"reason": reason})

    def records(self):
        return [dict(r) for r in self._records]

    def replay(self) -> dict:
        """État reconstruit : transactions commitées, avortées, inconnues."""
        prepared, committed, aborted = {}, {}, set()
        events = []
        for rec in self._records:
            if rec["type"] == "tx.prepared":
                prepared[rec["tx"]] = rec["payload"]
            elif rec["type"] == "tx.committed":
                committed[rec["tx"]] = prepared.pop(rec["tx"], rec["payload"])
            elif rec["type"] == "tx.aborted":
                aborted.add(rec["tx"])
                prepared.pop(rec["tx"], None)
            else:
                events.append(rec["payload"])
        return {"committed": committed, "aborted": sorted(aborted),
                "unknown": prepared, "events": events,
                "head_hash": self._head, "seq": self._seq,
                "tail_truncated": self.tail_truncated}
