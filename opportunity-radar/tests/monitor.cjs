// Offline browser regression. No user keywords, URLs, or notebooks are used.
const assert = require('node:assert/strict')
const fs = require('node:fs/promises')

module.exports = async function monitor(browser, {mock, origin, date}) {
  for (const width of [1280, 768, 320]) {
    const {state, routeHandler, errors} = mock()
    const page = await browser.newPage({offline:true,serviceWorkers:'block',viewport:{width,height:860}})
    page.setDefaultTimeout(5500)
    page.on('pageerror', err => errors.push(err.message))
    const domain = '视频与剪辑'
    const topic = {key:domain+'/batch', domain, title:'批量出片', ids:[1,2], score:35,
      next_step:'如何核对清单？', caveat:'需要核实', factors:[]}
    state.item.fingerprint = 'a'.repeat(64)
    const second = 'b'.repeat(64)
    const queries = []
    let failing = false
    let hold
    await page.route('**/*', async route => {
      const request = route.request()
      const url = new URL(request.url())
      if (url.origin !== origin || !['/api/monitor','/api/overview'].includes(url.pathname)) return routeHandler(route)
      const first = {...state.item, observation:1, stage:'watch', domain, cost:true, summary:''}
      const evidence = {1:first,2:{...first, observation:2, source:'Hacker News', title:'视频批量处理',
        url:'https://example.org/2', identity:'lead:2', fingerprint:second, cost:false}}
      if (url.pathname === '/api/overview') {
        return route.fulfill({json:{domain:'all',days:30,total:2,pending:1,daily:[{date,count:2}],
          sources:{GitHub:1,'Hacker News':1},start:date,end:date,groups:[topic],evidence}})
      }
      assert.equal(request.method(),'POST')
      assert.equal(request.headers()['x-radar'],'collect')
      assert.equal(url.search,'')
      const {days,rules} = request.postDataJSON()
      for (const rule of rules) assert.deepEqual(Object.keys(rule).sort(),['domain','exclude','id','include','topic'])
      queries.push({days,rules})
      if (failing) return route.fulfill({status:503,json:{error:'暂时无法匹配'}})
      if (hold) await hold
      const results = rules.map(rule => ({id:rule.id, ids:[1,2], previous:1, previous_available:days!==7,
        ...(rule.topic ? {} : {hits:{1:[rule.include[0]]}})}))
      return route.fulfill({json:{start:date,end:date,previous_start:date,previous_end:date,results,evidence}})
    })
    const button = name => page.getByRole('button',{name,exact:true})
    const field = name => page.getByLabel(name,{exact:true})
    const heading = name => page.getByRole('heading',{name,exact:true})
    const fit = async () => assert.ok(await page.evaluate(()=>document.body.scrollWidth <= innerWidth),'overflow '+width)
    const rows = page.locator('.results article')
    const unread = page.locator('.results .dot')
    const persist = async locator => {
      const saved = page.waitForResponse(r=>r.url()===origin+'/api/notebooks' && r.request().postDataJSON().action==='save')
      await locator.click()
      assert.equal((await saved).status(),200)
    }
    const choose = async rule => {
      if (width>800) await page.locator('.catalog .list button').filter({hasText:rule.name}).click()
      else await field('选择监测').selectOption(rule.id)
      await heading(rule.name).waitFor()
    }
    await page.goto(origin+'/app/#monitor')
    await heading('监测示例').waitFor()
    await rows.first().waitFor()
    assert.equal(queries.at(-1).rules.length,4)
    assert.equal(await unread.count(),0)
    await fit()
    await button('使用此示例').click()
    await page.locator('.preview').getByText('匹配 2 条').waitFor()
    await button('取消').click()
    assert.deepEqual(state.books,{})
    await button('新建监测').click()
    await field('监测名称').fill('漏片提醒')
    await field('监测领域').selectOption(domain)
    await field('包含关键词').fill('batch，BATCH\n批量')
    await field('排除关键词').fill('Ｂａｔｃｈ')
    await button('保存监测').click()
    await page.getByText(/不能同时包含和排除/).waitFor()
    await field('排除关键词').fill('教程')
    await page.locator('.preview').getByText('匹配 2 条').waitFor()
    assert.equal(queries.at(-1).days,30)
    const [draft] = queries.at(-1).rules
    assert.deepEqual(draft,{id:draft.id,domain,topic:'',include:['batch','批量'],exclude:['教程']})
    assert.ok(await page.locator('.monitor-editor').evaluate(d=>d.scrollWidth<=d.clientWidth))
    await persist(button('保存监测'))
    const custom = state.books.monitors.value[0]
    assert.deepEqual(custom,{...draft,name:'漏片提醒',seen:[]})
    await heading(custom.name).waitFor()
    await unread.nth(1).waitFor()
    await page.getByText('命中 batch',{exact:true}).waitFor()
    await fit()
    const count = queries.length
    await button('费用线索').click()
    assert.equal(await rows.count(),1)
    await persist(button('标为已读'))
    assert.deepEqual(state.books.monitors.value[0].seen,[state.item.fingerprint])
    await persist(button('标为未读'))
    await button('未读').click()
    await field('监测来源').selectOption('Hacker News')
    await persist(button('将筛选结果标为已读（1）'))
    await heading('当前筛选没有未读证据').waitFor()
    assert.deepEqual(state.books.monitors.value[0].seen,[second])
    await button('清除筛选').click()
    await persist(button('将筛选结果标为已读（1）'))
    assert.equal(queries.length,count)
    await page.reload()
    await rows.first().waitFor()
    assert.equal(await unread.count(),0)
    state.item.fingerprint = 'c'.repeat(64)
    state.item.revision++
    // Background collection detected on focus. A failed request or a retry in
    // progress must not let a reader mark evidence from a stale response.
    state.runs.push({id:12, status:'ok', action:'index', summary:'模拟更新'})
    failing = true
    await page.evaluate(()=>window.dispatchEvent(new Event('focus')))
    await button('重试').waitFor()
    assert.equal(await button('标为未读').first().isDisabled(),true)
    failing = false
    let release
    hold = new Promise(resolve=>{ release = resolve })
    await button('重试').click()
    await page.getByText(/正在更新匹配结果/).waitFor()
    assert.equal(await button('标为未读').first().isDisabled(),true)
    release()
    hold = undefined
    await unread.first().waitFor()
    assert.equal(await unread.count(),1)
    await button('近 7 天').click()
    await page.getByText('暂无领域样本').waitFor()
    assert.equal(queries.at(-1).days,7)
    failing = true
    await button('近 90 天').click()
    await button('重试').waitFor()
    assert.equal(await rows.count(),0)
    failing = false
    await button('重试').click()
    await rows.first().waitFor()
    await button('编辑规则').click()
    await field('排除关键词').fill('教程，文档')
    await persist(button('保存监测'))
    assert.deepEqual(state.books.monitors.value[0].exclude,['教程','文档'])
    await unread.first().waitFor()
    assert.equal(await unread.count(),1)
    await page.goto(origin+'/app/#overview')
    await persist(button('关注主题'))
    await page.getByRole('link',{name:'查看监测'}).click()
    await heading(topic.title).waitFor()
    assert.equal(state.books.monitors.value[0].topic,topic.key)
    await unread.nth(1).waitFor()
    await page.goto(origin+'/app/#monitor')
    await heading(topic.title).waitFor()
    await choose(custom)
    await page.goBack()
    await heading(topic.title).waitFor()
    await page.goForward()
    await heading(custom.name).waitFor()
    assert.equal(await unread.count(),1)
    await field('手动采集领域').selectOption('文档与数据')
    state.workspaceReads = 1
    const workspace = page.waitForRequest(r=>new URL(r.url()).pathname==='/api/workspace')
    await button('关联机会或实验').first().click()
    assert.equal(new URL((await workspace).url()).searchParams.get('domain'),domain)
    await button('取消').click()
    await button('审阅').first().click()
    await heading(state.item.title).waitFor()
    await page.goBack()
    await heading(custom.name).waitFor()
    await persist(button('加入实验').first())
    assert.equal(state.books.experiments.value[0].evidence[0].fingerprint,state.item.fingerprint)
    assert.equal(state.books.experiments.value[0].domain,domain)
    await page.goBack()
    await heading(custom.name).waitFor()
    // Take a backup before removing the custom rule. Later restore only the
    // monitors category and verify that the read history survives a reload.
    let backup
    if (width===320) {
      await page.goto(origin+'/app/#settings')
      const downloaded = page.waitForEvent('download')
      await button('导出全部笔记').click()
      backup = JSON.parse(await fs.readFile(await (await downloaded).path(),'utf8'))
      assert.deepEqual(backup.books.monitors,state.books.monitors.value)
      assert.deepEqual(backup.books.monitors[1].seen,[second,'a'.repeat(64)])
      await page.goBack()
      await heading(custom.name).waitFor()
    }
    page.once('dialog', d=>d.dismiss())
    await button('移除监测').click()
    await heading(custom.name).waitFor()
    page.once('dialog', d=>d.accept())
    await persist(button('移除监测'))
    await heading(topic.title).waitFor()
    assert.equal(state.books.monitors.value.length,1)
    assert.equal(state.books.experiments.value.length,1)
    if (backup) {
      const revision = state.books.experiments.revision
      await page.goto(origin+'/app/#settings')
      await field('笔记备份文件').setInputFiles({
        name:'test.json',mimeType:'application/json',buffer:Buffer.from(JSON.stringify(backup))})
      await page.getByRole('checkbox',{name:/实验记录/}).uncheck()
      page.once('dialog', d=>d.accept())
      await Promise.all([page.waitForEvent('load'),button('恢复选中类别').click()])
      await button('导出全部笔记').waitFor()
      assert.equal(state.books.experiments.revision,revision)
      assert.deepEqual(state.books.monitors.value,backup.books.monitors)
      await page.goto(origin+'/app/#monitor?rule='+custom.id)
      await heading(custom.name).waitFor()
      await unread.first().waitFor()
      assert.equal(await unread.count(),1)
    }
    assert.deepEqual(state.posts.filter(p=>p.pathname!=='/api/settings/model' || p.body.action!=='read'),[])
    assert.deepEqual(errors,[])
    await page.close()
  }
  console.log('监测示例、预览与保存、分期、筛选、已读版本、主题关注、审阅和实验联动通过')
}
