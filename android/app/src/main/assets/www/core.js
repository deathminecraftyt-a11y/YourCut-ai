/* YourCut — noyau éditeur unifié 7 modes (projet central Montage,
   templates utilisables, commandes locales yourcut.* du MCP Quantum
   unique). Intégré le 2026-12-26 depuis le candidat testé
   integration-candidate/web/core.js. Lot 3 (2026-12-27) : YourCut
   CapCut cues sous-titres éditables + export SRT/VTT, filtres
   chaud/froid rendus, chroma key, masque, sticker animé ; YourCut
   Motion keyframes position/échelle/opacité/rotation avec courbe
   par segment. YourCut CapCut : réimplémentation propre inspirée de
   CapCraft (bearcraft-studios/capcraft-android, AGPL-3.0-or-later,
   qui crédite lui-même jub0t/Concat), aucun code AGPL lu ni copié,
   comportements publics seulement. YourCut Motion : concepts
   adaptés d'AbsentMotion (Apache-2.0), aucun code copié.
   Aucun mode IA/MCP ni Export séparé : export dans chaque mode. */
(function (root, factory) {
  const api = factory();
  if (typeof module === 'object' && module.exports) module.exports = api;
  root.YourCutCore = api;
})(typeof self !== 'undefined' ? self : globalThis, function () {
  'use strict';

  const MODES = [
    { id: 'montage', name: 'YourCut Montage', short: 'Montage', icon: '▦', color: '#3b82f6', existing: true, central: true },
    { id: 'animation', name: 'YourCut Animation', short: 'Animation', icon: '◇', color: '#a855f7', existing: true },
    { id: 'sound', name: 'YourCut Sound', short: 'Sound', icon: '♪', color: '#22c55e', existing: true },
    { id: 'photo', name: 'YourCut Photo & Design', short: 'Photo', icon: '▧', color: '#f59e0b', existing: false },
    { id: 'vfx', name: 'YourCut VFX & 3D', short: 'VFX & 3D', icon: '✦', color: '#ec4899', existing: false },
    { id: 'capcut', name: 'YourCut CapCut', short: 'CapCut', icon: '✂', color: '#06b6d4', existing: false, upstream: 'CapCraft (réimplémentation propre clean-room, aucun code AGPL copié ; CapCraft crédite jub0t/Concat)' },
    { id: 'motion', name: 'YourCut Motion', short: 'Motion', icon: '◎', color: '#8b5cf6', existing: false, upstream: 'AbsentMotion (concepts adaptés, Apache-2.0, aucun code copié dans ce lot)' }
  ];

  const EASINGS = ['smooth', 'linear', 'spring', 'bounce', 'elastic'];
  const FILTERS = {
    aucun: { label: 'Aucun', css: 'none', overlay: null },
    vivid: { label: 'Vivid', css: 'saturate(1.5) contrast(1.15)', overlay: null },
    chaud: { label: 'Chaud', css: 'sepia(0.45) saturate(1.35) hue-rotate(-12deg) brightness(1.06) contrast(1.05)', overlay: 'rgba(255,140,0,0.16)' },
    froid: { label: 'Froid', css: 'saturate(1.15) hue-rotate(18deg) brightness(1.02) contrast(1.08)', overlay: 'rgba(40,120,255,0.18)' },
    mono: { label: 'Mono', css: 'grayscale(1) contrast(1.1)', overlay: null }
  };
  const MASK_SHAPES = ['aucun', 'cercle', 'rectangle', 'arrondi'];
  const STICKER_ANIMATIONS = ['rebond', 'rotation', 'pulse', 'flottant', 'aucune'];

  function defaultCues() {
    return [
      { id: 'cue-1', start: 0, end: 1.6, text: 'Attends la fin…' },
      { id: 'cue-2', start: 1.6, end: 3.2, text: 'Tu vas voir le résultat' },
      { id: 'cue-3', start: 3.2, end: 5, text: 'Abonne-toi !' }
    ];
  }
  function defaultKeyframes(duration = 2.5) {
    const d = Math.max(0.2, Number(duration) || 2.5);
    return [
      { time: 0, x: -180, y: 60, scale: 0.4, opacity: 0, rotation: -18, easing: 'elastic' },
      { time: Math.round(d * 0.45 * 100) / 100, x: 0, y: 0, scale: 1.15, opacity: 1, rotation: 4, easing: 'smooth' },
      { time: d, x: 0, y: -30, scale: 1, opacity: 1, rotation: 0, easing: 'smooth' }
    ];
  }

  const TEMPLATES = [
    { id: 'titre-royal', name: 'Titre royal', mode: 'animation', category: 'Titre', text: 'QUANTUM PRÉSENTE', params: { duration: 3.5, color: '#93c5fd', easing: 'spring', scale: 1.15 } },
    { id: 'short-hook', name: 'Short — accroche', mode: 'capcut', category: 'Shorts', text: 'Attends la fin…', params: { duration: 5, ratio: '9:16', filter: 'chaud', captionStyle: 'karaoke', cues: defaultCues(), sticker: { enabled: true, text: '🔥', size: 92, x: 0.82, y: 0.2, animation: 'rebond', speed: 1 }, mask: { shape: 'arrondi', x: 0.5, y: 0.5, width: 0.92, height: 0.86, feather: 0, invert: false } } },
    { id: 'short-chroma', name: 'Short — fond vert', mode: 'capcut', category: 'Shorts', text: 'Je suis détouré !', params: { duration: 5, ratio: '9:16', filter: 'froid', captionStyle: 'bloc', cues: [{ id: 'cue-1', start: 0, end: 2.5, text: 'Je suis détouré !' }, { id: 'cue-2', start: 2.5, end: 5, text: 'Sans fond vert' }], chromaKey: { enabled: true, color: '#00ff00', tolerance: 0.42, softness: 0.18 }, mask: { shape: 'cercle', x: 0.5, y: 0.46, width: 0.78, height: 0.62, feather: 0, invert: false }, sticker: { enabled: true, text: '✨', size: 80, x: 0.16, y: 0.18, animation: 'pulse', speed: 1.2 } } },
    { id: 'motion-logo', name: 'Motion — logo pop', mode: 'motion', category: 'Motion', text: 'YourCut', params: { duration: 2.5, effect: 'glow', easing: 'elastic', rotation: 12, keyframes: defaultKeyframes(2.5) } },
    { id: 'motion-trajectoire', name: 'Motion — trajectoire', mode: 'motion', category: 'Motion', text: 'Quantum', params: { duration: 4, effect: 'echo', easing: 'smooth', rotation: 0, keyframes: [
      { time: 0, x: -260, y: 120, scale: 0.6, opacity: 0, rotation: -24, easing: 'smooth' },
      { time: 1.2, x: -60, y: -80, scale: 1, opacity: 1, rotation: 10, easing: 'bounce' },
      { time: 2.6, x: 140, y: 40, scale: 1.25, opacity: 1, rotation: -6, easing: 'elastic' },
      { time: 4, x: 0, y: 0, scale: 1, opacity: 1, rotation: 0, easing: 'smooth' }
    ] } },
    { id: 'miniature', name: 'Miniature choc', mode: 'photo', category: 'Design', text: 'INCROYABLE !', params: { duration: 4, brightness: 110, contrast: 125, saturation: 140 } },
    { id: 'vfx-particules', name: 'VFX — particules', mode: 'vfx', category: 'VFX', text: 'ÉNERGIE', params: { duration: 4, particles: 140, rotation: 35, glow: 28 } },
    { id: 'sound-beat', name: 'Sound — beat simple', mode: 'sound', category: 'Audio', text: 'Beat Quantum', params: { duration: 4, frequency: 220, gain: 0.5, tempo: 120 } },
    { id: 'montage-intro', name: 'Montage — intro', mode: 'montage', category: 'Montage', text: 'Nouvelle vidéo', params: { duration: 3, transition: 'fondu', color: '#1d4ed8' } }
  ];

  let counter = 0;
  function uid(prefix) { counter += 1; return `${prefix}-${Date.now().toString(36)}-${counter}`; }
  function clamp(n, min, max) { const v = Number(n); return Math.min(max, Math.max(min, Number.isFinite(v) ? v : min)); }
  function modeById(id) { return MODES.find(m => m.id === id) || MODES[0]; }
  function deepClone(value) { return value == null ? value : JSON.parse(JSON.stringify(value)); }

  function createProject(name = 'Projet YourCut') {
    return {
      schema: 'yourcut.unified/1', id: uid('project'), name,
      activeMode: 'montage', playhead: 0, ratio: '16:9',
      clips: [
        { id: uid('clip'), type: 'title', title: 'Intro Quantum', text: 'YourCut', start: 0, duration: 3, track: 'V2', color: '#1d4ed8', sourceMode: 'montage', params: { transition: 'fondu' } },
        { id: uid('clip'), type: 'scene', title: 'Plan principal', text: 'Ton montage commence ici', start: 0, duration: 6, track: 'V1', color: '#0f2a63', sourceMode: 'montage', params: {} }
      ],
      assets: [], history: []
    };
  }

  function projectDuration(project) {
    return Math.max(1, ...project.clips.map(c => (c.start || 0) + (c.duration || 0)));
  }

  function nextStart(project, track) {
    const clips = project.clips.filter(c => c.track === track);
    return clips.length ? Math.max(...clips.map(c => c.start + c.duration)) : 0;
  }

  /* ---- CapCut : cues sous-titres éditables + export SRT/VTT ---- */
  function normalizeCues(cues) {
    if (!Array.isArray(cues)) throw new Error('cues doit être un tableau');
    if (cues.length > 500) throw new Error('cues : 500 sous-titres maximum');
    const out = cues.map((cue, i) => {
      if (!cue || typeof cue !== 'object') throw new Error(`cue ${i + 1} invalide`);
      const start = clamp(cue.start, 0, 86400);
      const end = clamp(cue.end, 0, 86400);
      const text = String(cue.text ?? '').trim().slice(0, 500);
      if (!text) throw new Error(`cue ${i + 1} : texte vide`);
      if (!(end > start)) throw new Error(`cue ${i + 1} : la fin doit être après le début`);
      return { id: String(cue.id || `cue-${i + 1}`).slice(0, 64), start: Math.round(start * 1000) / 1000, end: Math.round(end * 1000) / 1000, text };
    });
    out.sort((a, b) => a.start - b.start || a.end - b.end);
    return out;
  }
  function cuesFromText(text, duration = 5) {
    const clean = String(text || '').trim();
    if (!clean) return [];
    const parts = clean.split(/(?<=[.!?…])\s+/).filter(Boolean);
    const chunks = parts.length > 1 ? parts : clean.split(/\s+/).reduce((acc, word) => {
      const last = acc[acc.length - 1];
      if (!last || (last + ' ' + word).length > 28) acc.push(word); else acc[acc.length - 1] = last + ' ' + word;
      return acc;
    }, []);
    const total = Math.max(0.5, Number(duration) || 5);
    const step = total / chunks.length;
    return normalizeCues(chunks.map((chunk, i) => ({ id: `cue-${i + 1}`, start: i * step, end: (i + 1) * step, text: chunk })));
  }
  function formatTimestamp(seconds, vtt = false) {
    const ms = Math.max(0, Math.round((Number(seconds) || 0) * 1000));
    const h = Math.floor(ms / 3600000), m = Math.floor(ms % 3600000 / 60000), s = Math.floor(ms % 60000 / 1000), milli = ms % 1000;
    const pad = (n, l = 2) => String(n).padStart(l, '0');
    return `${pad(h)}:${pad(m)}:${pad(s)}${vtt ? '.' : ','}${pad(milli, 3)}`;
  }
  function exportCaptions(cues, format = 'srt') {
    const list = normalizeCues(cues);
    if (format === 'vtt') {
      return 'WEBVTT\n\n' + list.map(c => `${formatTimestamp(c.start, true)} --> ${formatTimestamp(c.end, true)}\n${c.text}`).join('\n\n') + '\n';
    }
    if (format !== 'srt') throw new Error(`Format sous-titres inconnu: ${format} (srt ou vtt)`);
    return list.map((c, i) => `${i + 1}\n${formatTimestamp(c.start)} --> ${formatTimestamp(c.end)}\n${c.text}`).join('\n\n') + (list.length ? '\n' : '');
  }
  function activeCue(cues, time) {
    if (!Array.isArray(cues)) return null;
    return cues.find(c => time >= c.start && time < c.end) || null;
  }

  /* ---- CapCut : filtres / chroma / masque / sticker ---- */
  function filterSpec(name) { return FILTERS[name] || FILTERS.aucun; }
  function hexToRgb(hex) {
    const m = /^#([0-9a-f]{6})$/i.exec(String(hex || ''));
    if (!m) return null;
    const n = parseInt(m[1], 16);
    return { r: n >> 16 & 255, g: n >> 8 & 255, b: n & 255 };
  }
  function normalizeChromaKey(input) {
    const c = input && typeof input === 'object' ? input : {};
    const color = hexToRgb(c.color) ? String(c.color).toLowerCase() : '#00ff00';
    return { enabled: Boolean(c.enabled), color, tolerance: clamp(c.tolerance ?? 0.42, 0.02, 1), softness: clamp(c.softness ?? 0.18, 0, 0.9) };
  }
  /* Alpha 0..1 d'un pixel après chroma key : 0 = couleur clé
     (transparent), 1 = sujet gardé, rampe douce entre les deux. */
  function chromaAlpha(r, g, b, chroma) {
    const key = normalizeChromaKey(chroma);
    const k = hexToRgb(key.color);
    const dist = Math.sqrt((r - k.r) ** 2 + (g - k.g) ** 2 + (b - k.b) ** 2) / 441.673;
    const inner = key.tolerance * (1 - key.softness);
    if (dist <= inner) return 0;
    if (dist >= key.tolerance) return 1;
    return (dist - inner) / Math.max(0.0001, key.tolerance - inner);
  }
  function normalizeMask(input) {
    const m = input && typeof input === 'object' ? input : {};
    return {
      shape: MASK_SHAPES.includes(m.shape) ? m.shape : 'aucun',
      x: clamp(m.x ?? 0.5, 0, 1), y: clamp(m.y ?? 0.5, 0, 1),
      width: clamp(m.width ?? 0.9, 0.05, 1), height: clamp(m.height ?? 0.85, 0.05, 1),
      feather: clamp(m.feather ?? 0, 0, 0.5), invert: Boolean(m.invert)
    };
  }
  function maskContains(mask, nx, ny) {
    const m = normalizeMask(mask);
    if (m.shape === 'aucun') return true;
    const dx = Math.abs(nx - m.x) / (m.width / 2), dy = Math.abs(ny - m.y) / (m.height / 2);
    const inside = m.shape === 'cercle' ? (dx * dx + dy * dy <= 1) : (dx <= 1 && dy <= 1);
    return m.invert ? !inside : inside;
  }
  function normalizeSticker(input) {
    const s = input && typeof input === 'object' ? input : {};
    return {
      enabled: Boolean(s.enabled), text: String(s.text ?? '🔥').slice(0, 16) || '🔥',
      size: clamp(s.size ?? 88, 16, 320), x: clamp(s.x ?? 0.82, 0, 1), y: clamp(s.y ?? 0.2, 0, 1),
      animation: STICKER_ANIMATIONS.includes(s.animation) ? s.animation : 'rebond',
      speed: clamp(s.speed ?? 1, 0.1, 5)
    };
  }
  function stickerTransform(sticker, time) {
    const s = normalizeSticker(sticker);
    const t = (Number(time) || 0) * s.speed;
    switch (s.animation) {
      case 'rebond': return { scale: 1, rotation: 0, dy: -Math.abs(Math.sin(t * 4)) * 26 };
      case 'rotation': return { scale: 1, rotation: Math.sin(t * 3) * 0.35, dy: 0 };
      case 'pulse': return { scale: 1 + Math.sin(t * 5) * 0.18, rotation: 0, dy: 0 };
      case 'flottant': return { scale: 1, rotation: Math.sin(t * 2) * 0.12, dy: Math.sin(t * 2.4) * 16 };
      default: return { scale: 1, rotation: 0, dy: 0 };
    }
  }
  function normalizeCapcutEffect(params = {}) {
    const out = {};
    if (params.filter != null) {
      if (!FILTERS[params.filter]) throw new Error(`Filtre inconnu: ${params.filter} (${Object.keys(FILTERS).join(', ')})`);
      out.filter = params.filter;
    }
    if (params.captionStyle != null) {
      if (!['karaoke', 'bloc', 'minimal'].includes(params.captionStyle)) throw new Error(`Style sous-titres inconnu: ${params.captionStyle}`);
      out.captionStyle = params.captionStyle;
    }
    if (params.cues != null) out.cues = normalizeCues(params.cues);
    if (params.chromaKey != null) out.chromaKey = normalizeChromaKey(params.chromaKey);
    if (params.mask != null) out.mask = normalizeMask(params.mask);
    if (params.sticker != null) out.sticker = normalizeSticker(params.sticker);
    return out;
  }

  /* ---- Motion : vrais keyframes, courbe par segment ---- */
  function easingValue(name, t) {
    t = clamp(t, 0, 1);
    switch (name) {
      case 'linear': return t;
      case 'bounce': return t < 0.5 ? 2 * t * t : 1 - Math.pow(-2 * t + 2, 2) / 2;
      case 'elastic': return t === 0 || t === 1 ? t : Math.pow(2, -10 * t) * Math.sin((t * 10 - 0.75) * (2 * Math.PI / 3)) + 1;
      case 'spring': return 1 - Math.exp(-6 * t) * Math.cos(10 * t);
      default: return t * t * (3 - 2 * t); // smooth
    }
  }
  function normalizeKeyframes(keyframes) {
    if (!Array.isArray(keyframes)) throw new Error('keyframes doit être un tableau');
    if (keyframes.length > 200) throw new Error('keyframes : 200 maximum');
    const byTime = new Map();
    keyframes.forEach((kf, i) => {
      if (!kf || typeof kf !== 'object') throw new Error(`keyframe ${i + 1} invalide`);
      const time = Math.round(clamp(kf.time, 0, 86400) * 1000) / 1000;
      byTime.set(time, {
        time,
        x: clamp(kf.x ?? 0, -4000, 4000), y: clamp(kf.y ?? 0, -4000, 4000),
        scale: clamp(kf.scale ?? 1, 0.01, 10), opacity: clamp(kf.opacity ?? 1, 0, 1),
        rotation: clamp(kf.rotation ?? 0, -1440, 1440),
        easing: EASINGS.includes(kf.easing) ? kf.easing : 'smooth'
      });
    });
    return [...byTime.values()].sort((a, b) => a.time - b.time);
  }
  /* Transform à l'instant t : interpolation entre les deux keyframes
     du segment, avec la courbe portée par le keyframe de départ du
     segment (courbe par segment). Avant/après : valeur tenue. */
  function evaluateKeyframes(keyframes, time) {
    const list = normalizeKeyframes(keyframes);
    const identity = { x: 0, y: 0, scale: 1, opacity: 1, rotation: 0 };
    if (!list.length) return identity;
    const t = Number(time) || 0;
    const pick = kf => ({ x: kf.x, y: kf.y, scale: kf.scale, opacity: kf.opacity, rotation: kf.rotation });
    if (t <= list[0].time) return pick(list[0]);
    if (t >= list[list.length - 1].time) return pick(list[list.length - 1]);
    const i = list.findIndex((kf, idx) => idx > 0 && t <= kf.time);
    const from = list[i - 1], to = list[i];
    const local = (t - from.time) / Math.max(0.0001, to.time - from.time);
    const e = easingValue(from.easing, local);
    const out = {};
    for (const key of Object.keys(identity)) out[key] = from[key] + (to[key] - from[key]) * e;
    out.opacity = clamp(out.opacity, 0, 1);
    out.scale = Math.max(0.01, out.scale);
    return out;
  }
  function interpolate(from, to, t, easing = 'smooth') {
    const e = easingValue(easing, t);
    const out = {};
    for (const key of Object.keys(to)) {
      const a = Number(from[key] ?? to[key]); const b = Number(to[key]);
      out[key] = Number.isFinite(a) && Number.isFinite(b) ? a + (b - a) * e : to[key];
    }
    return out;
  }

  function addClip(project, input = {}) {
    const mode = modeById(input.sourceMode || project.activeMode);
    const track = input.track || (mode.id === 'sound' ? 'A1' : 'V2');
    const clip = {
      id: input.id || uid('clip'), type: input.type || 'element',
      title: input.title || mode.short, text: input.text || '',
      start: input.start == null ? nextStart(project, track) : clamp(input.start, 0, 86400),
      duration: clamp(input.duration == null ? 3 : input.duration, 0.1, 86400),
      track, color: input.color || mode.color, sourceMode: mode.id,
      params: deepClone(input.params || {})
    };
    project.clips.push(clip);
    project.history.push({ action: 'clip.add', clipId: clip.id, mode: mode.id, at: new Date().toISOString() });
    return clip;
  }

  function addElementToMontage(project, modeId, element = {}) {
    const clip = addClip(project, { ...element, sourceMode: modeId });
    project.activeMode = 'montage';
    return clip;
  }

  function applyTemplate(project, templateId, overrides = {}) {
    const template = TEMPLATES.find(t => t.id === templateId);
    if (!template) throw new Error(`Template inconnu: ${templateId}`);
    project.activeMode = template.mode;
    return {
      template,
      draft: {
        title: overrides.title || template.name,
        text: overrides.text == null ? template.text : overrides.text,
        duration: overrides.duration == null ? template.params.duration : overrides.duration,
        params: deepClone({ ...template.params, ...(overrides.params || {}) }),
        sourceMode: template.mode
      }
    };
  }

  function findClip(project, id) {
    const clip = project.clips.find(c => c.id === id);
    if (!clip) throw new Error(`Clip introuvable: ${id}`);
    return clip;
  }

  const EXPORT_FORMATS = {
    montage: ['webm', 'png', 'srt', 'vtt', 'json projet'],
    animation: ['webm', 'png', 'json projet'],
    sound: ['wav', 'json projet'],
    photo: ['png', 'json projet'],
    vfx: ['webm', 'png', 'json projet'],
    capcut: ['webm', 'png', 'srt', 'vtt', 'json projet'],
    motion: ['webm', 'png', 'json projet']
  };

  const TOOLS = [
    { name: 'yourcut.modes.list', description: 'Lister les 7 modes YourCut', inputSchema: { type: 'object', properties: {} } },
    { name: 'yourcut.mode.switch', description: 'Changer de mode (bouton flottant)', inputSchema: { type: 'object', required: ['mode'], properties: { mode: { type: 'string', enum: MODES.map(m => m.id) } } } },
    { name: 'yourcut.project.get', description: 'Lire le projet central', inputSchema: { type: 'object', properties: {} } },
    { name: 'yourcut.clip.add', description: 'Ajouter un clip/élément au Montage central', inputSchema: { type: 'object', properties: { title: { type: 'string' }, text: { type: 'string' }, duration: { type: 'number' }, track: { type: 'string' }, sourceMode: { type: 'string' }, params: { type: 'object' } } } },
    { name: 'yourcut.clip.update', description: 'Modifier un clip', inputSchema: { type: 'object', required: ['id'], properties: { id: { type: 'string' }, title: { type: 'string' }, text: { type: 'string' }, start: { type: 'number' }, duration: { type: 'number' }, track: { type: 'string' }, params: { type: 'object' } } } },
    { name: 'yourcut.clip.delete', description: 'Supprimer un clip', inputSchema: { type: 'object', required: ['id'], properties: { id: { type: 'string' } } } },
    { name: 'yourcut.template.list', description: 'Lister les templates utilisables', inputSchema: { type: 'object', properties: {} } },
    { name: 'yourcut.template.apply', description: 'Ouvrir un template dans son mode, avec texte/paramètres modifiés', inputSchema: { type: 'object', required: ['templateId'], properties: { templateId: { type: 'string' }, text: { type: 'string' }, duration: { type: 'number' }, params: { type: 'object' } } } },
    { name: 'yourcut.template.add_to_montage', description: 'Appliquer un template et ajouter le résultat au Montage', inputSchema: { type: 'object', required: ['templateId'], properties: { templateId: { type: 'string' }, text: { type: 'string' }, duration: { type: 'number' }, params: { type: 'object' } } } },
    { name: 'yourcut.export.describe', description: 'Décrire les exports disponibles dans chaque mode', inputSchema: { type: 'object', properties: { mode: { type: 'string' } } } },
    { name: 'yourcut.caption.cues_set', description: 'Poser les cues sous-titres éditables d’un clip CapCut/Montage', inputSchema: { type: 'object', required: ['id', 'cues'], properties: { id: { type: 'string' }, cues: { type: 'array' }, captionStyle: { type: 'string', enum: ['karaoke', 'bloc', 'minimal'] } } } },
    { name: 'yourcut.caption.export', description: 'Exporter les cues d’un clip en SRT ou VTT', inputSchema: { type: 'object', required: ['id'], properties: { id: { type: 'string' }, format: { type: 'string', enum: ['srt', 'vtt'], default: 'srt' } } } },
    { name: 'yourcut.capcut.effect_set', description: 'Régler filtre/chroma key/masque/sticker animé d’un clip', inputSchema: { type: 'object', required: ['id'], properties: { id: { type: 'string' }, filter: { type: 'string', enum: Object.keys(FILTERS) }, chromaKey: { type: 'object' }, mask: { type: 'object' }, sticker: { type: 'object' } } } },
    { name: 'yourcut.motion.keyframes_set', description: 'Poser les keyframes Motion (position/échelle/opacité/rotation, courbe par segment) d’un clip', inputSchema: { type: 'object', required: ['id', 'keyframes'], properties: { id: { type: 'string' }, keyframes: { type: 'array' } } } },
    { name: 'yourcut.motion.evaluate', description: 'Évaluer le transform Motion d’un clip à un instant (scrub)', inputSchema: { type: 'object', required: ['id', 'time'], properties: { id: { type: 'string' }, time: { type: 'number' } } } }
  ];

  function executeCommand(project, name, args = {}) {
    switch (name) {
      case 'yourcut.modes.list': return { modes: MODES };
      case 'yourcut.mode.switch': project.activeMode = modeById(args.mode).id; return { activeMode: project.activeMode };
      case 'yourcut.project.get': return { project };
      case 'yourcut.clip.add': return { clip: addClip(project, args) };
      case 'yourcut.clip.update': {
        const clip = findClip(project, args.id);
        for (const k of ['title', 'text', 'start', 'duration', 'track']) if (args[k] != null) clip[k] = args[k];
        if (args.params) clip.params = { ...clip.params, ...deepClone(args.params) };
        return { clip };
      }
      case 'yourcut.clip.delete': {
        const before = project.clips.length;
        project.clips = project.clips.filter(c => c.id !== args.id);
        return { deleted: before - project.clips.length };
      }
      case 'yourcut.template.list': return { templates: TEMPLATES };
      case 'yourcut.template.apply': return applyTemplate(project, args.templateId, args);
      case 'yourcut.template.add_to_montage': {
        const applied = applyTemplate(project, args.templateId, args);
        return { template: applied.template, clip: addElementToMontage(project, applied.template.mode, applied.draft) };
      }
      case 'yourcut.export.describe': {
        const mode = modeById(args.mode || project.activeMode).id;
        return { mode, formats: EXPORT_FORMATS[mode], formats_par_mode: EXPORT_FORMATS };
      }
      case 'yourcut.caption.cues_set': {
        const clip = findClip(project, args.id);
        const effect = normalizeCapcutEffect({ cues: args.cues, captionStyle: args.captionStyle });
        clip.params = { ...clip.params, ...effect };
        return { clip, cues: clip.params.cues };
      }
      case 'yourcut.caption.export': {
        const clip = findClip(project, args.id);
        const format = args.format || 'srt';
        const cues = clip.params.cues || cuesFromText(clip.text, clip.duration);
        return { format, filename: `yourcut-sous-titres.${format}`, content: exportCaptions(cues, format), cues: normalizeCues(cues) };
      }
      case 'yourcut.capcut.effect_set': {
        const clip = findClip(project, args.id);
        const effect = normalizeCapcutEffect(args);
        if (!Object.keys(effect).length) throw new Error('Rien à régler : donne filter, chromaKey, mask ou sticker');
        clip.params = { ...clip.params, ...effect };
        return { clip, effect };
      }
      case 'yourcut.motion.keyframes_set': {
        const clip = findClip(project, args.id);
        clip.params = { ...clip.params, keyframes: normalizeKeyframes(args.keyframes) };
        return { clip, keyframes: clip.params.keyframes };
      }
      case 'yourcut.motion.evaluate': {
        const clip = findClip(project, args.id);
        return { time: Number(args.time) || 0, transform: evaluateKeyframes(clip.params.keyframes || [], args.time) };
      }
      default: throw new Error(`Commande MCP inconnue: ${name}`);
    }
  }

  return { MODES, TEMPLATES, TOOLS, EASINGS, FILTERS, MASK_SHAPES, STICKER_ANIMATIONS, EXPORT_FORMATS,
    createProject, projectDuration, addClip, addElementToMontage, applyTemplate, easingValue, interpolate,
    executeCommand, modeById, deepClone, normalizeCues, cuesFromText, formatTimestamp, exportCaptions, activeCue,
    filterSpec, hexToRgb, normalizeChromaKey, chromaAlpha, normalizeMask, maskContains,
    normalizeSticker, stickerTransform, normalizeCapcutEffect, normalizeKeyframes, evaluateKeyframes,
    defaultCues, defaultKeyframes };
});
