const {electron,snap,full,out,data,fs,sleep}=require('./helper.cjs')
electron('circle',async(p,app)=>{
const api=(op,...args)=>p.evaluate(([k,args])=>window.circletake[k](...args),[op,args])
let pro=await api('openProject',full('ct/Dawn.ctake'))
await api('exportCsv',full('exports/select.csv'))
const pick=pro.takes.find(t=>t.fileName.startsWith('s07_t01'))
try{
 await p.locator('.shot-card').nth(6).click()
 await sleep(600);await p.keyboard.press('k')
 for(let i=0;i<6;i++)await p.keyboard.press('ArrowRight')
 await p.keyboard.press('i');await sleep(350)
 for(let i=0;i<18;i++)await p.keyboard.press('ArrowRight')
 await p.keyboard.press('o');await sleep(400)
 await snap(p,'ct-trim')
 const after=(await api('getProject')).takes.find(t=>t.id===pick.id)
 console.log('changed',JSON.stringify(Object.fromEntries(Object.entries(after).filter(([k,v])=>JSON.stringify(v)!==JSON.stringify(pick[k])))))
 await api('exportFcpxml',full('exports/trim.fcpxml'))
}finally{await api('setTakeWindow',pick.id,null,null)}
}).catch(e=>{console.error(e);process.exitCode=1})
