// Explicit input calculations and manual net cash income. No quote or broker access.
const REF=/^[A-Z0-9][A-Z0-9.:-]{0,29}@[A-Z0-9][A-Z0-9_-]{0,19}$/;
const BOOKS=['real','paper'];
const stmt=(env,sql,...args)=>env.DB.prepare(sql).bind(...args);
const rupees=n=>'₹'+n.toFixed(2);
const displayPaise=n=>rupees(Number(n)/100);
const day=()=>new Date().toISOString().slice(0,10);
function dateOK(s){return /^\d{4}-\d{2}-\d{2}$/.test(s)&&Number.isFinite(Date.parse(s+'T00:00:00Z'))&&new Date(s+'T00:00:00Z').toISOString().slice(0,10)===s&&s<=day()&&s>='1900-01-01';}
function numeric(s,lo,hi){
  if(!/^(?:\d{1,12}(?:\.\d{1,8})?|\.\d{1,8})$/.test(s||''))throw Error('number');
  const n=Number(s);if(!Number.isFinite(n)||n<lo||n>hi)throw Error('range');return n;
}
function scenario(monthly,y,years,reinvest) {
  let balance=0,cash=0;
  for(let i=0;i<years*12;i++){
    const payment=balance*y/1200;
    if(reinvest)balance+=payment;else cash+=payment;
    balance+=monthly;
  }
  return {contributed:monthly*years*12,balance,cash,annual:balance*y/100,monthly:balance*y/1200};
}
function bondMath(price,face,coupon,years,freq){
  const n=Math.round(years*freq);
  if(![1,2,4,12].includes(freq)||n<1||Math.abs(years*freq-n)>1e-7)throw Error('periods');
  const payment=face*coupon/100/freq;
  const value=r=>Math.abs(r)<1e-10?payment*n+face:payment*(1-Math.pow(1+r,-n))/r+face*Math.pow(1+r,-n);
  let lo=-.95,hi=10;
  if(value(lo)<price||value(hi)>price)throw Error('yield');
  for(let i=0;i<90;i++){const mid=(lo+hi)/2;if(value(mid)>price)lo=mid;else hi=mid;}
  return {annual:payment*freq,current:payment*freq/price*100,ytm:(lo+hi)/2*freq*100};
}
const scenarioNote='Illustrative only: constant yield/value, monthly payouts on opening balance, month-end contributions; no taxes, fees, inflation or price losses. Actual payouts may be irregular or zero.';
function calculate(cmd,arg,budget){
  const p=arg.trim().split(/\s+/);
  if(cmd==='incomeplan'){
    try{
      if(p.length!==3||!['cash','reinvest'].includes(p[2]))throw Error('format');
      const y=numeric(p[0],0,100),years=numeric(p[1],1,50);
      if(!Number.isInteger(years))throw Error('years');
      const r=scenario(budget,y,years,p[2]==='reinvest');
      return ['Income scenario · '+p[2], 'Monthly contribution: '+rupees(budget)+' · Assumed yield '+y+'% · '+years+' years',
        'Contributed: '+rupees(r.contributed),'Modeled ending balance: '+rupees(r.balance),
        'Cumulative cash withdrawn: '+rupees(r.cash),'Ending annual income run-rate: '+rupees(r.annual),'Monthly equivalent: '+rupees(r.monthly),scenarioNote].join('\n');
    }catch{return 'Use /incomeplan annual_yield_percent years cash|reinvest · example /incomeplan 5 5 cash. Uses your /budget; yield is an assumption, not a current rate.';}
  }
  if(cmd==='target'){
    try{
      if(p.length!==2)throw Error('format');
      const target=numeric(p[0],1,10000000),y=numeric(p[1],.01,100),capital=target*1200/y;
      return ['Illustrative income target','Monthly equivalent: '+rupees(target)+' · Assumed yield '+y+'%',
        'Capital required: '+rupees(capital),'Monthly contribution: '+rupees(budget),
        'Time at zero growth/no reinvestment: '+(capital/budget/12).toFixed(1)+' years',scenarioNote].join('\n');
    }catch{return 'Use /target desired_monthly_income_INR assumed_annual_yield_percent · example /target 500 5.';}
  }
  if(cmd==='afford'){
    try{
      if(p.length!==5||!['whole','fractional'].includes(p[4]))throw Error('format');
      const price=numeric(p[0],.000001,1000000000),fx=numeric(p[1],.000001,1000000),fixed=numeric(p[2],0,10000000),percent=numeric(p[3],0,100);
      const unit=price*fx,available=Math.max(0,budget-fixed),raw=available/(unit*(1+percent/100));
      if(!Number.isFinite(raw)||raw>1e9)throw Error('quantity range');
      const units=p[4]==='whole'?Math.floor(raw):Math.floor(raw*1e6)/1e6;
      const gross=units*unit,cost=units>0?gross*(1+percent/100)+fixed:0;
      return ['Illustrative budget fit','Budget: '+rupees(budget),'Assumed INR unit cost before fees: '+rupees(unit),
        'Modeled units: '+units.toFixed(6),'Modeled total: '+rupees(cost),'Remaining: '+rupees(Math.max(0,budget-cost)),
        'User-entered all-in fixed/percentage costs, not live brokerage or FX. Fractional availability, minimum order, taxes and actual fees must be verified with your broker. No broker recommendation.'].join('\n');
    }catch{return 'Use /afford price_per_unit INR_per_currency fixed_fee_INR percent_fee whole|fractional (INR FX=1). Example: /afford 200 1 5 0.5 whole. Uses /budget.';}
  }
  try{
    if(p.length!==5)throw Error('format');
    const price=numeric(p[0],.01,1e10),face=numeric(p[1],.01,1e10),coupon=numeric(p[2],0,100),years=numeric(p[3],1/12,50),freq=numeric(p[4],1,12);
    const r=bondMath(price,face,coupon,years,freq);
    return ['Illustrative fixed-rate bond (same currency for all inputs)','Annual coupon: '+r.annual.toFixed(2),'Current yield: '+r.current.toFixed(2)+'%',
      'Nominal annual yield to maturity: '+r.ytm.toFixed(2)+'%',
      'Coupon = interest on face value; current yield = coupon / price; YTM also includes redemption at face value. Assumes full periods, timely payments, non-callable bond, no accrued interest, tax or fees. Not a current quote or guarantee.'].join('\n');
  }catch{return 'Use /bond price face_value coupon_percent years payments_per_year (1, 2, 4 or 12). Example: /bond 980 1000 6 3 2. Enter verified bond terms.';}
}
async function incomeCommand(env,chat,cmd,arg){
  const parts=arg.trim().split(/\s+/),[book,ref,amount,date,...extra]=parts;
  if(cmd==='received'){
    const listing=ref?.toUpperCase(),receivedOn=date||day();
    if(!BOOKS.includes(book)||!REF.test(listing||'')||! /^\d{1,9}(?:\.\d{1,2})?$/.test(amount||'')||!dateOK(receivedOn)||extra.length)return 'Use /received real|paper TICKER@MIC net_INR [YYYY-MM-DD]. Record the amount actually received; paper is simulated.';
    const [whole,fraction='']=amount.split('.'),paise=Number(whole)*100+Number(fraction.padEnd(2,'0'));
    if(paise<1||paise>100000000000)return 'Income must be positive and within the record limit.';
    const res=await stmt(env,`INSERT INTO received_income(chat,book,listing,amount_paise,received_on,recorded_at)
      SELECT ?,?,?,?,?,? WHERE (SELECT count(*) FROM received_income WHERE chat=? AND book=?)<200
      AND EXISTS(SELECT 1 FROM ledger_trades WHERE chat=? AND book=? AND listing=? AND side='buy' AND voided=0)`,
      chat,book,listing,paise,receivedOn,new Date().toISOString(),chat,book,chat,book,listing).run();
    return res.meta?.changes?'Recorded '+displayPaise(paise)+' net '+book+' income for '+listing+'. /income '+book:'Not recorded: first record a buy for this listing in the same book, or the 200-entry income limit was reached.';
  }
  if(cmd==='undoincome'){
    if(!BOOKS.includes(book)||!/^\d{1,12}$/.test(ref||'')||parts.length!==2)return 'Use /undoincome real|paper ID from /income (latest active income entry only).';
    const res=await stmt(env,`UPDATE received_income SET voided=1 WHERE chat=? AND book=? AND id=? AND voided=0
      AND id=(SELECT MAX(id) FROM received_income WHERE chat=? AND book=? AND voided=0)`,chat,book,Number(ref),chat,book).run();
    return res.meta?.changes?'Income entry voided; retained in history.':'No change; only the latest active income entry can be voided.';
  }
  const selected=arg||'real';if(!BOOKS.includes(selected))return 'Use /income real or /income paper.';
  const {results}=await stmt(env,'SELECT * FROM received_income WHERE chat=? AND book=? ORDER BY id DESC LIMIT 200',chat,selected).all();
  const today=day(),month=today.slice(0,7),year=today.slice(0,4);
  const active=results.filter(r=>!r.voided);
  const total=items=>items.reduce((n,r)=>n+r.amount_paise,0);
  return ['Recorded '+selected+' income (net INR)','This month (UTC): '+displayPaise(total(active.filter(r=>r.received_on.startsWith(month)))),
    'Calendar year: '+displayPaise(total(active.filter(r=>r.received_on.startsWith(year)))),'All time: '+displayPaise(total(active)),
    ...results.slice(0,12).map(r=>'#'+r.id+' '+(r.voided?'VOID ':'')+r.received_on+' · '+r.listing+' · '+displayPaise(r.amount_paise)),
    ...(!results.length?['No payments recorded.']:[]),
    'Only amounts you entered; no current yield, future payments or tax inferred. /undoincome '+selected+' ID'].join('\n');
}
export {calculate,scenario,bondMath,incomeCommand};
