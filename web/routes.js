let viewID='',previousHash=''
// Save only the link that opened this task, on its originating history entry.
document.addEventListener('click',event=>{
 const a=event.target.closest('.queue .job,.tracking-links a')
 if(a&&!event.defaultPrevented&&!event.metaKey&&!event.ctrlKey&&!event.shiftKey){
   history.replaceState({...history.state,workReturn:{from:location.hash,to:a.hash,y:scrollY}},'')
 }
})
function splitView(hash){
 const i=hash.indexOf('!')
 const main=(i<0?hash:hash.slice(0,i))||'home'
 try{return [main,i<0?'':decodeURIComponent(hash.slice(i+1))]}
 catch{return [main,'']}
}
function navigate(changed){
 previousHash=location.hash.slice(1)||'home'
 ;[route,viewID]=splitView(previousHash)
 const hash=route
 ;[page,detail]=hash.split('/')
 if(changed&&page==='fishcore'&&detail&&Object.hasOwn(cache.get('fishcore')?.value?.people||{},detail)){
   fcOwner=detail;sessionStorage.fcOwner=detail;fcEdit='';fcFilter='all'
   const [,,mode,duty]=hash.split('/')
   if(cache.get('fishcore').value.sheets[mode]?.rows?.some(r=>r.owner===detail&&r.id===duty)){
    fcMode=mode;fcEdit=duty;query.value=''
    requestAnimationFrame(()=>{
     const entry=$('edit-'+duty)
     entry?.focus({preventScroll:true})
     entry?.scrollIntoView({block:entry.closest('.fc-duty')?.querySelector('.fc-pick')?'start':'center'})
    })
   }
 }
 if(/^[A-Z][A-Za-z0-9_-]*$/.test(page))page='work'
 if(!Object.hasOwn(labels,page))page='home'
  if(page==='abilities')page='structure'
  $('power').hidden=page!=='fishcore'||!fullStatus
 const active=deskNav(page).find(r=>r[2])[0]
 for(const a of tabs.children)a.setAttribute('aria-current',String(a.hash==='#'+active))
 $('office').hidden=page!=='work';$('catalog').hidden=['work','home'].includes(page)
 $('desk').hidden=page!=='home'
 const sub=$('subnav')
 sub.replaceChildren()
  for(const key of active==='team'?['team','fishcore','tools','assets','audit']:[]){
   target(sub,labels[key],'#'+key).setAttribute('aria-current',String(key===(companyArea(page)||page)))
 }
 document.title=labels[page]+' · 鱼鱼公司'
 if(page==='work'){if(fullStatus){render();document.title=$('title').textContent+' · 鱼鱼公司'}}
 else if(page==='home'){if(overview)home()}
  else if((lib||['team','assets','database','fishcore'].includes(page))&&(!['team','audit'].includes(page)||fullStatus)&&(!['structure','services'].includes(page)||portfolio)){
   if(!filters.has(route))filters.set(route,{q:'',kind:page==='assets'&&['models','calls','accounts','devices','data'].includes(detail)?detail:'',day:''})
   const f=filters.get(route)
   query.value=f.q;query.placeholder=({abilities:'搜索能力名称或用途',team:'搜索员工、职责或事项',tools:'搜索工具、归属或说明'})[page]||'搜索标题、原号或方向'
   if(['assets','database','migration','services'].includes(page))query.placeholder='搜索账号、模型、设备或业务名称'
   if(route==='assets/models')query.placeholder='搜索配置、线路或岗位'
    if(page==='fishcore')query.placeholder='搜员工、职责、模型'
    if(page==='structure')query.placeholder='搜索项目、目标或交办'
   if(page==='audit')query.placeholder='搜索交办、状态或授权岗位'
   select.replaceChildren();el(select,'option','全部原岗位').value=''
   const options=[...new Set((lib?.tools||[]).flatMap(x=>x.roles))]
   for(const v of options)el(select,'option',v).value=v
   select.value=options.includes(f.day)?f.day:''
    show()
    if(changed&&page==='structure')list.querySelector('.return-list')?.focus({preventScroll:true})
   if(page==='courses'&&detail&&lib.courses.some(c=>c.id===detail)&&$(detail)&&changed)$(detail).scrollIntoView({block:'center'})
   if(page==='tools'&&['evaluate','maintain'].includes(detail)&&seenDraftRoute!==route){
     seenDraftRoute=route
     const [,,kind,id]=route.split('/')
     const r=lib.tools.find(x=>x.kind===kind&&encodeURIComponent(x.id)===id)
     const action=detail==='evaluate'?'评测':detail==='maintain'?'维护':''
     if(r?.drafts?.[action])draftTool(r,action)
     else $('origin').textContent='当前批次未找到对应能力，请重新核对来源。'
   }else if(!detail)seenDraftRoute=''
 }else{
   $('heading').textContent='暂时无法读取，请重试'
   $('origin').textContent=''
   query.parentElement.hidden=$('filters').hidden=$('back').hidden=true
 }
 if(changed&&(viewID||!detail||page!=='courses'))window.scrollTo(0,0)
 const back=history.state?.workReturn
 if(changed&&back?.from===location.hash&&(page==='home'||page==='work')){
   const links=document.querySelectorAll(page==='home'?'.queue .job':'.tracking-links a')
   const previous=[...links].find(a=>a.hash===back.to)
   if(previous){
     window.scrollTo(0,back.y)
     previous.focus({preventScroll:true})
     previous.scrollIntoView({block:'nearest'})
   }
 }
}
const feeds={
 fishcore:['/api/fishcore','FishCore 设置'],
 resources:['/api/resources','现用资源'],
 departments:['/api/departments','部门分账'],
 portfolio:['/api/portfolio','项目进展'],
 overview:['/api/overview','工作摘要'],status:['/status','交办详情'],
 library:['/library','项目与历史目录']
}
const cache=new Map()
let activeRequest
async function readFeed(key,signal,force){
 if(!force&&key!=='overview'&&cache.has(key))return false
 const tag=cache.get(key)?.tag
 const headers=tag?{'If-None-Match':tag}:{}
 const res=await fetch(feeds[key][0],{signal,headers})
 if(res.status===304&&cache.has(key))return false
 if(!res.ok)throw Error()
 const text=await res.text()
 if(signal.aborted)throw Error()
 if(cache.get(key)?.text===text)return false
 const value=JSON.parse(text)
 if(key==='library'&&(!value.reports||!value.courses))throw Error()
 if((key==='status'||key==='overview')&&(!value.policy||!value.tasks))throw Error()
  cache.set(key,{text,value,tag:res.headers.get('ETag')})
 return true
}
function notice(text){
 $('notice').hidden=!text
 $('notice').firstElementChild.textContent=text
}
async function refresh(force=false,tick=false){
 if(tick)document.querySelectorAll('.reminder-meta [data-since]').forEach(updateReminderAge)
 if(tick&&activeRequest)return
 activeRequest?.abort()
 const controller=activeRequest=new AbortController()
 const signal=AbortSignal.any([controller.signal,AbortSignal.timeout(8000)])
 const hash=location.hash.slice(1)||'home',changed=previousHash!==hash
  const key=splitView(hash)[0].split('/')[0],work=key==='work'||/^[A-Z][A-Za-z0-9_-]*$/.test(key)
 const catalog=Object.hasOwn(labels,key)&&!['work','home'].includes(key)
 const search=!catalog&&!work&&!!$('global').value.trim()
   const keys=['overview']
   if(key==='fishcore'){
     if(!tick)keys.push('fishcore','status')
     else if(!fcPending)keys.push('fishcore')
   }
   if(['assets','database'].includes(key))keys.push('resources')
   if(splitView(hash)[0]==='team/coordinator')keys.push('departments','resources')
 if(work||['team','tools','audit'].includes(key)||search)keys.push('status')
 if(work||['structure','abilities','services'].includes(key)||search)keys.push('portfolio')
  if((catalog&&!['assets','database','fishcore'].includes(key))||search)keys.push('library')
 const errors=[],updated=new Set()
 try{
   $('refresh').setAttribute('aria-busy',String(!tick))
   if(!tick)$('sync').textContent='正在同步…'
   await Promise.all(keys.map(async k=>{
       try{if(await readFeed(k,signal,force||k==='fishcore'||k==='resources'||k==='departments'||k==='portfolio'||changed&&(k==='status'||k==='library'&&page==='home')))updated.add(k)}
      catch{
         if(!controller.signal.aborted&&['resources','departments'].includes(k)&&cache.delete(k))updated.add(k)
        errors.push(feeds[k][1])
      }
   }))
   if(controller.signal.aborted)return
    overview=cache.get('overview')?.value
    portfolio=cache.get('portfolio')?.value
   fullStatus=cache.get('status')?.value
   lib=cache.get('library')?.value
    if(tick&&updated.has('overview')&&(work||key==='team'||key==='audit')){
     try{
       if(await readFeed('status',signal,true))updated.add('status')
       fullStatus=cache.get('status')?.value
     }catch{errors.push('交办详情')}
     if(controller.signal.aborted)return
   }
   data=work||key==='team'||key==='tools'?fullStatus||overview:overview||fullStatus
   const policy=overview?.policy||fullStatus?.policy
    $('power').disabled=!policy||saving
   notice(errors.length?errors.join('、')+'读取失败，已保留可用内容。':'')
   if(!changed&&tick&&key==='fishcore'&&updated.has('fishcore')&&fcSync&&!fcPending){
     if(fcSync(cache.get('fishcore').value))return
   }
   if(changed||updated.size||force){
       if(!changed&&tick&&catalog&&!updated.has('library')&&!updated.has('status')&&!updated.has('portfolio')
           &&!updated.has('resources')&&!updated.has('departments')&&!updated.has('fishcore')&&!(key==='team'&&updated.has('overview')))return
     if(changed){
       list.replaceChildren()
       if(catalog&&(!lib||key==='team'&&!fullStatus))$('heading').textContent='暂时无法读取，请重试'
     }
     const restore=changed?null:rememberFocus()
     navigate(changed)
     restore?.()
   }
  }catch(e){errors.push('页面');notice('页面更新失败，请重试。');console.error(e)}
 finally{
   if(controller===activeRequest){
      activeRequest=null
      $('refresh').setAttribute('aria-busy','false')
      $('sync').textContent=(errors.length?'同步不完整 · ':'摘要检查 · ')+new Date().toLocaleTimeString()
   }
 }
}
let editing,draft,departmentView,saving=false,stale=false
const staffNames={backend:'后端鱼',frontend:'前端鱼',designer:'设计鱼',knowledge:'小小鱼'}
const stepNames={understand:'理解项目',research:'社区研读',implement:'实现',selfcheck:'自查'}
const preparation=step=>step==='understand'||step==='research'
function editDepartment(root,config,mode,change){
  const state=Object.fromEntries(Object.entries(config).filter(([,v])=>v!==''))
  const levels=[['','跟随项目档位'],['performance','高档'],['balanced','中档'],['economy','低档']]
  const models=[['','跟随部门'],['gpt','GPT'],['ds','DS']]
  const departments=[
    ['dev','开发部',['backend','frontend','designer']],
    ['knowledge','知识部',['knowledge']]
  ]
  const outputs=[]
  function field(parent,key,title,options,visible=title){
    const label=el(parent,'label',visible,'department-field')
    const input=el(label,'select','')
    input.name=key
    input.setAttribute('aria-label',title)
    for(const [value,text] of options)el(input,'option',text).value=value
    input.value=state[key]||''
    input.onchange=()=>{
      if(input.value)state[key]=input.value
      else delete state[key]
      update()
      change({...state})
    }
  }
  function update(){
    for(const {role,step,output} of outputs)
      output.textContent='默认模型：'+(choice(state,mode,role,step)==='ds'?'DS':'GPT')
  }
  for(const [dept,title,roles] of departments){
    const section=el(root,'fieldset','')
    el(section,'legend',title)
    field(section,dept,title+'档位',levels,'部门档位')
    el(section,'small',roles.map(role=>staffNames[role]).join('、'))
    for(const role of roles){
      if(!Object.keys(stepNames).some(step=>config[role+'.'+step]))continue
      const row=el(section,'div','','department-role')
      el(row,'b',staffNames[role])
      for(const [step,text] of Object.entries(stepNames)){
        if(!config[role+'.'+step])continue
        const cell=el(row,'div','')
        field(cell,role+'.'+step,staffNames[role]+text,preparation(step)?[['','跟随架构'],...models.slice(1)]:models,text)
        outputs.push({role,step,output:el(cell,'output','','department-model')})
      }
    }
  }
  el(root,'small','架构和质量固定使用 GPT')
  update()
}
function choice(cfg,mode,role,step){
  if(preparation(step))return cfg[role+'.'+step]||'gpt'
  const level=cfg[role==='knowledge'?'knowledge':'dev']||mode
  return cfg[role+'.'+step]||(level==='economy'||level==='balanced'&&step==='selfcheck'?'ds':'gpt')
}
function impact(){
  const special=editing.dedicated||[]
  const mode=document.querySelector('input[name=power]:checked').value
  const affected=editing.active.filter(([id,,base])=>{
    if(special.includes(id))return false
    if(!departmentView)return base!==mode
    return (editing.scopes?.[id]||[]).some(role=>Object.hasOwn(staffNames,role)&&
      Object.keys(stepNames).some(step=>choice(editing.departments,base,role,step)!==choice(draft,base,role,step)))
  }).map(x=>x[0])
  $('impact').textContent=`${affected.length?`${affected.length} 个项目需升版并重新派发、验证：${affected.join('、')}。`:'无进行中项目需要升版。'}${special.length?'保留专项：'+special.join('、')+'。':''}`
  if(!departmentView){
    const sheet=cache.get('fishcore').value.sheets[mode]
    const names=sheet.base.filter(r=>Object.hasOwn(sheet.applied,r.id)).map(r=>`${staffNames[r.owner]} · ${r.title}`)
    const defaults=Object.entries(editing.departments).map(([key,v])=>{
      const [role,step]=key.split('.')
      return (step?staffNames[role]+stepNames[step]:role==='dev'?'开发部':'知识部')+'：'+(fcModes[v]||fcModels[v])
    })
    $('fcOverrides').textContent=[defaults.length?'跨档例外：'+defaults.join('、'):'',names.length?'优先使用本档单独设置：'+names.join('、'):''].filter(Boolean).join('。')||'所选档位没有单独设置。'
    $('apply').disabled=!!document.documentElement.dataset.preview||stale||saving||(!affected.length&&editing.mode===mode)
    $('apply').textContent='切换到'+fcModes[mode]
  }
}
$('globalPanel').onchange=impact
function changes(next){
  draft=next
  const old=editing.departments||{}
  const label=v=>modeName[v]||({gpt:'GPT-6.3',ds:'DeepSeek'})[v]||'跟随'
  const diff=[]
  for(const key of new Set([...Object.keys(old),...Object.keys(next)])){
    if(old[key]===next[key])continue
    const [role,step]=key.split('.')
    const name=step?staffNames[role]+stepNames[step]:role==='dev'?'开发部':'知识部'
    diff.push(`${name}：${label(old[key])} → ${label(next[key])}`)
  }
  $('deptChanges').textContent=diff.length?diff.join('；'):'未修改'
  $('apply').disabled=!!document.documentElement.dataset.preview||stale||departmentView&&!diff.length
  impact()
}
function renderDepartments(next){
  $('deptEditor').replaceChildren()
  editDepartment($('deptEditor'),next,editing.mode,changes)
  changes(next)
}
function switchPanel(dept){
  departmentView=dept
  $('deptPanel').hidden=!dept
  $('globalPanel').hidden=dept
  $('apply').textContent=dept?'保存跨档例外':'确认切换'
  if(document.documentElement.dataset.preview)$('apply').textContent='验收预览 · 不保存'
  changes(draft)
}
$('inheritAll').onclick=()=>renderDepartments({})
$('power').onclick=()=>openPower(false)
function openPower(dept){
 if(saving||fcPending||page!=='fishcore'||!fullStatus)return
 editing=cache.get('fishcore').value.runtime||fullStatus.policy
 stale=false
 $('modeTitle').textContent=dept?'部门固定档位':'切换公司档位 · 当前'+fcModes[editing.mode]
 document.querySelector(`input[name=power][value="${editing.mode}"]`).checked=true
 $('problem').textContent=''
 renderDepartments({...editing.departments})
 switchPanel(dept)
 $('settings').showModal()
 $('modeTitle').focus()
 $('settings').scrollTop=0
}
$('settings').oncancel=e=>{if(saving)e.preventDefault()}
$('cancel').onclick=()=>$('settings').close()
$('apply').onclick=async()=>{
  if(saving||stale||$('apply').hidden)return
  const mode=document.querySelector('input[name=power]:checked').value
  const body=departmentView?{departments:draft}:{mode}
  saving=true
  $('settings').querySelectorAll('button,input,select').forEach(n=>n.disabled=true)
  try{
    const result=await fetch(departmentView?'/departments':'/mode',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({...body,version:editing.version,confirmed:true}),signal:AbortSignal.timeout(12000)})
   if(!result.ok)throw Error(result.status===409?'版本变化或有在途请求，未切换。请刷新后重新打开。':'切换失败，请核对本机连接。')
   if(!departmentView&&!fcDirty(fcDrafts.get(fcMode))){fcMode=mode;fcEdit=''}
   $('settings').close();await refresh(true)
  }catch(e){stale=true;$('problem').textContent=e.message.startsWith('版本')?e.message:'保存结果待核实，请刷新后核对设置。'}
  finally{
    saving=false
    $('power').disabled=!fullStatus?.policy
    $('settings').querySelectorAll('button,input,select').forEach(n=>n.disabled=false)
    if($('settings').open)$('apply').disabled=true
  }
}
query.oninput=()=>{if(lib||['assets','database','fishcore'].includes(page)){
 if(page==='fishcore'){fcEdit='';fcFilter='all'}
 filters.get(route).q=query.value;show()
}}
select.onchange=()=>{filters.get(route).day=select.value;show()}
$('task').onchange=()=>{location.hash=$('task').value+(detail?'/'+detail:'')}
window.onhashchange=()=>{
  if($('settings').open)$('settings').close()
  refresh()
}
$('retry').onclick=$('refresh').onclick=()=>refresh(true)
refresh()
setInterval(()=>{if(!document.hidden)refresh(false,true)},30000)
