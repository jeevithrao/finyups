// Private hosted console. Pair through the existing authenticated Telegram bot.
// No third-party scripts, no secret in URLs or browser storage, no arbitrary bridge commands.
const db=(env,sql,...args)=>env.DB.prepare(sql).bind(...args);
const cookieName='__Host-finyups';
const nowSeconds=()=>Math.floor(Date.now()/1000);
const random=()=>Array.from(crypto.getRandomValues(new Uint8Array(24)),x=>x.toString(16).padStart(2,'0')).join('');
const digest=async value=>Array.from(new Uint8Array(await crypto.subtle.digest('SHA-256',new TextEncoder().encode(value))),x=>x.toString(16).padStart(2,'0')).join('');
const secure={ 'Cache-Control':'no-store','X-Content-Type-Options':'nosniff','Referrer-Policy':'no-referrer','X-Frame-Options':'DENY',
  'Content-Security-Policy':"default-src 'none'; script-src 'self'; style-src 'self'; connect-src 'self'; form-action 'self'; frame-ancestors 'none'; base-uri 'none'" };
const reply=(data,status=200,extra={})=>new Response(JSON.stringify(data),{status,headers:{...secure,'Content-Type':'application/json; charset=utf-8',...extra}});
const cookie=(value,age)=>cookieName+'='+value+'; Path=/; Secure; HttpOnly; SameSite=Strict; Max-Age='+age;
const sectionCommands={overview:'/settings',brief:'/brief',real:'/portfolio real',valuation:'/valuation real',paper:'/portfolio paper',income:'/income real',paperincome:'/income paper',forecasts:'/forecasts',accuracy:'/accuracy',alerts:'/alerts',follows:'/follows',broker:'/broker'};
const commandSet=new Set(['search','research','compare','compareinr','dividends','yield','bondlookup','status','filings','discover','screen','incomecheck','incomeplan','target','bond','afford','comparefees','fees','mark','valuation','portfolio','transactions','income','forecasts','forecasttracks','accuracy','backtest','alerts','follows','watchlist','settings','guide','help','brief','market','budget','watch','unwatch','follow','unfollow','portfoliofocus','incomefocus','broker','pause','resume','buy','sell','undo','received','undoincome','alert','unalert','forecast','forecasttrack','forecaststop','evaluate']);
const mutable=new Set(['filings','market','budget','watch','unwatch','follow','unfollow','portfoliofocus','incomefocus','broker','pause','resume','buy','sell','undo','received','undoincome','alert','unalert','forecast','forecasttrack','forecaststop','evaluate']);
async function pairing(env,chat,origin){
  // Existing codes and sessions stay private; one pending code per chat.
  const code=random(),hash=await digest(code),now=nowSeconds();
  await db(env,'DELETE FROM dashboard_codes WHERE expires<?',now).run();
  await db(env,'INSERT INTO dashboard_codes(hash,chat,expires,consumed) VALUES(?,?,?,0) ON CONFLICT(chat) DO UPDATE SET hash=excluded.hash,expires=excluded.expires,consumed=0',hash,chat,now+600).run();
  return 'Private FinYups dashboard: '+origin+'/app\nOne-time code (expires in 10 minutes):\n'+code+'\nPaste only into this HTTPS dashboard. Do not share or store the code. /logoutcloud revokes all dashboard sessions.';
}
async function revoke(env,chat){
  await db(env,'DELETE FROM dashboard_sessions WHERE chat=?',chat).run();
  await db(env,'DELETE FROM dashboard_codes WHERE chat=?',chat).run();
  return 'Cloud dashboard sessions and pairing codes revoked.';
}
async function session(request,env,allowed){
  const values=(request.headers.get('Cookie')||'').split(';').map(s=>s.trim()).filter(s=>s.startsWith(cookieName+'='));
  const raw=values.length===1?values[0].slice(cookieName.length+1):'';
  if(!/^[a-f0-9]{48}$/.test(raw))return null;
  const hash=await digest(raw),s=await db(env,'SELECT chat,expires FROM dashboard_sessions WHERE hash=? AND expires>?',hash,nowSeconds()).first();
  return s&&allowed.has(s.chat)?{chat:s.chat,hash,expires:s.expires}:null;
}
async function readJSON(request){
  if(request.headers.get('Content-Type')?.split(';')[0]!=='application/json')throw Error('content');
  if(!request.body)throw Error('body');
  const reader=request.body.getReader(),decoder=new TextDecoder();let bytes=0,text='';
  while(true){const {done,value}=await reader.read();if(done)break;bytes+=value.byteLength;if(bytes>8192){await reader.cancel();throw Error('size');}text+=decoder.decode(value,{stream:true});}
  return JSON.parse(text+decoder.decode());
}
const exportTables={profiles:1,briefing_preferences:1,cloud_brokers:1,watches:30,news_follows:20,ledger_trades:400,received_income:400,cloud_forecasts:500,forecast_tracks:20,cloud_alerts:100,position_marks:400,filings_requests:30,briefings:1};
async function exportData(env,chat,table,offset=0){
  // Bounded pages keep parsing/serialization small under free Worker CPU limits.
  if(!Object.hasOwn(exportTables,table)||!Number.isInteger(offset)||offset<0||offset>=exportTables[table]||offset%50!==0)return null;
  const limit=Math.min(50,exportTables[table]-offset);
  const {results}=await db(env,'SELECT * FROM '+table+' WHERE chat=? ORDER BY rowid LIMIT ? OFFSET ?',chat,limit,offset).all();
  return {table,rows:results.map(({chat:_,...rest})=>rest),next:results.length===limit&&offset+limit<exportTables[table]?offset+limit:null};
}
const HTML='<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1"><title>FinYups | Private workspace</title><link rel="stylesheet" href="/app/style.css"></head><body><main><header><div><span class="brand">FinYups</span><span class="tag">PRIVATE WORKSPACE</span></div><button id="logout" hidden>Sign out</button></header><section id="login"><h1>Your finances, in focus.</h1><p>Open your private Telegram bot and send <code>/dashboard</code>. Enter its one-time code here.</p><form id="loginform"><label for="code">One-time pairing code</label><input id="code" autocomplete="one-time-code" type="password" required maxlength="48"><button type="submit">Connect securely</button></form></section><section id="workspace" hidden><div class="heading"><h1>Cloud workspace</h1><p>Connected to your Telegram profile. Cloud data is separate from local SQLite.</p></div><nav id="sections"><button data-section="overview">Overview</button><button data-section="brief">Briefing</button><button data-section="real">Real holdings</button><button data-section="valuation">Valuation</button><button data-section="paper">Practice holdings</button><button data-section="income">Income</button><button data-section="paperincome">Practice income</button><button data-section="forecasts">Forecasts</button><button data-section="accuracy">Accuracy</button><button data-section="alerts">Alerts</button><button data-section="follows">Topics</button><button data-section="broker">Broker</button></nav><div class="grid"><article class="panel"><div class="panelhead"><h2 id="section-title">Overview</h2><button id="refresh">Refresh</button></div><pre id="report" aria-live="polite">Choose a section.</pre></article><article class="panel actions"><h2>Research &amp; update</h2><p>Run a supported Telegram command in the same cloud profile. Start with a guide.</p><div class="quick"><button data-command="/guide research">Research guide</button><button data-command="/guide portfolio">Portfolio guide</button><button data-command="/guide income">Income guide</button><button data-command="/help">All commands</button></div><form id="commandform"><label for="command">Command</label><input id="command" required maxlength="500" placeholder="/search company"><label class="confirm"><input id="confirm" type="checkbox"> Confirm a change to my cloud records (if requested)</label><button type="submit">Run command</button></form><pre id="result" aria-live="polite"></pre><button id="export">Download private JSON backup</button></article></div></section><p id="status" role="status" aria-live="polite"></p><footer>Prices can be delayed. No broker orders or automatic trading.</footer></main><script src="/app/client.js" defer></script></body></html>';
const CSS=':root{color-scheme:dark;--bg:#101512;--card:#19211c;--line:#354139;--ink:#f1f5ed;--sub:#a7b7aa;--accent:#bcf58b;font-family:system-ui,sans-serif}*{box-sizing:border-box}body{margin:0;background:radial-gradient(ellipse at var(--mx,90%) var(--my,0%),#263d2b 0,transparent 45%),radial-gradient(ellipse at 4% 95%,#1b3133 0,transparent 32%),var(--bg);color:var(--ink);min-height:100vh}main{max-width:1200px;margin:auto;padding:32px 24px}header{display:flex;justify-content:space-between;align-items:center;border-bottom:1px solid var(--line);padding-bottom:18px}.brand{font-weight:800;font-size:26px;letter-spacing:-1.5px}.tag{margin-left:14px;color:var(--sub);font-size:10px;letter-spacing:2px}h1{font-size:clamp(30px,5vw,56px);line-height:1.05;letter-spacing:-.05em;margin:24px 0 12px}h2{font-size:18px;letter-spacing:-.03em;margin:0}p,footer{color:var(--sub);line-height:1.5}#login{max-width:510px;margin:8vh auto}form{display:grid;gap:12px;margin:20px 0}input,button{font:inherit;border:1px solid var(--line);border-radius:12px;padding:11px 14px;min-height:44px}input{color:var(--ink);background:#111812;min-width:0}button{background:#253329;color:var(--ink);cursor:pointer}button:hover,button:focus-visible{border-color:var(--accent)}form>button{background:var(--accent);color:#11200c;font-weight:700}button:disabled{opacity:.45;cursor:wait}nav,.quick{display:flex;gap:8px;flex-wrap:wrap;margin:20px 0}nav button.active{background:var(--accent);color:#11200c}.grid{display:grid;grid-template-columns:minmax(0,1.15fr) minmax(0,1fr);gap:16px}.panel{border:1px solid var(--line);border-radius:24px;background:var(--card);padding:22px}.panelhead{display:flex;justify-content:space-between;align-items:center}pre{font:14px/1.7 system-ui,sans-serif;font-variant-numeric:tabular-nums;white-space:pre-wrap;overflow-wrap:anywhere;margin:18px 0;color:var(--ink)}.confirm{display:flex;gap:8px;align-items:center;color:var(--sub);font-size:13px}.confirm input{min-height:auto;accent-color:var(--accent)}#status{color:var(--accent)}code{color:var(--accent)}footer{font-size:12px;margin-top:24px}@media(prefers-reduced-motion:no-preference){.panel{animation:arrive .4s ease-out both}.panel.actions{animation-delay:.06s}@keyframes arrive{from{opacity:0;transform:translateY(7px)}to{opacity:1;transform:translateY(0)}}button{transition:background .16s,border-color .16s,transform .16s}button:active{transform:scale(.97)}}[hidden]{display:none!important}@media(max-width:760px){main{padding:20px 14px}.grid{grid-template-columns:1fr}.tag{display:block;margin:4px 0}.panel{padding:18px}nav button{font-size:13px}}';
const CLIENT=`"use strict";
const $=id=>document.getElementById(id);let selected="overview";
const motion=matchMedia("(prefers-reduced-motion: reduce)");
let pointerX=90,pointerY=0,frame=0;
addEventListener("pointermove",e=>{if(motion.matches||e.pointerType==="touch")return;pointerX=e.clientX/Math.max(innerWidth,1)*100;pointerY=e.clientY/Math.max(innerHeight,1)*100;if(!frame)frame=requestAnimationFrame(()=>{document.body.style.setProperty("--mx",pointerX+"%");document.body.style.setProperty("--my",pointerY+"%");frame=0;});},{passive:true});

async function api(path,data={}){
 const response=await fetch("/app/api/"+path,{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify(data)});
 const value=await response.json();if(!response.ok)throw Error(value.error||"Request failed");return value;
}
function status(t){$("status").textContent=t;}
function show(logged){$("login").hidden=logged;$("workspace").hidden=!logged;$("logout").hidden=!logged;}
async function read(section){selected=section;document.querySelectorAll("[data-section]").forEach(b=>b.classList.toggle("active",b.dataset.section===section));$("section-title").textContent=document.querySelector("[data-section="+section+"]").textContent;$("report").textContent="Loading…";try{const value=await api("read",{section});$("report").textContent=value.text;status("Updated "+value.asof);}catch(e){$("report").textContent=e.message;}}
$("loginform").addEventListener("submit",async e=>{e.preventDefault();try{await api("login",{code:$("code").value.trim()});$("code").value="";show(true);await read("overview");}catch(err){status(err.message);}});
$("logout").addEventListener("click",async()=>{try{await api("logout");show(false);$("report").textContent="";$("result").textContent="";status("Signed out.");}catch(e){status(e.message);}});
document.querySelectorAll("[data-section]").forEach(b=>b.addEventListener("click",()=>read(b.dataset.section)));
$("refresh").addEventListener("click",()=>read(selected));
async function execute(command,confirm){const result=$("result");result.textContent="Working…";try{const value=await api("command",{command,confirm,request_id:crypto.randomUUID()});result.textContent=value.text;status("Command completed.");}catch(e){result.textContent=e.message;}}
$("commandform").addEventListener("submit",async e=>{e.preventDefault();const b=e.target.querySelector("button[type=submit]");b.disabled=true;try{await execute($("command").value,$("confirm").checked);}finally{b.disabled=false;$("confirm").checked=false;}});
document.querySelectorAll("[data-command]").forEach(b=>b.addEventListener("click",()=>execute(b.dataset.command,false)));
$("export").addEventListener("click",async()=>{const b=$("export");b.disabled=true;status("Preparing private backup…");try{const plan=await api("export");const data={schema:plan.schema,exported_at:new Date().toISOString(),note:"Non-atomic personal export; no sessions or credentials.",data:{}};for(const table of plan.tables){data.data[table]=[];let offset=0;while(offset!==null){const page=await api("export",{table,offset});data.data[table].push(...page.rows);offset=page.next;}}const url=URL.createObjectURL(new Blob([JSON.stringify(data,null,2)],{type:"application/json"}));const a=document.createElement("a");a.href=url;a.download="finyups-private-backup.json";a.click();setTimeout(()=>URL.revokeObjectURL(url),1000);status("Private backup prepared. Store it securely.");}catch(e){status(e.message);}finally{b.disabled=false;}});
(async()=>{try{await api("session");show(true);await read("overview");}catch{show(false);}})();`;
async function appHandler(request,env,allowed,command){
  const url=new URL(request.url),path=url.pathname;
  if(request.method==='GET'&&['/app','/app/','/app/style.css','/app/client.js'].includes(path)){
    const [content,type]=path.endsWith('.css')?[CSS,'text/css']:path.endsWith('.js')?[CLIENT,'application/javascript']:[HTML,'text/html'];
    return new Response(content,{headers:{...secure,'Content-Type':type+'; charset=utf-8'}});
  }
  if(request.method!=='POST'||!path.startsWith('/app/api/')||request.headers.get('Origin')!==url.origin)return reply({error:'Invalid or cross-origin request.'},403);
  let data;try{data=await readJSON(request);if(!data||typeof data!=='object'||Array.isArray(data))throw Error('body');}catch{return reply({error:'Invalid request.'},400);}
  if(path==='/app/api/login'){
    if(typeof data.code!=='string'||! /^[a-f0-9]{48}$/.test(data.code))return reply({error:'Invalid or expired pairing code.'},403);
    const hash=await digest(data.code),now=nowSeconds();
    const row=await db(env,'UPDATE dashboard_codes SET consumed=1 WHERE hash=? AND consumed=0 AND expires>? RETURNING chat',hash,now).first();
    if(!row||!allowed.has(row.chat))return reply({error:'Invalid or expired pairing code.'},403);
    const raw=random(),sessionHash=await digest(raw),age=43200;
    // At most one active cloud browser session per chat.
    await db(env,'DELETE FROM dashboard_sessions WHERE expires<?',now).run();
    await db(env,'INSERT INTO dashboard_sessions(hash,chat,expires) VALUES(?,?,?) ON CONFLICT(chat) DO UPDATE SET hash=excluded.hash,expires=excluded.expires',sessionHash,row.chat,now+age).run();
    await db(env,'DELETE FROM dashboard_mutations WHERE created<?',now-86400).run();
    return reply({connected:true},200,{'Set-Cookie':cookie(raw,age)});
  }
  const s=await session(request,env,allowed);
  if(!s)return reply({error:'Pair using /dashboard in Telegram.'},401);
  if(path==='/app/api/session')return reply({connected:true});
  if(path==='/app/api/logout'){
    await db(env,'DELETE FROM dashboard_sessions WHERE hash=?',s.hash).run();
    return reply({connected:false},200,{'Set-Cookie':cookie('',0)});
  }
  if(path==='/app/api/read'){
    if(typeof data.section!=='string'||!Object.hasOwn(sectionCommands,data.section))return reply({error:'Invalid section.'},400);
    return reply({text:await command(s.chat,sectionCommands[data.section]),asof:new Date().toISOString()});
  }
  if(path==='/app/api/export'){
    if(data.table===undefined)return reply({tables:Object.keys(exportTables),schema:1});
    if(typeof data.table!=='string')return reply({error:'Invalid backup table.'},400);
    const page=await exportData(env,s.chat,data.table,data.offset??0);
    return page?reply(page):reply({error:'Invalid backup page.'},400);
  }
  if(path==='/app/api/command'){
    const text=typeof data.command==='string'?data.command.trim():'',match=text.match(/^\/([a-z]+)(?:\s|$)/i);
    const cmd=match?.[1]?.toLowerCase();
    if(!cmd||!commandSet.has(cmd)||text.length>500)return reply({error:'Unsupported command; use /help.'},400);
    if(mutable.has(cmd)){
      if(data.confirm!==true||typeof data.request_id!=='string'||! /^[a-f0-9-]{36}$/.test(data.request_id))return reply({error:'Confirm changes before running this command.'},400);
      const claim=await db(env,'INSERT OR IGNORE INTO dashboard_mutations(session_hash,request_id,created) SELECT ?,?,? WHERE (SELECT count(*) FROM dashboard_mutations WHERE session_hash=?)<100',s.hash,data.request_id,nowSeconds(),s.hash).run();
      if(!claim.meta?.changes)return reply({error:'Request already processed or session mutation limit reached. Check records before retrying.'},409);
    }
    return reply({text:await command(s.chat,text),asof:new Date().toISOString()});
  }
  return reply({error:'Not found.'},404);
}
export {pairing,revoke,appHandler,exportData};
