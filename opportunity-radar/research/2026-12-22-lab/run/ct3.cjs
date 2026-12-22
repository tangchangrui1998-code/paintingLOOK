const {electron,snap,full,out,data,fs,sleep}=require('./helper.cjs')
electron('circle',async(p,app)=>{
const api=(op,...args)=>p.evaluate(([k,args])=>window.circletake[k](...args),[op,args])
let pro=await api('openProject',full('ct/Dawn.ctake'))
await snap(p,'ct-reopened',1300)
let perf={posters:await p.locator('.shot-card img').evaluateAll(els=>els.filter(x=>x.naturalWidth>0).length)}
const other=pro.takes.find(t=>t.fileName.startsWith('s07_t02'))
try{
 const test=await api('circleTake',other.id,true)
 perf.selected=test.takes.filter(t=>t.circled).length;perf.shots=new Set(test.takes.filter(t=>t.circled).map(t=>t.shotId)).size
 await p.locator('[title="Print It — exports"]').click()
 await snap(p,'ct-double')
 await api('exportFcpxml',full('exports/double.fcpxml'))
}finally{await api('circleTake',other.id,false)}
console.log(perf);out('circle-duplicate',perf)
}).catch(e=>{console.error(e);process.exitCode=1})
