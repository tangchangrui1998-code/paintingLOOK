import {test} from 'node:test'
import assert from 'node:assert/strict'
import {readFileSync} from 'node:fs'
import {connect} from '../app/sqlite.js'
import worker from '../app/worker.js'
const origin='https://preview.example.com'
function setup(t) {
  const DB=connect(':memory:')
  t.after(()=>DB.sqlite.close())
  const env={DB,CONTACT_EMAIL:'help@example.com'}
  const query=(sql)=>DB.sqlite.prepare(sql).all()
  const request=(path,data,headers={})=>worker.fetch(new Request(origin+'/api/'+path,data===undefined?{}:{
    method:'POST',headers:{'content-type':'application/json',origin,...headers},body:JSON.stringify(data)
  }),env)
  const entry={email:'User@example.com',token:crypto.randomUUID(),consent:true,channel:'reddit',trial:true,intent:'Yes'}
  return {env,entry,request,query}
}
test('signup only enabled in explicit preview or configured site',async t=>{
  const {env,entry,request}=setup(t)
  delete env.CONTACT_EMAIL
  assert.equal((await (await request('config')).json()).mode,'offline')
  assert.equal((await request('signup',entry)).status,503)
  env.LOCAL=true
  assert.equal((await (await request('config')).json()).mode,'local')
  assert.equal((await request('signup',entry)).status,200)
})
test('duplicate does not disclose, replace or give removal access to another browser',async t=>{
  const {entry,request,query}=setup(t)
  const second={...entry,email:entry.email.toLowerCase(),token:crypto.randomUUID(),intent:'No'}
  const first=await request('signup',entry)
  const again=await request('signup',second)
  assert.equal(first.status,200)
  assert.equal(again.status,200)
  assert.equal(await first.text(),await again.text())
  await request('remove',{token:second.token})
  assert.deepEqual(query('SELECT * FROM requests').map(x=>[x.email,x.intent]),[['user@example.com','Yes']])
  await request('remove',{token:entry.token})
  assert.equal(query('SELECT * FROM requests').length,0)
})
test('reject invalid, unconsented, forged and oversized submissions',async t=>{
  const {entry,request,query}=setup(t)
  for (const patch of [{email:'bad'},{trial:1},{channel:'spam'},{consent:false},{token:''},{problem:'a'.repeat(601)},{intent:'1'},{size:'hi'}]){
    assert.equal((await request('signup',{...entry,...patch})).status,400)
  }
  assert.equal((await request('signup',entry,{origin:'https://another.example.com'})).status,403)
  assert.equal((await request('signup',entry,{'content-type':'text/plain'})).status,415)
  assert.equal((await request('signup',{...entry,problem:'x'.repeat(8500)})).status,413)
  await request('signup',{...entry,website:'bot'})
  assert.equal(query('SELECT * FROM requests').length,0)
  assert.equal((await request('signup')).status,405)
  assert.equal((await request('stats')).status,404)
})
test('rate limiter blocks excess requests',async t=>{
  const {entry,request,env}=setup(t)
  env.LIMITER={limit:async()=>({success:false})}
  assert.equal((await request('signup',entry,{'cf-connecting-ip':'192.0.2.3'})).status,429)
})
test('funnel counts once per event per session and includes unique requests',async t=>{
  const {request,entry,query}=setup(t)
  const session=crypto.randomUUID()
  for(const event of ['view','view','demo_start','demo_complete','pricing']){
    assert.equal((await request('event',{consent:true,session,channel:'reddit',event})).status,200)
  }
  await request('signup',entry)
  await request('signup',entry)
  const missingView = crypto.randomUUID()
  for(const event of ['demo_start','demo_complete']){
    assert.equal((await request('event',{consent:true,session:missingView,channel:'reddit',event})).status,200)
  }
  const rows=query(readFileSync('report.sql','utf8'))
  assert.deepEqual({...rows[0]},{channel:'reddit',visits:1,started:1,finished:1,pricing:1,signups:1,testers:1,yes_19:1,orphan_sessions:1})
})
test('scheduled cleanup removes only expired records',async t=>{
  const {request,env,entry,query}=setup(t)
  await request('signup',entry)
  await request('event',{consent:true,session:crypto.randomUUID(),channel:'direct',event:'view'})
  env.DB.sqlite.exec("UPDATE requests SET consent_at=unixepoch('now','-91 days'); UPDATE events SET created=unixepoch('now','-31 days')")
  await request('signup',{...entry,email:'new@example.com',token:crypto.randomUUID()})
  await worker.scheduled({},env)
  assert.equal(query('SELECT * FROM requests').length,1)
  assert.equal(query('SELECT * FROM events').length,0)
})

const actions=['checker_open','sample_open','sample_kept','batch_checked','project_saved',
  'project_opened','renders_added','report_exported','offline_download']
const usage=()=>({session:crypto.randomUUID(),channel:'direct',consent:true,events:actions})

test('usage accepts only an explicit opt-in and a bounded list of known event names',async t=>{
  const {request,query}=setup(t)
  const data=usage()
  for(const patch of [
    {consent:undefined},{consent:false},{consent:1},{consent:'true'},
    {session:undefined},{session:'invalid'},{channel:'not-a-channel'},{channel:['reddit']},
    {events:undefined},{events:null},{events:[]},{events:'checker_open'},
    {events:['checker_open',null]},{events:['sample_open',{event:'sample_kept'}]},
    {events:['sample_open','view']},{events:['checker_open','unnamed_file.mp4']},
    {events:[...actions,'checker_open']},{filename:'private.mp4'},{token:crypto.randomUUID()},
    {email:'preview@example.com'},{problem:''}
  ]) assert.equal((await request('usage',{...data,...patch})).status,400)
  const original={session:data.session,channel:data.channel,event:'view',consent:true}
  assert.equal((await request('event',{...original,consent:undefined})).status,400)
  assert.equal((await request('event',original,{DNT:'1'})).status,403)
  assert.equal((await request('event',{...original,filename:'clip.mp4'})).status,400)
  assert.equal((await request('event',{...original,event:'checker_open'})).status,400)
  assert.equal(query('SELECT * FROM events').length,0)
  assert.equal(query('SELECT * FROM requests').length,0)
})

test('usage respects browser privacy signals, request guards and deployment mode',async t=>{
  const {request,env,query}=setup(t)
  const data=usage()
  assert.equal((await request('usage')).status,405)
  for(const headers of [{DNT:'1'},{'Sec-GPC':'1'},{origin:'https://other.example.com'}]){
    assert.equal((await request('usage',data,headers)).status,403)
  }
  assert.equal((await request('usage',data,{'content-type':'text/plain'})).status,415)
  assert.equal((await request('usage',{...data,events:['x'.repeat(8200)]})).status,413)
  env.LIMITER={limit:async()=>({success:false})}
  assert.equal((await request('usage',data,{'cf-connecting-ip':'192.0.2.3'})).status,429)
  delete env.CONTACT_EMAIL
  assert.equal((await request('usage',data)).status,503)
  assert.equal(query('SELECT * FROM events').length,0)
  env.LOCAL=true
  assert.equal((await request('usage',data,{DNT:'0'})).status,200)
  assert.equal(query('SELECT * FROM events').length,actions.length)
})

test('usage de-duplicates within and across submissions and stays separate from the homepage funnel',async t=>{
  const {env,request,query}=setup(t)
  const first=usage(),second=usage()
  const summary=()=>query(readFileSync('usage.sql','utf8')).map(row=>({...row}))
  const funnel=()=>query(readFileSync('report.sql','utf8')).map(row=>({...row}))
  assert.equal((await request('usage',first)).status,200)
  assert.equal((await request('usage',first)).status,200)
  assert.equal((await request('usage',{...second,events:['checker_open','checker_open']})).status,200)
  assert.deepEqual(funnel(),[])
  const day=query("SELECT date('now','+8 hours') AS day")[0].day
  const today={day,sessions:2,...Object.fromEntries(actions.map(action=>[action,1])),checker_open:2}
  assert.deepEqual(summary(),[today])
  await request('event',{consent:true,session:first.session,channel:'reddit',event:'view'})
  assert.deepEqual(funnel(),[{channel:'reddit',visits:1,started:0,finished:0,pricing:0,signups:0,testers:0,yes_19:0,orphan_sessions:0}])
  assert.deepEqual(summary(),[today])
  env.DB.sqlite.exec("UPDATE events SET created=unixepoch('now','-1 day') WHERE event='offline_download'")
  const yesterday=query("SELECT date('now','+8 hours','-1 day') AS day")[0].day
  assert.deepEqual(summary(),[{...today,offline_download:0},
    {day:yesterday,sessions:1,...Object.fromEntries(actions.map(action=>[action,0])),offline_download:1}])
  env.DB.sqlite.exec("UPDATE events SET created=unixepoch('now','-31 days') WHERE event='offline_download'")
  assert.deepEqual(summary(),[{...today,offline_download:0}])
  await worker.scheduled({},env)
  assert.equal(query("SELECT * FROM events WHERE event='offline_download'").length,0)
})
