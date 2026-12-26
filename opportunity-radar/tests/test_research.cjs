// Isolated browsers, local files and a temporary loopback server only.
const {chromium}=require('playwright')
const {spawn}=require('node:child_process')
const {once}=require('node:events')
const {pathToFileURL}=require('node:url')
const path=require('node:path')
const assert=require('node:assert/strict')

;(async()=>{
 const server=spawn('python3',['-B','-u','-c',[
  'import serve',
  's=serve.ThreadingHTTPServer(("127.0.0.1",0),serve.Dashboard)',
  'print(s.server_port)',
  's.serve_forever()'
 ].join('\n')],{cwd:path.resolve(__dirname,'..')})
 let browser
 try{
  const input=await Promise.race([once(server.stdout,'data'),once(server,'exit').then(()=>{throw Error('server failed')})])
  const base='http://127.0.0.1:'+Number(input[0])+'/'
  browser=await chromium.launch({args:['--disable-background-networking']})
  const errors=[]
  for(const [width,web] of [[1280,false],[320,false],[390,true],[768,true]]){
   const context=await browser.newContext({offline:!web,viewport:{width,height:920}})
   context.setDefaultTimeout(4500)
   context.on('page',p=>p.on('pageerror',e=>errors.push(e.message)))
   await context.route('**/*',r=>{
    const req=r.request(),url=req.url()
    if(req.method()==='GET'&&(url.startsWith('file:')||web&&url.startsWith(base)))return r.continue()
    errors.push('unexpected request');return r.abort()
   })
   const p=await context.newPage()
   const home=web?base:pathToFileURL(path.join(path.resolve(__dirname,'..'),'dashboard.html')).href
   const fit=async()=>assert.ok(await p.evaluate(()=>document.body.scrollWidth<=innerWidth),'overflow '+width)
   await p.goto(home+'#research')
   await p.locator('.rs-card').first().waitFor()
   const review=p.getByRole('link',{name:'审阅中心',exact:true})
   assert.equal(await review.evaluate(a=>a.href),web?base+'app/#review':'http://127.0.0.1:8769/app/#review')
   assert.equal(await p.locator('#review-help').count(),web?0:1)
   if(!web)assert.match(await p.locator('#review-help').innerText(),/打开雷达\.command/)
   assert.equal(await p.locator('.hubnav [aria-pressed=true]').innerText(),'研报库')
   await fit()
   const search=p.getByLabel('搜索研报、产品、关键词')
   await search.fill('circle take')
   assert.match(await p.locator('.rs-card').first().innerText(),/选片工具/)
   await p.getByLabel('资料日期').selectOption({label:'2026-12-23'})
   assert.equal(await p.locator('.rs-card').count(),0)
   await p.getByText('查看全部资料',{exact:true}).click()
   async function open(locator){
    const [child]=await Promise.all([p.waitForEvent('popup'),locator.click()])
    await child.waitForLoadState('load')
    return child
   }
   const lab=await open(p.getByText('界面走查',{exact:true}))
   assert.ok(await lab.locator('#screen').evaluate(i=>i.naturalWidth>0))
   const before=await lab.locator('#screen').getAttribute('src')
   await lab.locator('#next').click()
   await lab.waitForFunction(()=>document.getElementById('screen').naturalWidth>0)
   assert.notEqual(await lab.locator('#screen').getAttribute('src'),before)
   await lab.close()
   const cost=await open(p.getByText('收入计算器',{exact:true}))
   await cost.locator('#reads').selectOption('100')
   assert.equal(await cost.locator('#left').innerText(),'$64')
   await cost.close()
   const subs=await open(p.getByText('字幕与开源',{exact:true}))
   assert.ok(await subs.locator('#repo').isVisible())
   await subs.close()
   await p.locator('#toolkit').click()
   const tools=await open(p.getByText('讨论跟进工作台',{exact:true}))
   await tools.locator('#demo').click()
   assert.equal(await tools.locator('.item').count(),6)
   await tools.close()
   const blind=await open(p.getByText('ReelPreflight 英文盲测',{exact:true}))
   assert.match(await blind.locator('h1').innerText(),/shots/)
   await blind.close()
   await p.locator('#studies').click()
   const firstReport=p.getByText('海外 AI 视频创作者工具调查',{exact:true})
   if(await firstReport.count()){
    await firstReport.click()
    assert.ok(await p.locator('.rs-reader tr').count()>5)
    await p.keyboard.press('Escape')
   }
   await p.locator('#archive').click()
   await fit()
   const weekly=p.locator('.rs-card').filter({has:p.getByText('周报',{exact:true})})
   await weekly.first().locator('h2 button').click()
   assert.ok(await p.locator('.rs-reader').isVisible())
   await p.keyboard.press('Escape')
   const daily=p.locator('.rs-card').filter({has:p.getByText('日报',{exact:true})}).last()
   const day=await daily.locator('time').innerText()
   await daily.locator('h2 button').click()
   assert.equal(await p.locator('#dates').inputValue(),day)
   assert.ok((await p.locator('#issue').innerText()).includes(day))
   await p.getByRole('button',{name:'研报库',exact:true}).click()
   await fit()
   if(process.env.RADAR_LIBRARY_SHOTS)await p.screenshot({path:'/private/tmp/radar-research-'+width+'.png'})
   await context.close()
   console.log('PASS',web?'loopback':'file',width)
  }
  assert.deepEqual(errors,[])
 }finally{
  server.kill()
  if(browser)await browser.close()
 }
})().catch(e=>{console.error(e);process.exitCode=1})
