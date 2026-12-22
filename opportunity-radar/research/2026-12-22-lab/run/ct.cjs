const {electron,snap,full,out,data,fs,sleep}=require('./helper.cjs')
electron('circle',async(p,app)=>{
const api=(op,...args)=>p.evaluate(([k,args])=>window.circletake[k](...args),[op,args])
const stats=x=>({total:x.takes.length,assigned:x.takes.filter(t=>t.shotId).length,probed:x.takes.filter(t=>t.probe).length,circled:x.takes.filter(t=>t.circled).length,unassigned:x.takes.filter(t=>!t.shotId).map(t=>t.fileName)})
const log={}
await snap(p,'ct-first')
for(let mode of ['raw','lower']){
 await api('createProject',full('ct'),mode==='raw'?'Dawn Original':'Dawn')
 for(let i=1;i<=20;i++)await api('addShot',{name:String(i).padStart(2,'0'),description:'Dawn '+String(i).padStart(2,'0'),characterIds:[]})
 console.log(mode,await api('ingestFiles',[full(mode)]))
 let x
 for(let j=0;j<80;j++){x=await api('getProject');if(x.takes.filter(t=>t.probe).length===25)break;await sleep(150)}
 await sleep(900);log[mode]=stats(x);console.log(mode,log[mode].assigned,log[mode].probed);await snap(p,'ct-'+mode)
}
let x=await api('getProject')
for(let t of x.takes){
 let m=data.find(f=>f.name.toLowerCase()===t.fileName)
 if(m.shot===200)continue
 if(!t.shotId)await api('assignTake',t.id,x.shots[m.shot-1].id)
 if(m.decision!=='unseen')await api('setRating',t.id,m.decision==='approved'?3:1)
 if(m.decision==='approved'&&m.stage==='final')await api('circleTake',t.id,true)
}
x=await api('getProject');log.adjusted=stats(x);console.log(log.adjusted)
await api('exportReshootList',full('exports/reshoots.md'));await api('exportFcpxml',full('exports/select.fcpxml'))
out('circle',log);await snap(p,'ct-bin')
console.log(await p.locator('button').evaluateAll(b=>b.map(x=>[x.title,x.textContent.slice(0,22)]).slice(0,36)))
}).catch(e=>{console.error(e);process.exitCode=1})
