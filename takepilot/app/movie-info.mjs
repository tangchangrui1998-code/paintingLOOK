import {readFileSync, statSync, writeFileSync, existsSync} from 'node:fs'
import {resolve} from 'node:path'

// Assets.fetch may omit Content-Length, even for an unencoded MP4. Tie the
// manifest to the files served by this build, including local edge previews.
const root=resolve(import.meta.dirname,'..')
const config=JSON.parse(readFileSync(resolve(root,'wrangler.jsonc'),'utf8'))
const sizes={}
for (const url of config.assets.run_worker_first.filter(path=>path.endsWith('.mp4'))) {
  const bytes=statSync(resolve(root,'public','.'+url)).size
  if (!bytes||bytes>25*1024*1024) throw Error('Invalid video size: '+url)
  sizes[url]=bytes
}
if(Object.keys(sizes).length!==3)throw Error('Missing UMBRA movie route')
const out=resolve(root,'app/movie-sizes.js')
const code='// Generated from public/umbra by movie-info.mjs\nexport default '+JSON.stringify(sizes,null,2)+'\n'
if (!existsSync(out)||readFileSync(out,'utf8')!==code) writeFileSync(out,code)
