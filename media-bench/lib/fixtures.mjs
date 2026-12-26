import {createHash} from 'node:crypto'
import {createReadStream, constants} from 'node:fs'
import {copyFile, link, mkdir, mkdtemp, open, readFile, rm, stat, writeFile} from 'node:fs/promises'
import {dirname, extname, join, resolve} from 'node:path'
import {tmpdir} from 'node:os'
import {makeDataset} from './dataset.mjs'

// A fixture profile is a local input. Never put the source paths in a report.
export async function loadProfile(path) {
  const profile = JSON.parse(await readFile(path,'utf8'))
  if (!Array.isArray(profile) || !profile.length) throw Error('请提供至少一份母片。')
  const sources = profile.map(({file,id,seconds})=>({
    id, seconds, extension:extname(file).slice(1).toLowerCase()
  }))
  makeDataset({count:1,sources}) // Validate all public fields before touching media.
  const assets = new Map()
  for (const [i,{file,id,sha256}] of profile.entries()) {
    if (/^(?:[a-z]+:|[/\\])/i.test(file) || !/\.(mp4|mov|webm|avi|mkv|m4v|mxf|mpg|mpeg|mts|m2ts|wmv|ogv|flv|3gp|prores)$/i.test(file)) {
      throw Error('素材清单只支持本机视频文件的相对路径。')
    }
    const seconds = sources[i].seconds
    if (seconds>86400 || Math.round(seconds*1000)/1000!==seconds) throw Error('预期时长最多 86400 秒，保留至多三位小数。')
    const pathOnDisk = resolve(dirname(path),file)
    const info = await stat(pathOnDisk)
    if (!info.isFile() || info.size<=16) throw Error(id+' 不是有效的母片文件。')
    const hash = createHash('sha256')
    for await (const chunk of createReadStream(pathOnDisk)) hash.update(chunk)
    const digest = hash.digest('hex')
    if (sha256 !== undefined && digest!==sha256) throw Error(id+' 与登记的母片不一致，请重新核对时长。')
    sources[i].sha256 = digest
    assets.set(id,{path:pathOnDisk,size:info.size})
  }
  return {sources,assets}
}

// A private scratch directory is the only directory we ever delete.
export async function withScratch(task) {
  const path = await mkdtemp(join(tmpdir(),'media-bench-'))
  try { return await task(path) }
  finally { await rm(path,{recursive:true,force:true}) }
}

export function checkBudget(entries, assets, temporary) {
  let bytes = 0
  const seen = new Set()
  for (const {source,kind} of entries) {
    if (kind!=='video' || (temporary && seen.has(source))) continue
    bytes += assets.get(source).size
    seen.add(source)
    if (bytes>512*1024*1024) throw Error('本组独立副本超过 512 MiB，请缩减数量或使用 run 模式。')
  }
}

export async function createFiles(root, entries, assets, {temporary=false}={}) {
  checkBudget(entries,assets,temporary)
  await mkdir(root,{mode:0o700})
  const copies = new Map()
  const paths = []
  for (const {name,kind,source} of entries) {
    if (!name || /[/\\\0]/.test(name) || name==='.' || name==='..') throw Error('测试文件名无效。')
    const dest = join(root,name)
    const asset = assets.get(source)
    if (kind==='video') {
      // Only the disposable run links aliases, and only to a private COPY.
      // Kept datasets must be editable independently of all other files.
      if (temporary && copies.has(source)) {
        await link(copies.get(source),dest)
      } else {
        await copyFile(asset.path,dest,constants.COPYFILE_EXCL | constants.COPYFILE_FICLONE)
        copies.set(source,dest)
      }
    } else {
      let payload
      if (kind==='empty') payload = ''
      else if (kind==='text') payload = 'MediaBench invalid video'
      else if (kind==='truncated') {
        const file = await open(asset.path,'r')
        try {
          payload = Buffer.alloc(16)
          const {bytesRead} = await file.read(payload,0,16,0)
          if (bytesRead!==16) throw Error('读取母片失败。')
        } finally { await file.close() }
      } else throw Error('未支持的测试素材类型。')
      await writeFile(dest,payload,{flag:'wx',mode:0o600})
    }
    paths.push(dest)
  }
  return paths
}
