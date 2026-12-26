// Run through test_workbench.cjs. No live data or Reddit requests.
const assert = require('node:assert/strict')

module.exports = async function checkReplyEditor(browser, {origin, mock, date, previous}) {
  const {routeHandler, errors, state} = mock()
  const domains = ['视频与剪辑','音频与语音','图像与设计','AI 与自动化','文档与数据','开发与运维','运营与商业','未分类']
  state.domainCounts = Object.fromEntries(domains.map(d=>[d,1]))
  state.focus = domains[0]
  const post = 'https://www.reddit.com/r/demo/comments/abc/'
  const comment = id=>post+'comment/'+id+'/'
  const initial = {id:'old', topic:'核对清单', domain:domains[4], comment_url:comment('first'), post_url:post,
    posted_day_bjt:previous, until:'2026-12-15', active:true, paused:false, parent_url:comment('parent'),
    mine:[{url:comment('second'), day:previous, note:'一次追问'}], replies:[], checks:[]}
  const inbox = {threads:[initial], today:date, unread_keys:[], invalid:0}
  const page = await browser.newPage({offline:true, serviceWorkers:'block', locale:'zh-CN'})
  page.setDefaultTimeout(4000)
  page.on('pageerror', err=>errors.push(err.message))
  await page.route('**/*', routeHandler)
  const posts = []
  let release
  await page.route(origin+'/api/replies', async route=>{
    if (route.request().method()==='POST') {
      const body = route.request().postDataJSON()
      posts.push(body)
      if (posts.length===1) {
        await new Promise(resolve=>{release=resolve})
        return route.fulfill({status:503, json:{error:'模拟保存失败，请重试。'}})
      }
      if (body.action==='add') inbox.threads.push({...initial,id:'new',topic:body.topic,domain:body.domain,
        posted_day_bjt:body.day,comment_url:body.url,until:body.until,mine:[]})
      const item = inbox.threads.find(t=>t.id===body.id)
      if (body.action==='continue') item.mine.push({url:body.url, day:body.day, note:body.note})
      if (body.action==='continue' && body.until) Object.assign(item,{until:body.until,active:true})
      if (body.action==='extend') Object.assign(item,{until:body.until,active:true,paused:false})
    }
    return route.fulfill({json:inbox})
  })
  await page.goto(origin+'/app/#replies')
  const dialog = page.getByRole('dialog')
  const open = page.getByRole('button',{name:/跟踪新讨论/})
  const button = name=>dialog.getByRole('button',{name,exact:true})
  const topic = dialog.getByLabel('讨论主题')
  const url = dialog.getByLabel(/永久链接/)
  const until = dialog.getByLabel(/跟踪至/)
  const domain = i=>dialog.getByRole('radio',{name:domains[i]})
  const save = button('保存到本机')
  const focused = el=>el.evaluate(e=>document.activeElement===e)
  const hidden = ()=>dialog.waitFor({state:'hidden'})
  for (const [width,height] of [[1280,850],[568,552],[390,844],[320,490]]) {
    await page.setViewportSize({width,height})
    await open.click()
    await topic.waitFor()
    if (process.env.RADAR_SHOTS) await page.screenshot({path:process.env.RADAR_SHOTS+'/reply-'+width+'.png'})
    assert.ok(await focused(topic))
    assert.ok(await domain(0).isChecked())
    assert.equal(await dialog.getByRole('radio').count(),8)
    assert.equal(await dialog.locator('select').count(),0)
    assert.equal(await dialog.getByLabel('回复日期').inputValue(),date)
    assert.equal(await until.inputValue(),'2026-12-20')
    assert.ok(await dialog.evaluate(d=>getComputedStyle(document.documentElement).overflow==='hidden' &&
      [d,...d.querySelectorAll('form,fieldset,.choices,.dates')].every(x=>x.scrollWidth<=x.clientWidth+1)))
    const box = await save.boundingBox()
    assert.ok(box.y>=0 && box.y+box.height<=height)
    const rows = await dialog.getByRole('radio').evaluateAll(nodes=>nodes.map(n=>n.getBoundingClientRect().top))
    assert.equal(new Set(rows).size,width<=520?4:2)
    const footer = await dialog.locator('footer').boundingBox()
    if (width===320) await until.scrollIntoViewIfNeeded()
    const lastField = await until.boundingBox()
    assert.ok(lastField.y+lastField.height<=footer.y+1,'日期不能被操作区遮挡')
    assert.deepEqual(await save.boundingBox(),box,'滚动时底部操作区应固定')
    await domain(6).click()
    await page.keyboard.press('ArrowRight')
    assert.ok(await domain(7).isChecked())
    await page.mouse.click(2,2)
    assert.ok(await dialog.isVisible(), '误点背景不能清掉输入')
    await button('取消').click()
    await hidden()
    assert.ok(await focused(open))
  }
  await page.setViewportSize({width:1280,height:850})
  await open.click()
  await page.mouse.click(2,2)
  await hidden()
  await open.click()
  await page.keyboard.press('Escape')
  await hidden()
  await open.click()
  await button('关闭').click()
  await hidden()
  assert.notEqual(await page.evaluate(()=>getComputedStyle(document.documentElement).overflow),'hidden')
  const scope = page.getByLabel('筛选讨论领域')
  const filter = page.getByLabel('筛选跟踪状态')
  const query = page.getByLabel('搜索跟踪讨论')
  await scope.selectOption(domains[4])
  await filter.selectOption('active')
  await query.fill('核对')
  await open.click()
  assert.ok(await domain(4).isChecked())
  await topic.fill('   ')
  await save.click()
  assert.ok(await focused(topic))
  await topic.fill(' 核对成片 ')
  await url.fill('https://www.reddit.com/r/demo/s/mock123?ref=demo')
  await url.blur()
  assert.equal(await dialog.getByRole('link',{name:'打开短链'}).getAttribute('href'),'https://www.reddit.com/r/demo/s/mock123')
  for (const address of ['https://reddit.com.invalid/r/demo/s/mock123',post,comment('second'),comment('first')]) {
    await url.fill(address)
    await save.click()
    assert.equal(await url.getAttribute('aria-invalid'),'true')
    assert.equal(await dialog.getByRole('link').count(),0)
  }
  await url.fill('https://old.reddit.com/r/Demo/comments/ABC/a-title/Next/?ref=example#test')
  await dialog.getByLabel('回复日期').fill('2026-12-14')
  await until.fill(previous)
  await save.click()
  assert.equal(await dialog.getByLabel('回复日期').getAttribute('aria-invalid'),'true')
  assert.equal(await until.getAttribute('aria-invalid'),'true')
  assert.equal(posts.length,0)
  await dialog.getByLabel('回复日期').fill(date)
  await until.fill('2026-12-20')
  await save.click()
  await button('正在保存…').waitFor()
  await page.keyboard.press('Escape')
  assert.ok(await dialog.isVisible() && await url.isDisabled() && await button('取消').isDisabled())
  assert.equal(posts.length,1)
  release()
  await dialog.getByRole('alert').waitFor()
  assert.equal(await topic.inputValue(),' 核对成片 ')
  await save.click()
  await hidden()
  assert.deepEqual(posts[1],{action:'add',url:comment('next'),day:date,topic:'核对成片',domain:domains[4],until:'2026-12-20'})
  assert.equal(await scope.inputValue(),domains[4])
  assert.equal(await filter.inputValue(),'active')
  assert.equal(await query.inputValue(),'核对')
  assert.equal(await page.locator('.eg-ticket[aria-current=true] strong').innerText(),'核对成片')
  await page.getByRole('button',{name:/记录我的追问/}).click()
  await url.fill('https://www.reddit.com/r/demo/comments/other/comment/next/')
  await save.click()
  await dialog.getByText(/其他帖子/).waitFor()
  await url.fill(comment('parent'))
  await save.click()
  await dialog.getByText(/对方的评论/).waitFor()
  await url.fill(comment('last'))
  await dialog.getByLabel('追问日期').fill(previous)
  await save.click()
  await dialog.getByText(/早于最初/).waitFor()
  await dialog.getByLabel('追问日期').fill(date)
  await dialog.getByLabel(/追问要点/).fill('demo@example.invalid')
  await save.click()
  await dialog.getByText(/移除链接/).waitFor()
  await dialog.getByLabel(/追问要点/).fill('请描述实际操作')
  await save.click()
  await hidden()
  assert.deepEqual(posts[2],{action:'continue',id:'new',url:comment('last'),day:date,note:'请描述实际操作'})
  await page.getByRole('button',{name:'调整期限'}).click()
  await button('保存期限').click()
  await hidden()
  assert.deepEqual(posts[3],{action:'extend',id:'new',until:'2026-12-27'})
  Object.assign(initial,{paused:true,active:false})
  await page.getByRole('button',{name:'刷新记录'}).click()
  await filter.selectOption('ended')
  await page.getByRole('button',{name:'调整期限'}).click()
  await button('保存并恢复跟踪').click()
  await hidden()
  assert.deepEqual(posts[4],{action:'extend',id:'old',until:'2026-12-22'})
  assert.equal(await filter.inputValue(),'all')
  assert.equal(await scope.inputValue(),domains[4])
  assert.equal(await query.inputValue(),'核对')
  assert.equal(await page.locator('.eg-ticket[aria-current=true] strong').innerText(),'核对清单')
  assert.equal(posts.length,5)
  Object.assign(initial,{active:false,paused:false,until:previous})
  await page.getByRole('button',{name:'刷新记录'}).click()
  await page.getByText('已到期',{exact:true}).first().waitFor()
  const again=page.getByRole('button',{name:/记录我的追问/})
  await again.click()
  const renew=dialog.getByRole('checkbox',{name:'续期并恢复每日核查'})
  assert.equal(await renew.isChecked(),false)
  assert.equal(await until.count(),0)
  await url.fill(comment('more'))
  await save.click()
  await hidden()
  assert.equal(posts[5].until,undefined)
  await again.click()
  await renew.check()
  assert.equal(await until.inputValue(),'2026-12-20')
  await url.fill(comment('more2'))
  await button('保存并续期').click()
  await hidden()
  assert.deepEqual(posts[6],{action:'continue',id:'old',url:comment('more2'),day:date,note:'',until:'2026-12-20'})
  Object.assign(initial,{active:false,paused:true,until:previous})
  await page.getByRole('button',{name:'刷新记录'}).click()
  await page.getByText('已暂停',{exact:true}).first().waitFor()
  await again.click()
  await dialog.getByText(/跟踪已暂停/).waitFor()
  assert.equal(await renew.count(),0)
  await button('取消').click()
  await hidden()
  await checkVerification(page,{origin, date, initial, post, comment})
  assert.deepEqual(errors,[])
  await page.close()
  console.log('讨论弹窗、部分核实、补录与未读状态回归通过，宽度 1280、568、390、320')
}

// A browser-verified reply arrives on the next local read. A failed manual
// check after that must retain the reply and its original review summary.
async function checkVerification(page,{origin,date,initial,post,comment}) {
  const thread = {...initial,kind:'post',id:'071',topic:'如何选片',comment_url:post,parent_url:'',
    until:'2026-12-20',active:true,paused:false,mine:[],replies:[],checks:[]}
  const inbox = {threads:[thread],today:date,unread_keys:[],invalid:0}
  const actions = []
  const checked_at = date+'T09:00:05+08:00'
  const unavailable = {day:date,checked_at:date+'T10:00:00+08:00',status:'unavailable',source:'manual',summary:''}
  await page.route(origin+'/api/replies',route=>{
    if(route.request().method()==='POST'){
      const action=route.request().postDataJSON()
      actions.push(action)
      if(action.action==='read'){
        thread.replies[0].unread=false
        inbox.unread_keys=[]
      }
      if(action.action==='check') thread.checks=[{...unavailable,summary:'已核实一条选片建议。',summary_at:checked_at,summary_source:'review'}]
    }
    return route.fulfill({json:inbox})
  })
  await page.reload()
  const title=page.locator('.heading h2')
  const note=page.locator('.last-check')
  const cards=page.locator('.eg-ticket')
  const refresh=()=>page.getByRole('button',{name:'刷新记录',exact:true}).click()
  const headline=async text=>assert.ok((await title.innerText()).includes(text))
  const noFalseZero=async()=>{
    assert.doesNotMatch(await title.innerText(),/暂无未读/)
    assert.doesNotMatch(await cards.first().innerText(),/0 条回复|未发现回复/)
    assert.doesNotMatch(await note.innerText(),/未发现回复/)
  }
  await note.getByText('尚未核查').waitFor()
  await headline('1 条讨论待核实')
  await noFalseZero()
  await page.getByText('定时核查与浏览器复核',{exact:true}).click()
  await page.getByText(/需本机 Codex 定时任务启用/).waitFor()
  thread.checks=[{...unavailable,checked_at:date+'T08:00:00+08:00'}]
  await refresh()
  await note.getByText(/暂时无法核实/).waitFor()
  await noFalseZero()
  assert.equal(await note.getByRole('link').getAttribute('href'),post)
  const ok={day:date,checked_at,status:'ok',source:'review',summary:''}
  inbox.threads.push({...thread,id:'072',topic:'已核实的另一条讨论',checks:[ok]})
  thread.checks=[{...ok,status:'partial',summary:'已核实一条选片建议。'}]
  const reply={kind:'direct',url:comment('pick'),unread:true,key:'pick',posted_at:date+'T08:45:59+08:00',
    summary:'把选片信息保存在清单里。',impact:'追加素材不会改变已选版本。',draft:'Do you verify the duration?'}
  thread.replies=[reply]
  inbox.unread_keys=[reply.key]
  await refresh()
  await note.getByText(/部分核实/).waitFor()
  assert.equal(actions.length,0,'刷新本机记录不应写入或发起 Reddit 查询')
  await headline('1 条未读回复')
  await headline('1 条待核实')
  await page.getByLabel('筛选跟踪状态').selectOption('pending')
  assert.equal(await cards.count(),1)
  const event=page.locator('section.event').filter({hasText:reply.summary})
  await event.locator('.fresh').waitFor()
  assert.equal(await event.getByRole('link').getAttribute('href'),reply.url)
  assert.match(await event.innerText(),/追加素材/)
  await event.locator('summary').click()
  assert.equal(await event.getByLabel('英文追问草稿').inputValue(),reply.draft)
  for(const width of [1280,390,320]){
    await page.setViewportSize({width,height:850})
    assert.ok(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1 &&
      [...document.querySelectorAll('.last-check,.eg-panel,.event,.heading')].every(x=>x.scrollWidth<=x.clientWidth+1)), '讨论页面溢出 '+width)
  }
  await event.getByRole('button',{name:'标为已读',exact:true}).click()
  await event.locator('.fresh').waitFor({state:'hidden'})
  await headline('1 条讨论待核实')
  await note.getByRole('button',{name:'检查 Reddit'}).click()
  await note.getByText(/暂时无法核实/).waitFor()
  assert.match(await note.innerText(),/09:00 复核摘要 · 已核实一条选片建议/)
  assert.match(await note.innerText(),/手动检查 · 2026-12-13 10:00/)
  assert.equal(await event.count(),1)
  assert.deepEqual(actions,[{action:'read',id:thread.id,keys:[reply.key]},{action:'check',id:thread.id}])
  await page.getByLabel('筛选跟踪状态').selectOption('all')
  thread.checks=[ok]
  await refresh()
  await note.getByText(/已核实公开回复/).waitFor()
  await headline('本机暂无未读回复')
  assert.equal(await event.count(),1)
  await cards.filter({hasText:'已核实的另一条讨论'}).click()
  await note.getByText(/截至本次核查，未发现回复/).waitFor()
  inbox.invalid=1
  await refresh()
  await page.getByText(/份跟踪记录无法读取/).waitFor()
  await headline('本机记录不完整')
}

if(require.main===module) (async()=>{
  const {origin,mock,date}=require('./test_workbench.cjs')
  const browser=await require('playwright').chromium.launch({args:['--disable-background-networking']})
  try { await module.exports(browser,{origin,mock,date,previous:'2026-12-12'}) }
  finally { await browser.close() }
})().catch(error=>{console.error(error);process.exitCode=1})
