/* Écriture PWA YourCut : parcours AMV complet côté exécuteur
   relais (approbations humaines simulées dans l'onglet, rendu
   MP4 simulé — le vrai rendu navigateur est prouvé sur l'appareil
   appairé). Lancer : node --test yourcut/web/tests/test_pwa_write.mjs */
import test from "node:test";
import assert from "node:assert/strict";
import { createRequire } from "node:module";
import { fileURLToPath } from "node:url";
import { dirname, join } from "node:path";
import { createHash } from "node:crypto";

const here = dirname(fileURLToPath(import.meta.url));
const require = createRequire(import.meta.url);
const pwa = require(join(here, "..", "pwa-write.js"));
const { WEB_RELAY_CAPABILITIES } = require(join(here, "..", "app.js"));

function makeStore() {
  const memory = new Map();
  const blobs = new Map();
  const store = pwa.createStore({
    storage: {
      getItem: (k) => memory.get(k) ?? null,
      setItem: (k, v) => memory.set(k, v),
    },
    media: {
      put: async (id, blob) => blobs.set(id, blob),
      get: async (id) => blobs.get(id) ?? null,
      remove: async (id) => blobs.delete(id),
    },
    sha256Hex: async (text) =>
      createHash("sha256").update(text).digest("hex"),
    analyzeFn: async () => ({ bpm: 120, beats_s: [0, 0.5, 1],
      recommendations: { cuts_s: [0, 0.5, 1] } }),
    renderFn: async (project, opts) => {
      assert.equal(opts.width, 1080);
      assert.equal(opts.height, 1920);
      assert.equal(opts.watermark_text, "Nlox Animation");
      return { sha256: "f".repeat(64), size: 123456,
        duration_ms: 24000, width: 1080, height: 1920 };
    },
  });
  return { store, blobs };
}

async function approved(store, action, args) {
  await assert.rejects(store.execute(action, args, {}), (err) => {
    assert.equal(err.code, "approval_required");
    assert.ok(err.approval_request_id);
    args = { ...args, approval_request_id: err.approval_request_id };
    return true;
  });
  const pending = store.listPending();
  assert.equal(pending.length, 1);
  assert.equal(store.decide(pending[0].id, true), true);
  return store.execute(action, args, {});
}

test("capacités annoncées = capacités exécutées", () => {
  assert.deepEqual(WEB_RELAY_CAPABILITIES, pwa.CAPABILITIES);
  for (const needed of ["mode_list", "template_unified_list",
    "export_format_list", "project_create", "asset_import",
    "plan_preview", "timeline_apply_operations", "render_create",
    "job_status", "music_analyze"]) {
    assert.ok(pwa.CAPABILITIES.includes(needed), needed);
  }
});

test("AMV vertical complet : projet, import, plan, timeline, export", async () => {
  const { store } = makeStore();
  const modes = await store.execute("mode_list", {}, {});
  assert.equal(modes.total, 7);
  const formats = await store.execute("export_format_list", {}, {});
  assert.equal(formats.presets[0].preset_id, "yourcut-shorts");

  const project = await approved(store, "project_create", {
    name: "AMV Vertical Nlox Animation", width: 1080, height: 1920,
    fps_num: 30, fps_den: 1, language: "fr",
    expected_revision: 0, idempotency_key: "create-1",
  });
  assert.equal(project.width, 1080);
  assert.equal(project.height, 1920);
  assert.equal(project.revision, 1);
  const pid = project.project_id;

  const deposits = [
    { asset_id: "asset_v1", kind: "video", sha256: "a".repeat(64),
      name: "v1.mp4", mime: "video/mp4", size: 10,
      duration_ms: 8000, width: 1080, height: 1920 },
    { asset_id: "asset_music", kind: "audio", sha256: "b".repeat(64),
      name: "music.wav", mime: "audio/wav", size: 10,
      duration_ms: 24000, width: null, height: null },
  ];
  deposits.forEach((d) => store.registerDeposit(d));
  const listed = await store.execute("asset_deposit_list",
    { project_id: pid }, {});
  assert.equal(listed.total, 2);

  const imported = await approved(store, "asset_import", {
    project_id: pid, expected_revision: 1,
    idempotency_key: "import-1",
    assets: deposits.map((d) => ({ asset_id: d.asset_id,
      kind: d.kind, sha256: d.sha256 })),
  });
  assert.equal(imported.total, 2);

  const analysis = await store.execute("music_analyze",
    { project_id: pid, asset_id: "asset_music" }, {});
  assert.equal(analysis.bpm, 120);

  const operations = [
    { op: "clip.add", params: { clip_id: "c1", asset_id: "asset_v1",
      track_id: "V1", start_ms: 0, duration_ms: 8000,
      source_in_ms: 0 } },
    { op: "clip.add", params: { clip_id: "music",
      asset_id: "asset_music", track_id: "A1", start_ms: 0,
      duration_ms: 24000, audio_only: true } },
    { op: "clip.split", params: { clip_id: "c1", at_ms: 4000,
      new_clip_id: "c2" } },
    { op: "marker.set", params: { marker_id: "beat1", at_ms: 4000,
      kind: "sync", color: "violet", comment: "temps fort" } },
    { op: "transition.set", params: { transition_id: "tr1",
      clip_id: "c1", next_clip_id: "c2",
      transition_kind: "slide", duration_ms: 300,
      direction: "left" } },
    { op: "effect.add", params: { effect_id: "fx1", clip_id: "c2",
      effect_kind: "flash", intensity: 0.7 } },
    { op: "effect.add", params: { effect_id: "fx2", clip_id: "c1",
      effect_kind: "punch_zoom", intensity: 0.8, peak_pct: 6.5,
      decay: 8.5 } },
    { op: "caption.set", params: { caption_id: "cap1",
      start_ms: 0, end_ms: 500, text: "Nlox",
      style_preset: "shorts-quantum" } },
    { op: "text.set", params: { text_id: "title1", track_id: "V2",
      start_ms: 0, end_ms: 2000, text: "Nlox Animation",
      position: "center" } },
  ];
  const plan = await store.execute("plan_preview", {
    project_id: pid, expected_revision: 1, operations,
    summary_fr: "AMV coupe rythme",
  }, {});
  assert.ok(plan.plan_id && plan.plan_hash.startsWith("sha256:"));
  await assert.rejects(store.execute("timeline_apply_operations", {
    project_id: pid, operations, plan_id: plan.plan_id,
    plan_hash: plan.plan_hash, expected_revision: 1,
    idempotency_key: "apply-1",
  }, {}), (err) => err.code === "approval_required");
  assert.equal(store.decide(plan.plan_id, true), true);
  const applied = await store.execute("timeline_apply_operations", {
    project_id: pid, operations, plan_id: plan.plan_id,
    plan_hash: plan.plan_hash, expected_revision: 1,
    idempotency_key: "apply-1",
  }, {});
  assert.equal(applied.revision, 2);

  const timeline = await store.execute("timeline_get",
    { project_id: pid }, {});
  assert.equal(timeline.duration_ms, 24000);
  assert.equal(timeline.captions[0].text, "Nlox");
  assert.equal(timeline.transitions[0].transition_kind, "slide");

  const job = await approved(store, "render_create", {
    project_id: pid, preset_id: "yourcut-shorts",
    expected_revision: 2, idempotency_key: "render-1",
    watermark_text: "Nlox Animation",
  });
  assert.equal(job.status, "running");
  await new Promise((resolve) => setTimeout(resolve, 20));
  const status = await store.execute("job_status",
    { job_id: job.job_id }, {});
  assert.equal(status.status, "done");
  assert.equal(status.container, "mp4");
  assert.equal(status.width, 1080);
  assert.equal(status.height, 1920);
});

test("refus honnêtes : révision, hash, plan invalide, inconnu", async () => {
  const { store } = makeStore();
  await assert.rejects(store.execute("render_batch_create", {}, {}),
    (err) => err.code === "unsupported_action");
  const project = await approved(store, "project_create", {
    name: "X", width: 1080, height: 1920,
    expected_revision: 0, idempotency_key: "c-x",
  });
  await assert.rejects(store.execute("plan_preview", {
    project_id: project.project_id, expected_revision: 99,
    operations: [{ op: "marker.set", params: {
      marker_id: "m", at_ms: 0 } }],
  }, {}), (err) => err.code === "revision_conflict");
  await assert.rejects(store.execute("plan_preview", {
    project_id: project.project_id, expected_revision: 1,
    operations: [{ op: "clip.add", params: { clip_id: "c",
      asset_id: "absent", track_id: "V1", start_ms: 0,
      duration_ms: 1000 } }],
  }, {}), (err) => err.code === "asset_not_found");
});

test("approbation plan : paramètres ≠ plan refusés (5 outils)", async () => {
  const { store } = makeStore();
  const project = await approved(store, "project_create", {
    name: "AMV sécurité", width: 1080, height: 1920,
    expected_revision: 0, idempotency_key: "c-sec",
  });
  const pid = project.project_id;
  store.registerDeposit({ asset_id: "asset_v1", kind: "video",
    sha256: "a".repeat(64), name: "v1.mp4", mime: "video/mp4",
    size: 10, duration_ms: 8000, width: 1080, height: 1920 });
  await approved(store, "asset_import", {
    project_id: pid, expected_revision: 1,
    idempotency_key: "import-sec",
    assets: [{ asset_id: "asset_v1", kind: "video",
      sha256: "a".repeat(64) }],
  });
  let revision = 1;
  async function applyPlan(operations, key) {
    const plan = await store.execute("plan_preview", {
      project_id: pid, expected_revision: revision, operations,
    }, {});
    assert.equal(store.decide(plan.plan_id, true), true);
    const applied = await store.execute("timeline_apply_operations", {
      project_id: pid, operations, plan_id: plan.plan_id,
      plan_hash: plan.plan_hash, expected_revision: revision,
      idempotency_key: key,
    }, {});
    revision = applied.revision;
  }
  await applyPlan([
    { op: "clip.add", params: { clip_id: "c1", asset_id: "asset_v1",
      track_id: "V1", start_ms: 0, duration_ms: 4000,
      source_in_ms: 0 } },
    { op: "clip.add", params: { clip_id: "c2", asset_id: "asset_v1",
      track_id: "V1", start_ms: 4000, duration_ms: 4000,
      source_in_ms: 4000 } },
  ], "clips-sec");

  const cases = [
    { action: "effect_add",
      op: { op: "effect.add", params: { effect_id: "fx1",
        clip_id: "c1", effect_kind: "flash", intensity: 0.7 } },
      exact: { effect_id: "fx1", clip_id: "c1",
        effect_kind: "flash", intensity: 0.7 },
      altered: { intensity: 0.1 } },
    { action: "transition_set",
      op: { op: "transition.set", params: { transition_id: "tr1",
        clip_id: "c1", next_clip_id: "c2",
        transition_kind: "slide", duration_ms: 300,
        direction: "left", color: null } },
      exact: { transition_id: "tr1", clip_id: "c1",
        next_clip_id: "c2", transition_kind: "slide",
        duration_ms: 300, direction: "left", color: null },
      altered: { duration_ms: 900 } },
    { action: "text_update",
      op: { op: "text.set", params: { text_id: "title1",
        track_id: "V2", start_ms: 0, end_ms: 2000,
        text: "Nlox Animation", position: "center" } },
      exact: { action: "set", text_id: "title1", track_id: "V2",
        start_ms: 0, end_ms: 2000, text: "Nlox Animation",
        position: "center" },
      altered: { text: "Autre texte non approuvé" } },
    { action: "captions_update",
      op: { op: "caption.set", params: { caption_id: "cap1",
        start_ms: 0, end_ms: 500, text: "Nlox",
        style_preset: "shorts-quantum", position: "bottom" } },
      exact: { action: "set", caption_id: "cap1", start_ms: 0,
        end_ms: 500, text: "Nlox",
        style_preset: "shorts-quantum", position: "bottom" },
      altered: { text: "Sous-titre non approuvé" } },
    { action: "color_update",
      op: { op: "color.edit", params: { effect_id: "col1",
        clip_id: "c1", brightness: 0.1 } },
      exact: { effect_id: "col1", clip_id: "c1", brightness: 0.1 },
      altered: { brightness: 0.9 } },
  ];
  for (const c of cases) {
    const plan = await store.execute("plan_preview", {
      project_id: pid, expected_revision: revision,
      operations: [c.op],
    }, {});
    assert.equal(store.decide(plan.plan_id, true), true);
    const base = { project_id: pid, plan_id: plan.plan_id,
      plan_hash: plan.plan_hash, expected_revision: revision };
    await assert.rejects(store.execute(c.action, {
      ...base, ...c.exact, ...c.altered,
      idempotency_key: c.action + "-altered",
    }, {}), (err) => err.code === "plan_operations_mismatch",
      c.action);
    const timeline = await store.execute("timeline_get",
      { project_id: pid }, {});
    assert.equal(timeline.revision, revision, c.action);
    const applied = await store.execute(c.action, {
      ...base, ...c.exact, idempotency_key: c.action + "-exact",
    }, {});
    revision = applied.revision;
  }
});

test("analyse rythme : kick synthétique 120 BPM détecté", () => {
  const sampleRate = 8000;
  const samples = new Float32Array(sampleRate * 4);
  for (let beat = 0; beat < 8; beat++) {
    const start = Math.floor(beat * 0.5 * sampleRate);
    for (let i = 0; i < 400; i++) {
      samples[start + i] = Math.sin(i / 8) * (1 - i / 400);
    }
  }
  const result = pwa.analyzeSamples(samples, sampleRate, {});
  assert.ok(Math.abs(result.bpm - 120) <= 6, `bpm=${result.bpm}`);
  assert.ok(result.accents.length >= 6);
  assert.ok(result.recommendations.cuts_s.length >= 6);
});
