/* Captures rapides bureau (machine saturée par les 20 agents : le parcours
   complet captures.cjs dépasse les timeouts sur bureau, voir RAPPORT.md).
   Navigation par clic DOM, thème préréglé en localStorage, mêmes vues. */
const { chromium } = require('/home/hatch/workspace/local-browser/node_modules/playwright');
const fs = require('fs'), path = require('path'), http = require('http');
const OUT = __dirname, WEB = path.join(__dirname, '..', '..', 'yourcut', 'web');
const MIME = { '.html':'text/html', '.css':'text/css', '.js':'text/javascript', '.json':'application/json',
  '.webmanifest':'application/manifest+json', '.svg':'image/svg+xml', '.png':'image/png' };
const server = http.createServer((req, res) => {
  let p = decodeURIComponent(new URL(req.url, 'http://x').pathname); if (p === '/') p = '/index.html';
  const f = path.join(WEB, p);
  if (!f.startsWith(WEB) || !fs.existsSync(f) || fs.statSync(f).isDirectory()) { res.writeHead(404); return res.end(); }
  res.writeHead(200, { 'Content-Type': MIME[path.extname(f)] || 'application/octet-stream' });
  fs.createReadStream(f).pipe(res);
});
const VIEWS = [['projects','projets'],['timeline','montage'],['templates','modeles'],
               ['community','ajouts'],['connexion','quantum'],['about','apropos']];
(async () => {
  await new Promise(r => server.listen(8154, '127.0.0.1', r));
  const browser = await chromium.launch();
  const R = { checks: [], shots: [], consoleErrors: [], pageErrors: [] };
  for (const [theme, fr] of [['light','clair'],['dark','sombre']].filter(([t]) => !process.env.THEME || process.env.THEME === t)) {
    const ctx = await browser.newContext({ viewport: { width: 1280, height: 800 },
      locale: 'fr-FR', colorScheme: theme, reducedMotion: 'reduce' });
    await ctx.addInitScript(t => { try { localStorage.setItem('yourcut-theme', t); } catch (e) {} }, theme);
    const page = await ctx.newPage(); page.setDefaultTimeout(30000);
    page.on('console', m => { if (m.type() === 'error') R.consoleErrors.push(fr + ': ' + m.text()); });
    page.on('pageerror', e => R.pageErrors.push(fr + ': ' + String(e)));
    await page.goto('http://127.0.0.1:8154/', { waitUntil: 'domcontentloaded' });
    await page.waitForTimeout(2500);
    // Ouvrir un projet pour peupler Montage
    await page.evaluate(() => document.querySelector('[data-view="projects"]').click());
    await page.waitForTimeout(1200);
    await page.evaluate(() => { const b = document.querySelector('.project-card .btn'); if (b) b.click(); });
    await page.waitForTimeout(800);
    for (const [view, name] of VIEWS.filter(([v]) => !process.env.VIEWS || process.env.VIEWS.split(',').includes(v))) {
      await page.evaluate(v => document.querySelector('[data-view="' + v + '"]').click(), view);
      await page.waitForTimeout(700);
      const m = await page.evaluate(() => ({
        theme: document.documentElement.getAttribute('data-theme'),
        active: (document.querySelector('.view:not([hidden])') || {}).id || null,
        overflowX: document.documentElement.scrollWidth > innerWidth + 1,
        primary: getComputedStyle(document.documentElement).getPropertyValue('--primary').trim(),
      }));
      const ok = m.theme === theme && m.active === 'view-' + view && !m.overflowX;
      R.checks.push({ name: 'bureau-1280 ' + name + ' ' + fr, ok, detail: JSON.stringify(m) });
      console.log((ok ? 'OK  ' : 'FAIL') + ' bureau ' + name + ' ' + fr + ' ' + JSON.stringify(m));
      await page.screenshot({ path: OUT + '/bureau-1280-' + name + '-' + fr + '.png', animations: 'disabled', timeout: 60000 });
      R.shots.push('bureau-1280-' + name + '-' + fr + '.png');
      if (view === 'community') {
        await page.evaluate(() => document.querySelectorAll('.view').forEach(v => { v.hidden = v.id !== 'view-community'; }));
        await page.waitForTimeout(500);
        await page.screenshot({ path: OUT + '/bureau-1280-ajouts-forcee-qa-' + fr + '.png', animations: 'disabled', timeout: 60000 });
        R.shots.push('bureau-1280-ajouts-forcee-qa-' + fr + '.png');
      }
    }
    await ctx.close();
  }
  fs.writeFileSync(OUT + '/resultats-bureau-rapide-' + (process.env.THEME||'tous') + '-' + (process.env.VIEWS||'toutes').replace(/,/g,'-') + '.json', JSON.stringify(R, null, 2));
  console.log('TOTAL ' + R.checks.length + ' checks, ' + R.checks.filter(c => !c.ok).length + ' FAIL, ' + R.shots.length + ' captures, console=' + R.consoleErrors.length + ' page=' + R.pageErrors.length);
  await browser.close(); server.close();
})().catch(e => { console.error('ERREUR', e); server.close(); process.exit(2); });
