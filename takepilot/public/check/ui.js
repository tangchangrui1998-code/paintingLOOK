export const $ = id => document.getElementById(id)
export function el(tag, text, cls) {
  const node = document.createElement(tag)
  if (text != null) node.textContent = text
  if (cls) node.className = cls
  return node
}
export function notice(parent, message='') {
  const field = parent.querySelector('.error')
  field.hidden = !message
  field.textContent = message
}
export function download(name, text, type='csv') {
  const link = el('a')
  const mime = type==='json' ? 'application/json' : 'text/csv'
  const url = URL.createObjectURL(new Blob([text], {type:mime+';charset=utf-8'}))
  link.href = url
  link.download = name+'.'+type
  document.body.append(link)
  link.click()
  link.remove()
  setTimeout(()=>URL.revokeObjectURL(url), 30000)
}
export function page(name) {
  $('import').hidden = name !== 'import'
  $('report').hidden = name !== 'report'
  const link = $('usage-review')
  if (link) document.querySelector(name==='report' ? '.review-line' : 'footer').append(link)
  $(name).querySelector('h1').focus({preventScroll:true})
  window.scrollTo(0,0)
}
export function sizeOK(text, max) {
  return text.length <= max && new TextEncoder().encode(text).length <= max
}
document.querySelectorAll('[data-cancel]').forEach(button=>{
  button.onclick = ()=>button.closest('dialog').close()
})
$('help').onclick = ()=>{
  $('guide').showModal()
  $('guide').scrollTop = 0
}
