import {test} from 'node:test'
import assert from 'node:assert/strict'
import {join} from 'node:path'
import {stat,writeFile,readFile} from 'node:fs/promises'
import {options} from '../lib/options.mjs'
import {loadProfile,createFiles,withScratch,checkBudget} from '../lib/fixtures.mjs'

test('CLI defaults to an offline run and rejects unbounded or remote targets',()=>{
  const defaults = options([])
  assert.equal(defaults.cmd,'run')
  assert.equal(defaults.port,undefined)
  assert.deepEqual(defaults.sizes,[100])
  assert.deepEqual(options(['generate']).sizes,[20])
  const manual = options(['run','--port','8793','--sizes','100,500,1000','--seed','0','--bad-percent','100'])
  assert.deepEqual(manual.sizes,[100,500,1000])
  assert.equal(manual.seed,0)
  for (const command of ['--port 0','--port https://example.com','--sizes 0','--sizes 5001',
    '--sizes 2,2','--sizes 5,','--seed -1','--bad-percent 101','--port','generate --port 8793','--url url']) {
    assert.throws(()=>options(command.split(' ')))
  }
})

test('source fields are checked, hashes pin the fixture and no paths escape the asset map', async ()=>{
  await withScratch(async root=>{
    const path = join(root,'list.json')
    await writeFile(join(root,'local.mp4'),'x'.repeat(64))
    const configure = async (patch={})=>{
      await writeFile(path,JSON.stringify([{file:'local.mp4',id:'sample',seconds:4,...patch}]))
      return loadProfile(path)
    }
    const {sources} = await configure()
    assert.ok(!JSON.stringify(sources).includes('local.mp4'))
    assert.match(sources[0].sha256,/^[a-f0-9]{64}$/)
    await assert.rejects(configure({sha256:'bad'}),/不一致/)
    await assert.rejects(configure({file:'https://example.com/clip.mp4'}),/相对路径/)
    await assert.rejects(configure({seconds:0.0001}),/时长/)
  })
})

test('private aliases do not share a source inode, retained copies are independent and cleanup runs on error',async()=>{
  let scratch
  await assert.rejects(withScratch(async root=>{
    scratch = root
    const path = join(root,'original.mp4')
    await writeFile(path,'x'.repeat(64))
    const assets = new Map([['a',{path,size:64}]])
    const entries = ['video','video','empty','text','truncated'].map((kind,i)=>({kind,name:i+'.mp4',source:'a'}))
    const temporary = await createFiles(join(root,'temporary'),entries,assets,{temporary:true})
    const retained = await createFiles(join(root,'retained'),entries,assets)
    assert.notEqual((await stat(path)).ino,(await stat(temporary[0])).ino)
    assert.equal((await stat(temporary[0])).ino,(await stat(temporary[1])).ino)
    await writeFile(retained[0],'changed')
    assert.equal((await readFile(retained[1])).length,64)
    assert.equal((await readFile(path)).length,64)
    assert.equal((await stat(temporary[2])).size,0)
    assert.match(await readFile(temporary[3],'utf8'),/invalid/)
    assert.equal((await stat(temporary[4])).size,16)
    assets.get('a').size = 300*1024*1024
    assert.throws(()=>checkBudget(entries,assets,false),/512/)
    checkBudget(entries,assets,true)
    throw Error('forced test failure')
  }),/forced test failure/)
  await assert.rejects(stat(scratch),{code:'ENOENT'})
})
