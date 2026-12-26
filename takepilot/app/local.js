import {createServer} from 'node:http'
import {createReadStream, readFileSync, readdirSync, statSync} from 'node:fs'
import {extname} from 'node:path'
import worker,{prune} from './worker.js'
import {connect} from './sqlite.js'
import {byteRange} from './range.js'

const port=Number(process.env.PORT || 8789)
const origin='http://127.0.0.1:'+port
const types={'.html':'text/html; charset=utf-8','.css':'text/css','.js':'text/javascript; charset=utf-8','.svg':'image/svg+xml','.webp':'image/webp','.woff2':'font/woff2','.txt':'text/plain','.jpg':'image/jpeg','.png':'image/png','.mp4':'video/mp4','.csv':'text/csv; charset=utf-8'}
const files=new Set(readdirSync('public',{recursive:true}).filter(name=>Object.hasOwn(types,extname(name))))
const headerRules=readFileSync('public/_headers','utf8').trim().split(/\r?\n\s*\r?\n/).map(rule=>{
  const [glob,...lines]=rule.split(/\r?\n/)
  if (!glob.endsWith('*')) throw Error('Expected prefix rule in _headers')
  return {prefix:glob.slice(0,-1), values:Object.fromEntries(lines.map(line=>{
    const split=line.indexOf(':')
    return [line.slice(0,split).trim(),line.slice(split+1).trim()]
  }))}
})
function sendAsset(req,res,file){
  const path='public/'+file
  const size=statSync(path).size
  const headers={'Content-Type':types[extname(file)],'Cache-Control':'no-cache','Accept-Ranges':'bytes'}
  for(const rule of headerRules)if(('/'+file).startsWith(rule.prefix)) Object.assign(headers,rule.values)
  const range=req.headers.range
  let start=0,end=size-1
  if(range){
    const bounds=byteRange(range,size)
    if(!bounds)return res.writeHead(416,{...headers,'Content-Range':'bytes */'+size}).end()
    start=bounds.start
    end=bounds.end
    headers['Content-Range']='bytes '+start+'-'+end+'/'+size
  }
  res.writeHead(range?206:200,{...headers,'Content-Length':end-start+1})
  if(req.method==='HEAD'||!size)return res.end()
  const stream=createReadStream(path,{start,end})
  res.on('close',()=>stream.destroy())
  stream.on('error',()=>res.destroy()).pipe(res)
}
const DB=connect(process.env.REEL_EPHEMERAL==='1' ? ':memory:' : undefined)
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
    if(['/check','/umbra'].includes(url.pathname)) return res.writeHead(308,{Location:url.pathname+'/'+url.search}).end()
    const file=url.pathname.slice(1)+(url.pathname.endsWith('/')?'index.html':'')
    if(!files.has(file)||!['GET','HEAD'].includes(req.method)) return res.writeHead(404).end()
    sendAsset(req,res,file)
  }catch{res.writeHead(500).end()}
}).listen(port,'127.0.0.1',()=>console.log(origin))
