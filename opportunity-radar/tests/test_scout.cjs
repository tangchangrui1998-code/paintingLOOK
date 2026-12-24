// Offline, ephemeral browser. No real notebook or network access.
const assert=require('node:assert/strict')
const {chromium}=require('playwright')
const {pathToFileURL}=require('node:url')
const path=require('node:path')
;(async()=>{
 const browser=await chromium.launch({args:['--disable-background-networking']})
 try {
  const errors=[]
  for(const width of [1280,390,320]){
   const page=await browser.newPage({offline:true,viewport:{width,height:900}})
   page.setDefaultTimeout(3500)
   page.on('request',req=>{if(!req.url().startsWith('file:'))errors.push(req.url())})
   page.on('pageerror',e=>errors.push(e.message))
   const url=pathToFileURL(path.join(path.resolve(__dirname,'..'),'reports/index.html')).href
   const entry=pathToFileURL(path.join(path.resolve(__dirname,'..'),'dashboard.html')).href
   const hash=width===1280?'':'#income'
   await page.goto(entry+hash,{waitUntil:'commit'})
   await page.waitForURL(url+(hash||'#brief'))
   assert.equal(await page.locator('.hubnav button').count(),6)
   assert.equal(await page.locator('body').innerText().then(t=>t.includes('__OUTREACH_TAB__')),false)
   if(!hash)await page.locator('.hubnav button').nth(1).click()
   assert.equal(await page.evaluate(()=>scrollY),0,'main menu stays visible on direct entry')
   const fit=async()=>assert.ok(await page.evaluate(()=>document.body.scrollWidth<=innerWidth),'overflow '+width+' '+page.url())
   const menu=page.locator('.hubnav button')
   const panel=page.locator('#market')
   await page.getByLabel('搜索产品、渠道或推广动作').fill('bannerbear')
   assert.equal(await panel.locator('details').count(),1)
   await panel.locator('.sc-save').click()
   await page.getByLabel('调整阶段').selectOption({label:'推广中'})
   await page.getByLabel('推广渠道').fill('offline demo')
   await page.getByLabel('实际成交与复盘').fill('0 orders')
   await fit()
   await page.reload()
   assert.equal(await page.getByLabel('推广渠道').inputValue(),'offline demo')
   await menu.nth(1).click()
   await panel.locator('details').filter({hasText:'Bannerbear'}).locator('summary').click()
   await panel.locator('details').filter({hasText:'Bannerbear'}).locator('.sc-save').click()
   assert.equal(await panel.locator('details').count(),1)
   assert.equal(await page.getByLabel('调整阶段').inputValue(),'推广中')
   const [download]=await Promise.all([page.waitForEvent('download'),page.getByText('导出实验 JSON').click()])
   const saved=JSON.parse(require('node:fs').readFileSync(await download.path(),'utf8'))
   assert.equal(saved[0].sales,'0 orders')
   await page.evaluate(()=>{
    const t={day:'2026-12-22',title:'Import <img src=x>',number:2,pr:false}
    const sample={day:t.day,issues:1,prs:1,closed:0,topics:[
     {topic:'速度',askers:0,builders:1,accounts:1,links:[{...t,number:1,pr:true}]},
     {topic:'导入',askers:1,builders:0,accounts:1,links:[t]}]}
    data.discovery.repos.splice(0,Infinity,{name:'demo/example',pool:'example',created:t.day,
     stars:40,forks:3,language:'Rust',intro:'demo',introZh:'将照片转换为矢量图。',day:t.day,sample})
    show('repos')
   })
   const checkDescription=async search=>{
    await search.fill('不匹配')
    assert.equal(await panel.locator('details').count(),0)
    await search.fill('矢量图')
    assert.equal(await panel.locator('summary .sc-purpose').innerText(),'将照片转换为矢量图。')
    await fit()
   }
   await checkDescription(page.getByLabel('搜索仓库、语言或简介'))
   await page.getByLabel('搜索仓库、语言或简介').fill('rust')
   await panel.locator('summary').click()
   assert.equal(await panel.locator('.sc-line').count(),2)
   await fit()
   await page.locator('#trends').click()
   await checkDescription(page.getByLabel('搜索仓库、语言或简介'))
   assert.match(await panel.innerText(),/没有可比较/)
   await page.locator('#signals').click()
   await checkDescription(page.getByLabel('搜索主题、仓库或原帖'))
   assert.equal(await panel.locator('.sc-line').count(),1)
   assert.equal(await panel.locator('img').count(),0)
   assert.equal(await panel.locator('.sc-line a').getAttribute('href'),'https://github.com/demo/example/issues/2')
   await fit()
   await page.getByLabel('讨论范围').selectOption({index:1})
   assert.equal(await panel.locator('details').count(),0)
   await page.getByLabel('讨论范围').selectOption({index:0})
   await panel.locator('.sc-save').click()
   assert.equal(await panel.locator('details').count(),2)
   await page.getByLabel('实验阶段').selectOption({label:'推广中'})
   assert.equal(await panel.locator('details').count(),1)
   await menu.first().click()
   assert.match(await page.locator('.digest').innerText(),/2 项本机实验/)
   const dates=page.locator('#dates')
   if(await dates.locator('option').count()>1){
    await dates.selectOption({index:1})
    assert.match(await page.locator('#issue').innerText(),new RegExp(await dates.inputValue()))
   }
   await fit()
   // A second editor has added a record while the first page still has its old array.
   await menu.nth(4).click()
   await page.locator('#experiments').click()
   const key='radar.v1.experiments'
   await page.evaluate(key=>{
    const list=JSON.parse(localStorage.getItem(key))
    list.push({url:'https://example.org/sample',phase:'待调查',name:'parallel'})
    localStorage.setItem(key,JSON.stringify(list))
   },key)
   await page.getByLabel('推广渠道').first().fill('stale edit')
   await page.getByText('未保存，请先导出再刷新',{exact:true}).waitFor()
   const backupPromise=page.waitForEvent('download')
   await page.getByText('导出旧版笔记',{exact:true}).click()
   const backup=JSON.parse(require('node:fs').readFileSync(await (await backupPromise).path(),'utf8'))
   assert.equal(backup.books.experiments.length,3)
   assert.equal(backup.books.experiments.at(-1).name,'parallel')
   assert.ok(!JSON.stringify(backup).includes('stale edit'))
   await page.close()
   console.log('Discovery PASS',width)
  }
  assert.deepEqual(errors,[])
 } finally {await browser.close()}
})().catch(e=>{console.error(e);process.exitCode=1})
