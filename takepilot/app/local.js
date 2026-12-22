import {createServer} from 'node:http'
import {readFileSync, readdirSync} from 'node:fs'
import {extname} from 'node:path'
import worker,{prune} from './worker.js'
import {connect} from './sqlite.js'

const port=Number(process.env.PORT || 8789)
const origin='http://127.0.0.1:'+port
const types={'.html':'text/html; charset=utf-8','.css':'text/css','.js':'text/javascript; charset=utf-8','.svg':'image/svg+xml','.webp':'image/webp','.woff2':'font/woff2','.txt':'text/plain'}
const files=new Set(readdirSync('public',{recursive:true}).filter(name=>Object.hasOwn(types,extname(name))))
const headers=Object.fromEntries(readFileSync('public/_headers','utf8').trim().split('\n').slice(1).map(line=>{
  const split=line.indexOf(':')
  return [line.slice(0,split).trim(),line.slice(split+1).trim()]
}))
const DB=connect()
await prune(DB)
setInterval(()=>prune(DB),3600000).unref()
createServer(async (req,res)=>{
  try{
    if(req.headers.host!==new URL(origin).host || !req.url.startsWith('/')) return res.writeHead(403).end()
    const url=new URL(origin+req.url)
    if(url.pathname.startsWith('/api/')){
      const request=new Request(url,{method:req.method,headers:req.headers,...(req.method==='POST'?{body:req,duplex:'half'}:{})})
      const result=await worker.fetch(request,{DB,LOCAL:true})
      res.writeHead(result.status,Object.fromEntries(result.headers))
      res.end(Buffer.from(await result.arrayBuffer()))
      return
    }
    const file=url.pathname==='/'?'index.html':url.pathname.slice(1)
    if(!files.has(file)||!['GET','HEAD'].includes(req.method)) return res.writeHead(404).end()
    res.writeHead(200,{...headers,'Content-Type':types[extname(file)],'Cache-Control':'no-cache'})
    res.end(readFileSync('public/'+file))
  }catch{res.writeHead(500).end()}
}).listen(port,'127.0.0.1',()=>console.log(origin))
