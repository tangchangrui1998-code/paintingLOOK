// Called from test_workbench.cjs. Intercept every request, including simulated post tracking.
const assert = require('node:assert/strict')

module.exports = async function checkPosts(browser,{origin,mock,date}) {
  const {state,routeHandler,errors}=mock()
  state.workspaceReads=1
  state.focus='视频与剪辑'
  const inbox={today:date,unread_keys:[],invalid:0,threads:[]}
  const page=await browser.newPage({offline:true,serviceWorkers:'block',locale:'zh-CN'})
  page.setDefaultTimeout(4500)
  page.on('pageerror',err=>errors.push(err.message))
  await page.route('**/*',routeHandler)
  const writes=[]
  await page.route(origin+'/api/replies',async route=>{
    if (route.request().method()==='POST') {
      const body=route.request().postDataJSON()
      writes.push(body)
      if (writes.length===1) return route.fulfill({status:503,json:{error:'模拟写入失败'}})
      if (body.action==='link_post') {
        inbox.threads.find(t=>t.id===body.id).draft_id=body.draft_id
        // Concurrent edits win in the database after the post watch is written.
        state.books.posts.revision++
        state.books.posts.value.drafts[0].title='A title from another window'
      } else {
        inbox.threads.push({id:'072',kind:'post',domain:body.domain,topic:body.topic,comment_url:body.url,post_url:body.url,
          draft_id:body.draft_id,parent_url:'',posted_day_bjt:body.day,until:body.until,active:true,paused:false,mine:[],replies:[],checks:[]})
      }
    }
    return route.fulfill({json:inbox})
  })
  await page.addInitScript(()=>Object.defineProperty(navigator,'clipboard',{value:{writeText:async text=>{window.copied=text}}}))
  await page.goto(origin+'/app/#outreach')
  const link=name=>page.getByRole('link',{name,exact:true})
  const button=name=>page.getByRole('button',{name,exact:true})
  const field=name=>page.getByLabel(name,{exact:true})
  await link('写新帖').click()
  await page.locator('.subnav a[href="#posts"][aria-current="page"]').waitFor()
  const title=field('英文标题'),body=field('英文正文'),sub=field('发帖社区')
  const cards=page.locator('.post-list .eg-ticket')
  await title.waitFor()
  assert.equal(await cards.count(),3)
  assert.match(await title.inputValue(),/23 files/)
  assert.match(await body.inputValue(),/S030/)
  assert.equal(await link('去 Reddit 发帖').getAttribute('href'),'https://www.reddit.com/r/comfyui/submit/')
  assert.equal(await link('查看版规').getAttribute('href'),'https://www.reddit.com/r/comfyui/about/rules/')
  for (const [width,height] of [[1360,960],[768,950],[390,844],[320,620]]) {
    await page.setViewportSize({width,height})
    await page.evaluate(()=>document.fonts.ready)
    if (process.env.RADAR_SHOTS) await page.screenshot({path:process.env.RADAR_SHOTS+'/posts-'+width+'.png',fullPage:true})
    assert.ok(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth &&
      [...document.querySelectorAll('.compose,.register,.writing')].every(el=>el.scrollWidth<=el.clientWidth+1)),'overflow '+width)
  }
  await cards.nth(1).click()
  assert.equal(await sub.inputValue(),'aifilmmaking')
  assert.equal(state.books.posts,undefined,'浏览选题不应改动草稿版本')
  const original=await body.inputValue()
  await body.fill('A local draft')
  await cards.nth(0).click()
  assert.match(await body.inputValue(),/S030/)
  await cards.nth(1).click()
  assert.equal(await body.inputValue(),'A local draft')
  await button('恢复原稿').click()
  await button('确认放弃修改').click()
  assert.equal(await body.inputValue(),original)
  await button('＋ 新建草稿').click()
  await title.fill('How do you keep track of clips?')
  await body.fill('A test post. No personal information.')
  await sub.fill('test.invalid/r/demo')
  assert.equal(await link('去 Reddit 发帖').count(),0)
  await sub.fill('r/Demo')
  await sub.blur()
  assert.equal(await sub.inputValue(),'Demo')
  await button('预览').click()
  await page.getByText('A test post. No personal information.',{exact:true}).waitFor()
  await button('继续编辑').click()
  for (const [btn,input] of [['复制标题',title],['复制正文',body]]) {
    await button(btn).click()
    assert.equal(await page.evaluate(()=>window.copied),await input.inputValue())
  }
  assert.equal(await link('去 Reddit 发帖').getAttribute('href'),'https://www.reddit.com/r/Demo/submit/')
  await page.reload()
  assert.equal(await body.inputValue(),'A test post. No personal information.')
  await page.setViewportSize({width:1200,height:850})
  await field('浏览与手动采集的所属领域').selectOption('文档与数据')
  await page.getByText('文档与数据还没有发帖草稿').waitFor()
  await field('浏览与手动采集的所属领域').selectOption('视频与剪辑')
  assert.equal(await title.inputValue(),'How do you keep track of clips?')
  const url=field('我的主帖永久链接'),register=button('加入讨论跟进')
  await url.fill('https://www.reddit.com/r/Demo/s/abc123?ref=foo')
  assert.equal(await link('打开短链 ↗').getAttribute('href'),'https://www.reddit.com/r/Demo/s/abc123')
  for (const bad of ['https://reddit.com.invalid/r/demo/comments/abc/', 'https://old.reddit.com/r/demo/comments/abc/comment/123/',
    'https://reddit.com/r/demo/comments/abc/comment/', 'https://reddit.com/r/different/comments/abc/']) {
    await url.fill(bad)
    assert.ok(await register.isDisabled())
    assert.equal(await link('打开短链 ↗').count(),0)
  }
  await url.fill('https://old.reddit.com/r/DEMO/comments/ABC/test_post/?tracking=secret#frag')
  await field('发帖日期').fill('2026-12-14')
  assert.ok(await register.isDisabled())
  await field('发帖日期').fill(date)
  assert.deepEqual(writes,[])
  const id=state.books.posts.value.drafts[0].id
  await register.click()
  await page.getByText('模拟写入失败').waitFor()
  assert.equal(await body.inputValue(),'A test post. No personal information.')
  await register.click()
  await link('查看讨论跟进').waitFor()
  const expected={action:'add_post',topic:'How do you keep track of clips?',domain:'视频与剪辑',draft_id:id,
    day:date,until:'2026-12-20',url:'https://www.reddit.com/r/demo/comments/abc/'}
  assert.deepEqual(writes,[expected,expected])
  await page.reload()
  assert.equal(await link('打开主帖').getAttribute('href'),expected.url)
  await link('查看讨论跟进').click()
  assert.equal(await link('我的主帖').getAttribute('href'),expected.url)
  await page.getByText('我已发帖',{exact:true}).waitFor()
  assert.equal(await link('原帖').count(),0)
  // Legacy watches have no draft ID. Require manual confirmation before linking.
  delete state.books.posts.value.drafts[0].published
  delete inbox.threads[0].draft_id
  await page.goto(origin+'/app/#posts')
  await page.reload()
  await button('关联已登记主帖').waitFor()
  assert.equal(await link('去 Reddit 发帖').count(),0)
  assert.equal(await link('核对主帖').getAttribute('href'),expected.url)
  await button('关联已登记主帖').click()
  await link('打开主帖').waitFor()
  assert.deepEqual(writes[2],{action:'link_post',id:'072',domain:expected.domain,url:expected.url,draft_id:id})
  assert.equal(inbox.threads.length,1)
  const readNew = button('暂存改动并读取新版')
  await readNew.waitFor()
  assert.equal(await link('去 Reddit 发帖').count(),0)
  await readNew.click()
  const sync=button('同步发帖状态到草稿')
  await sync.waitFor()
  assert.equal(await link('去 Reddit 发帖').count(),0)
  assert.equal(await link('打开主帖').getAttribute('href'),expected.url)
  const update=page.waitForResponse(r=>r.url()===origin+'/api/notebooks' && r.request().postDataJSON().action==='save')
  await sync.click()
  await update
  assert.equal(state.books.posts.value.drafts[0].published,expected.url)
  assert.equal(state.books.posts.value.drafts[0].title,'A title from another window')
  assert.equal(writes.length,3,'同步草稿不应再次注册跟踪')
  assert.deepEqual(state.posts,[])
  assert.deepEqual(errors,[])
  await page.close()
  console.log('发帖、草稿与主帖跟进回归通过，宽度 1360、768、390、320')
}
