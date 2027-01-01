import {calculate,incomeCommand} from "./income.mjs";
import {report,dividendReport,shift} from "./research_report.mjs";
import {ledgerCommand} from "./ledger.mjs";
import {forecastCommand,evaluateOne} from "./forecast.mjs";
const MARKETS = ["global","india","us","uk","europe","japan","hongkong","singapore","canada"];
const COUNTRIES = {india:["India"],us:["United States"],uk:["United Kingdom"],europe:["Germany","France","Netherlands","Italy","Spain","Switzerland","Belgium"],japan:["Japan"],hongkong:["Hong Kong"],singapore:["Singapore"],canada:["Canada"]};
const HELP = [
  "FinYups · cloud beta",
  "Start here: /guide (new users), /brief (latest news), /market (change focus).",
  "Research: /search company, /research TICKER@MIC [30|90], /compare TICKER@MIC, TICKER@MIC [30|90], /dividends TICKER@MIC.",
  "Income: /budget, /incomeplan, /target, /bond, /afford (calculators); /income, /received, /undoincome (manual payouts).",
  "Portfolio: /portfolio real|paper, /buy, /sell, /transactions, /undo.",
  "News: /watch keyword, /unwatch keyword, /watchlist, /portfoliofocus on|off, /incomefocus on|off, /pause, /resume.",
  "Experimental: /forecast TICKER@MIC 7|30, /forecasts, /evaluate.",
  "/settings · /guide research|income|portfolio|news|forecast for examples. No orders placed."
].join("\n");
const GUIDES={
  research:"Research walkthrough\n1. /market india (or us/global).\n2. /search Infosys — copy an exact listing from results.\n3. /research TICKER@MIC 90 — ask for a longer sample.\n4. /compare TICKER@MIC, OTHER@MIC 90 — compare same dates.\nDrawdown means a decline from a previous peak; variability shows how much sample price changes differ. Price returns exclude payouts and currency conversion. /dividends TICKER@MIC checks reported ex-dates if provider access allows. For individual bonds, /bond with verified terms; actual bond quotes and issuer fundamentals are not yet in cloud.",
  income:"Income walkthrough\n/budget 900 — example monthly amount\n/incomeplan 5 5 cash — hypothetical 5% yield for 5 years\n/target 500 5 — modeled capital for ₹500 monthly equivalent at hypothetical 5%\n/afford — budget/fee scenario help\n/bond — fixed-rate bond calculator help\n/received real TICKER@MIC 25 — enter net INR payment actually received (after recording a buy)\n/income real — recorded month/year totals. Income may be irregular or zero; examples are not market rates.",
  portfolio:"Practice first using a paper ledger.\n/buy paper AAPL@XNGS 0.1 200 USD 85 0 (fictional inputs)\n/portfolio paper\n/transactions paper\n/sell paper AAPL@XNGS 0.05 210 USD 85 0\nFields: book, listing, quantity, price, currency, INR FX, INR fee. For INR use FX 1. /undo paper ID voids latest active trade. Never assume an entry is a broker order. Cloud and local books remain separate.",
  news:"Daily briefings: morning 08:00 IST, evening 18:00 IST, Sunday review 19:00 IST (scheduler best effort). /brief shows cached news. /watch company name helps match articles that do not use tickers. Open real holdings contribute ticker keywords, not quantities or balances, through the authenticated GitHub bridge; /portfoliofocus off disables this. /incomefocus off disables income-topic priority. /pause or /resume controls scheduled delivery.",
  forecast:"/forecast AAPL@XNGS 7 (or 30) creates an experimental price estimate if data access permits. /forecasts shows frozen estimates and actual results. /evaluate checks one eligible outcome; scheduled checks also run when enabled. Model switches only with enough non-overlapping historical outcomes. Estimates can be wrong and are not buy/sell signals."
};
const GUIDE="Welcome to FinYups. You can use the bot without a portfolio.\n1. /market — choose a market.\n2. /brief — read daily updates.\n3. /guide research — find and compare assets.\n4. /guide income — understand income and budget scenarios.\n5. /guide portfolio — practice safely with a paper ledger.\n6. /guide forecast — measure experimental predictions.\n/guide news explains personalization. /help lists commands.";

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
async function resolveListing(env,ref,fetcher) {
  const ticker=ref.split("@")[0];
  return chooseListing(listings(await marketData(env,"symbol_search",{symbol:ticker,outputsize:50},fetcher)),ref);
}
async function history(env,ref,fetcher,outputsize=31) {
  const item=await resolveListing(env,ref,fetcher);
  const data=await marketData(env,"time_series",{symbol:item.symbol,...(item.mic?{mic_code:item.mic}:{exchange:item.exchange}),interval:"1day",outputsize,adjust:"splits"},fetcher);
  return {item,rows:priceRows(data,item)};
}
async function preferences(env,chat){
  return await env.DB.prepare("SELECT portfolio_focus,income_focus FROM briefing_preferences WHERE chat=?").bind(chat).first()||{portfolio_focus:1,income_focus:1};
}
async function command(env,chat,text,fetcher=fetch) {
  const [cmd,arg]=parseCommand(text);
  if(cmd==="start")return "FinYups · cloud beta\n"+GUIDE;
  if(cmd==="help")return HELP;
  if(cmd==="guide")return GUIDES[arg.toLowerCase()]||GUIDE;
  if(["buy","sell","portfolio","transactions","undo"].includes(cmd))return ledgerCommand(env,chat,cmd,arg);
  if(["forecast","forecasts","evaluate"].includes(cmd))return forecastCommand(env,chat,cmd,arg,(ref,size)=>history(env,ref,fetcher,size));
  if(["received","income","undoincome"].includes(cmd))return incomeCommand(env,chat,cmd,arg);
  const p=await profile(env,chat), focus=p.market||"global";
  if(["incomeplan","target","bond","afford"].includes(cmd))return calculate(cmd,arg,p.budget);
  if(cmd==="portfoliofocus"||cmd==="incomefocus"){
    const col=cmd==="portfoliofocus"?"portfolio_focus":"income_focus";
    if(!arg)return cmd+": "+((await preferences(env,chat))[col]?"on":"off")+". Use /"+cmd+" on|off.";
    if(!["on","off"].includes(arg.toLowerCase()))return "Use /"+cmd+" on|off.";
    await run(env,"INSERT INTO briefing_preferences(chat,"+col+") VALUES(?,?) ON CONFLICT(chat) DO UPDATE SET "+col+"=excluded."+col,chat,arg.toLowerCase()==="on"?1:0);
    return cmd+" set to "+arg.toLowerCase()+". Applies to future scheduled briefings.";
  }
  if(cmd==="settings") {const flags=await preferences(env,chat);return "Portfolio news focus: "+(flags.portfolio_focus?"on":"off")+"\nIncome news focus: "+(flags.income_focus?"on":"off")+"\nMarket: "+focus+"\nMonthly illustrative budget: INR "+p.budget+"\nCloud schedule preference: "+(p.paused?"paused":"enabled")+" (requires GitHub bridge)";}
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
  if(cmd==="dividends"){
    if(!arg.includes("@")||arg.length>85)return "Use /dividends TICKER@MIC. Find exact listing with /search.";
    try{
      const item=await resolveListing(env,arg,fetcher);
      if(!/stock|etf|reit|depositary receipt/i.test(item.type)||/bond|index/i.test(item.type))return "No validated distribution adapter for this type. /bond calculates from verified fixed-rate bond terms.";
      const today=new Date().toISOString().slice(0,10);
      const data=await marketData(env,"dividends",{symbol:item.symbol,...(item.mic?{mic_code:item.mic}:{exchange:item.exchange}),start_date:shift(today,-365),end_date:shift(today,-1)},fetcher);
      return dividendReport(data,item,today);
    }catch{return "Verified dividend history unavailable (provider plan, quota or identity). No upgrade required: /received and /income work with manually verified net payments; /incomeplan models hypothetical yields.";}
  }
  if(cmd==="research"||cmd==="compare"){
    const windowMatch=arg.match(/\s+(30|90)$/),window=windowMatch?Number(windowMatch[1]):null;
    const refs=(windowMatch?arg.slice(0,windowMatch.index):arg).split(",").map(x=>x.trim());
    if(refs.length!==(cmd==="compare"?2:1)||refs.some(x=>!x.includes("@")||x.length>85))return cmd==="compare"?"Use /compare AAPL@XNGS, MSFT@XNGS 90":"Use /research AAPL@XNGS 90";
    try{
      const size=window===90?100:window===30?45:31;
      const a=await history(env,refs[0],fetcher,size), b=cmd==="compare"?await history(env,refs[1],fetcher,size):null;
      if(b&&a.item.ref.toUpperCase()===b.item.ref.toUpperCase())return "Choose two distinct listings.";
      return report(a,b,window);
    }catch{return "Recent price report unavailable. Confirm exact listing and provider access using /search.";}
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
    const flags=await query(env,"SELECT chat,portfolio_focus,income_focus FROM briefing_preferences WHERE chat IN ("+marks+")",...chats);
    // Only open REAL listing identifiers, never quantities, cost, or paper entries.
    const holdings=await query(env,`WITH open AS (
      SELECT l.chat,l.listing FROM ledger_trades l LEFT JOIN briefing_preferences p ON p.chat=l.chat
      WHERE l.chat IN (`+marks+`) AND l.book='real' AND l.voided=0 AND COALESCE(p.portfolio_focus,1)=1
      GROUP BY l.chat,l.listing HAVING SUM(CASE side WHEN 'buy' THEN qty_units ELSE -qty_units END)>0
    ), numbered AS (SELECT chat,listing,ROW_NUMBER() OVER(PARTITION BY chat ORDER BY listing) AS n FROM open)
      SELECT chat,listing FROM numbered WHERE n<=20`,...chats);
    return json({chats,profiles:all.results,watches:watches.results,preferences:flags.results,holdings:holdings.results});
  }
  if(["/bridge/v1/briefing","/internal/briefing"].includes(path)&&request.method==="POST"){
    const data=await body(request);
    if(!ids.has(String(data.chat))||typeof data.body!=="string"||!data.body||data.body.length>3900)return response("Invalid",400);
    await run(env,"INSERT INTO briefings(chat,body,updated_at) VALUES(?,?,?) ON CONFLICT(chat) DO UPDATE SET body=excluded.body,updated_at=excluded.updated_at",String(data.chat),data.body,new Date().toISOString());
    return response("OK");
  }
  if(path==="/bridge/v1/read"&&request.method==="POST"){
    const data=await body(request),chat=String(data.chat);
    const sections={real:"/portfolio real",paper:"/portfolio paper",income:"/income real",paperincome:"/income paper",forecasts:"/forecasts",brief:"/brief",settings:"/settings"};
    if(!ids.has(chat)||typeof data.section!=="string"||!Object.hasOwn(sections,data.section))return response("Invalid",400);
    // Fixed read-only commands only; never accept arbitrary Telegram commands.
    return json({section:data.section,text:await command(env,chat,sections[data.section],fetcher),asof:new Date().toISOString()});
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
