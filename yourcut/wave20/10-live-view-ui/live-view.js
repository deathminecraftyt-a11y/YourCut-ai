/* YourCut AI by Quantum — wave20/10-live-view-ui
 * Vue live LECTURE SEULE : journal, narration, curseur IA, pause/stop appareil.
 * Code isolé, aucune publication, aucun réseau, aucune écriture projet.
 * Les seuls contrôles sont des contrôles de sécurité (pause/reprise/stop)
 * émis via callback à l'hôte ; l'UI ne modifie jamais le montage.
 * Compatible navigateur (global YourCutLiveView) et Node (tests). */
(function (root, factory) {
  const api = factory();
  if (typeof module !== "undefined" && module.exports) module.exports = api;
  else root.YourCutLiveView = api;
})(typeof self !== "undefined" ? self : this, function () {
  "use strict";

  const STATES = Object.freeze([
    "idle", "connecting", "live", "waiting-approval", "paused",
    "reconnecting", "offline", "stopping", "stopped", "completed", "error",
  ]);

  /* Transitions autorisées. Tout le reste est refusé (pas d'état fantôme). */
  const TRANSITIONS = Object.freeze({
    idle: ["connecting", "stopped"],
    connecting: ["live", "offline", "error", "stopping"],
    live: ["waiting-approval", "paused", "reconnecting", "offline", "stopping", "completed", "error"],
    "waiting-approval": ["live", "paused", "stopping", "error", "offline"],
    paused: ["live", "stopping", "offline", "error"],
    reconnecting: ["live", "offline", "error", "stopping"],
    offline: ["reconnecting", "stopping", "error"],
    stopping: ["stopped", "error"],
    stopped: ["connecting"],           // nouvelle session explicite seulement
    completed: ["connecting"],
    error: ["connecting", "stopping", "stopped"],
  });

  const EVENT_KINDS = Object.freeze([
    "narration", "action", "approval", "system", "warning", "error", "cursor",
  ]);

  const STATE_LABELS = Object.freeze({
    idle: "En attente", connecting: "Connexion à l'appareil…",
    live: "En direct", "waiting-approval": "Approbation requise",
    paused: "En pause", reconnecting: "Reconnexion…",
    offline: "Hors-ligne", stopping: "Arrêt en cours…",
    stopped: "Arrêté", completed: "Terminé", error: "Erreur",
  });

  /* Ce que l'utilisateur peut faire selon l'état (lecture seule par défaut). */
  function controlsFor(state) {
    return Object.freeze({
      canPause: state === "live" || state === "waiting-approval",
      canResume: state === "paused",
      canStop: ["connecting", "live", "waiting-approval", "paused",
                "reconnecting", "offline", "error"].includes(state),
      canReconnect: state === "offline" || state === "error",
      editable: false, // invariant : jamais d'édition depuis la vue live
    });
  }

  function createSession(options) {
    const opts = options || {};
    const maxJournal = Math.max(10, opts.maxJournal || 500);
    let state = "idle";
    let lastSeq = 0;
    let gapCount = 0;
    const journal = [];
    const seen = new Set();
    let narration = "";
    let cursor = null; // {x:0..1, y:0..1, label, visible}
    const listeners = new Set();

    function emit(type, payload) {
      listeners.forEach((fn) => { try { fn(type, payload); } catch (_) {} });
    }
    function transition(next) {
      if (!STATES.includes(next)) return { ok: false, reason: "unknown-state" };
      if (next === state) return { ok: true, state, unchanged: true };
      if (!TRANSITIONS[state].includes(next))
        return { ok: false, reason: "illegal-transition", from: state, to: next };
      const from = state; state = next;
      emit("state", { from, to: next, label: STATE_LABELS[next], controls: controlsFor(next) });
      return { ok: true, state };
    }
    /* Ingestion d'un événement hôte. Valide, déduplique par seq, signale les trous. */
    function ingest(ev) {
      if (!ev || typeof ev !== "object") return { ok: false, reason: "not-an-object" };
      if (!EVENT_KINDS.includes(ev.kind)) return { ok: false, reason: "unknown-kind" };
      const seq = Number(ev.seq);
      if (!Number.isInteger(seq) || seq < 1) return { ok: false, reason: "bad-seq" };
      if (seen.has(seq)) return { ok: false, reason: "duplicate", seq };
      if (seq <= lastSeq) return { ok: false, reason: "out-of-order", seq, lastSeq };
      if (lastSeq && seq > lastSeq + 1) gapCount += seq - lastSeq - 1;
      seen.add(seq); lastSeq = seq;
      const text = typeof ev.text === "string" ? ev.text.slice(0, 2000) : "";
      if (ev.kind === "cursor") {
        const x = Math.min(1, Math.max(0, Number(ev.x) || 0));
        const y = Math.min(1, Math.max(0, Number(ev.y) || 0));
        cursor = { x, y, label: text.slice(0, 80), visible: ev.visible !== false };
        emit("cursor", cursor);
        return { ok: true, seq, cursor };
      }
      const entry = Object.freeze({
        seq, kind: ev.kind, text,
        at: typeof ev.at === "string" ? ev.at : null,
      });
      journal.push(entry);
      if (journal.length > maxJournal) journal.splice(0, journal.length - maxJournal);
      if (ev.kind === "narration") narration = text;
      emit("journal", entry);
      return { ok: true, seq, entry };
    }
    return Object.freeze({
      get state() { return state; },
      get label() { return STATE_LABELS[state]; },
      get controls() { return controlsFor(state); },
      get journal() { return journal.slice(); },
      get narration() { return narration; },
      get cursor() { return cursor ? { ...cursor } : null; },
      get gapCount() { return gapCount; },
      transition, ingest,
      on(fn) { listeners.add(fn); return () => listeners.delete(fn); },
      /* Commandes de sécurité : intention seulement, l'hôte exécute et confirme
         par transition(). Pause annulable (reprise), stop confirmé côté UI. */
      requestPause() { return controlsFor(state).canPause ? { ok: true, command: "pause" } : { ok: false, reason: "not-pausable", state }; },
      requestResume() { return controlsFor(state).canResume ? { ok: true, command: "resume" } : { ok: false, reason: "not-paused", state }; },
      requestStop() { return controlsFor(state).canStop ? { ok: true, command: "stop" } : { ok: false, reason: "not-stoppable", state }; },
    });
  }

  return Object.freeze({ STATES, TRANSITIONS, EVENT_KINDS, STATE_LABELS, controlsFor, createSession });
});
