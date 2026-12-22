// Execute the candidate inline script with a minimal DOM, no browser or network.
const assert = require('node:assert/strict')
const vm = require('node:vm')
const html = require('node:fs').readFileSync(0,'utf8')
assert.ok(html.includes('虚构演示 · Opportunity Radar'))
class Element {
  constructor(tag, id=''){
    this.tag=tag; this.id=id; this.children=[]; this.attrs={}; this.style={}; this.dataset={}
    this.classList={add:()=>{},toggle:()=>{}}
    this.selectedIndex=0; this.text=''; this.hidden=false
  }
  append(x){if(typeof x==='object')x.parent=this;this.children.push(x)}
  remove(){this.parent.children=this.parent.children.filter(x=>x!==this)}
  replaceChildren(){this.children=[];this.text=''}
  setAttribute(k,v){this.attrs[k]=String(v)}
  set textContent(x){this.replaceChildren();this.text=String(x)}
  get textContent(){return this.text+this.children.map(x=>x.textContent??x).join('')}
  get firstChild(){return this.children[0]}
  get childElementCount(){return this.children.length}
  get value(){return this.tag==='select'?this.children[this.selectedIndex]?.value:this.val??(this.tag==='option'?this.textContent:'')}
  set value(v){if(this.tag==='select')this.selectedIndex=this.children.findIndex(x=>x.value===v);else this.val=v}
}
const ids={}
for(const m of html.matchAll(/<(\w+)[^>]*?\bid="([^"]+)"[^>]*>/g))ids[m[2]]=new Element(m[1],m[2])
const tabs=[...html.split('<div class="tabs">')[1].split('</div>')[0].matchAll(/button id="(\w+)"/g)].map(x=>ids[x[1]])
assert.deepEqual(tabs.map(x=>x.id),['brief','needs','rank','products','ideas','validation','weekly','raw'])
for(const key of ['range','channel']){
  const options=html.split('<select id="'+key+'"')[1].split('</select>')[0]
  for(const [,v,t] of options.matchAll(/<option value="([^"]*)">([^<]*)/g)){
    const option=new Element('option'); option.value=v;option.textContent=t;ids[key].append(option)
  }
}
ids.payload.textContent=html.split('id="payload">')[1].split('</script>')[0]
let refreshed=0, copied=''
const location={hash:'#brief',reload(){refreshed++}}
const window={}
const ctx={document:{body:new Element('body'),querySelectorAll:q=>{assert.equal(q,'.tabs button');return tabs},
                     createElement:t=>new Element(t),getElementById:id=>ids[id]},
           window, location, history:{replaceState:(_,__,h)=>location.hash=h},
           navigator:{clipboard:{writeText(t){copied=t}}},setTimeout:()=>{}}
vm.runInNewContext(html.split('<script>')[1].split('</script>')[0],ctx,{timeout:3000})
const all=(n=ids.market)=>[n,...n.children.filter(x=>typeof x==='object').flatMap(all)]
const el=(name)=>all().find(x=>x.attrs['aria-label']===name)
function choose(name,i){const n=el(name);assert.ok(n,name);n.selectedIndex=i;n.onchange()}
function search(name,q){const n=el(name);n.value=q;n.oninput()}
function tab(name){
  ids[name].onclick()
  assert.equal(location.hash,'#'+name)
  assert.equal(ids[name].attrs['aria-selected'],'true')
  assert.equal(ids.dates.hidden,name!=='brief')
}
function has(text,found=true){assert.equal(ids.market.textContent.includes(text),found,text)}
function button(text){return all().find(n=>n.tag==='button'&&n.textContent===text)}
assert.equal(ids.dates.children.length,2)
assert.match(ids.findings.textContent,/片段拼接/)
ids.dates.selectedIndex=1;ids.dates.onchange()
assert.match(ids.issue.textContent,/2099-02-02/)
assert.match(ids.findings.textContent,/没有可列出/)
tab('needs');has('2 条')
choose('回看天数',3);has('1 条');has('混音',false)
choose('回看天数',0);choose('费用信号',2);has('1 条');choose('社区',1);has('没有匹配')
choose('社区',0);search('查找需求或原文标题','subtitle');has('逐帧对齐')
tab('rank');has('付费意愿')
all().find(n=>n.className==='bar').onclick()
assert.equal(location.hash,'#needs');assert.equal(el('问题分类').value,'字幕')
tab('products');has('2 款');has('单轨 → 多轨')
choose('反馈筛选',1);has('1 款');search('搜索产品或功能','不存在');has('0 款')
tab('ideas');has('演示助手');choose('阶段',2);has('此阶段暂无产品')
choose('阶段',1);button('查看相关需求').onclick();assert.equal(location.hash,'#needs')
tab('weekly');has('近 7 天 · 1 条');has('此前 7 天收录 1 条');has('虚构周报内容')
tab('validation');has('访问会话8');choose('统计周期',0);has('访问会话5')
has('示例 B',false);choose('优先级',1);has('示例 B')
choose('场景',1);has('1 条')
button('复制英文问题').onclick();assert.equal(copied,'What went wrong?')
button('Reddit').onclick();assert.ok(copied.endsWith('?utm_source=reddit'))
assert.equal(all().some(n=>n.tag==='textarea'),false)
tab('raw');assert.match(ids.count.textContent,/126 条/)
assert.equal(ids.rows.children.length,121);ids.rows.children.at(-1).onclick()
assert.equal(ids.rows.children.length,126)
ids.range.value='1';ids.range.oninput();assert.equal(ids.count.textContent,'24 条')
ids.channel.value='甲站';ids.channel.oninput();assert.equal(ids.count.textContent,'12 条')
ids.query.value='archive';ids.query.oninput();assert.equal(ids.count.textContent,'0 条')
ids.range.value='14';ids.channel.value='';ids.range.oninput();assert.equal(ids.count.textContent,'1 条')
assert.ok(ids.rows.textContent.includes('〔内容已遮蔽〕'))
tab('brief');assert.equal(ids.dates.selectedIndex,1)
location.hash='#validation';window.onhashchange();has('渠道表现')
location.hash='#unknown';window.onhashchange();assert.equal(location.hash,'#brief')
ids.pull.onclick();assert.equal(refreshed,1)
console.log('PASS: 8 tabs, dates, filters, drill-downs, paging, clipboard mock, hash navigation, refresh mock')
