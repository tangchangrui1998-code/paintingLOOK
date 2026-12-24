// Offline workspace routes, isolated browser contexts, no access to the live database.
const assert = require('node:assert/strict')
const fs = require('node:fs')

module.exports = async function checkBooks(browser,{origin,mock}) {
  const {state,routeHandler,errors,workspace}=mock()
  state.workspaceReads=1
  workspace.ideas.push({name:'A',stage:'待调查',topic:'示例',target:'',risk:'',test:'',stop:'',links:[]})
  const open=async (tab='experiments',seed=null)=>{
    const page=await browser.newPage({offline:true, serviceWorkers:'block',viewport:{width:390,height:860}})
    page.setDefaultTimeout(5000)
    page.on('pageerror', error=>errors.push(error.message))
    await page.route('**/*',routeHandler)
    if(seed) await page.addInitScript(keys=>{
      for(const [key,value] of Object.entries(keys)) localStorage.setItem(key,value)
    },seed)
    await page.goto(origin+'/app/#'+tab)
    await page.locator('.shell').waitFor()
    return page
  }
  const exp = {name:'假设 A',phase:'验证中',url:'https://example.org/1',trial:'旧版动作',domain:'视频与剪辑'}
  const legacyKey='radar.v1.experiments'
  const old=JSON.stringify([exp,{...exp,name:'假设 B',domain:'文档与数据'}])
  const page=await open('experiments',{
    [legacyKey]:old,
    'radar.v1.ideas': JSON.stringify({A:{note:'访谈',stage:'先核实'}}),
    'radar.reelpreflight.interviews.v1':JSON.stringify([{id:1,note:'虚构案例'}]),
    'radar.posts.v1':'{',
    'other':'must-not-export',
  })
  await page.getByText(/已将 3 类浏览器记录迁入/).waitFor()
  assert.equal(state.books.posts,undefined)
  assert.equal(state.books.experiments.value.length,2)
  assert.equal(new Set(state.books.experiments.value.map(r=>r.id)).size,2)
  assert.equal(await page.evaluate(k=>localStorage.getItem(k),legacyKey), old)
  assert.equal(await page.evaluate(()=>localStorage.getItem('radar.posts.v1')), '{')
  const second=await open()
  const trial=p=>p.getByLabel('验证动作',{exact:true})
  assert.equal(await trial(second).inputValue(),'旧版动作')
  const committed=p=>p.waitForResponse(r=>r.url().endsWith('/api/notebooks') &&
    r.request().postDataJSON().action==='save' && r.status()===200)
  await Promise.all([committed(page),trial(page).fill('来自第一个窗口')])
  await trial(second).fill('过期版本')
  await second.getByText('导出未保存的类别').waitFor()
  assert.equal(state.books.experiments.value[0].trial,'来自第一个窗口')
  const download=async (p,name)=>{
    const [file]=await Promise.all([p.waitForEvent('download'),p.getByRole('button',{name,exact:true}).click()])
    return JSON.parse(fs.readFileSync(await file.path(),'utf8'))
  }
  const pending=await download(second,'导出未保存的类别')
  assert.equal(pending.books.experiments[0].trial,'过期版本')
  // A stale experiment must not block an unrelated interview.
  assert.equal(await second.getByText('重试保存').count(),0)
  await second.goto(origin+'/app/#validation')
  await second.locator('.eg-row summary').filter({hasText:'虚构案例'}).click()
  await Promise.all([committed(second),second.getByLabel('访谈笔记').fill('独立记录')])
  assert.equal(state.books.interviews.value[0].note,'独立记录')
  await second.getByText('暂存改动并读取新版').click()
  await second.getByText('导出中断的改动').waitFor()
  await second.goto(origin+'/app/#experiments')
  assert.equal(await trial(second).inputValue(),'来自第一个窗口')
  const interrupted=await download(second,'导出中断的改动')
  assert.equal(interrupted.books.experiments[0].trial,'过期版本')
  assert.equal(interrupted.books.interviews,undefined)
  await second.close()
  await page.reload()
  assert.equal(await trial(page).inputValue(),'来自第一个窗口')
  state.failBooks=true
  await trial(page).fill('模拟断线')
  await page.getByText('重试保存').waitFor()
  assert.equal(state.books.experiments.value[0].trial,'来自第一个窗口')
  assert.equal(await page.getByText('已保存至本机',{exact:true}).count(),0)
  state.failBooks=false
  await Promise.all([committed(page),page.getByText('重试保存').click()])
  assert.equal(state.books.experiments.value[0].trial,'模拟断线')
  // Legacy stage names are legitimate strings. Changing only the stage must
  // preserve the original note, including when read back from the server.
  await page.goto(origin+'/app/#ideas')
  const stage=page.getByLabel('A 阶段',{exact:true})
  assert.equal(await stage.inputValue(),'先核实')
  assert.equal(await page.getByLabel('A 笔记').inputValue(),'访谈')
  await Promise.all([committed(page),stage.selectOption('值得验证')])
  assert.deepEqual(state.books.ideas.value.A,{stage:'值得验证',note:'访谈'})
  await page.reload()
  assert.equal(await page.getByLabel('A 笔记').inputValue(),'访谈')
  await page.locator('.domain-chooser select').selectOption('视频与剪辑')
  await page.goto(origin+'/app/#settings')
  const backup=await download(page,'导出全部笔记')
  assert.equal(backup.books.experiments.length,2)
  assert.equal(backup.books.interviews[0].note,'独立记录')
  assert.ok(!JSON.stringify(backup).includes('must-not-export'))
  const upload=data=>page.getByLabel('笔记备份文件').setInputFiles({
    name:'example.json',mimeType:'application/json',buffer:Buffer.from(JSON.stringify(data))})
  await upload({...backup,books:{...backup.books,posts:{drafts:1}}})
  await page.getByText(/发帖草稿格式有误/).waitFor()
  assert.equal(await page.getByText('恢复选中类别').count(),0)
  // Never commit a restore and then ask about discarding an open review.
  await page.goto(origin+'/app/#review')
  await page.locator('.observation').first().click()
  await page.getByLabel('审阅笔记').fill('尚未保存的审阅')
  await page.goto(origin+'/app/#settings')
  await upload([{...exp,trial:'不能提前覆盖'}])
  await page.getByText('恢复选中类别').click()
  await page.getByText(/处理未保存的审阅草稿/).waitFor()
  assert.equal(state.books.experiments.value[0].trial,'模拟断线')
  await page.goto(origin+'/app/#review')
  assert.equal(await page.getByLabel('审阅笔记').inputValue(),'尚未保存的审阅')
  await page.getByText('撤销更改').click()
  await page.goto(origin+'/app/#settings')
  await upload([{...exp,trial:'从旧文件恢复'}])
  const accept=async ()=>{
    page.once('dialog',d=>d.accept())
    await Promise.all([page.waitForEvent('load'),page.getByText('恢复选中类别').click()])
    await page.getByText('导出全部笔记').waitFor()
  }
  await accept()
  assert.equal(state.books.experiments.value.length,1)
  assert.equal(state.books.experiments.value[0].trial,'从旧文件恢复')
  assert.equal(state.books.interviews.value[0].note,'独立记录')
  await page.getByRole('button',{name:'上次恢复前的副本'}).click()
  await accept()
  assert.deepEqual(state.books.experiments.value,backup.books.experiments)
  assert.ok(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth))
  await page.close()
  assert.deepEqual(errors,[])
  console.log('笔记迁移、跨浏览器读写、分组冲突与暂存、旧阶段保留笔记、未保存审阅阻止恢复、失败重试、全领域导出、恢复与撤销通过')
}
