// In-memory API and simulated Beijing 09:00 rollover. No network or real clock waits.
const assert = require('node:assert/strict')

module.exports = async function dailyRefresh(browser, {origin, mock, date}) {
  const {routeHandler, errors, state, workspace} = mock()
  state.workspaceReads = 1
  workspace.skipped_reviews = ['2020-01-02']
  workspace.sources = [{
    source: 'GitHub', domain:'视频与剪辑', ok:0, started:date+'T00:15:00Z',
    last_success:date+'T00:01:00Z', detail:'TimeoutError', added:0, examined:0,
  }]
  const page = await browser.newPage({viewport:{width:390, height:800}})
  page.setDefaultTimeout(5000)
  page.on('pageerror', err => errors.push(String(err)))
  await page.route('**/*', routeHandler)
  await page.clock.install({time:new Date(date+'T00:59:30Z')})
  await page.goto(origin+'/app/#brief')
  await page.getByText('本期模拟研判').waitFor()
  await page.getByText(/已跳过 2020-01-02/).waitFor()
  await page.getByText(/GitHub 采集失败，上次成功/).waitFor()
  assert.equal(await page.evaluate(() => document.body.scrollWidth <= innerWidth), true)
  // The 09:00 external run completed entirely between polls.
  const reads = state.workspaceReads
  state.runs.unshift({id:12, started:date+'T01:00:00Z', finished:date+'T01:00:10Z',
    status:'ok', action:'index', summary:'模拟定时任务'})
  delete workspace.skipped_reviews
  workspace.reviews[0].decision = '定时研判更新'
  await page.clock.fastForward(61000)
  await page.getByText('定时研判更新').waitFor()
  await page.getByText(/已自动刷新本机资料/).waitFor()
  assert.equal(await page.getByText(/部分日报无法读取/).count(), 0)
  assert.equal(state.workspaceReads, reads+1)
  const poll = page.waitForResponse(r => r.url() === origin+'/api/status')
  await page.clock.fastForward(61000)
  await poll
  await page.getByText(/已自动刷新本机资料/).waitFor({state:'hidden'})
  assert.equal(state.workspaceReads, reads+1)
  assert.deepEqual(errors, [])
  await page.close()
  console.log('日报隔离与定时刷新回归通过')
}
