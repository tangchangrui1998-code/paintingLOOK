import {createHash} from 'node:crypto'

const css = `
*{box-sizing:border-box}
:root{--ink:#18332d;--muted:#566d67;--line:#d7e2dd;--teal:#056f59;--rust:#a73c1a}
body{margin:0;background:#f4f7f5;color:var(--ink);font:14px/1.6 system-ui,sans-serif;font-variant-numeric:tabular-nums;overflow-wrap:anywhere}
main{width:min(1140px,93%);margin:0 auto;padding:26px 0 40px}
header,.hero,.title{display:flex;align-items:center;justify-content:space-between;gap:14px}
header,p,footer{color:var(--muted);font-size:13px}
header strong{display:flex;align-items:center;gap:11px;font-size:18px;letter-spacing:-.6px;color:var(--ink)}
header strong:before{content:"";display:block;width:5px;height:20px;background:var(--teal);box-shadow:8px 0 var(--teal),16px 0 #71c5a9;transform:skewX(-18deg);margin:0 16px 0 4px}
h1,h2,p,dl,dd{margin:0}
.hero{margin:22px 0;background:var(--ink);color:white;border-radius:16px;padding:26px 30px;gap:26px}
.hero span{font-size:12px;color:#b2cec5;letter-spacing:.09em}
h1{font-size:clamp(23px,3vw,34px);line-height:1.28;margin:7px 0 10px;letter-spacing:-.025em}
.hero p{color:#dbe8e3}.score{flex:none}.score strong{font-size:clamp(30px,4vw,46px);color:#9ce9c9;line-height:1.15;margin-right:7px}
.score.attention strong{color:#ffbb98}
section,details{background:white;border:1px solid var(--line);border-radius:14px;margin:15px 0;overflow:hidden;break-inside:avoid}
.title{padding:17px 22px}.title p{text-align:right}
h2{font-size:17px;line-height:1.4}
table{width:100%;border-collapse:collapse;text-align:right;white-space:nowrap}
th,td{padding:13px 14px;border-top:1px solid #e6eeea}
tr>:first-child{text-align:left;padding-left:22px}tr>:last-child{padding-right:22px}
thead{color:var(--muted);background:#f5f9f7}thead th{font-size:12px;font-weight:550;padding-block:8px}
tbody tr:hover{background:#fafcfb}
.result{display:inline-block;background:#def4e9;color:#006345;font-weight:650;font-size:12px;border-radius:6px;padding:2px 9px}
.fail{background:#ffebe1;color:var(--rust)}
.timing{width:33%}.bar{display:flex;align-items:center;justify-content:flex-end;gap:15px}
meter{display:block;width:100%;height:14px;border:0;background:none;min-width:20px}
meter::-webkit-meter-bar{border:0;background:#e3eee9;border-radius:3px}
meter::-webkit-meter-optimum-value{background:#279878;border-radius:3px}
meter::-moz-meter-bar{background:#279878}
.bar b{font-weight:650;min-width:6em}
section>p{padding:11px 22px;border-top:1px solid #e6eeea}
details{border-color:#efc2ae}summary{cursor:pointer;padding:12px 22px;color:var(--rust);font-weight:650}
details ul{margin:0 22px 14px;padding-left:20px}
dl{display:grid;grid-template-columns:1fr 1fr;gap:12px 28px;padding:0 22px 18px}dt{font-size:12px;color:var(--muted)}
footer{margin:18px 2px}
@media screen and (max-width:900px){
 header,.hero,.title{align-items:flex-start;flex-direction:column;gap:5px}
 .hero{margin:16px 0;padding:19px;gap:15px}.title{padding:15px 16px}.title p{text-align:left}
 table,tbody{display:block}thead{position:absolute;clip-path:inset(50%);width:1px;height:1px;overflow:hidden}
 tbody tr{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));border-top:1px solid var(--line);padding:12px 16px;gap:9px 12px}
 tbody tr>*,tbody tr>:first-child,tbody tr>:last-child{border:0;padding:0;text-align:left;white-space:normal}
 tbody tr>:first-child,.timing{grid-column:1/-1;width:auto}
 tbody tr>:first-child{font-size:16px}
 td:before{content:attr(data-label);display:block;color:var(--muted);font-size:12px}
 .bar b{text-align:right}
 section>p,summary{padding:12px 16px}dl{grid-template-columns:1fr;padding:0 16px 16px}
}
@media print{body{background:white;font-size:11px}main{width:100%;padding:0}.hero{print-color-adjust:exact}th,td,tr>:first-child,tr>:last-child{padding:8px 4px}thead th{font-size:10px}}
`

const entities = {'&':'&amp;', '<':'&lt;', '>':'&gt;', '"':'&quot;', "'":'&#39;'}
const escape = value=>String(value ?? '').replace(/[&<>"']/g, c=>entities[c])
const decimal = new Intl.NumberFormat('zh-CN', {maximumFractionDigits:3})
const number = value=>Number.isFinite(value) ? decimal.format(value) : '—'
const result = run=>run.passed ? '<span class="result">通过</span>' : '<span class="result fail">未通过</span>'

// Column renderers are internal. Keep arbitrary strings out of both the markup
// and the stylesheet, including diagnostic messages from the tested application.
function table(runs, title, columns) {
  const heads = ['测试规模',...columns.map(([label])=>label)]
  const body = runs.map(run=>{
    const cells = columns.map(([label,render,cls=''])=>
      `<td class="${cls}" data-label="${label}">${render(run)}</td>`).join('')
    return `<tr><th scope="row">${number(run.count)} 个文件</th>${cells}</tr>`
  })
  return `<table aria-label="${title}"><thead><tr>${heads.map(label=>`<th scope="col">${label}</th>`).join('')}</tr></thead>
    <tbody>${body.join('')}</tbody></table>`
}

export function renderReport(data) {
  const {runs, sources} = data
  const failures = runs.filter(r=>!r.passed)
  const passed = runs.length - failures.length
  const date = new Date(data.createdAt).toLocaleString('zh-CN',{timeZone:'Asia/Shanghai',hour12:false})
  const max = Math.max(1,...runs.map(r=>Number.isFinite(r.importMs) ? r.importMs : 0))
  const imports = r=>Number.isFinite(r.importMs)
    ? `<div class="bar"><meter aria-label="导入用时（毫秒）" min="0" max="${max}" value="${r.importMs}"></meter><b>${number(r.importMs)}</b></div>` : '—'
  const timings = table(runs,'各阶段耗时',[
    ['导入',imports,'timing'],['核对',r=>number(r.checkMs)],['恢复项目',r=>number(r.restoreMs)],
    ['追加素材',r=>number(r.appendMs)],['JS 堆（MiB）',r=>number(r.heapMiB)],['并发峰值',r=>number(r.peakProbes)]
  ])
  const checks = table(runs,'结果核对',[
    ['结果',result],['注入异常',r=>number(r.invalid)],['时长符合预期',r=>number(r.matched)],
    ['时长不符',r=>number(r.unexpected)],['保留选片',r=>number(r.keptPicks)+' / '+number(r.expectedPicks)],['新增文件',r=>number(r.newFiles)]
  ])
  const media = runs.some(r=>r.checkedFiles!==undefined) ? table(runs,'文件核验',[
    ['读取指纹',r=>number(r.checkedFiles)],['缺数据样本',r=>number(r.incomplete)],
    ['读取片长',r=>number(r.playerProbes)],['追加时复查',r=>number(r.recheckedFiles)],
    ['追加时读取片长',r=>number(r.newProbes)]
  ]) : ''
  const issues = failures.map(r=>{
    const errors = r.errors?.length ? r.errors : ['未取得完整结果，请检查运行日志。']
    return `<details><summary>${number(r.count)} 个文件 · 查看失败原因</summary>
      <ul>${errors.map(error=>`<li>${escape(error)}</li>`).join('')}</ul></details>`
  }).join('')
  const sourceList = sources.map(s=>`${escape(s.id)} · ${escape(s.extension)} · ${number(s.seconds)} 秒`).join(' ／ ')
  const hash = createHash('sha256').update(css).digest('base64')
  return `<!doctype html>
<html lang="zh-CN"><head>
<meta charset="utf-8">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'sha256-${hash}'; base-uri 'none'; form-action 'none'">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>${escape(data.adapter)} · 本地压力测试 · MediaBench</title>
<style>${css}</style></head><body><main>
<header><strong>MediaBench</strong><span>北京时间 ${escape(date)}</span></header>
<div class="hero"><div><span>本地压力测试 ｜ ${data.target==='offline'?'离线文件':'本机网页'}</span>
<h1>${escape(data.adapter)}</h1>
<p>${number(sources.length)} 份母片重复使用 · 目标异常比例 ${number(data.badPercent)}% · 随机种子 ${number(data.seed)}</p></div>
<div class="score${passed!==runs.length?' attention':''}"><strong>${number(passed)} / ${number(runs.length)}</strong>组通过</div></div>
${issues}
<section><div class="title"><h2>结果核对</h2><p>按文件计数 · 每组独立比对预期值</p></div>
${checks}
<p>符合预期包括正确读取片长和正确报告无法读取。选片列为保留数 / 预设数，使用模拟审阅记录验证恢复和追加。画质、声音与可用片段仍需人工核实。</p>
${runs.some(r=>r.passed && r.overflowBlocked) ? '<p>满 5,000 个文件后，重复导入未增加条目。追加第 5,001 个文件被拒绝，原有记录核对通过。</p>' : ''}</section>
${media ? '<section><div class="title"><h2>文件核验</h2><p>首轮导入与追加 · 按文件计数</p></div>'+media+
  '<p>空文件和可以确认缺数据的文件头应在播放器读取片长前被拦截。逐项对照导出指纹和异常状态。重复添加时重新读取素材比对指纹，只有新增文件需要重新测量片长。</p></section>' : ''}
<section><div class="title"><h2>各阶段耗时</h2><p>每组运行一次 · 耗时单位为毫秒（ms）</p></div>
${timings}
<p>横条按本次最长导入时间缩放。JS 堆在导入后取样一次。并发峰值表示同时有效的本地视频 Blob 链接数量。横线表示未取得数据。</p></section>
<section><div class="title"><h2>运行条件</h2></div><dl>
<div><dt>浏览器</dt><dd>${escape(data.browser)}</dd></div><div><dt>平台</dt><dd>${escape(data.platform)}</dd></div>
<div><dt>母片与预期时长</dt><dd>${sourceList}</dd></div>
<div><dt>结果适用范围</dt><dd>本次主要检验批量处理流程。重复使用少量母片，无法覆盖同等数量的不同编码、内容或磁盘读写场景。</dd></div>
</dl></section>
<footer>MediaBench · 本地报告 v${escape(data.version)}</footer>
</main></body></html>`
}
