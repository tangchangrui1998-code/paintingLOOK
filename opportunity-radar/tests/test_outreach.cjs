// Local generated file + synthetic inputs in an isolated, offline Chromium context.
const {chromium}=require('playwright')
const assert=require('node:assert/strict')
const fs=require('node:fs')
const path=require('node:path')
const {pathToFileURL}=require('node:url')
;(async()=>{
 const file=path.join(path.resolve(__dirname,'..'),'reports/index.html')
 const url=pathToFileURL(file).href+'#outreach'
 const browser=await chromium.launch({args:['--disable-background-networking']})
 try {
  const errors=[]
  for(const width of [1280,390,320,768]){
   const page=await browser.newPage({offline:true,viewport:{width,height:970}})
   page.setDefaultTimeout(3500)
   page.on('pageerror',err=>errors.push(err.message))
   page.on('request',req=>{if(!req.url().startsWith('file:'))errors.push('external request')})
   await page.addInitScript(()=>Object.defineProperty(navigator,'clipboard',{value:{writeText:async s=>{window.testCopy=s}}}))
   await page.goto(url)
   const fit=async()=>assert.ok(await page.evaluate(()=>document.body.scrollWidth<=innerWidth),'overflow '+width)
   await fit()
   assert.equal(await page.locator('.hubnav button').count(),6)
   assert.equal(await page.locator('.tabs button').count(),19)
   assert.equal(await page.locator('.ac-item').count(),await page.evaluate(()=>data.outreach.filter(x=>Date.parse(data.today)-Date.parse(x.date)<7*86400000).length))
   if(process.env.RADAR_SCREENSHOTS && [390,1280].includes(width)){
    await page.evaluate(()=>document.activeElement.blur())
    await page.screenshot({path:path.join(path.resolve(__dirname,'..'),'reports','outreach-'+width+'.png'),fullPage:true})
   }
   const html=fs.readFileSync(file,'utf8')
   const base={date:'2099-02-02',recorded:'2099-02-03',channel:'Reddit',community:'r/example',url:'https://example.invalid/first',topic:'批量生成',priority:'高',note:'虚构批量生成',action:'可交流',angle:'示例',reason:'示例',curated:true,question:'How did it go?',advice:'示例'}
   const metrics={day:'2099-02-02',visits:12,finished:5,signups:2,yes_19:1}
   const d={today:'2099-02-03',generated:'2099-02-03 09:00',clock:'2099-02-03T01:00:00Z',
     leads:[],sources:[],reviews:[],products:[],needs:[],ideas:[],weekly:[],changes:[],cases:[],
     validation:{synced:'2099-02-03T09:00:00+08:00',rows:[{...metrics,channel:'reddit'},{...metrics,channel:'direct',visits:40},{...metrics,channel:'unknown',visits:10},{...metrics,channel:'x',day:'2099-02-03'}]},
     outreach:[base,{...base,topic:'废片与版本',question:'Which take did you use in the trailer?',priority:'中',action:'先调研',url:'https://example.invalid/second',recorded:null},
     {...base,channel:'GitHub',action:'仅研究',date:'2099-01-20',url:'https://example.invalid/old',recorded:null}]}
   const fixture=html.replace(/(id="payload">)[\s\S]*?(<\/script>)/,(_,a,b)=>a+JSON.stringify(d)+b)
   // New execution context for the synthetic file without writing it to disk.
   await page.route('file://**/reports/index.html',r=>r.fulfill({contentType:'text/html',body:fixture}))
   await page.reload()
   assert.equal(await page.locator('.ac-item').count(),2)
   const draft=page.getByLabel('英文草稿',{exact:true})
   const copy=page.locator('.ac-detail > .ac-actions .action')
   assert.equal(await draft.inputValue(),base.question)
   await page.locator('.ac-item').nth(1).click()
   assert.equal(await draft.inputValue(),d.outreach[1].question)
   await copy.click()
   assert.equal(await page.evaluate(()=>window.testCopy),d.outreach[1].question)
   await draft.fill('Edited')
   await page.getByRole('button',{name:'恢复原稿'}).click()
   assert.equal(await draft.inputValue(),d.outreach[1].question)
   assert.equal(await page.evaluate(url=>JSON.parse(localStorage.getItem('radar.reelpreflight.outreach.v1'))[url]?.draft,d.outreach[1].url),undefined)
   await page.locator('.ac-item').first().click()
   if(width<=760){
    await page.locator('.ac-pager button').last().click()
    assert.equal(await page.locator('.ac-detail h2').textContent(),'废片与版本')
    await page.locator('.ac-pager button').first().click()
    assert.equal(await page.locator('.ac-detail h2').textContent(),'批量生成')
   }
   await page.getByLabel('只看今日收录').click()
   assert.equal(await page.locator('.ac-item').count(),1)
   await page.getByLabel('讨论时间').selectOption({label:'近 7 天'})
   assert.deepEqual(await page.locator('.ac-band b').allTextContents(),['12','5','2','1'])
   assert.match(await page.locator('.ac-muted').innerText(),/50 访问/)
   await page.locator('.ac-invite summary').click()
   assert.ok((await page.getByLabel('工具介绍草稿').inputValue()).includes('utm_source=reddit'))
   await page.getByLabel('英文草稿',{exact:true}).fill('Testing locally')
   await page.locator('.ac-detail > .ac-actions .action').click()
   assert.equal(await page.evaluate(()=>window.testCopy),'Testing locally')
   await page.getByLabel('当前跟进状态').selectOption({label:'已回复'})
   await page.getByLabel('跟进备注',{exact:true}).fill('offline note')
   await page.reload()
   await page.locator('.ac-item').first().click()
   assert.equal(await page.getByLabel('跟进备注',{exact:true}).inputValue(),'offline note')
   assert.equal(await page.getByLabel('英文草稿',{exact:true}).inputValue(),'Testing locally')
   await page.getByLabel('讨论时间').selectOption({label:'今日收录'})
   assert.equal(await page.locator('.ac-item').count(),1)
   await page.getByLabel('跟进状态',{exact:true}).selectOption({label:'待办'})
   assert.equal(await page.locator('.ac-item').count(),0)
   await page.locator('.ac-empty button').click()
   assert.equal(await page.locator('.ac-item').count(),3)
   await page.getByLabel('讨论平台').selectOption({label:'GitHub'})
   assert.equal(await page.locator('.ac-invite').count(),0)
   await page.getByLabel('讨论平台').selectOption({index:0})
   await page.getByLabel('搜索讨论或场景').fill('废片')
   assert.equal(await page.locator('.ac-item').count(),1)
   await page.getByLabel('搜索讨论或场景').fill('')
   await page.getByLabel('参与建议').selectOption({label:'先调研'})
   assert.equal(await page.locator('.ac-item').count(),1)
   await fit()
   await page.evaluate(()=>{data.validation.synced='2099-02-02T10:00:00+08:00';show('outreach')})
   assert.match(await page.locator('.ac-results').innerText(),/尚无覆盖/)
   const groups=[['brief','weekly','raw'],['income','products'],['repos','signals','trends'],['ideas','needs','rank'],['validation','outreach','experiments'],['research','studies','lab','toolkit','archive']]
   for(const [i,names] of groups.entries()){
    await page.locator('.hubnav button').nth(i).click()
    assert.deepEqual(await page.locator('.tabs button:visible').evaluateAll(bs=>bs.map(b=>b.id)),names)
    for(const name of names){
     await page.locator('#'+name).click()
     assert.equal(await page.locator('#'+name).getAttribute('aria-selected'),'true')
     await fit()
    }
   }
   await page.close()
   console.log('PASS',width)
  }
  assert.deepEqual(errors,[])
 } finally {await browser.close()}
})().catch(e=>{console.error(e);process.exitCode=1})
