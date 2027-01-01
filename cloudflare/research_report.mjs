const day=()=>new Date().toISOString().slice(0,10);
const shift=(d,n)=>new Date(Date.parse(d+'T00:00:00Z')+n*86400000).toISOString().slice(0,10);
const pct=n=>(n*100).toFixed(2)+'%';
const label=s=>String(s||'').slice(0,90);
function report(a,b=null,window=null,converted=false){
  let dates=[...a.rows.keys()].filter(d=>!b||b.rows.has(d)).sort();
  if(dates.length<2)return 'Not enough verified completed daily observations for this report.';
  const end=dates.at(-1);
  if(window)dates=dates.filter(d=>d>=shift(end,-window));
  if(dates.length<2)return 'Not enough common completed observations in this requested window.';
  const start=dates[0],age=(Date.parse(day())-Date.parse(end))/86400000;
  function summary(x){
    const first=x.rows.get(start),last=x.rows.get(end),returns=[];
    let peak=first,drawdown=0,min=first,max=first,prev=null,up=0;
    for(const d of dates){
      const close=x.rows.get(d);
      if(prev!==null){const r=close/prev-1;returns.push(r);if(r>0)up++;}
      peak=Math.max(peak,close);drawdown=Math.min(drawdown,close/peak-1);min=Math.min(min,close);max=Math.max(max,close);prev=close;
    }
    const avg=returns.reduce((n,r)=>n+r,0)/returns.length;
    const volatility=returns.length>1?Math.sqrt(returns.reduce((n,r)=>n+(r-avg)**2,0)/(returns.length-1)):null;
    return [x.item.ref+' · '+x.item.currency, [label(x.item.name),label(x.item.country),label(x.item.type)].filter(Boolean).join(' · '),
      first.toFixed(2)+' → '+last.toFixed(2)+' · '+pct(last/first-1),
      'Sample close range: '+min.toFixed(2)+'–'+max.toFixed(2),
      'Maximum close drawdown: '+pct(drawdown)+' (largest peak-to-later-close decline)',
      'Positive close intervals: '+up+'/'+returns.length,
      'Close-to-close variability: '+(volatility===null?'not enough data':pct(volatility)+' sample standard deviation')].filter(Boolean).join('\n');
  }
  const relative=b?(a.item.currency===b.item.currency?
    'A minus B return: '+((a.rows.get(end)/a.rows.get(start)-b.rows.get(end)/b.rows.get(start))*100).toFixed(2)+' percentage points.':
    'Different currencies: returns are local-price changes; no excess return or INR ranking shown.'):'';
  const requested=window?'Requested trailing '+window+' calendar days from latest shared close; actual sample shown.':'Recent close sample.';
  return ['Daily price research',start+' to '+end+' · '+dates.length+' '+(b?'shared ':'')+'observations',requested,
    ...(age>7?['Caution: latest observation is '+age+' calendar days old; data may be stale.']:[]),
    summary(a),...(b?[summary(b),relative]:[]),
    (converted?'INR price-only, converted using matching or preceding FX closes (maximum 7-day gap); no dividends, fees, coupons or live quote.':'Price-only, split-adjusted request; no dividends, FX, fees, fundamentals, coupons or live quote.')+' Intervals may span multiple days; variability is not annualized. Source: Twelve Data. Report depends on exact market entitlement.',
    '/dividends '+a.item.ref+' for reported distributions if accessible; /guide research for explanations.'].join('\n\n');
}
function validateCorporate(data,item){
  const m=data?.meta||{},same=(a,b)=>String(a||'').toUpperCase()===String(b||'').toUpperCase();
  if(!same(m.symbol,item.symbol)||!item.symbol||!(item.mic&&m.mic_code?same(m.mic_code,item.mic):m.exchange&&item.exchange&&same(m.exchange,item.exchange))||!item.currency||!same(m.currency,item.currency))throw Error('unverified identity');
}
function dividendReport(data,item,today=day()){
  validateCorporate(data,item);
  if(!Array.isArray(data.dividends)||data.dividends.length>1000)throw Error('invalid rows');
  const records=new Map(),start=shift(today,-365);
  for(const row of data.dividends){
    const d=String(row.ex_date||''),v=Number(row.amount);
    if(!/^\d{4}-\d{2}-\d{2}$/.test(d)||!Number.isFinite(Date.parse(d+'T00:00:00Z'))||shift(d,0)!==d||row.amount===null||row.amount===''||typeof row.amount==='boolean'||!Number.isFinite(v)||v<0)throw Error('invalid event');
    if(d<start||d>=today)continue;
    if(records.has(d)&&records.get(d)!==v)throw Error('conflicting event');
    records.set(d,v);
  }
  const events=[...records].sort((a,b)=>b[0].localeCompare(a[0]));
  return ['Reported distribution events · '+item.ref,'Ex-dates, not payment dates · '+item.currency+' per share/unit',
    ...events.slice(0,12).map(([d,v])=>d+' · '+v.toFixed(4)),
    ...(!events.length?['No verified events returned in the last 365 days; this does not establish zero dividends.']:[]),
    ...(events.length>12?['Showing latest 12 of '+events.length+' returned events.']:[]),
    'Raw provider amounts; splits, coverage and special payouts are not normalized. Trailing yield and future payment estimates withheld. Source: Twelve Data; actual receipt is not verified. /received to record net cash.'].join('\n');
}
export {report,dividendReport,shift};

// Only show a trailing reported yield when both listing identity and split
// history verify, there is a full price lookback, and positive ex-date data exists.
function verifiedYield(history,distributions,splits,today=day()){
  const item=history.item,dates=[...history.rows.keys()].filter(d=>d<today).sort(),end=dates.at(-1);
  if(!end||end<shift(today,-7)||dates[0]>shift(end,-365))throw Error("insufficient close coverage");
  const start=shift(end,-365);
  validateCorporate(distributions,item);
  const m=splits?.meta||{},same=(a,b)=>String(a||"").toUpperCase()===String(b||"").toUpperCase();
  if(!same(m.symbol,item.symbol)||!(item.mic&&m.mic_code?same(m.mic_code,item.mic):m.exchange&&item.exchange&&same(m.exchange,item.exchange))||(m.currency&&!same(m.currency,item.currency))||!Array.isArray(splits.splits))throw Error("unverified split identity");
  if(splits.splits.length>1000||!Array.isArray(distributions.dividends)||distributions.dividends.length>1000)throw Error("invalid events");
  for(const event of splits.splits){
    const date=String(event.date||"");
    if(!/^\d{4}-\d{2}-\d{2}$/.test(date)||!Number.isFinite(Date.parse(date))||shift(date,0)!==date||date>=start&&date<=today)throw Error("split detected or malformed");
  }
  const events=new Map();
  for(const event of distributions.dividends){
    const date=String(event.ex_date||""),v=Number(event.amount);
    if(!/^\d{4}-\d{2}-\d{2}$/.test(date)||!Number.isFinite(Date.parse(date))||shift(date,0)!==date||event.amount===null||event.amount===""||typeof event.amount==="boolean"||!Number.isFinite(v)||v<0)throw Error("bad distribution");
    if(date<=start||date>end)continue;
    if(events.has(date)&&events.get(date)!==v)throw Error("conflicting distribution");
    events.set(date,v);
  }
  const sum=[...events.values()].reduce((a,b)=>a+b,0),close=history.rows.get(end);
  if(!(sum>0)||!Number.isFinite(sum/close))throw Error("no positive events");
  return ["Trailing reported distribution yield · "+item.ref,start+" to "+end+" · "+events.size+" ex-date records",
    "Reported gross amount per share/unit: "+sum.toFixed(4)+" "+item.currency,"Completed close: "+close.toFixed(4)+" "+item.currency,
    "Trailing reported gross yield: "+(sum/close*100).toFixed(2)+"%",
    "Provider returned no splits in the checked window. Coverage may be incomplete; special distributions, tax, FX, fees and future income are not inferred. This is not a payout schedule, sustainability rating or recommendation. Source: Twelve Data; /filings for supported US issuer cash coverage."].join("\n");
}
export {verifiedYield};
