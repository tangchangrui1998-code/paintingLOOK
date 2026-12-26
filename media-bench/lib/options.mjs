import {resolve} from 'node:path'
import {fileURLToPath} from 'node:url'

function number(value,min,max) {
  if (!/^\d+$/.test(value) || Number(value)<min || Number(value)>max) {
    throw Error('参数需要 '+min+' 至 '+max+' 之间的整数。')
  }
  return Number(value)
}

export function options(argv) {
  const args = [...argv]
  const cmd = args[0] && !args[0].startsWith('--') ? args.shift() : 'run'
  if (!['run','generate'].includes(cmd)) throw Error('可用命令为 run 和 generate。')
  const result = {cmd, sizes:[cmd==='run'?100:20], badPercent:5, seed:42,
    profile:fileURLToPath(new URL('../profiles/umbra.json',import.meta.url))}
  const seen = new Set()
  while (args.length) {
    const key = args.shift(), value = args.shift()
    if (!value || value.startsWith('--') || seen.has(key)) throw Error('请检查参数是否缺失或重复。')
    seen.add(key)
    if (key==='--seed') result.seed = number(value,0,2147483647)
    else if (key==='--bad-percent') result.badPercent = number(value,0,100)
    else if (key==='--sizes') {
      result.sizes = value.split(',').map(n=>number(n,1,5000))
      if (new Set(result.sizes).size!==result.sizes.length || result.sizes.length>10) throw Error('最多指定 10 个不同规模。')
    } else if (key==='--port' && cmd==='run') result.port = number(value,1024,65535)
    else if (key==='--sources') result.profile = resolve(value)
    else throw Error('不支持此参数，请用 --help 查看用法。')
  }
  return result
}
