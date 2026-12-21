import { createRequire } from 'module';
const require = createRequire('/home/hatch/workspace/local-browser/package.json');
const { chromium } = require('playwright');
import http from 'http'; import fs from 'fs'; import path from 'path';
const root='/home/hatch/workspace/YourCut-ai/yourcut/web';
const out='/home/hatch/workspace/YourCut-ai/docs/captures/ui-connexion-2026-12-21';
const mime={'.html':'text/html','.css':'text/css','.js':'text/javascript','.json':'application/json','.svg':'image/svg+xml','.png':'image/png','.webmanifest':'application/manifest+json'};
const srv=http.createServer((req,res)=>{let p=decodeURIComponent(new URL(req.url,'http://x').pathname); if(p==='/')p='/index.html'; const f=path.join(root,p); if(!f.startsWith(root)||!fs.existsSync(f)){res.writeHead(404);return res.end('nf')} res.writeHead(200,{'content-type':mime[path.extname(f)]||'application/octet-stream'}); fs.createReadStream(f).pipe(res);});
await new Promise(r=>srv.listen(0,'127.0.0.1',r));
const base=`http://127.0.0.1:${srv.address().port}`;
const browser=await chromium.launch(); const report=[];
async function shot(w,h,theme,hash,name,localFirst){
  const ctx=await browser.newContext({viewport:{width:w,height:h}});
  const pg=await ctx.newPage(); const errs=[];
  pg.on('console',m=>{if(m.type()==='error')errs.push(m.text())});
  pg.on('pageerror',e=>errs.push(e.message));
  await pg.addInitScript(([t,l])=>{try{localStorage.setItem('yourcut-theme',t); if(l)localStorage.setItem('yourcut-accueil-choix','local')}catch(e){}},[theme,!!localFirst]);
  await pg.goto(base+'/'+hash,{waitUntil:'networkidle'}); await pg.waitForTimeout(700);
  const info=await pg.evaluate(()=>{const r=id=>{const e=document.getElementById(id);if(!e)return null;const b=e.getBoundingClientRect();return {top:Math.round(b.top),bottom:Math.round(b.bottom),disabled:e.disabled}};
    return {lang:document.documentElement.lang,theme:document.documentElement.dataset.theme,welcome:document.body.dataset.welcome,
    view:document.querySelector('.view:not([hidden])').id,overflow:document.documentElement.scrollWidth-innerWidth,
    email:document.getElementById('accueil-email').value,create:r('accueil-create'),signin:r('accueil-signin'),local:r('accueil-local'),
    nav:[...document.querySelectorAll('.nav-label')].map(e=>e.textContent),h1:document.querySelector('.view:not([hidden]) h1')?.textContent}});
  await pg.screenshot({path:`${out}/${name}.png`});
  report.push({name,viewport:`${w}x${h}`,...info,errs}); await ctx.close();
}
await shot(1440,900,'light','','01-accueil-clair-desktop');
await shot(1440,900,'dark','','02-accueil-sombre-desktop');
await shot(390,844,'light','','03-accueil-clair-mobile');
await shot(390,844,'dark','','04-accueil-sombre-mobile');
await shot(1440,900,'light','#timeline','05-montage-clair-desktop',true);
await shot(1440,900,'dark','#timeline','06-montage-sombre-desktop',true);
await shot(390,844,'light','#timeline','07-montage-clair-mobile',true);
await shot(768,1024,'light','','08-accueil-clair-tablette');
console.log(JSON.stringify(report,null,1));
await browser.close(); srv.close();
