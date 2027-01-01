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
  return {TELEGRAM_CHAT_IDS:"123",TELEGRAM_BOT_TOKEN:"123:fixture",TELEGRAM_WEBHOOK_SECRET:secret,BRIEFING_BRIDGE_SECRET:bridge,TWELVEDATA_API_KEY:"fixture",
    DB:{prepare(sql){return {bind(...args){return {async all(){return {results:db.prepare(sql).all(...args)}},async first(){return db.prepare(sql).get(...args)||null},async run(){return {meta:{changes:db.prepare(sql).run(...args).changes}}}}}}}}};
}
const update=(id,text,chat=123,kind="private",key=secret)=>new Request("https://fixture.workers.dev/telegram",{method:"POST",headers:{"X-Telegram-Bot-Api-Secret-Token":key},body:JSON.stringify({update_id:id,message:{chat:{id:chat,type:kind},text}})});
test("webhook authentication, private allowlist and duplicate claim",async()=>{
  const env=testEnv(),sent=[];
  const f=async(_,init)=>{sent.push(JSON.parse(init.body));return Response.json({ok:true})};
  assert.equal((await handler(update(1,"/start",123,"private","bad"),env,f)).status,403);
  await handler(update(1,"/start",456),env,f);
  await handler(update(1,"/start",123,"group"),env,f);
  assert.equal(sent.length,0);
  await handler(update(1,"/start"),env,f);await handler(update(1,"/start"),env,f);
  assert.equal(sent.length,1);assert.match(sent[0].text,/cloud beta/);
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
  await handler(update(6,"/brief"),env,f);
  assert.match(sent.at(-1).text,/Test cached briefing/);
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
  await handler(update(1,"/search AAPL"),env,f);
  assert.match(sent[0].text,/unavailable/);assert.doesNotMatch(sent[0].text,/fixture/);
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
