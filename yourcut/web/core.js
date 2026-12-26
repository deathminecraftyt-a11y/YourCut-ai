/* YourCut — noyau éditeur unifié 7 modes (projet central Montage,
   templates utilisables, commandes locales yourcut.* du MCP Quantum
   unique). Intégré le 2026-12-26 depuis le candidat testé
   integration-candidate/web/core.js. YourCut CapCut : réimplémentation
   propre inspirée de CapCraft (bearcraft-studios/capcraft-android,
   AGPL-3.0-or-later, qui crédite lui-même jub0t/Concat), aucun code
   AGPL lu ni copié. YourCut Motion :
   concepts adaptés d'AbsentMotion (Apache-2.0), aucun code copié.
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

  const TEMPLATES = [
    { id: 'titre-royal', name: 'Titre royal', mode: 'animation', category: 'Titre', text: 'QUANTUM PRÉSENTE', params: { duration: 3.5, color: '#93c5fd', easing: 'spring', scale: 1.15 } },
    { id: 'short-hook', name: 'Short — accroche', mode: 'capcut', category: 'Shorts', text: 'Attends la fin…', params: { duration: 5, ratio: '9:16', filter: 'vivid', captionStyle: 'karaoke' } },
    { id: 'motion-logo', name: 'Motion — logo pop', mode: 'motion', category: 'Motion', text: 'YourCut', params: { duration: 2.5, effect: 'glow', easing: 'elastic', rotation: 12 } },
    { id: 'miniature', name: 'Miniature choc', mode: 'photo', category: 'Design', text: 'INCROYABLE !', params: { duration: 4, brightness: 110, contrast: 125, saturation: 140 } },
    { id: 'vfx-particules', name: 'VFX — particules', mode: 'vfx', category: 'VFX', text: 'ÉNERGIE', params: { duration: 4, particles: 140, rotation: 35, glow: 28 } },
    { id: 'sound-beat', name: 'Sound — beat simple', mode: 'sound', category: 'Audio', text: 'Beat Quantum', params: { duration: 4, frequency: 220, gain: 0.5, tempo: 120 } },
    { id: 'montage-intro', name: 'Montage — intro', mode: 'montage', category: 'Montage', text: 'Nouvelle vidéo', params: { duration: 3, transition: 'fondu', color: '#1d4ed8' } }
  ];

  let counter = 0;
  function uid(prefix) { counter += 1; return `${prefix}-${Date.now().toString(36)}-${counter}`; }
  function clamp(n, min, max) { return Math.min(max, Math.max(min, Number(n) || 0)); }
  function modeById(id) { return MODES.find(m => m.id === id) || MODES[0]; }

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

  function addClip(project, input = {}) {
    const mode = modeById(input.sourceMode || project.activeMode);
    const track = input.track || (mode.id === 'sound' ? 'A1' : 'V2');
    const clip = {
      id: input.id || uid('clip'), type: input.type || 'element',
      title: input.title || mode.short, text: input.text || '',
      start: input.start == null ? nextStart(project, track) : clamp(input.start, 0, 86400),
      duration: clamp(input.duration == null ? 3 : input.duration, 0.1, 86400),
      track, color: input.color || mode.color, sourceMode: mode.id,
      params: { ...(input.params || {}) }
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
        params: { ...template.params, ...(overrides.params || {}) },
        sourceMode: template.mode
      }
    };
  }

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

  function interpolate(from, to, t, easing = 'smooth') {
    const e = easingValue(easing, t);
    const out = {};
    for (const key of Object.keys(to)) {
      const a = Number(from[key] ?? to[key]); const b = Number(to[key]);
      out[key] = Number.isFinite(a) && Number.isFinite(b) ? a + (b - a) * e : to[key];
    }
    return out;
  }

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
    { name: 'yourcut.export.describe', description: 'Décrire les exports disponibles dans chaque mode', inputSchema: { type: 'object', properties: { mode: { type: 'string' } } } }
  ];

  function executeCommand(project, name, args = {}) {
    switch (name) {
      case 'yourcut.modes.list': return { modes: MODES };
      case 'yourcut.mode.switch': project.activeMode = modeById(args.mode).id; return { activeMode: project.activeMode };
      case 'yourcut.project.get': return { project };
      case 'yourcut.clip.add': return { clip: addClip(project, args) };
      case 'yourcut.clip.update': {
        const clip = project.clips.find(c => c.id === args.id);
        if (!clip) throw new Error(`Clip introuvable: ${args.id}`);
        for (const k of ['title', 'text', 'start', 'duration', 'track']) if (args[k] != null) clip[k] = args[k];
        if (args.params) clip.params = { ...clip.params, ...args.params };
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
      case 'yourcut.export.describe': return { mode: modeById(args.mode || project.activeMode).id, formats: ['webm', 'png', 'wav (Sound)', 'json projet'] };
      default: throw new Error(`Commande MCP inconnue: ${name}`);
    }
  }

  return { MODES, TEMPLATES, TOOLS, createProject, projectDuration, addClip, addElementToMontage, applyTemplate, easingValue, interpolate, executeCommand, modeById };
});
