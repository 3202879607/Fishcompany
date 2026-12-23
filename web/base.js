const $=id=>document.getElementById(id);
const symbols={
 moon:'M20.5 14A9 9 0 0 1 10 3.5 9 9 0 1 0 20.5 14Z',
 sun:'M16 12a4 4 0 1 1-8 0 4 4 0 1 1 8 0ZM12 2v2m0 16v2M2 12h2m16 0h2M5 5l1.5 1.5m11 11L19 19M5 19l1.5-1.5m11-11L19 5',
 refresh:'M20 4v6h-6M4 20v-6h6M4 9a8.5 8.5 0 0 1 16 1M20 15a8.5 8.5 0 0 1-16-1',
 bookmark:'M5 5a2 2 0 0 1 2-2h10a2 2 0 0 1 2 2v16l-7-4.5L5 21Z',
 list:'M4 6h.5M4 12h.5M4 18h.5M9 6h11M9 12h11M9 18h11',
 book:'M12 6Q7 3 2 5v15q5-2 10 1 5-3 10-1V5q-5-2-10 1v15',
 prev:'M20 12H4m7-7-7 7 7 7',
 next:'M4 12h16m-7-7 7 7-7 7',
 external:'M14 4h6v6m0-6L10 14m0-9H5a1 1 0 0 0-1 1v13a1 1 0 0 0 1 1h13a1 1 0 0 0 1-1v-5'
}
function iconAction(key,on=false){
 switch(key){
   case 'theme':return on?['sun','切换日间']:['moon','切换夜间']
   case 'save':return ['bookmark',on?'取消收藏':'收藏']
   case 'toc':return on?['book','继续阅读']:['list','本期目录']
   default:return null
 }
}
function nameAction(node,label,context=''){
 node.title=label
 node.setAttribute('aria-label',context?label+'：'+context:label)
 return node
}
function symbolIcon(key){
 const svg=document.createElementNS('http://www.w3.org/2000/svg','svg')
 svg.setAttribute('viewBox','0 0 24 24')
 svg.setAttribute('aria-hidden','true')
 const path=document.createElementNS(svg.namespaceURI,'path')
 path.setAttribute('d',symbols[key])
 svg.append(path)
 return svg
}
function iconControl(node,[key,label],context=''){
 node.replaceChildren(symbolIcon(key))
 node.classList.add('icon-control')
 node.dataset.icon=key
 return nameAction(node,label,context)
}
const modeName={performance:'高模式',balanced:'中模式',economy:'低模式'}
const modelName=m=>m.startsWith('openai/')?'GPT-6.3':m.startsWith('qwen')?'本机 Qwen':'DeepSeek'
function mode(dark){
 document.documentElement.classList.toggle('dark',dark);
 iconControl($('theme'),iconAction('theme',dark))
}
iconControl($('refresh'),['refresh','刷新'])
mode(localStorage.mode?localStorage.mode==='dark':matchMedia('(prefers-color-scheme:dark)').matches)
$('theme').onclick=()=>{mode(!document.documentElement.classList.contains('dark'));localStorage.mode=document.documentElement.className||'light'}
function el(parent,tag,text,cls=''){
 const node=document.createElement(tag);node.textContent=text;node.className=cls;parent.append(node);return node
}
let data,overview,fullStatus
function focusIndex(ids,key,index){
 if(!ids.length)return -1
 const found=ids.indexOf(key)
 return found!==-1?found:Math.max(0,Math.min(index,ids.length-1))
}
function rememberFocus(){
 const old=document.activeElement
 if(!old.closest('main'))return
 const controls=()=>[...document.querySelectorAll('main :is(a,button,input,select)')].filter(e=>e.getClientRects().length)
 const key=e=>e.id||[e.closest('[data-id]')?.dataset.id||e.closest('.record')?.id,e.getAttribute('href')||e.value||e.dataset.icon||e.textContent].join(':')
 const index=controls().indexOf(old),id=key(old)
 return ()=>{
   if(old.isConnected&&document.activeElement===old)return
   const nodes=controls()
   nodes[focusIndex(nodes.map(key),id,index)]?.focus({preventScroll:true})
 }
}
let lib,route='',page,detail
const filters=new Map(), list=$('results'), query=$('query'), select=$('day')
const fmt=n=>n==null?'—':n.toLocaleString('zh-CN')
const kinds={skill:'Skill',plugin:'插件',mcp:'MCP'}
const labels={home:'工作台',abilities:'项目',structure:'项目',team:'员工',tools:'能力中心',courses:'课程索引',work:'交办',assets:'资源中心',services:'基础服务',audit:'授权与审计',migration:'历史档案',database:'数据库'}
labels.fishcore='FishCore'
const match=(...values)=>values.flat(2).join(' ').toLowerCase().includes(query.value.trim().toLowerCase())
const target=(parent,title,href,cls='')=>{
 const a=el(parent,'a',title,cls);a.href=href
 if(!href.startsWith('#')){a.target='_blank';a.rel='noopener noreferrer'}
 return a
}
function launch(grid,title,note,href,color,path){
 const a=target(grid,'',href,'launch');a.style.setProperty('--tone',`var(--${color})`)
 if(path){
   const svg=document.createElementNS('http://www.w3.org/2000/svg','svg')
   svg.setAttribute('viewBox','0 0 24 24');svg.setAttribute('aria-hidden','true')
   const line=document.createElementNS(svg.namespaceURI,'path');line.setAttribute('d',path);svg.append(line);a.append(svg)
 }else el(a,'em',title.slice(0,1),'avatar')
 const text=el(a,'span','');el(text,'b',title);el(text,'small',note)
}
function groups(rows,key,draw){
 for(const name of new Set(rows.map(key))){
   const group=el(list,'div','','group');el(group,'h2',name)
   const grid=el(group,'div','','grid')
   for(const item of rows.filter(r=>key(r)===name))draw(grid,item)
 }
}
function count(n){
 $('matches').textContent=n+' 项'
 if(!n)el(list,'p','没有匹配的记录。可清空搜索或切换筛选。')
}
function choose(options){
 const f=filters.get(route)
 for(const [key,title] of Object.entries(options)){
   const b=el($('filters'),'button',title)
   b.setAttribute('aria-pressed',String(key===f.kind))
   b.onclick=()=>{f.kind=key;show();[...$('filters').children].find(x=>x.textContent===title)?.focus()}
 }
}
function deskNav(page) {
 const items=[['home','工作台'],['work','交办'],['structure','项目'],['team','公司']]
 let current=page
 switch(page){
 case 'fishcore':case 'tools':case 'assets':case 'database':case 'services':case 'audit':case 'migration':current='team';break
 case 'abilities':current='structure';break
 default:if(!items.some(([route])=>route===page))current='home'
 }
 return items.map(([route,label])=>[route,label,route===current])
}
function readMatch(row,query){
 const words=query.toLowerCase().match(/\S+/g)||[]
 if(!words.length)return true
 const values=[],stack=[row]
 while(stack.length){
   const value=stack.pop()
   if(typeof value==='string')values.push(value.toLowerCase())
   else if(value!==null&&typeof value==='object')for(const child of Object.values(value))stack.push(child)
 }
 return words.every(word=>values.some(value=>value.includes(word)))
}
const icons=['M3 3h7v7H3zM14 3h7v7h-7zM3 14h7v7H3zM14 14h7v7h-7z','M9 5h11v16H4V5h3M8 3h8v4H8zM8 14l3 3 5-6','M3 6h7l2 2h9v12H3zM4 6V4h6l2 2h7v2','M12 6Q7 3 2 5v15q5-2 10 1 5-3 10-1V5q-5-2-10 1v15','M15 8a4 4 0 1 1-8 0 4 4 0 1 1 8 0M3 21v-2a8 6 0 0 1 16 0v2M18 5q6 3 0 7M20 15q3 1 3 5']
const tabs=document.querySelector('.tabs')
deskNav('home').forEach(([id,text],i)=>{
 const a=target(tabs,'','#'+id)
 a.innerHTML=`<svg viewBox="0 0 24 24" aria-hidden="true"><path d="${icons[i]}"/></svg>`
 el(a,'span',text)
})
