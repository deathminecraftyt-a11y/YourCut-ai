/* YourCut PWA — écriture relais (AMV Solarus, 2026-12-28).
   Branche l'appareil web appairé sur le MCP Quantum unique :
   projets réels persistés (localStorage), médias déposés dans
   l'onglet (IndexedDB, jamais envoyés), approbations humaines
   plan/renforcées affichées dans la PWA, timeline coupe rythme,
   texte/effets/transitions, analyse musique locale, rendu MP4
   navigateur (MediaRecorder H.264/AAC quand le navigateur le
   supporte, refus typé honnête sinon — jamais un WebM déguisé).
   Aucun code tiers, budget 0. Les capacités annoncées sont
   exactement celles exécutées ci-dessous. */
(function (root, factory) {
  var api = factory();
  if (typeof module === "object" && module.exports) module.exports = api;
  root.YourCutPwaWrite = api;
})(typeof self !== "undefined" ? self : globalThis, function () {
  "use strict";

  var CAPABILITIES = [
    "project_list", "project_get", "timeline_get", "template_list",
    "mode_list", "mode_set", "project_unified_get",
    "clip_create", "clip_update", "clip_delete",
    "template_unified_list", "template_apply",
    "template_montage_create", "export_format_list",
    "project_create", "asset_deposit_list", "asset_import",
    "asset_list", "plan_preview", "timeline_apply_operations",
    "effect_add", "transition_set", "text_update",
    "captions_update", "color_update", "music_analyze",
    "render_create", "job_status", "preset_list"
  ];
  var ENHANCED = {
    project_create: 1, asset_import: 1, render_create: 1,
    clip_create: 1, clip_update: 1, clip_delete: 1,
    mode_set: 1, template_montage_create: 1
  };
  var PLAN_TOOLS = {
    timeline_apply_operations: 1, effect_add: 1,
    transition_set: 1, text_update: 1, captions_update: 1,
    color_update: 1
  };
  var MODES = [
    { id: "montage", name: "YourCut Montage", central: true },
    { id: "animation", name: "YourCut Animation" },
    { id: "sound", name: "YourCut Sound" },
    { id: "photo", name: "YourCut Photo & Design" },
    { id: "vfx", name: "YourCut VFX & 3D" },
    { id: "capcut", name: "YourCut CapCut" },
    { id: "motion", name: "YourCut Motion" }
  ];
  var PRESETS = [
    { preset_id: "yourcut-shorts", name_fr: "Shorts vertical",
      width: 1080, height: 1920, fps: 30, container: "mp4",
      video_codec: "h264", audio_codec: "aac" },
    { preset_id: "yourcut-youtube-1080p", name_fr: "YouTube 1080p",
      width: 1920, height: 1080, fps: 30, container: "mp4",
      video_codec: "h264", audio_codec: "aac" }
  ];
  var STORE_KEY = "yourcut-pwa-write-v1";

  function err(code, details) {
    var e = new Error(code);
    e.code = code;
    if (details) {
      Object.keys(details).forEach(function (k) { e[k] = details[k]; });
    }
    return e;
  }
  function canonical(value) {
    if (value === null || typeof value !== "object") {
      return JSON.stringify(value);
    }
    if (Array.isArray(value)) {
      return "[" + value.map(canonical).join(",") + "]";
    }
    return "{" + Object.keys(value).sort().map(function (k) {
      return JSON.stringify(k) + ":" + canonical(value[k]);
    }).join(",") + "}";
  }
  function clone(v) { return v == null ? v : JSON.parse(JSON.stringify(v)); }
  function isInt(v) { return Number.isInteger(v); }
  function reqStr(args, key) {
    if (typeof args[key] !== "string" || !args[key]) {
      throw err("invalid_argument");
    }
    return args[key];
  }
  function reqInt(args, key, min, max) {
    var v = args[key];
    if (!isInt(v) || v < min || v > max) throw err("invalid_argument");
    return v;
  }

  function emptyState() {
    return { projects: {}, deposits: {}, approvals: {}, plans: {},
             jobs: {}, idempotency: {} };
  }

  function createStore(deps) {
    deps = deps || {};
    var storage = deps.storage || null;
    var media = deps.media || null; /* {put,get,remove} async blobs */
    var now = deps.now || function () { return Date.now(); };
    var counter = 0;
    var randomId = deps.randomId || function (prefix) {
      counter += 1;
      var rand = "";
      if (typeof crypto !== "undefined" && crypto.getRandomValues) {
        var buf = new Uint8Array(9);
        crypto.getRandomValues(buf);
        rand = Array.prototype.map.call(buf, function (b) {
          return ("0" + b.toString(16)).slice(-2);
        }).join("");
      } else {
        rand = Math.random().toString(16).slice(2, 14);
      }
      return prefix + "_" + rand + counter.toString(36);
    };
    var sha256Hex = deps.sha256Hex || function (text) {
      if (typeof crypto !== "undefined" && crypto.subtle) {
        return crypto.subtle.digest("SHA-256",
          new TextEncoder().encode(text)).then(function (buf) {
          return Array.prototype.map.call(new Uint8Array(buf),
            function (b) { return ("0" + b.toString(16)).slice(-2); }
          ).join("");
        });
      }
      return Promise.reject(err("backend_error"));
    };
    var onChange = deps.onChange || function () {};
    var renderFn = deps.renderFn || null;
    var analyzeFn = deps.analyzeFn || null;
    var legacyExecute = deps.legacyExecute || null;

    var state = emptyState();
    if (storage) {
      try {
        var raw = storage.getItem(STORE_KEY);
        if (raw) {
          var parsed = JSON.parse(raw);
          if (parsed && typeof parsed === "object") {
            state = Object.assign(emptyState(), parsed);
          }
        }
      } catch (e) { state = emptyState(); }
    }
    function save() {
      if (storage) {
        try { storage.setItem(STORE_KEY, JSON.stringify(state)); }
        catch (e) { throw err("storage_full"); }
      }
      try { onChange(); } catch (e) { /* UI seule */ }
    }
    function projectOrThrow(id) {
      if (typeof id !== "string" || !id) throw err("invalid_argument");
      var p = state.projects[id];
      if (!p) throw err("project_not_found");
      return p;
    }
    function checkRevision(p, expected) {
      if (!isInt(expected) || expected !== p.revision) {
        throw err("revision_conflict");
      }
    }
    function summary(p) {
      return {
        project_id: p.id, name: p.name, width: p.width,
        height: p.height, fps_num: p.fps_num, fps_den: p.fps_den,
        language: p.language || "fr", revision: p.revision,
        duration_ms: timelineDurationMs(p),
        assets: p.assets.length, clips: p.timeline.clips.length,
        source: "yourcut-web"
      };
    }
    function timelineDurationMs(p) {
      var end = 0;
      p.timeline.clips.forEach(function (c) {
        end = Math.max(end, c.start_ms + c.duration_ms);
      });
      return end;
    }

    /* ---- opérations timeline (plan approuvé) ---- */
    function findClip(p, clipId) {
      var c = p.timeline.clips.filter(function (x) {
        return x.clip_id === clipId;
      })[0];
      if (!c) throw err("clip_not_found");
      return c;
    }
    function applyOperation(p, op) {
      if (!op || typeof op.op !== "string" ||
          !op.params || typeof op.params !== "object") {
        throw err("invalid_argument");
      }
      var q = op.params;
      var tl = p.timeline;
      switch (op.op) {
        case "clip.add": {
          var clipId = reqStr(q, "clip_id");
          if (tl.clips.some(function (c) { return c.clip_id === clipId; })) {
            throw err("invalid_argument");
          }
          var assetId = reqStr(q, "asset_id");
          var asset = p.assets.filter(function (a) {
            return a.asset_id === assetId;
          })[0];
          if (!asset) throw err("asset_not_found");
          var track = reqStr(q, "track_id");
          if (!/^[VA][1-9]$/.test(track)) throw err("invalid_argument");
          if (q.audio_only === true && track.charAt(0) !== "A") {
            throw err("audio_only_track_locked");
          }
          var start = reqInt(q, "start_ms", 0, 3600000);
          var dur = reqInt(q, "duration_ms", 1, 3600000);
          var srcIn = q.source_in_ms == null ? 0
            : reqInt(q, "source_in_ms", 0, 3600000);
          tl.clips.push({
            clip_id: clipId, asset_id: assetId, track_id: track,
            start_ms: start, duration_ms: dur, source_in_ms: srcIn,
            source_out_ms: q.source_out_ms == null ? srcIn + dur
              : reqInt(q, "source_out_ms", 0, 3600000),
            audio_only: q.audio_only === true,
            speed: typeof q.speed === "number" ? q.speed : 1,
            gain_db: typeof q.gain_db === "number" ? q.gain_db : 0,
            opacity: typeof q.opacity === "number" ? q.opacity : 1
          });
          return;
        }
        case "clip.split": {
          var c = findClip(p, reqStr(q, "clip_id"));
          var at = reqInt(q, "at_ms", 0, 3600000);
          var newId = reqStr(q, "new_clip_id");
          if (at <= c.start_ms || at >= c.start_ms + c.duration_ms) {
            throw err("invalid_argument");
          }
          if (tl.clips.some(function (x) { return x.clip_id === newId; })) {
            throw err("invalid_argument");
          }
          var offset = at - c.start_ms;
          var right = clone(c);
          right.clip_id = newId;
          right.start_ms = at;
          right.duration_ms = c.duration_ms - offset;
          right.source_in_ms = c.source_in_ms +
            Math.round(offset * (c.speed || 1));
          c.duration_ms = offset;
          c.source_out_ms = c.source_in_ms +
            Math.round(offset * (c.speed || 1));
          tl.clips.push(right);
          tl.effects.forEach(function (e) {
            if (e.clip_id === c.clip_id && e.at_ms != null &&
                e.at_ms >= at) e.clip_id = newId;
          });
          return;
        }
        case "clip.trim": {
          var tc = findClip(p, reqStr(q, "clip_id"));
          if (q.start_ms != null) tc.start_ms = reqInt(q, "start_ms", 0, 3600000);
          if (q.duration_ms != null) tc.duration_ms = reqInt(q, "duration_ms", 1, 3600000);
          if (q.source_in_ms != null) tc.source_in_ms = reqInt(q, "source_in_ms", 0, 3600000);
          if (q.source_out_ms != null) tc.source_out_ms = reqInt(q, "source_out_ms", 0, 3600000);
          return;
        }
        case "clip.move": {
          var mc = findClip(p, reqStr(q, "clip_id"));
          if (q.track_id != null) {
            if (!/^[VA][1-9]$/.test(q.track_id)) throw err("invalid_argument");
            if (mc.audio_only && q.track_id.charAt(0) !== "A") {
              throw err("audio_only_track_locked");
            }
            mc.track_id = q.track_id;
          }
          mc.start_ms = reqInt(q, "start_ms", 0, 3600000);
          return;
        }
        case "clip.remove": {
          var rc = findClip(p, reqStr(q, "clip_id"));
          tl.clips = tl.clips.filter(function (x) { return x !== rc; });
          tl.effects = tl.effects.filter(function (e) {
            return e.clip_id !== rc.clip_id;
          });
          tl.transitions = tl.transitions.filter(function (t) {
            return t.clip_id !== rc.clip_id &&
              t.next_clip_id !== rc.clip_id;
          });
          return;
        }
        case "clip.duplicate": {
          var dc = findClip(p, reqStr(q, "clip_id"));
          var dup = clone(dc);
          dup.clip_id = reqStr(q, "new_clip_id");
          dup.start_ms = q.start_ms == null
            ? dc.start_ms + dc.duration_ms
            : reqInt(q, "start_ms", 0, 3600000);
          tl.clips.push(dup);
          return;
        }
        case "clip.set_speed": {
          var sc = findClip(p, reqStr(q, "clip_id"));
          var speed = q.speed;
          if (typeof speed !== "number" || speed < 0.125 || speed > 8) {
            throw err("invalid_argument");
          }
          sc.speed = speed;
          return;
        }
        case "clip.gain": {
          var gc = findClip(p, reqStr(q, "clip_id"));
          if (typeof q.gain_db !== "number" ||
              q.gain_db < -60 || q.gain_db > 24) {
            throw err("invalid_argument");
          }
          gc.gain_db = q.gain_db;
          return;
        }
        case "clip.snap": {
          var nc = findClip(p, reqStr(q, "clip_id"));
          var threshold = q.threshold_ms == null ? 250
            : reqInt(q, "threshold_ms", 1, 5000);
          var targets = tl.markers.map(function (m) { return m.at_ms; });
          tl.clips.forEach(function (x) {
            if (x !== nc) {
              targets.push(x.start_ms, x.start_ms + x.duration_ms);
            }
          });
          var best = null;
          targets.forEach(function (t) {
            var d = Math.abs(t - nc.start_ms);
            if (d > 0 && d <= threshold &&
                (best === null || d < Math.abs(best - nc.start_ms))) {
              best = t;
            }
          });
          if (best === null) throw err("snap_no_target");
          nc.start_ms = best;
          return;
        }
        case "marker.set": {
          var mid = reqStr(q, "marker_id");
          var marker = {
            marker_id: mid,
            at_ms: reqInt(q, "at_ms", 0, 3600000),
            kind: ["note", "chapter", "sync"].indexOf(q.kind) !== -1
              ? q.kind : "sync",
            color: typeof q.color === "string" ? q.color : "violet",
            comment: typeof q.comment === "string"
              ? q.comment.slice(0, 200) : ""
          };
          tl.markers = tl.markers.filter(function (m) {
            return m.marker_id !== mid;
          });
          tl.markers.push(marker);
          tl.markers.sort(function (a, b) { return a.at_ms - b.at_ms; });
          return;
        }
        case "marker.remove": {
          var rmid = reqStr(q, "marker_id");
          tl.markers = tl.markers.filter(function (m) {
            return m.marker_id !== rmid;
          });
          return;
        }
        case "transition.set": {
          var tid = reqStr(q, "transition_id");
          var kinds = ["cut", "crossfade", "fade_to_black",
            "fade_to_white", "dip_to_color", "wipe", "slide", "zoom"];
          if (kinds.indexOf(q.transition_kind) === -1) {
            throw err("invalid_argument");
          }
          findClip(p, reqStr(q, "clip_id"));
          findClip(p, reqStr(q, "next_clip_id"));
          var tr = {
            transition_id: tid, clip_id: q.clip_id,
            next_clip_id: q.next_clip_id,
            transition_kind: q.transition_kind,
            duration_ms: reqInt(q, "duration_ms", 0, 10000),
            direction: typeof q.direction === "string" ? q.direction : null,
            color: typeof q.color === "string" ? q.color : null
          };
          tl.transitions = tl.transitions.filter(function (t) {
            return t.transition_id !== tid;
          });
          tl.transitions.push(tr);
          return;
        }
        case "transition.remove": {
          var trid = reqStr(q, "transition_id");
          tl.transitions = tl.transitions.filter(function (t) {
            return t.transition_id !== trid;
          });
          return;
        }
        case "effect.add": {
          findClip(p, reqStr(q, "clip_id"));
          var eid = reqStr(q, "effect_id");
          var fx = clone(q);
          if (typeof fx.intensity !== "number" ||
              fx.intensity < 0 || fx.intensity > 1) {
            throw err("invalid_argument");
          }
          tl.effects = tl.effects.filter(function (e) {
            return e.effect_id !== eid;
          });
          tl.effects.push(fx);
          return;
        }
        case "effect.remove": {
          var reid = reqStr(q, "effect_id");
          tl.effects = tl.effects.filter(function (e) {
            return e.effect_id !== reid;
          });
          return;
        }
        case "color.edit": {
          findClip(p, reqStr(q, "clip_id"));
          var cid2 = reqStr(q, "effect_id");
          var col = clone(q);
          col.effect_kind = "color";
          tl.effects = tl.effects.filter(function (e) {
            return e.effect_id !== cid2;
          });
          tl.effects.push(col);
          return;
        }
        case "text.set": {
          var txid = reqStr(q, "text_id");
          var text = {
            text_id: txid,
            track_id: typeof q.track_id === "string" ? q.track_id : "V2",
            start_ms: reqInt(q, "start_ms", 0, 3600000),
            end_ms: reqInt(q, "end_ms", 0, 3600000),
            text: reqStr(q, "text").slice(0, 500),
            template_id: q.template_id || null,
            position: q.position || "center",
            reveal: q.reveal || null,
            style: clone(q.style || {})
          };
          if (text.end_ms <= text.start_ms) throw err("invalid_argument");
          ["font_size_px", "text_color", "opacity"].forEach(function (k) {
            if (q[k] != null) text.style[k] = q[k];
          });
          tl.texts = tl.texts.filter(function (t) {
            return t.text_id !== txid;
          });
          tl.texts.push(text);
          return;
        }
        case "text.remove": {
          var rtx = reqStr(q, "text_id");
          tl.texts = tl.texts.filter(function (t) {
            return t.text_id !== rtx;
          });
          return;
        }
        case "caption.set": {
          var capId = reqStr(q, "caption_id");
          var cap = {
            caption_id: capId,
            start_ms: reqInt(q, "start_ms", 0, 3600000),
            end_ms: reqInt(q, "end_ms", 0, 3600000),
            text: reqStr(q, "text").slice(0, 500),
            style_preset: q.style_preset || "shorts-quantum",
            position: q.position || "bottom",
            font_size_px: q.font_size_px || null,
            text_color: q.text_color || null
          };
          if (cap.end_ms <= cap.start_ms) throw err("invalid_argument");
          tl.captions = tl.captions.filter(function (c) {
            return c.caption_id !== capId;
          });
          tl.captions.push(cap);
          tl.captions.sort(function (a, b) {
            return a.start_ms - b.start_ms;
          });
          return;
        }
        case "caption.remove": {
          var rcap = reqStr(q, "caption_id");
          tl.captions = tl.captions.filter(function (c) {
            return c.caption_id !== rcap;
          });
          return;
        }
        default:
          throw err("invalid_argument");
      }
    }
    function applyOperations(p, operations) {
      if (!Array.isArray(operations) || !operations.length ||
          operations.length > 1000) {
        throw err("invalid_argument");
      }
      var work = clone(p);
      operations.forEach(function (op) { applyOperation(work, op); });
      work.revision = p.revision + 1;
      state.projects[p.id] = work;
      return work;
    }

    /* ---- approbations humaines dans l'onglet ---- */
    function fingerprint(action, args) {
      var clean = clone(args);
      delete clean.approval_request_id;
      return sha256Hex(action + "\n" + canonical(clean));
    }
    function summaryFr(action, args) {
      var names = {
        project_create: "Créer le projet « " + (args.name || "") +
          " » " + (args.width || 1920) + "x" + (args.height || 1080),
        asset_import: "Importer un média déposé dans le projet",
        render_create: "Exporter la vidéo MP4 (" +
          (args.preset_id || "") + ")",
        clip_create: "Ajouter un élément au Montage",
        mode_set: "Changer de mode YourCut"
      };
      return names[action] || action;
    }
    function requireEnhanced(action, args) {
      return fingerprint(action, args).then(function (fp) {
        var id = args.approval_request_id;
        if (!id) {
          var reqId = randomId("req");
          state.approvals[reqId] = {
            approval_request_id: reqId, action: action,
            fingerprint: fp, status: "pending",
            summary_fr: summaryFr(action, args),
            created_at: now(), expires_at: now() + 600000
          };
          save();
          throw err("approval_required", {
            approval_request_id: reqId, action: action,
            approval_level: "enhanced"
          });
        }
        var rec = state.approvals[id];
        if (!rec || rec.action !== action || rec.fingerprint !== fp) {
          throw err("approval_not_found");
        }
        if (now() > rec.expires_at) {
          delete state.approvals[id]; save();
          throw err("plan_expired");
        }
        if (rec.status === "rejected") {
          delete state.approvals[id]; save();
          throw err("plan_rejected");
        }
        if (rec.status !== "approved") {
          throw err("approval_required", {
            approval_request_id: id, action: action,
            approval_level: "enhanced"
          });
        }
        delete state.approvals[id];
        save();
      });
    }
    function requirePlan(args) {
      var plan = state.plans[args.plan_id];
      if (!plan) throw err("plan_not_found");
      if (plan.plan_hash !== args.plan_hash) throw err("plan_hash_mismatch");
      if (now() > plan.expires_at) {
        delete state.plans[args.plan_id]; save();
        throw err("plan_expired");
      }
      if (plan.status === "rejected") {
        delete state.plans[args.plan_id]; save();
        throw err("plan_rejected");
      }
      if (plan.status !== "approved") {
        throw err("approval_required", {
          approval_request_id: args.plan_id,
          action: "timeline_apply_operations", approval_level: "plan"
        });
      }
      return plan;
    }
    function consumePlan(plan) {
      delete state.plans[plan.plan_id];
    }
    function idempotent(action, args, run) {
      var key = args.idempotency_key;
      if (typeof key !== "string" || !key) throw err("invalid_argument");
      return fingerprint(action, args).then(function (fp) {
        var slot = action + ":" + key;
        var prior = state.idempotency[slot];
        if (prior) {
          if (prior.fingerprint !== fp) {
            throw err("idempotency_conflict");
          }
          var replay = clone(prior.result);
          replay.replayed = true;
          return replay;
        }
        return Promise.resolve(run()).then(function (result) {
          state.idempotency[slot] = { fingerprint: fp,
            result: clone(result), stored_at: now() };
          save();
          return result;
        });
      });
    }

    /* ---- lectures ---- */
    function timelineView(p) {
      var tracks = {};
      p.timeline.clips.forEach(function (c) {
        if (!tracks[c.track_id]) {
          tracks[c.track_id] = { track_id: c.track_id,
            kind: c.track_id.charAt(0) === "A" ? "audio" : "video",
            clips: [] };
        }
        tracks[c.track_id].clips.push(clone(c));
      });
      return {
        project_id: p.id, name: p.name, revision: p.revision,
        width: p.width, height: p.height,
        duration_ms: timelineDurationMs(p),
        tracks: Object.keys(tracks).sort().map(function (k) {
          tracks[k].clips.sort(function (a, b) {
            return a.start_ms - b.start_ms;
          });
          return tracks[k];
        }),
        transitions: clone(p.timeline.transitions),
        effects: clone(p.timeline.effects),
        texts: clone(p.timeline.texts),
        captions: clone(p.timeline.captions),
        markers: clone(p.timeline.markers),
        source: "yourcut-web"
      };
    }

    function execute(action, args, data) {
      args = args && typeof args === "object" ? args : {};
      return Promise.resolve().then(function () {
        switch (action) {
          case "project_list": {
            var real = Object.keys(state.projects).map(function (id) {
              return summary(state.projects[id]);
            });
            var demo = [];
            if (legacyExecute) {
              try {
                demo = legacyExecute("project_list", {}, data).projects || [];
              } catch (e) { demo = []; }
            }
            var limit = isInt(args.limit) && args.limit > 0
              ? args.limit : 100;
            var all = real.concat(demo);
            return { projects: all.slice(0, limit), total: all.length,
              limit: limit, truncated: all.length > limit,
              source: "yourcut-web" };
          }
          case "project_get": {
            var p = state.projects[args.project_id];
            if (p) {
              var out = summary(p);
              out.assets = clone(p.assets);
              out.active_mode = p.active_mode;
              return out;
            }
            if (legacyExecute) return legacyExecute(action, args, data);
            throw err("project_not_found");
          }
          case "timeline_get": {
            var tp = state.projects[args.project_id];
            if (tp) return timelineView(tp);
            if (legacyExecute) return legacyExecute(action, args, data);
            throw err("project_not_found");
          }
          case "template_list":
            if (legacyExecute) return legacyExecute(action, args, data);
            return { templates: [], total: 0, source: "yourcut-web" };
          case "mode_list":
            return { modes: clone(MODES),
              active_mode: args.project_id &&
                state.projects[args.project_id]
                ? state.projects[args.project_id].active_mode
                : "montage",
              total: MODES.length, source: "yourcut-web" };
          case "template_unified_list": {
            var templates = (data && data.unifiedTemplates) || [];
            var filtered = args.mode
              ? templates.filter(function (t) { return t.mode === args.mode; })
              : templates;
            return { templates: clone(filtered),
              total: filtered.length, source: "yourcut-web" };
          }
          case "export_format_list":
            return {
              formats: [
                { format: "mp4", container: "mp4", video_codec: "h264",
                  audio_codec: "aac",
                  note_fr: "Export MP4 navigateur (MediaRecorder), " +
                    "refus typé si le navigateur ne le supporte pas" },
                { format: "webm", container: "webm" },
                { format: "png", container: "png" },
                { format: "srt", container: "srt" },
                { format: "vtt", container: "vtt" },
                { format: "json projet", container: "json" }
              ],
              presets: clone(PRESETS), source: "yourcut-web"
            };
          case "preset_list":
            return { presets: clone(PRESETS), total: PRESETS.length,
              source: "yourcut-web" };
          case "project_unified_get": {
            var up = args.project_id
              ? projectOrThrow(args.project_id)
              : Object.keys(state.projects).map(function (id) {
                  return state.projects[id];
                })[0];
            if (!up) throw err("project_not_found");
            return { project: {
              id: up.id, name: up.name, activeMode: up.active_mode,
              width: up.width, height: up.height,
              revision: up.revision,
              clips: clone(up.unified_clips || [])
            }, source: "yourcut-web" };
          }
          case "asset_deposit_list": {
            var deposits = Object.keys(state.deposits).map(function (id) {
              return clone(state.deposits[id]);
            });
            return { deposits: deposits, total: deposits.length,
              note_fr: "Médias déposés dans l'onglet YourCut " +
                "(bouton Importer clips/musique), prêts pour " +
                "asset_import avec asset_id/kind/sha256 exacts.",
              source: "yourcut-web" };
          }
          case "asset_list": {
            var ap = projectOrThrow(args.project_id);
            var assets = ap.assets.filter(function (a) {
              return !args.kind || a.kind === args.kind;
            });
            return { assets: clone(assets), total: assets.length,
              project_id: ap.id, revision: ap.revision,
              source: "yourcut-web" };
          }
          case "job_status": {
            var job = state.jobs[reqStr(args, "job_id")];
            if (!job) throw err("job_not_found");
            return clone(job);
          }
          case "template_apply": {
            var tpl = ((data && data.unifiedTemplates) || []).filter(
              function (t) { return t.id === args.template_id; })[0];
            if (!tpl) throw err("template_not_found");
            return { template: clone(tpl),
              draft: { title: tpl.name,
                text: args.text == null ? tpl.text : args.text,
                duration: args.duration == null
                  ? (tpl.params && tpl.params.duration) : args.duration,
                params: Object.assign({}, tpl.params, args.params || {}),
                sourceMode: tpl.mode },
              saved: false, source: "yourcut-web" };
          }
          default:
            break;
        }
        if (ENHANCED[action]) {
          return requireEnhanced(action, args).then(function () {
            return executeWrite(action, args, data);
          });
        }
        if (PLAN_TOOLS[action]) return executePlanTool(action, args);
        if (action === "plan_preview") return planPreview(args);
        if (action === "music_analyze") return musicAnalyze(args);
        /* clip_update/clip_delete/template_montage_create :
           approbation renforcée via ENHANCED ci-dessus. */
        throw err("unsupported_action");
      });
    }

    function planPreview(args) {
      var p = projectOrThrow(args.project_id);
      checkRevision(p, args.expected_revision);
      if (!Array.isArray(args.operations) || !args.operations.length ||
          args.operations.length > 1000) {
        throw err("invalid_argument");
      }
      /* Validation réelle sur copie : un plan invalide est refusé
         avant approbation, jamais appliqué à moitié. */
      var work = clone(p);
      args.operations.forEach(function (op) { applyOperation(work, op); });
      return sha256Hex(canonical({
        project_id: p.id, revision: p.revision,
        operations: args.operations
      })).then(function (hash) {
        var planId = randomId("plan");
        state.plans[planId] = {
          plan_id: planId, plan_hash: "sha256:" + hash,
          project_id: p.id, revision: p.revision,
          operations: clone(args.operations), status: "pending",
          summary_fr: typeof args.summary_fr === "string"
            ? args.summary_fr.slice(0, 300)
            : args.operations.length + " opération(s) timeline",
          created_at: now(), expires_at: now() + 600000
        };
        save();
        return {
          plan_id: planId, plan_hash: "sha256:" + hash,
          project_id: p.id, revision: p.revision,
          operations: args.operations.length,
          status: "pending_approval",
          note_fr: "Plan déposé dans l'onglet YourCut : " +
            "l'utilisateur approuve, puis réappeler " +
            "timeline_apply_operations avec les mêmes opérations, " +
            "plan_id et plan_hash.",
          source: "yourcut-web"
        };
      });
    }

    function executePlanTool(action, args) {
      var p = projectOrThrow(args.project_id);
      checkRevision(p, args.expected_revision);
      var plan = requirePlan(args);
      if (plan.project_id !== p.id) throw err("plan_not_found");
      return idempotent(action, args, function () {
        var operations;
        if (action === "timeline_apply_operations") {
          if (canonical(args.operations) !==
              canonical(plan.operations)) {
            throw err("plan_operations_mismatch");
          }
          operations = args.operations;
        } else if (action === "effect_add") {
          var fx = clone(args);
          ["project_id", "plan_id", "plan_hash", "expected_revision",
           "idempotency_key"].forEach(function (k) { delete fx[k]; });
          operations = [{ op: "effect.add", params: fx }];
        } else if (action === "color_update") {
          var col = clone(args);
          ["project_id", "plan_id", "plan_hash", "expected_revision",
           "idempotency_key"].forEach(function (k) { delete col[k]; });
          operations = [{ op: "color.edit", params: col }];
        } else if (action === "transition_set") {
          operations = [{ op: "transition.set", params: {
            transition_id: args.transition_id, clip_id: args.clip_id,
            next_clip_id: args.next_clip_id,
            transition_kind: args.transition_kind,
            duration_ms: args.duration_ms, direction: args.direction,
            color: args.color } }];
        } else if (action === "text_update") {
          operations = [args.action === "remove"
            ? { op: "text.remove", params: { text_id: args.text_id } }
            : { op: "text.set", params: clone(args) }];
          if (operations[0].op === "text.set") {
            ["project_id", "action", "plan_id", "plan_hash",
             "expected_revision", "idempotency_key"].forEach(
              function (k) { delete operations[0].params[k]; });
          }
        } else if (action === "captions_update") {
          operations = [args.action === "remove"
            ? { op: "caption.remove",
                params: { caption_id: args.caption_id } }
            : { op: "caption.set", params: clone(args) }];
          if (operations[0].op === "caption.set") {
            ["project_id", "action", "plan_id", "plan_hash",
             "expected_revision", "idempotency_key"].forEach(
              function (k) { delete operations[0].params[k]; });
          }
        }
        /* Sécurité approbation : l'opération construite depuis les
           paramètres reçus doit être exactement celle du plan
           approuvé par l'humain, pour les 5 outils plan comme pour
           timeline_apply_operations. Sinon refus typé, plan non
           consommé, rien appliqué. On applique ensuite les
           opérations du plan lui-même, jamais une variante. */
        operations = clone(operations);
        if (canonical(operations) !== canonical(plan.operations)) {
          throw err("plan_operations_mismatch");
        }
        var updated = applyOperations(p, clone(plan.operations));
        consumePlan(plan);
        save();
        return { project_id: p.id, revision: updated.revision,
          applied: operations.length, status: "done",
          source: "yourcut-web" };
      });
    }

    function executeWrite(action, args, data) {
      if (action === "project_create") {
        if (args.expected_revision !== 0) throw err("revision_conflict");
        return idempotent(action, args, function () {
          var id = randomId("yc");
          var p = {
            id: id, name: reqStr(args, "name").slice(0, 120),
            width: args.width == null ? 1920
              : reqInt(args, "width", 16, 7680),
            height: args.height == null ? 1080
              : reqInt(args, "height", 16, 7680),
            fps_num: args.fps_num == null ? 30
              : reqInt(args, "fps_num", 1, 240),
            fps_den: args.fps_den == null ? 1
              : reqInt(args, "fps_den", 1, 240),
            language: args.language || "fr",
            revision: 1, active_mode: "montage",
            assets: [], unified_clips: [],
            timeline: { clips: [], transitions: [], effects: [],
              texts: [], captions: [], markers: [] },
            created_at: now()
          };
          state.projects[id] = p;
          save();
          return summary(p);
        });
      }
      if (action === "asset_import") {
        var p = projectOrThrow(args.project_id);
        checkRevision(p, args.expected_revision);
        return idempotent(action, args, function () {
          var items = Array.isArray(args.assets) && args.assets.length
            ? args.assets
            : [{ asset_id: args.asset_id, kind: args.kind,
                 sha256: args.sha256, audio_only: args.audio_only }];
          var imported = items.map(function (item) {
            var dep = state.deposits[item.asset_id];
            if (!dep) throw err("asset_not_deposited");
            if (dep.sha256 !== item.sha256 || dep.kind !== item.kind) {
              throw err("asset_hash_mismatch");
            }
            var existing = p.assets.filter(function (a) {
              return a.asset_id === item.asset_id;
            })[0];
            if (existing) return existing;
            var asset = {
              asset_id: dep.asset_id, kind: dep.kind,
              sha256: dep.sha256, name: dep.name, mime: dep.mime,
              size: dep.size, duration_ms: dep.duration_ms,
              width: dep.width, height: dep.height,
              audio_only: item.audio_only === true ||
                dep.kind === "audio",
              imported_at: now()
            };
            p.assets.push(asset);
            return asset;
          });
          save();
          return { project_id: p.id, revision: p.revision,
            imported: clone(imported), total: imported.length,
            source: "yourcut-web" };
        });
      }
      if (action === "mode_set") {
        var mp = args.project_id
          ? projectOrThrow(args.project_id)
          : Object.keys(state.projects).map(function (id) {
              return state.projects[id];
            })[0];
        if (!mp) throw err("project_not_found");
        var mode = args.mode || args.active_mode;
        if (MODES.map(function (m) { return m.id; }).indexOf(mode) === -1) {
          throw err("invalid_argument");
        }
        mp.active_mode = mode;
        save();
        return { project_id: mp.id, active_mode: mode,
          source: "yourcut-web" };
      }
      if (action === "clip_create" || action === "clip_update" ||
          action === "clip_delete" ||
          action === "template_montage_create") {
        return executeUnified(action, args, data);
      }
      if (action === "render_create") {
        var rp = projectOrThrow(args.project_id);
        checkRevision(rp, args.expected_revision);
        return idempotent(action, args, function () {
          var preset = PRESETS.filter(function (x) {
            return x.preset_id === args.preset_id;
          })[0];
          if (!preset) throw err("preset_not_found");
          if (!rp.timeline.clips.length) throw err("timeline_empty");
          var jobId = randomId("job");
          var job = {
            job_id: jobId, project_id: rp.id,
            preset_id: preset.preset_id, status: "running",
            progress: 0, created_at: now(),
            watermark_text: typeof args.watermark_text === "string"
              ? args.watermark_text.slice(0, 40) : "Nlox Animation",
            width: args.width || preset.width,
            height: args.height || preset.height,
            source: "yourcut-web"
          };
          state.jobs[jobId] = job;
          save();
          if (!renderFn) {
            job.status = "failed";
            job.error = { code: "render_unavailable" };
            save();
            return clone(job);
          }
          Promise.resolve(renderFn(clone(rp), {
            job_id: jobId,
            width: job.width, height: job.height,
            fps: preset.fps, watermark_text: job.watermark_text,
            media: media,
            onProgress: function (progress) {
              job.progress = progress;
              save();
            }
          })).then(function (result) {
            job.status = "done";
            job.progress = 1;
            job.artifact_id = jobId;
            job.sha256 = result.sha256 || null;
            job.size = result.size || null;
            job.duration_ms = result.duration_ms || null;
            job.width = result.width || job.width;
            job.height = result.height || job.height;
            job.container = "mp4";
            job.download_hint_fr = "MP4 prêt dans l'onglet " +
              "YourCut, section Exports (bouton Télécharger).";
            save();
          }).catch(function (e) {
            job.status = "failed";
            job.error = { code: (e && e.code) || "render_failed" };
            save();
          });
          return clone(job);
        });
      }
      throw err("unsupported_action");
    }

    function executeUnified(action, args, data) {
      var p = args.project_id
        ? projectOrThrow(args.project_id)
        : Object.keys(state.projects).map(function (id) {
            return state.projects[id];
          })[0];
      if (!p) throw err("project_not_found");
      if (!Array.isArray(p.unified_clips)) p.unified_clips = [];
      if (action === "clip_create") {
        var clip = {
          id: args.id || randomId("clip"),
          type: args.type || "element",
          title: args.title || "Élément",
          text: args.text || "",
          start: typeof args.start === "number" ? args.start : 0,
          duration: typeof args.duration === "number"
            ? args.duration : 3,
          track: args.track || "V2",
          sourceMode: args.sourceMode || args.source_mode ||
            p.active_mode,
          params: clone(args.params || {})
        };
        p.unified_clips.push(clip);
        save();
        return { project_id: p.id, clip: clone(clip),
          source: "yourcut-web" };
      }
      if (action === "clip_update") {
        var target = p.unified_clips.filter(function (c) {
          return c.id === args.id;
        })[0];
        if (!target) throw err("clip_not_found");
        ["title", "text", "start", "duration", "track"].forEach(
          function (k) { if (args[k] != null) target[k] = args[k]; });
        if (args.params) {
          target.params = Object.assign({}, target.params, args.params);
        }
        save();
        return { project_id: p.id, clip: clone(target),
          source: "yourcut-web" };
      }
      if (action === "clip_delete") {
        var before = p.unified_clips.length;
        p.unified_clips = p.unified_clips.filter(function (c) {
          return c.id !== args.id;
        });
        save();
        return { project_id: p.id,
          deleted: before - p.unified_clips.length,
          source: "yourcut-web" };
      }
      if (action === "template_montage_create") {
        return execute("template_apply", args, data).then(function (r) {
          var clip2 = {
            id: randomId("clip"), type: "template",
            title: r.draft.title, text: r.draft.text,
            start: 0, duration: r.draft.duration || 3, track: "V2",
            sourceMode: r.draft.sourceMode, params: r.draft.params
          };
          p.unified_clips.push(clip2);
          save();
          return { project_id: p.id, template: r.template,
            clip: clone(clip2), source: "yourcut-web" };
        });
      }
      throw err("unsupported_action");
    }

    function musicAnalyze(args) {
      var assetId = args.asset_id;
      if (args.file && !assetId) throw err("asset_not_deposited");
      if (!assetId) throw err("invalid_argument");
      var dep = state.deposits[assetId];
      if (!dep) {
        var found = null;
        Object.keys(state.projects).forEach(function (id) {
          state.projects[id].assets.forEach(function (a) {
            if (a.asset_id === assetId) found = a;
          });
        });
        if (!found) throw err("asset_not_found");
      }
      if (!analyzeFn) throw err("analysis_unavailable");
      return Promise.resolve(analyzeFn(assetId, media, args))
        .then(function (result) {
          result.asset_id = assetId;
          result.source = "yourcut-web";
          return result;
        });
    }

    return {
      execute: execute,
      capabilities: CAPABILITIES.slice(),
      registerDeposit: function (deposit) {
        state.deposits[deposit.asset_id] = clone(deposit);
        save();
        return clone(deposit);
      },
      listDeposits: function () {
        return Object.keys(state.deposits).map(function (id) {
          return clone(state.deposits[id]);
        });
      },
      listPending: function () {
        var pending = [];
        Object.keys(state.approvals).forEach(function (id) {
          var a = state.approvals[id];
          if (a.status === "pending" && now() <= a.expires_at) {
            pending.push({ id: id, kind: "enhanced",
              summary_fr: a.summary_fr });
          }
        });
        Object.keys(state.plans).forEach(function (id) {
          var plan = state.plans[id];
          if (plan.status === "pending" && now() <= plan.expires_at) {
            pending.push({ id: id, kind: "plan",
              summary_fr: plan.summary_fr });
          }
        });
        return pending;
      },
      decide: function (id, approved) {
        if (state.approvals[id]) {
          state.approvals[id].status = approved ? "approved" : "rejected";
        } else if (state.plans[id]) {
          state.plans[id].status = approved ? "approved" : "rejected";
        } else {
          return false;
        }
        save();
        return true;
      },
      listJobs: function () {
        return Object.keys(state.jobs).map(function (id) {
          return clone(state.jobs[id]);
        }).sort(function (a, b) { return b.created_at - a.created_at; });
      },
      _state: function () { return clone(state); }
    };
  }

  /* ---- analyse rythme (échantillons mono) ---- */
  function analyzeSamples(samples, sampleRate, opts) {
    opts = opts || {};
    var hop = Math.max(64, Math.floor(sampleRate * 0.01));
    var frames = Math.floor(samples.length / hop);
    var energy = new Float32Array(frames);
    for (var i = 0; i < frames; i++) {
      var sum = 0;
      for (var j = 0; j < hop; j++) {
        var v = samples[i * hop + j] || 0;
        sum += v * v;
      }
      energy[i] = Math.sqrt(sum / hop);
    }
    var onset = new Float32Array(frames);
    var maxOnset = 0;
    for (var k = 1; k < frames; k++) {
      onset[k] = Math.max(0, energy[k] - energy[k - 1]);
      if (onset[k] > maxOnset) maxOnset = onset[k];
    }
    var durationS = samples.length / sampleRate;
    var accents = [];
    var minGap = 18; /* 180 ms */
    var last = -minGap;
    for (var m = 1; m < frames - 1; m++) {
      if (onset[m] > maxOnset * 0.25 && onset[m] >= onset[m - 1] &&
          onset[m] >= onset[m + 1] && m - last >= minGap) {
        accents.push({ t: Math.round(m * hop / sampleRate * 1000) / 1000,
          force: Math.round(onset[m] / (maxOnset || 1) * 1000) / 1000 });
        last = m;
      }
    }
    /* BPM par autocorrélation de l'enveloppe d'attaque, 60–180. */
    var bestLag = 50, bestScore = -1;
    for (var lag = 33; lag <= 100; lag++) {
      var score = 0;
      for (var n = lag; n < frames; n++) score += onset[n] * onset[n - lag];
      if (score > bestScore) { bestScore = score; bestLag = lag; }
    }
    var beatS = bestLag * hop / sampleRate;
    var bpm = Math.round(60 / beatS * 10) / 10;
    var first = accents.length ? accents[0].t : 0;
    var beats = [];
    for (var t = first; t < durationS; t += beatS) {
      beats.push(Math.round(t * 1000) / 1000);
    }
    var strong = accents.filter(function (a) { return a.force >= 0.35; });
    return {
      bpm: bpm, duration_s: Math.round(durationS * 1000) / 1000,
      beats_s: beats,
      downbeats_s: beats.filter(function (_, idx) { return idx % 4 === 0; }),
      accents: accents.slice(0, opts.max_accents || 64),
      recommendations: {
        cuts_s: strong.map(function (a) { return a.t; }),
        shakes: accents.filter(function (a) { return a.force >= 0.75; })
          .map(function (a) { return { t: a.t, force: a.force }; })
      },
      method: "yourcut-web-onset-autocorrelation"
    };
  }

  /* ---- navigateur : IndexedDB médias ---- */
  function createIndexedDbMedia() {
    function open() {
      return new Promise(function (resolve, reject) {
        var req = indexedDB.open("yourcut-pwa-media", 1);
        req.onupgradeneeded = function () {
          req.result.createObjectStore("blobs");
        };
        req.onsuccess = function () { resolve(req.result); };
        req.onerror = function () { reject(err("storage_unavailable")); };
      });
    }
    function tx(mode, run) {
      return open().then(function (db) {
        return new Promise(function (resolve, reject) {
          var t = db.transaction("blobs", mode);
          var req = run(t.objectStore("blobs"));
          req.onsuccess = function () { resolve(req.result); };
          req.onerror = function () { reject(err("storage_unavailable")); };
          t.oncomplete = function () { db.close(); };
        });
      });
    }
    return {
      put: function (id, blob) {
        return tx("readwrite", function (s) { return s.put(blob, id); });
      },
      get: function (id) {
        return tx("readonly", function (s) { return s.get(id); });
      },
      remove: function (id) {
        return tx("readwrite", function (s) { return s.delete(id); });
      }
    };
  }

  function sha256OfBlob(blob) {
    return blob.arrayBuffer().then(function (buf) {
      return crypto.subtle.digest("SHA-256", buf);
    }).then(function (digest) {
      return Array.prototype.map.call(new Uint8Array(digest),
        function (b) { return ("0" + b.toString(16)).slice(-2); }).join("");
    });
  }

  function probeMedia(file, kind) {
    return new Promise(function (resolve) {
      var url = URL.createObjectURL(file);
      var el = document.createElement(kind === "audio" ? "audio" : "video");
      el.preload = "metadata";
      el.onloadedmetadata = function () {
        resolve({ duration_ms: Math.round((el.duration || 0) * 1000),
          width: el.videoWidth || null, height: el.videoHeight || null });
        URL.revokeObjectURL(url);
      };
      el.onerror = function () {
        resolve({ duration_ms: null, width: null, height: null });
        URL.revokeObjectURL(url);
      };
      el.src = url;
    });
  }

  function depositFile(store, media, file) {
    var kind = file.type.indexOf("video/") === 0 ? "video"
      : file.type.indexOf("audio/") === 0 ? "audio"
      : file.type.indexOf("image/") === 0 ? "image" : null;
    if (!kind) return Promise.reject(err("invalid_argument"));
    return Promise.all([sha256OfBlob(file), probeMedia(file, kind)])
      .then(function (parts) {
        var assetId = "asset_" + parts[0].slice(0, 24);
        return media.put(assetId, file).then(function () {
          return store.registerDeposit({
            asset_id: assetId, kind: kind, sha256: parts[0],
            name: file.name, mime: file.type, size: file.size,
            duration_ms: parts[1].duration_ms,
            width: parts[1].width, height: parts[1].height
          });
        });
      });
  }

  function analyzeAssetBrowser(assetId, media) {
    return media.get(assetId).then(function (blob) {
      if (!blob) throw err("asset_not_found");
      return blob.arrayBuffer();
    }).then(function (buf) {
      var Ctx = window.AudioContext || window.webkitAudioContext;
      var ctx = new Ctx();
      return ctx.decodeAudioData(buf).then(function (audio) {
        var mono = audio.getChannelData(0);
        var result = analyzeSamples(mono, audio.sampleRate, {});
        return ctx.close().then(function () { return result; });
      });
    });
  }

  /* ---- rendu MP4 navigateur ---- */
  function filterCss(project, clip) {
    var css = [];
    project.timeline.effects.forEach(function (e) {
      if (e.clip_id !== clip.clip_id) return;
      if (e.effect_kind === "color" || e.saturation_amount != null ||
          e.temperature != null) {
        var sat = e.saturation_amount == null ? 1 : e.saturation_amount;
        var con = 1 + (e.contrast || 0);
        var bri = 1 + (e.brightness || 0);
        var sep = Math.max(0, (e.temperature || 0)) * 0.4;
        css.push("saturate(" + sat + ") contrast(" + con +
          ") brightness(" + bri + ") sepia(" + sep + ")");
      }
      if (e.filter === "vivid") css.push("saturate(1.5) contrast(1.15)");
      if (e.filter === "chaud") {
        css.push("sepia(0.45) saturate(1.35) hue-rotate(-12deg)");
      }
      if (e.filter === "froid") css.push("saturate(1.15) hue-rotate(18deg)");
      if (e.filter === "mono") css.push("grayscale(1) contrast(1.1)");
    });
    return css.length ? css.join(" ") : "none";
  }
  function punchScale(project, clip, tMs) {
    var scale = 1;
    project.timeline.effects.forEach(function (e) {
      if (e.clip_id !== clip.clip_id) return;
      var local = (tMs - clip.start_ms) / 1000;
      if (e.effect_kind === "punch_zoom" || e.typed_preset === "punch_drop" ||
          e.typed_preset === "punch_petit") {
        var peak = e.peak_pct != null ? e.peak_pct / 100
          : 0.04 + (e.intensity || 0.5) * 0.05;
        var decay = e.decay || 8.5;
        scale *= 1 + peak * Math.exp(-local * decay);
      }
      if (e.effect_kind === "shake" || e.typed_preset === "shake_moyen" ||
          e.typed_preset === "shake_petit") {
        var amp = (e.amplitude_px || 10) / 1080;
        scale *= 1.06;
        scale += Math.sin(local * 88) * amp * Math.exp(-local * 8);
      }
    });
    return scale;
  }
  function flashAlpha(project, clip, tMs) {
    var alpha = 0;
    project.timeline.effects.forEach(function (e) {
      if (e.clip_id !== clip.clip_id || e.effect_kind !== "flash") return;
      var local = (tMs - clip.start_ms) / 1000;
      alpha = Math.max(alpha,
        0.44 * (e.intensity || 0.7) * Math.exp(-local * 18));
    });
    return Math.min(1, alpha);
  }
  function drawCover(ctx, el, w, h, scale, offsetX) {
    var vw = el.videoWidth || el.naturalWidth || w;
    var vh = el.videoHeight || el.naturalHeight || h;
    var s = Math.max(w / vw, h / vh) * scale;
    var dw = vw * s, dh = vh * s;
    ctx.drawImage(el, (w - dw) / 2 + (offsetX || 0), (h - dh) / 2, dw, dh);
  }
  function wrapText(ctx, text, maxWidth) {
    var words = String(text).split(/\s+/);
    var lines = [], line = "";
    words.forEach(function (word) {
      var test = line ? line + " " + word : word;
      if (ctx.measureText(test).width > maxWidth && line) {
        lines.push(line); line = word;
      } else { line = test; }
    });
    if (line) lines.push(line);
    return lines;
  }

  function renderProjectBrowser(project, opts) {
    var media = opts.media;
    var width = opts.width, height = opts.height;
    var fps = opts.fps || 30;
    var mimeCandidates = [
      "video/mp4;codecs=avc1.640028,mp4a.40.2",
      "video/mp4;codecs=avc1,mp4a",
      "video/mp4"
    ];
    var mime = null;
    if (typeof MediaRecorder !== "undefined") {
      mimeCandidates.forEach(function (candidate) {
        if (!mime && MediaRecorder.isTypeSupported(candidate)) {
          mime = candidate;
        }
      });
    }
    if (!mime) return Promise.reject(err("render_mp4_unsupported"));
    var durationMs = 0;
    project.timeline.clips.forEach(function (c) {
      durationMs = Math.max(durationMs, c.start_ms + c.duration_ms);
    });
    if (!durationMs || durationMs > 180000) {
      return Promise.reject(err("invalid_argument"));
    }
    var assetIds = {};
    project.timeline.clips.forEach(function (c) {
      assetIds[c.asset_id] = true;
    });
    var elements = {};
    var urls = [];
    function loadAsset(assetId) {
      return media.get(assetId).then(function (blob) {
        if (!blob) throw err("asset_not_found");
        var url = URL.createObjectURL(blob);
        urls.push(url);
        var asset = project.assets.filter(function (a) {
          return a.asset_id === assetId;
        })[0];
        var el = document.createElement(
          asset && asset.kind === "audio" ? "audio"
          : asset && asset.kind === "image" ? "img" : "video");
        el.src = url;
        if (el.tagName === "VIDEO") {
          el.muted = true; el.playsInline = true; el.preload = "auto";
        }
        elements[assetId] = el;
        return new Promise(function (resolve) {
          if (el.tagName === "IMG") {
            el.onload = resolve; el.onerror = resolve;
          } else {
            el.oncanplaythrough = resolve;
            el.onerror = resolve;
            setTimeout(resolve, 4000);
          }
        });
      });
    }
    return Promise.all(Object.keys(assetIds).map(loadAsset))
      .then(function () {
        return new Promise(function (resolve, reject) {
          var canvas = document.createElement("canvas");
          canvas.width = width; canvas.height = height;
          var ctx = canvas.getContext("2d");
          var stream = canvas.captureStream(fps);
          var Ctx = window.AudioContext || window.webkitAudioContext;
          var audioCtx = new Ctx();
          var dest = audioCtx.createMediaStreamDestination();
          var musicClip = project.timeline.clips.filter(function (c) {
            return c.track_id.charAt(0) === "A";
          })[0];
          var musicEl = musicClip ? elements[musicClip.asset_id] : null;
          if (musicEl && musicEl.tagName === "AUDIO") {
            var src = audioCtx.createMediaElementSource(musicEl);
            var gain = audioCtx.createGain();
            gain.gain.value = Math.pow(10,
              (musicClip.gain_db || 0) / 20);
            var limiter = audioCtx.createDynamicsCompressor();
            limiter.threshold.value = -1;
            limiter.ratio.value = 20;
            src.connect(gain); gain.connect(limiter);
            limiter.connect(dest);
          } else {
            var osc = audioCtx.createOscillator();
            var silent = audioCtx.createGain();
            silent.gain.value = 0;
            osc.connect(silent); silent.connect(dest); osc.start();
          }
          dest.stream.getAudioTracks().forEach(function (track) {
            stream.addTrack(track);
          });
          var recorder = new MediaRecorder(stream, {
            mimeType: mime,
            videoBitsPerSecond: 12000000,
            audioBitsPerSecond: 192000
          });
          var chunks = [];
          recorder.ondataavailable = function (e) {
            if (e.data && e.data.size) chunks.push(e.data);
          };
          recorder.onerror = function () { reject(err("render_failed")); };
          recorder.onstop = function () {
            var blob = new Blob(chunks, { type: "video/mp4" });
            urls.forEach(function (u) { URL.revokeObjectURL(u); });
            audioCtx.close().catch(function () {});
            sha256OfBlob(blob).then(function (sha) {
              resolve({ blob: blob, sha256: sha, size: blob.size,
                duration_ms: durationMs, width: width, height: height });
            }, reject);
          };
          var videoClips = project.timeline.clips.filter(function (c) {
            return c.track_id.charAt(0) === "V";
          }).sort(function (a, b) { return a.start_ms - b.start_ms; });
          var startedAt = null;
          var currentClipId = null;
          function clipAt(tMs) {
            return videoClips.filter(function (c) {
              return tMs >= c.start_ms &&
                tMs < c.start_ms + c.duration_ms;
            })[0] || null;
          }
          function draw(tMs) {
            ctx.filter = "none";
            ctx.fillStyle = "#000";
            ctx.fillRect(0, 0, width, height);
            var clip = clipAt(tMs);
            if (clip) {
              var el = elements[clip.asset_id];
              if (clip.clip_id !== currentClipId) {
                currentClipId = clip.clip_id;
                if (el && el.tagName === "VIDEO") {
                  el.currentTime = clip.source_in_ms / 1000;
                  el.playbackRate = clip.speed || 1;
                  el.play().catch(function () {});
                }
              }
              var transition = project.timeline.transitions.filter(
                function (tr) {
                  return tr.next_clip_id === clip.clip_id &&
                    tr.duration_ms > 0 &&
                    tMs - clip.start_ms < tr.duration_ms;
                })[0];
              ctx.filter = filterCss(project, clip);
              if (el) {
                var offsetX = 0;
                if (transition &&
                    transition.transition_kind === "slide") {
                  var progress = (tMs - clip.start_ms) /
                    transition.duration_ms;
                  var dir = transition.direction === "left" ? -1 : 1;
                  offsetX = dir * (1 - progress) * width;
                }
                drawCover(ctx, el, width, height,
                  punchScale(project, clip, tMs), offsetX);
              }
              ctx.filter = "none";
              var flash = flashAlpha(project, clip, tMs);
              if (flash > 0.01) {
                ctx.fillStyle = "rgba(255,255,255," + flash + ")";
                ctx.fillRect(0, 0, width, height);
              }
              if (transition &&
                  transition.transition_kind === "fade_to_white") {
                var p2 = 1 - (tMs - clip.start_ms) /
                  transition.duration_ms;
                ctx.fillStyle = "rgba(255,255,255," + p2 + ")";
                ctx.fillRect(0, 0, width, height);
              }
            }
            project.timeline.texts.forEach(function (text) {
              if (tMs < text.start_ms || tMs >= text.end_ms) return;
              var size = (text.style && text.style.font_size_px) ||
                Math.round(width * 0.075);
              ctx.font = "800 " + size + "px system-ui, sans-serif";
              ctx.textAlign = "center";
              var y = text.position === "top" ? height * 0.18
                : text.position === "bottom" ? height * 0.82
                : height * 0.5;
              wrapText(ctx, text.text, width * 0.86)
                .forEach(function (line, idx) {
                  ctx.lineWidth = Math.max(4, size / 12);
                  ctx.strokeStyle = "rgba(0,0,0,0.75)";
                  ctx.strokeText(line, width / 2, y + idx * size * 1.15);
                  ctx.fillStyle = "#fff";
                  ctx.fillText(line, width / 2, y + idx * size * 1.15);
                });
            });
            project.timeline.captions.forEach(function (cap) {
              if (tMs < cap.start_ms || tMs >= cap.end_ms) return;
              var size = cap.font_size_px || Math.round(width * 0.056);
              ctx.font = "800 " + size + "px system-ui, sans-serif";
              ctx.textAlign = "center";
              var label = cap.style_preset === "shorts-quantum"
                ? cap.text.toUpperCase() : cap.text;
              var y = height * 0.715;
              wrapText(ctx, label, width * 0.86)
                .forEach(function (line, idx) {
                  ctx.lineWidth = Math.max(4, size / 12);
                  ctx.strokeStyle = "rgba(0,0,0,0.85)";
                  ctx.strokeText(line, width / 2, y + idx * size * 1.15);
                  ctx.fillStyle = cap.text_color || "#fff";
                  ctx.fillText(line, width / 2, y + idx * size * 1.15);
                });
            });
            if (opts.watermark_text) {
              var wmSize = Math.round(width * 0.04);
              ctx.font = "700 " + wmSize + "px system-ui, sans-serif";
              ctx.textAlign = "right";
              ctx.fillStyle = "rgba(255,255,255,0.6)";
              ctx.fillText(opts.watermark_text, width - 22, 22 + wmSize);
            }
          }
          function frame(ts) {
            if (startedAt === null) {
              startedAt = ts;
              recorder.start(250);
              if (musicEl && musicEl.tagName === "AUDIO") {
                musicEl.currentTime =
                  (musicClip.source_in_ms || 0) / 1000;
                musicEl.play().catch(function () {});
              }
            }
            var tMs = ts - startedAt;
            draw(Math.min(tMs, durationMs));
            if (opts.onProgress) {
              opts.onProgress(Math.min(1, tMs / durationMs));
            }
            if (tMs >= durationMs) {
              if (musicEl && musicEl.pause) musicEl.pause();
              recorder.stop();
              return;
            }
            requestAnimationFrame(frame);
          }
          requestAnimationFrame(frame);
        });
      }).then(function (result) {
        return opts.media.put(opts.job_id || "last-render", result.blob)
          .then(function () { return result; });
      });
  }

  return {
    CAPABILITIES: CAPABILITIES,
    MODES: MODES, PRESETS: PRESETS,
    createStore: createStore,
    analyzeSamples: analyzeSamples,
    createIndexedDbMedia: createIndexedDbMedia,
    depositFile: depositFile,
    analyzeAssetBrowser: analyzeAssetBrowser,
    renderProjectBrowser: renderProjectBrowser,
    _canonical: canonical
  };
});
