// Trial for docs/local_mode.md (2026-12-31), not code of the app: an encrypted vault on plain S3 storage, with
// nothing but fetch and WebCrypto. One file per chat and device, so no two devices ever write the same file.
//
// garage_trial.sh runs it against a throwaway server. By hand, with an empty test bucket (it writes and deletes files
// there) and Node 22:
//   S3='{"endpoint":"http://localhost:3900","region":"garage","bucket":"vault","id":"…","secret":"…"}' \
//     node docs/research/local_mode/vault_trial.mjs
// In a browser: serve this file, allow the page's address with allowPage(), call trial(conf, console.log).
//
// Left as it was in the trial, and to be done differently in the app: pull() stops at a file it can't read (the app
// must skip and report it), and it lists only the first 1000 files (the answer then has a NextContinuationToken).
const enc=new TextEncoder(), dec=new TextDecoder(), hex=b=>[...new Uint8Array(b)].map(x=>x.toString(16).padStart(2,'0')).join('');
const sha=async d=>hex(await crypto.subtle.digest('SHA-256',d));
const mac=async(k,s)=>new Uint8Array(await crypto.subtle.sign('HMAC',await crypto.subtle.importKey('raw',k,{name:'HMAC',hash:'SHA-256'},false,['sign']),enc.encode(s)));
export class S3{constructor(c){this.c=c}
 async req(method,key='',{query={},body,headers={}}={}){const c=this.c,u=new URL(`${c.endpoint}/${c.bucket}${key?'/'+key:''}`);
  const e=s=>encodeURIComponent(s).replace(/[!'()*]/g,x=>'%'+x.charCodeAt(0).toString(16).toUpperCase());
  const qs=Object.keys(query).sort().map(k=>`${e(k)}=${e(query[k])}`).join('&');u.search=qs;
  const t=new Date().toISOString().replace(/[-:]|\.\d{3}/g,''),d=t.slice(0,8),h=await sha(body??new Uint8Array());
  const all={host:u.host,'x-amz-content-sha256':h,'x-amz-date':t,...headers},names=Object.keys(all).sort();
  const cr=[method,u.pathname,qs,...names.map(n=>`${n}:${all[n]}`),'',names.join(';'),h].join('\n');
  const scope=`${d}/${c.region}/s3/aws4_request`,sts=['AWS4-HMAC-SHA256',t,scope,await sha(enc.encode(cr))].join('\n');
  let k=enc.encode('AWS4'+c.secret);for(const p of[d,c.region,'s3','aws4_request'])k=await mac(k,p);
  const {host,...send}=all;send.authorization=`AWS4-HMAC-SHA256 Credential=${c.id}/${scope}, SignedHeaders=${names.join(';')}, Signature=${hex(await mac(k,sts))}`;
  return fetch(u,{method,headers:send,body})}}
// The bucket's CORS rule: without it, the browser refuses every request of a page
export async function allowPage(s3,page){const methods=['GET','PUT','DELETE'].map(m=>`<AllowedMethod>${m}</AllowedMethod>`).join('');
 const xml=`<CORSConfiguration><CORSRule><AllowedOrigin>${page}</AllowedOrigin>${methods}<AllowedHeader>*</AllowedHeader><ExposeHeader>ETag</ExposeHeader><MaxAgeSeconds>3600</MaxAgeSeconds></CORSRule></CORSConfiguration>`;
 return (await s3.req('PUT','',{query:{cors:''},body:enc.encode(xml)})).status}
// Deletes every file of the test bucket
export async function empty(s3){const x=await(await s3.req('GET','',{query:{'list-type':'2'}})).text();let n=0;
 for(const m of x.matchAll(/<Key>(.*?)</g))if((await s3.req('DELETE',m[1])).ok)n++;return n}
const pipe=async(b,s)=>new Uint8Array(await new Response(new Blob([b]).stream().pipeThrough(s)).arrayBuffer());
export async function keys(secret){const m=await crypto.subtle.importKey('raw',secret,'HKDF',false,['deriveKey']);
 const d=(info,alg,use)=>crypto.subtle.deriveKey({name:'HKDF',hash:'SHA-256',salt:new Uint8Array(),info:enc.encode(info)},m,alg,false,use);
 return{data:await d('data',{name:'AES-GCM',length:256},['encrypt','decrypt']),names:await d('names',{name:'HMAC',hash:'SHA-256',length:256},['sign'])}}
export class Device{constructor(name,s3,k){Object.assign(this,{name,s3,k,chats:{},seen:{},clock:0})}
 async path(chat){return 'v1/chats/'+hex(await crypto.subtle.sign('HMAC',this.k.names,enc.encode(chat))).slice(0,32)}
 write(chat,id,text,deleted=false){this.clock++;(this.chats[chat]??={})[id]={text,at:this.clock,by:this.name,deleted}}
 merge(chat,other){const mine=this.chats[chat]??={};for(const[i,m]of Object.entries(other)){this.clock=Math.max(this.clock,m.at);const o=mine[i];if(!o||m.at>o.at||(m.at===o.at&&m.by>o.by))mine[i]=m}}
 async push(chat){const key=`${await this.path(chat)}/${this.name}`,iv=crypto.getRandomValues(new Uint8Array(12));
  const z=await pipe(enc.encode(JSON.stringify({chat,messages:this.chats[chat]})),new CompressionStream('gzip'));
  const c=new Uint8Array(await crypto.subtle.encrypt({name:'AES-GCM',iv,additionalData:enc.encode(key)},this.k.data,z));
  const b=new Uint8Array(12+c.length);b.set(iv);b.set(c,12);const r=await this.s3.req('PUT',key,{body:b});if(!r.ok)throw Error(`PUT ${r.status} ${await r.text()}`);return b.length}
 async pull(){const r=await this.s3.req('GET','',{query:{'list-type':'2',prefix:'v1/chats/'}});if(!r.ok)throw Error(`LIST ${r.status} ${await r.text()}`);
  const x=await r.text();let got=0;for(const m of x.matchAll(/<Contents>.*?<\/Contents>/gs)){const key=/<Key>(.*?)</.exec(m[0])[1],tag=/<ETag>(.*?)</.exec(m[0])[1];
   if(this.seen[key]===tag||key.endsWith('/'+this.name))continue;const b=new Uint8Array(await(await this.s3.req('GET',key)).arrayBuffer());
   const o=JSON.parse(dec.decode(await pipe(await crypto.subtle.decrypt({name:'AES-GCM',iv:b.slice(0,12),additionalData:enc.encode(key)},this.k.data,b.slice(12)),new DecompressionStream('gzip'))));
   this.merge(o.chat,o.messages);this.seen[key]=tag;got++}return got}}
export async function trial(conf,log){const s3=new S3(conf),secret=crypto.getRandomValues(new Uint8Array(20)),k=await keys(secret);let bad=0;
 const ok=(n,v)=>{if(!v)bad++;log(`${v?'ok  ':'FAIL'} ${n}`)},eq=(a,b)=>JSON.stringify(Object.entries(a).sort())===JSON.stringify(Object.entries(b).sort());
 const phone=new Device('phone',s3,k),desk=new Device('desk',s3,k),run='chat-'+Math.random();
 phone.write(run,1,'hello SECRETWORD');phone.write(run,2,'answer');await phone.push(run);await desk.pull();ok('second device gets the chat',eq(phone.chats[run],desk.chats[run]));
 ok('nothing new, nothing loaded',await desk.pull()===0);
 phone.write(run,3,'from the phone');desk.write(run,4,'from the desk');desk.write(run,2,'answer, edited');phone.write(run,1,'',true);
 await Promise.all([phone.push(run),desk.push(run)]);await Promise.all([phone.pull(),desk.pull()]);
 ok('both wrote at once: same state on both',eq(phone.chats[run],desk.chats[run]));
 const c=phone.chats[run];ok('no message lost, edit and deletion kept',c[3]&&c[4]&&c[2].text==='answer, edited'&&c[1].deleted);
 const fresh=new Device('new',s3,k);await fresh.pull();ok('a new device with the code gets everything',eq(fresh.chats[run],c));
 const key=`${await phone.path(run)}/phone`,raw=dec.decode(await(await s3.req('GET',key)).arrayBuffer());ok('stored bytes show no text',!raw.includes('SECRETWORD')&&!raw.includes('chat'));
 const other=new Device('x',s3,await keys(new Uint8Array(20)));let refused=false;try{await other.pull()}catch{refused=true}ok('another code opens nothing',refused);
 const swapped=await(await s3.req('GET',key)).arrayBuffer();await s3.req('PUT',key.replace('/phone','/moved'),{body:new Uint8Array(swapped)});let moved=false;try{await new Device('y',s3,k).pull()}catch{moved=true}ok('a file moved to another name is refused',moved);
 await s3.req('DELETE',key.replace('/phone','/moved'));
 const r=await s3.req('PUT','v1/cond',{body:enc.encode('a')}),r2=await s3.req('PUT','v1/cond',{body:enc.encode('b'),headers:{'if-none-match':'*'}});log(`info conditional write on an existing object: ${r2.status} (412 = supported)`);
 return bad}
if(typeof process!=='undefined'&&process.env?.S3)process.exitCode=await trial(JSON.parse(process.env.S3),console.log)?1:0;
