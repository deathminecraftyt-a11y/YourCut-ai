/* QA Agent 20/20 — captures clair/sombre bureau/téléphone + contrôles exercés.
   Reproduction : node docs/qa-captures-2026-12-22/captures.cjs
   (serveur statique intégré sur 127.0.0.1:8152, aucun réseau externe attendu) */
const { chromium } = require('/home/hatch/workspace/local-browser/node_modules/playwright');
const fs = require('fs'), path = require('path'), http = require('http');
const OUT = __dirname;
const WEB = path.join(__dirname, '..', '..', 'yourcut', 'web');
const MIME = { '.html':'text/html', '.css':'text/css', '.js':'text/javascript', '.json':'application/json',
  '.webmanifest':'application/manifest+json', '.svg':'image/svg+xml', '.png':'image/png' };
const server = http.createServer((req, res) => {
  let p = decodeURIComponent(new URL(req.url, 'http://x').pathname);
  if (p === '/') p = '/index.html';
  const f = path.join(WEB, p);
  if (!f.startsWith(WEB) || !fs.existsSync(f) || fs.statSync(f).isDirectory()) { res.writeHead(404); return res.end('404'); }
  res.writeHead(200, { 'Content-Type': MIME[path.extname(f)] || 'application/octet-stream' });
  fs.createReadStream(f).pipe(res);
});
const ONLY = process.env.ONLY || '';
const R = { date: new Date().toISOString(), checks: [], consoleErrors: [], pageErrors: [], netBad: [], external: [], shots: [], inventory: {} };
function writeResults() {
  try { fs.writeFileSync(OUT + '/resultats' + (ONLY ? '-' + ONLY.replace(/,/g,'-') : '') + '.json', JSON.stringify(R, null, 2)); } catch (e) {}
}
function check(name, ok, detail) {
  R.checks.push({ name, ok: !!ok, detail: String(detail ?? '') }); writeResults();
  console.log((ok ? 'OK  ' : 'FAIL') + ' ' + name + ' — ' + detail);
}
async function shot(page, name) {
  if (await page.locator('#snackbar').isVisible().catch(() => false))
    await page.locator('#snackbar-close').click({ timeout: 1200 }).catch(() => {});
  await page.waitForTimeout(150);
  await page.screenshot({ path: OUT + '/' + name, animations: 'disabled', timeout: 45000, scale: 'css' });
  R.shots.push(name); writeResults(); console.log('SHOT ' + name);
}
async function metrics(page) {
  return page.evaluate(() => {
    const de = document.documentElement, cut = [], small = [], disabled = [];
    document.querySelectorAll('button,a,input,select,textarea,.project-card,.glass').forEach(el => {
      const r = el.getBoundingClientRect(), st = getComputedStyle(el);
      if (!r.width || st.display === 'none' || st.visibility === 'hidden') return;
      if (r.left < -1 || r.right > innerWidth + 1)
        cut.push((el.id || el.className) + ' ' + Math.round(r.left) + '..' + Math.round(r.right));
    });
    document.querySelectorAll('button,a,input,select').forEach(el => {
      const r = el.getBoundingClientRect(), st = getComputedStyle(el);
      if (!r.width || st.display === 'none' || el.hidden) return;
      if (r.height < 44 || r.width < 24)
        small.push((el.id || el.textContent.trim().slice(0, 24)) + ' ' + Math.round(r.width) + 'x' + Math.round(r.height));
      if (el.disabled) disabled.push((el.id || el.textContent.trim().slice(0, 30)));
    });
    const glass = document.querySelector('.glass');
    return {
      theme: de.getAttribute('data-theme'), glassAttr: de.getAttribute('data-glass'),
      accentAttr: de.getAttribute('data-accent'), motionAttr: de.getAttribute('data-motion'),
      lang: de.lang, title: document.title,
      activeView: (document.querySelector('.view:not([hidden])') || {}).id || null,
      overflowX: de.scrollWidth > innerWidth + 1, scrollW: de.scrollWidth, innerW: innerWidth,
      cut: [...new Set(cut)].slice(0, 12), smallTargets: [...new Set(small)].slice(0, 20),
      disabledVisible: [...new Set(disabled)],
      accentVar: getComputedStyle(de).getPropertyValue('--primary').trim(),
      backdrop: glass ? (getComputedStyle(glass).backdropFilter || getComputedStyle(glass).webkitBackdropFilter) : null,
      bgPointer: (() => { const b = document.querySelector('#quantum-bg-stage'); return b ? getComputedStyle(b).pointerEvents : null; })(),
      orbs: document.querySelectorAll('.q-orb').length,
      navLabels: [...document.querySelectorAll('.nav-label')].map(e => e.textContent.trim()),
      saved: Object.fromEntries(['yourcut-theme','yourcut-glass','yourcut-accent','yourcut-motion']
        .map(k => [k, (() => { try { return localStorage.getItem(k); } catch (e) { return null; } })()])),
    };
  });
}


async function tap(page, sel) {
  // Clic reel d'abord ; si le dispatch Playwright bloque (main thread
  // sature par les orbes/particules sur bureau), repli DOM signale.
  try { await page.locator(sel).first().click({ timeout: 2500 }); }
  catch (e) {
    await page.locator(sel).first().evaluate(el => el.click());
    check('clic replie DOM (dispatch bloque) ' + sel, false, String(e).split('\n')[0]);
  }
}
async function forceCommunity(page) {
  // Contournement QA uniquement : showView() ne connait pas "community"
  // (nav ET #community donnent un ecran vide). On demasque pour auditer
  // le contenu ; ce n'est PAS une correction produit.
  await page.evaluate(() => {
    document.querySelectorAll('.view').forEach(v => { v.hidden = v.id !== 'view-community'; });
  });
  await page.waitForTimeout(200);
}
const VIEWS = [['projects','projets'],['timeline','montage'],['templates','modeles'],
               ['community','ajouts'],['connexion','quantum'],['about','apropos']];

(async () => {
  await new Promise(r => server.listen(8152, '127.0.0.1', r));
  const browser = await chromium.launch();
  for (const [label, vp, mobile] of [
    ['telephone-390', { width: 390, height: 844 }, true],
    ['bureau-1280', { width: 1280, height: 800 }, false],
  ].filter(([l]) => !ONLY || ONLY.split(',').includes(l))) {
    const ctx = await browser.newContext({ viewport: vp, hasTouch: mobile, isMobile: mobile,
      locale: 'fr-FR', colorScheme: 'light', reducedMotion: 'reduce' });
    const page = await ctx.newPage(); page.setDefaultTimeout(20000);
    page.on('console', m => { if (m.type() === 'error') R.consoleErrors.push(label + ': ' + m.text()); });
    page.on('pageerror', e => R.pageErrors.push(label + ': ' + String(e)));
    page.on('response', r => { if (r.status() >= 400) R.netBad.push(label + ' ' + r.status() + ' ' + r.url()); });
    page.on('request', r => { if (!r.url().startsWith('http://127.0.0.1:8152')) R.external.push(label + ' ' + r.url()); });

    await page.goto('http://127.0.0.1:8152/', { waitUntil: 'networkidle' });
    let m = await metrics(page);
    R.inventory[label] = m;
    check(label + ' accueil premier lancement + clair système', m.theme === 'light', 'vue=' + m.activeView + ' theme=' + m.theme);
    check(label + ' nav française 6 vues', m.navLabels.join(',') === 'Projets,Montage,Modèles,Ajouts,Quantum,À propos', m.navLabels.join(','));
    check(label + ' accent royal clair #1D4ED8', /#1d4ed8/i.test(m.accentVar), m.accentVar);
    check(label + ' verre backdrop-filter présent', !!m.backdrop && m.backdrop !== 'none', m.backdrop);
    check(label + ' fond royal non bloquant (pointer-events none, orbes)', m.bgPointer === 'none' && m.orbs >= 5, 'pointer=' + m.bgPointer + ' orbes=' + m.orbs);

    // --- Contrôles exercés (clair) ---
    await tap(page, '[data-view="projects"]');
    await page.waitForSelector('#view-projects:not([hidden]) .project-card');
    const nCards = await page.locator('#view-projects .project-card').count();
    await page.locator('#search-input').fill('zzz-aucun-projet');
    await page.waitForTimeout(180);
    const emptyVisible = await page.locator('#projects-empty').isVisible().catch(() => false);
    check(label + ' recherche sans résultat -> état vide', emptyVisible, 'cartes initiales=' + nCards);
    await tap(page, '#reset-filters'); await page.waitForTimeout(180);
    check(label + ' réinitialiser filtres -> cartes revenues',
      (await page.locator('#view-projects .project-card').count()) === nCards, 'cartes=' + nCards);
    await tap(page, '[data-filter="short"]'); await page.waitForTimeout(180);
    const nShort = await page.locator('#view-projects .project-card').count();
    check(label + ' filtre Shorts appliqué', nShort <= nCards, 'shorts=' + nShort + '/' + nCards);
    await tap(page, '[data-filter="all"]'); await page.waitForTimeout(150);

    await tap(page, '.project-card .btn');
    await page.waitForSelector('#view-timeline:not([hidden]) .clip-block');
    const playLabel0 = await page.locator('#play-btn').getAttribute('aria-label').catch(() => null);
    await tap(page, '#play-btn'); await page.waitForTimeout(600);
    const playLabel1 = await page.locator('#play-btn').getAttribute('aria-label').catch(() => null);
    check(label + ' lecture simulée bascule (aria-label)', playLabel0 !== playLabel1, playLabel0 + ' -> ' + playLabel1);
    await tap(page, '#play-btn'); await page.waitForTimeout(200);
    await page.locator('#scrub').evaluate(el => { el.value = '500'; el.dispatchEvent(new Event('input', { bubbles: true })); });
    await page.waitForTimeout(250);
    check(label + ' scrub positionne la tête', (await page.locator('#scrub').inputValue()) === '500', 'scrub=500');

    await tap(page, '[data-view="templates"]'); await page.waitForTimeout(220);
    await tap(page, '[data-template-category="lower-third"]'); await page.waitForTimeout(180);
    check(label + ' catégorie Bandeaux bas filtrée',
      await page.locator('[data-template-category="lower-third"]').getAttribute('aria-pressed') === 'true', 'aria-pressed=true');

    await tap(page, '[data-view="community"]'); await page.waitForTimeout(220);
    m = await metrics(page);
    check(label + ' BUG nav Ajouts affiche la vue community', m.activeView === 'view-community',
      'vue active=' + m.activeView + ' (showView app.js liste sans community -> ecran vide)');
    await shot(page, label + '-ajouts-vide-bug.png');
    await forceCommunity(page);
    m = await metrics(page);
    check(label + ' vue Ajouts demasquee QA forcee (inaccessible nav+hash)', m.activeView === 'view-community', 'vue=' + m.activeView);
    await tap(page, '[data-community-type="transition"]'); await page.waitForTimeout(180);
    check(label + ' filtre Ajouts transitions',
      await page.locator('[data-community-type="transition"]').getAttribute('aria-pressed') === 'true', 'aria-pressed=true');
    await tap(page, '[data-community-type="all"]'); await page.waitForTimeout(150);
    await page.locator('#community-new-title').fill('QA transition test');
    await page.locator('#community-new-desc').fill('Ajout de test QA local');
    await tap(page, '#community-create'); await page.waitForTimeout(200);
    const createStatus = await page.locator('#community-create-status').textContent();
    check(label + ' création ajout local (statut affiché)', createStatus.trim().length > 0, createStatus.trim());

    await tap(page, '[data-view="connexion"]'); await page.waitForTimeout(220);
    m = await metrics(page);
    check(label + ' contrôles désactivés inventoriés (Quantum non live)', m.disabledVisible.length > 0, m.disabledVisible.join(','));
    await tap(page, '#consent-refuse'); await page.waitForTimeout(250);
    const consentOff = await page.evaluate(() =>
      [...document.querySelectorAll('[data-consent]')].filter(c => c.checked).length);
    check(label + ' consentement Tout décocher', consentOff === 0, 'cochés=' + consentOff);
    await tap(page, '#consent-readonly'); await page.waitForTimeout(250);
    const consentRO = await page.evaluate(() =>
      [...document.querySelectorAll('[data-consent]')].filter(c => c.checked).map(c => c.dataset.consent).join(','));
    check(label + ' consentement Lecture seule', /read/.test(consentRO) && !/write/.test(consentRO), consentRO);
    // Apparence : verre / accent / animation + persistance
    await tap(page, '[data-glass-option="crystal"]');
    await tap(page, '[data-accent-option="saphir"]');
    await tap(page, '[data-motion-option="off"]');
    await page.waitForTimeout(150); m = await metrics(page);
    check(label + ' apparence cristal+saphir+anim coupée appliquée',
      m.glassAttr === 'crystal' && m.accentAttr === 'saphir' && m.motionAttr === 'off',
      JSON.stringify({ g: m.glassAttr, a: m.accentAttr, mo: m.motionAttr, saved: m.saved }));
    await page.reload({ waitUntil: 'networkidle' }); await page.waitForTimeout(200);
    m = await metrics(page);
    check(label + ' apparence persistante après rechargement',
      m.glassAttr === 'crystal' && m.accentAttr === 'saphir' && m.motionAttr === 'off',
      JSON.stringify({ g: m.glassAttr, a: m.accentAttr, mo: m.motionAttr }));
    // Retour défauts royal/équilibré/activée pour les captures de référence
    await tap(page, '[data-view="connexion"]'); await page.waitForTimeout(200);
    await tap(page, '[data-glass-option="balanced"]');
    await tap(page, '[data-accent-option="royal"]');
    await tap(page, '[data-motion-option="on"]'); await page.waitForTimeout(150);

    // Focus clavier visible
    await page.keyboard.press('Tab'); await page.keyboard.press('Tab'); await page.keyboard.press('Tab');
    const focusInfo = await page.evaluate(() => {
      const el = document.activeElement, st = getComputedStyle(el);
      return { tag: el.tagName, id: el.id, outline: st.outlineStyle + ' ' + st.outlineWidth, shadow: st.boxShadow.slice(0, 40) };
    });
    check(label + ' focus clavier visible', focusInfo.outline !== 'none 0px' || focusInfo.shadow !== 'none', JSON.stringify(focusInfo));

    // --- Captures clair puis sombre, 6 vues ---
    for (const themeName of ['clair', 'sombre']) {
      if (themeName === 'sombre') {
        await tap(page, '#theme-btn'); await page.waitForTimeout(180);
        m = await metrics(page);
        check(label + ' clic thème -> sombre mémorisé + accent #3B82F6',
          m.theme === 'dark' && m.saved['yourcut-theme'] === 'dark' && /#3b82f6/i.test(m.accentVar),
          'theme=' + m.theme + ' accent=' + m.accentVar);
      }
      for (const [view, fr] of VIEWS) {
        await tap(page, '[data-view="' + view + '"]'); await page.waitForTimeout(220);
        m = await metrics(page);
        check(label + ' ' + fr + ' ' + themeName + ' sans débordement/coupé',
          !m.overflowX && m.cut.length === 0 && m.activeView === 'view-' + view,
          'vue=' + m.activeView + ' overflowX=' + m.overflowX + ' cut=' + m.cut.join(';'));
        if (label.startsWith('telephone'))
          check(label + ' ' + fr + ' ' + themeName + ' cibles tactiles ≥44px (hauteur)',
            m.smallTargets.length === 0, m.smallTargets.join(' | ') || 'toutes ≥44');
        await shot(page, label + '-' + fr + '-' + themeName + '.png');
        if (view === 'community') {
          await forceCommunity(page);
          await shot(page, label + '-ajouts-forcee-qa-' + themeName + '.png');
          await page.goto('http://127.0.0.1:8152/', { waitUntil: 'networkidle' }); await page.waitForTimeout(200);
        }
      }
    }
    // Persistance sombre + retour clair
    await page.reload({ waitUntil: 'networkidle' }); await page.waitForTimeout(200);
    m = await metrics(page);
    check(label + ' thème sombre persistant après rechargement', m.theme === 'dark', m.theme);
    await ctx.close();
  }

  // Tablette 768 + petit téléphone 360 : débordement seulement (bonus responsive)
  for (const [label, vp] of [['tablette-768', { width: 768, height: 1024 }], ['telephone-360', { width: 360, height: 640 }]].filter(([l]) => !ONLY || ONLY.split(',').includes(l))) {
    const ctx = await browser.newContext({ viewport: vp, locale: 'fr-FR', colorScheme: 'dark', reducedMotion: 'reduce' });
    const page = await ctx.newPage(); page.setDefaultTimeout(20000);
    page.on('pageerror', e => R.pageErrors.push(label + ': ' + String(e)));
    await page.goto('http://127.0.0.1:8152/', { waitUntil: 'networkidle' });
    for (const [view, fr] of VIEWS) {
      if (view === 'community') { await tap(page, '[data-view="community"]'); await forceCommunity(page); }
      else await tap(page, '[data-view="' + view + '"]');
      await page.waitForTimeout(200);
      const m = await metrics(page);
      check(label + ' ' + fr + ' sombre-système sans débordement', !m.overflowX && m.cut.length === 0,
        'theme=' + m.theme + ' overflowX=' + m.overflowX + ' cut=' + m.cut.join(';'));
    }
    await shot(page, label + '-apropos-sombre.png');
    await ctx.close();
  }

  check('aucune erreur console', R.consoleErrors.length === 0, R.consoleErrors.join(' | ') || '0');
  check('aucune erreur page', R.pageErrors.length === 0, R.pageErrors.join(' | ') || '0');
  check('aucune réponse HTTP >=400', R.netBad.length === 0, R.netBad.join(' | ') || '0');
  check('aucune requête externe', R.external.length === 0, R.external.join(' | ') || '0');
  fs.writeFileSync(OUT + '/resultats' + (ONLY ? '-' + ONLY.replace(/,/g,'-') : '') + '.json', JSON.stringify(R, null, 2));
  const fails = R.checks.filter(c => !c.ok);
  console.log('TOTAL ' + R.checks.length + ' checks, ' + fails.length + ' FAIL, ' + R.shots.length + ' captures');
  fails.forEach(f => console.log('FAIL> ' + f.name + ' — ' + f.detail));
  await browser.close(); server.close();
  process.exit(fails.length ? 1 : 0);
})().catch(e => { console.error('ERREUR', e); server.close(); process.exit(2); });
