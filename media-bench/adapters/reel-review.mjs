// The oracle never imports the product's matcher, report writer, or CSV parser.
// The v0.2 download format quotes every cell and forbids embedded line breaks.
function table(csv) {
  const lines = csv.replace(/^\uFEFF/,'').trimEnd().split(/\r?\n/).map(line=>{
    if (!/^"(?:[^"]|"")*"(?:,"(?:[^"]|"")*")*$/.test(line)) throw Error('导出 CSV 格式异常。')
    return Array.from(line.matchAll(/(?:^|,)"((?:[^"]|"")*)"/g),m=>m[1].replaceAll('""','"'))
  })
  const header = lines.shift()
  if (new Set(header).size!==header.length) throw Error('导出列名重复。')
  return lines.map(cells=>{
    if (header.length!==cells.length) throw Error('导出 CSV 列数不一致。')
    return Object.fromEntries(header.map((key,i)=>[key,cells[i]]))
  })
}

export function shot(entry) {
  return entry.name.split('_')[0]
}

export function plan(entries) {
  return ['shot_id', ...new Set(entries.map(shot))].join('\n')
}

// Simulate a reviewer who prefers the first usable render for each shot.
// These are explicit test decisions, never inferred from file duration by the app.
export function reviewFixture(entries) {
  const picks = new Map()
  const csv = ['filename,version,review,selected,clip_seconds']
  for (const entry of entries) {
    const usable = entry.kind==='video', id = shot(entry)
    const pick = usable && !picks.has(id)
    if (pick) picks.set(id,entry.name)
    csv.push(['"'+entry.name.replaceAll('"','""')+'"',usable?'final':'unknown',
      usable?'approved':'pending',pick?'yes':'no',entry.seconds??'unavailable'].join(','))
  }
  return {picks,csv:csv.join('\n')}
}

export function compare(csv, entries, picks=null, added=[]) {
  const rows = table(csv), actual = new Map(rows.map(row=>[row.filename,row]))
  const failures = []
  let matched = 0, keptPicks = 0, newFiles = 0
  function fail(message) {
    if (failures.length<8) failures.push(message)
  }
  if (rows.length!==entries.length+added.length || actual.size!==rows.length) fail('清单数量不符或出现重名。')
  for (const entry of entries) {
    const row = actual.get(entry.name)
    const expected = entry.seconds===null?'unavailable':String(entry.seconds)
    if (row?.clip_seconds===expected) matched++
    else fail(entry.name+' · 时长预期 '+expected+'，实际 '+(row?.clip_seconds||'缺失'))
    const pick = picks?.get(shot(entry))===entry.name
    const approved = picks && entry.kind==='video'
    if (row?.review!==(approved?'approved':'pending') || row?.version!==(approved?'final':'unknown') ||
        row?.sound!=='' || row?.usable_continuous_seconds!=='' || row?.shot_id!=='') {
      fail(entry.name+' · 审阅信息或手动分配被更改。')
    }
    if (row?.selected!==(pick?'yes':'no')) fail(entry.name+' · 选片状态不符。')
    else if (pick) {
      if (row.review==='approved' && row.version==='final') keptPicks++
      else fail(entry.name+' · 选片的审阅状态丢失。')
    }
  }
  for (const entry of added) {
    const row = actual.get(entry.name)
    if (row?.review==='pending' && row.selected==='no' && row.version==='unknown' &&
        row.usable_continuous_seconds==='' && row.clip_seconds===String(entry.seconds)) newFiles++
    else fail(entry.name+' · 新版本时长或审阅状态不符。')
  }
  return {matched,unexpected:entries.length-matched,keptPicks,newFiles,failures}
}

export function addedRenders(entries, source) {
  const count = Math.min(20,5000-entries.length)
  return [...new Set(entries.map(shot))].slice(0,count).map(id=>({
    name:id+'_T05.'+source.extension,source:source.id,seconds:source.seconds,kind:'video'
  }))
}
