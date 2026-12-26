// Run with Node 22 after npm ci. REEL_VITE can point to an existing Vite JS API instead.
import {createHash} from 'node:crypto'
import {mkdirSync, readFileSync, writeFileSync} from 'node:fs'
import {dirname, join, resolve} from 'node:path'
import {pathToFileURL} from 'node:url'

const root = resolve(import.meta.dirname, '..')
const entry = join(root, 'public/check/app.js')
const target = resolve(root, '../output/ReelPreflight.html')
const read = file => readFileSync(join(root, 'public', file))
const text = file => read(file).toString('utf8').replace(/\r\n?/g, '\n')
const data = (file, type) => 'data:' + type + ';base64,' + read(file).toString('base64')
const hash = source => "'sha256-" + createHash('sha256').update(source).digest('base64') + "'"

async function bundle() {
  if (process.env.REEL_VITE) {
    const {build} = await import(pathToFileURL(resolve(process.env.REEL_VITE)))
    const result = await build({
      root, configFile:false, envFile:false, publicDir:false, logLevel:'error',
      build:{write:false, minify:false, target:'es2021', lib:{entry, name:'ReelPreflight', formats:['iife']}}
    })
    const files = [result].flat().flatMap(item => item.output)
    if (files.length !== 1 || files[0].type !== 'chunk') throw new Error('Expected one inline JS bundle.')
    return files[0].code
  }
  const {build} = await import('esbuild')
  const {outputFiles} = await build({
    absWorkingDir:root, entryPoints:[entry], bundle:true, write:false, format:'iife', target:'es2021'
  })
  if (outputFiles.length !== 1) throw new Error('Expected one inline JS bundle.')
  return outputFiles[0].text
}

// Keep the licensed font files and both copyright notices with every copy.
const licenses = ['inter', 'space-grotesk'].map(font =>
  text('fonts/' + font + '.LICENSE.txt').replaceAll('&', '&amp;').replaceAll('<', '&lt;')
).join('\n')
const icon = data('mark.svg', 'image/svg+xml')
const css = text('check/check.css').replace(/url\(([^)]+)\)/g, (_, path) => {
  if (/^\/fonts\/[\w-]+\.woff2$/.test(path)) return 'url(' + data(path, 'font/woff2') + ')'
  if (/^\/art\/[\w-]+\.webp$/.test(path)) return 'url(' + data(path, 'image/webp') + ')'
  throw new Error('Unrecognized stylesheet resource: ' + path)
}) + '\n#guide summary{cursor:pointer}#guide pre{font:12px/1.5 var(--mono);white-space:pre-wrap;overflow-wrap:anywhere}'
const js = (await bundle()).replace(/\r\n?/g, '\n')
if (/<\/script/i.test(js) || /<\/style/i.test(css) || /@import/i.test(css)) {
  throw new Error('Unsafe content in the inline bundle.')
}

const policy = [
  "default-src 'none'", 'script-src ' + hash(js), 'style-src ' + hash(css),
  'img-src data:', 'font-src data:', 'media-src blob:', "connect-src 'none'", "form-action 'none'", "base-uri 'none'"
].join('; ')
let html = text('check/index.html')
function replace(pattern, replacement) {
  if (!pattern.test(html)) throw new Error('Checker template changed. Missing ' + pattern)
  // Callback substitution keeps literal dollar signs in JS and CSS intact.
  html = html.replace(pattern, typeof replacement === 'function' ? replacement : () => replacement)
}
replace(/<meta http-equiv="Content-Security-Policy" content="[^"]*">/,
  '<meta http-equiv="Content-Security-Policy" content="' + policy + '">')
replace(/<a href="\/" class="brand">(.*?)<\/a>/, (_, brand) => '<span class="brand">' + brand + '</span>')
replace(/ *<a id="usage-review"[^>]*>[^<]*<\/a>\n/, '')
html = html.replaceAll('"/mark.svg"', '"' + icon + '"')
replace(/(<dialog id="guide"[^>]*>[\s\S]*?)<\/dialog>/, (_, guide) =>
  guide + '<details><summary>Font licenses</summary><pre>' + licenses + '</pre></details>\n</dialog>')
replace(/<script type="module" src="\.\/app\.js"><\/script>/, '')
replace(/<link rel="stylesheet" href="\.\/check\.css">/, '<style>' + css + '</style>')
if (/\b(?:href|src|action)="(?!data:|#)/i.test(html)) throw new Error('Unbundled resource in offline page.')
replace(/<\/body>/, '<script>' + js + '</script>\n</body>')

mkdirSync(dirname(target), {recursive:true})
writeFileSync(target, html)
const release = join(root,'public/downloads/ReelPreflight.html')
mkdirSync(dirname(release),{recursive:true})
writeFileSync(release,html)
console.log(target, Buffer.byteLength(html), 'bytes')
