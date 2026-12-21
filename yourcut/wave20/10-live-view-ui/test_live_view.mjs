import { test } from "node:test";
import assert from "node:assert/strict";
import { createRequire } from "node:module";
const { createSession, controlsFor, STATES } = createRequire(import.meta.url)("./live-view.js");

test("lecture seule : jamais éditable, quel que soit l'état", () => {
  for (const s of STATES) assert.equal(controlsFor(s).editable, false, s);
});
test("transitions légales et illégales", () => {
  const s = createSession();
  assert.equal(s.transition("live").ok, false); // idle -> live interdit
  assert.equal(s.transition("connecting").ok, true);
  assert.equal(s.transition("live").ok, true);
  assert.equal(s.transition("paused").ok, true);
  assert.equal(s.transition("completed").ok, false); // paused -> completed interdit
  assert.equal(s.transition("live").ok, true);
  assert.equal(s.transition("stopping").ok, true);
  assert.equal(s.transition("stopped").ok, true);
  assert.equal(s.transition("live").ok, false); // reprise = nouvelle session
  assert.equal(s.transition("nimporte").ok, false);
});
test("pause/reprise/stop selon l'état", () => {
  const s = createSession();
  assert.equal(s.requestPause().ok, false);
  s.transition("connecting"); s.transition("live");
  assert.deepEqual(s.requestPause(), { ok: true, command: "pause" });
  s.transition("paused");
  assert.equal(s.requestResume().ok, true);
  assert.equal(s.requestStop().ok, true);
  s.transition("stopping"); s.transition("stopped");
  assert.equal(s.requestStop().ok, false);
});
test("journal : dédup, ordre, trous, validation", () => {
  const s = createSession();
  assert.equal(s.ingest({ seq: 1, kind: "narration", text: "Bonjour" }).ok, true);
  assert.equal(s.ingest({ seq: 1, kind: "action", text: "dup" }).reason, "duplicate");
  assert.equal(s.ingest({ seq: 4, kind: "action", text: "saut" }).ok, true);
  assert.equal(s.gapCount, 2);
  assert.equal(s.ingest({ seq: 3, kind: "action", text: "tard" }).reason, "out-of-order");
  assert.equal(s.ingest({ seq: 5, kind: "hack", text: "x" }).reason, "unknown-kind");
  assert.equal(s.ingest(null).ok, false);
  assert.equal(s.narration, "Bonjour");
  assert.equal(s.journal.length, 2);
});
test("curseur borné 0..1, hors journal", () => {
  const s = createSession();
  const r = s.ingest({ seq: 1, kind: "cursor", text: "Titre", x: 1.7, y: -2 });
  assert.equal(r.ok, true);
  assert.deepEqual([s.cursor.x, s.cursor.y], [1, 0]);
  assert.equal(s.journal.length, 0);
});
test("journal borné (mémoire)", () => {
  const s = createSession({ maxJournal: 10 });
  for (let i = 1; i <= 25; i++) s.ingest({ seq: i, kind: "action", text: "a" + i });
  assert.equal(s.journal.length, 10);
  assert.equal(s.journal[0].seq, 16);
});
test("pires moments atteignables : offline, error, waiting-approval", () => {
  const s = createSession();
  s.transition("connecting"); s.transition("live");
  s.transition("waiting-approval"); s.transition("offline");
  assert.equal(controlsFor(s.state).canReconnect, true);
  s.transition("reconnecting"); s.transition("error");
  assert.equal(controlsFor(s.state).canStop, true);
});
