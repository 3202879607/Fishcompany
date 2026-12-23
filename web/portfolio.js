// A project is a view over existing company work. No action here assigns a role.
let portfolio
function companyArea(page) {
 if (page === 'team' || page === 'tools') return page
 if (page === 'assets' || page === 'database' || page === 'services') return 'assets'
 if (page === 'audit' || page === 'migration') return 'audit'
 return ''
}
function scopeTools(rows, scope, known) {
 if (scope === '') return rows.slice()
 if (scope === 'unassigned') return rows.filter(row => !known.includes(row.project_id))
 if (!known.includes(scope)) return []
 return rows.filter(row => row.project_id === scope)
}
const businessIDs=()=>new Set(portfolio?.projects.map(p=>p.id)||[])
function companyLink(id){
 if(id==='capabilities')return '#tools'
 if(id==='database')return '#database'
 if(id==='enterprise_migration')return '#migration'
 return businessIDs().has(id)?'#structure/'+id:'#services/'+id
}
function areaLinks(){
 const keys=companyArea(page)==='assets'?['assets','database','services']:
   companyArea(page)==='audit'?['audit','migration']:[]
 if(!keys.length)return
 const nav=el(list,'nav','','areas')
 nav.setAttribute('aria-label','分类')
 for(const k of keys)target(nav,({assets:'资源总览',database:'现用数据库',services:'服务目录',audit:'交付与授权',migration:'历史档案'})[k],'#'+k).setAttribute('aria-current',String(page===k))
}
function auditPage(f){
 $('origin').textContent=''
 const tasks=fullStatus.tasks
 choose({'':'全部交办',pending:'质量复验',owner:'待决定',paused:'授权暂停或到期',unknown:'调用待核对'})
 const rows=workRows(tasks,'').filter(t=>{
   const m=t.mandate
   const pass=!f.kind||f.kind==='pending'&&['待质量复验','待所有者验收'].includes(t.state)||f.kind==='owner'&&t.ownerDecision||
     f.kind==='paused'&&m&&(m.paused||m.expires<fullStatus.day)||
     f.kind==='unknown'&&t.runs.some(r=>r.state==='待核对')
   return pass&&match(t.id,t.title,t.state,t.tracking,t.relatedMain,m?.roles,m?.roles.split(',').map(k=>fullStatus.roles[k]))
 })
 count(rows.length)
 for(const t of rows){
   const box=el(list,'div','','audit-row'),m=t.mandate,proof=t.evidence[0]
   target(box,t.id+' · '+t.title,'#'+t.id)
   el(box,'small',trackingLabel(t)+'　·　'+(m?`${m.paused?'已暂停':m.expires<fullStatus.day?'已到期':'授权至'} ${m.expires}　${m.roles.split(',').map(k=>fullStatus.roles[k]||k).join('、')}`:'未登记岗位授权'))
   if(t.qualityReason)el(box,'small',t.qualityReason)
   if(t.ownerDecision)el(box,'small','待决定 · '+t.ownerDecision)
   const bar=el(box,'div','','row')
   target(bar,'岗位与质量','#'+t.id+'/quality')
   if(proof)target(bar,`交付 v${proof.revision} · 测试 #${proof.test_run} / 回审 #${proof.review_run}`,'#'+t.id+'/receipts')
   else el(bar,'small','暂无交付回执')
 }
}
function relatedResources(box,m){
 const links=el(box,'div','','row resource-links')
 if(m.tools.length)target(links,`关联工具 ${m.tools.length}`,'#tools/project/'+m.id)
 if(m.storage.length)target(links,'设备与存储','#assets/devices')
 if(m.target)target(links,m.target==='#courses'?'课程索引':'打开'+m.name,m.target)
 if(!links.children.length)links.remove()
}
function servicePage(){
 $('origin').textContent=''
 const rows=lib.structure.modules.filter(m=>!businessIDs().has(m.id)&&
   !['capabilities','database'].includes(m.id)&&
   (!detail||detail===m.id)&&match(m.id,m.name,m.group,m.databases,m.tools.map(t=>t.name)))
 if(detail)target(list,'← 全部服务','#services','return-list')
 count(rows.length)
 for(const m of rows){
   const box=el(list,'div','','service-row')
   el(box,'b',m.name)
   el(box,'small',lib.abilities.find(a=>a.id===m.id)?.action||m.group)
   relatedResources(box,m)
 }
}
function projectMetrics(p,total){
 return [['交办',p.ids.length],['待复验',p.pending],['交付',total]]
}
function projectState(p){
 if(p.active)return '进行中'
 if(p.pending)return '待复验'
 return p.ids.length?'有交办记录':'待关联'
}
function businessPage(f){
 const projects=portfolio.projects
 const moduleFor=id=>lib.structure.modules.find(m=>m.id===id)
 const links=p=>p.ids.map(id=>portfolio.work[id])
 const id=detail||viewID.replace(/^module:/,'')
 if(id){
   const p=projects.find(x=>x.id===id)
   if(!p){target(list,'查看原登记',id==='unassigned'?'#tools/project/unassigned':companyLink(id));return}
   const m=moduleFor(id),tasks=links(p)
   $('heading').textContent=p.name
   $('origin').textContent=p.goal
   target(list,'← 返回项目','#structure','return-list')
   const box=el(list,'div','','project-detail');box.id='module:'+id
   const summary=el(box,'div','','sheet project-stats')
   for(const [title,value] of [['进行中',p.active],['待复验',p.pending],['已验收',p.accepted],
      ['关联调用',tasks.reduce((n,t)=>n+t.calls,0)]]){
     const cell=el(summary,'div','','stat');el(cell,'small',title);el(cell,'b',fmt(value))
   }
   const people=Object.assign({},...tasks.map(t=>t.people))
   const leads=[...new Set(tasks.map(t=>t.lead).filter(Boolean))]
   el(box,'p','交办统筹：'+(leads.join('、')||'未登记'))
   const unbound=tasks.filter(t=>!t.project)
   if(unbound.length)el(box,'small','未登记授权归属：'+unbound.map(t=>t.id).join('、'))
   const team=el(box,'div','','row')
   if(Object.keys(people).length)el(team,'span','参与岗位')
   for(const [key,name] of Object.entries(people))target(team,name,'#team/'+key)
   const missing=tasks.reduce((n,t)=>n+t.unknown,0)
   if(tasks.length)el(box,'small',`${fmt(tasks.reduce((n,t)=>n+t.tokens,0))} Token${missing?` · ${missing} 次用量未知`:''} · 共享交办跨项目重复计入`)
   if(m)relatedResources(box,m)
   el(box,'h2','关联交办 · '+tasks.length)
   if(!tasks.length)el(box,'p','已登记业务目标，暂未确认关联交办。')
   for(const t of tasks.slice().sort((a,b)=>Number(!!b.childIds)-Number(!!a.childIds))){
     const a=target(box,'','#'+t.id,'project-task')
     el(a,'small',t.id+'　'+trackingLabel(t))
     const text=el(a,'span');el(text,'b',t.title)
     el(text,'small',[t.source,t.note].filter(Boolean).join(' · ')||'暂无进展记录')
     el(a,'time',t.created?.slice(0,10)||'')
   }
   const proofs=tasks.flatMap(t=>t.deliveries)
   el(box,'h2','交付记录 · '+proofs.length)
   if(!proofs.length)el(box,'small','尚无已提交的交付记录。')
   for(const d of proofs){
     const row=el(box,'div','','delivery')
     target(row,`${d.task} · v${d.revision}　${portfolio.work[d.task].title}`,'#'+d.task)
     el(row,'p',d.proof)
     target(row,`测试 #${d.test_run}　回审 #${d.review_run}`,'#'+d.task+'/receipts')
   }
   return
 }
 $('origin').textContent=''
 choose({'':'全部项目',active:'进行中',pending:'有待复验',empty:'待关联'})
 const rows=projects.filter(p=>{
   const m=moduleFor(p.id)
   return (!f.kind||(f.kind==='empty'?!p.ids.length:p[f.kind]>0))&&
     match(p.name,p.goal,p.id,p.ids,links(p).map(t=>t.title),m?.databases)
 }).sort((a,b)=>Number(!!b.active)-Number(!!a.active)||Number(!!b.ids.length)-Number(!!a.ids.length))
 count(rows.length)
 const grid=el(list,'div','','projects-grid')
 for(const p of rows){
   const tasks=links(p),latest=tasks.find(t=>t.childIds)||tasks[0]
   const a=target(grid,'','#structure/'+p.id,'project-tile')
   a.id='module:'+p.id
   const head=el(a,'div','','row')
   el(head,'h2',p.name);el(head,'small',projectState(p),p.active?'tag':p.pending?'attention':'')
   el(a,'p',p.goal)
   if(latest){
     const stats=el(a,'div','','project-counts')
     for(const [label,n] of projectMetrics(p,tasks.reduce((n,t)=>n+t.deliveries.length,0))){
       el(el(stats,'span',label),'b',n)
     }
     el(a,'span',`${latest.id}　${latest.title}`,'last-job')
   }
 }
}
