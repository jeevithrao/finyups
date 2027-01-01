// Local-only synthetic browser fixture for CI; no credentials or network providers.
import {createServer} from 'node:https';
import {DatabaseSync} from 'node:sqlite';
import {readFileSync,readdirSync} from 'node:fs';
import {handler,command} from './worker.mjs';
const db=new DatabaseSync(':memory:');
for(const file of readdirSync(new URL('./migrations/',import.meta.url)).filter(x=>x.endsWith('.sql')).sort())db.exec(readFileSync(new URL('./migrations/'+file,import.meta.url),'utf8'));
const env={TELEGRAM_CHAT_IDS:'123',DB:{prepare(sql){return {bind(...args){return {async all(){return {results:db.prepare(sql).all(...args)};},async first(){return db.prepare(sql).get(...args)||null;},async run(){return {meta:{changes:db.prepare(sql).run(...args).changes}};}};}};}}};
const server=createServer({key:readFileSync(process.env.FIXTURE_KEY),cert:readFileSync(process.env.FIXTURE_CERT)},async(req,res)=>{
  try{
    const origin='https://127.0.0.1:'+server.address().port, chunks=[];
    for await(const chunk of req)chunks.push(chunk);
    const request=new Request(origin+req.url,{method:req.method,headers:req.headers,...(!['GET','HEAD'].includes(req.method)?{body:Buffer.concat(chunks)}:{})});
    const response=await handler(request,env,async()=>{throw Error('no external network in fixture');});
    res.writeHead(response.status,Object.fromEntries(response.headers));res.end(Buffer.from(await response.arrayBuffer()));
  }catch{res.writeHead(500);res.end('fixture error');}
});
server.listen(0,'127.0.0.1',async()=>{
  const origin='https://127.0.0.1:'+server.address().port;
  const paired=await command(env,'123','/dashboard',undefined,origin);
  console.log(JSON.stringify({origin,code:paired.match(/[a-f0-9]{48}/)[0]}));
});
