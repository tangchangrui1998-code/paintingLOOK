// The oracle never imports the product's matcher, report writer, or CSV parser.
import {createHash} from 'node:crypto'
import {open} from 'node:fs/promises'

// Read one independent copy of each distinct fixture before timing the UI.
// The known empty and 16-byte header fixtures must stop before the player.
export async function mediaExpectations(entries,paths) {
  const cache = new Map(), expectations = new Map()
  const block = 8*1024*1024
  for (const [i,entry] of entries.entries()) {
    const key = entry.kind+'/'+entry.source
    if (!cache.has(key)) {
      const file = await open(paths[i],'r')
      try {
        const {size} = await file.stat()
        const hash = createHash('sha256')
        let issue = entry.kind==='empty'
        for (let pos=0; pos<size; pos+=block) {
          const bytes = Buffer.alloc(Math.min(block,size-pos))
          const {bytesRead} = await file.read(bytes,0,bytes.length,pos)
          if (bytesRead!==bytes.length) throw Error('测试副本读取不完整。')
          if (entry.kind==='truncated') {
            issue = bytes.readUInt32BE(0)===0x1a45dfa3 ||
              ['ftyp','moov','mdat','free','wide','skip'].includes(bytes.toString('latin1',4,8)) ||
              (bytes.toString('latin1',0,4)==='RIFF' && bytes.toString('latin1',8,12)==='AVI ')
          }
          hash.update(size<=block ? bytes : createHash('sha256').update(bytes).digest())
        }
        const fingerprint = (size<=block?'sha256-':'blocks8-')+hash.digest('hex')
        cache.set(key,{fingerprint,issue:issue?'truncated':''})
      } finally { await file.close() }
    }
    expectations.set(entry.name,cache.get(key))
  }
  return expectations
}

export function verifyMedia(csv,expected,fail) {
  const rows = table(csv)
  if (rows.length!==expected.size || new Set(rows.map(r=>r.filename)).size!==expected.size) {
    fail('文件校验记录数量不符。')
  }
  for (const row of rows) {
    const ref = expected.get(row.filename)
    if (!ref || row.file_fingerprint!==ref.fingerprint || row.media_issue!==ref.issue || row.review_hold!=='') {
      fail('文件指纹、完整性或复核状态不符。')
    }
  }
}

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
