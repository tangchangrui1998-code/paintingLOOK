// Physical-file checks are opt-in. Never retain a File or its path in a review.
// Short clips use ordinary SHA-256. For larger files hash the ordered sequence
// of 8 MiB block digests, with a distinct label. Every byte participates.
const BLOCK = 8 * 1024 * 1024
const hex = buffer=>Array.from(new Uint8Array(buffer),b=>b.toString(16).padStart(2,'0')).join('')
const digest = bytes=>crypto.subtle.digest('SHA-256',bytes)
const tag = (data,at)=>String.fromCharCode(...new Uint8Array(data.buffer,data.byteOffset+at,4))

async function read(file,offset,length,signal) {
  signal?.throwIfAborted()
  const bytes = await file.slice(offset,offset+length).arrayBuffer()
  signal?.throwIfAborted()
  if (bytes.byteLength!==length) throw Error('Short read')
  return new DataView(bytes)
}

function box(header,at,remaining) {
  if (remaining<8) return
  const type = tag(header,at+4)
  const n = header.getUint32(at)
  if (n===1 && remaining<16) return {type, truncated:true}
  const length = n===1 ? Number(header.getBigUint64(at+8)) : n || remaining
  const prefix = n===1 ? 16 : 8
  if (length<prefix) return
  return {type,length,prefix,truncated:length>remaining}
}

// Follow only the regular movie sample tables. Never allocate or recurse
// according to counts supplied by the file. Unknown layouts are inconclusive.
function* children(parent) {
  let at = 0
  while (at+8<=parent.byteLength) {
    const item = box(parent,at,parent.byteLength-at)
    if (!item || item.truncated) return
    const {type,length,prefix} = item
    yield [type,new DataView(parent.buffer,parent.byteOffset+at+prefix,length-prefix)]
    at += length
  }
}

function lastChunkOutside(table,size) {
  const fields = new Map()
  for (const [type,data] of children(table)) {
    if (['stco','co64','stsc','stsz'].includes(type)) fields.set(type,data)
  }
  const chunks = fields.get('stco') || fields.get('co64')
  const width = fields.has('stco') ? 4 : 8
  if (!chunks || chunks.byteLength<8) return false
  const count = chunks.getUint32(4)
  if (!count || count*width+8>chunks.byteLength) return false
  const pos = 8+(count-1)*width
  const start = width===4 ? chunks.getUint32(pos) : Number(chunks.getBigUint64(pos))
  if (start>size) return true
  const map = fields.get('stsc'), sizes = fields.get('stsz')
  if (!map || map.byteLength<8 || !sizes || sizes.byteLength<12) return false
  const entries = map.getUint32(4)
  if (!entries || entries*12+8>map.byteLength) return false
  const samples = map.getUint32(8+(entries-1)*12+4)
  const total = sizes.getUint32(8), fixed = sizes.getUint32(4)
  if (!samples || samples>total) return false
  if (fixed) return samples*fixed>size-start
  if (12+total*4>sizes.byteLength) return false
  let end = start
  for (let i=total-samples; i<total; i++) end += sizes.getUint32(12+i*4)
  return end>size
}

function missingSamples(movie,size,depth=0) {
  const path = ['trak','mdia','minf','stbl']
  for (const [type,data] of children(movie)) {
    if (type!==path[depth]) continue
    if (type==='stbl' ? lastChunkOutside(data,size) : missingSamples(data,size,depth+1)) return true
  }
  return false
}

// WebM and Matroska can explicitly size the header and segment or leave
// the segment open for a live stream. Unknown sizes alone prove nothing.
async function ebmlIncomplete(size,view) {
  let at = 0
  for (let n=0; at<size && n<4096; n++) {
    const head = await view(at,Math.min(12,size-at))
    const idWidth = Math.clz32(head.getUint8(0))-23
    if (idWidth>4) return false
    if (idWidth>=head.byteLength) return true
    const width = Math.clz32(head.getUint8(idWidth))-23
    if (width>8) return false
    if (idWidth+width>head.byteLength) return true
    let length = head.getUint8(idWidth) & (255>>width)
    let unknown = length===(255>>width)
    for (let i=1; i<width; i++) {
      const byte = head.getUint8(idWidth+i)
      unknown = unknown && byte===255
      length = length*256+byte
    }
    at += idWidth+width
    if (!unknown && length>size-at) return true
    const segment = idWidth===4 && head.getUint32(0)===0x18538067
    if (!unknown) at += length
    else if (!segment) return false
  }
  return false
}

// A complete-looking duration can survive a missing tail in a fast-start MP4.
// Inspect declared extents, including 64-bit boxes and an mdat sized to EOF.
// This checks for evidence of missing bytes, not frame or codec correctness.
async function incomplete(size,view) {
  if (size<8) return true
  const first = await view(0,Math.min(16,size))
  if (first.getUint32(0)===0x1a45dfa3) return ebmlIncomplete(size,view)
  if (tag(first,0)==='RIFF' && size>=12 && tag(first,8)==='AVI ') return first.getUint32(4,true)>size-8
  if (!['ftyp','moov','mdat','wide','free','skip'].includes(tag(first,4))) return false
  let at = 0, movie, media = false, fragmentPending = false
  // Bound random reads for fragmented or malformed files.
  for (let n=0; at<size && n<4096; n++) {
    const remaining = size-at
    if (remaining<8) return true
    const header = at===0 ? first : await view(at,Math.min(16,remaining))
    const item = box(header,0,remaining)
    if (!item) return false
    if (item.truncated) return true
    if (item.type==='moov') movie = {start:at+item.prefix,length:item.length-item.prefix}
    if (item.type==='moof') fragmentPending = true
    if (item.type==='mdat') {
      media = true
      fragmentPending = false
    }
    at += item.length
  }
  if (at===size && (!movie || !media || fragmentPending)) return true
  return !!movie && movie.length<=BLOCK && missingSamples(await view(movie.start,movie.length),size)
}

export async function inspectFile(file,signal) {
  signal?.throwIfAborted()
  if (!globalThis.crypto?.subtle) throw Error('File checks need a secure browser. Open the offline page or use HTTPS.')
  try {
    const {size} = file
    let fingerprint, view
    if (size<=BLOCK) {
      const data = await read(file,0,size,signal)
      fingerprint = 'sha256-'+hex(await digest(data))
      view = (offset,length)=>new DataView(data.buffer,offset,length)
    } else {
      const parts = new Uint8Array(32*Math.ceil(size/BLOCK))
      for (let i=0; i<size; i+=BLOCK) {
        const data = await read(file,i,Math.min(BLOCK,size-i),signal)
        parts.set(new Uint8Array(await digest(data)),32*(i/BLOCK))
      }
      fingerprint = 'blocks8-'+hex(await digest(parts))
      view = (offset,length)=>read(file,offset,length,signal)
    }
    const truncated = await incomplete(size,view)
    signal?.throwIfAborted()
    return truncated ? {fingerprint,mediaIssue:'truncated'} : {fingerprint}
  } catch {
    signal?.throwIfAborted()
    throw Error('Could not finish the file checks. Make sure the videos are available and try again.')
  }
}
