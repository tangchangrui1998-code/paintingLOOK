import assert from 'node:assert/strict'
const origin='http://127.0.0.1:8791'
const token=crypto.randomUUID()
const entry={token,email:'test-'+token+'@example.com',channel:'forum',consent:true,trial:true,intent:'Yes'}
async function probe(path,payload,status=200){
  const response=await fetch(origin+path,payload?{method:'POST',headers:{origin,'content-type':'application/json'},body:JSON.stringify(payload)}:{})
  console.log(path,response.status)
  assert.equal(response.status,status)
  return response
}
const root=await probe('/')
assert.match(await root.text(),/ReelPreflight/)
assert.ok(root.headers.has('content-security-policy'))
await probe('/PLAN.md',null,404)
await probe('/private/preview.sqlite',null,404)
assert.equal((await (await probe('/api/config')).json()).contact,'local@example.com')
await probe('/api/signup',{...entry,consent:false},400)
await probe('/api/signup',entry)
await probe('/api/signup',{...entry,token:crypto.randomUUID()})
await probe('/api/event',{consent:true,session:crypto.randomUUID(),channel:'forum',event:'view'})
await probe('/api/remove',{token})
await probe('/cdn-cgi/local/scheduled')
