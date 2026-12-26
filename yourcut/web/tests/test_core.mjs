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
  assert.ok(core.executeCommand(p, 'yourcut.export.describe', { mode: 'sound' }).formats.includes('wav (Sound)'));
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
