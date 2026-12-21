/* Captures + preuve d'interaction tâche 12d (UI appairage), 100 % local.
   Sert yourcut/web sur 127.0.0.1, ouvre #connexion, saisit un code
   factice, clique Appairer, vérifie l'état honnête (non branché,
   code effacé, Pause/Révoquer désactivés, zéro requête externe).
   Lancer : node docs/captures/ui-appairage-2026-12-21/captures.mjs */
import { createRequire } from 'module';
const require = createRequire('/home/hatch/workspace/local-browser/package.json');
const { chromium } = require('playwright');
import http from 'http'; import fs from 'fs'; import path from 'path';
const root = '/home/hatch/workspace/YourCut-ai/yourcut/web';
const out = '/home/hatch/workspace/YourCut-ai/docs/captures/ui-appairage-2026-12-21';
const mime = {'.html':'text/html','.css':'text/css','.js':'text/javascript','.json':'application/json','.svg':'image/svg+xml','.png':'image/png','.webmanifest':'application/manifest+json'};
const srv = http.createServer((req,res)=>{let p=decodeURIComponent(new URL(req.url,'http://x').pathname); if(p==='/')p='/index.html'; const f=path.join(root,p); if(!f.startsWith(root)||!fs.existsSync(f)){res.writeHead(404);return res.end('nf')} res.writeHead(200,{'content-type':mime[path.extname(f)]||'application/octet-stream'}); fs.createReadStream(f).pipe(res);});
await new Promise(r=>srv.listen(0,'127.0.0.1',r));
const base = `http://127.0.0.1:${srv.address().port}`;
const browser = await chromium.launch();
const report = [];
async function shot(w,h,theme,name){
  const ctx = await browser.newContext({viewport:{width:w,height:h}});
  const pg = await ctx.newPage(); const errs=[]; const externes=[];
  pg.on('console',m=>{if(m.type()==='error')errs.push(m.text())});
  pg.on('pageerror',e=>errs.push(e.message));
  pg.on('request',r=>{ if(!r.url().startsWith(base) && !r.url().startsWith('data:')) externes.push(r.url()); });
  await pg.addInitScript(t=>{try{localStorage.setItem('yourcut-theme',t);localStorage.setItem('yourcut-accueil-choix','local')}catch(e){}},theme);
  await pg.goto(base+'/#connexion',{waitUntil:'networkidle'}); await pg.waitForTimeout(500);
  const avant = await pg.evaluate(()=>({
    etat: document.getElementById('link-state').textContent,
    pauseDisabled: document.getElementById('link-pause').disabled,
    revokeDisabled: document.getElementById('link-revoke').disabled,
    forgetHidden: document.getElementById('link-forget').hidden,
    appairerDisabled: document.getElementById('link-continue').disabled,
    overflow: document.documentElement.scrollWidth-innerWidth }));
  await pg.fill('#link-code','ABCD-EFGH');
  const apresSaisie = await pg.evaluate(()=>document.getElementById('link-continue').disabled);
  await pg.click('#link-continue'); await pg.waitForTimeout(400);
  const apres = await pg.evaluate(()=>({
    codeChamp: document.getElementById('link-code').value,
    note: document.getElementById('link-note').textContent,
    etat: document.getElementById('link-state').textContent,
    journal: document.getElementById('connexion-journal').firstElementChild.textContent }));
  await pg.evaluate(()=>document.getElementById('link-state').scrollIntoView({block:'center'}));
  await pg.waitForTimeout(300);
  await pg.screenshot({path:`${out}/${name}.png`});
  report.push({name,viewport:`${w}x${h}`,theme,avant,appairerApresSaisieDisabled:apresSaisie,apres,externes,errs});
  await ctx.close();
}
await shot(1440,900,'light','01-appairage-clair-desktop');
await shot(1440,900,'dark','02-appairage-sombre-desktop');
await shot(390,844,'light','03-appairage-clair-mobile');
await shot(390,844,'dark','04-appairage-sombre-mobile');
console.log(JSON.stringify(report,null,1));
await browser.close(); srv.close();
