// Compare the browser's actual downloads with the release directory. No analytics.
const {chromium}=require('playwright')
const fs=require('node:fs')
const assert=require('node:assert/strict')
const {createHash}=require('node:crypto')
const hash=bytes=>createHash('sha256').update(bytes).digest('hex')
const origin=new URL(process.env.BASE_URL||'http://127.0.0.1:8793').origin
const live=origin==='https://reelpreflight.reelpreflight.workers.dev'
assert.ok(live||/^http:\/\/127\.0\.0\.1:\d+$/.test(origin))

async function verify(page,path,bytes,range=null){
  const result=await page.evaluate(async({path,range})=>{
    const r=await fetch(path,{headers:range?{Range:range}:{},signal:AbortSignal.timeout(90000),cache:'no-cache'})
    const buf=await r.arrayBuffer()
    const digest=Array.from(new Uint8Array(await crypto.subtle.digest('SHA-256',buf))).map(b=>b.toString(16).padStart(2,'0')).join('')
    return {path,status:r.status,size:buf.byteLength,sha256:digest,
      attachment:r.headers.get('content-disposition'),bounds:r.headers.get('content-range')}
  },{path,range})
  assert.equal(result.status,range?(bytes?206:416):200,path)
  if(bytes)assert.equal(result.sha256,hash(bytes),path+' '+(range||''))
  if(path.startsWith('/downloads/'))assert.equal(result.attachment,'attachment; filename="ReelPreflight.html"')
  return result
}

;(async()=>{
  const b=await chromium.launch()
  try{
    const page=await b.newPage({serviceWorkers:'block'})
    await page.route('**/*',route=>{
      const req=route.request()
      return req.method()==='GET'&&new URL(req.url()).origin===origin?route.continue():route.abort()
    })
    const cfg=await page.goto(origin+'/api/config')
    assert.equal(cfg.status(),200)
    if(live)assert.equal((await cfg.json()).mode,'live')
    const list=fs.readdirSync('public',{recursive:true}).filter(name=>name!=='_headers'&&fs.statSync('public/'+name).isFile()).sort()
    const checks=[]
    for(let i=0;i<list.length;i+=4){
      checks.push(...await Promise.all(list.slice(i,i+4).map(file=>
        verify(page,'/'+file.replace(/(^|\/)index\.html$/,'$1'),fs.readFileSync('public/'+file)))))
    }
    console.log('PASS',origin,checks.length,'files, SHA-256 verified,',checks.reduce((n,r)=>n+r.size,0),'bytes')
    const movie='/umbra/umbra.mp4',data=fs.readFileSync('public'+movie)
    const size=data.length,ranges=[]
    for(const [range,start,end] of [['bytes=0-39',0,40],['bytes=7671-99876',7671,99877],['bytes=-100',size-100,size],['bytes='+size+'-',size,size]]){
      const valid=start<end
      const res=await verify(page,movie,valid?data.subarray(start,end):null,range)
      assert.equal(res.bounds,'bytes '+(valid?start+'-'+(end-1):'*')+'/'+size)
      ranges.push({range,status:res.status,bounds:res.bounds})
    }
    console.log('PASS',ranges.map(r=>r.status+' '+r.bounds))
    fs.mkdirSync('test-results',{recursive:true})
    fs.writeFileSync('test-results/release-'+(live?'public':new URL(origin).port)+'.json',
      JSON.stringify({origin,when:new Date().toISOString(),checks,ranges},null,2))
  }finally{await b.close()}
})().catch(e=>{console.error(e);process.exitCode=1})
