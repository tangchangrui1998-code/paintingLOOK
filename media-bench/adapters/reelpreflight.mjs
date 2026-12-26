import {join} from 'node:path'
import {createFiles,withScratch} from '../lib/fixtures.mjs'
import {openPage,heapSample,download} from '../lib/browser.mjs'
import {addedRenders,compare,plan,reviewFixture,shot} from './reel-review.mjs'

export {plan}
export const name = 'ReelPreflight 0.2'
const input = key=>'[data-source="'+key+'"] input[type=file]'
const csv = text=>({name:'bench.csv',mimeType:'text/csv',buffer:Buffer.from(text)})
const elapsed = start=>Math.round(performance.now()-start)
const waitForFiles = page=>page.locator('#check:enabled').waitFor({state:'visible',timeout:180000})
const readOutputs = async page=>{
  await page.click('#export')
  const file = await download(page,'#save-outputs')
  await page.keyboard.press('Escape')
  return file.buffer.toString('utf8')
}

async function probes(page,run,expected,fail) {
  const stats = await page.evaluate(()=>window.mediaBenchStats())
  run.peakProbes = Math.max(run.peakProbes??0,stats.peak)
  if (stats.active) fail('文件检查完成后仍有未释放的 Blob URL。')
  if (stats.peak>4) fail('视频检查的并发数超过本版本设定的 4。')
  if (stats.probes!==expected) fail('实际读取的非空视频数量与清单不符。')
}

export async function check({browser,profile,entries,run,port}) {
  const url = port ? new URL('http://127.0.0.1:'+port+'/check/') :
    new URL('../../takepilot/public/downloads/ReelPreflight.html',import.meta.url)
  const extra = addedRenders(entries,profile.sources[0])
  const {csv:reviewed,picks} = reviewFixture(entries)
  const planText = plan(entries)
  const shots = new Set(entries.map(shot)).size
  const fail = message=>{ if (!run.errors.includes(message) && run.errors.length<12) run.errors.push(message) }
  const checkReady = async page=>{
    const ready = Number(await page.innerText('[data-group=ready] b'))
    if (ready!==picks.size) fail('报告中可交付镜头数不符合所选版本。')
  }
  await withScratch(async dir=>{
    let page
    try {
      run.stage = '准备素材'
      const files = await createFiles(join(dir,'batch'),entries,profile.assets,{temporary:true})
      const reruns = await createFiles(join(dir,'extra'),extra,profile.assets,{temporary:true})
      run.stage = '载入核对页'
      page = await openPage(browser,url,fail)
      await page.setInputFiles(input('plan'),csv(planText))
      await page.check('#measure')

      run.stage = '批量导入'
      let start = performance.now()
      await page.setInputFiles(input('outputs'),files,{timeout:60000})
      await waitForFiles(page)
      run.importMs = elapsed(start)
      run.heapMiB = await heapSample(page)
      await probes(page,run,entries.length-entries.filter(e=>e.kind==='empty').length,fail)

      run.stage = '核对交付报告'
      start = performance.now()
      await page.click('#check')
      await page.locator('#report').waitFor()
      run.checkMs = elapsed(start)
      if (Number(await page.innerText('[data-group=all] b'))!==shots ||
          Number(await page.innerText('[data-group=extra] b'))!==0 ||
          Number(await page.innerText('[data-group=ready] b'))!==0) fail('初次匹配数量不对或未审素材被自动批准。')
      if (run.invalid) {
        await page.click('#flags')
        const affected = new Set(entries.filter(e=>e.kind!=='video').map(shot)).size
        const total = Number((await page.innerText('#range')).match(/of (\d+) rows/)?.[1])
        if (total!==affected) fail('时长异常筛选命中的镜头数不符。')
        await page.click('#reset-filter')
      } else if (await page.isVisible('#flags')) fail('无异常批次出现时长提醒。')
      const raw = compare(await readOutputs(page),entries)
      run.matched = raw.matched
      run.unexpected = raw.unexpected
      raw.failures.forEach(fail)

      // This second phase injects explicit fixture decisions through the UI.
      // Never let the app generate its own expected results.
      run.stage = '导入审阅与选片'
      await page.click('#back')
      await page.setInputFiles(input('outputs'),csv(reviewed))
      await waitForFiles(page)
      await page.click('#check')
      await checkReady(page)
      const saved = await download(page,'#save-project')
      await page.context().close()
      page = null
      run.stage = '在新会话恢复'
      page = await openPage(browser,url,fail)
      start = performance.now()
      await page.setInputFiles('#project-file',{...saved,mimeType:'application/json'})
      await page.locator('#report').waitFor()
      run.restoreMs = elapsed(start)
      await checkReady(page)
      const restored = compare(await readOutputs(page),entries,picks)
      restored.failures.forEach(fail)
      run.expectedPicks = picks.size
      if (restored.keptPicks!==picks.size) fail('从项目恢复时发生选片丢失。')

      if (entries.length===5000) {
        run.stage = '核对满额时的拒绝与回退'
        await page.click('#add-renders')
        await page.setInputFiles('#render-files',csv('filename\nS0001_T05.mp4'))
        const error = page.locator('#append .error:visible')
        await error.waitFor()
        run.overflowBlocked = /5,000/.test(await error.innerText()) && await page.isDisabled('#merge-renders')
        if (!run.overflowBlocked) fail('5001 个文件的追加没有被明确拒绝。')
        await page.keyboard.press('Escape')
        const unchanged = compare(await readOutputs(page),entries,picks)
        if (unchanged.failures.length) fail('超限追加影响了原记录。')
      }

      run.stage = '新旧素材合并'
      await page.click('#add-renders')
      await page.check('#measure-new')
      start = performance.now()
      await page.setInputFiles('#render-files',[...files,...reruns],{timeout:60000})
      await page.click('#merge-renders',{timeout:60000})
      await page.locator('#append').waitFor({state:'hidden'})
      run.appendMs = elapsed(start)
      await probes(page,run,extra.length,fail)
      await checkReady(page)
      if (extra.length) {
        await page.click('#changes')
        const changed = await page.locator('button.row .id').allTextContents()
        if (changed.join()!==extra.map(shot).join()) fail('新增镜头筛选不符。')
      }
      const final = compare(await readOutputs(page),entries,picks,extra)
      run.keptPicks = final.keptPicks
      run.newFiles = final.newFiles
      final.failures.forEach(fail)
      if (final.keptPicks!==picks.size) fail('追加文件后原选片发生变化。')
      delete run.stage
    } finally {
      if (page) await page.context().close()
    }
  })
}
