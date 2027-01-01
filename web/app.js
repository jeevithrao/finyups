"use strict";
const $=id=>document.getElementById(id);
const token=document.querySelector('meta[name="finyups-session"]').content;
const marketNames={global:"Global",india:"India",us:"United States",uk:"United Kingdom",europe:"Europe",japan:"Japan",hongkong:"Hong Kong",singapore:"Singapore",canada:"Canada"};
const pageNames={overview:"Overview",research:"Research",forecast:"Forecast lab",compare:"Compare",income:"Income",portfolio:"Portfolio",news:"News & alerts",guide:"Getting started",settings:"Settings"};
const cssColor=name=>getComputedStyle(document.documentElement).getPropertyValue(name).trim();
const colors=()=>["--chart-one","--chart-two","--chart-three","--chart-four"].map(cssColor);
let state=null,page="overview",book="real",researchSeries=[],researchCurrency="",researchDemo=false,researchName="",range=12,portfolioSerial=0,newsSerial=0;
const charts=new Map();
function node(tag,text,cls){const n=document.createElement(tag);if(text!==undefined)n.textContent=text;if(cls)n.className=cls;return n;}
function text(id,value){$(id).textContent=value;}
function empty(id){$(id).replaceChildren();}
function inr(value){if(value===null||value===undefined||!Number.isFinite(Number(value)))return "Unavailable";return new Intl.NumberFormat("en-IN",{style:"currency",currency:"INR",maximumFractionDigits:2}).format(Number(value));}
function number(value,digits=2){return Number.isFinite(Number(value))?Number(value).toLocaleString("en-IN",{maximumFractionDigits:digits}):"—";}
function percent(n){return n===null||n===undefined?"N/A":(n>=0?"+":"")+(Number(n)*100).toFixed(2)+"%";}
function dateLabel(value){if(!value)return "—";const d=new Date(value);return Number.isFinite(d.getTime())?d.toLocaleDateString("en-IN",{day:"numeric",month:"short",year:"numeric"}):value;}
function safeLink(url,label){const a=node("a",label);try{const parsed=new URL(url);if(["http:","https:"].includes(parsed.protocol)&&!parsed.username&&!parsed.password){a.href=parsed.href;a.target="_blank";a.rel="noopener noreferrer";}}catch{}return a;}
let toastTimer;
function toast(message,error=false){const t=$("toast");t.textContent=message;t.classList.toggle("error",error);t.hidden=false;clearTimeout(toastTimer);toastTimer=setTimeout(()=>t.hidden=true,5000);}
async function api(path,data){const options={headers:{"X-FinYups-Session":token}};if(data!==undefined){options.method="POST";options.headers["Content-Type"]="application/json";options.body=JSON.stringify(data);}
  let res;try{res=await fetch("/api/"+path,options);}catch{throw Error("Local dashboard is unavailable. Check that it is running.");}
  let json;try{json=await res.json();}catch{throw Error("Unexpected dashboard response.");}
  if(!res.ok||json.error)throw Error(json.error||"Request failed.");return json;
}
function busy(button,on){if(!button)return;if(on){button.dataset.oldLabel=button.textContent;button.textContent="Working…";button.disabled=true;}else{if(button.textContent==="Working…")button.textContent=button.dataset.oldLabel||button.textContent;button.disabled=false;}}
function formValues(f){return Object.fromEntries(new FormData(f));}
async function action(command,arg=""){const result=await api("action",{command,arg});if(result.state)updateState(result.state);return result.text;}
function buttonAction(button,work){button.addEventListener("click",async()=>{busy(button,true);try{await work();}catch(e){toast(e.message,true);}finally{busy(button,false);}});}
function bindForm(id,work,errorId){const form=$(id);form.addEventListener("submit",async e=>{e.preventDefault();const button=form.querySelector('button[type="submit"]');busy(button,true);try{await work(formValues(form),form);}catch(err){if(errorId)text(errorId,err.message);toast(err.message,true);}finally{busy(button,false);}});}
function updateState(next){const prev=state;state=next;
  const sel=$("market");if(sel.options.length!==next.markets.length){sel.replaceChildren();next.markets.forEach(m=>{const o=node("option",marketNames[m]||m);o.value=m;sel.append(o);});}sel.value=next.market;
  text("today",dateLabel(next.date));const status=$("system-status");status.textContent=(next.market_data?"Market API configured · availability varies":"General news ready · market research requires an API key")+" · "+next.profile;status.className="system-status "+(next.market_data?"ok":"warn");
  text("home-budget",inr(next.budget));text("home-holdings",next.real.holdings);text("home-basis",inr(next.real.basis)+" recorded cost basis");text("home-income",inr(next.real.income));
  $("budget-form").elements.budget.value=next.budget;if(!prev||prev.budget!==next.budget)$("income-form").elements.monthly.value=next.budget;
  text("settings-profile",next.profile+" · "+(next.paused?"Paused":"Scheduled updates enabled"));
  text("settings-timezone","Schedule uses "+next.timezone+". Telegram must be running for delivery.");text("pause-button",next.paused?"Resume scheduled updates":"Pause scheduled updates");
  $("cloud-refresh").disabled=!next.cloud_readonly;
  text("cloud-status",next.cloud_readonly?"Authenticated cloud connection · refresh a private read-only view.":"Start the local dashboard with --cloud to connect a private Telegram profile.");
  text("market-connection",next.market_data?"Configured":"Not configured");text("sec-connection",next.sec_data?"Configured":"Not configured");
  showChips("watch-list",next.watches,"unwatch");showChips("follow-list",next.follows,"unfollow");
  const list=$("alert-list");list.replaceChildren();if(!next.alerts.length)list.append(node("p","No active threshold alerts.","muted"));
  next.alerts.forEach(a=>{const row=node("div",undefined,"result-row");const info=node("div");info.append(node("strong",a.ref+" · "+a.direction+" "+a.threshold+" "+a.currency),node("small","Alert #"+a.id+" · daily close only"));const rm=node("button","Remove","btn small outline");buttonAction(rm,async()=>{toast(await action("unalert",String(a.id)));});row.append(info,rm);list.append(row);});
}
bindForm("cloud-form",async values=>{
  text("cloud-output","Loading cloud snapshot…");
  const result=await api("cloudsnapshot",{section:values.section});
  text("cloud-output","Retrieved "+result.asof+"\n\n"+result.text);
},"cloud-output");
function showChips(id,items,command){const box=$(id);box.replaceChildren();if(!items.length){box.append(node("p","None yet.","muted"));return;}items.forEach(term=>{const c=node("div",undefined,"chip"),x=node("button","×");x.setAttribute("aria-label","Remove "+term);buttonAction(x,async()=>{toast(await action(command,term));});c.append(node("span",term),x);box.append(c);});}
function showPage(name,writeHash=true){
  if(!pageNames[name])name="overview";page=name;
  document.querySelectorAll(".page").forEach(p=>{const on=p.id==="page-"+name;p.hidden=!on;p.classList.toggle("active-page",on);});
  document.querySelectorAll(".nav").forEach(b=>{const on=b.dataset.page===name;b.classList.toggle("active",on);if(on)b.setAttribute("aria-current","page");else b.removeAttribute("aria-current");});text("breadcrumb",pageNames[name]);if(writeHash&&location.hash!=="#"+name)history.replaceState(null,"","#"+name);
  if(name==="forecast")loadForecasts();if(name==="news")loadNews("all-news","news-feed-status",$("news-form").elements.topic.value);if(name==="portfolio")loadPortfolio();if(name==="income"&&!charts.has("income-chart"))calculateIncome();if(name==="overview"&&!$("home-news").dataset.loaded)loadNews("home-news","home-feed-status");
  requestAnimationFrame(()=>{for(const [id,c] of charts)renderChart(id,c);});window.scrollTo({top:0,behavior:"instant"});
}
document.querySelectorAll("[data-page]").forEach(b=>b.addEventListener("click",()=>showPage(b.dataset.page)));
window.addEventListener("hashchange",()=>{const name=location.hash.slice(1);if(pageNames[name])showPage(name,false);});
$("dismiss-intro").addEventListener("click",()=>{$("intro-panel").hidden=true;try{localStorage.setItem("finyups_intro_dismissed","1");}catch{}});
try{if(localStorage.getItem("finyups_intro_dismissed")==="1")$("intro-panel").hidden=true;}catch{}
$("market").addEventListener("change",async()=>{try{toast(await action("market",$("market").value));$("home-news").dataset.loaded="";if(page==="news")loadNews("all-news","news-feed-status",$("news-form").elements.topic.value);if(page==="overview")loadNews("home-news","home-feed-status");}catch(e){toast(e.message,true);if(state)$("market").value=state.market;}});
function showNews(id,data,status){const list=$(id);list.replaceChildren();list.dataset.loaded="true";const label=$(status);label.textContent=data.source_count-data.failed.length+"/"+data.source_count+" feeds";label.className="pill "+(data.failed.length?"warn":"neutral");if(data.failed.length)list.append(node("p","Unavailable: "+data.failed.join(", "),"muted"));
  if(!data.articles.length){list.append(node("p","No recent matching headlines from available feeds. Try clearing the filter or changing market.","muted"));return;}
  data.articles.slice(0,id==="home-news"?5:8).forEach(a=>{const article=node("article");const meta=node("div",undefined,"meta");meta.append(node("span",marketNames[a.market]||a.market,"region"),node("span",a.source),node("span",a.category||"General market"),node("span",new Date(a.published).toLocaleString("en-IN",{day:"numeric",month:"short",hour:"2-digit",minute:"2-digit"})));const h=node("h4");h.append(safeLink(a.url,a.title));article.append(meta,h);if(a.relevance)article.append(node("p",a.relevance,"news-relevance"));if(a.related){const related=node("div","Possibly related: ","related");related.append(safeLink(a.related.url,a.related.title));article.append(related);}list.append(article);});
}
async function loadNews(id,status,topic=""){const serial=++newsSerial;const list=$(id);list.replaceChildren(node("p","Collecting recent headlines…","muted"));text(status,"Loading");try{const data=await api("news",{topic});if(serial===newsSerial)showNews(id,data,status);}catch(e){if(serial===newsSerial){list.replaceChildren(node("p",e.message,"muted"));text(status,"Unavailable");}}}
buttonAction($("refresh-home"),()=>loadNews("home-news","home-feed-status"));buttonAction($("refresh-news"),()=>loadNews("all-news","news-feed-status",$("news-form").elements.topic.value));
bindForm("news-form",v=>loadNews("all-news","news-feed-status",v.topic||""));
bindForm("search-form",async v=>{const out=$("search-results");out.replaceChildren(node("p","Searching provider catalog…","muted"));try{const r=await api("search",{query:v.query});out.replaceChildren();if(!r.results.length)out.append(node("p","No exact matches. Try a different name or symbol.","muted"));for(const a of r.results){const row=node("div",undefined,"result-row"),info=node("div");info.append(node("strong",a.name),node("small",a.ref+" · "+(a.country||"Unknown country")+" · "+a.kind+" · "+(a.currency||"unknown currency")));const b=node("button","Research","btn small outline");b.addEventListener("click",()=>{$("research-form").elements.ref.value=a.ref;$("research-form").requestSubmit();});row.append(info,b);out.append(row);}}catch(e){out.replaceChildren(node("p",e.message,"muted"));}});
bindForm("research-form",async v=>{text("research-report","Retrieving verified history…");try{const data=await api("research",{ref:v.ref});researchSeries=data.series;researchCurrency=data.asset.currency;researchName=data.asset.name;$("research-news").disabled=false;researchDemo=false;range=12;selectRange();text("research-caption",data.asset.name+" · "+data.asset.ref+" · "+data.asof+(data.stale?" · stale price warning":""));text("research-report",data.report);drawResearch();}catch(e){researchSeries=[];researchName="";$("research-news").disabled=true;drawResearch();text("research-caption","No verified price history");text("research-report",e.message);}}, "research-report");
$("research-news").addEventListener("click",()=>{if(researchName){$("news-form").elements.topic.value=researchName;showPage("news");}});
function sampleSeries(name,offset=0){const result=[];let price=100+offset;let date=new Date("2021-01-01T00:00:00Z");for(let i=0;i<2190;i++){if(date.getUTCDay()!==0&&date.getUTCDay()!==6){price*=1+0.00035+0.0017*Math.sin(i*.14+offset)+0.0011*Math.cos(i*.073+offset);result.push([date.toISOString().slice(0,10),Math.round(price*100)/100]);}date.setUTCDate(date.getUTCDate()+1);}return {name,points:result};}
$("demo-research").addEventListener("click",()=>{researchDemo=true;researchName="";$("research-news").disabled=true;researchCurrency="units";researchSeries=sampleSeries("Synthetic example").points;range=12;selectRange();text("research-caption","Synthetic example · not actual market data");text("research-report","EXAMPLE ONLY — synthetic prices for learning.\nThe chart shows a made-up listing to demonstrate time ranges. Actual reports include provider, listing, price dates, historical returns and risk measures. Configure market data to research a real asset.");drawResearch();});
function selectRange(){document.querySelectorAll("[data-range]").forEach(b=>{b.classList.toggle("selected",Number(b.dataset.range)===range);b.setAttribute("aria-pressed",String(Number(b.dataset.range)===range));});}
document.querySelectorAll("[data-range]").forEach(b=>b.addEventListener("click",()=>{range=Number(b.dataset.range);selectRange();drawResearch();}));
function drawResearch(){let points=researchSeries;if(points.length){const last=new Date(points.at(-1)[0]+"T00:00:00Z");const start=new Date(last);start.setUTCMonth(start.getUTCMonth()-range);points=points.filter(([d])=>new Date(d+"T00:00:00Z")>=start);const info=$("research-chart-info");info.replaceChildren(node("span",researchDemo?"Synthetic example price":"Latest displayed daily close"),node("strong",number(points.at(-1)[1])+" "+researchCurrency));}else{$("research-chart-info").replaceChildren(node("span","Daily closing prices"),node("strong","—"));}
  setChart("research-chart",points.length?[{name:researchDemo?"Synthetic example":researchCurrency,points}]:[],{unit:researchCurrency,tooltip:"research-tooltip",empty:"Choose a listing or example to view price history.",note:researchDemo?"Synthetic data, not an investment.":"Split-adjusted price history. Dividends excluded."});
}
function showCompare(data,demo=false){const s=data.series;text("compare-caption",(demo?"SYNTHETIC EXAMPLE · ":"")+data.start+" → "+data.end+" · "+(data.inr?"INR converted":"Local-currency price returns")+(data.benchmark?" · Benchmark: "+data.benchmark:""));const legend=$("compare-legend");legend.replaceChildren();s.forEach((a,i)=>legend.append(node("span",a.ref+" ("+a.currency+")","key color"+i)));setChart("compare-chart",s.map(a=>({name:a.ref,points:a.points})),{unit:"indexed",tooltip:"compare-tooltip",note:demo?"Synthetic illustrative series only.":"Shared-date price index; excludes distributions, fees and taxes."});
 const body=$("compare-table");body.replaceChildren();for(const a of s){const m=a.metrics,row=node("tr");row.append(node("td",a.ref),node("td",percent(m.return),m.return>=0?"positive":"negative"),node("td",percent(m.volatility)),node("td",percent(m.drawdown)),node("td",String(m.count)),node("td",a.excess_return==null?"—":(a.excess_return*100).toFixed(2)+" pp"));body.append(row);}}
bindForm("compare-form",async v=>{text("compare-caption","Retrieving shared-date price history…");const refs=[v.first,v.second,v.third,v.fourth].filter(x=>x&&x.trim());try{showCompare(await api("compare",{refs,inr:!!v.inr,months:Number(v.months),benchmark:v.benchmark===""?null:Number(v.benchmark)}));}catch(e){text("compare-caption",e.message);empty("compare-legend");empty("compare-table");$("compare-table").append(tableEmpty(e.message,6));setChart("compare-chart",[],{empty:"No validated comparison available.",tooltip:"compare-tooltip"});}} );

function absPercent(value){return value===null||value===undefined?"—":(value*100).toFixed(2)+"%";}
function showForecastJournal(data){
  text("forecast-count",(data.counts.scored||0)+" / "+(data.counts.pending||0));
  text("forecast-unavailable",(data.counts.unavailable||0)+" unavailable outcomes");
  text("forecast-mae",absPercent(data.mae));text("forecast-baseline",absPercent(data.baseline_mae));
  const body=$("forecast-table");body.replaceChildren();
  if(!data.rows.length)body.append(tableEmpty("No forecasts recorded yet. Search for a listing and record a forecast.",7));
  for(const r of data.rows){
    const tr=node("tr"),listing=node("td"),dates=node("td");
    listing.append(node("strong",r.ref),node("small","#"+r.id+" · "+r.model.replaceAll("_"," ")));
    dates.append(node("span",r.origin),node("small","Target "+r.target),node("small","Recorded "+r.created.slice(0,10)+" UTC"));
    const status=node("td",r.status);if(r.actual_date)status.append(node("small","Close "+r.actual_date));if(r.unavailable)status.append(node("small",r.unavailable));
    const recurring=data.tracks.some(t=>t.ref===r.ref&&t.currency===r.currency&&t.horizon===r.horizon);
    const track=node("td"),btn=node("button",recurring?"Stop renewal":"Auto-renew","btn small outline");
    buttonAction(btn,async()=>{showForecastJournal(await api(recurring?"forecaststop":"forecasttrack",{id:r.id}));text("forecast-status",recurring?"Recurring forecast stopped; pending outcomes remain in journal.":"Recurring forecast enabled. Check outcomes to advance it, or keep the linked Telegram worker running.");});
    track.append(btn);tr.append(listing,dates,node("td",percent(r.predicted)),node("td",percent(r.actual)),node("td",absPercent(r.error)),status,track);body.append(tr);
  }
}
async function loadForecasts(){try{showForecastJournal(await api("forecasts",{}));}catch(e){text("forecast-status",e.message);}}
function showForecast(r){
  const d=r.diagnostics,model=r.model.replaceAll("_"," ");
  text("forecast-result",["Recorded #"+r.id+" · "+r.ref+" ("+r.currency+")","Anchor close: "+number(r.origin_price)+" on "+r.origin,
    "Target: first close on/after "+r.target+" (within 7 days)","Estimated price return: "+percent(r.predicted)+" · Model: "+model,
    "Historical validation windows: "+d.validation_windows+" · Disjoint prospective outcomes used: "+d.live_windows,
    "Validation MAE: "+absPercent(d.validation_mae[r.model])+" · zero-change MAE: "+absPercent(d.validation_mae.no_change),
    "Historical residual scale: "+(d.residual_radius===null?"not enough data":"±"+absPercent(d.residual_radius))+" (not a confidence interval)",
    d.selection,"Source: Twelve Data daily split-adjusted closes. Experimental estimate, not advice."].join("\n"));
}
bindForm("forecast-form",async v=>{const data=await api("forecast",{ref:v.ref,horizon:Number(v.horizon)});showForecast(data.forecast);showForecastJournal(data.journal);text("forecast-status","Forecast recorded. Check outcomes when the target date has passed.");},"forecast-result");
buttonAction($("forecast-evaluate"),async()=>{const data=await api("evaluate",{});showForecastJournal(data.journal);const r=data.result;text("forecast-status","Checked "+r.checked+" · scored "+r.scored+" · unavailable "+r.unavailable+" · provider errors "+r.provider_errors+" · renewed "+r.renewed+" · renewal errors "+r.renewal_errors+". Due forecasts are checked in small batches.");});
buttonAction($("forecast-refresh"),loadForecasts);
$("research-forecast").addEventListener("click",()=>{$("forecast-form").elements.ref.value=$("research-form").elements.ref.value;showPage("forecast");});

function demoMetrics(points){let peak=points[0][1],drawdown=0,returns=[];for(let i=1;i<points.length;i++){peak=Math.max(peak,points[i][1]);drawdown=Math.min(drawdown,points[i][1]/peak-1);returns.push(points[i][1]/points[i-1][1]-1);}let mean=returns.reduce((a,b)=>a+b,0)/returns.length;let vol=Math.sqrt(returns.reduce((a,b)=>a+(b-mean)**2,0)/(returns.length-1))*Math.sqrt(252);return {return:points.at(-1)[1]/points[0][1]-1,drawdown,volatility:vol,count:points.length};}
$("demo-compare").addEventListener("click",()=>{let raw=[sampleSeries("Example A",0),sampleSeries("Example B",12)].map(s=>{const points=s.points.slice(-250);return {name:s.name,ref:s.name,currency:"example units",points:points.map(([d,v])=>[d,100*v/points[0][1]]),metrics:demoMetrics(points)};});showCompare({series:raw,start:raw[0].points[0][0],end:raw[0].points.at(-1)[0],inr:false},true);});
async function calculateIncome(){const v=formValues($("income-form"));try{const data=await api("income",{monthly:+v.monthly,yield:+v.yield,years:+v.years,reinvest:!!v.reinvest});text("income-monthly",inr(data.result.monthly_equivalent));text("income-contributed",inr(data.result.contributed));text("income-capital",inr(data.result.balance));text("income-cash",inr(data.result.cash));setChart("income-chart",[{name:"Reinvest",points:data.timeline.map(r=>["Year "+r.year,r.reinvest])},{name:"Cash mode",points:data.timeline.map(r=>["Year "+r.year,r.cash])}],{unit:"INR",note:"Illustrative scenario only."});}catch(e){text("income-monthly","Unavailable");toast(e.message,true);}}
bindForm("income-form",calculateIncome);
document.querySelectorAll(".action-form").forEach(form=>{form.addEventListener("submit",async e=>{e.preventDefault();const command=form.dataset.command;const v=formValues(form);const arg=form.dataset.fields.split(" ").map(k=>v[k]||"").join(" ").trim();const button=form.querySelector('button[type="submit"]');busy(button,true);const output=$(command+"-output");if(output)output.textContent="Working…";try{const result=await action(command,arg);if(output)output.textContent=result;else toast(result);}catch(e){if(output)output.textContent=e.message;toast(e.message,true);}finally{busy(button,false);}});});
buttonAction($("discover-button"),async()=>text("screen-output",await action("discover")));
document.querySelectorAll('select[name="broker"]').forEach(sel=>sel.addEventListener("change",()=>{const f=sel.form;const local=sel.value.startsWith("groww_in");f.elements.fx.value=local?"1":"90";f.elements.markup.value=local?"0":"1.5";f.elements.funding.value=local?"0":"50";}));
function tableEmpty(message,columns){const row=node("tr"),cell=node("td",message,"muted");cell.colSpan=columns;row.append(cell);return row;}
function updateTradeFields(){const action=$("trade-action").value,trade=action==="buy"||action==="sell";$("trade-price-fields").hidden=!trade;$("trade-ref-field").hidden=!(trade||action==="received");$("trade-amount-field").hidden=trade;const f=$("trade-form");for(const n of ["quantity","price","currency","fx","fees"])f.elements[n].required=trade;f.elements.ref.required=trade||action==="received";f.elements.amount.required=!trade;}
function setBook(next){book=next;document.querySelectorAll("[data-book]").forEach(b=>{b.classList.toggle("selected",b.dataset.book===book);b.setAttribute("aria-pressed",String(b.dataset.book===book));});text("portfolio-hint",book==="paper"?"Paper portfolio is simulation only. Add pretend cash, then enter hypothetical buys or sells.":"Real portfolio records investments you've already made. No broker synchronization.");const sel=$("trade-action");for(const o of sel.options){if(o.value==="fund"||o.value==="withdraw")o.disabled=book!=="paper";}if(sel.selectedOptions[0].disabled)sel.value="buy";updateTradeFields();loadPortfolio();}
document.querySelectorAll("[data-book]").forEach(b=>b.addEventListener("click",()=>setBook(b.dataset.book)));
$("trade-action").addEventListener("change",updateTradeFields);
async function loadPortfolio(){if(!state)return;const serial=++portfolioSerial;const selected=book;const b=$("holdings-table");b.replaceChildren(tableEmpty("Checking recorded holdings…",5));try{const d=await api("portfolio",{book:selected});if(serial!==portfolioSerial||book!==selected)return;text("portfolio-basis",inr(d.basis));text("portfolio-value",d.total===null?"Partial data":inr(d.total));text("portfolio-coverage",d.positions.length?d.priced+"/"+d.positions.length+" positions priced":"No open positions");
 text("portfolio-third-label",book==="paper"?"Simulated cash":"Realized trade P/L");text("portfolio-third",book==="paper"?inr(d.cash):inr(d.realised));text("portfolio-third-note",book==="paper"?"Separate from real funds":"FIFO basis, manual records");
 b.replaceChildren();if(!d.positions.length)b.append(tableEmpty(book==="paper"?"No paper positions. Add simulated cash to begin.":"No real holdings yet. Add an existing transaction or keep using general news.",5));for(const p of d.positions){const row=node("tr");row.append(node("td",p.ref),node("td",p.quantity),node("td",inr(p.basis)),node("td",p.value===null?"Unavailable":inr(p.value)),node("td",p.price_date||"—"));if(p.error)row.title=p.error;b.append(row);}
 text("portfolio-warning",d.missing?"Some positions could not be priced. Portfolio-wide performance is withheld. Open the accounting report below for errors.":"Daily close valuation only, not real-time; fees, splits and cash transfers must be recorded manually.");
 text("portfolio-report",d.report);const tx=$("transactions-table");tx.replaceChildren();if(!d.transactions.length)tx.append(tableEmpty("No records in this book.",5));for(const r of d.transactions){const row=node("tr");row.append(node("td","#"+r.id),node("td",r.trade_date),node("td",r.action),node("td",r.ref||inr(r.amount)),node("td",r.action==="buy"||r.action==="sell"?r.quantity+" × "+r.price+" "+r.currency+"; fees "+inr(r.fees):inr(r.amount)));tx.append(row);}
 }catch(e){if(serial===portfolioSerial){b.replaceChildren(tableEmpty(e.message,5));text("portfolio-warning",e.message);text("portfolio-value","Unavailable");}}
}
buttonAction($("refresh-portfolio"),loadPortfolio);
bindForm("trade-form",async v=>{const a=v.action;let args;if(a==="buy"||a==="sell")args=[book,v.ref,v.quantity,v.price,v.currency,v.fx,v.fees,v.date];else if(a==="received")args=[book,v.ref,v.amount,v.date];else args=[book,v.amount,v.date];text("trade-output",await action(a,args.filter(x=>x!==undefined&&x!=="").join(" ")));await loadPortfolio();},"trade-output");
bindForm("undo-form",async v=>{if(!confirm("Undo the latest entry #"+v.id+" in the "+book+" book?"))return;text("undo-output",await action("undo",book+" "+v.id));await loadPortfolio();},"undo-output");
bindForm("journal-form",async v=>text("journal-output",await action("journal",[book,v.ref,v.note].join(" "))),"journal-output");
buttonAction($("load-journal"),async()=>text("journal-output",await action("journals",book)));
bindForm("follow-form",async(v,f)=>{toast(await action("follow",v.term));f.reset();});
bindForm("alert-form",async v=>text("alerts-output",await action("alert",[v.ref,v.currency,v.direction,v.threshold].join(" "))),"alerts-output");
buttonAction($("alert-status"),async()=>text("alerts-output",await action("alerts")));
bindForm("budget-form",async v=>text("settings-output",await action("budget",v.budget)),"settings-output");
bindForm("watch-form",async(v,f)=>{toast(await action("watch",v.term));f.reset();});
buttonAction($("pause-button"),async()=>{text("settings-output",await action(state?.paused?"resume":"pause"));});
document.querySelectorAll("[data-export]").forEach(b=>b.addEventListener("click",()=>{const t=$(b.dataset.export).textContent.trim();if(!t)return;const href=URL.createObjectURL(new Blob([t],{type:"text/plain;charset=utf-8"}));const a=node("a");a.href=href;a.download="FinYups-"+b.dataset.export+".txt";document.body.append(a);a.click();a.remove();setTimeout(()=>URL.revokeObjectURL(href),500);}));
function timeValue(label,index){const t=/^\d{4}-\d{2}-\d{2}$/.test(label)?Date.parse(label+"T00:00:00Z"):NaN;return Number.isFinite(t)?t:index;}
function setChart(id,series,options={}){const config={series,options};charts.set(id,config);renderChart(id,config);}
function renderChart(id,config){const c=$(id);if(!c||c.clientWidth===0||c.clientHeight===0)return;const w=c.clientWidth,h=c.clientHeight,dpr=Math.min(window.devicePixelRatio||1,2);c.width=Math.round(w*dpr);c.height=Math.round(h*dpr);const ctx=c.getContext("2d");ctx.scale(dpr,dpr);ctx.clearRect(0,0,w,h);ctx.font="11px system-ui, sans-serif";ctx.textBaseline="middle";const series=config.series.filter(s=>s.points.length);const opts=config.options;if(!series.length){ctx.fillStyle=cssColor("--muted");ctx.textAlign="center";ctx.fillText(opts.empty||"Data will appear here after running a report.",w/2,h/2,Math.max(50,w-30));if(opts.tooltip)text(opts.tooltip,opts.note||"");return;}
  const values=series.flatMap(s=>s.points.map(p=>p[1])).filter(Number.isFinite);let ymin=Math.min(...values),ymax=Math.max(...values);if(ymin===ymax){ymin-=Math.max(1,Math.abs(ymin)*.02);ymax+=Math.max(1,Math.abs(ymax)*.02);}else{const gap=(ymax-ymin)*.09;ymin-=gap;ymax+=gap;}const xs=series.flatMap(s=>s.points.map((p,i)=>timeValue(p[0],i)));let minX=Math.min(...xs),maxX=Math.max(...xs);if(maxX===minX)maxX=minX+1;
  const left=w<380?49:61,right=12,top=16,bottom=h-29;const X=(v)=>left+(v-minX)/(maxX-minX)*(w-left-right);const Y=(v)=>bottom-(v-ymin)/(ymax-ymin)*(bottom-top);
  ctx.lineWidth=1;ctx.strokeStyle=cssColor("--chart-line");ctx.fillStyle=cssColor("--muted");ctx.textAlign="right";for(let i=0;i<=4;i++){const v=ymin+(ymax-ymin)*i/4, y=Y(v);ctx.beginPath();ctx.moveTo(left,y);ctx.lineTo(w-right,y);ctx.stroke();ctx.fillText(Math.abs(v)>=100000?(v/1000).toFixed(0)+"k":number(v,1),left-6,y);}
  const first=series[0].points;ctx.textAlign="center";for(let i=0;i<Math.min(4,first.length);i++){const index=Math.round((first.length-1)*i/Math.max(1,Math.min(4,first.length)-1));const label=first[index][0];const x=X(timeValue(label,index));const short=/^\d{4}-\d{2}-\d{2}$/.test(label)?new Date(label+"T00:00:00").toLocaleDateString("en-IN",{month:"short",year:"2-digit"}):label;ctx.fillText(short,Math.max(left,Math.min(w-25,x)),h-10);}
  series.forEach((s,i)=>{ctx.strokeStyle=colors()[i%4];ctx.lineWidth=2;ctx.lineJoin="round";ctx.lineCap="round";ctx.beginPath();s.points.forEach((p,j)=>{const x=X(timeValue(p[0],j)),y=Y(p[1]);if(j===0)ctx.moveTo(x,y);else ctx.lineTo(x,y);});ctx.stroke();if(s.points.length===1){ctx.fillStyle=colors()[i%4];ctx.beginPath();ctx.arc(X(timeValue(s.points[0][0],0)),Y(s.points[0][1]),3,0,Math.PI*2);ctx.fill();}});
  if(opts.tooltip){text(opts.tooltip,opts.note||"Move over chart for values.");c.onpointermove=e=>{const rect=c.getBoundingClientRect(),x=e.clientX-rect.left,target=minX+((x-left)/(w-left-right))*(maxX-minX);let lines=[];for(const s of series){let best=s.points[0],distance=Infinity;for(let j=0;j<s.points.length;j++){const p=s.points[j],d=Math.abs(timeValue(p[0],j)-target);if(d<distance){distance=d;best=p;}}lines.push(s.name+" "+best[0]+": "+number(best[1])+" "+(opts.unit||""));}text(opts.tooltip,lines.join(" · "));};c.onpointerleave=()=>text(opts.tooltip,opts.note||"Move over chart for values.");}
}
document.addEventListener("finyups-theme",()=>{for(const [id,c] of charts)renderChart(id,c);});
if(window.ResizeObserver){const observer=new ResizeObserver(entries=>{for(const e of entries){const config=charts.get(e.target.id);if(config)renderChart(e.target.id,config);}});document.querySelectorAll("canvas").forEach(c=>observer.observe(c));}
setChart("research-chart",[],{empty:"Choose a listing or example to view price history.",tooltip:"research-tooltip",note:"Historical price returns exclude dividends."});
setChart("compare-chart",[],{empty:"Run a comparison or explore the example.",tooltip:"compare-tooltip",note:"Dividends, fees and taxes are excluded."});
(async()=>{try{updateState(await api("state"));$("trade-action").querySelectorAll('option[value="fund"],option[value="withdraw"]').forEach(o=>o.disabled=true);updateTradeFields();showPage(location.hash.slice(1)||"overview",false);}catch(e){text("system-status",e.message);$("system-status").className="system-status warn";toast(e.message,true);}})();
