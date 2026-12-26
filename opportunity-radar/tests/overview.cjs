// Exercises the real built app with synthetic inputs and intercepted notebook writes only.
const assert = require('node:assert/strict')

module.exports = async function overview(browser, {mock, origin, date}) {
  for (const width of [1280, 768, 320]) {
    const {state, routeHandler, errors} = mock()
    const page = await browser.newPage({offline:true, serviceWorkers:'block', viewport:{width,height:900}})
    page.setDefaultTimeout(5000)
    page.on('pageerror', err => errors.push(err.message))
    const {url, fingerprint, revision, title, identity} = state.item
    const first = {url, fingerprint, revision, title, identity, observation:1}
    state.books.experiments = {revision:1,value:[{id:'first',name:'单条实验',phase:'待调查',url,
      evidence:[first],domain:'视频与剪辑'}]}
    const sample = {key:'v1', domain:'视频与剪辑',title:'批量出片',score:25,ids:[1,2],
      next_step:'如何核对清单？', caveat:'需要核实', factors:[
        {label:'重复出现',maximum:30,points:25,reason:'测试说明'}]}
    const another = {...sample,title:'字幕翻译',key:'v2',ids:[3,4,5],score:20}
    let fail = false
    const calls = []
    await page.route('**/*',route => {
      const req = new URL(route.request().url())
      if (req.origin !== origin || req.pathname !== '/api/overview') return routeHandler(route)
      const domain = req.searchParams.get('domain')
      const days = Number(req.searchParams.get('days'))
      calls.push([domain,days])
      if (fail) return route.fulfill({status:503,json:{error:'暂时无法整理'}})
      const groups = domain === '未分类' ? [] : [sample,another]
      const evidence = {}
      for (const id of groups.flatMap(g=>g.ids)) {
        evidence[id] = {...first,observation:id, stage:'pending', source:'GitHub', kind:'GitHub 议题',date,
          excerpt:'<img src="https://example.invalid/">',summary:'',...(id===1?{}:{
            title:'证据 '+id, url:id===2?'javascript:alert(1)':url+id, identity:'synthetic-'+id})}
      }
      return route.fulfill({json:{domain, days, total:5, pending:4, daily:[{date,count:5}], sources:{GitHub:5},
        start:date, end:date, groups, evidence}})
    })
    const fit = async () => assert.ok(await page.evaluate(()=>document.body.scrollWidth <= innerWidth), 'overflow '+width)
    const button = name => page.getByRole('button',{name,exact:true})
    const heading = name => page.getByRole('heading',{name,exact:true})
    const scope = page.getByLabel('浏览与手动采集的所属领域')
    await page.goto(origin+'/app/')
    await heading(sample.title).waitFor()
    assert.deepEqual(calls,[['all',30]])
    assert.equal(state.workspaceReads,0)
    assert.equal(await page.locator('.record img').count(),0)
    assert.equal(await page.locator('.record a').count(),1)
    await page.locator('.factors summary').click()
    await page.getByText('测试说明').waitFor()
    await fit()
    await page.getByLabel('主题排序').selectOption('volume')
    await heading(another.title).waitFor()
    await page.getByLabel('搜索主题和证据').fill('无结果')
    await button('清除搜索').click()
    await page.getByLabel('搜索主题和证据').fill('rendered')
    await heading(sample.title).waitFor()
    await button('近 7 天').click()
    await heading(another.title).waitFor()
    assert.deepEqual(calls.at(-1),['all',7])
    await scope.selectOption('未分类')
    await heading('暂未发现重复主题').waitFor()
    assert.equal(await page.locator('.topic-detail').count(),0)
    fail=true
    await scope.selectOption('视频与剪辑')
    await button('重试').waitFor()
    assert.equal(await page.locator('.topic-detail').count(),0)
    fail=false
    await button('重试').click()
    await heading(another.title).waitFor()
    if (width>790) await page.locator('.list button').filter({hasText:sample.title}).click()
    else await page.getByLabel('选择核查主题').selectOption(sample.key)
    await heading(sample.title).waitFor()
    await page.locator('.record-title').first().click()
    await heading(title).waitFor()
    await page.goBack()
    await heading(sample.title).waitFor()
    await fit()
    // The first link alone was already saved. Saving the entire group must still be possible.
    const saved = page.waitForResponse(r => r.url().endsWith('/api/notebooks') && r.request().postDataJSON().action==='save')
    await button('加入实验').click()
    await saved
    assert.equal(await page.getByLabel('验证动作',{exact:true}).inputValue(),sample.next_step)
    const [row] = state.books.experiments.value
    assert.equal(row.domain,sample.domain)
    assert.equal(row.evidence.length,2)
    assert.deepEqual(row.evidence[0],first)
    await page.goBack()
    await button('已加入实验').waitFor()
    assert.deepEqual(state.posts,[])
    assert.deepEqual(errors,[])
    await page.close()
  }
  console.log('商机总览、按领域聚合、证据跳转及实验关联通过')
}
