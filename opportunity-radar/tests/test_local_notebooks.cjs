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
    const second=await profile()
    await second.goto(origin+'/app/#experiments')
    assert.equal(await second.getByLabel('验证动作',{exact:true}).inputValue(),'offline test')
    assert.equal(await second.evaluate(()=>localStorage.getItem('radar.v1.experiments')),null)
    await second.goto(origin+'/app/#validation')
    await second.locator('.eg-row summary').filter({hasText:'synthetic'}).click()
    assert.equal(await second.getByLabel('访谈笔记').inputValue(),'synthetic')
    assert.deepEqual(errors,[])
    console.log('真实工作台接口、临时 SQLite、两个独立浏览器环境读写通过')
  }finally{
    if(browser)await browser.close()
    if(service.exitCode===null) {
      const done=once(service,'exit')
      service.kill('SIGINT')
      await done
    }
  }
})().catch(err=>{console.error(err);process.exitCode=1})
