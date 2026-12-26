// Run the built UI with a deterministic local catalog and offline notebooks.
const assert = require('node:assert/strict')
const fs = require('node:fs/promises')

module.exports = async function digest(browser, {mock, origin, date}) {
  for (const width of [1280, 768, 320]) {
    const {state,routeHandler,errors} = mock()
    const video = '视频与剪辑', docs = '文档与数据'
    const page = await browser.newPage({offline:true,serviceWorkers:'block',viewport:{width,height:840}})
    page.setDefaultTimeout(5000)
    page.on('pageerror',err=>errors.push(err.message))
    const plan = {due:date,metric:'有效访谈人数',target:4,entries:[{date,count:1,note:'PRIVATE_ENTRY'}]}
    const exp = {id:'exp',name:'PRIVATE_EXP',phase:'验证中',url:'https://example.org/exp',domain:video,plan}
    state.books.experiments = {revision:1,value:[exp,
      {...exp,id:'done',name:'PRIVATE_DONE',plan:{...plan,review:{date,decision:'停止验证',note:'PRIVATE_REVIEW'}}}]}
    const evidence = {}
    const group = (i,previous,domain=video) => {
      const ids = [2*i-1,2*i]
      for (const id of ids) {
        evidence[id] = {...state.item,observation:id,domain,stage:'pending',date,summary:'',alternative:id===2?'当前用表格':'',
          ...(id===1?{}:{title:'示例 '+id,identity:'fixture-'+id,fingerprint:'hash-'+id,url:state.item.url+'?id='+id}),
          source:id===4?'Hacker News':'GitHub',payment:id===1?'expense':''}
      }
      return {domain,key:domain+'/item-'+i,title:'主题 '+i,score:50-i,previous,domain_total:24,
        previous_domain_total:previous===null?0:20,ids,next_step:'建议追问 '+i,caveat:'要核实',factors:[]}
    }
    const groups = [group(1,1),group(2,2),group(3,0),group(4,3),group(5,6),group(6,null,docs)]
    evidence[20] = {...evidence[1],observation:20,fingerprint:'hash-20',url:'javascript:alert(1)',title:'PRIVATE_RAW',payment:'intent',source:'Reddit'}
    evidence[21] = {...evidence[1],observation:21,fingerprint:'hash-21',url:'https://example.org/21',title:'模型初筛记录',payment:'reported'}
    const readings = []
    let fail = false
    await page.route('**/*',route=>{
      const request = route.request()
      const url = new URL(request.url())
      if (url.origin!==origin || url.pathname!=='/api/overview') return routeHandler(route)
      assert.equal(request.method(),'GET')
      const days = Number(url.searchParams.get('days'))
      const domain = url.searchParams.get('domain')
      readings.push([days,domain])
      if (fail) return route.fulfill({status:503,json:{error:'暂时无法生成'}})
      const empty = days===7
      const current = empty ? [] : groups.filter(row=>domain==='all'||domain===row.domain)
      const payment_ids = empty || domain===docs ? [] : [1,20,21]
      return route.fulfill({json:{domain,days,groups:current,evidence:empty?{}:evidence,payment_ids,
        total:empty?0:42,pending:0,start:'2026-11-14',end:date,previous_start:'2026-10-15',
        previous_end:'2026-11-13',daily:[],sources:{}}})
    })
    const button = name => page.getByRole('button',{name,exact:true})
    const field = name => page.getByLabel(name,{exact:true})
    const heading = name => page.getByRole('heading',{name,exact:true})
    const fit = async () => assert.ok(await page.evaluate(()=>document.body.scrollWidth<=innerWidth),'overflow '+width)
    const tab = name => page.locator('.subnav').getByRole('link',{name,exact:true})
    await page.goto(origin+'/app/#digest')
    const picks = page.locator('.shortlist article h3 button')
    await picks.nth(4).waitFor()
    assert.deepEqual(await picks.allTextContents(),['主题 1','主题 2','主题 3','主题 6','主题 4'])
    await page.getByText('上期无样本').waitFor()
    await fit()
    const due = page.locator('.digest aside').getByRole('button',{name:/PRIVATE_EXP/})
    assert.match(await due.innerText(),/25%/)
    assert.equal(await page.getByText('PRIVATE_DONE').count(),0)
    const download = page.waitForEvent('download')
    await button('导出速报').click()
    const file = await download
    assert.match(file.suggestedFilename(),/30天\.txt$/)
    const text = await fs.readFile(await file.path(),'utf8')
    assert.match(text,/主题 6/)
    assert.match(text,/https:\/\/example\.org\/21/)
    assert.doesNotMatch(text,/PRIVATE|javascript:|当前用表格|主题 5/)
    await due.click()
    await page.getByText('完成率 25%').waitFor()
    await page.goBack()
    await picks.nth(3).click()
    await heading('主题 6').waitFor()
    await page.locator('.periods').getByText('上期无样本').waitFor()
    await page.getByText('12 条代表证据',{exact:true}).waitFor()
    await button('跨来源').click()
    await heading('主题 2').waitFor()
    await button('样本增加').click()
    await field('主题排序').selectOption('change')
    await heading('主题 3').waitFor()
    await page.locator('.periods').getByText('比上期多 2 条').waitFor()
    await button('有费用').click()
    await heading('主题 1').waitFor()
    await field('搜索主题和证据').fill('当前用表格')
    await page.locator('.record').getByText(/当前用表格/).waitFor()
    await fit()
    await tab('费用线索').click()
    const rows = page.locator('.payments article')
    await rows.nth(2).waitFor()
    await button('愿考虑付费 · 1').click()
    assert.equal(await rows.count(),1)
    assert.equal(await rows.locator('a').count(),0)
    await field('费用线索来源').selectOption('GitHub')
    await heading('没有符合筛选的费用线索').waitFor()
    await button('清除筛选').click()
    await button('自述支出待核实 · 1').click()
    assert.equal(await rows.count(),1)
    await button('全部').click()
    await fit()
    await button('查看关联主题').click()
    await heading('主题 1').waitFor()
    assert.equal(await field('搜索主题和证据').inputValue(),'')
    await tab('费用线索').click()
    await button('审阅').first().click()
    await heading(state.item.title).waitFor()
    await page.goBack()
    await tab('商机速报').click()
    await field('浏览与手动采集的所属领域').selectOption(docs)
    await button('主题 6').waitFor()
    assert.equal(await picks.count(),1)
    assert.equal(await due.count(),0)
    await button('近 7 天').click()
    await heading('本期没有重复主题').waitFor()
    assert.equal(await button('导出速报').isDisabled(),true)
    assert.deepEqual(readings.at(-1),[7,docs])
    fail = true
    await button('近 90 天').click()
    await button('重试').waitFor()
    assert.equal(await picks.count(),0)
    fail = false
    await button('重试').click()
    await button('主题 6').waitFor()
    assert.deepEqual(state.posts,[])
    assert.deepEqual(errors,[])
    await page.close()
  }
  console.log('速报筛选和导出、样本对照、费用分级、复盘跳转和隐私范围通过')
}
