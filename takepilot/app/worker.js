import {isMovie, serveMovie} from './range.js'
const emailPattern = /^[^\s@<>]+@[^\s@<>]+\.[^\s@<>]+$/
const uuid = value => typeof value==='string' && /^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/.test(value)
const validEmail = value => typeof value==='string' && value.length<=254 && emailPattern.test(value)
const channels=['reddit','discord','youtube','x','github','forum','friend','direct','other','unknown']
const usageEvents=new Set([
  'checker_open','sample_open','sample_kept','batch_checked','project_saved',
  'project_opened','renders_added','report_exported','offline_download'
])
const reply=(status,data={ok:status===200})=>Response.json(data,{status,headers:{'Cache-Control':'no-store','X-Content-Type-Options':'nosniff'}})
export async function prune(db){
  await db.prepare("DELETE FROM requests WHERE consent_at <= unixepoch('now','-90 days')").run()
  await db.prepare("DELETE FROM events WHERE created <= unixepoch('now','-30 days')").run()
}
async function handle(request,env){
  const {origin,pathname}=new URL(request.url)
  if(isMovie(pathname) && env.ASSETS && ['GET','HEAD'].includes(request.method)){
    return serveMovie(request,env.ASSETS)
  }
  const mode=env.LOCAL===true?'local':validEmail(env.CONTACT_EMAIL)?'live':'offline'
  if(pathname==='/api/config' && request.method==='GET')
    return reply(200,{mode,contact:mode==='live'?env.CONTACT_EMAIL:''})
  if(!['/api/event','/api/usage','/api/signup','/api/remove'].includes(pathname)) return reply(404)
  if(request.method!=='POST') return reply(405)
  if(request.headers.get('origin')!==origin) return reply(403)
  if((pathname==='/api/usage'||pathname==='/api/event') &&
     (request.headers.get('DNT')==='1' || request.headers.get('Sec-GPC')==='1')) return reply(403)
  if(request.headers.get('content-type')?.split(';')[0]!=='application/json') return reply(415)
  if(mode==='offline' && pathname!=='/api/remove') return reply(503)
  const ip=request.headers.get('cf-connecting-ip')
  if(env.LIMITER && ip && !(await env.LIMITER.limit({key:ip})).success) return reply(429)
  if(Number(request.headers.get('content-length'))>8192) return reply(413)
  const chunks=new Uint8Array(8192)
  let offset=0
  if(request.body) for await(const part of request.body){
    if(part.length+offset>chunks.length) return reply(413)
    chunks.set(part,offset)
    offset+=part.length
  }
  let data
  try{data=JSON.parse(new TextDecoder().decode(chunks.subarray(0,offset)))}catch{return reply(400)}
  if(!data || typeof data!=='object') return reply(400)
  const {email,token,channel,session,event,size='',problem='',intent='',trial=false}=data
  const db=env.DB
  if(pathname==='/api/remove'){
    if(!uuid(token)) return reply(400)
    await db.prepare('DELETE FROM requests WHERE token=?').bind(token).run()
    return reply(200)
  }
  if(!channels.includes(channel)) return reply(400)
  if(pathname==='/api/usage'){
    const {events}=data
    if(data.consent!==true || !uuid(session) ||
       Object.keys(data).some(key=>!['session','channel','consent','events'].includes(key)) ||
       !Array.isArray(events) || !events.length || events.length>usageEvents.size ||
       !events.every(name=>usageEvents.has(name))) return reply(400)
    // One atomic write. The events primary key also de-duplicates retries.
    const names=[...new Set(events)]
    const values=names.map(()=>'(?,?,?)').join(',')
    await db.prepare('INSERT OR IGNORE INTO events(session,event,channel) VALUES '+values)
      .bind(...names.flatMap(name=>[session,name,channel])).run()
    return reply(200)
  }
  if(pathname==='/api/event'){
    if(data.consent!==true || !uuid(session) || Object.keys(data).some(key=>!['session','channel','event','consent'].includes(key)) ||
       !['view','pricing','demo_start','demo_complete'].includes(event)) return reply(400)
    await db.prepare('INSERT OR IGNORE INTO events(session,event,channel) VALUES (?,?,?)').bind(session,event,channel).run()
    return reply(200)
  }
  if(data.website) return reply(200)
  if(!validEmail(email)||data.consent!==true||!uuid(token)||typeof trial!=='boolean'||
     !['','1–10','11–50','51–200','201+'].includes(size)||!['','Yes','Maybe','No'].includes(intent)||
     typeof problem!=='string'||problem.length>600) return reply(400)
  await db.prepare('INSERT OR IGNORE INTO requests(email,token,channel,size,problem,intent,trial) VALUES (?,?,?,?,?,?,?)')
    .bind(email.toLowerCase(),token,channel,size,problem.trim(),intent,Number(trial)).run()
  return reply(200)
}
export default {
  async fetch(request,env){
    try{return await handle(request,env)} catch {return reply(503)}
  },
  async scheduled(controller,env){await prune(env.DB)}
}
