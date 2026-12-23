const fcModes={performance:'高档',balanced:'中档',economy:'低档'}
function pickEffort(values,current){
 return values.includes(current)?current:values[0]
}
const fcModels={gpt:'GPT-6.3 Astra',ds:'DeepSeek Flash',qwen:'Qwen 本机',none:'不调用模型'}
const fcModelName=id=>fcModels[id]||id.split(':').slice(2).join(':')
const fcThinking={default:'模型默认',normal:'关闭',low:'低',medium:'中',high:'高',xhigh:'超高',max:'Max',off:'关闭'}
const fcLines={office:'OpenCode · office',codexapi:'OpenAI API',official:'DeepSeek 官方',local:'本机'}
const fcDrafts=new Map()
function fcBadge(kind,enabled,compatible){
 if(kind==='local')return '本机执行'
 if(kind==='lead')return '主会话'
 if(kind==='special')return '业务规则'
 if(!['live','fixed'].includes(kind))return '尚未接入'
 if(!compatible)return '配置未应用'
 if(!enabled)return '已停用'
 return kind==='fixed'?'固定模型':'可派工'
}
function fcDutyHint(id,canAdd){
 if(typeof id!=='string')return ''
 if(/^[a-z]+\.other$/.test(id))return canAdd===true?'临时任务需单独指定内容和模型。':'此岗位没有通用临时入口。'
 return ''
}
function fcSource(id,applied,config){
 if(Object.hasOwn(applied,id))return '本档单独设置'
 id=id.replace(/\.(script|analysis)$/,(_,step)=>step==='script'?'.implement':'.selfcheck')
 if(Object.hasOwn(config,id))return '跨档岗位设置'
 const [role,step]=id.split('.')
 const dept=role==='knowledge'?'knowledge':'dev'
 if(['implement','selfcheck'].includes(step)&&Object.hasOwn(config,dept))return '部门档位'
 return '档位默认'
}
function openWarnings(){
 const w=cache.get('fishcore').value.warnings
 $('dsLimit').value=(w.fen/100).toFixed(2)
 $('gptLimit').value=w.gpt
 $('warningError').textContent=''
 const dialog=$('fcWarnings'),save=$('saveWarnings')
 save.disabled=!!document.documentElement.dataset.preview
 $('cancelWarnings').onclick=()=>dialog.close()
 dialog.oncancel=e=>{if(fcPending)e.preventDefault()}
 $('warningForm').onsubmit=async e=>{
   e.preventDefault()
   if(fcPending||save.disabled)return
   const fen=Math.round($('dsLimit').valueAsNumber*100),gpt=$('gptLimit').valueAsNumber
   if(gpt!==w.gpt&&!confirm(`GPT 余量 ≤ ${gpt}% 时切号，两账号均触线暂停新派工。确认修改？`))return
   save.disabled=fcPending=$('cancelWarnings').disabled=true
   try{
     const res=await fetch('/api/account-warnings',{method:'POST',headers:{'Content-Type':'application/json'},
       body:JSON.stringify({version:w.version,fen,gpt,confirmed:true}),signal:AbortSignal.timeout(12000)})
     if(!res.ok)throw Error()
     await res.json()
     dialog.close()
     await refresh(true)
   }catch{
     $('warningError').textContent='设置版本已变或保存未确认，请关闭后刷新核对。'
   }finally{
     fcPending=$('cancelWarnings').disabled=false
     if(!dialog.open)show()
   }
 }
 dialog.showModal()
}
let fcSync
let fcMode='',fcOwner='frontend',fcPending=false,fcEdit='',fcBudget=false,fcFilter='all'
function fcFind(rows,people,term){
 const words=term.trim().toLowerCase().split(/\s+/).filter(Boolean)
 return rows.filter(({owner,title,note,model,candidates})=>{
   const fields=[people[owner],title,note,model,fcModelName(model),...(candidates||[]).map(fcShort)].map(v=>String(v??'').toLowerCase())
   return words.every(word=>fields.some(field=>field.includes(word)))
 })
}
const fcDirty=s=>JSON.stringify(s.rows)!==JSON.stringify(s.saved.rows)
let fcSettings=false,fcPrivate=false
const fcShort=r=>r.model==='gpt'?'GPT-6.3':r.model==='ds'?'DeepSeek '+(r.thinking==='max'?'Max':'Flash'):r.model==='qwen'?'Qwen':'本机'
function fcRowModel(r){
 return r.model==='none'?'':fcShort(r)
}
const fcReading=r=>false
const fcChoice=(model,thinking,condition='always')=>({model,thinking,condition,line:{ds:'official',gpt:'office',qwen:'local'}[model],enabled:true})
function fcCandidates(r,data){
 if(r.candidates)return r.candidates
 return ['gpt','ds'].includes(r.model)&&r.line===(r.model==='gpt'?'office':'official')?[fcChoice(r.model,r.thinking)]:[]
}
const fcChain=rows=>rows.map(c=>fcShort(c)+(c.model==='gpt'||c.model==='ds'&&c.thinking!=='max'?' · '+(fcThinking[c.thinking]||c.thinking):'')+(c.enabled?({always:'',busy:'（忙时）',complex:'（复杂）'}[c.condition]):'（停用）')).join(' → ')
function fcMove(rows,index,delta){
 if(!Array.isArray(rows)||!Number.isInteger(index)||index<0||index>=rows.length||
   ![1,-1].includes(delta)||index+delta<0||index+delta>=rows.length)throw new RangeError('候选移动越界')
 const copy=rows.slice(),target=index+delta
 ;[copy[index],copy[target]]=[copy[target],copy[index]]
 return copy
}
function fcPick(panel,list,data,button,change,feedback){
 const box=el(panel,'div','','fc-pick')
 const managed=data.resources?.managed||data.resources?.profiles||[]
 const options=data.directory.options
 const group=c=>c.model==='gpt'&&c.line==='office'?'gpt':
   c.model==='ds'&&c.line==='official'?(c.thinking==='max'?'max':'ds'):''
 const same=(a,b)=>a.model===b.model&&a.line===b.line&&a.thinking===b.thinking
 const choices=[]
 function add(model,thinking){
   const c=fcChoice(model,thinking)
   if(!group(c)||!options[model]?.[c.line]?.includes(thinking))return
   if(managed.some(m=>same(m,c)&&m.enabled===false))return
   if(!choices.some(x=>same(x,c))&&!list.some(x=>same(x,c)))choices.push(c)
 }
 add('gpt','default')
 add('ds','normal')
 add('ds','max')
 for(const m of managed)if(m.enabled!==false&&group(m))add(m.model,m.thinking)
 const select=el(box,'select')
 select.setAttribute('aria-label','选择模型与思考强度')
 el(select,'option',choices.length?'选择模型…':'已添加全部模型').value=''
 choices.forEach((c,i)=>{el(select,'option',fcChain([c])).value=String(i)})
 select.disabled=fcPending||!choices.length
 target(box,'管理共享配置','#assets/models')
 const preview=el(box,'small')
 preview.setAttribute('aria-live','polite')
 const append=button(box,'追加候选',()=>apply(false),'fc-primary')
 const first=button(box,'设为首选',()=>apply(true))
 function selected(){return select.value===''?null:choices[Number(select.value)]}
 function index(c){return list.findIndex(x=>group(x)===group(c))}
 function update(){
   const c=selected()
   first.hidden=append.hidden=preview.hidden=!c
   if(!c)return
   const i=index(c)
   first.hidden=i>=0||!list.length
   append.textContent=i>=0?`只改第 ${i+1} 位强度`:list.length?'追加候选':'设为首选'
   const current=list.find(x=>x.enabled&&x.condition==='always')
   preview.textContent=i>=0?`${fcChain([c])} · 保留位置、使用条件和启停状态。`:
     current?`追加保留 ${fcShort(current)} 为常规首选；设为首选将 ${fcChain([c])} 移到第一位。`:
     `${fcChain([c])} 将用于常规和复杂任务。`
 }
 function apply(front){
   const c=selected()
   if(!c||fcPending)return
   const i=index(c),next=list.slice()
   let pos=i
   if(i>=0){
     if(front||same(list[i],c))return
     next[i]={...list[i],thinking:c.thinking}
   }else{
     if(list.length>=3){feedback.textContent='候选已满，请先移除一项。';return}
     pos=front?0:list.length
     next.splice(pos,0,{...c})
   }
   change(next,'candidate-'+pos+'-toggle')
 }
 select.onchange=update
 update()
}
function fcEditor(box,r,data,button,redraw){
 const knowledge=fcReading(r),list=fcCandidates(r,data),options=data.directory.options
 const panel=el(box,'div','','fc-candidates')
 const feedback=el(panel,'div','','attention')
 feedback.setAttribute('role','alert')
 const outcome=knowledge?null:el(panel,'div','','fc-outcome')
 function showOutcome(){
   if(!outcome)return
   outcome.replaceChildren()
   const primary=list.find(c=>c.enabled&&c.condition==='always')
   const complex=list.find(c=>c.enabled)
   if(!r.enabled)el(outcome,'strong','职责已停用 · 不会派工')
   else if(!primary)el(outcome,'strong','尚无常规候选')
   else{
     const result=(tag,title,c)=>{
       const line=el(outcome,tag)
       for(const part of [title,...fcChain([c]).split(' · ')]){
         if(line.childNodes.length)line.append(' · ')
         el(line,'span',part)
       }
     }
     result('strong',primary===complex?'常规与复杂首选':'常规首选',primary)
     if(primary!==complex)result('span','复杂任务',complex)
   }
   el(outcome,'small','按顺序匹配，失败不自动切换。')
 }
 showOutcome()
 function change(next,focus){
  const primary=next.find(c=>c.enabled&&c.condition==='always')
  if(!primary){
   feedback.textContent='至少保留一个启用的常规候选。请先添加或启用其他模型。'
   feedback.tabIndex=-1;feedback.focus()
   for(const select of panel.querySelectorAll('select'))select.value=select.dataset.original
   return
  }
  Object.assign(r,{model:primary.model,line:primary.line,thinking:primary.thinking,candidates:next})
  redraw(focus||'edit-'+r.id)
 }
 function select(parent,label,options,value,fn,id){
  const input=el(parent,'select')
  input.id=id;input.setAttribute('aria-label',label)
  for(const [key,name] of Object.entries(options))el(input,'option',name).value=key
  input.value=input.dataset.original=value;input.disabled=fcPending||input.options.length===1
  input.onchange=()=>fn(input.value)
 }
 if(!knowledge)fcPick(panel,list,data,button,change,feedback)
 list.forEach((c,i)=>{
  const row=el(panel,'div','','fc-candidate')
  const name=fcShort(c),key='candidate-'+i
  el(row,'b',`${i+1}. ${name}`)
  const update=(patch,focus)=>change(list.map((x,j)=>i===j?{...x,...patch}:x),focus)
  el(row,'small',c.model==='gpt'?'Office':c.model==='qwen'?'本机 · 单槽':'官方')
  {
   const levels=options[c.model][c.line].filter(t=>(c.model!=='ds'||(t==='max')===(c.thinking==='max'))&&
     !data.resources?.managed?.some(m=>!m.enabled&&m.model===c.model&&m.line===c.line&&m.thinking===t))
   if(!levels.includes(c.thinking))levels.push(c.thinking)
   if(levels.length>1)select(row,name+'思考强度',Object.fromEntries(levels.map(t=>[t,fcThinking[t]])),c.thinking,
    thinking=>update({thinking},key+'-thinking'),key+'-thinking')
   select(row,name+'使用条件',{always:'常规及复杂',complex:'仅复杂'},c.condition,
    condition=>update({condition},key+'-condition'),key+'-condition')
  }
  const tools=el(row,'div','','fc-strip')
  const toggle=button(tools,c.enabled?'候选已启用':'候选已停用',()=>update({enabled:!c.enabled},key+'-toggle'))
  toggle.setAttribute('aria-label',name+' · '+toggle.textContent)
  toggle.id=key+'-toggle';toggle.setAttribute('aria-pressed',c.enabled)
  if(!knowledge&&list.length>1)for(const d of [-1,1]){
   const move=button(tools,d===1?'↓':'↑',()=>change(fcMove(list,i,d),'candidate-'+(i+d)+'-toggle'))
   move.disabled=fcPending||!list[i+d]
   move.title=(d===1?'下移':'上移')+name;move.setAttribute('aria-label',move.title)
  }
  if(list.length>1)button(tools,'移除',()=>change(list.filter((_,j)=>j!==i))).setAttribute('aria-label','移除'+name)
 })
 {
  const first=complex=>list.find(c=>c.enabled&&(complex||c.condition==='always'))
  if(list.some(c=>c.enabled&&c!==first(false)&&c!==first(true)))el(panel,'small','靠后的候选当前不会被选中。可上移或调整使用条件。','attention')
 }
 return showOutcome
}
const fcDescription=r=>r.enabled?`${fcModelName(r.model)} · ${r.model==='none'?'本机规则':'思考：'+(fcThinking[r.thinking]||r.thinking)+' · '+fcLines[r.line]}`:'已停用'
function dutiesFor(rows,owner,term){
 const text=term.trim().toLowerCase()
 return rows.filter(r=>(!owner||r.owner===owner)&&(r.title.toLowerCase().includes(text)||r.note.toLowerCase().includes(text)))
}
function autoPanel(root,data,toggle){
 const panel=el(root,'section','','fc-auto')
 const top=el(panel,'div','','fc-auto-line')
 const state=el(top,'strong','自动派工 · '+(data.enabled?'已开启':'已关闭'))
 state.setAttribute('role','status')
 const jobs=data.jobs||[]
 const count=s=>jobs.filter(j=>j.state===s).length
 el(top,'span',`运行中 ${count('进行中')}　待核对 ${count('停止待核')}　待复核 ${count('待项目鱼复核')}`)
 const expand=el(top,'button',fcBudget?'收起预算':'查看预算')
 expand.id='fc-budget'
 expand.setAttribute('aria-expanded',String(fcBudget))
 const button=el(top,'button',data.enabled?'关闭自动派工':'开启自动派工')
 button.type='button'
 button.id='fc-auto-toggle'
 button.disabled=fcPending||!!document.documentElement.dataset.preview
 button.onclick=()=>toggle(!data.enabled)
 const money=n=>(n/100).toFixed(2)+'\u00a0元'
 if(data.reason)el(panel,'p',data.reason,'attention')
 for(const item of data.pending||[]){
   const line=el(panel,'div','','fc-auto-line')
   el(line,'span',`鱼小小请示 · ${item.task} · ${item.reason}`,'attention')
   for(const extra of [item.extra,0]){
     const action=el(line,'button',extra?`今日追加 ${extra} 分`:'次日再办')
     action.disabled=button.disabled
     action.onclick=()=>toggle(null,item,extra)
   }
 }
 for(const j of jobs){
   const name=cache.get('fishcore').value.people[j.field]
   const a=el(panel,'a',`${j.task} · ${name} · ${j.payer}部委托 · ${j.state}`,'fc-job')
   a.href='#'+j.task+'/quality'
 }
 const detail=el(panel,'div')
 detail.hidden=!fcBudget
 expand.onclick=()=>{
   fcBudget=!fcBudget;detail.hidden=!fcBudget
   expand.textContent=fcBudget?'收起预算':'查看预算'
   expand.setAttribute('aria-expanded',String(fcBudget))
 }
 const grid=el(detail,'div','','fc-budgets')
 for(const {name,spent,held,limit,estimate,available,extra} of data.rows){
   const row=el(grid,'div','','fc-auto-line')
   row.setAttribute('role','group')
   row.setAttribute('aria-label','委托方：'+name+'部')
   el(row,'b',name+'部')
   el(row,'span','可用 '+money(available??limit-spent-held))
   el(row,'span','估算 '+(estimate?estimate+'\u00a0元':money(spent)))
   el(row,'span','预占 '+money(held))
   el(row,'span','日限 '+money(limit))
   if(extra)el(row,'span','含追加 '+money(extra))
 }
 el(detail,'small','DeepSeek 按委托部门、北京时间每日汇总峰价估算，非实付。GPT 不计入部门预算。')
 el(panel,'small','项目鱼交需求、验收条件和委托方 → 统筹鱼按档位、授权和依赖排单 → 项目鱼逐岗确认，自动执行架构、实现、独测、自查 → 项目鱼集成，质量部验收和回审 → 所有者决定。','fc-explain')
}
window.addEventListener('beforeunload',e=>{
 if(fcPending||[...fcDrafts.values()].some(fcDirty)){e.preventDefault();e.returnValue=''}
})
function fishCorePage(f){
 const data=cache.get('fishcore')?.value
 const preview=!!document.documentElement.dataset.preview
 if(!data){$('origin').textContent='无法读取 FishCore，请刷新工作台。';return}
 if(!fcMode){
   fcMode=Object.hasOwn(fcModes,sessionStorage.fcMode)?sessionStorage.fcMode:data.current
   if(Object.hasOwn(data.people,sessionStorage.fcOwner))fcOwner=sessionStorage.fcOwner
 }
 sessionStorage.fcMode=fcMode
 sessionStorage.fcOwner=fcOwner
 const mode=fcMode,original=data.sheets[mode]
 let state=fcDrafts.get(mode)
 if(!state||!fcDirty(state)&&state.saved.version!==original.version){
   state={saved:original,rows:structuredClone(original.rows),message:''}
   fcDrafts.set(mode,state)
 }
 const {saved,rows}=state,stale=saved.version!==original.version
 const people=data.people
 $('power').textContent=`公司运行 · ${fcModes[data.current]}`
 $('power').setAttribute('aria-label',`公司运行：${fcModes[data.current]}，切换档位`)
 $('origin').textContent=''
 $('matches').textContent=''
 const bar=el(list,'div','','fc-plan-bar')
 const label=el(bar,'strong','编辑方案')
 label.title='选择要编辑的档位，不切换公司运行档位'
 const tabs=el(bar,'div','','fc-tabs')
 tabs.setAttribute('role','group');tabs.setAttribute('aria-label','配置档位')
 function button(parent,text,fn,cls=''){
   const b=el(parent,'button',text,cls)
   b.type='button';b.onclick=fn;b.disabled=fcPending
   return b
 }
 function redraw(focus){
   if(page!=='fishcore')return
   show()
   if(focus)$(focus)?.focus({preventScroll:true})
 }
 const modeButtons={}
 for(const [id,name] of Object.entries(fcModes)){
   const b=button(tabs,name,()=>{fcMode=id;fcEdit='';redraw('tier-'+id)})
   b.id='tier-'+id;b.setAttribute('aria-pressed',String(mode===id))
   modeButtons[id]=b
 }
 const undo=button(bar,'撤销',()=>{
   if(!confirm(`放弃${fcModes[mode]}未保存的修改，重新读取已保存方案？`))return
   fcDrafts.delete(mode);refresh(true)
 })
 const save=button(bar,'保存本档',()=>send('preview'),'fc-primary')
 save.id='fc-save'
 const status=el(list,'p','','fc-status')
 status.setAttribute('role','status')
  const runtime=el(list,'div')
  list.prepend(runtime)
  const strip=el($('filters'),'div','','fc-strip')
  const quick=el(strip,'div','','fc-strip')
  const manage=button(strip,fcSettings?'收起设置':'运行设置',()=>{fcSettings=!fcSettings;redraw('fc-settings')})
  manage.id='fc-settings';manage.setAttribute('aria-expanded',fcSettings)
  const actions=el(list,'div','','fc-strip')
  actions.hidden=!fcSettings;runtime.hidden=!fcSettings
  list.prepend(actions)
  const exceptions=button(actions,'部门固定档位',()=>openPower(true))
  exceptions.id='fc-exceptions'
  exceptions.disabled=fcPending||!fullStatus
  const alarm=button(actions,'账户预警',openWarnings)
  alarm.id='fc-warnings'
  alarm.disabled=fcPending||!data.warnings
  function renderRuntime(){
   runtime.replaceChildren()
   quick.replaceChildren()
   const auto=data.automation,w=data.warnings
   el(quick,'span',auto?.enabled?'● 自动派工':'派工关闭',auto?.enabled?'fc-good':'attention')
   if(w?.fresh&&w.low)el(quick,'a','DeepSeek 余额偏低','attention').href='#assets'
   const issues=(auto?.pending.length||0)+(auto?.jobs.filter(j=>j.state!=='进行中').length||0)
   if(issues||auto?.reason)button(quick,issues?`${issues} 项待处理`:'已暂停',()=>{fcSettings=true;redraw('fc-settings')},'attention')
   if(w){
     const line=el(runtime,'div','',w.low&&w.fresh?'fc-reading attention':'fc-reading')
     el(line,'span',`DeepSeek 低于 ${w.fen/100} 元提醒`,'fc-limit')
     el(line,'span',`GPT ≤ ${w.gpt}% 切号`,'fc-limit')
   }
   if(data.automation)autoPanel(runtime,data.automation,async (enabled,item,extra)=>{
    const prompt=item?`${item.task} · ${item.reason}\n${extra?'仅今日追加 '+extra+' 分，计入该部门日限':'不追加，次日再核对'}。不会自动重发任务。`:
     enabled?'长期开启普通开发自动派工？仅执行已核对契约，按委托方计费。':'停止新自动派工？已发出的请求将继续核账。'
    if(fcPending||!confirm(prompt))return
   fcPending=true
   redraw()
   try{
     const res=await fetch('/api/automation',{method:'POST',headers:{'Content-Type':'application/json'},
        body:JSON.stringify(item?{request:item.id,extra,confirmed:true}:{version:data.automation.version,enabled,confirmed:true}),signal:AbortSignal.timeout(12000)})
     if(!res.ok)throw Error()
     data.automation=await res.json()
      state.message=item?(extra?'今日追加已登记，原任务需重新核对。':'已登记次日再办。'):enabled?'自动派工已开启':'自动派工已关闭'
      if(item)fcBudget=true
      await refresh(true)
   }catch{
      state.message='操作结果待核对，请刷新后查看。'
     await refresh(true)
   }finally{
     fcPending=false
     redraw('fc-auto-toggle')
   }
   })
  }
  renderRuntime()
  fcSync=fresh=>{
    if(!runtime.isConnected||fresh.sheets[mode].version!==saved.version||fresh.current!==data.current||fresh.directory?.day!==data.directory?.day||fresh.resources?.version!==data.resources?.version)return false
    const focus=runtime.contains(document.activeElement)&&document.activeElement.id
    data.automation=fresh.automation
    data.warnings=fresh.warnings
    data.runtime=fresh.runtime
    data.slot=fresh.slot;data.recent=fresh.recent
    renderRuntime()
    if(focus)$(focus)?.focus({preventScroll:true})
    return true
  }
 const layout=el(list,'div','','fc-layout')
  const nav=el(layout,'div','','fc-people')
  nav.setAttribute('role','group');nav.setAttribute('aria-label','选择员工')
  const picker=el(layout,'select','','fc-picker')
  picker.id='fc-picker';picker.setAttribute('aria-label','选择员工')
  picker.disabled=fcPending
  picker.onchange=()=>{
    fcOwner=picker.value;fcEdit='';fcFilter='all';f.q=query.value=''
    redraw('fc-picker')
  }
 const detail=el(layout,'div','','fc-detail')
 const term=f.q.trim()
  const matches=fcFind(rows,people,term)
 const selected=fcOwner
 for(const [id,name] of Object.entries(people)){
    const count=matches.filter(r=>r.owner===id).length
    el(picker,'option',`${name} · ${count}`).value=id
   const person=button(nav,name,()=>{
     fcOwner=id
      f.q=query.value='';fcEdit='';fcFilter='all'
     redraw('fc-'+id)
     $('fc-'+id)?.scrollIntoView({block:'nearest',inline:'nearest'})
   })
   person.id='fc-'+id
    person.setAttribute('aria-pressed',String(!term&&id===selected))
    el(person,'span',String(count))
  }
  picker.value=selected
 const top=el(detail,'div','','row')
  el(top,'h2',fcFilter==='dirty'?'本档修改':term?'搜索结果':people[selected],'fc-person-title')
  if(!term&&selected==='service')target(top,'勤务鱼 · 岗位能力','#tools/duties/service')
  function addDuty(owner){
   const id='new-'+crypto.randomUUID()
   rows.unshift({id,owner,title:'',note:'',enabled:false,model:'gpt',thinking:'default',line:'office'})
    fcOwner=owner;fcEdit=id;fcFilter='all';f.q=query.value='';state.message=''
   redraw('title-'+id)
   $('title-'+id)?.scrollIntoView({block:'nearest'})
  }
  if(term)button(top,'清除搜索',()=>{f.q=query.value='';redraw()})
  else if(data.custom_roles?.includes(selected))button(top,'＋ 新增',()=>addDuty(selected))
 const directory=data.directory
 if(!directory){el(detail,'p','模型目录正在更新，请稍后刷新。');save.disabled=true;return}
 const choices=directory.options
 const sources=Object.entries(directory.lines)
  const filtersBar=el(top,'select','','fc-filter')
  filtersBar.setAttribute('aria-label','筛选职责')
  const dirtyRow=r=>JSON.stringify(saved.rows.find(v=>v.id===r.id))!==JSON.stringify(r)
  const visible=matches.filter(r=>term||fcFilter==='dirty'||r.owner===selected)
  const custom=r=>r.id.startsWith('new-')&&data.custom_roles?.includes(r.owner)
  const kind=r=>custom(r)?(['tester','review'].includes(r.owner)?'fixed':'live'):data.kinds?.[r.id]||(data.allowed.includes(r.id)?'live':'missing')
  const gate=r=>data.gates?.includes(r.id)
  const eligible=r=>(custom(r)||data.allowed.includes(r.id)&&r.owner===r.id.split('.')[0])&&
    (kind(r)!=='fixed'||r.model==='gpt')&&['gpt','ds'].includes(r.model)&&
    r.line===(r.model==='gpt'?'office':'official')&&choices[r.model]?.[r.line]?.includes(r.thinking)
  const reserved=r=>r.id.endsWith('.other')&&kind(r)==='missing'
  const service=r=>kind(r)==='special'&&!fcReading(r)
  const badge=r=>{
    if(r.owner==='service')return kind(r)==='max'?'授权咨询':serviceLabel(kind(r))
    if(fcReading(r))return '公开分流'
    if(reserved(r))return '预留'
    if(service(r))return r.model==='none'?'程序执行':r.owner==='knowledge'?'知识规则':'统筹规则'
    if(gate(r)&&!r.enabled)return '阻止排单'
    return fcBadge(kind(r),r.enabled,eligible(r))
  }
  const groups={all:['全部',()=>true],live:['可派工',r=>eligible(r)&&r.enabled],
   local:['本机与主会话',r=>['local','lead'].includes(kind(r))],special:['业务规则',r=>kind(r)==='special'],
   reserved:['预留职责',reserved],
   notes:['待处理',r=>['已停用','尚未接入','配置未应用','阻止排单'].includes(badge(r))],dirty:['未保存',dirtyRow]}
  for(const [key,[label]] of Object.entries(groups)){
    el(filtersBar,'option',label).value=key
  }
  filtersBar.value=fcFilter
  filtersBar.onchange=()=>{fcFilter=filtersBar.value;fcEdit='';redraw('fc-filter')}
  filtersBar.id='fc-filter'
 const updates=[]
 function update(){
   for(const [id,b] of Object.entries(modeButtons)){
      b.textContent=fcModes[id]+(fcDrafts.has(id)&&fcDirty(fcDrafts.get(id))?' *':'')
   }
    const dirty=fcDirty(state)
    save.textContent=dirty?'预览保存':'保存'
    undo.hidden=save.hidden=!dirty&&!stale
   undo.disabled=fcPending||!dirty&&!stale
   save.disabled=fcPending||preview||!dirty||stale
   status.textContent=preview?'只读预览':stale?'其他窗口已保存新版本。当前草稿仍保留，请核对后重新读取。':state.message||(dirty?'本档有未保存修改，切换员工或档位会保留。':'')
   for(const refreshButton of updates)refreshButton()
 }
 async function send(action){
   if(fcPending||preview||stale)return
   if(action==='preview'){
     const bad=rows.find(r=>!r.title.trim())
     if(bad){
       state.message='请填写职责名称后再保存。'
        f.q=query.value='';fcOwner=bad.owner;fcEdit=bad.id;fcFilter='all';redraw('title-'+bad.id)
       $('title-'+bad.id)?.scrollIntoView({block:'center'})
       return
     }
   }else{
     const [verb,id]=action.split(':')
     const r=rows.find(x=>x.id===id)
     const base=saved.base.find(x=>x.id===id)
     const policy=fullStatus?.policy
     const affected=id.endsWith('.other')?data.reports?.[mode+'.'+base.owner]:policy?.active.filter(([task,,tier])=>tier===mode&&task!=='F99'&&!policy.dedicated.includes(task)&&policy.scopes[task]?.includes(base.owner)).map(x=>x[0])
     const target=verb==='reset'?fcDescription(base):fcDescription(r)
     if(!confirm(`${fcModes[mode]} · ${people[base.owner]} · ${base.title}\n${target}\n仅调整该档${id.endsWith('.other')?'临时任务实现与自查':'普通专业派工'}。相关进行中项目将升版，需重新派发并验证：${affected?.join('、')||'暂无已知项目'}。继续？`))return
   }
   fcPending=true;state.message='正在保存…';redraw()
   try{
     async function request(command){
       const res=await fetch('/api/fishcore',{method:'POST',headers:{'Content-Type':'application/json'},
         body:JSON.stringify({mode,version:saved.version,action:command,rows,confirmed:true}),signal:AbortSignal.timeout(12000)})
       const result=await res.json()
       if(!res.ok){
         state.message=result.error||'未保存，请核对后重试。'
         if(res.status===409)await refresh(true)
         return null
       }
       return result
     }
     let result=await request(action),message='派工设置已更新。'
     if(!result)return
     if(action==='preview'){
       const {updated,recorded,tasks,token}=result
       const name=id=>rows.find(r=>r.id===id)||saved.rows.find(r=>r.id===id)
       const describe=id=>`${people[name(id).owner]} · ${name(id).title}`
       const lines=[`${fcModes[mode]}：${updated.length} 项更新派工，${recorded.length} 项更新方案。`]
       for(const id of updated){
         const base=saved.base.find(r=>r.id===id)||name(id)
         const item=name(id)
         lines.push(`生效：${people[base.owner]} · ${base.title} → ${rows.some(r=>r.id===id)?item.candidates&&item.enabled?fcChain(item.candidates):fcDescription(item):'删除'}`)
       }
       for(const id of recorded)lines.push(`${badge(name(id))}：${describe(id)}${gate(name(id))?(name(id).enabled?' · 允许排单':' · 停止新排单'):' · 不改变运行模型'}`)
       if(Object.keys(tasks).length)lines.push('需升版并重新验证：'+Object.keys(tasks).join('、'))
       if(!confirm(lines.join('\n')+'\n确认保存？')){state.message='已取消，修改仍保留。';return}
       result=await request('commit:'+token)
       if(!result)return
       message=`${fcModes[mode]}已保存。`+(updated.length?`${updated.length} 项已更新派工。`:'')+(recorded.length?`${recorded.length} 项已更新方案。`:'')
     }
     data.sheets[mode]=result
     state.saved=result;state.rows=structuredClone(result.rows)
     state.message=message
     await refresh(true)
   }catch{state.message='保存结果未确认。草稿仍保留，请刷新核对。'}
   finally{fcPending=false;redraw()}
 }
 function changed(){state.message='';update()}
  const shown=visible.filter(groups[fcFilter][1])
  if(term)$('matches').textContent=`本档匹配 ${shown.length} 条职责`
  for(const r of shown){
    const box=el(detail,'div','','fc-duty')
    box.dataset.id=r.id
    const editing=fcEdit===r.id
    const info=service(r)||reserved(r)||['service'].includes(r.owner)
    const summary=button(box,'',()=>{
      fcEdit=editing?'':r.id
      const target=(editing||info?'edit-':'title-')+r.id
      redraw(target)
      $(target)?.closest('.fc-duty')?.scrollIntoView({block:'nearest'})
    },'fc-summary')
    summary.id='edit-'+r.id
    summary.setAttribute('aria-expanded',String(editing))
    const prefix=term||fcFilter==='dirty'?people[r.owner]+' · ':''
    el(summary,'b',prefix+(r.title||'未命名职责'))
    const current=saved.applied[r.id]||saved.base.find(x=>x.id===r.id)
    const summaryText=()=>{
      if(fcReading(r))return fcChain(fcCandidates(r,data))
      if(r.candidates)return !dirtyRow(r)&&!saved.applied[r.id]&&current?'运行：'+fcShort(current)+' · 方案未应用':r.enabled?fcChain(r.candidates):'已停用'
      if(current&&data.allowed.includes(r.id)&&!dirtyRow(r)&&fcDescription(current)!==fcDescription(r))return '运行：'+fcShort(current)+' · 方案：'+fcShort(r)
      return fcRowModel(r)
    }
    el(summary,'span',summaryText())
    const mark=()=>dirtyRow(r)?'未保存':badge(r)==='可派工'?'':badge(r)
    el(summary,'small',mark())
    el(summary,'span',editing?'收起':info?'查看':'编辑','fc-action')
    if(!editing)continue
   if(['service'].includes(r.owner)){
     const help=el(box,'div','','fc-foot')
     el(help,'small',r.note)
     target(help,'查看勤务鱼','#team/'+r.owner)
     target(help,'公司宪法','#tools/constitution')
     continue
   }
   const form=el(box,'div')
   form.hidden=info&&!dirtyRow(r)
   if(info){
     const canAdd=data.custom_roles?.includes(r.owner)
     const hints={
       planner:'临时需求由项目鱼在当前会话确认。',
       coordinator:'统筹鱼接收项目契约，按授权和依赖排单。',
       knowledge:'知识任务按资料来源和本机处理规则执行。'
     }
     const hint=fcDutyHint(r.id,canAdd)
     const text=reserved(r)&&!canAdd?`${hint}${hints[r.owner]||''}`:hint||
       (r.model==='none'?'由业务程序执行，不调用模型。':r.owner==='coordinator'?'统筹建议按任务风险选择模型。':'模型由'+(r.owner==='knowledge'?'知识':'通用')+'业务规则指定。')
     const help=el(box,'div','','fc-foot')
     el(help,'small',text)
     if(reserved(r)&&canAdd)button(help,'＋ 新增单步职责',()=>addDuty(r.owner)).disabled=preview||fcPending
     const editLabel=button(help,'改名称或备注',()=>{
       form.hidden=!form.hidden
       editLabel.setAttribute('aria-expanded',String(!form.hidden))
       if(!form.hidden)$('title-'+r.id).focus()
     })
     editLabel.setAttribute('aria-expanded',String(!form.hidden))
     box.append(form)
   }
   const header=el(form,'div','','fc-name')
   const title=el(header,'input')
   title.value=r.title;title.placeholder='填写职责名称';title.maxLength=120
   title.id='title-'+r.id;title.setAttribute('aria-label','职责名称')
   title.disabled=fcPending
   title.oninput=()=>{r.title=title.value;changed()}
   let refreshOutcome
   const dutyState=()=>r.enabled?'职责已启用':'职责已停用'
   const toggle=button(header,dutyState(),()=>{
     r.enabled=!r.enabled;toggle.textContent=dutyState();refreshOutcome?.()
     toggle.setAttribute('aria-pressed',String(r.enabled));changed()
   },'fc-toggle')
   toggle.setAttribute('aria-pressed',String(r.enabled))
   if(!data.allowed.includes(r.id)&&!gate(r)&&!custom(r))toggle.hidden=true
   if(gate(r))toggle.title='停用将阻止本档普通自动派工，不能跳过此步骤'
   const note=el(form,'input','','fc-note')
   note.placeholder='补充工作范围或条件';note.value=r.note;note.maxLength=300
   note.setAttribute('aria-label','职责说明');note.disabled=fcPending
   note.oninput=()=>{r.note=note.value;changed()}
   const fields=el(form,'div','','fc-fields')
   const routes=choices[r.model]||{[r.line]:[r.thinking]}
   const levels=routes[r.line]||[r.thinking]
   function field(key,label,options){
     const wrapper=el(fields,'label',label)
     const input=el(wrapper,'select')
     input.name=key;input.setAttribute('aria-label',label)
     for(const [v,text] of Object.entries(options))el(input,'option',text).value=v
     if(![...input.options].some(o=>o.value===r[key]))el(input,'option',(key==='model'?fcModelName(r.model):r[key])+'（旧值）').value=r[key]
     input.value=r[key];input.disabled=fcPending||input.options.length===1||
       (kind(r)==='fixed'&&!custom(r)&&['model','line','owner'].includes(key)&&eligible(r))||
       key==='owner'&&(!r.id.startsWith('new-')&&r.owner===r.id.split('.')[0]||!!r.candidates)
     input.onchange=()=>{
       r[key]=input.value
       if(key==='model'||key==='line'){
         const next=choices[r.model]
         r.line=pickEffort(Object.keys(next),r.line)
         r.thinking=pickEffort(next[r.line],r.thinking)
       }
       if(key==='owner'||key==='model'||key==='line'){
         fcOwner=r.owner;state.message=key==='owner'?'已移至'+people[r.owner]+'，待保存。':''
          if(!fcFind([r],people,f.q).length)f.q=query.value=''
          fcFilter='all'
         redraw()
         const moved=$('title-'+r.id)?.closest('.fc-duty')
         moved?.querySelector(`[name="${key}"]`)?.focus({preventScroll:true})
         moved?.scrollIntoView({block:'nearest'})
       }else changed()
     }
   }
   const options=(keys,labels)=>Object.fromEntries(keys.map(k=>[k,labels[k]||k]))
   field('owner','负责人',people)
   const editable=kind(r)==='live'&&(custom(r)||r.owner===r.id.split('.')[0])
   if(editable||fcReading(r)){
    if(fcReading(r)||!r.id.startsWith('new-'))fields.hidden=true
    refreshOutcome=fcEditor(box,r,data,button,(focus,error)=>{
     state.message=error||''
     if(!fcFind([r],people,f.q).length)f.q=query.value=''
     fcFilter='all';redraw(focus)
     $(focus)?.scrollIntoView({block:'nearest'})
    })
   }else if(kind(r)==='fixed'){
    field('model','固定模型',{gpt:fcModels.gpt})
    field('thinking','思考强度',options(levels,fcThinking))
    field('line','线路',{office:fcLines.office})
   }
   const receipt=data.recent?.find(x=>x.role===r.owner&&x.mode===mode&&(r.id===x.role+'.'+x.step||custom(r)&&x.step===r.id))
   if(receipt)el(box,'small',`最近 #${receipt.id} · ${receipt.task} · ${receipt.model} · ${receipt.alias} · ${receipt.reason||'单模型'} · ${receipt.state}`,'fc-common')
    const foot=el(info?form:box,'div','','fc-foot')
    const localSave=button(foot,'预览并保存本档',()=>send('preview'),'fc-primary')
    updates.push(()=>{
      localSave.disabled=save.disabled
      summary.children[0].textContent=prefix+(r.title||'未命名职责')
      summary.children[1].textContent=summaryText()
      summary.children[2].textContent=mark()
    })
   const base=saved.base.find(x=>x.id===r.id)
   if(info){
     fields.hidden=true
     el(foot,'small','只改显示文字，不改变任务执行。')
   }else if(data.allowed.includes(r.id)){
     const applied=saved.applied[r.id]
     const other=r.id.endsWith('.other')
     const compatible=eligible(r)
     const source=fcSource(r.id,saved.applied,data.runtime?.departments||{})
     el(foot,'small',`${compatible?'':'未应用 · '}${fcModes[mode]}${other?'临时任务':''} · ${source} · ${people[base.owner]}：${applied?.candidates?fcChain(applied.candidates):fcDescription(applied||base)}`)
     const apply=button(foot,'应用此条',()=>send('apply:'+r.id))
     const reset=applied&&button(foot,other?'恢复默认':'恢复跟随',()=>send('reset:'+r.id))
     updates.push(()=>{
       apply.hidden=fcDirty(state)||!compatible||['enabled','model','thinking','line','candidates'].every(k=>JSON.stringify((applied||base)[k])===JSON.stringify(r[k]))
       apply.disabled=preview||fcPending||stale
       apply.textContent='应用已存方案'
       if(reset)reset.disabled=preview||fcPending||stale||fcDirty(state)
     })
   }else if(custom(r)){
     el(foot,'small',`单步派工 · ${r.id}。${eligible(r)?'项目鱼须另行确认任务内容，不能替代正式交付。':'请选择授权模型与线路，质量部限 GPT。'}`)
   }else{
     const explanations={local:'由本机程序执行',lead:'由项目鱼主会话处理',missing:'尚未绑定执行器，保存不会发起调用'}
     el(foot,'small',explanations[kind(r)]+(gate(r)?'。停用会阻止本档新排单。':'。此处修改不替换执行方式。'))
     if(base)fields.hidden=true
   }
   if(!base)button(foot,'删除',()=>{
     if(r.title&&!confirm(`删除本档职责「${r.title}」？保存后生效。`))return
     rows.splice(rows.indexOf(r),1);state.message='';redraw()
   })
 }
  if(!shown.length)el(detail,'p','没有匹配的职责，请切换筛选或修改搜索。')
  if(fcSettings&&sources.length){
  const catalog=el(actions,'div','','fc-strip')
   for(const [id,s] of sources)button(catalog,`${fcLines[id]} · ${s.count}${s.ok?'':'（未更新）'}`,()=>{
     const names=Object.keys(choices).filter(m=>choices[m][id]&&m!=='none').map(fcModelName)
     const dlg=el(document.body,'dialog','','fc-catalog')
     button(dlg,'关闭',()=>dlg.close())
     el(dlg,'h2','模型目录 · 仅供查阅')
     names.forEach(n=>el(dlg,'div',n));dlg.onclose=()=>dlg.remove();dlg.showModal()
   })
  }
 update()
}
