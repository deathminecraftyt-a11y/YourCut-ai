import tempfile
import unittest
from pathlib import Path

from yourcut.core.journal import Journal, JournalCorrupt


class JournalTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.path = Path(self.tmp.name) / "history" / "journal.jsonl"

    def tearDown(self):
        self.tmp.cleanup()

    def test_commit_replay_and_chain(self):
        j = Journal(self.path)
        tx = j.prepare({"op": "clip.trim", "ticks": 42})
        j.commit(tx)
        j.append_event({"note": "snapshot"})
        state = Journal(self.path).replay()
        self.assertEqual(state["committed"][tx]["ticks"], 42)
        self.assertEqual(state["seq"], 3)
        self.assertEqual(state["unknown"], {})

    def test_prepared_without_commit_is_unknown_not_guessed(self):
        j = Journal(self.path)
        tx = j.prepare({"op": "render"})
        state = Journal(self.path).replay()
        self.assertIn(tx, state["unknown"])
        self.assertNotIn(tx, state["committed"])

    def test_abort(self):
        j = Journal(self.path)
        tx = j.prepare({"op": "x"})
        j.abort(tx, "refusé")
        state = Journal(self.path).replay()
        self.assertEqual(state["aborted"], [tx])
        self.assertEqual(state["unknown"], {})

    def test_truncated_tail_ignored(self):
        j = Journal(self.path)
        j.append_event({"a": 1})
        with open(self.path, "ab") as fh:
            fh.write(b'{"seq": 2, "type": "ev')  # crash mid-append
        state = Journal(self.path).replay()
        self.assertEqual(state["seq"], 1)
        self.assertTrue(state["tail_truncated"])

    def test_middle_corruption_detected(self):
        j = Journal(self.path)
        j.append_event({"a": 1})
        j.append_event({"b": 2})
        lines = self.path.read_bytes().split(b"\n")
        lines[0] = lines[0].replace(b'"a":1', b'"a":9')
        self.path.write_bytes(b"\n".join(lines))
        with self.assertRaises(JournalCorrupt):
            Journal(self.path)


if __name__ == "__main__":
    unittest.main()
