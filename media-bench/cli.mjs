import {mkdir,mkdtemp,writeFile} from 'node:fs/promises'
import {join} from 'node:path'
import {options} from './lib/options.mjs'
import {makeDataset} from './lib/dataset.mjs'
import {loadProfile,createFiles,checkBudget} from './lib/fixtures.mjs'
import {playwright} from './lib/browser.mjs'
import {renderReport} from './lib/report.mjs'
import * as adapter from './adapters/reelpreflight.mjs'

const help = [
  'MediaBench · 本机视频批量回归',
  'node cli.mjs run       默认测试离线版 100 个文件',
  'node cli.mjs generate  生成独立的测试文件和标准答案，默认 20 个文件',
  '  --sizes 100,500,1000  每批 1–5000 个文件，最多 10 组',
  '  --bad-percent 5       每组模拟的异常百分比，整数 0–100',
  '  --seed 42             用固定随机种子复现实验',
  '  --sources 文件名       自有母片和预期时长的本地 JSON 清单',
  '  --port 8793           仅 run，改测 127.0.0.1 上的网页'
].join('\n')
const save = (dir,name,value)=>writeFile(join(dir,name),typeof value==='string'?value:JSON.stringify(value,null,2)+'\n',{mode:0o600})

async function main(args) {
  if (args.includes('--help')) return console.log(help)
  const config = options(args)
  const {seed,badPercent,cmd,port,sizes} = config
  const profile = await loadProfile(config.profile)
  const batches = sizes.map(count=>makeDataset({count,seed,badPercent,sources:profile.sources}))
  if (cmd==='generate') checkBudget(batches.flatMap(b=>b.entries),profile.assets,false)
  const root = join(import.meta.dirname,'output')
  await mkdir(root,{recursive:true,mode:0o700})
  const createdAt = new Date().toISOString()
  const dir = await mkdtemp(join(root,cmd+'-'+createdAt.slice(0,19).replaceAll(':','-')+'-'))
  console.log('本次输出',dir)
  const data = {version:1,createdAt,adapter:adapter.name,target:port?'local':'offline',
    platform:process.platform+' '+process.arch,seed,badPercent,sources:profile.sources,runs:[]}
  let browser
  try {
    if (cmd==='run') {
      browser = await playwright().chromium.launch({args:['--disable-background-networking']})
      data.browser = 'Chromium '+browser.version()
    }
    for (const dataset of batches) {
      const {entries} = dataset
      const count = entries.length
      const batchDir = join(dir,String(count))
      await mkdir(batchDir,{mode:0o700})
      await save(batchDir,'expected.json',{...dataset,sources:profile.sources})
      await save(batchDir,'shot-list.csv',adapter.plan(entries)+'\n')
      const invalid = entries.filter(f=>f.kind!=='video').length
      console.log('批量核对',count,'个文件，含',invalid,'个异常')
      if (cmd==='generate') {
        await createFiles(join(batchDir,'media'),entries,profile.assets)
        continue
      }
      const run = {count,invalid,passed:false,errors:[]}
      data.runs.push(run)
      try {
        await adapter.check({browser,profile,entries,run,port})
        run.passed = !run.errors.length
      } catch (error) {
        run.errors.push((run.stage||'执行')+'未完成。'+(error.name==='TimeoutError'?'等待页面超时。':'请检查本机预览、浏览器及测试素材。'))
        console.error(error.message.split('\n')[0].slice(0,200))
      }
      if (!run.passed) process.exitCode = 1
      console.log(run)
      await save(dir,'results.json',data)
      await save(dir,'report.html',renderReport(data))
    }
    if (browser) console.log('报告',join(dir,'report.html'))
  } finally { await browser?.close() }
}

main(process.argv.slice(2)).catch(error=>{
  console.error(error.message)
  process.exitCode = 1
})
