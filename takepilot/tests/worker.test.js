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
    assert.equal((await request('event',{session,channel:'reddit',event})).status,200)
  }
  await request('signup',entry)
  await request('signup',entry)
  const missingView = crypto.randomUUID()
  for(const event of ['demo_start','demo_complete']){
    assert.equal((await request('event',{session:missingView,channel:'reddit',event})).status,200)
  }
  const rows=query(readFileSync('report.sql','utf8'))
  assert.deepEqual({...rows[0]},{channel:'reddit',visits:1,started:1,finished:1,pricing:1,signups:1,testers:1,yes_19:1,orphan_sessions:1})
})
test('scheduled cleanup removes only expired records',async t=>{
  const {request,env,entry,query}=setup(t)
  await request('signup',entry)
  await request('event',{session:crypto.randomUUID(),channel:'direct',event:'view'})
  env.DB.sqlite.exec("UPDATE requests SET consent_at=unixepoch('now','-91 days'); UPDATE events SET created=unixepoch('now','-31 days')")
  await request('signup',{...entry,email:'new@example.com',token:crypto.randomUUID()})
  await worker.scheduled({},env)
  assert.equal(query('SELECT * FROM requests').length,1)
  assert.equal(query('SELECT * FROM events').length,0)
})
