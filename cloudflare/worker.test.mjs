import test from "node:test";
import assert from "node:assert/strict";
import {DatabaseSync} from "node:sqlite";
import {readFileSync} from "node:fs";
import {handler, listings, chooseListing, priceRows, report} from "./worker.mjs";
const secret="a".repeat(40), bridge="b".repeat(40);
function testEnv(){
  const db=new DatabaseSync(":memory:");
  db.exec(readFileSync(new URL("./migrations/0001_initial.sql",import.meta.url),"utf8"));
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
