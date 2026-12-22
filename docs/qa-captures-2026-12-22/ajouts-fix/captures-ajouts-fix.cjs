/* Re-test P0 Ajouts après correction showView() (2026-12-22).
   Reproduction : node docs/qa-captures-2026-12-22/ajouts-fix/captures-ajouts-fix.cjs
   Serveur statique intégré sur 127.0.0.1:8153, aucun réseau externe attendu.
   Parcours par taille (390/1280) × thème (clair/sombre) :
   clic réel nav Ajouts -> capture -> clic À propos (sortie de vue) -> capture.
   + lien profond #community sur page fraîche (une fois par taille). */
const { chromium } = require('/home/hatch/workspace/local-browser/node_modules/playwright');
const fs = require('fs'), path = require('path'), http = require('http');
const OUT = __dirname;
const WEB = path.join(__dirname, '..', '..', '..', 'yourcut', 'web');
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
const R = { date: new Date().toISOString(), checks: [], consoleErrors: [], pageErrors: [], netBad: [], external: [], shots: [] };
function check(name, ok, detail) {
  R.checks.push({ name, ok: !!ok, detail: String(detail ?? '') });
  console.log((ok ? 'OK  ' : 'FAIL') + ' ' + name + ' — ' + detail);
}
async function activeViews(page) {
  return page.evaluate(() => [...document.querySelectorAll('.view:not([hidden])')].map(v => v.id));
}
async function shot(page, name) {
  await page.waitForTimeout(250);
  await page.screenshot({ path: OUT + '/' + name, animations: 'disabled', timeout: 45000, scale: 'css' });
  R.shots.push(name); console.log('SHOT ' + name);
}
function watch(page, tag) {
  page.on('console', m => { if (m.type() === 'error') R.consoleErrors.push(tag + ': ' + m.text()); });
  page.on('pageerror', e => R.pageErrors.push(tag + ': ' + e.message));
  page.on('response', r => { if (r.status() >= 400) R.netBad.push(tag + ': ' + r.status() + ' ' + r.url()); });
  page.on('request', r => { if (!r.url().startsWith('http://127.0.0.1:8153')) R.external.push(tag + ': ' + r.url()); });
}

(async () => {
  await new Promise(r => server.listen(8153, '127.0.0.1', r));
  const browser = await chromium.launch();
  for (const [label, vp, mobile] of [
    ['telephone-390', { width: 390, height: 844 }, true],
    ['bureau-1280', { width: 1280, height: 800 }, false],
  ]) {
    for (const [theme, scheme] of [['clair', 'light'], ['sombre', 'dark']]) {
      const tag = label + '-' + theme;
      const ctx = await browser.newContext({ viewport: vp, hasTouch: mobile, isMobile: mobile,
        locale: 'fr-FR', colorScheme: scheme, reducedMotion: 'reduce' });
      const page = await ctx.newPage();
      watch(page, tag);
      await page.goto('http://127.0.0.1:8153/', { waitUntil: 'load', timeout: 30000 });
      await page.waitForTimeout(600);
      const dataTheme = await page.evaluate(() => document.documentElement.getAttribute('data-theme'));
      check(tag + ' thème appliqué', scheme === 'dark' ? dataTheme === 'dark' : dataTheme !== 'dark', 'data-theme=' + dataTheme);
      // Clic réel sur la nav Ajouts (le geste qui donnait un écran vide)
      await page.locator('.nav-item[data-view="community"]').click({ timeout: 10000 });
      await page.waitForTimeout(400);
      let views = await activeViews(page);
      check(tag + ' clic Ajouts -> view-community seule visible',
        views.length === 1 && views[0] === 'view-community', JSON.stringify(views));
      const cards = await page.locator('#community-grid > *').count();
      check(tag + ' cartes Ajouts rendues', cards > 0, cards + ' cartes');
      const overflow = await page.evaluate(() => document.documentElement.scrollWidth > innerWidth + 1);
      check(tag + ' pas de débordement horizontal Ajouts', !overflow, 'overflowX=' + overflow);
      await shot(page, label + '-ajouts-' + theme + '.png');
      // Sortie de vue : Ajouts ne doit pas rester visible par-dessus À propos
      await page.locator('.nav-item[data-view="about"]').click({ timeout: 10000 });
      await page.waitForTimeout(400);
      views = await activeViews(page);
      check(tag + ' sortie Ajouts -> view-about seule visible',
        views.length === 1 && views[0] === 'view-about', JSON.stringify(views));
      await shot(page, label + '-apropos-apres-ajouts-' + theme + '.png');
      await ctx.close();
    }
    // Lien profond #community sur page fraîche
    const ctx = await browser.newContext({ viewport: vp, hasTouch: mobile, isMobile: mobile,
      locale: 'fr-FR', colorScheme: 'light', reducedMotion: 'reduce' });
    const page = await ctx.newPage();
    watch(page, label + '-hash');
    await page.goto('http://127.0.0.1:8153/#community', { waitUntil: 'load', timeout: 30000 });
    await page.waitForTimeout(600);
    const views = await activeViews(page);
    check(label + ' lien profond #community -> view-community seule visible',
      views.length === 1 && views[0] === 'view-community', JSON.stringify(views));
    await ctx.close();
  }
  await browser.close();
  server.close();
  check('0 erreur console', R.consoleErrors.length === 0, R.consoleErrors.join(' | ') || 'aucune');
  check('0 erreur page', R.pageErrors.length === 0, R.pageErrors.join(' | ') || 'aucune');
  check('0 réponse >=400', R.netBad.length === 0, R.netBad.join(' | ') || 'aucune');
  check('0 requête externe', R.external.length === 0, R.external.join(' | ') || 'aucune');
  fs.writeFileSync(OUT + '/resultats-ajouts-fix.json', JSON.stringify(R, null, 2));
  const fails = R.checks.filter(c => !c.ok).length;
  console.log('TOTAL ' + R.checks.length + ' checks, ' + fails + ' FAIL, ' + R.shots.length + ' captures');
  process.exit(fails ? 1 : 0);
})().catch(e => { console.error('ERREUR SCRIPT', e); process.exit(2); });
