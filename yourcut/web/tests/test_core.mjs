// Noyau éditeur unifié 7 modes (core.js), adapté du candidat testé
// integration-candidate/tests/core.test.mjs le 2026-12-26.
import test from 'node:test';
import assert from 'node:assert/strict';
import { createRequire } from 'node:module';
const require = createRequire(import.meta.url);
const core = require('../core.js');

test('7 modes exactement, Montage central, pas IA/Export', () => {
  assert.equal(core.MODES.length, 7);
  assert.deepEqual(core.MODES.map(m => m.id), ['montage','animation','sound','photo','vfx','capcut','motion']);
  assert.equal(core.MODES[0].central, true);
});

test('template -> bon mode -> ajout Montage éditable', () => {
  const p = core.createProject('Test');
  const applied = core.executeCommand(p, 'yourcut.template.apply', { templateId: 'motion-logo', text: 'Royalis' });
  assert.equal(p.activeMode, 'motion');
  assert.equal(applied.draft.text, 'Royalis');
  const added = core.executeCommand(p, 'yourcut.template.add_to_montage', { templateId: 'short-hook', text: 'Regarde ça' });
  assert.equal(p.activeMode, 'montage');
  assert.equal(added.clip.sourceMode, 'capcut');
  assert.equal(added.clip.text, 'Regarde ça');
  const updated = core.executeCommand(p, 'yourcut.clip.update', { id: added.clip.id, duration: 7, params: { filter: 'mono' } });
  assert.equal(updated.clip.duration, 7);
  assert.equal(updated.clip.params.filter, 'mono');
});

test('MCP global: switch, add, delete, export describe', () => {
  const p = core.createProject();
  assert.equal(core.executeCommand(p, 'yourcut.mode.switch', { mode: 'vfx' }).activeMode, 'vfx');
  const { clip } = core.executeCommand(p, 'yourcut.clip.add', { title: 'FX', sourceMode: 'vfx', duration: 2 });
  assert.ok(p.clips.some(c => c.id === clip.id));
  assert.equal(core.executeCommand(p, 'yourcut.clip.delete', { id: clip.id }).deleted, 1);
  assert.ok(core.executeCommand(p, 'yourcut.export.describe', { mode: 'sound' }).formats.includes('wav'));
  assert.ok(core.TOOLS.length >= 10);
});

test('easing/interpolation bornées', () => {
  assert.equal(core.easingValue('linear', 0.25), 0.25);
  const v = core.interpolate({ x: 0, scale: 1 }, { x: 100, scale: 2 }, 0.5, 'linear');
  assert.deepEqual(v, { x: 50, scale: 1.5 });
});

test('provenance honnête : CapCraft clean-room, AbsentMotion sans code copié', () => {
  const capcut = core.MODES.find(m => m.id === 'capcut');
  assert.match(capcut.upstream, /CapCraft/);
  assert.match(capcut.upstream, /aucun code AGPL copié/);
  assert.match(core.MODES.find(m => m.id === 'motion').upstream, /AbsentMotion/);
  assert.ok(!core.MODES.some(m => /^(ia|mcp|export)$/.test(m.id)));
  assert.ok(core.TEMPLATES.every(tpl => core.MODES.some(m => m.id === tpl.mode)));
});

test('lot3 CapCut: cues éditables triées + export SRT/VTT exact', () => {
  const cues = core.normalizeCues([
    { start: 1.6, end: 3.2, text: 'Deuxième' },
    { start: 0, end: 1.6, text: 'Premier' }
  ]);
  assert.deepEqual(cues.map(c => c.text), ['Premier', 'Deuxième']);
  assert.equal(core.exportCaptions(cues, 'srt'),
    '1\n00:00:00,000 --> 00:00:01,600\nPremier\n\n2\n00:00:01,600 --> 00:00:03,200\nDeuxième\n');
  assert.match(core.exportCaptions(cues, 'vtt'), /^WEBVTT\n\n00:00:00\.000 --> 00:00:01\.600\nPremier/);
  assert.equal(core.activeCue(cues, 2).text, 'Deuxième');
  assert.equal(core.activeCue(cues, 9), null);
  assert.throws(() => core.normalizeCues([{ start: 2, end: 1, text: 'x' }]), /fin doit être après/);
  assert.throws(() => core.exportCaptions(cues, 'ass'), /inconnu/);
  const generated = core.cuesFromText('Attends la fin. Tu vas voir !', 4);
  assert.equal(generated.length, 2);
  assert.equal(generated[1].end, 4);
});

test('lot3 CapCut: filtres chaud/froid, chroma, masque, sticker', () => {
  assert.match(core.filterSpec('chaud').css, /sepia/);
  assert.match(core.filterSpec('chaud').overlay, /255,140,0/);
  assert.match(core.filterSpec('froid').overlay, /40,120,255/);
  assert.notEqual(core.filterSpec('chaud').css, core.filterSpec('froid').css);
  const ck = { enabled: true, color: '#00ff00', tolerance: 0.42, softness: 0.18 };
  assert.equal(core.chromaAlpha(0, 255, 0, ck), 0);
  assert.equal(core.chromaAlpha(245, 158, 11, ck), 1);
  const mid = core.chromaAlpha(150, 225, 90, ck);
  assert.ok(mid > 0 && mid < 1, `rampe douce ${mid}`);
  assert.equal(core.maskContains({ shape: 'cercle', x: .5, y: .5, width: .8, height: .8 }, .5, .5), true);
  assert.equal(core.maskContains({ shape: 'cercle', x: .5, y: .5, width: .8, height: .8 }, .05, .05), false);
  assert.equal(core.maskContains({ shape: 'aucun' }, .01, .99), true);
  const st = core.normalizeSticker({ enabled: true, text: '🔥', animation: 'rebond' });
  assert.ok(core.stickerTransform(st, 0.4).dy < 0);
  assert.throws(() => core.normalizeCapcutEffect({ filter: 'néon' }), /Filtre inconnu/);
});

test('lot3 Motion: keyframes position/échelle/opacité/rotation, courbe par segment', () => {
  const kfs = [
    { time: 0, x: 0, y: 0, scale: 1, opacity: 0, rotation: 0, easing: 'linear' },
    { time: 1, x: 100, y: 50, scale: 2, opacity: 1, rotation: 90, easing: 'smooth' },
    { time: 2, x: 100, y: 50, scale: 2, opacity: 1, rotation: 90, easing: 'smooth' }
  ];
  assert.deepEqual(core.evaluateKeyframes(kfs, 0.5), { x: 50, y: 25, scale: 1.5, opacity: 0.5, rotation: 45 });
  assert.equal(core.evaluateKeyframes(kfs, -1).opacity, 0);
  assert.equal(core.evaluateKeyframes(kfs, 99).x, 100);
  // Même segment, courbe différente portée par le keyframe de départ.
  const smooth = core.evaluateKeyframes(kfs.map((k, i) => i === 0 ? { ...k, easing: 'smooth' } : k), 0.25);
  assert.ok(smooth.x < 25, `smooth démarre lentement: ${smooth.x}`);
  assert.equal(core.normalizeKeyframes([{ time: 1, x: 1 }, { time: 1, x: 2 }]).length, 1);
});

test('lot3 intégration Montage: commandes web cues/effet/keyframes/export', () => {
  const p = core.createProject();
  const added = core.executeCommand(p, 'yourcut.template.add_to_montage', { templateId: 'short-chroma' });
  assert.equal(added.clip.sourceMode, 'capcut');
  assert.equal(added.clip.params.chromaKey.enabled, true);
  assert.equal(added.clip.params.filter, 'froid');
  const set = core.executeCommand(p, 'yourcut.caption.cues_set', {
    id: added.clip.id, cues: [{ start: 0, end: 1, text: 'Salut' }], captionStyle: 'bloc'
  });
  assert.equal(set.cues[0].text, 'Salut');
  const exp = core.executeCommand(p, 'yourcut.caption.export', { id: added.clip.id, format: 'vtt' });
  assert.match(exp.content, /WEBVTT/);
  assert.match(exp.content, /Salut/);
  core.executeCommand(p, 'yourcut.capcut.effect_set', { id: added.clip.id, filter: 'chaud' });
  assert.equal(added.clip.params.filter, 'chaud');
  const motion = core.executeCommand(p, 'yourcut.template.add_to_montage', { templateId: 'motion-trajectoire' });
  assert.equal(motion.clip.params.keyframes.length, 4);
  const ev = core.executeCommand(p, 'yourcut.motion.evaluate', { id: motion.clip.id, time: 0 });
  assert.equal(ev.transform.opacity, 0);
  assert.ok(core.executeCommand(p, 'yourcut.export.describe', { mode: 'capcut' }).formats.includes('srt'));
  assert.ok(core.executeCommand(p, 'yourcut.export.describe', { mode: 'capcut' }).formats.includes('vtt'));
  // Copie profonde : modifier le brouillon ne mute pas le clip Montage.
  const applied = core.executeCommand(p, 'yourcut.template.apply', { templateId: 'short-hook' });
  applied.draft.params.cues[0].text = 'MUTÉ';
  assert.notEqual(added.clip.params.cues[0].text, 'MUTÉ');
});
