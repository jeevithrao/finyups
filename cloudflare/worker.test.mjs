import test from "node:test";
import assert from "node:assert/strict";
import {DatabaseSync} from "node:sqlite";
import {readFileSync} from "node:fs";
import {handler, listings, chooseListing, priceRows, report, command} from "./worker.mjs";
const secret="a".repeat(40), bridge="b".repeat(40);
function testEnv(){
  const db=new DatabaseSync(":memory:");
  db.exec(readFileSync(new URL("./migrations/0001_initial.sql",import.meta.url),"utf8"));
  db.exec(readFileSync(new URL("./migrations/0002_portfolio_forecasts.sql",import.meta.url),"utf8"));
  db.exec(readFileSync(new URL("./migrations/0003_income_briefings.sql",import.meta.url),"utf8"));
  db.exec(readFileSync(new URL("./migrations/0004_advanced_cloud.sql",import.meta.url),"utf8"));
  return {TELEGRAM_CHAT_IDS:"123",TELEGRAM_BOT_TOKEN:"123:fixture",TELEGRAM_WEBHOOK_SECRET:secret,BRIEFING_BRIDGE_SECRET:bridge,TWELVEDATA_API_KEY:"fixture",
    DB:{prepare(sql){return {bind(...args){return {async all(){return {results:db.prepare(sql).all(...args)}},async first(){return db.prepare(sql).get(...args)||null},async run(){return {meta:{changes:db.prepare(sql).run(...args).changes}}}}}}}}};
}
const update=(id,text,chat=123,kind="private",key=secret)=>new Request("https://fixture.workers.dev/telegram",{method:"POST",headers:{"X-Telegram-Bot-Api-Secret-Token":key},body:JSON.stringify({update_id:id,message:{chat:{id:chat,type:kind},text}})});
test("webhook authentication, private allowlist and duplicate claim",async()=>{
  const env=testEnv();
  const f=async()=>{throw Error("Interactive reply must not require outbound Telegram access")};
  assert.equal((await handler(update(1,"/start",123,"private","bad"),env,f)).status,403);
  assert.equal(await (await handler(update(1,"/start",456),env,f)).text(),"OK");
  assert.equal(await (await handler(update(1,"/start",123,"group"),env,f)).text(),"OK");
  const res=await handler(update(1,"/start"),env,f);
  assert.equal(res.status,200);
  const reply=await res.json();
  assert.equal(reply.method,"sendMessage");assert.equal(reply.chat_id,"123");assert.match(reply.text,/cloud beta/);
  assert.equal(await (await handler(update(1,"/start"),env,f)).text(),"OK");
});
test("dashboard pairing uses an authenticated inline reply even without outbound Telegram access",async()=>{
  const env=testEnv();
  const f=async()=>{throw Error("No outbound Telegram access")};
  const res=await handler(update(2,"/dashboard"),env,f);
  assert.equal(res.status,200);
  const reply=await res.json();
  assert.equal(reply.method,"sendMessage");
  assert.equal(reply.chat_id,"123");
  assert.match(reply.text,/https:\/\/fixture\.workers\.dev\/app/);
  assert.match(reply.text,/\b[a-f0-9]{48}\b/);
  assert.equal(await (await handler(update(2,"/dashboard"),env,f)).text(),"OK");
});
test("scheduled Telegram rejection has safe diagnostics and stays unconfirmed",async(t)=>{
  const env=testEnv();
  const log=t.mock.method(console,"warn",()=>{});
  const f=async(url)=>String(url).endsWith("/getChat")
    ?Response.json({ok:true,result:{type:"private"}})
    :Response.json({ok:false,description:"private message fixture secret"},{status:401});
  const response=await handler(new Request("https://fixture.workers.dev/bridge/v1/notify",{
    method:"POST",headers:{"X-FinYups-Bridge-Secret":bridge},
    body:JSON.stringify({chat:"123",body:"Private scheduled message"})}),env,f);
  assert.equal(response.status,502);
  assert.equal(log.mock.calls.length,1);
  assert.deepEqual(log.mock.calls[0].arguments,["FinYups Telegram sendMessage: API HTTP rejection (HTTP 401)"]);
});
test("D1 preferences persist, bridge protected, snapshot private",async()=>{
  const env=testEnv(),sent=[];
  const f=async(_,init)=>{sent.push(JSON.parse(init.body));return Response.json({ok:true})};
  for(const [i,t] of ["/market india","/watch bonds","/budget 750","/pause"].entries()) await handler(update(i+1,t),env,f);
  const url="https://fixture.workers.dev/internal/";
  assert.equal((await handler(new Request(url+"settings"),env,f)).status,403);
  const headers={Authorization:"Bearer "+bridge};
  const data=await (await handler(new Request(url+"settings",{headers}),env,f)).json();
  assert.equal(data.profiles[0].market,"india");assert.equal(data.profiles[0].budget,750);assert.equal(data.profiles[0].paused,1);assert.equal(data.watches[0].term,"bonds");
  const snap=(chat)=>new Request(url+"briefing",{method:"POST",headers,body:JSON.stringify({chat,body:"Test cached briefing"})});
  assert.equal((await handler(snap("456"),env,f)).status,400);
  assert.equal((await handler(snap("123"),env,f)).status,200);
  const reply=await (await handler(update(6,"/brief"),env,f)).json();
  assert.match(reply.text,/Test cached briefing/);
});
test("exact listing and common-date price comparisons",()=>{
  const rows=listings({data:[{symbol:"AAPL",mic_code:"XNGS",exchange:"NASDAQ",currency:"USD",country:"United States"}]});
  const item=chooseListing(rows,"AAPL@XNGS");
  assert.throws(()=>chooseListing(rows,"AAPL@XNSE"));
  const data={meta:{symbol:"AAPL",mic_code:"XNGS",currency:"USD"},values:[{datetime:"2025-01-01",close:"100"},{datetime:"2025-01-02",close:"110"},{datetime:"2025-01-03",close:"120"}]};
  const prices=priceRows(data,item);
  assert.throws(()=>priceRows({...data,meta:{...data.meta,currency:"INR"}},item));
  assert.match(report({item,rows:prices}),/20.00%/);
  const b={item:{...item,ref:"OTHER@XNGS"},rows:new Map([["2025-01-02",200],["2025-01-03",220]])};
  assert.match(report({item,rows:prices},b),/2025-01-02 to 2025-01-03/);
});
test("provider errors never expose key",async()=>{
  const env=testEnv(),sent=[];
  const f=async(url,init)=>{if(String(url).includes("twelvedata"))return Response.json({status:"error",message:"fixture key secret"});sent.push(JSON.parse(init.body));return Response.json({ok:true})};
  const reply=await (await handler(update(1,"/search AAPL"),env,f)).json();
  assert.match(reply.text,/unavailable/);assert.doesNotMatch(reply.text,/fixture/);
});

test("new bridge header, piped-secret whitespace, legacy compatibility and auth markers",async()=>{
  const env=testEnv();env.BRIEFING_BRIDGE_SECRET=bridge+"\r\n";
  const url="https://fixture.workers.dev/bridge/v1/settings";
  const reply=await handler(new Request(url,{headers:{"X-FinYups-Bridge-Secret":bridge}}),env);
  assert.equal(reply.status,200);
  assert.deepEqual((await reply.json()).chats,["123"]);
  const missing=await handler(new Request(url),env);
  assert.equal(missing.status,403);assert.equal(missing.headers.get("X-FinYups-Bridge-Result"),"missing-header");
  const rejected=await handler(new Request(url,{headers:{"X-FinYups-Bridge-Secret":"wrong",Authorization:"Bearer "+bridge}}),env);
  assert.equal(rejected.status,403);assert.equal(rejected.headers.get("X-FinYups-Bridge-Result"),"rejected");
  assert.equal((await handler(new Request("https://fixture.workers.dev/internal/settings",{headers:{Authorization:"Bearer "+bridge}}),env)).status,200);
});

test("bridge sends only verified private notifications, respects pause",async()=>{
  const env=testEnv(), sent=[];
  const f=async(url,init)=>{
    const params=JSON.parse(init.body);
    if(String(url).endsWith("/getChat"))return Response.json({ok:true,result:{type:"private"}});
    sent.push(params);return Response.json({ok:true,result:{message_id:10}});
  };
  const notify=(chat)=>new Request("https://fixture.workers.dev/bridge/v1/notify",{method:"POST",headers:{"X-FinYups-Bridge-Secret":bridge},body:JSON.stringify({chat,body:"Cloud briefing"})});
  assert.equal((await handler(notify("456"),env,f)).status,400);
  const res=await handler(notify("123"),env,f);
  assert.deepEqual(await res.json(),{delivered:true,paused:false});
  assert.equal(sent.length,1);
  await env.DB.prepare("INSERT INTO profiles(chat,paused) VALUES(?,1)").bind("123").run();
  assert.deepEqual(await (await handler(notify("123"),env,f)).json(),{delivered:false,paused:true});
  assert.equal(sent.length,1);
});


import {forecastCommand,evaluateOne,selectModel,outcome,disjoint} from "./forecast.mjs";
test("manual books, FIFO fee accounting, oversell, isolation and void",async()=>{
  const env=testEnv();
  assert.match(await command(env,"123","/buy real AAPL@XNGS 2 100 USD 80 10"),/Recorded/);
  assert.match(await command(env,"123","/buy real AAPL@XNGS 1 120 USD 80 0"),/Recorded/);
  assert.match(await command(env,"123","/sell real AAPL@XNGS 2.5 150 USD 80 20"),/Recorded/);
  const report=await command(env,"123","/portfolio real");
  assert.match(report,/Remaining FIFO cost: ₹4800.00/);
  assert.match(report,/Realized P\/L after entered fees: ₹9170.00/);
  assert.match(report,/0.5 units/);
  assert.match(await command(env,"123","/sell real AAPL@XNGS 1 150 USD 80 0"),/Not recorded/);
  assert.match(await command(env,"123","/buy real AAPL@XNGS 1 100 INR 1 0"),/Not recorded/);
  assert.match(await command(env,"123","/buy real INFY@XNSE 1 100 INR 2 0"),/Invalid/);
  assert.match(await command(env,"123","/portfolio paper"),/No open holdings/);
  assert.match(await command(env,"456","/portfolio real"),/No open holdings/);
  assert.match(await command(env,"123","/undo real 1"),/No change/);
  assert.match(await command(env,"123","/undo real 3"),/voided/);
  assert.match(await command(env,"123","/portfolio real"),/Remaining FIFO cost: ₹25610.00/);
  assert.match(await command(env,"123","/transactions real"),/#3 VOID/);
});
test("portfolio atomic concurrent sell guard and webhook deduplication",async()=>{
  const env=testEnv();
  const f=async()=>Response.json({ok:true});
  await handler(update(20,"/buy paper INFY@XNSE 1 100 INR 1 0"),env,f);
  await handler(update(20,"/buy paper INFY@XNSE 1 100 INR 1 0"),env,f);
  const sells=await Promise.all([command(env,"123","/sell paper INFY@XNSE 1 100 INR 1 0"),command(env,"123","/sell paper INFY@XNSE 1 100 INR 1 0")]);
  assert.equal(sells.filter(x=>x.startsWith("Recorded")).length,1);
});
function sampleHistory(){
  const rows=new Map();
  for(let n=1;n<=31;n++)rows.set("2025-01-"+String(n).padStart(2,"0"),100+n);
  return {item:{ref:"AAPL@XNGS",currency:"USD"},rows};
}
test("forecast freezes both candidates, scores first eligible close once, isolates chats",async()=>{
  const env=testEnv(), now=new Date("2025-02-01T12:00:00Z");
  const initial=sampleHistory(),load=async()=>initial;
  assert.match(await forecastCommand(env,"123","forecast","AAPL@XNGS 7",load,now),/Selected: flat/);
  assert.match(await forecastCommand(env,"123","forecast","AAPL@XNGS 7",load,now),/Already recorded/);
  assert.match(await forecastCommand(env,"456","forecasts","",load,now),/No forecasts/);
  assert.equal((await evaluateOne(env,"123",load,new Date("2025-02-08T12:00:00Z"))).state,"none");
  initial.rows.set("2025-02-07",135);
  initial.rows.set("2025-02-10",140);
  initial.rows.set("2025-02-11",150);
  const after=new Date("2025-02-11T12:00:00Z");
  assert.equal((await evaluateOne(env,"123",load,after)).state,"scored");
  assert.equal((await evaluateOne(env,"123",load,after)).state,"none");
  const log=await forecastCommand(env,"123","forecasts","",load,after);
  assert.match(log,/actual 140.00 \(2025-02-10\)/);
  assert.match(log,/error 6.43%/);
  assert.match(log,/drift error/);
});
test("forecast selection requires enough completed outcomes, rejects changed baseline and long gaps",()=>{
  const rows=Array.from({length:10},()=>({flat:100,drift:110,actual:110}));
  assert.equal(selectModel(rows.slice(0,9)),"flat");
  assert.equal(selectModel(rows),"drift");
  const overlapping=rows.map((r,i)=>({...r,baseline_day:"2025-01-01",actual_day:"2025-01-"+String(i+10)}));
  assert.equal(disjoint(overlapping).length,1);
  assert.equal(selectModel(disjoint(overlapping)),"flat");
  const history=sampleHistory();
  const r={listing:"AAPL@XNGS",currency:"USD",baseline_day:"2025-01-31",baseline:200,target_day:"2025-02-08"};
  assert.match(outcome(r,history,"2025-02-20").note,/revised/);
  history.rows.set("2025-02-19",155);
  assert.match(outcome({...r,baseline:131},history,"2025-02-20").note,/gap/);
});
test("scheduled evaluation authenticated, allowlisted, respects pause and does not fetch without due forecasts",async()=>{
  const env=testEnv(),f=async()=>{throw Error("unexpected fetch")};
  const req=(chat,key=bridge)=>new Request("https://fixture.workers.dev/bridge/v1/evaluate",{method:"POST",headers:{"X-FinYups-Bridge-Secret":key},body:JSON.stringify({chat})});
  assert.equal((await handler(req("123","bad"),env,f)).status,403);
  assert.equal((await handler(req("456"),env,f)).status,400);
  assert.deepEqual(await (await handler(req("123"),env,f)).json(),{state:"none"});
  await command(env,"123","/pause");
  assert.deepEqual(await (await handler(req("123"),env,f)).json(),{state:"paused"});
});

import {calculate,bondMath,scenario} from "./income.mjs";
import {dividendReport} from "./research_report.mjs";
test("income calculators use explicit assumptions; paper and real received entries isolated",async()=>{
  const env=testEnv();
  assert.equal(scenario(900,5,1,false).contributed,10800);
  assert.ok(Math.abs(bondMath(1000,1000,6,3,2).ytm-6)<1e-6);
  assert.match(calculate("target","500 5",900),/₹120000.00/);
  assert.match(calculate("afford","200 1 5 0.5 whole",900),/4.000000/);
  assert.match(calculate("incomeplan","5 3 cash",900),/₹32400.00/);
  assert.match(await command(env,"123","/received real AAPL@XNGS 25"),/Not recorded/);
  await command(env,"123","/buy real AAPL@XNGS 1 100 USD 80 0");
  assert.match(await command(env,"123","/received real AAPL@XNGS 25 2025-01-05"),/Recorded ₹25.00/);
  assert.match(await command(env,"123","/received real AAPL@XNGS 25 2025-02-30"),/Use/);
  assert.match(await command(env,"123","/income real"),/All time: ₹25.00/);
  assert.match(await command(env,"123","/income paper"),/All time: ₹0.00/);
  assert.match(await command(env,"456","/income real"),/All time: ₹0.00/);
  assert.match(await command(env,"456","/undoincome real 1"),/No change/);
  assert.match(await command(env,"123","/undoincome real 1"),/voided/);
  assert.match(await command(env,"123","/income real"),/All time: ₹0.00/);
});
test("briefing bridge shares only open real listing identifiers and respects opt-out",async()=>{
  const env=testEnv();
  await command(env,"123","/buy real AAPL@XNGS 1 100 USD 80 0");
  await command(env,"123","/buy real INFY@XNSE 1 100 INR 1 0");
  await command(env,"123","/sell real INFY@XNSE 1 100 INR 1 0");
  await command(env,"123","/buy paper MSFT@XNGS 1 100 USD 80 0");
  await command(env,"456","/buy real OTHER@XNSE 1 100 INR 1 0");
  const req=()=>new Request("https://fixture.workers.dev/bridge/v1/settings",{headers:{"X-FinYups-Bridge-Secret":bridge}});
  const data=await (await handler(req(),env)).json();
  assert.deepEqual(data.holdings,[{chat:"123",listing:"AAPL@XNGS"}]);
  assert.match(await command(env,"123","/portfoliofocus off"),/set to off/);
  assert.deepEqual((await (await handler(req(),env)).json()).holdings,[]);
  await command(env,"123","/incomefocus off");
  assert.equal((await (await handler(req(),env)).json()).preferences[0].income_focus,0);
});
test("research includes cross-currency comparison limits and verified raw ex-date events",()=>{
  const a={item:{ref:"AAPL@XNGS",currency:"USD",symbol:"AAPL",mic:"XNGS"},rows:new Map([["2025-01-01",100],["2025-01-02",110],["2025-01-03",90]])};
  const b={item:{...a.item,currency:"INR",ref:"OTHER@XNSE"},rows:a.rows};
  assert.match(report(a,b,90),/Different currencies/);
  assert.match(report(a,b,90),/maximum|Maximum close drawdown/);
  const d={meta:{symbol:"AAPL",mic_code:"XNGS",currency:"USD"},dividends:[{ex_date:"2025-01-05",amount:"0.25"}]};
  const result=dividendReport(d,a.item,"2025-01-07");
  assert.match(result,/2025-01-05 · 0.2500/);
  assert.match(result,/yield.*withheld/i);
  assert.throws(()=>dividendReport({...d,meta:{...d.meta,mic_code:"XNSE"}},a.item,"2025-01-07"));
  assert.throws(()=>dividendReport({...d,dividends:[...d.dividends,{ex_date:"2025-01-05",amount:"1"}]},a.item,"2025-01-07"));
});
test("cloud dashboard route is authenticated, read-only and chat allowlisted",async()=>{
  const env=testEnv(),f=async()=>{throw Error("no provider network expected")};
  const req=(chat,section,key=bridge)=>new Request("https://fixture.workers.dev/bridge/v1/read",{method:"POST",headers:{"X-FinYups-Bridge-Secret":key},body:JSON.stringify({chat,section})});
  assert.equal((await handler(req("123","real","bad"),env,f)).status,403);
  assert.equal((await handler(req("456","real"),env,f)).status,400);
  assert.equal((await handler(req("123","__proto__"),env,f)).status,400);
  assert.equal((await handler(req("123","/buy real AAPL@XNGS 1 100 USD 80 0"),env,f)).status,400);
  const res=await (await handler(req("123","real"),env,f)).json();
  assert.match(res.text,/No open holdings/);
  assert.equal(res.section,"real");
});

import {markPortfolio,parseFX,checkAlert} from "./monitor.mjs";
import {convertSeries,claimFiling,finishFiling,filingCommand,feeCompare} from "./intelligence.mjs";
import {renewOne,historical,trackCommand} from "./learning.mjs";
test("completed-close mark uses prior FX and partial missing FX, validates currency",async()=>{
  const env=testEnv();
  await command(env,"123","/buy real AAPL@XNGS 2 100 USD 80 0");
  const now=new Date("2025-02-01T12:00:00Z");
  const hist=async()=>({item:{ref:"AAPL@XNGS",currency:"USD"},rows:new Map([["2025-01-30",105],["2025-01-31",110]])});
  const fx=async()=>new Map([["2025-01-30",82],["2025-02-01",100]]);
  const out=await markPortfolio(env,"123","real 1",hist,fx,now);
  assert.match(out,/Marked INR value: ₹18040.00/);
  assert.match(out,/Unrealized difference: ₹2040.00/);
  assert.match(await markPortfolio(env,"123","real 1",hist,async()=>new Map(),now),/INR mark\/P&L unavailable/);
  assert.match(await markPortfolio(env,"456","real 1",hist,fx,now),/No open holdings/);
  assert.throws(()=>parseFX({meta:{symbol:"INR/USD"},values:[]},"USD",now));
  assert.equal(convertSeries(await hist(),await fx()).rows.get("2025-01-31"),9020);
});
test("one-shot alert ignores prior close, records confirmed delivery once",async()=>{
  const env=testEnv(),now=new Date("2025-02-01T12:00:00Z");
  const {alertCommand}=await import("./monitor.mjs");
  assert.match(await alertCommand(env,"123","alert","AAPL@XNGS USD above 100",now),/Saved/);
  const sent=[];
  const notify=async text=>{sent.push(text);return true;};
  const load=async()=>({item:{ref:"AAPL@XNGS",currency:"USD"},rows:new Map([["2025-01-31",110]])});
  assert.equal((await checkAlert(env,"123",load,notify,now)).state,"pending");
  const after=new Date("2025-02-03T12:00:00Z");
  const load2=async()=>({item:{ref:"AAPL@XNGS",currency:"USD"},rows:new Map([["2025-02-02",120]])});
  const checks=await Promise.all([checkAlert(env,"123",load2,notify,after),checkAlert(env,"123",load2,notify,after)]);
  assert.equal(checks.filter(x=>x.state==="sent").length,1);
  assert.equal(sent.length,1);
  assert.match(await alertCommand(env,"123","alerts",""),/sent/);
});
test("recurring forecast waits for outcome, reissues once, respects stop and ownership",async()=>{
  const env=testEnv(),now=new Date("2025-02-01T12:00:00Z"),h=sampleHistory(),load=async()=>h;
  await forecastCommand(env,"123","forecast","AAPL@XNGS 7",load,now);
  assert.match(await trackCommand(env,"123","forecasttrack","1"),/enabled/);
  assert.match(await trackCommand(env,"456","forecasttrack","1"),/No matching/);
  assert.equal((await renewOne(env,"123",load,now)).state,"none");
  h.rows.set("2025-02-10",140);
  const after=new Date("2025-02-11T12:00:00Z");
  assert.equal((await evaluateOne(env,"123",load,after)).state,"scored");
  assert.equal((await renewOne(env,"123",load,after)).state,"renewed");
  assert.equal((await renewOne(env,"123",load,after)).state,"none");
  assert.match(await trackCommand(env,"123","forecaststop","2"),/stopped/);
  assert.equal((await renewOne(env,"123",load,new Date("2025-06-01T12:00:00Z"))).state,"none");
  const rows=new Map();for(let i=0;i<100;i++)rows.set(new Date(Date.UTC(2025,0,1+i)).toISOString().slice(0,10),100+i);
  const bt=historical(rows,7);assert.ok(bt.length>=5);assert.ok(bt.every((x,i)=>!i||x.from>=bt[i-1].to));
});
test("SEC annual research queue uses canonical identity, one claim and exact result token",async()=>{
  const env=testEnv(),resolve=async()=>({ref:"AAPL@XNGS",symbol:"AAPL",country:"United States",exchange:"NASDAQ",type:"Common Stock"});
  assert.match(await filingCommand(env,"123","AAPL@XNGS",resolve),/queued/);
  const row=await claimFiling(env,"123");assert.equal(row.ticker,"AAPL");
  assert.equal(await claimFiling(env,"456"),null);
  assert.equal(await claimFiling(env,"123"),null);
  assert.equal(await finishFiling(env,"123",{...row,claimed_at:"fake",state:"ready",text:"Bad"}),false);
  assert.equal(await finishFiling(env,"123",{...row,state:"ready",text:"Annual fixture"}),true);
  assert.equal(await filingCommand(env,"123","AAPL@XNGS",resolve),"Annual fixture");
  assert.match(feeCompare("1000 10 1 0 0 2 0"),/A minus B outlay: ₹0.00/);
});
test("hosted dashboard one-use code, session cookie, cross-origin rejection, mutation guard, per-chat backup",async()=>{
  const env=testEnv(),origin="https://fixture.workers.dev",f=async()=>{throw Error("unexpected network")};
  await command(env,"456","/buy real OTHER@XNSE 1 100 INR 1 0");
  const p=await command(env,"123","/dashboard",f,origin),code=p.match(/[a-f0-9]{48}/)[0];
  const get=await handler(new Request(origin+"/app"),env,f);
  assert.match(get.headers.get("Content-Security-Policy"),/frame-ancestors 'none'/);
  assert.match(await get.text(),/one-time code/i);
  const req=(path,data,cookie="",from=origin)=>new Request(origin+"/app/api/"+path,{method:"POST",headers:{"Origin":from,"Content-Type":"application/json",Cookie:cookie},body:JSON.stringify(data)});
  assert.equal((await handler(req("read",{section:"real"}),env,f)).status,401);
  assert.equal((await handler(req("login",{code},"","https://evil.invalid"),env,f)).status,403);
  const login=await handler(req("login",{code}),env,f);
  assert.equal(login.status,200);
  const header=login.headers.get("Set-Cookie"); assert.match(header,/HttpOnly/);assert.match(header,/SameSite=Strict/);assert.match(header,/Secure/);
  const c=header.split(";")[0];
  assert.equal((await handler(req("login",{code}),env,f)).status,403);
  const mutation={command:"/buy paper AAPL@XNGS 1 100 USD 80 0",confirm:true,request_id:"12345678-1234-1234-1234-123456789abc"};
  assert.equal((await handler(req("command",{...mutation,confirm:false},c),env,f)).status,400);
  assert.equal((await handler(req("command",mutation,c,"https://evil.invalid"),env,f)).status,403);
  assert.equal((await handler(req("command",mutation,c),env,f)).status,200);
  assert.equal((await handler(req("command",mutation,c),env,f)).status,409);
  const data=await (await handler(req("export",{table:"ledger_trades",offset:0},c),env,f)).json();
  assert.equal(data.rows.length,1);assert.equal(data.rows[0].listing,"AAPL@XNGS");assert.equal(data.rows[0].chat,undefined);
  assert.equal((await handler(req("export",{table:"dashboard_sessions"},c),env,f)).status,400);
  assert.equal((await handler(req("command",{command:"/dashboard"},c),env,f)).status,400);
  await command(env,"123","/logoutcloud");
  assert.equal((await handler(req("read",{section:"real"},c),env,f)).status,401);
});
test("follow topic and seen-key persistence after verified delivery only",async()=>{
  const env=testEnv();
  await command(env,"123","/follow apple");
  const key="a".repeat(64),headers={"X-FinYups-Bridge-Secret":bridge};
  const notify=()=>new Request("https://fixture.workers.dev/bridge/v1/notify",{method:"POST",headers,body:JSON.stringify({chat:"123",body:"news",keys:[key],topics:[{term:"apple",title:"Apple update"}]})});
  const f=async url=>Response.json({ok:true,result:String(url).endsWith("/getChat")?{type:"private"}:{message_id:1}});
  await handler(notify(),env,f);
  const data=await (await handler(new Request("https://fixture.workers.dev/bridge/v1/settings",{headers}),env,f)).json();
  assert.equal(data.seen[0].article,key);assert.equal(data.follows[0].last_title,"Apple update");
});

import {verifiedYield} from "./research_report.mjs";
import {Script} from "node:vm";
test("trailing yield requires full history, verified no splits and positive distributions",()=>{
  const item={ref:"AAPL@XNGS",symbol:"AAPL",mic:"XNGS",exchange:"NASDAQ",currency:"USD"};
  const history={item,rows:new Map([["2024-01-01",90],["2025-01-01",100]])};
  const meta={symbol:"AAPL",mic_code:"XNGS",currency:"USD"};
  const dist={meta,dividends:[{ex_date:"2024-06-01",amount:"2"}]},splits={meta,splits:[]};
  assert.match(verifiedYield(history,dist,splits,"2025-01-02"),/yield: 2.00%/);
  assert.throws(()=>verifiedYield(history,dist,{...splits,splits:[{date:"2024-05-01"}]},"2025-01-02"));
  assert.throws(()=>verifiedYield(history,{...dist,dividends:[]},splits,"2025-01-02"));
});
test("hosted frontend script parses and private content is not served to unauthenticated requests",async()=>{
  const env=testEnv(),script=await handler(new Request("https://fixture.workers.dev/app/client.js"),env);
  assert.equal(script.status,200);new Script(await script.text());
  const html=await handler(new Request("https://fixture.workers.dev/app"),env);
  assert.match(html.headers.get("Cache-Control"),/no-store/);
  assert.doesNotMatch(await html.text(),/BRIEFING_BRIDGE_SECRET|TELEGRAM_BOT_TOKEN/);
});

test("cached portfolio valuation never treats missing or changed units as zero",async()=>{
  const env=testEnv(),now=new Date("2025-02-01T12:00:00Z");
  const {valuation}=await import("./monitor.mjs");
  await command(env,"123","/buy real INFY@XNSE 1 100 INR 1 0");
  assert.match(await valuation(env,"123","real",now),/Coverage: 0\/1/);
  await markPortfolio(env,"123","real 1",async()=>({item:{ref:"INFY@XNSE",currency:"INR"},rows:new Map([["2025-01-31",110]])}),async()=>new Map(),now);
  assert.match(await valuation(env,"123","real",now),/Covered subset value: ₹110.00/);
  await command(env,"123","/buy real INFY@XNSE 1 100 INR 1 0");
  assert.match(await valuation(env,"123","real",now),/Coverage: 0\/1/);
});
