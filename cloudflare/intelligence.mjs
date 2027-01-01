import {latest,fxAt} from './monitor.mjs';
import {report,shift} from './research_report.mjs';
const db=(env,sql,...args)=>env.DB.prepare(sql).bind(...args);
const REF=/^[A-Z0-9][A-Z0-9.:-]{0,29}@[A-Z0-9][A-Z0-9_-]{0,19}$/;
const day=()=>new Date().toISOString().slice(0,10);
const money=n=>'₹'+n.toFixed(2);
const n=(s,min,max)=>{if(!/^\d{1,12}(?:\.\d{1,6})?$/.test(s||''))throw Error('input');const x=Number(s);if(x<min||x>max)throw Error('range');return x;};
function convertSeries(h,fx){
  if(h.item.currency==='INR')return h;
  const rows=new Map();
  for(const [d,close] of h.rows){try{const val=close*fxAt(fx,d).rate;if(Number.isFinite(val)&&val>0)rows.set(d,val);}catch{}}
  if(rows.size<2)throw Error('insufficient FX');
  return {item:{...h.item,name:h.item.name+' ('+h.item.currency+' converted to INR)',currency:'INR'},rows};
}
async function compareINR(arg,history,fx){
  const [rawA,rawB,...rest]=arg.split(',').map(x=>x.trim());
  const match=rawB?.match(/^(.+?)(?:\s+(30|90))?$/),window=Number(match?.[2]||30);
  if(!REF.test((rawA||'').toUpperCase())||!REF.test((match?.[1]||'').toUpperCase())||rest.length)return 'Use /compareinr TICKER@MIC, OTHER@MIC 30|90.';
  try{
    const a=await history(rawA,window===90?100:45),b=await history(match[1],window===90?100:45);
    if(a.item.ref.toUpperCase()===b.item.ref.toUpperCase())return 'Choose two distinct listings.';
    const cache=new Map();
    async function converted(h){
      const c=h.item.currency;
      if(c==='INR')return h;
      if(!cache.has(c))cache.set(c,await fx(c,100));
      return convertSeries(h,cache.get(c));
    }
    const x=await converted(a),y=await converted(b);
    return report(x,y,window,true);
  }catch{return 'INR comparison unavailable: verified common price and FX close history required. No assumed exchange rates used.';}
}
async function incomeCheck(arg,budget,history,fx){
  // User supplies yield assumption, not inferred actual income.
  const [raw,y,fee,mode,...rest]=arg.split(/\s+/);
  try{
    if(!REF.test(raw.toUpperCase())||rest.length||!['whole','fractional'].includes(mode))throw Error('format');
    const assumed=n(y,0,100),fixed=n(fee,0,10000000),h=await history(raw,8),q=latest(h);
    const f=h.item.currency==='INR'?{rate:1,date:q.date}:fxAt(await fx(h.item.currency,15),q.date);
    const unit=q.close*f.rate,rawUnits=Math.max(0,budget-fixed)/unit;
    if(!Number.isFinite(rawUnits)||rawUnits>1e9)throw Error('quantity');
    const units=mode==='whole'?Math.floor(rawUnits):Math.floor(rawUnits*1e6)/1e6;
    const principal=units*unit;
    return ['Income scenario · '+h.item.ref,'Verified completed close '+q.close+' '+h.item.currency+' · '+q.date,'FX '+f.rate+' · '+f.date,
      'Budget '+money(budget)+' · assumed fixed charge '+money(fixed),'Modeled units '+units.toFixed(6)+' · principal '+money(principal),
      'Annual equivalent at your '+assumed+'% assumption: '+money(principal*assumed/100),'Monthly equivalent '+money(principal*assumed/1200),
      'Assumed yield, not actual or guaranteed payout. Fractional capability, spread, taxes, other fees and order minimum not verified. Not an order.'].join('\n');
  }catch{return 'Use /incomecheck TICKER@MIC assumed_yield_percent fixed_fee_INR whole|fractional. Requires recent verified price/FX. Example yield is an assumption, not a market rate.';}
}
async function screen(arg,budget,history,fx){
  const refs=arg.split(',').map(s=>s.trim().toUpperCase());
  if(refs.length!==2||refs.some(r=>!REF.test(r))||refs[0]===refs[1])return 'Use /screen TICKER@MIC, OTHER@MIC. This compares budget fit of two user-selected listings, not a buy ranking.';
  const lines=['Budget fit comparison · '+money(budget),'Whole-unit cost before fees; no brokerage eligibility or income yield inferred.'];
  const fxCache=new Map();
  for(const ref of refs){
    try{
      const h=await history(ref,8),q=latest(h);
      const c=h.item.currency;
      if(c!=='INR'&&!fxCache.has(c))fxCache.set(c,await fx(c,15));
      const f=c==='INR'?{rate:1,date:q.date}:fxAt(fxCache.get(c),q.date);
      const unit=q.close*f.rate;
      lines.push(ref+' · '+h.item.type+' · '+q.date+'\n'+money(unit)+' / unit (FX '+f.date+') · '+Math.floor(budget/unit)+' whole units before fees');
    }catch{lines.push(ref+' · verified price/FX unavailable');}
  }
  lines.push('/dividends REF for reported ex-dates when entitled; /incomecheck REF YIELD FEE whole for a scenario. No actual income ranking without verified distribution data.');
  return lines.join('\n\n');
}
async function filingCommand(env,chat,arg,resolve){
  if(!REF.test(arg.toUpperCase()))return 'Use /filings TICKER@MIC. US common stocks only via optional SEC adapter; /research for prices in other markets.';
  const ref=arg.toUpperCase();
  const old=await db(env,'SELECT * FROM filings_requests WHERE chat=? AND listing=?',chat,ref).first();
  if(old?.status==='ready'&&old.updated_at>=shift(day(),-7))return old.result;
  if(old?.status==='unavailable'&&old.updated_at>=shift(day(),-1))return old.result;
  if(old&&['queued','claimed'].includes(old.status)&&old.requested_at>=shift(day(),-2))return 'SEC research requested. Check /filings '+ref+' after the next scheduled workflow. A configured SEC contact and provider access are required.';
  try{
    const item=await resolve(ref);
    const venue=/NASDAQ/i.test(item.exchange)?'Nasdaq':/^NYSE$/i.test(item.exchange)?'NYSE':null;
    if(item.country!=='United States'||!venue||! /common stock|ordinary shares/i.test(item.type))return 'Verified SEC annual adapter is limited to US common stocks on matched Nasdaq/NYSE listings. Other markets: issuer website and exchange filings; no fabricated facts.';
    const canonical=item.ref.toUpperCase();
    const r=await db(env,`INSERT INTO filings_requests(chat,listing,ticker,venue,status,requested_at)
      SELECT ?,?,?,?,'queued',? WHERE (SELECT count(*) FROM filings_requests WHERE chat=?)<30
      OR EXISTS(SELECT 1 FROM filings_requests WHERE chat=? AND listing=?)
      ON CONFLICT(chat,listing) DO UPDATE SET status='queued',requested_at=excluded.requested_at,claimed_at=NULL,result=NULL,updated_at=NULL`,
      chat,canonical,item.symbol,venue,new Date().toISOString(),chat,chat,canonical).run();
    return r.meta?.changes?'SEC annual report queued for '+canonical+'. Check /filings '+canonical+' after the next scheduled run. Optional SEC_USER_AGENT configuration required.':'Research queue limit reached.';
  }catch{return 'Issuer listing unavailable. Use /search and exact exchange identifier.';}
}
async function claimFiling(env,chat,now=new Date()){
  const stamp=now.toISOString(),stale=new Date(now.getTime()-86400000).toISOString();
  // Atomic claim; expired in-progress requests can be retried.
  const row=await db(env,`UPDATE filings_requests SET status='claimed',claimed_at=? WHERE chat=? AND listing=(
    SELECT listing FROM filings_requests WHERE chat=? AND (status='queued' OR (status='claimed' AND claimed_at<?)) ORDER BY requested_at LIMIT 1
  ) AND (status='queued' OR (status='claimed' AND claimed_at<?)) RETURNING listing,ticker,venue,claimed_at`,stamp,chat,chat,stale,stale).first();
  return row||null;
}
async function finishFiling(env,chat,data,now=new Date()){
  if(typeof data.listing!=='string'||!REF.test(data.listing)||typeof data.claimed_at!=='string'||!['ready','unavailable'].includes(data.state)||typeof data.text!=='string'||!data.text||data.text.length>3500)return false;
  const r=await db(env,"UPDATE filings_requests SET status=?,result=?,updated_at=? WHERE chat=? AND listing=? AND status='claimed' AND claimed_at=?",data.state,data.text,now.toISOString(),chat,data.listing,data.claimed_at).run();
  return !!r.meta?.changes;
}
function feeCompare(arg){
  // Two independent buy-side scenarios in INR, using user-entered costs.
  try{
    const p=arg.split(/\s+/);
    if(p.length!==7)throw Error('format');
    const principal=n(p[0],.01,1e9);
    const scenario=(i)=>{const fixed=n(p[i],0,1e8),percent=n(p[i+1],0,100),fx=n(p[i+2],0,100);const fees=fixed+principal*percent/100;const total=(principal+fees)*(1+fx/100);return {fees:total-principal,total};};
    const a=scenario(1),b=scenario(4);
    return ['Illustrative buy-cost comparison','Principal '+money(principal),'Scenario A: costs '+money(a.fees)+' · total '+money(a.total),'Scenario B: costs '+money(b.fees)+' · total '+money(b.total),'A minus B outlay: '+money(a.total-b.total),'Inputs: fixed aggregate fee (INR including funding), percentage fee, FX markup percentage for each scenario. No live broker rates, eligibility, sale costs or taxes unless included by you.'].join('\n');
  }catch{return 'Use /comparefees principal_INR fixed_A percent_A FXmarkup_A fixed_B percent_B FXmarkup_B. Use verified broker price schedules; example inputs are not live quotes.';}
}
async function brokerCommand(env,chat,arg){
  if(!arg){
    const row=await db(env,'SELECT name FROM cloud_brokers WHERE chat=?',chat).first();
    return 'Broker preference: '+(row?.name||'not selected')+'\nUse /broker groww, /broker vested, or /broker other. Preference only; no broker connection. /comparefees compares entered fees.';
  }
  const names=['groww','vested','other','none'];
  if(!names.includes(arg.toLowerCase()))return 'Choose groww, vested, other or none.';
  await db(env,'INSERT INTO cloud_brokers(chat,name) VALUES(?,?) ON CONFLICT(chat) DO UPDATE SET name=excluded.name',chat,arg.toLowerCase()).run();
  return 'Broker preference saved: '+arg.toLowerCase()+'. No account connection or automatic trades.';
}
export {compareINR,convertSeries,incomeCheck,screen,filingCommand,claimFiling,finishFiling,feeCompare,brokerCommand};
