import {createRequire} from 'node:module'
import {homedir} from 'node:os'
import {join} from 'node:path'

export function playwright() {
  const require = createRequire(import.meta.url)
  let path
  // Prefer an explicit local install. On the development Mac the runtime
  // already supplies a compatible Playwright, so a second install is optional.
  try { path = require.resolve('playwright') }
  catch {
    try { path = require.resolve(join(homedir(),'.cache/codex-runtimes/codex-primary-runtime/dependencies/node/node_modules/playwright')) }
    catch { throw Error('本机未找到 Playwright。请查看 media-bench/README.md 的依赖说明。') }
  }
  return require(path)
}

export async function openPage(browser, url, fail) {
  const local = url.protocol==='http:' && url.hostname==='127.0.0.1' && url.pathname==='/check/'
  if (!local && url.protocol!=='file:') throw Error('只允许离线文件或本机预览。')
  const context = await browser.newContext({serviceWorkers:'block',offline:!local,reducedMotion:'reduce'})
  try {
    const page = await context.newPage()
    page.setDefaultTimeout(12000)
    let boot = true
    await context.route('**/*',route=>{
      const request = route.request(), target = new URL(request.url())
      if (target.protocol==='blob:') return route.continue()
      if (boot && request.method()==='GET' && (target.href===url.href ||
          (local && url.origin===target.origin && /^\/(?:check\/|art\/|fonts\/|mark\.svg$|csv\.js$|checks\.js$)/.test(target.pathname)))) {
        return route.continue()
      }
      fail('检测到意外网络请求，已拦截。')
      return route.abort()
    })
    page.on('pageerror',()=>fail('应用发生未捕获的 JavaScript 错误。'))
    page.on('crash',()=>fail('测试页面崩溃。'))
    await page.addInitScript(()=>{
      const create = URL.createObjectURL.bind(URL), revoke = URL.revokeObjectURL.bind(URL)
      const open = new Set()
      let peak = 0, probes = 0, checked = 0
      const sliced = new WeakSet(), slice = File.prototype.slice
      File.prototype.slice = function(...args) {
        if (!sliced.has(this)) {
          sliced.add(this)
          checked++
        }
        return slice.apply(this,args)
      }
      URL.createObjectURL = blob=>{
        const uri = create(blob)
        if (blob instanceof File) {
          probes++
          open.add(uri)
          peak = Math.max(open.size,peak)
        }
        return uri
      }
      URL.revokeObjectURL = uri=>{ open.delete(uri); return revoke(uri) }
      window.mediaBenchStats = ()=>({active:open.size,peak,probes,checked})
    })
    const response = await page.goto(url.href,{waitUntil:'networkidle'})
    if (!response?.ok() || page.url()!==url.href) throw Error('无法打开目标页面。')
    boot = false
    await context.setOffline(true)
    return page
  } catch (error) {
    await context.close()
    throw error
  }
}

export async function heapSample(page) {
  const session = await page.context().newCDPSession(page)
  try {
    const {usedSize} = await session.send('Runtime.getHeapUsage')
    return Math.round(usedSize/1024/1024*100)/100
  } finally { await session.detach() }
}

export async function download(page, selector) {
  const [file] = await Promise.all([page.waitForEvent('download'),page.locator(selector).click()])
  const stream = await file.createReadStream()
  const data = []
  for await (const chunk of stream) data.push(chunk)
  return {name:file.suggestedFilename(),buffer:Buffer.concat(data)}
}
