let queueState='进行中',continuous=true
function tokenText(tokens, missing) {
  if (!Number.isSafeInteger(tokens) || tokens < 0 ||
      !Number.isSafeInteger(missing) || missing < 0) {
    throw new TypeError();
  }
  if (missing > 0 && tokens === 0) return "未知";
  return (missing > 0 ? "≥" : "") + Math.abs(tokens).toLocaleString("en-US");
}
function qualityQueue(tasks,key){
 const rows=[]
 for(const {id,state,title,qualityReason,ownerDecision} of tasks){
   if(key==='quality'&&state==='待所有者验收'){
     rows.push({id,title,note:'旧流程交付，质量部核对原版回执'})
   }
   if(key==='quality'&&state==='待质量复验'){
     const reason=typeof qualityReason==='string'?qualityReason.trim():''
     rows.push({id,title,note:reason||'测试鱼核对原件，补明缺证原因'})
   }
   if(key==='owner'&&typeof ownerDecision==='string'&&ownerDecision.trim()){
     rows.push({id,title,note:ownerDecision.trim()})
   }
 }
 return rows
}
function trackingRows(tasks,key){
 // The server validates parent state, cycles and missing IDs before grouping.
 return tasks.filter(task=>{
   if(task.state!=='进行中'||task.tracking==='已归组')return false
   const archived=['持续运行','暂停','留档'].includes(task.tracking)
   return key==='运行与留档'?archived:key==='进行中'&&!archived
 })
}
function workRows(tasks,state){
 if(state==='quality'||state==='owner'){
   const notes=new Map(qualityQueue(tasks,state).map(r=>[r.id,r.note]))
   return workRows(tasks,'').filter(t=>notes.has(t.id)).map(t=>({...t,next:notes.get(t.id)}))
 }
 const rows=state?trackingRows(tasks,state):tasks.slice()
 return rows.sort((a,b)=>{
   const x=a.events?.[0]?.created??'',y=b.events?.[0]?.created??''
   return x===y?0:x<y?1:-1
 })
}
function recent177(rows, visible) {
  const seen = new Set(visible);
  const result = [];
  for (const row of rows) {
    if (row.state !== "已验收" || seen.has(row.id)) continue;
    seen.add(row.id);
    result.push(row);
    if (result.length === 6) break;
  }
  return result;
}
function home(){
 const box=$('today'),found=$('found'),q=$('global').value.trim()
 box.hidden=!!q;found.hidden=!q;found.replaceChildren()
 if(q){
   const rows=[...data.tasks.map(t=>['交办',t.title,'#'+t.id,t.id]),
     ...(lib?.abilities||[]).map(m=>[businessIDs().has(m.id)?'项目':'公司',m.name,companyLink(m.id),m.action]),
     ...(fullStatus?.employees||[]).map(t=>['员工',t.name,'#team/'+t.id,t.duty]),...(lib?.courses||[]).map(t=>['课程',t.title,'#courses/'+t.id,t.fields])]
  const hits=rows.filter(([k,title,,extra])=>readMatch([k,title,extra],q))
  el(found,'small',hits.length?`${hits.length} 条结果`:'未找到匹配内容，试试其他关键词。')
  for(const [k,title,url] of hits){const a=target(found,'',url,'line');el(a,'small',k);el(a,'b',title)}
  return
 }
 if(box.updateQueue){box.updateQueue();return}
 const grid=el(box,'div','','workspace'),queue=el(grid,'div','','queue')
  const controls=el(queue,'div','','queuebar'),summary=el(queue,'div','','receipt-summary'),jobs=el(queue,'div')
  const recent=el(queue,'section','','recent177')
  function draw(){
    summary.hidden=!['quality','运行与留档'].includes(queueState)
    summary.textContent=queueState==='quality'?'测试鱼补验，评审鱼独立回审':'按跟踪用途分类，实际运行结果见原记录'
   const previous=new Map([...jobs.children].map(a=>[a.hash,a]))
   for(const b of controls.children){
     b.setAttribute('aria-pressed',String(queueState===b.value))
     b.textContent=b.dataset.label+(b.value?' '+workRows(data.tasks,b.value).length:'')
   }
   let index=0
   for(const t of workRows(data.tasks,queueState)){
     if(!queueState&&t.relatedMain&&t.state!=='待质量复验'&&!t.ownerDecision&&
        (t.parentId||t.state==='已验收'))continue
     const ev=t.events?.[0],href='#'+t.id,a=previous.get(href)||target(jobs,'',href,'job')
     previous.delete(href)
     if(jobs.children[index]!==a)jobs.insertBefore(a,jobs.children[index])
     index++
     const signature=JSON.stringify([queueState,t])
     if(a.signature===signature)continue
     a.signature=signature;a.replaceChildren()
     el(a,'small',t.id)
     const text=el(a,'span');el(text,'b',t.title)
      const label=t.state==='待所有者验收'?receiptLabel(t.receipt)+' · ':''
      if(t.next)el(text,'small',t.next,queueState+'-next')
      else if(t.childIds?.length)el(text,'small',`${t.relatedIds.length} 项关联交办 · ${ev?.source||'统一跟踪'}`,'tracking-next')
      else if(t.trackingNote)el(text,'small',trackingLabel(t)+' · '+t.trackingNote,'tracking-next')
      else if(queueState==='进行中'&&ev){
        const note=ev.note?.split(/[。；\n]/)[0]?.replace(/[0-9a-f]{12,}/g,'').trim()
        const progress=el(text,'small',ev.source.replace(/^进展:/,'')+(note&&note.length<=72?' · '+note:''),'progress177')
        progress.textContent=progress.textContent.replace(/(实现|独立测试|流程|续至) (?=[#\d])/g,'$1\u00a0')
      }
      else el(text,'small',label+(queueState?'':t.state+' · ')+(ev?.source||'暂无进展')+(queueState?'':'　'+(ev?.note||'')))
     el(a,'time',ev?.created?.slice(5,16)||'').title=ev?.created||''
   }
   for(const a of previous.values())a.remove()
   if(!index)el(jobs,'p',queueState==='owner'?'暂无需要你决定的事项':'暂无此类交办')
   recent.hidden=queueState!=='进行中'
   if(!recent.hidden){
     const done=recent177(workRows(data.tasks,'').filter(t=>!t.relatedMain),[...jobs.querySelectorAll('a')].map(a=>a.hash.slice(1)))
     const key=JSON.stringify(done)
     if(recent.signature!==key){
       recent.signature=key
       recent.replaceChildren()
       el(recent,'h2','最近完成')
       if(!done.length)el(recent,'p','暂无已验收交办')
       for(const t of done){
         const a=target(recent,'','#'+t.id,'job')
         el(a,'small',t.id)
         el(el(a,'span'),'b',t.title)
         el(a,'time',t.events?.[0]?.created?.slice(5,16)||'')
       }
     }
   }
 }
 for(const [key,title] of [['进行中','进行中'],['owner','待决定'],['quality','质量部'],['运行与留档','运行与留档'],['','最近进展']]){
   const b=el(controls,'button',title+(key?' '+workRows(data.tasks,key).length:''))
   b.value=key;b.dataset.label=title;b.onclick=()=>{queueState=key;draw()}
 }
  const side=el(grid,'div'),stats=el(side,'div','','railbox')
  const assistant=el(side,'div','','railbox')
  assistant.setAttribute('role','status')
 box.updateQueue=()=>{
   draw()
     stats.replaceChildren();el(stats,'h2','今日协作')
     const alerts=data.steward?.alerts?.filter(a=>a.category!=='普通通知')
     const notices=data.steward?.alerts?.length-alerts?.length
     const parents=new Map(data.tasks.filter(t=>t.parentId).map(t=>[t.id,t.parentId]))
     const signature=JSON.stringify([data.steward?.alerts,data.steward?.reset,[...parents]])
     if(assistant.signature!==signature){
       assistant.signature=signature
       assistant.replaceChildren()
       target(assistant,`鱼小小 · ${alerts?.length??'未知'} 条待核对`+(notices?` · ${notices} 条通知`:''),'#team/assistant','line')
       const groups=new Map()
       for(const item of alerts||[]){
         const main=parents.get(item.task)
         if(!main)groups.set(item,item)
         else groups.set(main,(groups.get(main)||0)+1)
       }
       for(const [key,item] of [...groups].slice(0,3)){
         if(typeof item==='number')target(assistant,`${key} · ${item} 条关联交办提醒`,'#'+key,'owner-alert')
         else alertLink(assistant,item)
       }
       for(const item of (data.steward?.alerts||[]).filter(a=>a.category==='普通通知').slice(0,2)){
         target(assistant,item.reason,item.task?'#'+item.task+'/receipts':'#assets','notice177')
       }
       target(assistant,'综合验收 · 统筹与额度 →','#team/coordinator','line')
     }
    const calls=target(stats,'','#team','line')
    el(calls,'span','员工调用');el(calls,'b',fmt(data.used)+' 次')
    for(const [key,name] of [['deepseek','DeepSeek'],['gpt','GPT']]){
      const usage=data.staffTokens?.[key]
      const a=target(stats,'','#assets','line')
      el(a,'span',name+' Token')
      const value=usage?tokenText(usage.tokens,usage.missing):'未知'
      el(a,'b',value)
      if(usage?.missing){
        a.title=`${usage.missing} 次用量未知，仅统计已知 Token`
        a.setAttribute('aria-label',`${name} Token ${value}，${a.title}`)
      }
    }
 }
 box.updateQueue()
 const links=el(side,'div','','railbox')
 el(links,'h2','常用入口')
 const shortcuts=el(links,'div','','shortcuts')
  for(const [key,title] of [['courses','课程索引'],['tools','能力中心'],['assets','资源中心']])target(shortcuts,title,'#'+key)
}
let searchTimer
$('global').oninput=()=>{
 clearTimeout(searchTimer)
 if(overview)home()
 if($('global').value.trim())searchTimer=setTimeout(()=>{if(page==='home')refresh()},160)
}
