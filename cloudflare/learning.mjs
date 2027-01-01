import {predictions,forecastCommand} from './forecast.mjs';
const db=(env,sql,...args)=>env.DB.prepare(sql).bind(...args);
const day=(d=new Date())=>d.toISOString().slice(0,10);
const shift=(d,n)=>day(new Date(Date.parse(d+'T00:00:00Z')+n*86400000));
const error=(pred,actual)=>100*Math.abs(pred/actual-1);
const REF=/^[A-Z0-9][A-Z0-9.:-]{0,29}@[A-Z0-9][A-Z0-9_-]{0,19}$/;
async function trackCommand(env,chat,cmd,arg){
  if(cmd==='forecasttracks'){
    const {results}=await db(env,'SELECT * FROM forecast_tracks WHERE chat=? ORDER BY active DESC,listing,horizon LIMIT 20',chat).all();
    return ['Recurring forecasts',...results.map(r=>r.listing+' '+r.horizon+'d · '+(r.active?'active':'stopped')), ...(!results.length?['No schedules. /forecasttrack ID from /forecasts.']:[]),'One eligible renewal per scheduled run; no orders.'].join('\n');
  }
  if(!/^\d{1,12}$/.test(arg))return 'Use /'+cmd+' ID from /forecasts.';
  const row=await db(env,'SELECT listing,currency,horizon FROM cloud_forecasts WHERE chat=? AND id=?',chat,Number(arg)).first();
  if(!row)return 'No matching forecast ID.';
  if(cmd==='forecaststop'){
    await db(env,'UPDATE forecast_tracks SET active=0 WHERE chat=? AND listing=? AND horizon=?',chat,row.listing,row.horizon).run();
    return 'Recurring forecast stopped; prior records preserved.';
  }
  const occupied=await db(env,'SELECT active FROM forecast_tracks WHERE chat=? AND listing=? AND horizon=?',chat,row.listing,row.horizon).first();
  if(occupied?.active)return 'Already active.';
  const r=await db(env,`INSERT INTO forecast_tracks(chat,listing,currency,horizon,active)
    SELECT ?,?,?,?,1 WHERE (SELECT count(*) FROM forecast_tracks WHERE chat=? AND active=1)<5
      AND ((SELECT count(*) FROM forecast_tracks WHERE chat=?)<20 OR EXISTS(SELECT 1 FROM forecast_tracks WHERE chat=? AND listing=? AND horizon=?))
    ON CONFLICT(chat,listing,horizon) DO UPDATE SET active=1,currency=excluded.currency,last_attempt=NULL`,
    chat,row.listing,row.currency,row.horizon,chat,chat,chat,row.listing,row.horizon).run();
  return r.meta?.changes?'Recurring forecast enabled. Renewal waits until the prior forecast is scored or expires; /forecaststop ID cancels.':'Schedule limit reached.';
}
async function renewOne(env,chat,history,now=new Date()){
  const today=day(now);
  const track=await db(env,`SELECT t.* FROM forecast_tracks t WHERE t.chat=? AND t.active=1 AND
    (t.last_attempt IS NULL OR substr(t.last_attempt,1,10)<?)
    AND NOT EXISTS(SELECT 1 FROM cloud_forecasts f WHERE f.chat=t.chat AND f.listing=t.listing AND f.horizon=t.horizon
      AND (f.created_day=? OR (f.actual IS NULL AND f.target_day>=?)))
    ORDER BY COALESCE(t.last_attempt,''),t.listing,t.horizon LIMIT 1`,chat,today,today,shift(today,-90)).first();
  if(!track)return {state:'none'};
  const claimed=await db(env,"UPDATE forecast_tracks SET last_attempt=? WHERE chat=? AND listing=? AND horizon=? AND active=1 AND (last_attempt IS NULL OR substr(last_attempt,1,10)<?)",now.toISOString(),chat,track.listing,track.horizon,today).run();
  if(!claimed.meta?.changes)return {state:'none'};
  await forecastCommand(env,chat,'forecast',track.listing+' '+track.horizon,async(ref,size)=>{
    const h=await history(ref,size);
    if(h.item.currency!==track.currency||h.item.ref.toUpperCase()!==track.listing)throw Error('identity');
    // Recheck stop after fetching; a concurrent stop immediately before insert
    // may still permit this one in-flight forecast, documented.
    const active=await db(env,'SELECT active FROM forecast_tracks WHERE chat=? AND listing=? AND horizon=?',chat,track.listing,track.horizon).first();
    if(!active?.active)throw Error('stopped');
    return h;
  },now);
  const saved=await db(env,'SELECT id FROM cloud_forecasts WHERE chat=? AND listing=? AND horizon=? AND created_day=?',chat,track.listing,track.horizon,today).first();
  return {state:saved?'renewed':'pending'};
}
function historical(rows,horizon){
  const dates=[...rows.keys()].sort(),out=[];
  // Walk-forward: use exactly 21 closes before each simulated issuance date.
  // Non-overlapping windows; no prediction is fit using the target observation.
  for(let i=20;i<dates.length-1;){
    const issue=shift(dates[i],1),target=shift(issue,horizon);
    const j=dates.findIndex((d,k)=>k>i&&d>=target);
    if(j<0)break;
    if(dates[j]>shift(target,7)){i=j;continue;}
    try{
      const p=predictions(new Map(dates.slice(i-20,i+1).map(d=>[d,rows.get(d)])),horizon,issue);
      out.push({from:p.latest,to:dates[j],flat:p.baseline,drift:p.drift,actual:rows.get(dates[j])});
    }catch{}
    i=j;
  }
  return out;
}
function metrics(rows){
  if(!rows.length)return 'No scored observations.';
  const avg=k=>(rows.reduce((s,r)=>s+error(r[k],r.actual),0)/rows.length).toFixed(2)+'%';
  return 'Count: '+rows.length+' · Flat MAPE '+avg('flat')+' · Drift MAPE '+avg('drift');
}
async function learningCommand(env,chat,cmd,arg,history){
  if(cmd==='accuracy'){
    const {results}=await db(env,'SELECT * FROM cloud_forecasts WHERE chat=? AND actual IS NOT NULL ORDER BY id DESC LIMIT 500',chat).all();
    return ['Prospective forecast evaluation',...([7,30].map(h=>{const r=results.filter(x=>x.horizon===h);const chosen=r.length?(r.reduce((s,x)=>s+error(x[x.chosen],x.actual),0)/r.length).toFixed(2)+'%':'n/a';return h+'d · '+metrics(r)+' · selected MAPE '+chosen;})),
      'Descriptive recorded errors may include overlapping periods and different assets. Not a profitability estimate. Selection still requires 10 matching non-overlapping completed records.'].join('\n');
  }
  const [ref,h,...rest]=arg.split(/\s+/);
  if(!REF.test(ref.toUpperCase())||!['7','30'].includes(h)||rest.length)return 'Use /backtest TICKER@MIC 7|30. Small historical walk-forward diagnostic, not trading simulation.';
  try{
    const series=await history(ref,100),rows=historical(series.rows,Number(h));
    return ['Historical walk-forward · '+series.item.ref+' · '+h+'d',metrics(rows),...rows.slice(-5).map(r=>r.from+' → '+r.to+' · flat '+error(r.flat,r.actual).toFixed(2)+'% · drift '+error(r.drift,r.actual).toFixed(2)+'%'),
      'Up to 100 currently available completed closes; non-overlapping sample, retrospective split-adjusted data can be revised. Small sample; no strategy returns, fees or predictive guarantee. Historical results do not change live model selection.'].join('\n');
  }catch{return 'Historical diagnostic unavailable for this exact listing.';}
}
export {trackCommand,renewOne,historical,learningCommand};
