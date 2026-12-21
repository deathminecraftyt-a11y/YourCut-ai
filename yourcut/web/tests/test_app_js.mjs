/* Tests unitaires des fonctions pures de app.js (Node >= 18, aucun paquet).
   Lancer : node --test yourcut/web/tests/test_app_js.mjs */
import test from "node:test";
import assert from "node:assert/strict";
import { createRequire } from "node:module";
import { readFileSync } from "node:fs";
import { fileURLToPath } from "node:url";
import { dirname, join } from "node:path";

const here = dirname(fileURLToPath(import.meta.url));
const require = createRequire(import.meta.url);
const { formatDuration, isValidProject, filterProjects, clipAtTime } =
  require(join(here, "..", "app.js"));
const demo = JSON.parse(readFileSync(join(here, "..", "demo-projects.json"), "utf8"));

test("formatDuration : secondes, minutes, heures", () => {
  assert.equal(formatDuration(0), "0:00");
  assert.equal(formatDuration(45), "0:45");
  assert.equal(formatDuration(754), "12:34");
  assert.equal(formatDuration(1320), "22:00");
  assert.equal(formatDuration(3725), "1:02:05");
  assert.equal(formatDuration(-5), "0:00");
  assert.equal(formatDuration("abc"), "0:00");
});

test("isValidProject : accepte la démo, rejette les données cassées", () => {
  for (const p of demo.projects) assert.equal(isValidProject(p), true, p.id);
  assert.equal(isValidProject(null), false);
  assert.equal(isValidProject({}), false);
  const broken = structuredClone(demo.projects[0]);
  broken.tracks[0].clips[0].end_s = broken.duration_s + 10;
  assert.equal(isValidProject(broken), false);
  const noTracks = structuredClone(demo.projects[0]);
  noTracks.tracks = [];
  assert.equal(isValidProject(noTracks), false);
});

test("filterProjects : format, brouillons et recherche", () => {
  const all = filterProjects(demo.projects, "", "all");
  assert.equal(all.length, demo.projects.length);
  assert.ok(filterProjects(demo.projects, "", "short").every((p) => p.format === "short"));
  assert.ok(filterProjects(demo.projects, "", "long").every((p) => p.format === "long"));
  assert.ok(filterProjects(demo.projects, "", "draft").every((p) => p.status === "draft"));
  assert.equal(filterProjects(demo.projects, "tutoriel", "all").length, 1);
  assert.equal(filterProjects(demo.projects, "zzz-absent", "all").length, 0);
  assert.deepEqual(filterProjects(null, "", "all"), []);
});

test("clipAtTime : clip vidéo courant aux bornes", () => {
  const short = demo.projects.find((p) => p.id === "demo-short-ville");
  assert.equal(clipAtTime(short, 0).label, "Accroche selfie");
  assert.equal(clipAtTime(short, 10).label, "Rue piétonne");
  assert.equal(clipAtTime(short, 44.9).label, "Plan final");
  assert.equal(clipAtTime(null, 0), null);
});
