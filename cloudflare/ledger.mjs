// Manual, isolated INR cash-flow ledger. Quantity is micro-units; money is paise.
// Prices and FX are entered by the user, not inferred from a quote or broker.
const BOOKS = ['real','paper'];
const REF = /^[A-Z0-9][A-Z0-9.:-]{0,29}@[A-Z0-9][A-Z0-9_-]{0,19}$/;
const SCALE = 1000000n;
const MAX_QTY = 1000000000000n, MAX_MONEY = 100000000000n;
const get = (env,sql,...args) => env.DB.prepare(sql).bind(...args);
const round = (n,d) => (n+d/2n)/d;
function decimal(s, places=6) {
  if(!/^\d{1,9}(?:\.\d{1,6})?$/.test(s)) throw Error('decimal');
  const [whole,fraction='']=s.split('.');
  if(fraction.length>places) throw Error('precision');
  return BigInt(whole)*10n**BigInt(places)+BigInt(fraction.padEnd(places,'0'));
}
function fmtQty(q) {return (q/SCALE).toString()+'.'+(q%SCALE).toString().padStart(6,'0').replace(/0+$/,'').padEnd(1,'0');}
function inr(n) {
  const sign=n<0n?'-':''; if(n<0n)n=-n;
  return sign+'₹'+(n/100n).toString()+'.'+(n%100n).toString().padStart(2,'0');
}
function parseTrade(arg,side) {
  const [book,raw,qty,price,currency,fx,fees,...extra]=arg.trim().split(/\s+/);
  const listing=raw?.toUpperCase();
  if(extra.length||!BOOKS.includes(book)||!REF.test(listing||'')||! /^[A-Z]{3}$/.test(currency||'')||!fees)throw Error('format');
  const q=decimal(qty),p=decimal(price),f=decimal(fx),fee=decimal(fees,2);
  const gross=round(q*p*f*100n,SCALE**3n);
  if(q<=0n||q>MAX_QTY||p<=0n||f<=0n||gross<=0n||gross>MAX_MONEY||fee>MAX_MONEY||currency==='INR'&&f!==SCALE||side==='sell'&&fee>gross)throw Error('range');
  return {book,listing,q:Number(q),price,currency,fx,gross:Number(gross),fee:Number(fee)};
}
function summarize(rows) {
  const positions=new Map(); let realized=0n;
  for(const row of rows) {
    if(row.voided)continue;
    if(!positions.has(row.listing))positions.set(row.listing,{qty:0n,basis:0n,lots:[],currency:row.currency});
    const pos=positions.get(row.listing),q=BigInt(row.qty_units),gross=BigInt(row.gross_paise),fee=BigInt(row.fee_paise);
    if(row.side==='buy') {
      const cost=gross+fee;pos.qty+=q;pos.basis+=cost;pos.lots.push({q,cost});
    } else {
      let remaining=q, cost=0n;
      while(remaining>0n) {
        const lot=pos.lots[0]; if(!lot)throw Error('inconsistent ledger');
        const taken=remaining<lot.q?remaining:lot.q;
        const used=taken===lot.q?lot.cost:round(lot.cost*taken,lot.q);
        lot.q-=taken;lot.cost-=used;remaining-=taken;cost+=used;
        if(lot.q===0n)pos.lots.shift();
      }
      pos.qty-=q;pos.basis-=cost;realized+=gross-fee-cost;
    }
  }
  return {positions,realized};
}
const usage='Example: /buy paper AAPL@XNGS 0.1 200 USD 85 0\nFields: real/paper, listing, quantity, price per unit, currency (uppercase), INR per currency unit, fees in INR. For INR enter FX 1. Example prices are illustrative. Record in execution order; no broker orders.';
async function ledgerCommand(env,chat,cmd,arg) {
  if(cmd==='buy'||cmd==='sell'){
    let t;try{t=parseTrade(arg,cmd);}catch{return 'Invalid trade. '+usage.replace('/buy','/'+cmd);}
    // One atomic SQL statement prevents races and overselling even on parallel updates.
    const result=await get(env,`INSERT INTO ledger_trades(chat,book,listing,side,qty_units,price,currency,fx,gross_paise,fee_paise,recorded_at)
      SELECT ?,?,?,?,?,?,?,?,?,?,? WHERE
      (SELECT count(*) FROM ledger_trades WHERE chat=? AND book=?)<200
      AND NOT EXISTS(SELECT 1 FROM ledger_trades WHERE chat=? AND book=? AND listing=? AND currency<>? AND voided=0)
      AND (?='buy' OR COALESCE((SELECT SUM(CASE side WHEN 'buy' THEN qty_units ELSE -qty_units END)
        FROM ledger_trades WHERE chat=? AND book=? AND listing=? AND voided=0),0)>=?)`,
      chat,t.book,t.listing,cmd,t.q,t.price,t.currency,t.fx,t.gross,t.fee,new Date().toISOString(),
      chat,t.book,chat,t.book,t.listing,t.currency,cmd,chat,t.book,t.listing,t.q).run();
    if(!result.meta?.changes)return 'Not recorded: insufficient recorded units, currency conflict, or 200-entry book limit. Check /portfolio '+t.book+'.';
    return 'Recorded in '+t.book+' book: '+cmd+' '+fmtQty(BigInt(t.q))+' '+t.listing+'\nGross: '+inr(BigInt(t.gross))+' · Fees: '+inr(BigInt(t.fee))+'\nManual entry only; listing and prices are user supplied. /transactions '+t.book;
  }
  if(cmd==='undo'){
    const [book,id,...rest]=arg.split(/\s+/);
    if(!BOOKS.includes(book)||!/^\d{1,12}$/.test(id||'')||rest.length)return 'Use /undo real ID or /undo paper ID (latest active entry only).';
    const res=await get(env,`UPDATE ledger_trades SET voided=1 WHERE chat=? AND book=? AND id=? AND voided=0
      AND id=(SELECT MAX(id) FROM ledger_trades WHERE chat=? AND book=? AND voided=0)`,chat,book,Number(id),chat,book).run();
    return res.meta?.changes?'Latest entry voided; retained in transaction history.':'No change. Only the latest active entry in your book can be voided.';
  }
  const book=arg||'real';
  if(!BOOKS.includes(book))return 'Choose real or paper.';
  if(cmd==='transactions'){
    const {results}=await get(env,'SELECT * FROM ledger_trades WHERE chat=? AND book=? ORDER BY id DESC LIMIT 15',chat,book).all();
    return ['Latest 15 entries · '+book,...results.map(r=>'#'+r.id+' '+(r.voided?'VOID ':'')+r.side+' '+fmtQty(BigInt(r.qty_units))+' '+r.listing+' · '+inr(BigInt(r.gross_paise))+' gross · '+r.recorded_at.slice(0,10)),...(results.length?[]:['No entries yet.']),'/undo '+book+' ID — void latest active entry.'].join('\n');
  }
  const {results}=await get(env,'SELECT * FROM ledger_trades WHERE chat=? AND book=? AND voided=0 ORDER BY id LIMIT 200',chat,book).all();
  const {positions,realized}=summarize(results);
  const held=[...positions].filter(([,p])=>p.qty>0n);
  const basis=held.reduce((n,[,p])=>n+p.basis,0n);
  return ['Manual '+book+' portfolio','Remaining FIFO cost: '+inr(basis),'Realized P/L after entered fees: '+inr(realized),
    ...held.slice(0,15).map(([ref,p])=>ref+' · '+fmtQty(p.qty)+' units · cost '+inr(p.basis)),
    ...(held.length>15?['Showing first 15 of '+held.length+' holdings.']:[]),...(!held.length?['No open holdings.']:[]),
    'INR using your entered FX. No live valuation, tax calculation, broker sync or paper cash balance. Recorded payouts: /income '+book+'. /transactions '+book].join('\n');
}
export {ledgerCommand,parseTrade,summarize};
