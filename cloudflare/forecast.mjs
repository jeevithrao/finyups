// Small, experimental price-only forecast lab. The two predictions are frozen
// at creation. Only already-scored outcomes can influence model selection.
const day = (date=new Date()) => date.toISOString().slice(0,10);
const addDays=(d,n)=>day(new Date(Date.parse(d+'T00:00:00Z')+n*86400000));
const get=(env,sql,...args)=>env.DB.prepare(sql).bind(...args);
const error=(prediction,actual)=>100*Math.abs(prediction/actual-1);
const REF=/^[A-Z0-9][A-Z0-9.:-]{0,29}@[A-Z0-9][A-Z0-9_-]{0,19}$/;
const quote=(n)=>Number(n).toPrecision(5);
function disjoint(rows) {
  const selected=[];
  let boundary="9999-99-99";
  for(const r of [...rows].sort((a,b)=>b.actual_day.localeCompare(a.actual_day))) {
    if(r.actual_day<=boundary){selected.push(r);boundary=r.baseline_day;}
  }
  return selected;
}
function selectModel(rows) {
  if(rows.length<10)return 'flat';
  const flat=rows.reduce((s,r)=>s+error(r.flat,r.actual),0)/rows.length;
  const drift=rows.reduce((s,r)=>s+error(r.drift,r.actual),0)/rows.length;
  return drift<flat*0.9?'drift':'flat';
}
function predictions(rows,horizon,today) {
  const dates=[...rows.keys()].filter(d=>d<today).sort();
  if(dates.length<21||dates.at(-1)<addDays(today,-7))throw Error('stale or insufficient');
  const latest=dates.at(-1),baseline=rows.get(latest),first=dates.at(-21);
  const span=(Date.parse(latest)-Date.parse(first))/86400000;
  if(span<20||span>60)throw Error('invalid span');
  const elapsed=(Date.parse(addDays(today,horizon))-Date.parse(latest))/86400000;
  const drift=baseline*Math.exp(Math.max(-0.2,Math.min(0.2,Math.log(baseline/rows.get(first))/span*elapsed)));
  if(!Number.isFinite(drift)||drift<=0)throw Error('invalid estimate');
  return {latest,baseline,drift};
}
function outcome(record,history,today) {
  if(history.item.currency!==record.currency||history.item.ref.toUpperCase()!==record.listing)return {note:'Listing or currency changed'};
  const original=history.rows.get(record.baseline_day);
  if(!original||Math.abs(original/record.baseline-1)>0.005)return {note:'Baseline missing or revised; not scored'};
  const dates=[...history.rows.keys()].filter(d=>d<today).sort();
  const actualDay=dates.find(d=>d>=record.target_day);
  if(!actualDay||!dates.some(d=>d<record.target_day))return {note:'Waiting for completed target observation'};
  // A long provider gap must never be presented as a normal horizon measurement.
  if(actualDay>addDays(record.target_day,7))return {note:'Long market/data gap; not scored'};
  return {actualDay,actual:history.rows.get(actualDay)};
}
async function evaluateOne(env,chat,loadHistory,now=new Date()) {
  const today=day(now);
  const row=await get(env,`SELECT * FROM cloud_forecasts WHERE chat=? AND actual IS NULL AND target_day<?
    AND target_day>=? AND (last_attempt IS NULL OR substr(last_attempt,1,10)<?)
    ORDER BY COALESCE(last_attempt,''),target_day,id LIMIT 1`,chat,today,addDays(today,-90),today).first();
  if(!row)return {state:'none'};
  // Claim the one daily attempt before fetching, including simultaneous scheduled
  // and manual checks. Unsuccessful claims are eligible again the next UTC day.
  const stamp=now.toISOString();
  const claim=await get(env,`UPDATE cloud_forecasts SET last_attempt=? WHERE id=? AND chat=? AND actual IS NULL
    AND (last_attempt IS NULL OR substr(last_attempt,1,10)<?)`,stamp,row.id,chat,today).run();
  if(!claim.meta?.changes)return {state:'none'};
  let result;
  try{result=outcome(row,await loadHistory(row.listing,100),today);}catch{result={note:'Provider unavailable; retry later'};}
  if(result.actual!==undefined){
    const saved=await get(env,'UPDATE cloud_forecasts SET actual_day=?,actual=?,note=NULL WHERE id=? AND chat=? AND actual IS NULL',result.actualDay,result.actual,row.id,chat).run();
    return {state:saved.meta?.changes?'scored':'none'};
  }
  await get(env,'UPDATE cloud_forecasts SET note=? WHERE id=? AND chat=? AND actual IS NULL',result.note,row.id,chat).run();
  return {state:'pending'};
}
async function forecastCommand(env,chat,cmd,arg,loadHistory,now=new Date()) {
  const today=day(now);
  if(cmd==='evaluate'){
    const result=await evaluateOne(env,chat,loadHistory,now);
    return ({scored:'Saved one completed outcome. See /forecasts.',pending:'Checked one forecast; a verified outcome is not available yet.',none:'No forecast eligible for evaluation right now. Checks resume on the next UTC day.'})[result.state];
  }
  if(cmd==='forecasts'){
    const {results}=await get(env,'SELECT * FROM cloud_forecasts WHERE chat=? ORDER BY id DESC LIMIT 8',chat).all();
    return ['Experimental forecast log (latest 8)',...results.map(r=>{
      const pred=r[r.chosen],base='#'+r.id+' '+r.listing+' · '+r.target_day+' UTC · '+r.horizon+'d\n'+r.chosen+' '+quote(pred)+' '+r.currency;
      if(r.actual!==null)return base+' → actual '+quote(r.actual)+' ('+r.actual_day+') · error '+error(pred,r.actual).toFixed(2)+'%\nFlat error '+error(r.flat,r.actual).toFixed(2)+'% · drift error '+error(r.drift,r.actual).toFixed(2)+'%';
      return base+' · '+(r.target_day<addDays(today,-90)?'evaluation window expired':r.note||'pending');
    }),...(!results.length?['No forecasts yet. /forecast AAPL@XNGS 7']:[]),'Price only; errors do not guarantee future accuracy. /evaluate checks one eligible forecast.'].join('\n\n');
  }
  const [refRaw,h,...extra]=arg.split(/\s+/),ref=refRaw.toUpperCase(),horizon=Number(h);
  if(!REF.test(ref)||!['7','30'].includes(h)||extra.length)return 'Use /forecast TICKER@MIC 7 or 30 (calendar days). Find an exact listing with /search.';
  const count=await get(env,'SELECT count(*) AS n FROM cloud_forecasts WHERE chat=?',chat).first();
  if(count.n>=500)return 'Forecast log capacity reached (500 records). No new forecasts recorded.';
  let history,p;
  try{history=await loadHistory(ref,31);p=predictions(history.rows,horizon,today);}catch{return 'Forecast unavailable: need at least 21 recent verified completed closes, correct listing and provider access.';}
  const listing=history.item.ref.toUpperCase(),currency=history.item.currency;
  const past=await get(env,`SELECT flat,drift,actual,baseline_day,actual_day FROM cloud_forecasts WHERE chat=? AND listing=? AND horizon=?
    AND currency=? AND actual IS NOT NULL ORDER BY actual_day DESC,id DESC LIMIT 30`,chat,listing,horizon,currency).all();
  const evidence=disjoint(past.results),selected=selectModel(evidence),target=addDays(today,horizon);
  const res=await get(env,`INSERT OR IGNORE INTO cloud_forecasts(chat,listing,currency,created_day,baseline_day,baseline,target_day,horizon,flat,drift,chosen)
    SELECT ?,?,?,?,?,?,?,?,?,?,? WHERE
    (SELECT count(*) FROM cloud_forecasts WHERE chat=?)<500 AND
    (SELECT count(*) FROM cloud_forecasts WHERE chat=? AND actual IS NULL AND target_day>=?)<12`,
    chat,listing,currency,today,p.latest,p.baseline,target,horizon,p.baseline,p.drift,selected,chat,chat,addDays(today,-90)).run();
  if(!res.meta?.changes)return 'Already recorded today for this listing/horizon, or 12 pending/500 total limit reached. See /forecasts.';
  return ['Experimental forecast · '+listing,'Last completed close: '+quote(p.baseline)+' '+currency+' ('+p.latest+')',
    'Target: '+target+' UTC; score first completed close on or after this date.',
    'No-change baseline: '+quote(p.baseline),'Recent trend estimate: '+quote(p.drift),
    'Selected: '+selected+' · '+quote(selected==='flat'?p.baseline:p.drift)+' '+currency,
    'Prior scored comparisons: '+evidence.length+' non-overlapping (need 10 before switching; drift must beat flat error by >10%).',
    'Not an investment signal or probability. Forecast is recorded; /forecasts shows future outcome and error.'].join('\n');
}
export {forecastCommand,evaluateOne,selectModel,predictions,outcome,disjoint};
