// Isolated receipts, including the Beijing day boundary and a failed refresh.
const assert = require('node:assert/strict')

module.exports = async function coverage(browser, {mock, origin, date}) {
  const {state, routeHandler, errors} = mock()
  const page = await browser.newPage({offline:true, serviceWorkers:'block'})
  page.setDefaultTimeout(5000)
  page.on('pageerror', error=>errors.push(error.message))
  const video='视频与剪辑', docs='文档与数据'
  const twoDaysAgo = Date.parse(date) - 2*86400000
  const justOld = new Date(twoDaysAgo + 16*3600000 - 1000).toISOString()
  const fresh = new Date(twoDaysAgo + 16*3600000).toISOString()
  const complete = {domain:'all',started:fresh,ok:true,examined:17,added:3,
    last_success:fresh,success_domain:'all',limited:[video]}
  const partial = {domain:docs,started:date+'T00:00:00Z',ok:false,examined:8,added:1,
    last_success:justOld,success_domain:'all',interrupted:docs,completed:2,planned:3,failure:'HTTP 429'}
  const old = {domain:video,started:justOld,ok:true,examined:0,added:0,
    last_success:justOld,success_domain:video}
  const coverage = {
    available:['GitHub','Hacker News','Product Hunt'],
    enabled:['GitHub','Hacker News'],
    scopes:{
      latest:{GitHub:complete,'Hacker News':partial},
      all:{GitHub:complete},
      [video]:{GitHub:complete,'Hacker News':old},
      [docs]:{GitHub:complete,'Hacker News':partial},
    },
  }
  let failing = false
  await page.route('**/*', route=>{
    if (route.request().url() !== origin+'/api/runs') return routeHandler(route)
    assert.equal(route.request().method(),'GET')
    return failing ? route.fulfill({status:503,json:{error:'模拟暂不可用'}})
      : route.fulfill({json:{items:[],coverage}})
  })
  try {
    await page.goto(origin+'/app/#runs')
    const pane = page.getByRole('region',{name:'采集健康检查'})
    const card = name=>pane.getByRole('article',{name,exact:true})
    const github=card('GitHub'), hn=card('Hacker News'), hunt=card('Product Hunt')
    const scope = pane.getByLabel('查看采集范围')
    const refresh = page.getByRole('button',{name:'刷新记录',exact:true})
    await pane.getByText('2 个需关注').waitFor()
    await github.getByText(/视频与剪辑可能截断/).waitFor()
    await hn.getByText('部分保留').waitFor()
    await hn.getByText(/已完成 2\/3 组/).waitFor()
    await hn.getByText(/HTTP 429/).waitFor()
    await hn.getByText(/距最近成功已 2 天/).waitFor()
    await hunt.getByText('未启用').waitFor()
    assert.equal(await hn.locator('a').getAttribute('href'),'#raw')
    const fit = async () => assert.ok(await page.evaluate(()=>document.body.scrollWidth<=innerWidth),
      '采集检查横向溢出 '+page.viewportSize().width)
    for (const width of [1280,921,768,390,320]) {
      await page.setViewportSize({width,height:840})
      await fit()
    }
    await scope.selectOption('all')
    await hn.getByText('暂无记录').waitFor()
    assert.equal(await hn.locator('a').getAttribute('href'),'#settings')
    await scope.selectOption(video)
    await hn.getByText('已过期').waitFor()
    await github.getByText(/数量按全域统计/).waitFor()
    await scope.selectOption(docs)
    await github.getByText('采集成功').waitFor()
    assert.equal(await github.getByText(/可能截断/).count(),0)
    assert.equal(await page.locator('.domain-chooser select').inputValue(),'all')
    await pane.locator('summary').click()
    await fit()
    failing=true
    await refresh.click()
    await pane.getByText(/上次读取的结果/).waitFor()
    await hn.getByText('部分保留').waitFor()
    failing=false
    coverage.enabled=null
    await refresh.click()
    await pane.getByText(/无法判断哪些来源已启用/).waitFor()
    assert.equal(await pane.getByText(/个需关注/).count(),0)
    assert.equal(await scope.inputValue(),docs)
    assert.deepEqual(state.posts,[])
    assert.deepEqual(errors,[])
  } finally {
    await page.close()
  }
  console.log('采集诊断、按领域回执、抽样限制、过期与异常恢复通过')
}
