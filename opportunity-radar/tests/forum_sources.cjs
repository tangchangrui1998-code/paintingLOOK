// Only the local API is emulated. Merely displaying an RSS URL must never request it.
const assert = require('node:assert/strict')

module.exports = async function forumSources(browser,{origin,mock,date}) {
  const video='视频与剪辑', audio='音频与语音', design='图像与设计', docs='文档与数据'
  const forums = [
    ['Shotcut',video], ['Audacity',audio], ['Krita Artists',design], ['n8n','AI 与自动化'],
    ['LibreOffice',docs], ['Docker','开发与运维'], ['Frappe','运营与商业'],
  ].map(([source,domain],i)=>({source,domain,url:'https://discussions-'+i+'.example.invalid/latest.rss'}))
  const domains = ['all',...forums.map(f=>f.domain)]
  const standard = ['GitHub','Hacker News','Product Hunt']
  const available = [...standard,...forums.map(f=>f.source)]
  const now = date+'T01:00:00Z'
  const success = {domain:'all',started:now,ok:true,examined:12,added:2,last_success:now,success_domain:'all'}
  const failure = {domain:audio,started:now,ok:false,examined:0,added:0,last_success:null,success_domain:null,
    failure:'HTTP 429',retry_at:date+'T02:00:00Z'}
  const latest = {
    Shotcut:{...success,truncated:true,skipped:1}, Audacity:failure,
    'Krita Artists':{...success,skipped:2},
    n8n:{...failure,domain:'AI 与自动化',failure:'Cooldown'},
    LibreOffice:{...failure,domain:docs,failure:'ValueError',retry_at:null},
  }
  const scopes = {latest,all:{Shotcut:latest.Shotcut},[video]:{Shotcut:latest.Shotcut},[audio]:{Audacity:failure},[docs]:{}}
  const {state,workspace,errors,routeHandler} = mock()
  state.workspaceReads=1
  state.domainCounts=Object.fromEntries(forums.map(f=>[f.domain,2]))
  workspace.forum_sources=forums.map(f=>f.source)
  const lead = {source:'Shotcut',url:'https://discussions-0.example.invalid/t/40',published:now,
    title:'How to sync a clip?',excerpt:'Can a batch export fix this?',state:'open'}
  workspace.leads.push(lead,{...lead,state:'closed',title:'Closed discussion',url:lead.url+'1'})
  const page=await browser.newPage({offline:true,serviceWorkers:'block'})
  page.on('pageerror',e=>errors.push(e.message))
  page.setDefaultTimeout(5000)
  const saved=[]
  let failSave=true
  await page.clock.install({time:new Date(now)})
  await page.route('**/*',route=>{
    const r=route.request()
    if (r.url()===origin+'/api/settings/collection') {
      if (r.method()==='POST') {
        assert.equal(r.headers()['x-radar'],'collect')
        const value = r.postDataJSON()
        if (failSave) return route.fulfill({status:409,json:{error:'模拟任务占用'}})
        saved.push(value)
        state.collection=value
        state.focus=value.domain
        state.collectDomains=['all',...forums.filter(f=>value.sources.includes(f.source)).map(f=>f.domain)]
      }
      return route.fulfill({json:{...state.collection,forums,available,domains}})
    }
    if (r.url()===origin+'/api/runs') {
      return route.fulfill({json:{items:[],coverage:{available,enabled:state.collection.sources,forums,scopes}}})
    }
    return routeHandler(route)
  })
  const source=name=>page.getByRole('checkbox',{name,exact:true})
  const save=page.getByRole('button',{name:'保存采集设置'})
  const open=page.locator('summary').filter({hasText:'海外社区 RSS'})
  const pane=page.getByRole('region',{name:'采集健康检查'})
  const card=name=>pane.getByRole('article',{name,exact:true})
  const fit = async () => {
    for (const width of [1280,921,768,390,320]) {
      await page.setViewportSize({width,height:850})
      assert.ok(await page.evaluate(()=>document.body.scrollWidth<=innerWidth),'社区来源横向溢出 '+width)
    }
  }
  try {
    await page.goto(origin+'/app/#settings')
    await open.click()
    await page.getByText(/不发送私人监测词/).waitFor()
    for (const f of forums) {
      assert.equal(await source(f.source).isChecked(),false)
      await page.getByText(f.url.slice(8),{exact:true}).waitFor()
    }
    await fit()
    await page.getByLabel('默认关注领域').selectOption(docs)
    for (const name of standard) await source(name).uncheck()
    await page.getByText('请至少选择一个来源。').waitFor()
    assert.ok(await save.isDisabled())
    await source('Shotcut').check()
    await page.getByText(/请为「文档与数据」/).waitFor()
    assert.ok(await save.isDisabled())
    await page.getByLabel('默认关注领域').selectOption(video)
    assert.ok(await save.isEnabled())
    await page.getByLabel('默认关注领域').selectOption('all')
    for (const f of forums.slice(1,6)) await source(f.source).check()
    await save.click()
    await page.getByText('模拟任务占用').waitFor()
    assert.ok(await source('Docker').isChecked())
    assert.equal(saved.length,0)
    failSave=false
    await save.click()
    await page.getByText('采集设置已保存。').waitFor()
    await page.reload()
    await open.click()
    assert.ok(await source('Shotcut').isChecked())
    assert.ok(await source('Docker').isChecked())
    await source('Docker').uncheck()
    await save.click()
    await page.getByText('采集设置已保存。').waitFor()
    assert.deepEqual(saved[1],{domain:'all',days:7,limit:50,sources:forums.slice(0,5).map(f=>f.source)})
    await page.locator('main a[href="#runs"]').click()
    await pane.getByText(/已启用 5 个来源/).waitFor()
    await card('Shotcut').getByText(/RSS 已达单页/).waitFor()
    assert.doesNotMatch(await card('Shotcut').innerText(),/Atom/)
    await card('Audacity').getByText(/HTTP 429/).waitFor()
    await card('Audacity').getByText(/北京时间 .*10:00/).waitFor()
    await card('Krita Artists').getByText(/已跳过 2 条/).waitFor()
    await card('n8n').getByText('暂缓请求').waitFor()
    await card('LibreOffice').getByText(/未能解析来源内容/).waitFor()
    await pane.getByRole('button',{name:/查看未启用/}).click()
    await card('Docker').getByText('未启用').waitFor()
    await fit()
    await pane.getByLabel('查看采集范围').selectOption(video)
    await pane.getByText(/已启用 1 个来源/).waitFor()
    assert.equal(await card('Audacity').count(),0)
    await page.getByLabel('手动采集领域',{exact:true}).selectOption('开发与运维')
    assert.ok(await page.getByRole('button',{name:'未启用来源'}).isDisabled())
    await page.getByText(/当前领域没有启用的来源/).waitFor()
    await card('Shotcut').getByRole('link').click()
    assert.equal(await page.getByLabel('数据来源').inputValue(),'Shotcut')
    assert.equal(await page.getByLabel('浏览与手动采集的所属领域').inputValue(),video)
    await page.locator('.feed').getByText(lead.title).waitFor()
    await fit()
    await page.locator('.subnav a[href="#brief"]').click()
    await page.locator('.discussion').getByText(lead.title).waitFor()
    assert.equal(await page.locator('.discussion').getByText('Closed discussion').count(),0)
    await page.goto(origin+'/app/#raw?source=Audacity')
    await page.getByText('没有匹配的记录。').waitFor()
    assert.equal(await page.getByLabel('数据来源').inputValue(),'Audacity')
    await page.getByRole('button',{name:'清除筛选'}).click()
    await page.locator('.feed').getByText(lead.title).waitFor()
    assert.deepEqual(state.posts,Array(2).fill({pathname:'/api/settings/model',body:{action:'read'}}))
    assert.deepEqual(errors,[])
  } finally {
    await page.close()
  }
  console.log('海外社区默认停用、勾选与保存、领域约束、限流、单页限制及按站回看通过')
}
