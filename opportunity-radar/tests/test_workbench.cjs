// Build frontend first. Playwright serves a virtual site from dist; every request is intercepted offline.
const assert = require('node:assert/strict')
const fs = require('node:fs')
const path = require('node:path')
const {chromium} = require('playwright')
const origin = 'http://radar.invalid'
const dist = path.resolve(__dirname, '../frontend/dist')
const now = '2026-12-13T01:00:00Z'
const date = now.slice(0, 10)
const previous = '2026-12-12'
const menuIds = ['overview','monitor','review','brief','runs','settings','income','repos','ideas','research','validation','outreach','followup']
const safety = "default-src 'none'; script-src 'self'; style-src 'self'; connect-src 'self'; img-src 'self'"

function mock() {
  const analysis = {
    summary: '批量视频任务经常遗漏部分镜头。', scenario: '夜间渲染', problem: '发现遗漏太晚',
    alternative: '手工比对', payment: '未提及', tags: ['视频', '批处理'],
  }
  const item = {
    id: 1, revision: 1, title: 'How do you check a batch of rendered clips?', date,
    identity:'lead:https://example.org/issues/1',fingerprint:'sample-content',review_version:0,domain_version:0,
    source: 'GitHub', kind: 'GitHub 议题', url: 'https://example.org/issues/1',
    excerpt: 'I use a spreadsheet to compare the files. <img src="https://example.org/no">',
    analysis, ai_status: 'ready',
    reviews: {codex: {stage: 'watch', revision: 1, note: '核实每周批次数量', updated_at: now}},
  }
  const items = [
    item,
    {...item, id: 2, title: '人工整理的资料', source: 'Hacker News', kind: '需求证据',
      analysis: null, ai_status: 'excluded', url: 'javascript:alert(1)', reviews: {}},
    ...Array.from({length: 29}, (_, index) => ({
      ...item, id: index + 3, title: 'Task ' + (index + 3), ai_status: index ? 'pending' : 'failed',
      analysis: null, reviews: {},
    })),
  ]
  const snapshot = {synced: now, rows: []}
  const workspace = {
    today: date, generated: now, clock: now, validation: snapshot, cases: [], outreach: [],
    leads: [{url: item.url, title: item.title, source: item.source, excerpt: item.excerpt, published: now}],
    reviews: [
      {date, decision: '本期模拟研判', coverage: '测试', items: []},
      {date: previous, decision: '上期模拟研判', coverage: '测试', items: []},
    ],
    needs: [{date, topic: '批量 & 核对', pay: '未核实付费', source: item.source, note: '模拟需求', url: item.url}],
    discovery: {repos: [], income: []}, products: [], changes: [], ideas: [], sources: [], research: [], weekly: [],
  }
  const state = { provider: 'official', configured: false, running: false, failSave: false, posts: [], runs: [], item,
    workspaceReads: 0 }
  const notebooks = state.books = {}
  let previousBooks = {}
  const available = ['GitHub', 'Hacker News', 'Product Hunt']
  const domains = ['all','视频与剪辑','文档与数据']
  state.collection = {domain:'all', days: 7, limit: 50, sources: [...available]}
  const official = {official_url: 'https://official.invalid', official_model: 'mock-only'}
  const modelStatus = () => ({
    provider: state.provider, configured: state.configured, draft: !!state.draft,
    requires_https: !!state.requiresHttps, model: state.model || (state.draft ? 'sample-draft-only' : official.official_model),
  })
  const errors = []
  async function routeHandler(route) {
    const request = route.request()
    const {origin: base, pathname, searchParams} = new URL(request.url())
    const json = (json, status = 200) => route.fulfill({json, status})
    if (base !== origin) {
      errors.push('Unexpected request outside mock')
      return route.abort()
    }
    if (pathname === '/app/' || /^\/app\/assets\/[\w-]+\.(css|js)$/.test(pathname)) {
      return route.fulfill({path: path.join(dist, pathname.slice(5) || 'index.html'),
        headers: {'content-security-policy': safety}})
    }
    if (request.method() === 'POST') {
      const body = request.postDataJSON()
      if (request.headers()['x-radar'] !== 'collect' || request.headers()['content-type'] !== 'application/json') {
        errors.push('Missing required request headers')
        return json({error: 'missing header'}, 403)
      }
      if (pathname === '/api/notebooks') {
        const {action,changes}=body
        if (action==='read' || action==='previous') return json({entries:action==='read'?notebooks:previousBooks})
        assert.ok(['restore','save'].includes(action))
        if (state.failBooks) return json({error:'模拟写入失败'},503)
        const rows=Object.entries(changes)
        if (rows.some(([k,x])=>(notebooks[k]?.revision??0)!==x.revision)) return json({error:'版本已变化'},409)
        if (action==='restore') previousBooks=Object.fromEntries(rows.map(([k])=>[k,notebooks[k]||{revision:0,value:[]}]))
        const revisions={}
        for (const [key,{revision,value}] of rows) {
          notebooks[key]={revision:revision+1,value}
          revisions[key]=revision+1
        }
        return json({revisions})
      }
      state.posts.push({pathname, body})
      if (pathname === '/api/settings/collection') {
        state.collection = body
        state.focus = body.domain
        return json({...state.collection, available, domains})
      }
      if (pathname === '/api/settings/model') {
        const {action, provider, model, base_url} = body
        if (action === 'test') {
          if (state.failTest) return json({error: '模拟连接失败'}, 400)
          state.tested = {provider, model, baseUrl: base_url}
          return json({ticket: 'sample-once'})
        }
        if (action === 'enable') {
          if (!state.tested || body.ticket !== 'sample-once') return json({error: '请重新测试'}, 409)
          Object.assign(state, state.tested, {configured: true, draft: false, requiresHttps: false})
          state.tested = null
        } else if (action === 'draft') {
          Object.assign(state, {provider, model, baseUrl: base_url, configured: false,
            draft: true, requiresHttps: base_url.startsWith('http:')})
        } else if (action === 'disable') {
          Object.assign(state, {configured: false, draft: true})
        } else if (action !== 'read') {
          return json({error: '操作无效'}, 400)
        }
        return json({...modelStatus(), ...official, base_url: state.baseUrl || official.official_url})
      }
      if (pathname === '/api/observations/1/review') {
        if (state.failSave) return json({error: '模拟写入失败'}, 503)
        if (body.revision !== item.revision) return json({error: '原文已更新，请核对新版后再保存'}, 409)
        if (body.review_version !== item.review_version) return json({error:'其他窗口已修改审阅'},409)
        item.review_version++
        item.reviews.user = {...body, updated_at: now}
        return json(item)
      }
      if (pathname === '/api/run') {
        state.running = true
        state.runs.unshift({id: state.runs.length + 1, started: now, finished: null, action: body.action,
          status: 'running', summary: '模拟任务执行中'})
        return json({id: state.runs[0].id}, 202)
      }
    }
    if (pathname === '/api/settings/collection') return json({...state.collection, available, domains})
    if (pathname === '/api/replies/summary') return json({unread_keys:[], invalid:0})
    if (pathname === '/api/repo-cases') return json({items:[]})
    if (pathname === '/api/outreach') return json(state.handoff || {tracked:[], picks:[], invalid:0})
    if (pathname === '/api/workspace') {
      if (++state.workspaceReads === 1) return json({error:'模拟资料暂不可用'}, 503)
      return json(workspace)
    }
    if (pathname === '/validation') return json({snapshot})
    if (pathname === '/api/runs') return json({items: state.runs})
    if (pathname === '/api/status') {
      const reviewed = item.reviews.user?.stage === 'research' ? 1 : 0
      return json({
        today: date, running: state.running, focus_domain: state.focus || 'all', collect_domains: state.collectDomains,
        domain_counts: state.domainCounts || {'视频与剪辑':30, '文档与数据':1, '未分类':0},
        ai: modelStatus(),
        counts: {total: 31, pending: 31 - reviewed, watch: 0, research: reviewed, ignored: 0, ready: 1, failed: 1},
        sources: [{source: 'GitHub', ok: true, added: 31, started: now}], last_run: state.runs[0] || null,
      })
    }
    if (pathname === '/api/observations/1') return json(item)
    if (pathname === '/api/observations') {
      const {q, stage, ai, source, size, page} = Object.fromEntries(searchParams)
      const filtered = items.filter(row => row.title.includes(q) &&
        (stage === 'all' || stage === (row.reviews.user?.stage || 'pending')) &&
        (ai === 'all' || ai === row.ai_status) && (source === 'all' || source === row.source))
      return json({total: filtered.length, items: filtered.slice((page-1)*size, page*size), sources: ['GitHub', 'Hacker News']})
    }
    errors.push('Unexpected path ' + pathname)
    return route.abort()
  }
  return {routeHandler, errors, state, workspace}
}

async function checkOutreach(browser, width) {
  const {routeHandler, errors, state, workspace} = mock()
  const post = 'https://www.reddit.com/r/Example/comments/abc/'
  const comment = post + 'comment/first/'
  const other = post + 'comment/second/'
  const base = {date, recorded:date, channel:'Reddit', community:'r/Example', topic:'废片与版本',
    note:'部分可用', action:'先调研', priority:'高', angle:'提问', reason:'模拟讨论', advice:'核对原文', curated:true}
  const first = 'How did you decide whether those six seconds were enough?'
  const second = 'How did you choose between takes for the trailer?'
  const checked = 'Six seconds can be a tight cut. What did you end up keeping?'
  const pick = {post:post.toLowerCase(), target:comment.toLowerCase(), domain:'视频与剪辑',
    checked_at:new Date().toISOString(), topic:'模拟核对', context:'仅此条评论', draft:checked}
  workspace.outreach = [
    {...base, url:comment, question:first},
    {...base, url:other, note:'多版剪辑', question:second},
    {...base, url:post, topic:'预览验收', note:'片段回到了开头', question:'What did you do when it looped back?'},
    {...base, url:'https://github.com/example/demo/issues/1', channel:'GitHub', action:'仅研究', question:'Can you preview the output?'},
  ]
  state.workspaceReads = 1
  state.handoff = {tracked:[], picks:[pick], invalid:0}
  const page = await browser.newPage({offline:true, serviceWorkers:'block', viewport:{width,height:900}})
  page.setDefaultTimeout(4500)
  page.on('pageerror', err=>errors.push(err.message))
  await page.route('**/*',routeHandler)
  await page.addInitScript(()=>Object.defineProperty(navigator,'clipboard',{value:{writeText:async s=>{window.testCopy=s}}}))
  await page.goto(origin+'/app/#outreach')
  const draft = page.getByLabel('英文草稿',{exact:true})
  const select = i=>page.locator('.ac-item').nth(i).click()
  async function checkCopy(value) {
    assert.equal(await draft.inputValue(),value)
    await page.locator('.ac-detail .ac-actions button.action').click()
    assert.equal(await page.evaluate(()=>window.testCopy),value)
  }
  await checkCopy(checked)
  assert.equal(await page.locator('.pick [lang=en]').textContent(),checked)
  await select(1)
  await checkCopy(second)
  await select(2)
  await checkCopy(workspace.outreach[2].question)
  await select(3)
  await checkCopy(workspace.outreach[3].question)
  assert.equal(await page.locator('.ac-invite').count(),0)
  await select(0)
  await draft.fill('')
  assert.ok(await page.locator('.ac-detail .ac-actions button.action').isDisabled())
  await draft.fill('My own wording')
  await page.reload()
  await checkCopy('My own wording')
  await page.getByRole('button',{name:'恢复原稿'}).click()
  await checkCopy(checked)
  const stage = page.getByLabel('当前跟进状态')
  await stage.selectOption('已跳过')
  await page.locator('.pick').waitFor({state:'detached'})
  await select(1)
  assert.equal(await stage.inputValue(),'待处理')
  await select(0)
  await stage.selectOption('待处理')
  await page.locator('.pick').waitFor()
  // Older notebooks retained the original subreddit casing.
  state.books.outreach.value = {[comment]:{stage:'已跳过'}}
  workspace.outreach[0].url = comment.toLowerCase()
  await page.reload()
  await select(0)
  assert.equal(await stage.inputValue(),'已跳过')
  assert.equal(await page.locator('.pick').count(),0)
  await stage.selectOption('待处理')
  await page.locator('.pick').waitFor()
  pick.checked_at = new Date(Date.now()-25*3600e3).toISOString()
  await page.reload()
  await checkCopy(first)
  assert.equal(await page.locator('.pick').count(),0)
  state.handoff = {invalid:0, picks:[], tracked:[{post:pick.post, target:pick.target, id:'001', answered:false}]}
  await page.reload()
  await page.locator('a[href="#replies?thread=001"]').waitFor()
  assert.equal(await draft.count(),0)
  assert.deepEqual(state.posts,[])
  assert.deepEqual(errors,[])
  await page.close()
  console.log('获客草稿与讨论跟进回归通过，宽度 '+width)
}

async function check(browser, width) {
  const {routeHandler, errors, state} = mock()
  const page = await browser.newPage({offline: true, serviceWorkers: 'block', viewport: {width, height: 900}})
  page.setDefaultTimeout(6000)
  page.on('pageerror', error => errors.push(error.message))
  await page.route('**/*', routeHandler)
  const fit = async () => assert.ok(await page.evaluate(() => document.body.scrollWidth <= innerWidth), 'overflow at ' + width)
  const menu = async () => {
    if (width <= 920) await page.getByLabel('打开导航').click()
  }
  const rows = page.locator('.observation')
  const detail = page.locator('article.evidence')
  const note = page.getByLabel('审阅笔记')
  await page.goto(origin + '/app/#review')
  await rows.first().waitFor()
  const sidebar = page.locator('#navigation')
  const original = await sidebar.elementHandle()
  const active = async (id, parent = id) => {
    const link = sidebar.locator('a[aria-current="page"]')
    await sidebar.locator('a[aria-current="page"][href="#' + parent + '"]').waitFor({state:'attached'})
    if (id !== parent) await page.locator('.subnav [aria-current="page"][href="#' + id + '"]').waitFor()
    assert.equal(await page.locator('main h1').textContent(), await link.getAttribute('title'))
    assert.equal(await original.evaluate(el => el === document.querySelector('#navigation')), true)
    assert.equal(await sidebar.isVisible(), width > 740)
    assert.equal(await sidebar.evaluate(el => el.classList.contains('expanded')), false)
    assert.equal(await page.locator('main').getAttribute('inert'), null)
    assert.equal(new URL(page.url()).pathname, '/app/')
    assert.equal(new URL(page.url()).hash.split('?')[0], '#' + id)
    await fit()
  }
  const navigate = async id => {
    await menu()
    await sidebar.locator('a[href="#' + id + '"]').click()
    await active(id)
  }
  await page.getByRole('button',{name:'采集全部领域',exact:true}).waitFor()
  assert.equal(await rows.count(), 30)
  await fit()
  if (width <= 740) await rows.first().click()
  await detail.getByText('夜间渲染').waitFor()
  assert.equal(await detail.locator('img').count(), 0)
  assert.equal(await detail.getByText('查看原文').getAttribute('href'), 'https://example.org/issues/1')
  await fit()
  await note.fill('进一步验证使用频次')
  await page.locator('.stage-choice').getByText('深度调研').click()
  // Switching sections must neither replace the shell nor submit/discard an unsaved review.
  assert.equal(state.workspaceReads, 0)
  if (width <= 920) {
    await menu()
    await sidebar.waitFor()
    await page.keyboard.press('Escape')
    await page.getByLabel('收起导航').waitFor({state:'hidden'})
    assert.equal(await page.evaluate(() => document.activeElement.id), 'open-menu')
  } else {
    await page.getByLabel('折叠侧栏').click()
  }
  await navigate('brief')
  await page.getByText('模拟资料暂不可用').waitFor()
  await page.getByText('重新读取').click()
  await page.getByText('本期模拟研判').waitFor()
  await page.getByLabel('报告日期').selectOption(previous)
  await page.getByText('上期模拟研判').waitFor()
  assert.equal(new URL(page.url()).hash, '#brief?date=' + previous)
  await page.locator('.subnav a[href="#weekly"]').click()
  await active('weekly','brief')
  await page.locator('.weekly .signal-chart a').click()
  await active('needs','ideas')
  assert.equal(await page.getByLabel('问题分类').inputValue(), '批量 & 核对')
  await navigate('research')
  await page.locator('.library').getByText('上期模拟研判').click()
  await page.getByText('上期模拟研判').waitFor()
  await active('brief')
  assert.equal(await page.getByLabel('报告日期').inputValue(), previous)
  await page.goBack()
  await active('research')
  if (width > 920) await page.getByLabel('展开侧栏').click()
  for (const id of ['income','repos','ideas','validation','outreach','followup','review']) await navigate(id)
  await detail.getByText('草稿未保存').waitFor()
  assert.equal(await note.inputValue(), '进一步验证使用频次')
  assert.equal(await detail.locator('.stage-choice [aria-pressed=true]').textContent(), '深度调研')
  assert.equal(state.workspaceReads, 2)
  assert.deepEqual(state.posts, [])
  await detail.getByText('加入实验').click()
  await active('experiments','validation')
  await page.getByLabel('调整阶段').selectOption('验证中')
  await page.getByLabel('验证动作').fill('测试批量核对')
  await navigate('review')
  await detail.getByText('已加入实验').click()
  await active('experiments','validation')
  assert.equal(await page.getByLabel('验证动作').inputValue(), '测试批量核对')
  assert.equal(await page.getByLabel('调整阶段').inputValue(), '验证中')
  assert.equal(await page.locator('.records article').count(), 1)
  await navigate('review')
  assert.deepEqual(state.posts, [])
  await original.dispose()
  if (width <= 740) await page.getByText('返回列表').click()
  await rows.nth(1).click()
  await detail.getByText('不参与初筛').waitFor()
  assert.equal(await detail.locator('a').count(), 0)
  assert.equal(await note.inputValue(), '')
  if (width <= 740) await page.getByText('返回列表').click()
  await rows.first().click()
  assert.equal(await note.inputValue(), '进一步验证使用频次')
  state.failSave = true
  await page.getByText('保存审阅').click()
  await page.getByText('模拟写入失败').waitFor()
  assert.equal(await note.inputValue(), '进一步验证使用频次')
  state.failSave = false
  Object.assign(state.item, {revision: 2, excerpt: '第二版，增加了批次信息'})
  await page.getByText('保存审阅').click()
  await page.getByText('原文已更新，请核对新版后再保存').waitFor()
  await page.getByText('第二版，增加了批次信息').waitFor()
  assert.equal(await note.inputValue(), '进一步验证使用频次')
  assert.equal(state.posts.at(-1).body.revision, 1)
  await note.fill('进一步验证使用频次及批次')
  assert.ok(await page.getByText('保存审阅').isDisabled())
  await page.getByText('已核对新版，沿用当前判断').click()
  await page.getByText('保存审阅').click()
  await page.getByText('已保存 · 深度调研').waitFor()
  assert.deepEqual(state.posts.at(-1), {pathname: '/api/observations/1/review', body: {stage:'research',note:'进一步验证使用频次及批次',revision:2,review_version:0}})
  await fit()
  await page.reload()
  await rows.first().waitFor()
  if (width <= 740) await rows.first().click()
  assert.equal(await note.inputValue(), '进一步验证使用频次及批次')
  assert.equal(await detail.locator('.stage-choice [aria-pressed=true]').textContent(), '深度调研')
  await detail.getByText('核实每周批次数量').waitFor()
  await detail.getByText('Codex 的判断基于第 1 版，原文已更新。').waitFor()
  await note.fill('跨窗口草稿')
  state.item.review_version++
  state.item.reviews.user.note = '另一窗口判断'
  await page.getByText('保存审阅').click()
  await detail.getByText('另一窗口判断').waitFor()
  assert.equal(await note.inputValue(), '跨窗口草稿')
  assert.ok(await page.getByText('保存审阅').isDisabled())
  await page.getByText('已核对，保留我的草稿').click()
  await page.getByText('保存审阅').click()
  await detail.getByText('草稿未保存').waitFor({state:'hidden'})
  assert.equal(state.posts.at(-1).body.review_version, 2)
  assert.equal(state.item.reviews.user.note,'跨窗口草稿')
  await note.fill('原草稿')
  Object.assign(state.item, {revision: 3, excerpt: '第三版，修订频次'})
  await page.evaluate(() => window.dispatchEvent(new Event('focus')))
  await detail.getByText('第三版，修订频次').waitFor()
  assert.equal(await note.inputValue(), '原草稿')
  assert.ok(await page.getByText('保存审阅').isDisabled())
  await page.getByText('撤销更改').click()
  await detail.getByText(/上次审阅基于第 2 版/).waitFor()
  if (width <= 740) await page.getByText('返回列表').click()
  await menu()
  assert.deepEqual(await sidebar.locator('nav a').evaluateAll(links => links.map(a => a.getAttribute('href'))),
    menuIds.map(id => '#' + id))
  await sidebar.locator('a[href="#runs"]').click()
  await page.getByText('任务历史').waitFor()
  await page.locator('.model a[href="#settings"]').waitFor()
  await fit()
  state.provider = 'invalid'
  await page.reload()
  await page.getByText(/模型配置不可用，初筛已暂停/).waitFor()
  assert.equal(await page.getByText('只做初筛').count(), 0)
  assert.equal(await page.getByRole('button',{name:'采集全部领域',exact:true}).isEnabled(), true)
  assert.equal(await page.getByText(/mock-only/).count(), 0)
  await fit()
  state.provider = undefined
  state.configured = true
  await page.reload()
  await page.getByText(/本机服务版本过旧/).waitFor()
  assert.equal(await page.getByText('只做初筛').count(), 0)
  assert.equal(await page.getByRole('button',{name:'采集全部领域',exact:true}).isDisabled(), true)
  Object.assign(state, { provider: 'custom', configured: false, draft: true, requiresHttps: true })
  await page.reload()
  await page.locator('.model').getByText(/自定义渠道 · 未启用/).waitFor()
  await page.locator('.model').getByText('sample-draft-only').waitFor()
  await page.getByText(/公网 HTTP 地址仅可保存为草稿，启用需使用 HTTPS/).waitFor()
  assert.equal(await page.locator('.local-status small').textContent(), '自定义渠道 · 未启用')
  assert.equal(await page.getByText('只做初筛').count(), 0)
  assert.equal(await page.getByRole('button',{name:'采集全部领域',exact:true}).isEnabled(), true)
  await fit()
  state.requiresHttps = false
  await page.reload()
  await page.getByText(/渠道已保存为本机草稿/).waitFor()
  assert.equal(await page.getByText(/公网 HTTP/).count(), 0)
  Object.assign(state, { configured: true, draft: false })
  await page.reload()
  await page.locator('.model').getByText(/自定义渠道/).waitFor()
  await page.locator('.model').getByText(/mock-only/).waitFor()
  await page.getByText('全域采集并初筛').waitFor()
  await fit()
  await menu()
  await page.locator('nav a[href="#review"]').click()
  await rows.first().waitFor()
  if (width === 1280) {
    await note.fill('翻页找回')
    await page.getByLabel('下一页').click()
    await rows.getByText('Task 31').waitFor()
    await page.getByText('找回草稿').click()
    await detail.getByText('第三版，修订频次').waitFor()
    assert.equal(await note.inputValue(), '翻页找回')
    await page.getByText('撤销更改').click()
    await page.getByText('返回列表').click()
    await detail.getByText('Task 31').waitFor()
    await page.getByLabel('上一页').click()
    await rows.getByText('Task 3', {exact:true}).waitFor()
    await page.locator('.tabs').getByText('深度调研').click()
    await page.getByText('1 条线索', {exact:true}).waitFor()
    await page.locator('.tabs').getByText('全部').click()
    await page.getByText('31 条线索', {exact:true}).waitFor()
    await page.getByLabel('数据来源').selectOption('Hacker News')
    await page.getByText('1 条线索', {exact:true}).waitFor()
    await page.getByLabel('初筛状态').selectOption('ready')
    await page.getByText('没有符合条件的线索').waitFor()
    await page.getByText('清除筛选').click()
    await rows.first().waitFor()
    await page.getByLabel('搜索线索').fill('Task 30')
    await page.getByText('1 条线索', {exact:true}).waitFor()
    await detail.getByText('Task 30').waitFor()
    state.configured = true
    await page.reload()
    await page.getByText('查看已初筛的 1 条线索').click()
    assert.equal(await page.getByLabel('初筛状态').inputValue(), 'ready')
    const started = page.waitForResponse(origin + '/api/run')
    await page.getByText('只做初筛').click()
    assert.equal((await started).status(), 202)
    assert.deepEqual(state.posts.at(-1), {pathname:'/api/run', body:{action:'analyze'}})
    await page.getByText('任务进行中').waitFor()
    assert.ok(await page.getByText('只做初筛').isDisabled())
    await page.locator('nav a[href="#runs"]').click()
    await page.getByText('模拟任务执行中').waitFor()
    state.running = false
    Object.assign(state.runs[0], {status:'partial', finished: now, summary:'模拟处理完成'})
    await page.getByText('模拟处理完成').waitFor()
    await page.getByLabel('筛选任务').selectOption('collect')
    await page.getByText('近期没有符合筛选条件的任务。').waitFor()
    await page.getByLabel('筛选任务').selectOption('issues')
    await page.getByText('模拟处理完成').waitFor()
    state.focus = '视频与剪辑'
    // The initial navigation handle belongs to the document before the reloads.
    await sidebar.locator('a[href="#review"]').click()
    await page.getByRole('heading', {name:'审阅中心',exact:true}).waitFor()
    await page.reload()
    await page.getByText('采集视频并初筛').waitFor()
    const scope = page.locator('.domain-chooser select')
    await scope.selectOption('未分类')
    assert.ok(await page.getByText('未分类仅供查看').isDisabled())
    await scope.selectOption('all')
    await page.getByText('全域采集并初筛').waitFor()
    await scope.selectOption('文档与数据')
    const collected = page.waitForResponse(origin + '/api/run')
    await page.getByText('采集文档与数据并初筛').click()
    assert.equal((await collected).status(), 202)
    await page.getByText('任务进行中').waitFor()
    assert.deepEqual(state.posts.at(-1), {pathname:'/api/run', body:{action:'collect', domain:'文档与数据'}})
  }
  assert.deepEqual(errors, [])
  await page.close()
  console.log('工作台回归通过，宽度 ' + width)
}

async function checkSettings(browser, width) {
  const {routeHandler, errors, state} = mock()
  const page = await browser.newPage({offline: true, serviceWorkers: 'block', viewport: {width, height: 720}})
  page.setDefaultTimeout(6000)
  page.on('pageerror', error => errors.push(error.message))
  const confirmations = []
  page.on('dialog', async dialog => {
    confirmations.push(dialog.type())
    await dialog.accept()
  })
  await page.route('**/*', routeHandler)
  const field = name => page.getByLabel(name, {exact: true})
  const button = name => page.getByRole('button', {name, exact: true})
  const submit = async (name, action) => {
    const response = page.waitForResponse(r => r.request().method() === 'POST' &&
      r.url() === origin + '/api/settings/model' && r.request().postDataJSON().action === action)
    await button(name).click()
    return (await response).request().postDataJSON()
  }
  const fit = async () => assert.ok(await page.evaluate(() => document.body.scrollWidth <= innerWidth),
    'settings overflow at ' + width)
  await page.goto(origin + '/app/#runs')
  await page.locator('.model a[href="#settings"]').click()
  await page.getByRole('heading', {name: '采集与模型设置', exact: true}).waitFor()
  await field('渠道').selectOption('custom')
  const model = 'demo/flash-version'
  const base_url = 'http://example.invalid/v1'
  await field('Base URL').fill(base_url)
  await field('模型 ID').fill(model)
  const key = field('API Key')
  assert.ok(!await key.isVisible() || !await key.isEditable())
  assert.ok(!await button('测试连接').isVisible() || await button('测试连接').isDisabled())
  assert.deepEqual(await submit('保存草稿', 'draft'), {action: 'draft', provider: 'custom', base_url, model})
  await page.reload()
  assert.equal(await field('Base URL').inputValue(), base_url)
  assert.equal(await field('模型 ID').inputValue(), model)
  await fit()

  const url = 'https://example.invalid/gateway/v1'
  const secret = 'fake-key-for-offline-test'
  await field('Base URL').fill(url)
  await key.fill(secret)
  assert.equal(await key.getAttribute('type'), 'password')
  const probe = {action: 'test', provider: 'custom', model, base_url: url, key: secret}
  state.failTest = true
  assert.deepEqual(await submit('测试连接', 'test'), probe)
  await page.getByText(/模拟连接失败/).waitFor()
  assert.ok(!await button('保存并启用').isVisible() || await button('保存并启用').isDisabled())
  assert.equal(state.configured, false)
  state.failTest = false
  await key.fill(secret)
  assert.deepEqual(await submit('测试连接', 'test'), probe)
  await button('保存并启用').waitFor()
  assert.equal(state.configured, false)
  await fit()
  // Editing the target must invalidate both the entered secret and the test result.
  await field('模型 ID').fill('other-model')
  assert.equal(await button('保存并启用').count(), 0)
  await key.fill(secret)
  await field('模型 ID').fill(model)
  assert.equal(await key.inputValue(), '')
  await key.fill(secret)
  assert.deepEqual(await submit('测试连接', 'test'), probe)
  assert.deepEqual(await submit('保存并启用', 'enable'), {action: 'enable', ticket: 'sample-once'})
  await button('停用初筛').waitFor()
  assert.equal(state.configured, true)
  assert.ok(!await key.isVisible() || !await key.inputValue())
  assert.ok(!(await page.evaluate(() => JSON.stringify([localStorage, sessionStorage]))).includes(secret))
  assert.deepEqual(await submit('停用初筛', 'disable'), {action: 'disable'})
  await button('停用初筛').waitFor({state: 'hidden'})
  assert.equal(state.configured, false)
  assert.deepEqual(confirmations, Array(5).fill('confirm'))

  await field('默认关注领域').selectOption('文档与数据')
  await field('回看天数').fill('10')
  await field('单次初筛上限').fill('25')
  const source = page.getByRole('checkbox', {name: /Product Hunt/})
  await source.uncheck()
  const saved = page.waitForResponse(r => r.url() === origin + '/api/settings/collection' && r.request().method() === 'POST')
  await button('保存采集设置').click()
  assert.deepEqual((await saved).request().postDataJSON(),
    {domain: '文档与数据', days: 10, limit: 25, sources: ['GitHub', 'Hacker News']})
  await page.reload()
  assert.equal(await field('默认关注领域').inputValue(), '文档与数据')
  assert.equal(await field('回看天数').inputValue(), '10')
  assert.equal(await field('单次初筛上限').inputValue(), '25')
  assert.equal(await source.isChecked(), false)
  await page.locator('main a[href="#runs"]').click()
  await button('采集文档与数据线索').waitFor()
  assert.equal(state.workspaceReads, 0)
  assert.deepEqual(errors, [])
  await page.close()
  console.log('采集与模型设置回归通过，宽度 ' + width)
}

module.exports = {mock,origin,date}
if (require.main===module) (async () => {
  assert.ok(fs.existsSync(path.join(dist, 'index.html')), '请先在 frontend 中执行 pnpm build')
  const browser = await chromium.launch({args: ['--disable-background-networking']})
  try {
    await require('./overview.cjs')(browser,{origin,mock,date})
    await require('./digest.cjs')(browser,{origin,mock,date})
    await require('./monitor.cjs')(browser,{origin,mock,date})
    await require('./experiment_plan.cjs')(browser,{origin,mock,date})
    await require('./coverage.cjs')(browser,{origin,mock,date})
    await require('./forum_sources.cjs')(browser,{origin,mock,date})
    await require('./public_queries.cjs')(browser,{origin,mock,date})
    await require('./comparison.cjs')(browser,{origin,mock,date})
    await require('./scope_header.cjs')(browser,{origin,mock,date})
    await require('./daily_refresh.cjs')(browser,{origin,mock,date})
    await require('./linkage.cjs')(browser,{origin,mock,date})
    await require('./notebooks.cjs')(browser,{origin,mock,date})
    await require('./post_editor.cjs')(browser, {origin, mock, date})
    await require('./reply_editor.cjs')(browser, {origin, mock, date, previous})
    for (const width of [1280, 768, 390, 320]) await check(browser, width)
    for (const width of [1280, 390]) await checkOutreach(browser, width)
    for (const width of [1280, 320]) await checkSettings(browser, width)
  } finally {
    await browser.close()
  }
})().catch(error => { console.error(error); process.exitCode = 1 })
