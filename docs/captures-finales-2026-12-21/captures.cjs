/* Tâche 10 — captures finales YourCut PWA clair/sombre, téléphone + bureau.
   Reproduction : servir yourcut/web sur 127.0.0.1:8147 puis
   node docs/captures-finales-2026-12-21/captures.cjs
   Exercice réel : clic thème, ouverture projet -> Montage, nav Modèles/À propos,
   persistance thème après rechargement. Aucune vue Connexion (tâche 2). */
const { chromium } = require('/home/hatch/workspace/local-browser/node_modules/playwright');
const fs = require('fs');
const OUT = __dirname;
const BASE = 'http://127.0.0.1:8147/';
const R = { checks: [], consoleErrors: [], pageErrors: [], netBad: [], shots: [] };
function check(name, ok, detail) {
  R.checks.push({ name, ok: !!ok, detail: String(detail ?? '') });
  console.log((ok ? 'OK  ' : 'FAIL') + ' ' + name + ' — ' + detail);
}
async function shot(page, name) {
  // Fermer le snackbar transitoire pour une capture finale propre.
  const close = page.locator('#snackbar-close');
  if (await page.locator('#snackbar').isVisible().catch(() => false))
    await close.click({ timeout: 1500 }).catch(() => {}); // peut s'auto-fermer entre-temps
  await page.waitForTimeout(350);
  await page.screenshot({ path: OUT + '/' + name, animations: 'disabled', timeout: 60000 });
  R.shots.push(name); console.log('SHOT ' + name);
}
async function metrics(page) {
  return page.evaluate(() => {
    const de = document.documentElement;
    const cut = [];
    document.querySelectorAll('.nav-item,.chip,.btn,.project-card,.toolbar,.topbar,.tracks-card,.preview-card').forEach(el => {
      const r = el.getBoundingClientRect();
      if (r.width && el.offsetParent !== null && (r.left < -1 || r.right > innerWidth + 1))
        cut.push(el.className + ' ' + Math.round(r.left) + '..' + Math.round(r.right));
    });
    return {
      theme: de.getAttribute('data-theme'), lang: de.lang, title: document.title,
      overflowX: de.scrollWidth > innerWidth + 1, cut,
      brand: document.querySelector('.brand-name').textContent.trim(),
      navLabels: [...document.querySelectorAll('.nav-label')].map(e => e.textContent.trim()),
      bodyBg: getComputedStyle(document.body).backgroundColor,
      bodyColor: getComputedStyle(document.body).color,
      savedTheme: (() => { try { return localStorage.getItem('yourcut-theme'); } catch (e) { return null; } })(),
    };
  });
}

(async () => {
  const browser = await chromium.launch();
  for (const [label, vp, mobile] of [
    ['telephone-390', { width: 390, height: 844 }, true],
    ['bureau-1280', { width: 1280, height: 800 }, false],
  ]) {
    const ctx = await browser.newContext({
      viewport: vp, hasTouch: mobile, isMobile: mobile, locale: 'fr-FR',
      colorScheme: 'light', reducedMotion: 'reduce',
    });
    const page = await ctx.newPage();
    page.on('console', m => { if (m.type() === 'error') R.consoleErrors.push(label + ': ' + m.text()); });
    page.on('pageerror', e => R.pageErrors.push(label + ': ' + String(e)));
    page.on('response', r => { if (r.status() >= 400) R.netBad.push(label + ' ' + r.status() + ' ' + r.url()); });

    await page.goto(BASE, { waitUntil: 'networkidle' });
    // Premier lancement = accueil Connexion (tâche 2) : aller aux Projets.
    await page.locator('[data-view="projects"]').click();
    await page.waitForSelector('#view-projects:not([hidden]) .project-card');
    let m = await metrics(page);
    check(label + ' thème clair initial', m.theme === 'light', JSON.stringify(m));
    check(label + ' français actif (lang)', m.lang === 'fr', m.lang);
    check(label + ' identité YourCut', /YourCut/.test(m.brand) && /YourCut/.test(m.title), m.brand + ' | ' + m.title);
    check(label + ' nav française', m.navLabels.join(',') === 'Projets,Montage,Modèles,Quantum,À propos', m.navLabels.join(','));
    check(label + ' clair sans débordement', !m.overflowX && m.cut.length === 0, 'overflowX=' + m.overflowX + ' cut=' + m.cut.join(';'));
    await shot(page, label + '-projets-clair.png');

    // Ouvrir le premier projet -> vue Montage (clair)
    await page.locator('.project-card .btn').first().click();
    await page.waitForSelector('#view-timeline:not([hidden]) .clip-block');
    m = await metrics(page);
    const montageTitle = await page.locator('#timeline-title').textContent();
    check(label + ' Montage clair ouvert', montageTitle.trim() === 'Montage' && m.theme === 'light', montageTitle + ' theme=' + m.theme);
    check(label + ' Montage clair sans débordement', !m.overflowX && m.cut.length === 0, 'overflowX=' + m.overflowX + ' cut=' + m.cut.join(';'));
    await shot(page, label + '-montage-clair.png');

    // Basculer en sombre par le vrai bouton
    await page.locator('#theme-btn').click();
    m = await metrics(page);
    check(label + ' clic thème -> sombre + mémorisé', m.theme === 'dark' && m.savedTheme === 'dark', JSON.stringify({ theme: m.theme, saved: m.savedTheme }));
    await shot(page, label + '-montage-sombre.png');

    await page.locator('[data-view="projects"]').click();
    await page.waitForSelector('#view-projects:not([hidden]) .project-card');
    await shot(page, label + '-projets-sombre.png');

    await page.locator('[data-view="templates"]').click();
    await page.waitForTimeout(500);
    m = await metrics(page);
    check(label + ' Modèles sombre sans débordement', !m.overflowX && m.cut.length === 0, 'overflowX=' + m.overflowX + ' cut=' + m.cut.join(';'));
    await shot(page, label + '-modeles-sombre.png');

    // Persistance après rechargement, puis retour clair
    await page.reload({ waitUntil: 'networkidle' });
    await page.locator('[data-view="projects"]').click();
    await page.waitForSelector('#view-projects:not([hidden]) .project-card');
    m = await metrics(page);
    check(label + ' thème sombre persistant après rechargement', m.theme === 'dark', m.theme);
    await page.locator('#theme-btn').click();
    m = await metrics(page);
    check(label + ' clic thème -> clair + mémorisé', m.theme === 'light' && m.savedTheme === 'light', JSON.stringify({ theme: m.theme, saved: m.savedTheme }));
    await page.locator('[data-view="about"]').click();
    await shot(page, label + '-apropos-clair.png');
    await page.locator('[data-view="templates"]').click();
    await page.waitForTimeout(500);
    const chip = await page.locator('[data-template-category="lower-third"]').textContent();
    check(label + ' libellé français Bandeaux bas', chip.trim() === 'Bandeaux bas', chip.trim());
    await shot(page, label + '-modeles-clair.png');
    await ctx.close();
  }
  check('aucune erreur console', R.consoleErrors.length === 0, R.consoleErrors.join(' | ') || '0');
  check('aucune erreur page', R.pageErrors.length === 0, R.pageErrors.join(' | ') || '0');
  check('aucune réponse HTTP >=400', R.netBad.length === 0, R.netBad.join(' | ') || '0');
  fs.writeFileSync(OUT + '/resultats.json', JSON.stringify(R, null, 2));
  const fails = R.checks.filter(c => !c.ok).length;
  console.log('TOTAL ' + R.checks.length + ' checks, ' + fails + ' FAIL, ' + R.shots.length + ' captures');
  await browser.close();
  process.exit(fails ? 1 : 0);
})().catch(e => { console.error('ERREUR', e); process.exit(2); });
