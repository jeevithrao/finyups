import {ledgerCommand} from "./ledger.mjs";
import {forecastCommand,evaluateOne} from "./forecast.mjs";
const MARKETS = ["global","india","us","uk","europe","japan","hongkong","singapore","canada"];
const COUNTRIES = {india:["India"],us:["United States"],uk:["United Kingdom"],europe:["Germany","France","Netherlands","Italy","Spain","Switzerland","Belgium"],japan:["Japan"],hongkong:["Hong Kong"],singapore:["Singapore"],canada:["Canada"]};
const HELP = [
  "FinYups · cloud beta",
  "/brief — last saved general briefing (requires GitHub bridge)",
  "/market [global|india|us|uk|europe|japan|hongkong|singapore|canada]",
  "/search company — find listings",
  "/research TICKER@MIC — recent daily price history",
  "/compare TICKER@MIC, TICKER@MIC — common-date comparison",
  "/watch keyword, /unwatch keyword, /watchlist",
  "/budget [INR], /settings",
  "/pause, /resume — cloud briefings (only after GitHub bridge is connected)",
  "/portfolio [real|paper] — manual holdings, cost and realized P/L",
  "/buy paper AAPL@XNGS 0.1 200 USD 85 0 — example practice entry",
  "/sell — same fields as buy; quantity, price, currency, INR FX, INR fees",
  "/transactions [real|paper], /undo real ID — latest trade correction",
  "/forecast TICKER@MIC 7|30, /forecasts, /evaluate — experimental price forecast lab",
  "Start with /search, then /research. Paper entries are practice; no orders placed. Advanced research, income and portfolio tools remain in the local app."
].join("\n");

const response = (body, status=200) => new Response(body,{status,headers:{"Cache-Control":"no-store","Content-Type":"text/plain; charset=utf-8"}});
const json = data => new Response(JSON.stringify(data),{headers:{"Cache-Control":"no-store","Content-Type":"application/json"}});
const clean = (v,n=120) => String(v??"").replace(/[\r\n\u0000-\u001f]/g," ").trim().slice(0,n);
function sameSecret(a,b) {
  if(typeof b !== "string" || b.length < 32 || typeof a !== "string" || a.length !== b.length) return false;
  let mismatch=0; for(let i=0;i<b.length;i++) mismatch |= a.charCodeAt(i)^b.charCodeAt(i);
  return mismatch===0;
}
function allowed(env) {
  const list=String(env.TELEGRAM_CHAT_IDS||"").split(",").map(s=>s.trim());
  if(!list.length||list.length>10||list.some(s=>!/^[1-9]\d{0,15}$/.test(s)||!Number.isSafeInteger(Number(s))||Number(s)>=2**52)) return new Set();
  return new Set(list);
}
async function body(request,max=16384) {
  if(!request.body) throw Error("No body");
  const reader=request.body.getReader(); let size=0; const chunks=[];
  while(true){const {done,value}=await reader.read();if(done)break;size+=value.byteLength;if(size>max){await reader.cancel();throw Error("Too large");}chunks.push(value);}
  const bytes=new Uint8Array(size);let offset=0;for(const chunk of chunks){bytes.set(chunk,offset);offset+=chunk.byteLength;}
  return JSON.parse(new TextDecoder().decode(bytes));
}
function parseCommand(text) {
  const match=/^\/([a-z]+)(?:@[A-Za-z0-9_]+)?(?:\s+([\s\S]*))?$/i.exec(text.trim());
  return match ? [match[1].toLowerCase(),(match[2]||"").trim()] : ["help",""];
}
async function query(env,sql,...args){return env.DB.prepare(sql).bind(...args).all();}
async function run(env,sql,...args){return env.DB.prepare(sql).bind(...args).run();}
async function profile(env,chat) {
  const p=await env.DB.prepare("SELECT market,budget,paused FROM profiles WHERE chat=?").bind(chat).first();
  return p||{market:null,budget:900,paused:0};
}
async function telegramCall(env,method,params,fetcher=fetch) {
  if(!/^\d+:[A-Za-z0-9_-]+$/.test(env.TELEGRAM_BOT_TOKEN||"")) throw Error("Telegram unavailable");
  const r=await fetcher("https://api.telegram.org/bot"+env.TELEGRAM_BOT_TOKEN+"/"+method,{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify(params),signal:AbortSignal.timeout(10000)});
  const payload=await r.json();
  if(!r.ok||!payload.ok) throw Error("Telegram unavailable");
  return payload.result;
}
async function telegram(env,chat,text,fetcher=fetch) {
  // A single plain-text message, no parse mode; avoids partial report duplicates.
  await telegramCall(env,"sendMessage",{chat_id:chat,text:text.slice(0,3900),link_preview_options:{is_disabled:true}},fetcher);
}
async function marketData(env,endpoint,params,fetcher=fetch) {
  if(!env.TWELVEDATA_API_KEY) throw Error("Market key not configured");
  const url=new URL("https://api.twelvedata.com/"+endpoint);
  for(const [k,v] of Object.entries(params)) url.searchParams.set(k,String(v));
  url.searchParams.set("apikey",env.TWELVEDATA_API_KEY);
  const r=await fetcher(url,{signal:AbortSignal.timeout(8000)});
  if(!r.ok) throw Error("Market provider unavailable");
  const data=await r.json();
  if(data.status==="error"||data.code) throw Error("Market provider unavailable");
  return data;
}
function listings(data) {
  const found=new Map();
  if(!Array.isArray(data?.data)) throw Error("Invalid provider results");
  for(const x of data.data.slice(0,50)) {
    const symbol=clean(x.symbol,30),mic=clean(x.mic_code,20),exchange=clean(x.exchange,35),currency=clean(x.currency,8);
    if(!symbol||!(mic||exchange))continue;
    const item={symbol,mic,exchange,currency,name:clean(x.instrument_name||x.name,65),country:clean(x.country,35),type:clean(x.instrument_type||x.type,35),ref:symbol+"@"+(mic||exchange)};
    if(!found.has(item.ref.toUpperCase())) found.set(item.ref.toUpperCase(),item);
  }
  return [...found.values()];
}
function chooseListing(rows,ref) {
  const pieces=ref.split("@");
  if(pieces.length!==2||!pieces[0]||!pieces[1]) throw Error("Exact listing required");
  const [s,v]=pieces.map(x=>x.trim().toUpperCase());
  const hits=rows.filter(x=>x.symbol.toUpperCase()===s&&[x.mic,x.exchange].some(y=>y.toUpperCase()===v));
  if(hits.length!==1) throw Error("Listing not uniquely resolved");
  return hits[0];
}
function priceRows(data,item) {
  const meta=data.meta||{};
  if(clean(meta.symbol).toUpperCase()!==item.symbol.toUpperCase()) throw Error("Wrong symbol");
  const suppliedMic=clean(meta.mic_code).toUpperCase(),suppliedExchange=clean(meta.exchange).toUpperCase();
  if(item.mic ? (suppliedMic ? suppliedMic!==item.mic.toUpperCase() : !suppliedExchange||suppliedExchange!==item.exchange.toUpperCase()) : !suppliedExchange||suppliedExchange!==item.exchange.toUpperCase()) throw Error("Wrong exchange");
  if(!item.currency||clean(meta.currency).toUpperCase()!==item.currency.toUpperCase()) throw Error("Wrong currency");
  if(!Array.isArray(data.values)) throw Error("Missing values");
  const rows=new Map();
  for(const x of data.values.slice(0,100)) {
    const date=String(x.datetime||""), close=Number(x.close);
    if(/^\d{4}-\d{2}-\d{2}$/.test(date)&&date<new Date().toISOString().slice(0,10)&&Number.isFinite(close)&&close>0) rows.set(date,close);
  }
  return rows;
}
const pct=(a,b)=>((b/a-1)*100).toFixed(2)+"%";
async function history(env,ref,fetcher,outputsize=31) {
  const ticker=ref.split("@")[0];
  const item=chooseListing(listings(await marketData(env,"symbol_search",{symbol:ticker,outputsize:50},fetcher)),ref);
  const data=await marketData(env,"time_series",{symbol:item.symbol,...(item.mic?{mic_code:item.mic}:{exchange:item.exchange}),interval:"1day",outputsize,adjust:"splits"},fetcher);
  return {item,rows:priceRows(data,item)};
}
function report(a,b=null) {
  const dates=[...a.rows.keys()].filter(d=>!b||b.rows.has(d)).sort();
  if(dates.length<2) return "Not enough verified completed daily observations for this report.";
  const start=dates[0],end=dates.at(-1);
  const summary=x=>{const first=x.rows.get(start),last=x.rows.get(end);
    let peak=first,drawdown=0,min=first,max=first;
    for(const d of dates){const close=x.rows.get(d);peak=Math.max(peak,close);drawdown=Math.min(drawdown,close/peak-1);min=Math.min(min,close);max=Math.max(max,close);}
    return x.item.ref+" · "+x.item.currency+"\n"+first.toFixed(2)+" → "+last.toFixed(2)+" · "+pct(first,last)
      +"\nSample close range: "+min.toFixed(2)+"–"+max.toFixed(2)+" · maximum close drawdown "+(drawdown*100).toFixed(2)+"%";};
  return ["Recent daily price report",start+" to "+end+" · "+dates.length+" shared observations",summary(a),...(b?[summary(b)]:[]),
    "Price-only; local currencies, not total returns or INR conversions. Recent sample, not live quote; exact market entitlement applies. Source: Twelve Data."].join("\n\n");
}
async function command(env,chat,text,fetcher=fetch) {
  const [cmd,arg]=parseCommand(text);
  if(cmd==="start"||cmd==="help") return HELP;
  if(["buy","sell","portfolio","transactions","undo"].includes(cmd))return ledgerCommand(env,chat,cmd,arg);
  if(["forecast","forecasts","evaluate"].includes(cmd))return forecastCommand(env,chat,cmd,arg,(ref,size)=>history(env,ref,fetcher,size));
  const p=await profile(env,chat), focus=p.market||"global";
  if(cmd==="settings") return "Market: "+focus+"\nMonthly illustrative budget: INR "+p.budget+"\nCloud schedule preference: "+(p.paused?"paused":"enabled")+" (requires GitHub bridge)";
  if(cmd==="market"){
    if(!arg) return "Market: "+focus+"\nOptions: "+MARKETS.join(", ");
    if(!MARKETS.includes(arg.toLowerCase())) return "Choose: "+MARKETS.join(", ");
    await run(env,"INSERT INTO profiles(chat,market) VALUES(?,?) ON CONFLICT(chat) DO UPDATE SET market=excluded.market",chat,arg.toLowerCase());return "Market focus saved: "+arg.toLowerCase();
  }
  if(cmd==="budget"){
    if(!arg)return "Monthly illustrative budget: INR "+p.budget;
    const n=Number(arg);if(!/^\d+$/.test(arg)||!Number.isInteger(n)||n<1||n>10000000)return "Enter a whole-rupee budget between 1 and 10,000,000.";
    await run(env,"INSERT INTO profiles(chat,budget) VALUES(?,?) ON CONFLICT(chat) DO UPDATE SET budget=excluded.budget",chat,n);return "Illustrative monthly budget saved: INR "+n;
  }
  if(cmd==="pause"||cmd==="resume"){
    await run(env,"INSERT INTO profiles(chat,paused) VALUES(?,?) ON CONFLICT(chat) DO UPDATE SET paused=excluded.paused",chat,cmd==="pause"?1:0);
    return "Cloud schedule preference saved. This controls delivery only after the GitHub bridge is connected. Otherwise use FINYUPS_SCHEDULE_ENABLED in GitHub.";
  }
  if(cmd==="watch"||cmd==="unwatch"){
    const term=clean(arg,80).toLowerCase();if(!term)return "Enter a keyword, e.g. /watch bonds.";
    if(cmd==="unwatch"){await run(env,"DELETE FROM watches WHERE chat=? AND term=?",chat,term);return "Keyword removed if present.";}
    await run(env,"INSERT OR IGNORE INTO watches(chat,term) SELECT ?,? WHERE (SELECT count(*) FROM watches WHERE chat=?) < 30",chat,term,chat);
    return "Watchlist updated (up to 30 terms). /watchlist shows saved terms.";
  }
  if(cmd==="watchlist"){
    const data=await query(env,"SELECT term FROM watches WHERE chat=? ORDER BY term LIMIT 30",chat);
    return "Watchlist:\n"+(data.results.map(x=>x.term).join("\n")||"No terms saved.");
  }
  if(cmd==="brief"){
    const row=await env.DB.prepare("SELECT body,updated_at FROM briefings WHERE chat=?").bind(chat).first();
    return row?"Saved briefing · "+row.updated_at+"\n"+row.body:"No cloud briefing cached yet. Run the GitHub workflow after connecting the bridge.";
  }
  if(cmd==="search"){
    if(!arg||arg.length>120)return "Use /search company or ticker.";
    try{
      const rows=listings(await marketData(env,"symbol_search",{symbol:arg,outputsize:50},fetcher));
      const countries=COUNTRIES[focus]||[];
      rows.sort((a,b)=>Number(countries.includes(b.country))-Number(countries.includes(a.country)));
      return rows.length?["Search results · Twelve Data",...rows.slice(0,8).map(x=>x.ref+" · "+x.name+" · "+x.country+" "+x.currency+" · "+x.type),"Use /research TICKER@MIC. Search results are not proof of price entitlement."].join("\n"):"No listings returned.";
    }catch{return "Market search unavailable. Check provider key, quota or market entitlement.";}
  }
  if(cmd==="research"||cmd==="compare"){
    const refs=arg.split(",").map(x=>x.trim());
    if(refs.length!==(cmd==="compare"?2:1)||refs.some(x=>!x.includes("@")||x.length>85))return cmd==="compare"?"Use /compare AAPL@XNGS, MSFT@XNGS":"Use /research AAPL@XNGS";
    try{const a=await history(env,refs[0],fetcher);const b=cmd==="compare"?await history(env,refs[1],fetcher):null;return report(a,b);}
    catch{return "Recent price report unavailable. Confirm exact listing and provider access using /search.";}
  }
  return "This command is not migrated to the cloud yet. /help lists available commands. The full local app remains available.";
}
async function bridge(request,env,path,fetcher=fetch) {
  // A dedicated header avoids intermediaries that handle Authorization specially.
  // Retain the legacy bearer header for older clients during rollout.
  const custom=request.headers.get("X-FinYups-Bridge-Secret");
  const authorization=request.headers.get("Authorization");
  const supplied=custom!==null?custom:authorization?.startsWith("Bearer ")?authorization.slice(7):null;
  const expected=typeof env.BRIEFING_BRIDGE_SECRET==="string"?env.BRIEFING_BRIDGE_SECRET.trim():"";
  if(!/^[A-Za-z0-9_-]{32,256}$/.test(expected)||!sameSecret(supplied,expected)){
    return new Response("FinYups bridge authentication rejected",{status:403,headers:{"Cache-Control":"no-store","Content-Type":"text/plain; charset=utf-8","X-FinYups-Bridge-Result":supplied===null?"missing-header":"rejected"}});
  }
  const ids=allowed(env);
  if(!ids.size)return response("Configuration unavailable",503);
  if(["/bridge/v1/settings","/internal/settings"].includes(path)&&request.method==="GET"){
    const chats=[...ids],marks=chats.map(()=>"?").join(",");
    const all=await query(env,"SELECT chat,market,budget,paused FROM profiles WHERE chat IN ("+marks+")",...chats);
    const watches=await query(env,"SELECT chat,term FROM watches WHERE chat IN ("+marks+")",...chats);
    return json({chats,profiles:all.results,watches:watches.results});
  }
  if(["/bridge/v1/briefing","/internal/briefing"].includes(path)&&request.method==="POST"){
    const data=await body(request);
    if(!ids.has(String(data.chat))||typeof data.body!=="string"||!data.body||data.body.length>3900)return response("Invalid",400);
    await run(env,"INSERT INTO briefings(chat,body,updated_at) VALUES(?,?,?) ON CONFLICT(chat) DO UPDATE SET body=excluded.body,updated_at=excluded.updated_at",String(data.chat),data.body,new Date().toISOString());
    return response("OK");
  }
  if(path==="/bridge/v1/evaluate"&&request.method==="POST"){
    const data=await body(request),chat=String(data.chat);
    if(!ids.has(chat))return response("Invalid",400);
    if((await profile(env,chat)).paused)return json({state:"paused"});
    return json(await evaluateOne(env,chat,(ref,size)=>history(env,ref,fetcher,size)));
  }
  if(path==="/bridge/v1/notify"&&request.method==="POST"){
    const data=await body(request),chat=String(data.chat);
    if(!ids.has(chat)||typeof data.body!=="string"||!data.body||data.body.length>3900)return response("Invalid",400);
    const pref=await profile(env,chat);
    if(pref.paused)return json({delivered:false,paused:true});
    // Confirm private recipient before delivering, never use the request to choose an arbitrary chat.
    try{
      const recipient=await telegramCall(env,"getChat",{chat_id:chat},fetcher);
      if(recipient?.type!=="private")return response("Private recipient verification failed",400);
      await telegram(env,chat,data.body,fetcher);
      return json({delivered:true,paused:false});
    }catch{return response("Telegram delivery unsuccessful or unconfirmed",502);}
  }
  return response("Not found",404);
}
async function handler(request,env,fetcher=fetch){
  const path=new URL(request.url).pathname;
  if(path==="/health"&&request.method==="GET")return response("FinYups cloud beta");
  try{
    if(path.startsWith("/internal/")||path.startsWith("/bridge/v1/"))return await bridge(request,env,path,fetcher);
    if(path!=="/telegram"||request.method!=="POST")return response("Not found",404);
    if(!sameSecret(request.headers.get("X-Telegram-Bot-Api-Secret-Token"),env.TELEGRAM_WEBHOOK_SECRET))return response("Forbidden",403);
    const update=await body(request);const msg=update?.message,chat=String(msg?.chat?.id??"");
    if(msg?.chat?.type!=="private"||!allowed(env).has(chat)||typeof msg?.text!=="string"||!Number.isSafeInteger(update.update_id)||update.update_id<0)return response("OK");
    if(msg.text.length>1000)return response("OK");
    // Claim BEFORE side effects so repeated Telegram delivery cannot repeat a mutation.
    const claim=await run(env,"INSERT OR IGNORE INTO processed(update_id,processed_at) VALUES(?,?)",update.update_id,Math.floor(Date.now()/1000));
    if(!claim.meta?.changes)return response("OK");
    if(update.update_id%50===0)await run(env,"DELETE FROM processed WHERE processed_at < ?",Math.floor(Date.now()/1000)-7*86400);
    let text;
    try{text=await command(env,chat,msg.text,fetcher);}catch{text="FinYups could not complete that command. Please try again.";}
    try{await telegram(env,chat,text,fetcher);}catch{return response("Delivery failed; send command again",502);}
    return response("OK");
  }catch{return response("Request unavailable",503);}
}
export {handler,parseCommand,allowed,listings,chooseListing,priceRows,report,command,sameSecret};
export default {fetch(request,env){return handler(request,env);}};
