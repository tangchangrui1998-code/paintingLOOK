// Offline. This fixture accepts public query rules only on the guarded local endpoint.
const assert = require('node:assert/strict')

module.exports = async function publicQueries(browser,{mock,origin}) {
  for (const width of [1280,320]) {
    const {state,routeHandler,errors} = mock()
    const page = await browser.newPage({offline:true,serviceWorkers:'block',viewport:{width,height:800}})
    page.setDefaultTimeout(5500)
    page.on('pageerror',err=>errors.push(err.message))
    const video = '视频与剪辑', docs = '文档与数据'
    const defaults = [
      {domain:video,repos:['org/editor'],issue:'video',comments:['video','clips','movies']},
      {domain:docs,repos:['org/docs'],issue:'pdf',comments:['spreadsheet']},
    ]
    let rules = defaults.slice()
    const requests = []
    let revision = 0, offline = true, invalid = false
    const current = () => ({version:String(revision),defaults,rules,invalid})
    await page.route('**/*', route=>{
      const request = route.request()
      if (request.url() !== origin+'/api/settings/queries') return routeHandler(route)
      assert.equal(request.method(),'POST')
      assert.equal(request.headers()['x-radar'],'collect')
      const body = request.postDataJSON()
      requests.push(body)
      const json = (json,status=200)=>route.fulfill({json,status})
      if (offline) return json({error:'模拟暂不可用'},503)
      if (body.action==='read') {
        assert.deepEqual(body,{action:'read'})
        return json(current())
      }
      if (body.version!==String(revision)) return json({error:'版本冲突，请重新读取。'},409)
      if (body.action==='preview') {
        const {repos,issue,comments} = body.rule
        if (issue.includes(':')) return json({error:'模拟检索词错误'},400)
        return json({...current(),preview:{github:'is:issue repo:'+repos.join(' repo:')+' '+issue,
          hn:comments,limit:100}})
      }
      if (body.action==='save') rules = rules.map(row=>row.domain===body.rule.domain ? body.rule : row)
      else if (body.action==='reset') rules = rules.map((row,i)=>row.domain===body.domain ? defaults[i] : row)
      else {
        assert.equal(body.action,'repair')
        invalid = false
        rules = defaults.slice()
      }
      revision++
      return json(current())
    })
    const panel = page.getByRole('region',{name:'编辑公开采集规则'})
    const open = page.locator('summary').filter({hasText:'公开采集规则'})
    const field = name=>panel.getByLabel(name,{exact:true})
    const button = name=>panel.getByRole('button',{name,exact:true})
    const fit = async () => assert.ok(await page.evaluate(()=>document.body.scrollWidth<=innerWidth),
      '公开查询横向溢出 '+width)
    const messages = []
    let allow = false
    page.on('dialog',dialog=>{
      messages.push(dialog.message())
      return allow ? dialog.accept() : dialog.dismiss()
    })
    try {
      await page.goto(origin+'/app/#settings')
      await page.getByRole('button',{name:'保存采集设置',exact:true}).waitFor()
      assert.deepEqual(requests,[])
      await open.click()
      await panel.getByText('模拟暂不可用').waitFor()
      offline = false
      await button('重新读取规则').click()
      assert.equal(await field('配置领域').inputValue(),video)
      const repos = field('GitHub 公开仓库')
      const term = field('GitHub 议题词')
      const comments = field('Hacker News 检索词')
      assert.equal(await term.inputValue(),'video')
      await repos.fill('https://example.invalid')
      assert.ok(await button('预览公开请求').isDisabled())
      await repos.fill('custom/studio，custom/other')
      await comments.fill('render queue\nnew project')
      await term.fill('org:bad')
      await button('预览公开请求').click()
      await panel.getByText('模拟检索词错误').waitFor()
      await term.fill('batch editor')
      const rule = {domain:video,repos:['custom/studio','custom/other'],issue:'batch editor',comments:['render queue','new project']}
      await button('预览公开请求').click()
      await panel.getByText(/is:issue repo:custom\/studio repo:custom\/other/).waitFor()
      assert.deepEqual(requests.at(-1),{action:'preview',version:'0',rule})
      assert.equal(revision,0)
      await fit()
      await term.fill('weekly edit')
      assert.equal(await panel.getByText(/请求预览/).count(),0)
      await field('配置领域').selectOption(docs)
      assert.equal(await field('配置领域').inputValue(),video)
      assert.match(messages.at(-1),/丢弃/)
      await open.click()
      await open.click()
      assert.equal(await term.inputValue(),'weekly edit')
      assert.equal(requests.filter(x=>x.action==='read').length,2)
      await button('保存本领域规则').click()
      assert.match(messages.at(-1),/weekly edit/)
      assert.match(messages.at(-1),/Algolia/)
      assert.equal(requests.filter(x=>x.action==='save').length,0)
      allow = true
      revision++
      rules[0] = {...defaults[0],issue:'remote edit'}
      await button('保存本领域规则').click()
      await panel.getByText(/版本冲突/).waitFor()
      assert.ok(await button('保存本领域规则').isDisabled())
      await button('重新读取规则').click()
      await panel.getByText(/remote edit/).waitFor()
      assert.equal(await term.inputValue(),'weekly edit')
      await button('保存本领域规则').click()
      await panel.getByText(/已保存本领域规则/).waitFor()
      assert.deepEqual(requests.at(-1),{action:'save',version:'1',rule:{...rule,issue:'weekly edit'}})
      await panel.getByText('系统默认').waitFor()
      await fit()
      await field('配置领域').selectOption(docs)
      assert.equal(await term.inputValue(),'pdf')
      await comments.fill('first,second')
      assert.ok(await button('保存本领域规则').isDisabled())
      await button('放弃修改').click()
      assert.equal(await comments.inputValue(),'spreadsheet')
      await field('配置领域').selectOption(video)
      await button('恢复本领域默认').click()
      await panel.getByText('已恢复本领域默认规则。').waitFor()
      assert.deepEqual(requests.at(-1),{action:'reset',version:'2',domain:video})
      assert.deepEqual(rules,defaults)
      assert.equal(await term.inputValue(),'video')
      invalid = true
      await page.reload()
      await open.click()
      await panel.getByText(/本机规则损坏/).waitFor()
      assert.equal(await term.count(),0)
      allow = false
      await button('恢复全部默认规则').click()
      assert.equal(requests.at(-1).action,'read')
      allow = true
      await button('恢复全部默认规则').click()
      await panel.getByText('已恢复全部领域的默认规则。').waitFor()
      assert.deepEqual(requests.at(-1),{action:'repair',version:'3'})
      assert.deepEqual(state.posts.filter(p=>p.pathname!=='/api/settings/model'||p.body.action!=='read'),[])
      assert.equal(state.workspaceReads,0)
      assert.ok(!await page.evaluate(()=>JSON.stringify([localStorage,sessionStorage]).includes('weekly edit')))
      assert.deepEqual(errors,[])
    } finally {
      await page.close()
    }
  }
  console.log('公开采集规则按需读取、请求预览、确认、冲突、回退与配置修复通过')
}
