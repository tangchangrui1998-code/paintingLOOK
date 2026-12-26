// The comparison can be read offline without any model or remote site.
const assert = require('node:assert/strict')

module.exports = async function comparison(browser,{origin,mock,date}) {
  for (const width of [1280,768,320]) {
    const {state,routeHandler,errors,workspace} = mock()
    const page = await browser.newPage({offline:true,serviceWorkers:'block',viewport:{width,height:810}})
    page.setDefaultTimeout(5500)
    page.on('pageerror',e=>errors.push(e.message))
    await page.addInitScript(()=>{
      window.translated=[]
      Object.defineProperty(globalThis,'Translator',{configurable:true,value:{
        availability:async()=>'available',
        create:async()=>({translate:async text=>{ window.translated.push(text);return '浏览器译文 '+text }}),
      }})
    })
    const video = '视频与剪辑'
    const docs = '文档与数据'
    const first = {...state.item,observation:1,stage:'pending',domain:video,summary:'已有摘要',
      payment:'expense',alternative:'每晚手工核对'}
    const other = {...first,observation:2,id:2,title:'第二项反馈',excerpt:'另一个任务',identity:'lead:other',
      summary:'',fingerprint:'b'.repeat(64),url:'https://example.org/other',payment:''}
    const product = (name,id,links,extra={}) => ({
      name,domain:video,group:'剪辑',url:'https://example.org/pricing/'+id,feature:'归档功能',
      price:'按量计费',recorded:date,alternative:'',complaint:'',review:'',match_total:links.length,
      matches:links.map(id=>({id,reason:'标题提及产品名'})),...extra,
    })
    const products = [
      product('Studio A',1,[1,2],{alternative:'Studio B',review:'https://example.org/feedback',complaint:'现有反馈'}),
      product('Studio B',2,[1],{price:''}),
      product('Studio C',3,[],{url:'javascript:alert(1)',feature:'x'.repeat(300)}),
      product('Studio D',4,[]),
      ...Array.from({length:16},(_,i)=>product('Other '+i,5+i,[])),
    ]
    const changes = [{name:'Studio A',field:'价格',old:'一次付清',new:'按量计费',old_date:'2026-12-11',date,
      old_url:'https://example.org/pricing/old',url:products[0].url}]
    const evidence = {1:first,2:other}
    state.workspaceReads=1
    workspace.products=products
    const calls = []
    let fail=false
    await page.route('**/*', async route=>{
      const request=route.request()
      const url=new URL(request.url())
      if (url.origin!==origin) return routeHandler(route)
      if (url.pathname==='/api/observations/2') return route.fulfill({json:other})
      if (url.pathname!=='/api/comparison') return routeHandler(route)
      assert.equal(request.method(),'GET')
      for(const key of url.searchParams.keys())assert.ok(['observation','domain'].includes(key))
      calls.push(url.searchParams)
      if (fail) return route.fulfill({status:503,json:{error:'模拟归档错误'}})
      return route.fulfill({json:url.searchParams.get('domain')===docs
        ? {today:date,products:[],changes:[],evidence:{}} : {today:date,products,changes,evidence}})
    })
    const field = name=>page.getByLabel(name,{exact:true})
    const button = name=>page.getByRole('button',{name,exact:true})
    const heading = name=>page.getByRole('heading',{name,exact:true})
    const fit = async()=>assert.ok(await page.evaluate(()=>document.body.scrollWidth<=innerWidth &&
      [...document.querySelectorAll('dialog[open]')].every(d=>d.scrollWidth<=d.clientWidth)),'overflow '+width)
    const cards=page.locator('.matrix h2')
    await page.goto(origin+'/app/#products')
    await page.getByRole('link',{name:'对照竞品'}).first().click()
    await button('反证').waitFor()
    assert.deepEqual(await cards.allTextContents(),['Studio A','Studio B'])
    await page.locator('.matrix details summary').click()
    const history=page.locator('.matrix .history')
    assert.equal(await history.locator('a').first().getAttribute('href'),changes[0].old_url)
    await history.getByText(changes[0].old,{exact:true}).waitFor()
    await page.getByText('已有摘要',{exact:true}).waitFor()
    await page.getByText('每晚手工核对',{exact:true}).waitFor()
    assert.equal(await page.locator('.reading .tags .watch').count(),2)
    assert.deepEqual(await page.evaluate(()=>window.translated),[])
    await button('翻译成中文').click()
    await page.locator('.translated').waitFor()
    assert.deepEqual(await page.evaluate(()=>window.translated),[state.item.title,state.item.excerpt])
    await button('反证').click()
    await button('进入审阅').click()
    await heading(state.item.title).waitFor()
    await page.getByRole('link',{name:'查找关联竞品',exact:true}).click()
    await button('待核实').waitFor()
    assert.equal(calls.at(-1).get('observation'),'1')
    assert.equal(await button('反证').getAttribute('aria-pressed'),'true')
    await field('搜索关联证据').fill('第二项反馈')
    await heading('第二项反馈').waitFor()
    await button('支持').click()
    assert.equal(await page.locator('.marker').count(),2)
    await fit()
    await button('选择产品').click()
    await field('搜索对照产品').fill('Studio C')
    await field('Studio C').check()
    await field('搜索对照产品').fill('')
    assert.ok(await field('Studio D').isDisabled())
    await fit()
    assert.ok(await page.locator('dialog[open]').evaluate(d=>d.scrollHeight<=d.clientHeight+1),
      '产品列表应在弹窗内独立滚动，底部确认按钮应始终完整可见')
    await button('确认对照（3 / 3）').click()
    await heading('Studio C').waitFor()
    assert.equal(await page.locator('a[href^="javascript:"]').count(),0)
    await fit()
    await button('保存为实验').click()
    await field('要验证的问题').fill('已有方案是否够用？')
    await fit()
    await button('取消').click()
    assert.deepEqual(state.books,{})
    await button('保存为实验').click()
    await field('要验证的问题').fill('已有方案是否够用？')
    const save=page.waitForResponse(r=>r.url()===origin+'/api/notebooks' && r.request().postDataJSON().action==='save')
    await button('创建并查看实验').click()
    assert.equal((await save).status(),200)
    const row=state.books.experiments.value[0]
    assert.equal(row.domain,video)
    assert.match(row.trial,/【反证】/)
    assert.match(row.trial,/【支持】/)
    assert.ok(row.evidence.find(e=>e.observation===2 && e.fingerprint===other.fingerprint))
    assert.doesNotMatch(JSON.stringify(row),/javascript:|已有摘要|核实每周批次数量/)
    assert.equal(await field('验证动作').inputValue(),row.trial)
    await page.goBack()
    await button('选择产品').waitFor()
    fail=true
    await button('更新对照').click()
    await button('重试').waitFor()
    assert.ok(await button('保存为实验').isDisabled())
    fail=false
    await button('重试').click()
    await page.locator('.comparison[aria-busy="false"]').waitFor()
    await button('选择产品').click()
    await button('清空选择').click()
    await field('Studio D').check()
    await button('确认对照（1 / 3）').click()
    await heading('暂无可关联的需求证据').waitFor()
    await field('浏览与手动采集的所属领域').selectOption(docs)
    await heading('当前范围暂无竞品档案').waitFor()
    assert.equal(await cards.count(),0)
    assert.deepEqual(state.posts,[])
    assert.deepEqual(errors,[])
    await page.close()
  }
  console.log('竞品档案、对照来源、译文、证据版本和手动反证转实验通过')
}
