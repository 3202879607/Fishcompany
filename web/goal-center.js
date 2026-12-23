;(()=>{
 const dialog=$('goals186'),input=$('gText'),submit=$('gSubmit'),check=$('gCheck')
 const status=$('gStatus'),budget=$('gBudget'),rows=$('gRows')
 let phase='edit',ticket=null,serial=0
 function move(event){
   const next=goalIntent(phase,event)
   if(!next)return false
   phase=next
   submit.disabled=['saving','checking'].includes(next)
   input.readOnly=$('gCancel').disabled=$('gClose').disabled=next==='saving'
   $('gReload').disabled=next!=='edit'
   submit.textContent={edit:'核对目标',checking:'核对中…',ready:'确认建档',saving:'建档中…'}[next]
   check.hidden=!['ready','saving'].includes(next)
   if(next==='edit'){ticket=null;check.replaceChildren()}
   return true
 }
 function paint(data){
   rows.replaceChildren();budget.replaceChildren()
   $('gCreate').hidden=!data.task||data.readonly||!data.roles.length
   $('gScope').textContent=data.task?`${data.task} · ${data.title} · 版本 ${data.revision}${data.readonly?' · 只读':''}`:'当前工作台未指定交办'
   $('gCount').textContent=data.task?`目标进度 · ${data.items.length} 项`:'尚未绑定交办'
   if(!data.task){
     el(budget,'p','在绑定交办的会话启动专用工作台，才能查看记忆或建档。')
     el(budget,'code','fish.py serve --port 18086 --goal-task 交办编号')
     return
   }
   const example=`让${data.roles[0]||'后端鱼'}学习外部等待，验收：独立复现迟到回执`
   input.placeholder=example
   $('gExample').textContent=`可选：${data.roles.join('、')}。仅填共享摘要，建档不会派工。`
   el(budget,'b',`本单待决定 · ${data.decisions.length} 笔预算申请`)
   for(const reason of data.decisions)el(budget,'p',reason)
   el(budget,'small',data.day+' · 部门共享日账')
   if(!data.budget.length)el(budget,'p','预算账未启用')
   for(const r of data.budget){
     const line=el(budget,'div','','gcost')
     el(line,'b',r.name+'部')
     for(const [label,value] of [['已用',r.spent],['预占',r.held],['可用',r.available]])
       el(line,'span',`${label} ${(value/100).toFixed(2)} 元`)
   }
   if(!data.items.length)el(rows,'p','本次委托暂无目标。')
   for(const g of data.items){
     const card=el(rows,'article'),bar=el(card,'div','','gbar')
     el(bar,'b',g.role+' · '+g.objective)
     const state={active:'进行中',paused:'已暂停',review:'待验收',stopped:'已终止'}[g.state]
     el(bar,'strong',`${state} · 已收证 ${g.steps.length}/${g.total}`)
     const meter=el(card,'progress')
     meter.max=g.total;meter.value=g.steps.length;meter.setAttribute('aria-label',g.objective+'已收证步骤')
     el(card,'p',(g.current?g.current+' · ':'')+g.next)
     el(card,'small','验收：'+g.criterion+' · '+g.name)
     const history=el(card,'div')
     for(const s of g.steps)el(history,'small',`${s.utc} UTC · ${s.step} · 已收证${s.failures.length?' · '+s.failures.join('、'):''}`)
     if(g.failures.length)el(history,'small','本步失败：'+g.failures.join('、'))
     if(g.revisit.length)el(history,'small','回看基线：'+g.revisit.join('、'))
     if(history.childElementCount){
       const toggle=el(card,'button','查看记忆')
       history.hidden=true
       toggle.setAttribute('aria-expanded','false')
       toggle.onclick=()=>{
         history.hidden=!history.hidden
         toggle.setAttribute('aria-expanded',String(!history.hidden))
         toggle.textContent=history.hidden?'查看记忆':'收起记忆'
       }
     }
   }
 }
 async function api(body){
   const res=await fetch('/api/goals',body?{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(body)}:{})
   if(res.status===409)throw Error((await res.json()).error)
   if(!res.ok)throw Error('读取失败，请核对当前绑定和权限后刷新。')
   return res.json()
 }
 async function load(){
   const id=++serial
   status.textContent='正在读取…'
   submit.disabled=true
   try{
     const data=await api()
     if(id!==serial)return
     paint(data);status.textContent='';submit.disabled=false
   }catch(e){
     if(id!==serial)return
     $('gCreate').hidden=true;rows.replaceChildren();budget.replaceChildren()
     $('gScope').textContent=$('gCount').textContent=''
     status.textContent=e.message
   }
 }
 $('openGoals').onclick=()=>{
   $('gCreate').hidden=true;rows.replaceChildren();budget.replaceChildren()
   $('gScope').textContent=$('gCount').textContent=''
   dialog.showModal();dialog.scrollTop=0;load()
 }
 $('gReload').onclick=load
 function closeCenter(){
   if(!move('cancel'))return
   serial++;input.value='';dialog.close();$('openGoals').focus()
 }
 dialog.oncancel=e=>{e.preventDefault();closeCenter()}
 $('gClose').onclick=closeCenter
 $('gCancel').onclick=()=>{serial++;move('cancel');status.textContent='已取消，未建档。';input.focus()}
 input.oninput=()=>{
   if(phase!=='edit'){serial++;move('input')}
   status.textContent=''
 }
 submit.onclick=async()=>{
   const saving=phase==='ready',text=input.value
   if(!move(saving?'confirm':'preview'))return
   const id=++serial
   status.textContent=''
   try{
     const r=await api({text,approve:ticket?.approve||''})
     if(id!==serial)return
     if(!saving){
       ticket=r
       el(check,'strong',`${r.task} · 版本 ${r.revision} · ${r.role}`)
       el(check,'p',r.objective)
       el(check,'p','验收：'+r.criterion)
       el(check,'small',(r.steps.length===4?'学习目标 · ':'通用目标 · ')+r.steps.join(' → ')+' · 仅建档')
       move('ok');submit.focus()
       return
     }
     const data=await api()
     if(id!==serial)return
     const goal=data.items?.find(g=>g.name===r.name)
     if(!goal||r.name!==ticket.name||goal.role!==ticket.role||goal.objective!==ticket.objective||
        goal.criterion!==ticket.criterion||data.task!==ticket.task)throw Error('目标读回不一致')
     paint(data);move('ok');input.value=''
     status.textContent=(r.reused?'已存在，未重复创建：':'已建档：')+goal.role+' · '+goal.objective
     status.focus()
   }catch(e){
     if(id!==serial)return
     move('error')
     status.textContent=saving?'未确认建档结果，请刷新进度核对原目标。'+e.message:e.message
     input.focus()
   }
 }
})()
