function renderLinks(box,task,tasks){
 const parent=tasks.find(item=>item.id===task.relatedMain)
 if(parent)target(box,`所属主单：${parent.id} ${parent.title}`,'#'+parent.id)
 for(const child of tasks){
   if(child.relatedMain!==task.id)continue
   const link=target(box,`${child.id} · ${child.trackingNote||trackingLabel(child)}`,'#'+child.id)
   el(link,'span',child.title)
 }
}
function trackingLabel(t){
 if(t.parentId)return '已归入 '+t.parentId
 if(t.childIds?.length)return `进行中 · 关联 ${t.relatedIds.length} 项`
 return t.tracking||t.state
}
function workTabs(id,view){
 const active=['quality','receipts','usage'].includes(view)?view:''
 return [['#'+id,'工作记录',active===''],['#'+id+'/quality','岗位与质量',active==='quality'],
         ['#'+id+'/receipts','协作回执',active==='receipts'],['#'+id+'/usage','今日用量',active==='usage']]
}
function workItem(tasks, key, selected) {
  if (key !== 'work') return tasks.find(task => task.id === key) ?? null;
  return tasks.find(task => task.id === selected) ?? tasks[0] ?? null;
}
function receiptLabel(code) {
  switch (code) {
    case 'stale': return '需复验';
    case 'missing': return '缺回执';
    case 'match': return '构建匹配';
    case 'legacy': return '无授权记录';
    default: return '待核对';
  }
}
function render(){
 const key=route.split('/')[0],t=workItem(data.tasks,key,$('task').value)
 const usage=$('usage'), runs=$('runs'), progress=$('progress');
 document.querySelector('.work-detail .tracking-links')?.remove()
 for(const node of [usage,runs,progress,$('task')])node.replaceChildren();
 if(!t){
   $('task').hidden=true
   $('title').textContent=key==='work'?'暂无公司事项':'未找到交办 '+key
   $('state').textContent=$('goal').textContent=''
   $('worklist').replaceChildren()
   $('worktabs').replaceChildren()
   target($('worktabs'),'返回工作台','#home')
   return
 }
 for(const item of data.tasks)el($('task'),'option',item.id+' · '+item.title).value=item.id;
 $('task').hidden=data.tasks.length<2;
 $('title').textContent=t?.title||'暂无公司事项';
 if(t.relatedMain||t.relatedIds?.length){
   const links=document.createElement('div')
   links.className='tracking-links'
   links.setAttribute('role','navigation')
   links.setAttribute('aria-label','关联交办')
   $('goal').after(links)
   renderLinks(links,t,data.tasks)
 }
  $('state').textContent=`${t.id}　/　v${t.revision}　·　${trackingLabel(t)}`;
  if(t.trackingNote)el($('state'),'div',t.trackingNote)
  if(t.qualityReason)el($('state'),'div','测试鱼补验 · '+t.qualityReason+'；评审鱼回审')
  if(t.ownerDecision)el($('state'),'div','待你决定 · '+t.ownerDecision,'attention')
 el(usage,'h2','今日员工调用');
 el(usage,'div',data.cap===null?`${data.used} 次`:`${data.used} / ${data.cap} 次`,'count');
  el(usage,'small',data.day+(data.cap===null?' · 公司不限次数，部门预算见 FishCore':' · 已占用 / 日上限'));
 const all=data.tasks.flatMap(x=>x.runs).filter(r=>r.day===data.day);
 const known=all.filter(r=>r.input!==null);
 const sum=k=>known.reduce((v,r)=>v+r[k],0);
 for(const [label,num] of [['输入（含缓存）',sum('input')+sum('cached')+sum('written')],['输出',sum('output')]]){
   const row=el(usage,'p','','row');el(row,'span',label);el(row,'b',known.length?num.toLocaleString():'—','right')
 }
 for(const model of new Set(known.map(r=>r.model))){
   const local=model.startsWith('qwen');
   const group=known.filter(r=>r.model===model);
   const total=group.reduce((v,r)=>v+r.input+r.output+r.cached+r.written,0)
   el(usage,'p',`${local?'本机 Qwen':model} · ${total.toLocaleString()} Token`,'tag')
   if(!local)el(usage,'small',`缓存读取 ${group.reduce((v,r)=>v+r.cached,0)} Token`)
   if(group.every(r=>r.estimate_cny)){
     const cost=i=>group.reduce((v,r)=>v+Number(r.estimate_cny[i]),0).toFixed(5)
     el(usage,'p',`预计 ¥${cost(0)} – ¥${cost(1)}`)
     el(usage,'small','按空闲至高峰单价估算，实付以服务商为准')
   }
 }
 el(usage,'p',`用量未知 ${all.length-known.length} 次`,'attention')
 el(usage,'footer','只统计本公司派发的辅助请求。主会话与外部协助另计。页面刷新不调用模型。')
  if(t.state==='待所有者验收'){
    const item=overview?.tasks.find(x=>x.id===t.id&&x.revision===t.revision)
    $('state').append(' · '+receiptLabel(item?.receipt))
  }
 for(const p of portfolio?.projects||[]){
   if(p.ids.includes(t.id))target($('state'),'　'+p.name,'#structure/'+p.id)
 }
 const tabbar=$('worktabs')
 tabbar.replaceChildren()
 for(const [href,label,active] of workTabs(t.id,detail))target(tabbar,label,href).setAttribute('aria-current',String(active))
 runs.hidden=detail!=='receipts';usage.hidden=detail!=='usage'
 progress.hidden=!runs.hidden||!usage.hidden
 const menu=$('worklist'),top=menu.scrollTop
 menu.replaceChildren()
 for(const item of workRows(data.tasks,'')){
   const a=target(menu,'','#'+item.id+(detail?'/'+detail:''))
   a.setAttribute('aria-current',String(item===t))
   el(a,'small',item.id+' · '+trackingLabel(item));el(a,'span',item.title)
 }
 menu.scrollTop=top
 const selected=menu.querySelector('[aria-current=true]')
 if(selected&&(selected.offsetTop<top||selected.offsetTop+selected.offsetHeight>top+menu.clientHeight))
   menu.scrollTop=selected.offsetTop
 $('task').value=t.id;
 const m=t.mandate
 $('goal').textContent=`${m?m.lead+'　/　':''}${t.scope}　·　${modeName[t.mode]}${m?.paused?' · 已暂停':m?.expires<data.day?' · 授权已过期':''}`
 const policy=data.routes[t.mode], proof=t.evidence[0]
 if(t.relatedIds?.length){
    const alerts=(overview?.steward?.alerts||[]).filter(a=>a.category!=='普通通知'&&t.relatedIds.includes(a.task))
   if(alerts.length){
     el(progress,'h3',`关联交办提醒 · ${alerts.length}`)
     for(const item of alerts)target(progress,`${item.task} · ${item.reason}`,'#'+item.task+'/receipts','owner-alert')
   }
 }
 if(m?.max_calls===-1)el(progress,'small',`岗位范围内不限次数 · 截至 ${m.expires}`)
 if(t.integration && detail==='quality')renderIntegration(el(progress,'section','','integration'),t.integration)
 const q=t.triage
  target(progress,'统筹鱼 · 本地分流','#team/coordinator')
  if(t.queue?.length){
    el(progress,'h3','统筹鱼排单 · '+t.queue[0].payer+'部委托')
    for(const item of t.queue)el(progress,'p',data.roles[item.field]+' · '+item.state)
  }
  if(t.plan||t.dispatch?.length){
    const toggle=el(progress,'button','本机统筹预览','dispatch-toggle')
    const panel=el(progress,'div','','dispatch-panel')
    panel.id='dispatchPlan'
    toggle.setAttribute('aria-controls',panel.id)
    function display(open){
      panel.hidden=!open
      toggle.setAttribute('aria-expanded',String(open))
      toggle.textContent=open?'收起统筹预览':'本机统筹预览'
      if(open&&!panel.childElementCount){
        if(t.plan)renderPlan(panel,t.plan)
        if(t.dispatch?.length){
          el(panel,'h3','普通岗位配置与限制 · 不含临时「其他」')
          showDispatch(panel,t.dispatch)
        }
      }
    }
    display(dispatchOpen.has(t.id))
    toggle.onclick=()=>{
      if(panel.hidden)dispatchOpen.add(t.id)
      else dispatchOpen.delete(t.id)
      display(panel.hidden)
    }
  }
 el(progress,'p',`默认技术复核：${q.route} · 当前版本 ${q.flows} 个流程 / ${q.checked} 已自查 / ${q.signed} 已签署`)
 for(const [role,title,step,key] of [['tester','项目整体验收','acceptance','test_run'],['review','回审','review','review_run']]){
   const row=el(progress,'div','','row')
   target(row,`${data.roles[role]} · ${title}`,'#team/'+role)
   el(row,'small',`质量部固定 ${modelName(policy[step])} · `+(proof?`最近提交 v${proof.revision} #${proof[key]}`:'尚无提交回执'))
 }
 for(const s of t.squads||[]){
   const box=el(progress,'div','','record')
   box.id='flow'+s.id
   el(box,'h2',`${data.roles[s.field]}　/　第 ${s.round} 轮 · v${s.revision}　${s.verdict?'已复核':'进行中'}`)
   el(box,'small',`集成负责人 · 项目鱼（${s.lead}）　/　流程 #${s.id}`)
   const proposals=t.runs.filter(r=>r.revision===s.revision&&r.role===s.field&&r.brief?.startsWith('架构设计：')&&r.id<s.members[0]?.run)
   for(const proposal of proposals){
     const item=el(box,'div','');item.id='architecture'+s.id+'-'+proposal.id
     el(item,'b',`${data.roles[s.field]} · 同版架构方案 #${proposal.id} · ${proposal.state}`)
     el(item,'p',proposal.answer||'尚无方案')
   }
   const pair=el(box,'div','','pair')
   for(const member of [s.members[0],s.selfcheck&&{...s.selfcheck,seat:'selfcheck',served:s.selfcheck.model},s.members[1]].filter(Boolean)){
     const card=el(pair,'div','')
     const who=member.seat==='test'?'tester':s.field
     el(card,'a',`${data.roles[who]} · ${{implement:'实现',test:'独立测试',selfcheck:'自查'}[member.seat]} #${member.run}`).href='#team/'+who
     el(card,'small',member.served||t.runs.find(r=>r.id===member.run)?.model||'未上报')
     el(card,'p',member.state)
   }
   if(s.files.length)el(box,'small',`已采用　${data.roles[s.field]}：${s.files[0]}　测试鱼：${s.files[1]}`)
   const replaced=t.squads.some(other=>other.field===s.field&&other.id>s.id)
   el(box,'p',replaced?'历史轮次 · 已有后续流程':s.verdict||'尚未完成复核',replaced?'':s.verdict?'tag':'attention')
 }
 if(detail!=='quality')progress.replaceChildren()
 if(detail==='quality'||detail==='usage')return
 for(const e of t.evidence||[]){
   const box=el(progress,'div','','record');el(box,'h2',`v${e.revision} · 验证回执和交付版本`,'tag')
   box.id='proof'+t.id+'v'+e.revision
   el(box,'p',e.report);el(box,'small','材料 SHA-256 · '+e.sha)
 }
 for(const e of t.events){
   const box=el(progress,'div',''), row=el(box,'div','','row')
   el(row,'b',e.source);el(row,'time',e.created,'right');el(box,'p',e.note)
 }
 if(detail!=='receipts')return
 if(!t.runs.length)el(runs,'small','尚未发起辅助调用')
 for(const r of t.runs){
   const box=el(runs,'div','','record');box.id='r'+r.id
   el(box,'h2',`#${r.id}　${data.employees.find(p=>p.id===r.employee)?.name||data.roles[r.role]}　·　${r.state}`,r.answer?'tag':'attention');
   el(box,'a','员工看板').href='#team/'+r.employee
 el(box,'small',`${r.model} · v${r.revision} · ${r.day}`)
   if(r.baseline)baseline(box,r)
   el(box,'p',r.brief||'');el(box,'p',r.answer||'无可核实的交付结果。')
 }
}
const dispatchOpen=new Set()
function renderPlan(root,p={}){
  const text=value=>typeof value==='string'&&value.trim()?value.trim():'待确认'
  function list(tag,items){
    const container=el(root,tag,'')
    for(const item of Array.isArray(items)&&items.length?items:['待确认'])
      el(container,'li',text(item))
  }
  root.replaceChildren()
  el(root,'h3',`${text(p.path)} · 仅建议，不派发`)
  if(p.blocks?.length)list('ul',p.blocks)
  const owners=el(root,'dl','','plan-owners')
  for(const [label,value] of [['业务负责人',p.business],['交付负责人',p.delivery]]){
    const group=el(owners,'div','')
    el(group,'dt',label)
    el(group,'dd',text(value))
  }
  if(p.steps?.length)list('ol',p.steps)
}
function showDispatch(root,rows){
  el(root,'small','只核对当前配置，不发起调用。别名不代表账号余额；材料、授权、流程和时段在派发时复核。')
  if(!rows.length)el(root,'p','暂无普通专业岗位')
  for(const row of rows){
    const section=el(root,'section','')
    el(section,'h3',row.name)
    for(const step of row.steps){
      const item=el(section,'div','','dispatch-step')
      el(item,'b',step.title)
      el(item,'span',step.account)
      el(item,'small',step.reasons.join('、')||'派发前复核',step.reasons.length?'attention':'')
    }
  }
}
function renderIntegration(box,item){
 box.setAttribute('aria-live','polite')
 const row=(tag,label,value)=>{
   const node=el(box,tag,label+'：')
   el(node,'bdi',typeof value==='string'&&value.trim()?value:'待核对')
 }
 row('h3','集成状态',item.state)
 row('p','版本',item.version)
 if(item.reason)row('p','进度',item.reason)
 row('strong','下一步',item.next)
 const stats=el(box,'div','','integration-counts')
 for(const [key,label,unit] of [['tests','验证','轮'],['repeats','复验','轮'],['reused','复用','次'],['calls','模型调用','次'],['tokens','已记录用量',' tokens']]){
   const n=item[key]
   el(stats,'span',label+' '+(Number.isSafeInteger(n)&&n>=0?n+unit:'未知'))
 }
}

