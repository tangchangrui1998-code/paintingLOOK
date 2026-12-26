import {test} from 'node:test'
import assert from 'node:assert/strict'
import {statSync} from 'node:fs'
import sizes from '../app/movie-sizes.js'
import worker from '../app/worker.js'
import {byteRange} from '../app/range.js'

const movie='https://preview.example/umbra/umbra.mp4'
const request=(range,headers={})=>new Request(movie,{headers:{Range:range,...headers}})
const key='/umbra/umbra.mp4'
const fetchMovie=(req,response)=>worker.fetch(req,{ASSETS:{fetch:async()=>response}})

test('published video sizes match the exported cuts',()=>{
  assert.equal(Object.keys(sizes).length,3)
  for(const [url,n] of Object.entries(sizes))assert.equal(statSync('public'+url).size,n)
})
test('single byte ranges include end points and limit suffixes to the file',()=>{
  for(const bad of ['bytes=10-2','bytes=20-','bytes=-0','bytes=0-1,4-5','bytes=-','bytes=abc-4','seconds=0-5']){
    assert.equal(byteRange(bad,20),null)
  }
  assert.deepEqual(byteRange('bytes=6-',20),{start:6,end:19})
  assert.deepEqual(byteRange('bytes=5-50',20),{start:5,end:19})
  assert.deepEqual(byteRange('bytes=-30',20),{start:0,end:19})
})
test('edge seek uses build size if the assets binding omits length, across stream chunks',async()=>{
  const data=new ReadableStream({
    start(c){for(const bytes of [[0,1,2],[3,4],[5,6,7]])c.enqueue(Uint8Array.from(bytes));c.close()}
  })
  const r=await fetchMovie(request('bytes=2-5'),new Response(data))
  assert.equal(r.status,206)
  assert.equal(r.headers.get('Content-Range'),'bytes 2-5/'+sizes[key])
  assert.equal(r.headers.get('Content-Length'),'4')
  assert.deepEqual([...new Uint8Array(await r.arrayBuffer())],[2,3,4,5])
})
test('media response preserves native ranges, validators and invalid range behavior',async()=>{
  const source=()=>new Response('abcde',{headers:{ETag:'"one"','Content-Length':'5'}})
  const native=new Response('de',{status:206,headers:{'Content-Range':'bytes 3-4/5'}})
  assert.equal(await fetchMovie(request('bytes=3-'),native),native)
  const out=await fetchMovie(request('bytes=-2'),source())
  assert.equal(await out.text(),'de')
  const invalid=await fetchMovie(request('bytes=6-'),source())
  assert.equal(invalid.status,416)
  assert.equal(invalid.headers.get('Content-Range'),'bytes */5')
  const stale=await fetchMovie(request('bytes=1-3',{'If-Range':'"old"'}),source())
  assert.equal(stale.status,200)
  assert.equal(await stale.text(),'abcde')
  assert.equal((await fetchMovie(new Request('https://preview.example/umbra/nonexistent.mp4'),source())).status,404)
})
