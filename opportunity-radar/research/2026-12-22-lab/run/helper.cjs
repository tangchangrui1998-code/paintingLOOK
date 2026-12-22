const fs=require('fs'),path=require('path'),data=require('./files.json'),r=__dirname
const full=s=>path.resolve(r,s)
const sleep=t=>new Promise(f=>setTimeout(f,t))
const out=(k,o)=>fs.writeFileSync(full('../results/'+k+'.json'),JSON.stringify(o,null,2))
const snap=async(p,k,ms=450)=>{await sleep(ms);console.log(k,(await p.locator('body').innerText()).slice(0,470).replaceAll('\n',' ')); await p.screenshot({type:'jpeg',quality:88,path:full('../shots/'+k+'.jpg'),mask:[p.getByText(/\/Users\//).filter({visible:true})],maskColor:'#202532'})}
async function electron(k,fn){
 const root=full(k),wd=fs.mkdtempSync(full('tmp/'+k+'-'))
 for(const f of ['appData','userData','cache','logs','home'])fs.mkdirSync(wd+'/'+f)
 const start=wd+'/start.cjs'
 fs.writeFileSync(start,`const {app}=require('electron'); for(const f of ['appData','userData','cache','logs','home'])app.setPath(f,__dirname+'/'+f);app.setPath('sessionData',__dirname+'/userData'); require(${JSON.stringify(k==='circle'?root+'/out/main/index.js':root+'/main.js')})`)
 const { _electron }=require(root+'/node_modules/playwright')
 let app
 try{
 app=await _electron.launch({executablePath:require(root+'/node_modules/electron'),cwd:root,args:[start,'--user-data-dir='+wd+'/userData','--disable-background-networking','--disable-component-update','--no-first-run'],env:{HOME:wd+'/home',TMPDIR:full('tmp')+'/',PATH:process.env.PATH,LANG:'en_US.UTF-8',CTAKE_E2E:'1',VIDEOSWARM_E2E:'1',XDG_CACHE_HOME:wd+'/cache',XDG_CONFIG_HOME:wd+'/appData'},timeout:18000})
 app.process().stderr.on('data',s=>fs.appendFileSync(k+'-err.log',s))
 const p=await app.firstWindow({timeout:12000})
 await app.evaluate(({BrowserWindow})=>{let w=BrowserWindow.getAllWindows()[0];w.setContentSize(1400,900)})
 p.setDefaultTimeout(4800);await p.waitForLoadState('domcontentloaded');await sleep(800)
 await fn(p,app)
 }finally{if(app)await app.close()}
}
module.exports={electron,snap,full,out,data,fs,sleep}
