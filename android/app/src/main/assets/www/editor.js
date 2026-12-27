/* YourCut — éditeur unifié 7 modes (vue #editor).
   Adapté le 2026-12-26 du candidat testé integration-candidate/web/app.js :
   ids préfixés ed-*, classes yc-*, requêtes scopées à la vue, projet
   local validé, boucle en pause vue masquée. Le reste du site (OAuth
   Quantum, PWA, vues démo/catalogues) reste dans app.js, inchangé.
   Projet et position du bouton rond : localStorage de cet appareil
   uniquement ; aucun token ici. Export dans chaque mode, pas de mode
   IA/MCP ni Export séparé. */
(function () {
'use strict';
const Core = window.YourCutCore;
const root = document.getElementById('view-editor');
if (!root || !window.YourCutCore) return;
const $ = s => root.querySelector(s);
let project;
try { project = JSON.parse(localStorage.getItem('yourcut-unified-project') || 'null'); } catch { project = null; }
if (!project || !Array.isArray(project.clips) || !project.clips.length ||
    !Core.MODES.some(m => m.id === project.activeMode)) project = Core.createProject();
let selectedClipId = project.clips[0]?.id;
let draft = { title: 'Élément', text: 'YourCut', duration: 3, params: {} };
let playing = false, lastTick = 0, audioCtx = null, importedAudio = null;

const modeFields = {
  montage: [['text','Texte du clip','text'],['duration','Durée (s)','number'],['transition','Transition','select:aucune,fondu,glissement,zoom'],['color','Couleur','color']],
  animation: [['text','Texte animé','text'],['duration','Durée (s)','number'],['easing','Courbe','select:smooth,linear,spring,bounce,elastic'],['scale','Zoom final','number']],
  sound: [['text','Nom du son','text'],['duration','Durée (s)','number'],['frequency','Fréquence / note de base','number'],['tempo','Tempo BPM','number'],['gain','Volume 0–1','number']],
  photo: [['text','Texte design','text'],['duration','Durée dans Montage','number'],['brightness','Luminosité %','number'],['contrast','Contraste %','number'],['saturation','Saturation %','number']],
  vfx: [['text','Texte VFX','text'],['duration','Durée (s)','number'],['particles','Particules','number'],['rotation','Rotation 3D','number'],['glow','Glow','number']],
  capcut: [['text','Accroche + sous-titres','text'],['duration','Durée Short (s)','number'],['filter','Filtre','select:vivid,chaud,froid,mono'],['captionStyle','Sous-titres','select:karaoke,bloc,minimal']],
  motion: [['text','Texte / logo','text'],['duration','Durée (s)','number'],['effect','Effet','select:glow,shake,blur,echo'],['easing','Courbe keyframes','select:smooth,spring,elastic,bounce,linear'],['rotation','Rotation','number']]
};
const defaults = {
  montage:{text:'Nouveau plan',duration:3,transition:'fondu',color:'#1d4ed8'},
  animation:{text:'Animation Quantum',duration:3,easing:'spring',scale:1.2},
  sound:{text:'Beat Quantum',duration:4,frequency:220,tempo:120,gain:.5},
  photo:{text:'INCROYABLE !',duration:4,brightness:110,contrast:125,saturation:140},
  vfx:{text:'ÉNERGIE',duration:4,particles:140,rotation:35,glow:28},
  capcut:{text:'Attends la fin…',duration:5,filter:'vivid',captionStyle:'karaoke'},
  motion:{text:'YourCut',duration:2.5,effect:'glow',easing:'elastic',rotation:12}
};
const hints = {
  montage:'Timeline centrale : tous les résultats des autres modes reviennent ici comme clips éditables.',
  animation:'Base Animation existante : couches, texte, zoom et courbes. Ajoute le résultat au Montage.',
  sound:'Base Sound existante : génère/écoute un beat, règle tempo/volume, puis ajoute la piste audio au Montage.',
  photo:'Design/miniature : importe une image ou pars du fond Quantum, règle les filtres et le texte.',
  vfx:'Particules, cube 3D dessiné en temps réel, rotation et glow.',
  capcut:'Nouveau mode reprenant l’esprit CapCraft (interface type CapCut) en réimplémentation propre clean-room, aucun code AGPL copié : Short vertical, accroche, sous-titres mot à mot, filtre.',
  motion:'Nouveau mode reprenant l’esprit AbsentMotion : couches, keyframes, courbes et effets.'
};

function save(){ localStorage.setItem('yourcut-unified-project', JSON.stringify(project)); }
function toast(msg){ const t=$('#ed-toast'); t.textContent=msg; t.classList.add('yc-show'); setTimeout(()=>t.classList.remove('yc-show'),2600); }
function esc(s){ return String(s??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c])); }
function currentMode(){ return Core.modeById(project.activeMode); }
function selectedClip(){ return project.clips.find(c=>c.id===selectedClipId); }

function renderModes(){
  $('#ed-mode-grid').innerHTML = Core.MODES.map(m=>`<button type="button" class="yc-mode-choice ${m.id===project.activeMode?'yc-active':''}" data-mode="${m.id}"><span class="yc-mode-dot" style="background:${m.color}">${m.icon}</span><span><b>${esc(m.short)}</b><br><small>${m.central?'centre connecté':m.existing?'base existante':'nouveau mode'}</small></span></button>`).join('');
  root.querySelectorAll('[data-mode]').forEach(b=>b.onclick=()=>switchMode(b.dataset.mode));
  const m=currentMode(); $('#ed-fab').textContent=m.icon; $('#ed-fab').style.background=`linear-gradient(145deg,${m.color},#7c3aed)`;
  $('#ed-mode-label').textContent=m.name; $('#ed-stage-mode').textContent=m.name;
}
function switchMode(id, keepDraft=false){
  Core.executeCommand(project,'yourcut.mode.switch',{mode:id});
  if(!keepDraft) draft={title:currentMode().short,text:defaults[id].text,duration:defaults[id].duration,params:{...defaults[id]}};
  $('#ed-popover').hidden=true; renderAll(); save();
}
function fieldHtml([key,label,type]){
  const val = key==='text'?draft.text:key==='duration'?draft.duration:(draft.params[key]??defaults[project.activeMode][key]??'');
  if(type.startsWith('select:')) return `<div class="yc-field"><label>${label}</label><select data-field="${key}">${type.slice(7).split(',').map(o=>`<option ${o==val?'selected':''}>${o}</option>`).join('')}</select></div>`;
  return `<div class="yc-field"><label>${label}</label><input data-field="${key}" type="${type}" value="${esc(val)}" ${type==='number'?'step="any"':''}></div>`;
}
function renderPanel(){
  const m=currentMode();
  $('#ed-panel').innerHTML=`<div class="yc-head"><div><h2>${esc(m.name)}</h2><p>${esc(hints[m.id])}</p></div><span>${m.existing?'base existante':'nouveau'}</span></div>
  <div class="yc-grid">${modeFields[m.id].map(fieldHtml).join('')}</div>
  <div class="yc-actions">
    ${m.id==='sound'?'<button id="ed-preview-sound" type="button">▶ Écouter</button>':''}
    <button id="ed-add-draft" class="yc-primary" type="button">${m.id==='montage'?'Ajouter le clip':'Ajouter au Montage'}</button>
    <button id="ed-export-mode" type="button">Exporter ce mode</button>
  </div><p class="yc-hint">Export disponible ici aussi : vidéo WebM de l’aperçu, PNG, WAV pour Sound, JSON projet. Aucun mode Export séparé.</p>`;
  root.querySelectorAll('[data-field]').forEach(el=>el.oninput=()=>{
    const k=el.dataset.field; let v=el.type==='number'?Number(el.value):el.value;
    if(k==='text')draft.text=v; else if(k==='duration')draft.duration=v; else draft.params[k]=v;
    drawStage();
  });
  $('#ed-add-draft').onclick=()=>{
    const clip=Core.addElementToMontage(project,m.id,{...draft,title:draft.title||m.short,type:m.id==='sound'?'audio':m.id});
    selectedClipId=clip.id; draft={title:'Montage',text:defaults.montage.text,duration:3,params:{...defaults.montage}};
    renderAll(); save(); toast('Ajouté au Montage central');
  };
  $('#ed-export-mode').onclick=exportCurrent;
  const ps=$('#ed-preview-sound'); if(ps)ps.onclick=previewSound;
}
function renderTemplates(){
  $('#ed-templates').innerHTML=Core.TEMPLATES.map(t=>{const m=Core.modeById(t.mode);return `<button type="button" class="yc-template-card" data-template="${t.id}"><span>${esc(t.category)} · ${esc(m.short)}</span><b>${esc(t.name)}</b><span>${esc(t.text)}</span><span>Ouvrir et modifier →</span></button>`}).join('');
  root.querySelectorAll('[data-template]').forEach(b=>b.onclick=()=>{
    const applied=Core.executeCommand(project,'yourcut.template.apply',{templateId:b.dataset.template});
    draft={...applied.draft,params:{...applied.draft.params}};
    if(applied.template.mode==='capcut'){project.ratio='9:16';$('#ed-ratio').value='9:16';}
    renderAll(); save(); toast(`Template ouvert dans ${currentMode().short}`);
    $('#ed-panel').scrollIntoView({behavior:'smooth',block:'start'});
  });
}
function renderTimeline(){
  const duration=Math.max(10,Core.projectDuration(project));
  const tracks=['V2','V1','A1'];
  $('#ed-tracks').innerHTML=tracks.map(track=>`<div class="yc-track"><span class="yc-track-name">${track}</span><div class="yc-lane">${project.clips.filter(c=>c.track===track).map(c=>`<div class="yc-clip ${c.id===selectedClipId?'yc-selected':''}" data-clip="${c.id}" title="${esc(c.title)}" style="left:${c.start/duration*100}%;width:${Math.max(8,c.duration/duration*100)}%;background:${esc(c.color)}">${esc(c.title)} · ${esc(Core.modeById(c.sourceMode).short)}</div>`).join('')}</div></div>`).join('');
  root.querySelectorAll('[data-clip]').forEach(el=>el.onclick=()=>{selectedClipId=el.dataset.clip;project.playhead=selectedClip().start;renderAll();});
  const c=selectedClip();
  $('#ed-clip-editor').innerHTML=c?`
    <div class="yc-field"><label>Titre</label><input id="ed-ce-title" value="${esc(c.title)}"></div>
    <div class="yc-field"><label>Texte</label><input id="ed-ce-text" value="${esc(c.text)}"></div>
    <div class="yc-field"><label>Début</label><input id="ed-ce-start" type="number" step="0.1" value="${c.start}"></div>
    <div class="yc-field"><label>Durée</label><input id="ed-ce-duration" type="number" step="0.1" value="${c.duration}"></div>
    <div class="yc-actions"><button id="ed-ce-duplicate" type="button">Dupliquer</button><button id="ed-ce-split" type="button">Couper au milieu</button><button id="ed-ce-delete" type="button">Supprimer</button></div>`
    :'<p class="yc-hint">Aucun clip sélectionné.</p>';
  if(c){
    const upd=(k,v)=>{Core.executeCommand(project,'yourcut.clip.update',{id:c.id,[k]:v});renderTimeline();drawStage();save();};
    $('#ed-ce-title').oninput=e=>upd('title',e.target.value); $('#ed-ce-text').oninput=e=>upd('text',e.target.value);
    $('#ed-ce-start').oninput=e=>upd('start',Number(e.target.value)); $('#ed-ce-duration').oninput=e=>upd('duration',Number(e.target.value));
    $('#ed-ce-delete').onclick=()=>{Core.executeCommand(project,'yourcut.clip.delete',{id:c.id});selectedClipId=project.clips[0]?.id;renderAll();save();};
    $('#ed-ce-duplicate').onclick=()=>{const n=Core.addClip(project,{...c,id:undefined,start:c.start+c.duration,params:{...c.params}});selectedClipId=n.id;renderAll();save();};
    $('#ed-ce-split').onclick=()=>{const half=c.duration/2;c.duration=half;const n=Core.addClip(project,{...c,id:undefined,start:c.start+half,duration:half,params:{...c.params}});selectedClipId=n.id;renderAll();save();};
  }
  $('#ed-scrub').max=1000; $('#ed-scrub').value=project.playhead/duration*1000;
  $('#ed-time').textContent=`${project.playhead.toFixed(1)}s / ${Core.projectDuration(project).toFixed(1)}s`;
}
function activeClipAt(t){ return [...project.clips].filter(c=>t>=c.start&&t<=c.start+c.duration&&c.track!=='A1').sort((a,b)=>b.track.localeCompare(a.track))[0]; }
function drawStage(){
  const canvas=$('#ed-canvas'),ctx=canvas.getContext('2d'),W=canvas.width,H=canvas.height;
  const mode=project.activeMode,t=project.playhead;
  const clip=mode==='montage'?activeClipAt(t):null;
  const text=mode==='montage'?(clip?.text||'Montage YourCut'):draft.text;
  const p=mode==='montage'?(clip?.params||{}):draft.params;
  const local=clip?Math.min(1,Math.max(0,(t-clip.start)/clip.duration)):((t%(draft.duration||3))/(draft.duration||3));
  const e=Core.easingValue(p.easing||'smooth',local);
  const grad=ctx.createLinearGradient(0,0,W,H);grad.addColorStop(0,'#060a14');grad.addColorStop(.55,clip?.color||currentMode().color);grad.addColorStop(1,'#120826');
  ctx.fillStyle=grad;ctx.fillRect(0,0,W,H);
  if(mode==='photo'){ctx.filter=`brightness(${p.brightness||100}%) contrast(${p.contrast||100}%) saturate(${p.saturation||100}%)`;}
  if(mode==='capcut'&&p.filter==='mono')ctx.filter='grayscale(1)';
  if(mode==='capcut'&&p.filter==='vivid')ctx.filter='saturate(1.5) contrast(1.15)';
  // decorative orbs / particles
  const count=mode==='vfx'?Number(p.particles||100):45;
  for(let i=0;i<count;i++){const x=(i*97+t*(20+i%40))%W,y=(i*61+Math.sin(t+i)*30+H)%H;ctx.beginPath();ctx.arc(x,y,mode==='vfx'?3+(i%5):2+(i%4),0,7);ctx.fillStyle=`rgba(147,197,253,${.25+(i%5)/10})`;ctx.fill();}
  ctx.filter='none';
  if(mode==='vfx')drawCube(ctx,W/2,H/2,150,(p.rotation||30)*Math.PI/180+t*.7,p.glow||20);
  if(mode==='sound')drawWave(ctx,W,H,p);
  const shake=(mode==='motion'&&p.effect==='shake')?Math.sin(t*45)*10:0;
  const scale=mode==='animation'||mode==='motion'?.75+e*.45:1;
  ctx.save();ctx.translate(W/2+shake,H/2);ctx.scale(scale,scale);ctx.rotate(((p.rotation||0)*e)*Math.PI/180*(mode==='motion'?.25:0));
  if(mode==='motion'&&p.effect==='glow'){ctx.shadowColor='#a78bfa';ctx.shadowBlur=45;}
  if(mode==='motion'&&p.effect==='blur')ctx.filter=`blur(${Math.max(0,8*(1-e))}px)`;
  ctx.fillStyle='rgba(8,15,32,.72)';roundRect(ctx,-W*.36,-105,W*.72,210,28);ctx.fill();
  ctx.strokeStyle='rgba(147,197,253,.65)';ctx.stroke();
  ctx.fillStyle='#fff';ctx.textAlign='center';ctx.textBaseline='middle';
  ctx.font=`800 ${mode==='capcut'?64:58}px system-ui`;wrapText(ctx,text||'YourCut',0,-12,W*.64,68);
  ctx.font='600 25px system-ui';ctx.fillStyle='#bfdbfe';ctx.fillText(currentMode().name,0,72);
  ctx.restore();
  if(mode==='capcut')drawCaptions(ctx,W,H,text,local,p.captionStyle);
  if(mode==='motion')drawGraph(ctx,W,H,p.easing);
}
function roundRect(ctx,x,y,w,h,r){ctx.beginPath();ctx.moveTo(x+r,y);ctx.arcTo(x+w,y,x+w,y+h,r);ctx.arcTo(x+w,y+h,x,y+h,r);ctx.arcTo(x,y+h,x,y,r);ctx.arcTo(x,y,x+w,y,r);ctx.closePath();}
function wrapText(ctx,text,x,y,max,lh){const words=String(text).split(/\s+/);let line='',yy=y;for(const w of words){const test=line?line+' '+w:w;if(ctx.measureText(test).width>max&&line){ctx.fillText(line,x,yy);line=w;yy+=lh;}else line=test;}ctx.fillText(line,x,yy);}
function drawCaptions(ctx,W,H,text,progress,style){const words=String(text).split(/\s+/).filter(Boolean);const active=Math.min(words.length-1,Math.floor(progress*words.length));ctx.font='800 42px system-ui';ctx.textAlign='center';let x=W/2-(words.join(' ').length*13);words.forEach((w,i)=>{ctx.fillStyle=i===active&&style==='karaoke'?'#fde047':'#fff';ctx.fillText(w,x,H-70);x+=ctx.measureText(w+' ').width;});}
function drawWave(ctx,W,H,p){ctx.strokeStyle='#4ade80';ctx.lineWidth=5;ctx.beginPath();for(let x=0;x<W;x+=8){const y=H*.72+Math.sin(x*.025+project.playhead*8)*55*Math.sin(x/W*Math.PI);x===0?ctx.moveTo(x,y):ctx.lineTo(x,y);}ctx.stroke();}
function drawCube(ctx,cx,cy,s,a,glow){const pts=[[-1,-1,-1],[1,-1,-1],[1,1,-1],[-1,1,-1],[-1,-1,1],[1,-1,1],[1,1,1],[-1,1,1]].map(([x,y,z])=>{const rx=x*Math.cos(a)-z*Math.sin(a),rz=x*Math.sin(a)+z*Math.cos(a);const ry=y*Math.cos(a*.6)-rz*Math.sin(a*.6);return[cx+rx*s,cy+ry*s];});ctx.save();ctx.shadowColor='#ec4899';ctx.shadowBlur=glow;ctx.strokeStyle='#f9a8d4';ctx.lineWidth=5;[[0,1],[1,2],[2,3],[3,0],[4,5],[5,6],[6,7],[7,4],[0,4],[1,5],[2,6],[3,7]].forEach(([a,b])=>{ctx.beginPath();ctx.moveTo(...pts[a]);ctx.lineTo(...pts[b]);ctx.stroke();});ctx.restore();}
function drawGraph(ctx,W,H,easing){ctx.strokeStyle='#c4b5fd';ctx.lineWidth=4;ctx.beginPath();for(let i=0;i<=60;i++){const x=W*.68+i/60*W*.24,y=H*.86-Core.easingValue(easing,i/60)*110;i===0?ctx.moveTo(x,y):ctx.lineTo(x,y);}ctx.stroke();}
function renderAll(){renderModes();renderPanel();renderTemplates();renderTimeline();drawStage();}

function downloadBlob(blob,name){
  if(window.AndroidBridge?.saveBase64){
    blob.arrayBuffer().then(buf=>{let bin='';const bytes=new Uint8Array(buf);for(let i=0;i<bytes.length;i+=8192)bin+=String.fromCharCode(...bytes.subarray(i,i+8192));window.AndroidBridge.saveBase64(name,blob.type||'application/octet-stream',btoa(bin));toast('Export envoyé vers Téléchargements');});
    return;
  }
  const a=document.createElement('a');a.href=URL.createObjectURL(blob);a.download=name;a.click();setTimeout(()=>URL.revokeObjectURL(a.href),4000);
}
async function exportCurrent(){
  if(project.activeMode==='sound')return exportWav();
  const canvas=$('#ed-canvas');
  if(project.activeMode==='photo'){canvas.toBlob(b=>downloadBlob(b,'yourcut-photo.png'),'image/png');return;}
  if(!canvas.captureStream||!window.MediaRecorder){canvas.toBlob(b=>downloadBlob(b,'yourcut-apercu.png'),'image/png');toast('WebM non supporté ici : PNG exporté');return;}
  toast('Export vidéo en cours…');
  const stream=canvas.captureStream(30);const rec=new MediaRecorder(stream,{mimeType:MediaRecorder.isTypeSupported('video/webm;codecs=vp9')?'video/webm;codecs=vp9':'video/webm'});
  const chunks=[];rec.ondataavailable=e=>chunks.push(e.data);
  const done=new Promise(r=>rec.onstop=r);const old=project.playhead;project.playhead=0;playing=true;rec.start();
  const dur=Math.min(10,project.activeMode==='montage'?Core.projectDuration(project):Number(draft.duration||3));
  await new Promise(r=>setTimeout(r,dur*1000));playing=false;project.playhead=old;rec.stop();await done;
  downloadBlob(new Blob(chunks,{type:'video/webm'}),`yourcut-${project.activeMode}.webm`);drawStage();
}
function previewSound(){
  audioCtx=audioCtx||new (window.AudioContext||window.webkitAudioContext)();
  const p=draft.params,tempo=Number(p.tempo||120),beat=60/tempo,base=Number(p.frequency||220),gainVal=Number(p.gain||.5);
  [1,1.5,2,1.5].forEach((mul,i)=>{const o=audioCtx.createOscillator(),g=audioCtx.createGain();o.frequency.value=base*mul;o.type='sine';g.gain.setValueAtTime(gainVal,audioCtx.currentTime+i*beat);g.gain.exponentialRampToValueAtTime(.001,audioCtx.currentTime+i*beat+beat*.9);o.connect(g).connect(audioCtx.destination);o.start(audioCtx.currentTime+i*beat);o.stop(audioCtx.currentTime+i*beat+beat);});
}
function exportWav(){
  const p=draft.params,dur=Number(draft.duration||4),sr=44100,n=Math.floor(sr*dur),buf=new ArrayBuffer(44+n*2),v=new DataView(buf);
  const wstr=(o,s)=>{for(let i=0;i<s.length;i++)v.setUint8(o+i,s.charCodeAt(i));};
  wstr(0,'RIFF');v.setUint32(4,36+n*2,true);wstr(8,'WAVEfmt ');v.setUint32(16,16,true);v.setUint16(20,1,true);v.setUint16(22,1,true);v.setUint32(24,sr,true);v.setUint32(28,sr*2,true);v.setUint16(32,2,true);v.setUint16(34,16,true);wstr(36,'data');v.setUint32(40,n*2,true);
  const beat=60/Number(p.tempo||120),base=Number(p.frequency||220),gain=Number(p.gain||.5);
  for(let i=0;i<n;i++){const t=i/sr,step=Math.floor(t/beat)%4,mul=[1,1.5,2,1.5][step],env=Math.max(0,1-(t%beat)/beat);v.setInt16(44+i*2,Math.sin(2*Math.PI*base*mul*t)*gain*env*32767,true);}
  downloadBlob(new Blob([buf],{type:'audio/wav'}),'yourcut-sound.wav');
}

// Floating draggable mode button (position memorised)
(function fab(){
  const fab=$('#ed-fab'),pop=$('#ed-popover');
  let pos;try{pos=JSON.parse(localStorage.getItem('yourcut-fab-pos')||'null');}catch{}
  const place=(x,y)=>{x=Math.max(8,Math.min(innerWidth-76,x));y=Math.max(8,Math.min(innerHeight-76,y));fab.style.left=x+'px';fab.style.top=y+'px';fab.dataset.x=x;fab.dataset.y=y;};
  place(pos?.x??innerWidth-92,pos?.y??innerHeight-180);
  let drag=null,moved=false;
  fab.addEventListener('pointerdown',e=>{drag={dx:e.clientX-fab.offsetLeft,dy:e.clientY-fab.offsetTop};moved=false;fab.setPointerCapture(e.pointerId);});
  fab.addEventListener('pointermove',e=>{if(!drag)return;const x=e.clientX-drag.dx,y=e.clientY-drag.dy;if(Math.abs(x-fab.offsetLeft)+Math.abs(y-fab.offsetTop)>4)moved=true;place(x,y);});
  fab.addEventListener('pointerup',()=>{localStorage.setItem('yourcut-fab-pos',JSON.stringify({x:+fab.dataset.x,y:+fab.dataset.y}));drag=null;
    if(!moved){pop.hidden=!pop.hidden;const x=Math.max(8,Math.min(innerWidth-450,+fab.dataset.x-360)),y=Math.max(8,Math.min(innerHeight-520,+fab.dataset.y-430));pop.style.left=x+'px';pop.style.top=y+'px';}});
  $('#ed-close-modes').onclick=()=>pop.hidden=true;
  addEventListener('resize',()=>place(+fab.dataset.x,+fab.dataset.y));
})();

$('#ed-play').onclick=()=>{playing=!playing;$('#ed-play').textContent=playing?'❚❚':'▶';const v=$('#ed-video');if(!v.hidden){playing?v.play():v.pause();}};
$('#ed-scrub').oninput=e=>{project.playhead=e.target.value/1000*Math.max(10,Core.projectDuration(project));renderTimeline();drawStage();};
$('#ed-ratio').onchange=e=>{project.ratio=e.target.value;const s=$('#ed-stage');s.className='yc-stage yc-ratio-'+e.target.value.replace(':','-');const c=$('#ed-canvas');if(e.target.value==='9:16'){c.width=720;c.height=1280;}else if(e.target.value==='1:1'){c.width=960;c.height=960;}else{c.width=1280;c.height=720;}drawStage();save();};
$('#ed-export').onclick=exportCurrent;
$('#ed-project-json').onclick=()=>downloadBlob(new Blob([JSON.stringify(project,null,2)],{type:'application/json'}),'projet-yourcut.json');
$('#ed-add-text').onclick=()=>{const c=Core.addClip(project,{title:'Texte',text:'Nouveau texte',type:'title',sourceMode:'montage'});selectedClipId=c.id;renderAll();save();};
$('#ed-import').onchange=e=>{
  for(const file of e.target.files){
    const url=URL.createObjectURL(file);const type=file.type.startsWith('audio')?'audio':file.type.startsWith('image')?'image':'video';
    const clip=Core.addClip(project,{title:file.name,text:file.name,type,sourceMode:'montage',track:type==='audio'?'A1':'V1',duration:5,params:{fileName:file.name,mime:file.type}});
    selectedClipId=clip.id;
    const video=$('#ed-video'),img=$('#ed-image');
    video.hidden=type!=='video';img.hidden=type!=='image';$('#ed-canvas').hidden=type!=='audio';
    if(type==='video'){video.src=url;video.onloadedmetadata=()=>{clip.duration=video.duration||5;renderTimeline();save();};}
    if(type==='image')img.src=url;
    if(type==='audio'){const a=new Audio(url);a.onloadedmetadata=()=>{clip.duration=a.duration||5;renderTimeline();save();};a.play().catch(()=>{});}
  }
  renderAll();save();toast('Média importé dans Montage');
};
$('#ed-mcp-test').onclick=()=>{
  const result=Core.executeCommand(project,'yourcut.template.add_to_montage',{templateId:'motion-logo',text:'Test MCP Royalis'});
  selectedClipId=result.clip.id;renderAll();save();
  $('#ed-mcp-out').textContent=JSON.stringify({tool:'yourcut.template.add_to_montage',ok:true,clip:result.clip,activeMode:project.activeMode},null,2);
  toast('Appel MCP réel réussi');
};
window.YourCutMCP={listTools:()=>Core.TOOLS,call:(name,args={})=>{const r=Core.executeCommand(project,name,args);renderAll();save();return r;},getProject:()=>project};

function loop(ts){
  if(root.hidden){ lastTick=ts; requestAnimationFrame(loop); return; }
  if(playing){const dt=lastTick?(ts-lastTick)/1000:0;project.playhead+=dt;const max=project.activeMode==='montage'?Core.projectDuration(project):Number(draft.duration||3);if(project.playhead>max)project.playhead=0;renderTimeline();drawStage();}
  lastTick=ts;requestAnimationFrame(loop);
}
renderAll();requestAnimationFrame(loop);

document.querySelectorAll('[data-goto-editor]').forEach(b=>b.addEventListener('click',()=>{
  const nav=document.querySelector('.nav-item[data-view="editor"]');
  if(nav) nav.click();
}));
})();
