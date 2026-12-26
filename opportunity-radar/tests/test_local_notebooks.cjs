// Browser → guarded HTTP handler → temporary SQLite, including migration and readback in a new profile.
const assert = require('node:assert/strict')
const {spawn} = require('node:child_process')
const {once} = require('node:events')
const {createInterface} = require('node:readline')
const {chromium} = require('playwright')

;(async()=>{
  const service=spawn('python3',['-B','-m','tests.test_workflow','--browser'],{stdio:['ignore','pipe','inherit']})
  let browser
  try {
    const lines=createInterface({input:service.stdout})
    const [url]=await Promise.race([once(lines,'line'),once(service,'exit').then(()=>{throw Error('fixture unavailable')})])
    assert.match(url,/^http:\/\/127\.0\.0\.1:\d+\/app\/#review$/)
    const origin=new URL(url).origin
    const errors=[]
    browser=await chromium.launch({args:['--disable-background-networking']})
    async function profile(){
      const page=await browser.newPage({serviceWorkers:'block'})
      page.setDefaultTimeout(5500)
      page.on('pageerror',e=>errors.push(e.message))
      await page.route('**/*',route=>{
        const target=new URL(route.request().url())
        if(target.origin===origin && !['/api/run','/refresh'].includes(target.pathname))return route.continue()
        errors.push('nonlocal request or job')
        return route.abort()
      })
      return page
    }
    const first=await profile()
    await first.addInitScript(()=>{
      localStorage.setItem('radar.v1.experiments',JSON.stringify([
        {name:'Fixture',domain:'视频与剪辑',phase:'待调查',url:'https://example.org/fixture'}]))
      localStorage.setItem('radar.reelpreflight.interviews.v1',JSON.stringify([{id:1,note:'synthetic'}]))
    })
    await first.goto(origin+'/app/#experiments')
    await first.getByText(/已将 2 类浏览器记录迁入/).waitFor()
    const saved=first.waitForResponse(r=>r.url().endsWith('/api/notebooks') && r.request().postDataJSON().action==='save')
    await first.getByLabel('验证动作',{exact:true}).fill('offline test')
    assert.equal((await saved).status(),200)

    const button=(page,name)=>page.getByRole('button',{name,exact:true})
    const savePlan=async (page,action)=>{
      const write=page.waitForResponse(r=>r.url()===origin+'/api/notebooks' &&
        r.request().postDataJSON().changes?.experiments)
      await button(page,action).click()
      assert.equal((await write).status(),200)
    }
    await button(first,'设置验证计划').click()
    await first.getByLabel('验证指标',{exact:true}).selectOption('实际试用人数')
    await first.getByLabel('目标数量').fill('4')
    await first.getByLabel('计划复盘日期').fill('2001-01-01')
    await savePlan(first,'保存计划')
    await button(first,'记录进展').click()
    await first.getByLabel('当日新增实际试用人数').fill('2')
    await savePlan(first,'保存进展')
    async function saveMonitor(page,name,status) {
      await page.getByLabel('监测名称').fill(name)
      const write=page.waitForResponse(r=>r.url()===origin+'/api/notebooks' &&
        r.request().postDataJSON().changes?.monitors)
      await button(page,'保存监测').click()
      assert.equal((await write).status(),status)
    }
    await first.goto(origin+'/app/#monitor')
    await button(first,'新建监测').click()
    await first.getByLabel('包含关键词').fill('fixture keyword')
    await first.getByLabel('排除关键词').fill('skip fixture')
    await first.getByLabel('近 30 天预览').getByText('匹配 0 条',{exact:true}).waitFor()
    await saveMonitor(first,'测试监测',200)

    const second=await profile()
    await second.goto(origin+'/app/#digest')
    const reminder=second.locator('.digest aside').getByRole('button',{name:/Fixture/})
    assert.match(await reminder.innerText(),/实际试用人数 · 50%/)
    await reminder.click()
    assert.equal(await second.getByLabel('验证动作',{exact:true}).inputValue(),'offline test')
    await button(second,'填写复盘').click()
    await second.getByLabel('复盘结论',{exact:true}).selectOption('调整方案')
    await second.getByLabel('复盘依据').fill('synthetic review')
    await savePlan(second,'保存复盘')
    await second.goto(origin+'/app/#digest')
    await second.reload()
    await second.getByText('到期复盘 · 0').waitFor()
    assert.equal(await reminder.count(),0)
    await second.goto(origin+'/app/#runs')
    await second.getByRole('region',{name:'采集健康检查'}).waitFor()
    assert.equal(await second.evaluate(()=>localStorage.getItem('radar.v1.experiments')),null)
    await second.goto(origin+'/app/#validation')
    await second.locator('.eg-row summary').filter({hasText:'synthetic'}).click()
    assert.equal(await second.getByLabel('访谈笔记').inputValue(),'synthetic')

    // Both windows see revision 1. A stale edit must leave the first writer's rule intact.
    await second.goto(origin+'/app/#monitor')
    await second.getByRole('heading',{name:'测试监测',exact:true}).waitFor()
    await button(second,'编辑规则').click()
    assert.equal(await second.getByLabel('包含关键词').inputValue(),'fixture keyword')
    assert.equal(await second.getByLabel('排除关键词').inputValue(),'skip fixture')
    await button(first,'编辑规则').click()
    await saveMonitor(first,'已保存的新版监测',200)
    await saveMonitor(second,'过期修改',409)
    await second.getByText(/需求监测.*其他窗口已修改/).waitFor()
    assert.ok(await button(second,'编辑规则').isDisabled())
    await button(second,'暂存改动并读取新版').click()
    await second.getByRole('heading',{name:'已保存的新版监测',exact:true}).waitFor()
    await button(second,'导出中断的改动').waitFor()

    // The independent public rule file lives only in the disposable server's
    // data directory. Reading and previewing must never copy private filters.
    const qDomain='文档与数据'
    async function queries(page,action,control) {
      const pending=page.waitForResponse(r=>r.url()===origin+'/api/settings/queries' &&
        r.request().postDataJSON().action===action)
      if (action==='save'||action==='reset') page.once('dialog',d=>d.accept())
      await control.click()
      const reply=await pending
      assert.equal(reply.status(),200,'public queries '+action)
      assert.doesNotMatch(reply.request().postData(),/fixture keyword|skip fixture|已保存的新版监测/)
      return reply.json()
    }
    async function openQueries(page) {
      await page.goto(origin+'/app/#settings')
      const data=await queries(page,'read',page.locator('summary').filter({hasText:'公开采集规则'}))
      assert.equal(data.invalid,false)
      await page.getByLabel('配置领域',{exact:true}).selectOption(qDomain)
      return data
    }
    const baseline=await openQueries(first)
    await first.getByLabel('GitHub 公开仓库',{exact:true}).fill('example/ledger')
    await first.getByLabel('GitHub 议题词',{exact:true}).fill('pdf markup')
    await first.getByLabel('Hacker News 检索词',{exact:true}).fill('shared ledger')
    const preview=await queries(first,'preview',button(first,'预览公开请求'))
    assert.equal(preview.version,baseline.version)
    assert.deepEqual(preview.rules,baseline.rules)
    assert.match(preview.preview.github,/repo:example\/ledger .*pdf markup/)
    assert.deepEqual(preview.preview.hn,['shared ledger'])
    const committed=await queries(first,'save',button(first,'保存本领域规则'))
    assert.notEqual(committed.version,baseline.version)
    assert.deepEqual((await openQueries(second)).rules,committed.rules)
    assert.equal(await second.getByLabel('GitHub 议题词',{exact:true}).inputValue(),'pdf markup')
    const reset=await queries(second,'reset',button(second,'恢复本领域默认'))
    assert.deepEqual(reset.rules,baseline.rules)

    // The test service has a preloaded, synthetic Shotcut topic. Toggling the
    // feed only changes settings and must leave that topic available for review.
    const forum=page=>page.getByRole('checkbox',{name:'Shotcut',exact:true})
    const expand=page=>page.locator('summary').filter({hasText:'海外社区 RSS'}).click()
    async function saveSources(page, expected) {
      const response=page.waitForResponse(r=>r.url()===origin+'/api/settings/collection' &&
        r.request().method()==='POST')
      await button(page,'保存采集设置').click()
      const reply=await response
      assert.equal(reply.status(),200)
      assert.deepEqual((await reply.json()).sources,expected)
      assert.doesNotMatch(reply.request().postData(),/fixture keyword|skip fixture|shared ledger/)
    }
    await expand(first)
    assert.equal(await forum(first).isChecked(),false)
    await forum(first).check()
    await saveSources(first,['GitHub','Shotcut'])
    await second.reload()
    await expand(second)
    assert.ok(await forum(second).isChecked())
    await second.goto(origin+'/app/#runs')
    const card=second.getByRole('article',{name:'Shotcut',exact:true})
    await card.getByText('采样受限').waitFor()
    await card.getByRole('link',{name:/Shotcut 原始记录/}).click()
    await second.getByText('Synthetic subtitle export issue',{exact:true}).waitFor()
    assert.equal(await second.getByLabel('数据来源',{exact:true}).inputValue(),'Shotcut')
    await forum(first).uncheck()
    await saveSources(first,['GitHub'])
    await second.goto(origin+'/app/#runs')
    await card.getByText('未启用').waitFor()
    const result=await second.evaluate(()=>fetch('/api/observations?source=Shotcut').then(r=>r.json()))
    assert.equal(result.total,1)
    assert.equal(result.items[0].ai_status,'excluded')
    assert.deepEqual(errors,[])
    console.log('真实工作台接口、临时 SQLite、跨窗口复盘、健康检查、监测冲突、公开查询与社区开关回读通过')
  }finally{
    if(browser)await browser.close()
    if(service.exitCode===null) {
      const done=once(service,'exit')
      service.kill('SIGINT')
      await done
    }
  }
})().catch(err=>{console.error(err);process.exitCode=1})
