import {test} from 'node:test'
import assert from 'node:assert/strict'
import {createHash} from 'node:crypto'
import {renderReport} from '../lib/report.mjs'

const run = {count:100,invalid:5,matched:100,unexpected:0,importMs:1234.5,checkMs:9,
  restoreMs:30,appendMs:12,keptPicks:3,newFiles:1,heapMiB:18.75,peakProbes:4,passed:true,errors:[]}
const data = {version:1,createdAt:'2026-12-26T02:12:05Z',adapter:'Local checker',target:'offline',
  browser:'Chromium',platform:'macOS',seed:42,badPercent:5,sources:[{id:'a',extension:'mp4',seconds:4}],runs:[run]}

test('static report includes localized results and hashes its only stylesheet', ()=>{
  const html = renderReport(data)
  assert.match(html,/1 \/ 1<\/strong>组通过/)
  assert.match(html,/10:12:05/)
  assert.match(html,/1,234\.5/)
  assert.match(html,/离线文件/)
  assert.match(html,/data-label="时长不符">0</)
  assert.doesNotMatch(html,/<script|<link|href=|src=|<details|undefined|NaN/)
  const css = html.match(/<style>([\s\S]+)<\/style>/)[1]
  const hash = createHash('sha256').update(css).digest('base64')
  assert.ok(html.includes("default-src 'none'; style-src 'sha256-"+hash+"'"))
})

test('failed runs stay visible, unknown values remain distinct from zero and diagnostics are escaped', ()=>{
  const unsafe = '"><script>alert("error & failure")</script>'
  const failed = {count:500,invalid:25,passed:false,importMs:null,heapMiB:null,errors:[unsafe]}
  const html = renderReport({...data,adapter:unsafe,target:'local',browser:unsafe,platform:unsafe,
    sources:[{id:unsafe,seconds:20,extension:unsafe}],runs:[run,failed]})
  assert.match(html,/1 \/ 2<\/strong>组通过/)
  assert.match(html,/本机网页/)
  assert.match(html,/<details><summary>500 个文件/)
  assert.match(html,/&lt;script&gt;alert\(&quot;error &amp; failure&quot;\)/)
  assert.match(html,/data-label="导入">—</)
  assert.doesNotMatch(html,/<script|undefined|NaN|null/)
})
