const {electron,snap,full,out,data,fs,sleep}=require('./helper.cjs')
electron('swarm',async(p,app)=>{
await snap(p,'vs-first')
await app.evaluate(({dialog},path)=>{dialog.showOpenDialog=async()=>({canceled:false,filePaths:[path]})},full('raw'))
await p.getByRole('button',{name:'Open',exact:true}).click()
await p.getByRole('menuitem',{name:/Open folder/}).click()
await p.locator('.video-item').first().waitFor({timeout:15000})
await snap(p,'vs-grid',2200)
const m=p.locator('.fullscreen-modal')
const a={grid:await p.locator('.video-item').count(),playing:await p.locator('video').evaluateAll(v=>v.filter(t=>t.readyState>=2&&!t.paused).length),events:[]}
await p.locator('.video-item').first().dblclick()
await m.waitFor()
const read=async key=>{if(key)await p.keyboard.press(key);await sleep(230)
const state={key,name:await m.locator('.fullscreen-review__title').innerText(),status:await m.locator('.fullscreen-review-panel__state').innerText()}
a.events.push(state);out('swarm',a);console.log(state)}
await read('');for(let k of ['a','z','d','z','a','4'])await read(k)
await snap(p,'vs-focus')
const cb=m.getByRole('checkbox',{name:/Advance after marking/});console.log('initial auto',await cb.isChecked())
await cb.check();await m.getByRole('button',{name:'Next clip'}).focus()
await read('e');await read('d');await read('a')
await p.keyboard.press('Escape');await snap(p,'vs-after',900)
console.log((await p.locator('button:visible').evaluateAll(b=>b.map(x=>(x.title||x.innerText).slice(0,32)))).slice(0,40))
}).catch(e=>{console.error(e);process.exitCode=1})
