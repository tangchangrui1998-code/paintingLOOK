// Loopback only. Serve a small allowlist of production artifacts, with MP4 seeking.
import {createServer} from 'node:http'
import {createReadStream, readFileSync, statSync, lstatSync, writeFileSync, realpathSync} from 'node:fs'
import {extname, resolve} from 'node:path'
const root=resolve(import.meta.dirname,'../../../output/umbra')
const get=key=>JSON.parse(readFileSync(resolve(root,key),'utf8'))
const qa=get('reports/final-qa.json')
if (!qa.passed || !get('cases/results.json').passed || !get('reports/rejected-edits.json').passed
    || qa.shots[2].filename!=='S03_moon_B.mp4') throw Error('Complete and validate the B cut first')
const source=readFileSync(resolve(import.meta.dirname,'review.html'),'utf8')
writeFileSync(resolve(root,'index.html'),source.replace('−18.4 LUFS',qa.audio.integrated_lufs+' LUFS')
  .replace('−3.5 dBTP',qa.audio.peak_dbtp+' dBTP'))
const files=new Set(['index.html','UMBRA.mp4','cover.jpg','cases/results.json',
  'initial/S03_moon_A.mp4','initial/S03_moon_B.mp4',
  ...['contact.jpg','initial.png','final.png','exceptions.csv','shot-list.csv','reviewed-outputs.csv',
    'final-qa.json','rejected-edits.json','delivery-report.csv','guard.json'].map(s=>'reports/'+s)])
const types={'.html':'text/html; charset=utf-8','.mp4':'video/mp4','.png':'image/png','.jpg':'image/jpeg',
  '.csv':'text/csv; charset=utf-8','.json':'application/json; charset=utf-8'}
const port=Number(process.env.PORT||8795)
const host='127.0.0.1:'+port
createServer((req,res)=>{
  const key=req.url==='/'?'index.html':req.url.slice(1)
  if(req.headers.host!==host || !files.has(key) || !['GET','HEAD'].includes(req.method))return res.writeHead(404).end()
  const path=resolve(root,key)
  try{
    if(realpathSync(path)!==path||!lstatSync(path).isFile())return res.writeHead(404).end()
    const size=statSync(path).size,range=req.headers.range
    const headers={'Content-Type':types[extname(key)],'Accept-Ranges':'bytes','Cache-Control':'no-store',
      'Cross-Origin-Resource-Policy':'same-origin','X-Content-Type-Options':'nosniff','X-Frame-Options':'DENY'}
    let start=0,end=size-1
    if(range){
      const parts=/^bytes=(\d*)-(\d*)$/.exec(range)
      if(!parts||(!parts[1]&&!parts[2]))return res.writeHead(416,{'Content-Range':'bytes */'+size}).end()
      start=parts[1]?Number(parts[1]):Math.max(size-Number(parts[2]),0)
      if(parts[1]&&parts[2]) end=Math.min(end,Number(parts[2]))
      if(start>end)return res.writeHead(416,{'Content-Range':'bytes */'+size}).end()
      headers['Content-Range']='bytes '+start+'-'+end+'/'+size
    }
    res.writeHead(range?206:200,{...headers,'Content-Length':end-start+1})
    if(req.method==='HEAD')return res.end()
    const stream=createReadStream(path,{start,end})
    res.on('close',()=>stream.destroy())
    stream.on('error',()=>res.destroy()).pipe(res)
  }catch{res.writeHead(404).end()}
}).listen(port,'127.0.0.1',()=>console.log('http://'+host+'/'))

