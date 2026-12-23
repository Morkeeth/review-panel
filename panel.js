/* The review page: one card, one answer, then the next card. */
'use strict';
const $=s=>document.querySelector(s);
const esc=s=>String(s??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const VIDS=['.mp4','.mov','.webm','.m4v'];
const isVideo=m=>VIDS.some(x=>String(m).toLowerCase().endsWith(x));
const srcOf=m=>'/media?p='+encodeURIComponent(m);
const nameOf=m=>{const n=String(m).split('/').pop().replace(/\.[a-z0-9]+$/i,'').replace(/[_-]+/g,' ');return n.charAt(0).toUpperCase()+n.slice(1);};
const VIEW={'/history':'history','/setup':'setup','/phone':'phone'}[location.pathname]||'review';
const NOTE={},NSENT={},NMSG={},NPENDING={},STEP={};
const DONE=new Set();
let Q=null,CUR=null,PASS=[],SHOWN={id:null,at:Date.now()},ERR='',NOTE_TIMER,DECIDING=false,SETUP=null,AGENT='claude';

function steps(){
  for(const s of Q?.items||[]){
    if(!(s.id in NOTE)&&!(s.id in NSENT)&&s.saved_note){NOTE[s.id]=s.saved_note;NSENT[s.id]=s.saved_note;}
    if(!PASS.includes(s.id))PASS.push(s.id);
    if(!STEP[s.id]||s.id!==CUR)STEP[s.id]=s;
  }
  return PASS.filter(id=>STEP[id]&&!DONE.has(id)&&(Q.items.some(s=>s.id===id)||id===CUR)).map(id=>STEP[id]);
}
function current(list){let i=list.findIndex(s=>s.id===CUR);if(i<0)i=0;CUR=list[i]?.id||null;return i;}

/* The card */
function recOption(it){
  const r = String(it.recommendation || '').toUpperCase();
  return (it.options || []).map(String).filter(o => r.startsWith(o.toUpperCase())).sort((a, b) => b.length - a.length)[0];
}

const RATE = {};
function parseBody(rest){
  const lines = String(rest || '').split('\n'), items = [], prose = [];
  for (const l of lines){ const m = l.match(/^\s*(\d{1,3})[.)]\s+(.+)/); if (m) items.push([m[1], m[2]]); else if (l.trim()) prose.push(l.trim()); }
  return items.length >= 3 ? {items, prose} : {items:[], prose:lines.filter(l => l.trim())};
}
function itemsHTML(s, items){
  const r = RATE[s.id] || {};
  return `<ol class="items">${items.map(([n, t]) => `<li><span class="n">${esc(n)}</span><span class="it">${esc(t)}</span>
      <span class="kc"><button data-rate="keep" data-n="${esc(n)}" class="${r[n] === 'keep' ? 'on' : ''}">Keep</button><button data-rate="cut" data-n="${esc(n)}" class="${r[n] === 'cut' ? 'on cut' : ''}">Cut</button></span></li>`).join('')}</ol>`;
}

function bodyHTML(s, rest){
  const {items, prose} = parseBody(rest);
  const text = prose.map(l => `<p>${esc(PanelPresentation.plain(l))}</p>`).join('') + (items.length ? itemsHTML(s, items) : '');
  return text ? `<div class="body">${text}</div>` : '';
}
function rateLine(id){
  const r = RATE[id] || {}, pick = v => Object.keys(r).filter(n => r[n] === v).sort((a, b) => a - b).join(' ');
  return [pick('keep') && 'keep ' + pick('keep'), pick('cut') && 'cut ' + pick('cut')].filter(Boolean).join(', ');
}
const noteText = id => [String(NOTE[id] || '').trim(), rateLine(id)].filter(Boolean).join(' | ');

function mediaHTML(s){
  if(s.visual)return s.drawing; // drawn and escaped by card_templates.py
  const all=s.media||[];if(!all.length)return '';
  return `<div class="media">${all.map((m,i)=>{const label=all.length>1?`<b>${'ABCDEFGHIJKLMNOPQRSTUVWXYZ'[i]||i+1}</b> `:'',name=esc(nameOf(m)),src=esc(srcOf(m));
    return `<figure>${isVideo(m)?`<video controls playsinline preload="metadata" src="${src}" data-path="${esc(m)}" aria-label="${name}"></video>`
      :`<button type="button" class="shot" data-zoom="${src}" aria-label="Open ${name} full size"><img src="${src}" alt="${name}"></button>`}<figcaption>${label}${name}</figcaption></figure>`;}).join('')}</div>`;
}
function optsHTML(s){
  const rec=recOption(s);
  return s.options.map(String).map(o=>`<button type="button" class="opt${o===rec?' rec':''}" data-pick="${esc(o)}"><span>${esc(o)}</span>${o===rec?'<span class="tag">Recommended</span>':''}</button>`).join('');
}
function moreHTML(s){
  const plain=PanelPresentation.plain,p=t=>`<p>${esc(plain(t))}</p>`;
  const ev=(s.evidence||[]).map(e=>`<li>${esc(plain(e))}</li>`).join('');
  return `<details class="more"><summary>Details</summary><div>${s.why?p(s.why):''}${(s.context||[]).map(p).join('')}
    ${s.recommendation&&!recOption(s)?`<p><b>Recommended.</b> ${esc(plain(s.recommendation))}</p>`:''}
    ${ev?`<p class="soft">Sources</p><ul>${ev}</ul>`:''}<p class="soft">${esc(s.project)} · ${esc(s.created)}</p></div></details>`;
}
function cardHTML(s){
  return `<article class="card" data-card="${esc(s.id)}" data-shown-sha256="${esc(s.card_sha256||'')}">
    <h1>${esc(PanelPresentation.plain(s.title))}</h1>${bodyHTML(s,s.what)}${mediaHTML(s)}
    ${s.draft_text?`<section class="draft" aria-label="Full text">${esc(PanelPresentation.plain(s.draft_text))}</section>`:''}
    <section class="review-controls"><h2>${esc(s.question)}</h2><div class="opts">${optsHTML(s)}</div>
      <div class="note"><textarea data-note="${esc(s.id)}" rows="3" placeholder="Add a note" aria-label="Note">${esc(NOTE[s.id]||'')}</textarea><button type="button" data-mic>Speak</button></div>
      <p class="nmsg" data-nmsg="${esc(s.id)}" role="status"></p>
      <button type="button" class="small" data-pick="UNCLEAR">Unclear, rewrite it</button></section>
    ${moreHTML(s)}</article>`;
}

/* Set up: connect an agent, then a phone */
const copyBlock=(id,text)=>`<div class="copy"><pre id="${id}" tabindex="0">${esc(text)}</pre><button type="button" data-copy="${id}">Copy</button></div>`;
const AGENTS={claude:{name:'Claude Code',file:'CLAUDE.md',ask:'Claude Code asks once if it may use review-panel. Say yes.'},
  codex:{name:'Codex',file:'AGENTS.md',ask:'Codex asks if you trust the folder. Say yes, or it skips the panel.'}};
const RULE=f=>`When you need a decision from me, use the review-panel tools. Show one result and ask one question with publish_card, then call wait_for_answer. Silence is not a yes.

Save that rule in ${f}. Then send me a first card about one small thing to decide in this project.`;
function connectHTML(){
  const a=AGENTS[AGENT],n=DONE.size;
  if(SETUP.home)return `<section class="setup" data-setup><h1>${SETUP.agent_seen?'Connect another agent':'Connect your agent'}</h1>
    <div class="seg" role="group" aria-label="Your agent">${Object.entries(AGENTS).map(([k,v])=>`<button type="button" data-agent="${k}" aria-pressed="${k===AGENT}">${v.name}</button>`).join('')}</div>
    <h2>1. Run this in a terminal</h2>${copyBlock('cmd',SETUP.commands[AGENT])}
    <h2>2. Start ${a.name} in any project and ask</h2>${copyBlock('rule','Send me a first review card about this project.')}
    ${SETUP.connected?'<p class="wait on">Connected. An agent has read your answer.</p>':SETUP.agent_seen?'':'<p class="wait"><i></i>Waiting for your agent\'s first card.</p>'}
    <a class="row" href="/phone"><span>Use it on your phone</span><span aria-hidden="true">›</span></a>
    <p class="soft">Cards and answers stay in ${esc(SETUP.folder)} on this computer. No account.</p></section>`;
  return `<section class="setup" data-setup>${n&&VIEW==='review'?`<p class="soft">${n===1?'1 card':n+' cards'} answered. That is all there is to it.</p>`:''}
    <h1>Connect your agent</h1>
    <div class="seg" role="group" aria-label="Your agent">${Object.entries(AGENTS).map(([k,v])=>`<button type="button" data-agent="${k}" aria-pressed="${k===AGENT}">${v.name}</button>`).join('')}</div>
    <h2>1. Run this in your project folder</h2>${copyBlock('cmd',SETUP.commands[AGENT])}
    <h2>2. Start ${a.name} there and paste this</h2>${copyBlock('rule',RULE(a.file))}<p class="soft">${a.ask}</p>
    ${SETUP.agent_seen?'<p class="wait on">An agent has sent you a card before. You are connected.</p>':`<p class="wait"><i></i>Waiting for your agent's first card. ${VIEW==='review'?'It opens here by itself.':'It opens under Review.'}</p>`}
    <a class="row" href="/phone"><span>Use it on your phone</span><span aria-hidden="true">›</span></a>
    <p class="soft">The panel keeps cards and answers in the data folder on this computer. No account.</p></section>`;
}
function phoneHTML(){
  if(SETUP.home)return `<section class="setup" data-phone><h1>Use it on your phone</h1>
    ${SETUP.here?`<p>Your phone reaches this computer over Tailscale, a private network between your own devices.</p>
    <h2>1. Install Tailscale on both</h2><p>Get it from <a href="https://tailscale.com/download" target="_blank" rel="noopener">tailscale.com/download</a>. Sign in with the same account on this computer and your phone.</p>
    <h2>2. Turn on a password</h2>${SETUP.phone_on?`${copyBlock('password',SETUP.password)}<button type="button" class="small" data-phone-on="0">Turn off phone access</button>`:'<p>From then on, the panel asks for it on every device.</p><button type="button" class="opt rec" data-phone-on="1">Turn on phone access</button>'}
    ${SETUP.phone_on?`<h2>3. Run this in a terminal</h2>${copyBlock('serve',SETUP.serve)}
    <h2>4. Open it on your phone</h2><p>Open the https address that Tailscale printed. Enter the password, then choose Add to Home Screen.</p>`:''}
    <p class="soft">The panel runs while an agent session is open, and about ten minutes after.</p>`:'<p>This device is connected. To turn phone access off, open this page on the computer.</p>'}
    <a class="row" href="/setup"><span>Connect another agent</span><span aria-hidden="true">›</span></a></section>`;
  return `<section class="setup" data-phone><h1>Use it on your phone</h1>
    <p>Your phone reaches this computer over Tailscale, a private network between your own devices.</p>
    <h2>1. Install Tailscale on both</h2><p>Get it from <a href="https://tailscale.com/download" target="_blank" rel="noopener">tailscale.com/download</a>. Sign in with the same account on this computer and your phone.</p>
    <h2>2. Restart the panel with a password</h2><p>Stop it with Control-C in the terminal, then run this. It prints the password first.</p>${copyBlock('phone',SETUP.phone)}
    <h2>3. Open it on your phone</h2><p>Open the https address that Tailscale printed. Enter the password, then choose Add to Home Screen.</p>
    <a class="row" href="/setup"><span>Connect your agent</span><span aria-hidden="true">›</span></a></section>`;
}
async function copyText(btn){
  const pre=document.getElementById(btn.dataset.copy);
  try{await navigator.clipboard.writeText(pre.textContent);btn.textContent='Copied';}
  catch(e){const r=document.createRange();r.selectNodeContents(pre);const s=getSelection();s.removeAllRanges();s.addRange(r);btn.textContent='Selected';}
  setTimeout(()=>{btn.textContent='Copy';},1600);
}
async function phoneSwitch(on){
  try{
    const r=await fetch('/phone',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({on})});
    if(!r.ok)throw Error((await r.json()).error||'Not changed');
    await getSetup();$('#app').innerHTML=phoneHTML();$('[data-phone-on]').focus();$('#err').textContent='';
  }catch(e){$('#err').textContent=e.message;}
}
async function getSetup(){const r=await fetch('/setup.json',{cache:'no-store'});if(r.status===401){location.href='/login';throw Error('Enter the password');}if(!r.ok)throw Error('Setup unavailable');SETUP=await r.json();}

/* History */
const when=t=>new Date(t).toLocaleString([],{day:'numeric',month:'short',hour:'2-digit',minute:'2-digit'});
async function history(){
  const r=await fetch('/history.json',{cache:'no-store'});if(r.status===401){location.href='/login';return;}if(!r.ok)throw Error('History unavailable');
  const j=await r.json(),answered=new Set(j.verdicts.filter(v=>v.verdict!=='NOTE').map(v=>v.id));
  const rows=[...j.verdicts.filter(v=>v.verdict!=='NOTE'||!answered.has(v.id)),...j.voice].sort((a,b)=>String(b.ts).localeCompare(String(a.ts)));
  const name=v=>v.title||v.id.replaceAll('-',' ').replace(/^./,c=>c.toUpperCase());
  const verdict=v=>v.verdict==='NOTE'?'Note':v.verdict==='UNCLEAR'?'Unclear, rewrite it':v.verdict||'Voice note';
  $('#app').innerHTML=`<section class="history"><h1>History</h1>${rows.length?`<input type="search" placeholder="Search answers and notes" aria-label="Search answers and notes"><p class="soft" data-count role="status"></p>
    ${rows.map(v=>`<article><p class="soft">${esc(name(v))}</p><p class="meta"><b>${esc(verdict(v))}</b> · ${esc(when(v.ts))}</p>${v.note?`<p class="text">${esc(v.note)}</p>`:''}${v.chunk_id?`<audio controls preload="none" src="/audio?id=${encodeURIComponent(v.chunk_id)}"></audio>`:''}</article>`).join('')}`:'<p class="soft">Your answers appear here after your first card.</p>'}</section>`;
  const search=$('.history input');if(!search)return;
  const filter=()=>{const q=search.value.trim().toLowerCase();let n=0;for(const a of document.querySelectorAll('.history article')){a.hidden=!a.textContent.toLowerCase().includes(q);if(!a.hidden)n++;}$('[data-count]').textContent=q?`${n} of ${rows.length}`:`${rows.length} saved, newest first`;};
  search.addEventListener('input',filter);filter();
}

/* The bar follows the queue, also when a card arrives or leaves while one is open. */
function barState(list,k){
  const bar=$('#always-exits'),s=list[k],n=list.length;
  $('#tab-review').textContent=n?`Review (${n})`:'Review';
  bar.hidden=false;bar.classList.toggle('solo',!s||VIEW!=='review');
  bar.innerHTML=VIEW!=='review'?'<a href="/">Back to cards</a>':
    `${s?`<button type="button" data-go="-1" aria-label="Previous card"${n<2?' disabled':''}>‹</button><span class="count" id="count">${k+1} of ${n}</span><button type="button" data-go="1" aria-label="Next card"${n<2?' disabled':''}>›</button>`:''}<span class="gap"></span><a href="/history">History</a>`;
}
function render(){
  const list=Q?steps():[],k=current(list),s=list[k];
  $('#err').textContent=ERR;if(!Q)return;
  barState(list,k);
  for(const v of document.querySelectorAll('#app video')){v.pause();v.removeAttribute('src');v.load();}
  if(s){
    $('#app').innerHTML=cardHTML(s);
    if(SHOWN.id!==s.id)SHOWN={id:s.id,at:Date.now()};
    showMsg(s.id);pairUp();playMotion(true);
  }else if(SETUP&&!SETUP.agent_seen){$('#app').innerHTML=connectHTML();if(CELEBRATE){CELEBRATE=false;confetti();}}
  else{$('#app').innerHTML=finishHTML();if(CELEBRATE){CELEBRATE=false;confetti();}}
}
/* The finish: the last round of answers, counted by card_insights.py from the saved log. */
let CELEBRATE=false,FINISH=null;
async function getFinish(){
  try{const r=await fetch('/finish.json',{cache:'no-store'});FINISH=r.ok?await r.json():{answered:0};}catch(e){FINISH={answered:0};}
  if(SETUP?.home)await getSetup().catch(()=>{}); // who has read the last answer is newer than the first load
}
const STATES={with:'As suggested',own:'Your own way',chose:'No suggestion',unclear:'Sent back'};
function finishHTML(){
  const f=FINISH;
  if(!f?.answered)return `<section class="done"><h1>Nothing to review</h1><p class="soft">Your agent's next question opens here by itself. You can keep this page open.</p></section>`;
  const max=Math.max(...f.marks.map(m=>m.secs),1),seen=Object.keys(STATES).filter(k=>f.marks.some(m=>m.state===k));
  return `<section class="done finish" data-finish data-answered="${f.answered}"><div><h1>${esc(f.lead)}</h1><p class="soft">${esc(f.time)} in all, notes included.${f.marks.length?' Each bar is one card. Taller took longer.':''}</p></div>
    ${f.marks.length?`<div><div class="look" role="img" aria-label="${esc(f.marks.map(m=>`${m.title}: ${STATES[m.state]}, ${m.secs} s`).join('. '))}">${f.marks.map(m=>`<i class="${m.state}" style="height:${Math.round(100*m.secs/max)}%" title="${esc(m.title)}, ${m.secs} s"></i>`).join('')}</div>
    <p class="key">${seen.map(k=>`<span><i class="${k}"></i>${STATES[k]}</span>`).join('')}</p></div>`:''}
    ${f.rows.length?`<ul class="stats">${f.rows.map(r=>`<li><span>${esc(r.label)}</span><span class="value">${esc(r.value)}</span>${r.detail.map(d=>`<span class="soft">${esc(d)}</span>`).join('')}</li>`).join('')}</ul>`:''}
    ${f.next?`<div><p>${esc(f.next.why)}</p>${copyBlock('next',f.next.say)}</div>`:''}
    ${SETUP?.home?`<p class="wait${SETUP.read?' on':''}" data-read${SETUP.practice?' hidden':''}>${readLine()}</p>`:''}
    <p class="soft">Your agent's next question opens here by itself.</p></section>`;
}
// Nobody reads the answers to practice cards, so the page does not wait for that.
const readLine=()=>SETUP.read?'Your agent has read your answer.':'<i></i>Waiting for your agent to read your answer.';
// Ordered dither: one Bayer matrix for the bar and the confetti, so both read as the bar's grain.
const BAYER=[[0,8,2,10],[12,4,14,6],[3,11,1,9],[15,7,13,5]];
const ink=name=>getComputedStyle(document.documentElement).getPropertyValue(name).trim();
function dither(ctx,w,h,density,colour){ctx.clearRect(0,0,w,h);ctx.fillStyle=colour;for(let y=0;y<h;y++)for(let x=0;x<w;x++)if((BAYER[y%4][x%4]+.5)/16<density)ctx.fillRect(x,y,1,1);}
// Twelve 8 px dithered squares fall a third of the screen in steps and dither away. Once, after the last answer.
function confetti(){
  const html=document.documentElement;
  if(matchMedia('(prefers-reduced-motion: reduce)').matches){html.dataset.confetti='0';return;}
  const black=ink('--ink')||'#000',blue=ink('--blue')||'#0047ff';
  for(let i=0;i<12;i++){
    const cv=document.createElement('canvas');cv.width=cv.height=8;cv.className='bit';cv.setAttribute('aria-hidden','true');
    cv.style.left=(8+Math.random()*84)+'vw';document.body.append(cv);
    const ctx=cv.getContext('2d'),colour=i%3===2?black:blue;let density=.5+Math.random()*.45;dither(ctx,8,8,density,colour);
    const drift=(Math.random()-.5)*96,ms=480;
    cv.animate([{transform:'translate(0,-16px)'},{transform:`translate(${drift*.5}px,30vh)`,offset:.5},{transform:`translate(${drift*.55}px,32vh)`}],{duration:ms,delay:i*16,easing:'steps(12,end)',fill:'forwards'});
    setTimeout(()=>{const iv=setInterval(()=>{density-=.16;dither(ctx,8,8,Math.max(0,density),colour);if(density<=0){clearInterval(iv);cv.remove();}},24);},i*16+ms*.6);
  }
  html.dataset.confetti=String(Number(html.dataset.confetti||0)+12);
}

/* Saving */
function showMsg(id){const el=document.querySelector('[data-nmsg="'+CSS.escape(id)+'"]');if(!el)return;const m=NMSG[id]||'';el.textContent=m;el.classList.toggle('err',m.startsWith('Not saved'));}
async function post(payload){
  const r=await fetch('/verdict',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(payload)});
  if(!r.ok){const j=await r.json().catch(()=>({}));throw new Error(j.error||r.status);}
}
async function saveNote(id){
  if(NPENDING[id]){await NPENDING[id];return DECIDING?true:saveNote(id);}
  const s=STEP[id],text=noteText(id);if(!s||NSENT[id]===text||(!text&&!NSENT[id]))return true;
  NMSG[id]='Saving…';showMsg(id);
  NPENDING[id]=(async()=>{
    try{
      const payload={id,verdict:'NOTE',note:text,shown_sha256:s.card_sha256};
      if(s.media?.length===1&&isVideo(s.media[0])){payload.clip_index=1;payload.t_seconds=Number($('#app video')?.currentTime)||0;}
      await post(payload);NSENT[id]=text;NMSG[id]=`Saved ${new Date().toTimeString().slice(0,5)}. The card stays open.`;return true;
    }catch(e){NMSG[id]='Not saved: '+e.message;return false;}
    finally{showMsg(id);}
  })();
  const saved=await NPENDING[id];delete NPENDING[id];return saved;
}
async function decide(id,verdict,btn){
  const s=STEP[id];if(!s||DECIDING)return;
  if(MIC.busy){NMSG[id]='Stop the recording first, so your voice note is saved.';return showMsg(id);}
  DECIDING=true;clearTimeout(NOTE_TIMER);
  const lock=on=>{document.querySelectorAll('.review-controls button').forEach(b=>{b.disabled=on;});$('#always-exits').classList.toggle('saving',on);};
  lock(true);btn?.classList.add('saving');
  if(NPENDING[id])await NPENDING[id];
  NMSG[id]='Saving answer…';showMsg(id);
  const elapsed=Math.max(0,Date.now()-(SHOWN.id===id?SHOWN.at:Date.now()));
  const list=steps(),k=list.findIndex(x=>x.id===id),rest=list.slice(k+1).concat(list.slice(0,Math.max(0,k)));
  const note=noteText(id);
  try{
    await post({id,verdict,note,elapsed_ms:elapsed,shown_sha256:s.card_sha256});
    ERR='';NSENT[id]=note;DONE.add(id);
    if(CUR===id)CUR=rest[0]?.id||null;
    if(!steps().length){CELEBRATE=true;await getFinish();}
  }catch(e){CUR=id;ERR='';NMSG[id]='Not saved: '+e.message;}
  finally{DECIDING=false;lock(false);render();if(DONE.has(id))scrollTo(0,0);}
}
async function go(d){
  if(DECIDING||MIC.busy||VIEW!=='review')return;clearTimeout(NOTE_TIMER);
  if(CUR&&!(await saveNote(CUR)))return;
  const list=steps();if(list.length<2)return;
  const i=list.findIndex(s=>s.id===CUR);CUR=list[(i+d+list.length)%list.length].id;render();scrollTo(0,0);
}

const MIC = {rec:null, stream:null, busy:false};
async function mic(btn){
  const ta = document.querySelector('#app textarea[data-note]'); if (!ta) return;
  const id = ta.dataset.note;
  if (MIC.rec && MIC.rec.state === 'recording'){ MIC.rec.stop(); return; }
  if (!navigator.mediaDevices || !window.MediaRecorder){ NMSG[id] = 'Not saved: this browser cannot record. Type the note instead.'; return showMsg(id); }
  try {
    if(!window.MicOutbox)throw Error('Private audio retention is unavailable');
    await MicOutbox.ready;if(!MicOutbox.canRecord)throw Error('Keep retained recordings before starting another');
    NMSG[id]='Requesting microphone…';showMsg(id);
    const stream = await navigator.mediaDevices.getUserMedia({audio:true});
    const mime = ['audio/webm;codecs=opus', 'audio/webm', 'audio/mp4'].find(x => MediaRecorder.isTypeSupported(x)) || '';
    const rec = new MediaRecorder(stream, mime ? {mimeType:mime} : {}), parts = [];
    Object.assign(MIC, {rec, stream, busy:true});
    const started=new Date().toISOString(),capture=crypto.randomUUID(),shown=ta.closest('[data-shown-sha256]')?.dataset.shownSha256||'',context=MicOutbox.captureContext(()=>({card:id,shown_sha256:shown}));
    btn.classList.add('live'); btn.textContent = 'Stop and add';
    NMSG[id] = 'Listening…'; showMsg(id);
    rec.ondataavailable = e => { if (e.data.size) parts.push(e.data); };
    rec.onstop = async () => {
      for (const t of stream.getTracks()) t.stop();
      btn.classList.remove('live'); btn.textContent = 'Saving audio…'; btn.disabled = true;
      try {
        const blob = new Blob(parts, {type:rec.mimeType || mime || 'audio/webm'});
        NMSG[id]='Saving audio…';showMsg(id);
        await MicOutbox.enqueue(blob,{card:id,target:'one-shot note',capture_id:capture,capture_started_at:started,capture_ended_at:new Date().toISOString(),mic_session:capture,shown_sha256:shown,capture_context:context.finish()});
      } catch(e){ NMSG[id] = 'Not saved: ' + e.message; showMsg(id); }
      btn.disabled = false; btn.textContent = 'Speak'; MIC.rec = null; MIC.busy=false;
    };
    rec.start();
  } catch(e){ NMSG[id] = 'Not saved: microphone refused. ' + e.message; showMsg(id); }
}


/* The motion pair: both menus open together, close together, and rest open when motion is reduced. */
let MOTION=null;
const still=()=>matchMedia('(prefers-reduced-motion: reduce)').matches;
function playMotion(loop){
  clearInterval(MOTION);const box=$('.v-motion');if(!box)return;
  if(loop&&still()){box.classList.add('open');return;}
  const once=()=>{box.classList.remove('open');setTimeout(()=>box.classList.add('open'),loop?700:350);};
  once();if(loop)MOTION=setInterval(once,3000);
}

/* Full size picture */
let LB_Y=0,LB_FROM=null;
function openZoom(b){LB_Y=scrollY;LB_FROM=b;$('#lb').innerHTML=`<button type="button" class="close">Close</button><img alt="${esc(b.querySelector('img').alt)}" src="${esc(b.dataset.zoom)}">`;$('#lb').classList.add('on');$('#lb .close').focus();}
function closeZoom(){const lb=$('#lb');if(!lb.classList.contains('on'))return;lb.classList.remove('on');lb.innerHTML='';scrollTo(0,LB_Y);LB_FROM?.focus();}

// Two upright pictures or clips sit side by side. Wide ones stay stacked, so their words stay readable.
function pairUp(){
  const box=$('.media'),all=[...box?.querySelectorAll('img,video')||[]];if(all.length!==2)return;
  box.classList.toggle('pair',all.every(m=>{const w=m.naturalWidth||m.videoWidth,h=m.naturalHeight||m.videoHeight;return w&&h>=w;}));
}
for(const name of ['load','loadedmetadata'])document.addEventListener(name,e=>{if(e.target.matches?.('.media img,.media video'))pairUp();},true);
document.addEventListener('play',e=>{if(e.target.tagName==='VIDEO')for(const v of document.querySelectorAll('video'))if(v!==e.target)v.pause();},true);
document.addEventListener('visibilitychange',()=>{if(document.hidden)for(const v of document.querySelectorAll('video'))v.pause();});
document.addEventListener('click',e=>{
  const t=e.target,hit=s=>t.closest(s);let b;
  if(b=hit('[data-pick]'))return decide(CUR,b.dataset.pick,b);
  if(b=hit('[data-go]'))return go(Number(b.dataset.go));
  if(b=hit('[data-mic]'))return mic(b);
  if(b=hit('[data-zoom]'))return openZoom(b);
  if(b=hit('[data-play]'))return playMotion(false);
  if(b=hit('[data-copy]'))return copyText(b);
  if(b=hit('[data-phone-on]'))return phoneSwitch(b.dataset.phoneOn==='1');
  if(b=hit('[data-agent]')){AGENT=b.dataset.agent;$('#app').innerHTML=connectHTML();$(`[data-agent="${AGENT}"]`).focus();return;}
  if(b=hit('[data-rate]')){const id=CUR,r=RATE[id]=RATE[id]||{},n=b.dataset.n;r[n]=r[n]===b.dataset.rate?undefined:b.dataset.rate;
    for(const x of document.querySelectorAll(`[data-rate][data-n="${CSS.escape(n)}"]`))x.classList.toggle('on',x.dataset.rate===r[n]);clearTimeout(NOTE_TIMER);NOTE_TIMER=setTimeout(()=>saveNote(id),650);return;}
  if(hit('#lb'))closeZoom();
});
document.addEventListener('focusin',e=>{
  const ta=e.target.closest?.('textarea[data-note]');if(!ta)return;
  const clear=()=>{const over=ta.closest('.note').getBoundingClientRect().bottom+8-$('#always-exits').getBoundingClientRect().top;if(over>0)scrollTo({top:scrollY+over,behavior:'auto'});};
  requestAnimationFrame(clear);setTimeout(clear,250);
});
document.addEventListener('input',e=>{const ta=e.target.closest('textarea[data-note]');if(ta){NOTE[ta.dataset.note]=ta.value;clearTimeout(NOTE_TIMER);NOTE_TIMER=setTimeout(()=>saveNote(ta.dataset.note),650);}});
window.addEventListener('micoutbox:saved',e=>{const {card,text}=e.detail;if(text){NOTE[card]=[NOTE[card],text].filter(Boolean).join(' ');const ta=$('textarea[data-note]');if(ta?.dataset.note===card)ta.value=NOTE[card];}NMSG[card]='Voice note saved.';showMsg(card);});
window.addEventListener('voiceguard:stop',()=>{if(MIC.rec?.state==='recording')MIC.rec.stop();});
window.panelHasUnsavedReviewText=()=>Object.keys(NOTE).some(id=>NOTE[id]&&NOTE[id]!==NSENT[id]&&!DONE.has(id));
document.addEventListener('keydown',e=>{if(e.key==='Escape')closeZoom();if(e.target.matches('textarea,input,video,audio'))return;if(e.key==='ArrowRight')go(1);if(e.key==='ArrowLeft')go(-1);});

async function load(){
  try{
    const r=await fetch('/review.json',{cache:'no-store'});
    if(r.status===401){location.href='/login';return;}
    if(!r.ok)throw Error('Queue unavailable');
    const q=await r.json(),first=!Q;Q=q;
    ERR=(q.skipped||[]).length?'Skipped '+q.skipped.map(x=>x.id+'.json ('+x.error+')').join('; '):'';
    const list=steps();
    if(VIEW!=='review'){barState(list,0);$('#err').textContent=ERR;return;}
    if(first||!SETUP||(!list.length&&(!SETUP.agent_seen||(SETUP.home&&!SETUP.read)))){await getSetup();const line=$('[data-read]');if(line){line.hidden=SETUP.practice;if(SETUP.read){line.className='wait on';line.innerHTML=readLine();}}}
    if(list.some(s=>!SETUP.samples.includes(s.id)))SETUP.agent_seen=true;
    if(first&&!list.length)await getFinish();
    if(first||(!CUR&&list.length&&!DECIDING))render();
    else{$('#err').textContent=ERR;if(CUR){const k=list.findIndex(x=>x.id===CUR);if(k>=0)barState(list,k);}}
  }catch(e){ERR=e.message==='Failed to fetch'||e.message==='Load failed'?SETUP?.home?'The panel has stopped. Ask your agent to open the panel.':'The panel server is not answering. Start it again with python3 server.py.':e.message;$('#err').textContent=ERR;}
}
async function start(){
  $(VIEW==='setup'||VIEW==='phone'?'#tab-setup':'#tab-review').setAttribute('aria-current','page');
  try{
    if(VIEW==='history')await history();
    if(VIEW==='setup'||VIEW==='phone'){await getSetup();$('#app').innerHTML=VIEW==='setup'?connectHTML():phoneHTML();}
  }catch(e){ERR=e.message;$('#err').textContent=ERR;}
  await load();setInterval(load,4000);
}
start();
