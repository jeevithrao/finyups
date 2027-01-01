import {summarize} from './ledger.mjs';
const db=(env,sql,...args)=>env.DB.prepare(sql).bind(...args);
const REF=/^[A-Z0-9][A-Z0-9.:-]{0,29}@[A-Z0-9][A-Z0-9_-]{0,19}$/;
const day=(now=new Date())=>now.toISOString().slice(0,10);
const gap=(a,b)=>(Date.parse(a)-Date.parse(b))/86400000;
const price=n=>Number(n).toPrecision(6);
const inr=n=>'₹'+Number(n).toFixed(2);
function latest(history,now=new Date()){
  const today=day(now),date=[...history.rows.keys()].filter(d=>d<today).sort().at(-1);
  if(!date||gap(today,date)>7)throw Error('stale close');
  return {date,close:history.rows.get(date)};
}
function fxAt(rows,date){
  const d=[...rows.keys()].filter(d=>d<=date).sort().at(-1);
  if(!d||gap(date,d)>7)throw Error('missing aligned FX');
  return {date:d,rate:rows.get(d)};
}
function parseFX(data,currency,now=new Date()){
  if(!/^[A-Z]{3}$/.test(currency)||currency==='INR'||String(data.meta?.symbol||'').toUpperCase()!==currency+'/INR'||!Array.isArray(data.values))throw Error('wrong FX');
  const rows=new Map();
  for(const value of data.values.slice(0,100)){
    const d=value.datetime,n=Number(value.close);
    if(typeof d!=='string'||!/^\d{4}-\d{2}-\d{2}$/.test(d)||!Number.isFinite(Date.parse(d))||new Date(d).toISOString().slice(0,10)!==d||d>=day(now)||!Number.isFinite(n)||n<=0)continue;
    if(rows.has(d)&&rows.get(d)!==n)throw Error('conflicting FX');
    rows.set(d,n);
  }
  return rows;
}
async function markPortfolio(env,chat,arg,history,fx,now=new Date()){
  const [book='real',page='1',...rest]=(arg||'real').split(/\s+/);
  if(!['real','paper'].includes(book)||!/^\d{1,3}$/.test(page)||Number(page)<1||rest.length)return 'Use /mark real 1 or /mark paper 1. One holding per page to stay within free API quotas.';
  const {results}=await db(env,'SELECT * FROM ledger_trades WHERE chat=? AND book=? AND voided=0 ORDER BY id LIMIT 200',chat,book).all();
  const {positions}=summarize(results);
  const held=[...positions].filter(([,p])=>p.qty>0n).sort((a,b)=>a[0].localeCompare(b[0]));
  const entry=held[Number(page)-1];
  if(!entry)return held.length?'No holding on that page. There are '+held.length+' open holdings.':'No open holdings in '+book+'.';
  const [ref,pos]=entry;
  try{
    const h=await history(ref,8),q=latest(h,now);
    if(h.item.ref.toUpperCase()!==ref||h.item.currency!==pos.currency)throw Error('identity');
    const qty=Number(pos.qty)/1e6,local=qty*q.close,cost=Number(pos.basis)/100;
    let lines=['Completed-close mark · '+book+' · '+page+'/'+held.length,ref+' · '+qty+' recorded units',
      'As of '+q.date+': '+price(q.close)+' '+pos.currency,'Local marked value: '+price(local)+' '+pos.currency,'Recorded INR basis: '+inr(cost)];
    try{
      const conv=pos.currency==='INR'?{date:q.date,rate:1}:fxAt(await fx(pos.currency,15),q.date);
      const value=local*conv.rate;
      if(!Number.isFinite(value)||value>1e15)throw Error('range');
      lines.push('FX '+conv.date+': '+price(conv.rate)+' INR / '+pos.currency,'Marked INR value: '+inr(value),'Unrealized difference: '+inr(value-cost));
      if(value<=1e12){
        await db(env,`INSERT INTO position_marks(chat,book,listing,qty_units,basis_paise,close_day,fx_day,value_paise,updated_at)
          VALUES(?,?,?,?,?,?,?,?,?) ON CONFLICT(chat,book,listing) DO UPDATE SET qty_units=excluded.qty_units,basis_paise=excluded.basis_paise,
          close_day=excluded.close_day,fx_day=excluded.fx_day,value_paise=excluded.value_paise,updated_at=excluded.updated_at`,
          chat,book,ref,Number(pos.qty),Number(pos.basis),q.date,conv.date,Math.round(value*100),now.toISOString()).run();
      }
    }catch{lines.push('INR mark/P&L unavailable: no verified aligned FX close or cache unavailable.');}
    lines.push('One position only; not a portfolio total or live quote. Assumes your recorded units reflect splits and other corporate actions; no exit costs, tax or accrued income. Source: Twelve Data.');
    if(Number(page)<held.length)lines.push('Next: /mark '+book+' '+(Number(page)+1));
    return lines.join('\n');
  }catch{return ref+' mark unavailable: fresh verified listing/currency close required. Cost basis remains recorded; no zero valuation assumed.';}
}
async function alertCommand(env,chat,cmd,arg,now=new Date()){
  if(cmd==='alert'){
    const [ref,currency,direction,t,...rest]=arg.split(/\s+/),listing=ref.toUpperCase(),threshold=Number(t);
    if(!REF.test(listing)||! /^[A-Z]{3}$/.test(currency||'')||!['above','below'].includes(direction)||!/^\d{1,10}(?:\.\d{1,6})?$/.test(t||'')||threshold<=0||rest.length)return 'Use /alert TICKER@MIC CURRENCY above|below price. Example: /alert AAPL@XNGS USD above 200 (illustrative).';
    const r=await db(env,`INSERT INTO cloud_alerts(chat,listing,currency,direction,threshold,created_day)
      SELECT ?,?,?,?,?,? WHERE (SELECT count(*) FROM cloud_alerts WHERE chat=? AND status='active')<10 AND
      (SELECT count(*) FROM cloud_alerts WHERE chat=?)<100`,chat,listing,currency,direction,threshold,day(now),chat,chat).run();
    return r.meta?.changes?'Saved one-shot completed-close alert. Up to one rule checked per scheduled run; not intraday. /alerts':'Alert limit reached (10 active, 100 total).';
  }
  if(cmd==='unalert'){
    if(!/^\d{1,12}$/.test(arg))return 'Use /unalert ID from /alerts.';
    const r=await db(env,"UPDATE cloud_alerts SET status='cancelled' WHERE chat=? AND id=? AND status='active'",chat,Number(arg)).run();
    return r.meta?.changes?'Alert cancelled.':'No active matching alert.';
  }
  const {results}=await db(env,"SELECT * FROM cloud_alerts WHERE chat=? ORDER BY CASE status WHEN 'active' THEN 0 ELSE 1 END,id DESC LIMIT 15",chat).all();
  return ['Completed-close alerts',...results.map(r=>'#'+r.id+' '+r.listing+' '+r.currency+' '+r.direction+' '+r.threshold+' · '+(r.status==='matched'?'matched; delivery unconfirmed':r.status)+(r.observed_day?' · '+r.observed_day+' '+r.observed_close:'')),...(!results.length?['No alerts. /alert for help.']:[]),'Checks use daily closes, not live prices. Matched rules are not automatically resent.'].join('\n');
}
async function checkAlert(env,chat,history,notify,now=new Date()){
  const today=day(now);
  const r=await db(env,"SELECT * FROM cloud_alerts WHERE chat=? AND status='active' AND (last_attempt IS NULL OR substr(last_attempt,1,10)<?) ORDER BY COALESCE(last_attempt,''),id LIMIT 1",chat,today).first();
  if(!r)return {state:'none'};
  const claimed=await db(env,"UPDATE cloud_alerts SET last_attempt=? WHERE chat=? AND id=? AND status='active' AND (last_attempt IS NULL OR substr(last_attempt,1,10)<?)",now.toISOString(),chat,r.id,today).run();
  if(!claimed.meta?.changes)return {state:'none'};
  let q;
  try{const h=await history(r.listing,8);if(h.item.ref.toUpperCase()!==r.listing||h.item.currency!==r.currency)throw Error('identity');q=latest(h,now);}catch{return {state:'pending'};}
  // Don't fire on a close dated before the alert was created.
  if(q.date<r.created_day)return {state:'pending'};
  if(!(r.direction==='above'?q.close>=r.threshold:q.close<=r.threshold))return {state:'checked'};
  const claim=await db(env,"UPDATE cloud_alerts SET status='matched',observed_day=?,observed_close=? WHERE chat=? AND id=? AND status='active'",q.date,q.close,chat,r.id).run();
  if(!claim.meta?.changes)return {state:'none'};
  try{
    if(await notify('FinYups · price alert #'+r.id+'\n'+r.listing+' '+r.direction+' '+r.threshold+' '+r.currency+'\nVerified completed close: '+q.close+' ('+q.date+')\nNot a live quote or trade instruction.')){
      await db(env,"UPDATE cloud_alerts SET status='sent' WHERE chat=? AND id=? AND status='matched'",chat,r.id).run();
      return {state:'sent'};
    }
  }catch{}
  return {state:'matched'};
}
async function valuation(env,chat,book="real",now=new Date()){
  if(!["real","paper"].includes(book))return "Use /valuation real or /valuation paper.";
  const {results}=await db(env,"SELECT * FROM ledger_trades WHERE chat=? AND book=? AND voided=0 ORDER BY id LIMIT 200",chat,book).all();
  const {positions}=summarize(results),held=[...positions].filter(([,p])=>p.qty>0n);
  const marks=await db(env,"SELECT * FROM position_marks WHERE chat=? AND book=?",chat,book).all();
  const byRef=new Map(marks.results.map(m=>[m.listing,m]));
  let value=0,basis=0,covered=0,totalBasis=0,days=[];
  for(const [ref,p] of held){
    totalBasis+=Number(p.basis)/100;
    const m=byRef.get(ref);
    if(!m||m.qty_units!==Number(p.qty)||m.basis_paise!==Number(p.basis)||gap(day(now),m.close_day)>7||m.close_day>=day(now))continue;
    value+=m.value_paise/100;basis+=m.basis_paise/100;covered++;days.push(m.close_day);
  }
  return ["Cached completed-close valuation · "+book,"Coverage: "+covered+"/"+held.length+" open holdings","Total recorded cost: "+inr(totalBasis),
    ...(covered?["Covered subset value: "+inr(value),"Covered subset basis: "+inr(basis),"Covered unrealized difference: "+inr(value-basis),"Close dates: "+days.sort()[0]+" to "+days.at(-1)]:["No current compatible INR marks."]),
    covered===held.length&&covered?"All open positions covered; close dates may differ.":"Partial coverage; no total portfolio valuation claimed.",
    "Excludes tax, income, exit costs and unrecorded corporate actions. /mark "+book+" 1 refreshes one holding. No live quote."].join("\n");
}
async function refreshOneMark(env,chat,history,fx,now=new Date()){
  const {results}=await db(env,"SELECT * FROM ledger_trades WHERE chat=? AND book='real' AND voided=0 ORDER BY id LIMIT 200",chat).all();
  const {positions}=summarize(results);
  const refs=[...positions].filter(([,p])=>p.qty>0n).map(([ref])=>ref).sort();
  if(!refs.length)return {state:"none"};
  const attempts=await db(env,"SELECT listing,last_attempt FROM mark_attempts WHERE chat=?",chat).all();
  const prior=new Map(attempts.results.map(x=>[x.listing,x.last_attempt]));
  const selected=refs.filter(ref=>!prior.has(ref)||prior.get(ref).slice(0,10)<day(now)).sort((a,b)=>(prior.get(a)||"").localeCompare(prior.get(b)||""))[0];
  if(!selected)return {state:"none"};
  const claim=await db(env,`INSERT INTO mark_attempts(chat,listing,last_attempt) VALUES(?,?,?)
    ON CONFLICT(chat,listing) DO UPDATE SET last_attempt=excluded.last_attempt WHERE substr(mark_attempts.last_attempt,1,10)<?`,chat,selected,now.toISOString(),day(now)).run();
  if(!claim.meta?.changes)return {state:"none"};
  await markPortfolio(env,chat,"real "+(refs.indexOf(selected)+1),history,fx,now);
  return {state:"checked"};
}
export {latest,fxAt,parseFX,markPortfolio,valuation,refreshOneMark,alertCommand,checkAlert};
