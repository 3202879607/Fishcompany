function record(parent,id,title,label='查看详情'){
 const row=el(parent,'div','','record')
 row.id=id
 el(row,'b',title)
 target(row,label,'#'+route+'!'+encodeURIComponent(id),'inspect')
 return row
}
function resourceRows(rows,group,query){
 const word=query.trim().toLowerCase()
 return rows.filter(r=>(!group||r.group===group)&&[r.name,r.value,r.note].some(s=>s.toLowerCase().includes(word)))
}
let quotaResult,checkingQuota=false,quotaError='',quotaAttempt=0,resourceTimer
function scheduleResources(){
 clearTimeout(resourceTimer)
}
async function readResourceQuota(){
 if(checkingQuota)return
 checkingQuota=true;quotaAttempt=Date.now()
 const redraw=()=>{
   if(page!=='assets')return
   const restore=rememberFocus()
   show();restore?.()
 }
 redraw()
 try{
   const res=await fetch('/api/resource-quota',{method:'POST',headers:{'Content-Type':'application/json'},body:'{"query":true}',signal:AbortSignal.timeout(40000)})
   if(!res.ok)throw Error()
   const result=await res.json()
   if(!Array.isArray(result.rows)||!result.rows.length)throw Error()
   quotaResult=result;quotaError=''
 }catch{quotaError='查询失败，请稍后手动重试'}
 finally{checkingQuota=false;redraw()}
}
function spaceText(used,total,free){
 if(![used,total,free].every(n=>Number.isFinite(n)&&n>=0))throw new TypeError()
 const fmt=n=>n.toFixed(1)
 return [`已用 ${fmt(used)} / ${fmt(total)}\u00a0GiB`,`可用 ${fmt(free)}\u00a0GiB`]
}
function remainingBar(root,label,total,free){
 const bar=el(root,'progress','','space-left')
 bar.max=total;bar.value=free
 bar.setAttribute('aria-label',label+'可用比例')
 bar.setAttribute('aria-valuetext',`可用 ${(100*free/total).toFixed(1)}%`)
 if(free/total<.1)bar.classList.add('low')
}
function capacityBand(used, total) {
  if (!Number.isFinite(used) || !Number.isFinite(total) ||
      total <= 0 || used < 0 || used > total) {
    throw new TypeError('Invalid capacity');
  }
  const ratio = used / total;
  return ratio < 0.7 ? 'ok' : ratio <= 0.9 ? 'warn' : 'critical';
}
function drawSpace(parent,label,[total,free],used=null){
 const box=el(parent,'div','','space-reading')
 el(box,'b',label)
 const figures=el(box,'div','','space-values')
 const gib=2**30
 used??=total-free
 const parts=spaceText(used/gib,total/gib,free/gib)
 const band=capacityBand(used,total)
 el(figures,'span',parts[0])
 el(figures,'span',parts[1],band==='ok'?'tag':'attention')
 const bar=el(box,'progress','',`space-left used ${band}`)
 bar.max=total;bar.value=used
 bar.setAttribute('aria-label',label+'已用比例')
 bar.title= `已用 ${(100*used/total).toFixed(1)}%`
 bar.setAttribute('aria-valuetext',bar.title)
 if(band==='critical')el(box,'small','已用超过 90%','attention')
}
let cloudSample,cloudBusy=false,cloudError='',cloudAttempt=0
async function readCloud(){
 if(cloudBusy)return
 cloudBusy=true;cloudError='';cloudAttempt=Date.now()
 function redraw(){
   if(page==='assets'){
     const restore=rememberFocus()
     show();restore?.()
   }
 }
 redraw()
 try{
   const res=await fetch('/api/resource-cloud',{method:'POST',headers:{'Content-Type':'application/json'},body:'{"query":true}',signal:AbortSignal.timeout(12000)})
   if(!res.ok)throw Error()
   cloudSample=await res.json()
 }catch{cloudError='查询失败，请重试'}
 finally{cloudBusy=false;redraw()}
}
function currentResources(f){
 const live=cache.get('resources')?.value
 const database=page==='database'
 const unified=live?.settings&&typeof resourceModels==='function'
 const names=database?{data:'现用数据库'}:{accounts:'账号与额度',...(unified?{models:'模型',calls:'调用'}:{models:'模型与调用'}),devices:'设备与存储',data:'现用数据库与服务'}
 $('origin').textContent=live?`本机读取 ${live.observed} · 北京时间`:'现用资源暂不可读，请核对工作台服务版本并刷新。'
 if(!live)return
 if(!database){
   choose({'':'全部',...names})
   for(const [i,b] of [...$('filters').children].entries()){
     const k=['',...Object.keys(names)][i]
     b.onclick=()=>{location.hash='assets'+(k?'/'+k:'')}
   }
 }
 else if(detail)target(list,'查看全部现用数据库','#database')
 let rows=live.rows
 const sample=(cloudSample?.at||0)>(live.cloud?.at||0)?cloudSample:live.cloud
 const age=Date.now()/1000-(sample?.at||0)
 const fresh=age>=0&&age<300
 if(database)rows=rows.filter(r=>r.kind==='database'&&(!detail||r.project===(detail==='daily_brief'?'knowledge':detail)))
 else{
   if(quotaResult&&quotaResult.at>=(live.quotaAt||0)){
     rows=[...quotaResult.rows.map(r=>({...r,expires:r.expires||quotaResult.expires})),...rows.filter(r=>r.group!=='accounts')]
   }
   rows=rows.map(r=>{
     if(r.group!=='accounts'||r.stale||!(quotaError||r.expires&&Date.now()>=r.expires*1000))return r
     if(!r.windows?.length&&!r.value.includes('¥'))return r
     return {...r,name:r.name.split(' · 当前')[0],stale:true,windows:[],note:'已过期 · '+r.note}
   })
   rows=rows.map(r=>{
     if(!r.node)return r
     const node=fresh&&sample.nodes[r.node]
     const value=cloudError||(node?.online?'在线':cloudBusy?'正在核对…':node?'连接未确认':'待查询')
     const stamp=node?' · '+new Date(sample.at*1000).toLocaleTimeString('zh-CN',{timeZone:'Asia/Shanghai',hour12:false})+' 核对':''
     return {...r,value,note:r.note+stamp,metrics:node}
   })
   if(!document.documentElement.dataset.preview&&(!f.kind||f.kind==='accounts')){
     const bar=el(list,'div','','row')
     const button=el(bar,'button',checkingQuota?'正在查询…':'刷新额度')
     button.id='resourceQuota';button.onclick=readResourceQuota
     button.setAttribute('aria-disabled',String(checkingQuota))
     el(bar,'small',quotaError||'手动刷新 · 只读').setAttribute('role','status')
   }
 }
 rows=resourceRows(rows,f.kind,f.q)
 count(rows.length+(!database&&(!f.kind||f.kind==='calls')?(live.calls?.length||0):0)
   +(!database&&(!f.kind||f.kind==='models')?(live.settings?.catalog?.length||0):0))
 const grid=el(list,'div','','resource-grid')
 for(const [key,title] of Object.entries(names)){
   const items=rows.filter(r=>r.group===key)
   if(!items.length&&(!['models','calls'].includes(key)||f.kind&&f.kind!==key))continue
   const panel=el(grid,'section','','resource-panel')
    const heading=el(panel,'h2',title)
    if(key==='models'&&unified)resourceModels(panel,live,f.q)
    if(key==='calls')resourceCalls(panel,live,f.q)
   if(key==='devices'&&!document.documentElement.dataset.preview){
     const button=el(heading,'button',cloudBusy?'查询中…':'刷新服务器')
     button.id='cloudRefresh';button.onclick=readCloud
     button.setAttribute('aria-disabled',String(cloudBusy))
   }
   for(const r of items){
     const line=el(panel,'div','','resource-line')
     if(r.disk){
       drawSpace(line,r.name,r.disk)
       el(line,'small',r.note)
       continue
     }
     el(line,'b',r.name)
      el(line,'span',r.value,r.stale||/未知|未能|无法|未确认|失败/.test(r.value)?'attention':'tag')
     if(!r.expires||Date.now()<r.expires*1000){
       for(const w of r.windows||[])remainingBar(line,w.title,100,w.left)
     }
     if(r.metrics?.online){
       if(r.metrics.ram)drawSpace(line,'内存',r.metrics.ram)
       else el(line,'small','内存读数不可用')
       if(r.metrics.disk)drawSpace(line,'根盘',r.metrics.disk,r.metrics.used)
       else el(line,'small','磁盘读数不可用')
     }
      el(line,'small',r.note.replace(/(\d) GiB/g,'$1\u00a0GiB'))
   }
 }
 scheduleResources()
}
function inventoryPage(f){
 const {abilities,databases:dbs,jobs,observed}=lib.estate
 const stamp=observed?'采集于 '+new Date(observed).toLocaleString():'暂无采集记录'
 const apps=Object.fromEntries(lib.abilities.map(a=>[a.id,a.name]))
 const verified=d=>d.copy==='verified'
   $('origin').textContent=`${stamp} · ${dbs.filter(verified).length}/${dbs.length} 个库有演练副本。`
   target(list,'查看数据库　','#database');target(list,'查看交办记录','#F7')
   const team=el(list,'div','','asset')
   el(team,'b','旧平台已退役')
   el(team,'small','以下为历史交接快照，不代表当前业务运行状态。')
   const jobsBox=record(list,'jobs',`${jobs.length} 份历史启动配置`,'配置清单')
   if(viewID==='jobs')for(const j of jobs)el(jobsBox,'p',j.label)
   const steps={source:'源码',data:'数据一致性',runtime:'运行与写入权',rollback:'回退演练',independent:'独立复验'}
   choose({'':'全部',blocked:'有待处理库',external:'业务登记'})
   const rows=abilities.filter(a=>(!f.kind||(f.kind==='blocked'?dbs.some(d=>a.dbs.includes(d.id)&&!verified(d)):lib.abilities.some(x=>x.id===a.id&&!x.page)))&&match(a.id,a.name,apps[a.id],a.dbs))
   count(rows.length)
   for(const a of rows){
     const app=lib.abilities.find(x=>x.id===a.id)
     const box=el(list,'div','','record');box.id='migration:'+a.id
     el(box,'b',`${apps[a.id]||a.name} · ${app?.page?'公司目录':'业务登记'}`)
     if(app?.target)target(box,'打开目录　',app.target)
      el(box,'p','当时待核验：'+a.pending.map(k=>steps[k]).join('、'))
      if(a.dbs.length)el(box,'small',`交接登记 ${a.dbs.length} 个库`)
     else el(box,'small','未登记关联库，仍需核查文件、服务和外部依赖。')
   }
}
let draftKey='',seenDraftRoute=''
function draftTool(r,action){
 const d=r.drafts?.[action]
 if(!d)return
 const key=JSON.stringify([lib.active,r.kind,r.id,action,d])
 const text=$('draftText')
 if(draftKey&&key!==draftKey){
   $('draftNotice').textContent='还有草稿。请先复制或丢弃当前草稿，再重新选择。'
 }else{
   if(!draftKey)text.value=`${d.title}\n归属：${d.project} · 建议负责人：${d.role==='tester'?'测试鱼':'项目鱼'}\n${d.goal}`
   draftKey=key
   $('draftHeading').textContent=action+'交办草稿'
   $('draftSource').textContent=`来源：${r.name} · ${r.id} · 批次 ${lib.active}`
   $('draftNotice').textContent=''
 }
 $('draftBox').showModal()
 text.focus()
}
$('discardDraft').onclick=()=>{draftKey='';$('draftText').value='';$('draftBox').close()}
$('closeDraft').onclick=()=>$('draftBox').close()
$('copyDraft').onclick=async()=>{
 const text=$('draftText')
 if(!text.value.trim())return $('draftNotice').textContent='请填写交办内容。'
 if(!lib.tools.some(r=>Object.entries(r.drafts||{}).some(([a,d])=>JSON.stringify([lib.active,r.kind,r.id,a,d])===draftKey)))
   return $('draftNotice').textContent='来源已有变化，请核对新批次。'
 try{
   await navigator.clipboard.writeText(text.value)
   $('draftNotice').textContent='已复制，尚未提交。'
 }catch{
   text.select();$('draftNotice').textContent='浏览器未允许复制，已选中文本，请手动复制。'
 }
}
function toolList(rows){
 for(const r of rows){
   const item=el(list,'div','','record');item.id=r.kind+':'+r.id
   el(item,'b',`${kinds[r.kind]}　${r.name}　·　${r.owner}`)
   el(item,'p',r.description||'暂无说明')
   el(item,'small',`${r.id} · 原登记：${r.status||'未标明'}`)
   el(item,'small','原关联：'+(r.roles.join('、')||'未分配')+' · 新公司未自动授权')
   const actions=el(item,'div','','row')
   for(const action of Object.keys(r.drafts||{}))
     el(actions,'button',`起草${action}交办`).onclick=()=>draftTool(r,action)
   if(!actions.children.length)el(actions,'small','来源字段待核对，暂不能起草。')
   for(const p of (fullStatus?.employees||[]).filter(p=>r.roles.includes(p.name)))
     target(item,`查看${p.name}　`,'#team/'+p.id)
 }
}
function baseline(box,r){
 const b=r.baseline
 el(box,'p',`本地判断：${b.route} · ${b.flows} 个流程 / ${b.checked} 已自查 / ${b.signed} 已签署`)
 el(box,'small','DeepSeek 建议 · 仅供参考，无执行权限'+(r.estimate_cny?` · 估算 ¥${r.estimate_cny.join('–')}`:' · 费用未知'))
}
const expiryPending=new Set()
function alertAge175(start, now) {
  if (!Number.isSafeInteger(start) || !Number.isSafeInteger(now) ||
      start < 0 || now < start) {
    return '';
  }

  const seconds = now - start;
  if (seconds < 60) return '刚刚';
  if (seconds < 3600) return Math.floor(seconds / 60) + '分钟';
  if (seconds < 86400) return Math.floor(seconds / 3600) + '小时';
  return Math.floor(seconds / 86400) + '天';
}
function updateReminderAge(node){
  const age=alertAge175(Number(node.dataset.since),Math.floor(Date.now()/1000))
  const label=!age||age==='刚刚'?age:node.dataset.notice==='true'?age+'前':'已持续 '+age
  if(node.textContent!==label)node.textContent=label
}
function reminderMeta(root,item){
  if(!item.category)return
  const meta=el(root,'small','','reminder-meta')
  el(meta,'b',item.category)
  if(Number.isSafeInteger(item.since)){
    const age=el(meta,'span','')
    age.setAttribute('aria-live','off')
    age.dataset.since=item.since
    age.dataset.notice=item.category==='普通通知'
    updateReminderAge(age)
  }
}
function alertLink(root,item){
  const renewal=item.renewal
  if(renewal&&!document.documentElement.dataset.preview){
    const box=el(root,'div','','expiry-card')
    box.dataset.alert=item.id
    reminderMeta(box,item)
    target(box,`${item.task} · 岗位授权已过期`,'#'+item.task+'/receipts','owner-alert')
    const left=renewal.left==null?'原范围不限次':`剩余 ${renewal.left} 次`
    el(box,'small',renewal.left===0?'次数已用完，请重新授权':`仅续至今日结束 · ${left}`)
    const actions=el(box,'div','','row')
    for(const [choice,label] of [['Y','Y 继续'],['N','N 暂停']]){
      const button=el(actions,'button',label)
      button.value=choice
      button.disabled=expiryPending.has(item.id)||(choice==='Y'&&renewal.left===0)
      button.setAttribute('aria-label',`${item.task} ${label}岗位授权`)
      button.onclick=()=>decideExpiry(item,choice)
    }
    return
  }
  const tracker=!item.task&&item.reason.includes('Codex')
  const link=target(root,'',tracker?'#team/assistant':item.task?'#'+item.task+'/receipts':
    item.reason.includes('FishCore')?'#fishcore':item.reason.includes('DeepSeek')?'#assets':'#team/coordinator','owner-alert')
  link.dataset.id=item.id
  reminderMeta(link,item)
  el(link,'span',(item.task?`${item.task} · `:'')+item.reason)
}
function reminderList(box){
  const state=overview?.steward
  if(!state?.alerts){el(box,'p','提醒暂时无法读取');return}
  const section=el(box,'section','','reminders')
  const pending=state.alerts.filter(a=>a.category!=='普通通知')
  const notices=state.alerts.filter(a=>a.category==='普通通知')
  el(section,'h2',`本机待核对 · ${pending.length}`)
  if(!pending.length)el(section,'p','暂无待决定事项或系统异常')
  for(const item of pending)alertLink(section,item)
  el(section,'h3',`普通通知 · ${notices.length}`)
  for(const item of notices)alertLink(section,item)
  el(section,'h3','已归档'+(state.archive?.length?` · 最近 ${state.archive.length} 组`:''))
  if(state.archiveError||state.archivePending||!state.archive)el(section,'p',state.archiveError?'历史收件读取失败，当前提醒仍可查看':'等待本机收件同步')
  else if(!state.archive.length)el(section,'p','暂无归档')
  for(const item of state.archive||[]){
    const row=el(section,'div','','reminder-history')
    const stamp=new Date((item.ended??item.since)*1000).toLocaleString('zh-CN',{timeZone:'Asia/Shanghai',hour12:false})
    const source=el(row,'small','','reminder-source')
    el(source,'span',item.ended?'归档':'历史收件')
    for(const part of stamp.split(' '))el(source,'span',part)
    el(source,'span',`#${item.seq}`)
    if(item.copies>1)el(source,'span',`合并 ${item.copies} 条`)
    el(row,'div',(item.task?item.task+' · ':'')+item.reason)
  }
}
async function decideExpiry(item,choice){
  if(expiryPending.has(item.id))return
  expiryPending.add(item.id)
  const status=$('expiryStatus')
  status.hidden=false
  status.textContent=`${item.task} 正在处理…`
  const mark=busy=>{
    for(const box of document.querySelectorAll('.expiry-card')){
      if(box.dataset.alert!==item.id)continue
      for(const b of box.querySelectorAll('button'))b.disabled=busy||(b.value==='Y'&&item.renewal.left===0)
    }
  }
  mark(true)
  let message
  try{
    const res=await fetch('/api/expiry',{method:'POST',headers:{'Content-Type':'application/json'},
      body:JSON.stringify({id:item.id,day:item.renewal.day,choice,confirmed:true}),signal:AbortSignal.timeout(15000)})
    if(res.status===409)message='提醒已变更，请查看最新状态'
    else if(res.ok)message=(await res.json()).note
    else throw Error()
  }catch{message='未收到确认，请核对最新状态'}
  finally{
    await refresh(true)
    expiryPending.delete(item.id)
    mark(false)
    if(status.textContent===`${item.task} 正在处理…`)status.textContent=`${item.task} · ${message}`
  }
}
function ledgerLine(root,row){
  const amount=value=>value==null?'未知':`${value}${row.unit}`
  const parts=[`来源：${row.source??'未知'}`,`派工预占：${amount(row.pending)}`,`已结算：${amount(row.settled)}`]
  if(row.unit==='分')parts.push('峰价估算')
  parts.push(row.enforced?'派工前强制检查':'仅记账')
  if(row.warning)parts.push(row.warning)
  el(root,'div',parts.join(' ｜ '),'ledger-line')
}
function quotaView(root,rows){
  root.replaceChildren()
   el(root,'h2','派工预占与保底')
  if(!rows.length)el(root,'p','暂无记录')
  for(const row of rows){
    const section=el(root,'section','','quota-window')
    el(section,'h3',row.name+' · '+row.period)
    el(section,'small',row.status+' · 采样 '+row.observed+' · 截止 '+row.expires)
    const line=el(section,'div','','row')
    for(const [key,label] of Object.entries({remaining:'剩余',reserve:'保底',held:'占用',available:'可共享'}))
      el(line,'span',label+'：'+(row[key]??'未知')+' '+row.unit)
    ledgerLine(section,row)
  }
}
function departmentViewList(root,data){
  const fragment=document.createDocumentFragment()
  if(!Array.isArray(data?.groups)){
    el(fragment,'div','暂不可用')
  }else{
    el(fragment,'small',data.day)
    for(const group of data.groups){
      const section=el(fragment,'section','','quota-window')
      el(section,'h3',group.title)
      if(!group.items.length)el(section,'div','暂无记录')
      for(const item of group.items){
        const row=el(section,'div','','dept-item')
        el(row,'strong',item.name)
        el(row,'div',String(item.detail))
        el(row,'small',item.status)
      }
    }
  }
  root.replaceChildren(fragment)
}
let onlyIssues=false
function acceptanceView(root,rows){
  root.replaceChildren()
  const bar=el(root,'div','','accept-bar')
  el(bar,'h2','综合验收')
  const button=el(bar,'button','只看需核对')
  button.type='button'
  button.id='accept-filter'
  const body=el(root,'div')
  body.setAttribute('aria-live','polite')
  function draw(){
    body.replaceChildren()
    button.setAttribute('aria-pressed',String(onlyIssues))
    if(!Array.isArray(rows)||!rows.every(r=>r&&typeof r.attention==='boolean')){
      body.textContent='暂不可用'
      return
    }
    for(const row of rows){
      if(onlyIssues&&!row.attention)continue
      const line=el(body,'div','','accept-row'+(row.attention?' attention':''))
      el(line,'span',row.name)
      el(line,'span',row.detail)
      el(line,'span',row.attention?'需核对':'已核对')
    }
    if(!body.childElementCount)body.textContent=onlyIssues&&rows.length?'没有需核对项':'暂无结果'
  }
  button.onclick=()=>{onlyIssues=!onlyIssues;draw();button.focus()}
  draw()
}
// F135 start
function serviceLabel(kind){
 if(kind==='local')return '本机程序'
 if(kind==='max')return 'DeepSeek Max'
 if(kind==='report')return '上报项目鱼'
 return '未登记'
}
function dutyLinks(parent,id){
 const links=el(parent,'nav','','areas')
 target(links,'岗位能力','#tools/duties/'+id)
 target(links,'FishCore 职责','#fishcore/'+id)
 target(links,'公司宪法','#tools/constitution')
}
function serviceSteps(parent){
 const group=el(parent,'section','','sheet')
 el(group,'h2','勤务鱼 · 办理顺序')
 for(const [key,text] of [['local','先核清单，再打包、核验。'],['max','仅咨询已授权的脱敏复杂问题。'],['report','受阻停办，GPT-6.3 主会话接手。']]){
   const line=el(group,'div','','fc-strip')
   el(line,'b',serviceLabel(key),'fc-limit')
   el(line,'span',text)
 }
 el(group,'small','外发与覆盖另批。回执未知不重发。')
}
function dutyDirectory(){
 const owner=route.split('/')[2]
 const roles=fullStatus?.employees||[]
 const nav=el(list,'nav','','areas')
 target(nav,'全部工具','#tools')
 target(nav,'岗位能力','#tools/duties')
 target(nav,'公司宪法','#tools/constitution')
 select.hidden=true
 if(detail==='constitution'){
   query.hidden=true
   $('heading').textContent='公司宪法'
   const article=el(list,'article','','sheet')
   for(const line of (lib.constitution||'请刷新工作台加载宪法').split('\n')){
     if(line&&!line.startsWith('# '))el(article,line.startsWith('## ')?'h2':'p',line.replace(/^## /,'').replaceAll('`',''))
   }
   return
 }
 $('heading').textContent='岗位能力'
 $('origin').textContent='登记不授予执行权 · 当前配置见 FishCore'
 let total=0
 for(const r of roles){
   if(owner&&r.id!==owner)continue
   const duties=(lib.duties||[]).filter(x=>x.owner===r.id&&match(x.name,x.title,x.note,x.id))
   if(!duties.length)continue
   const box=el(list,'section','','sheet')
   target(box,r.name,'#team/'+r.id,'entry')
   if(r.id==='service')serviceSteps(box)
   for(const item of duties){
     const line=el(box,'div','','fc-strip')
     el(line,'b',item.title)
     el(line,'small',r.id==='service'?serviceLabel(item.kind):fcBadge(item.kind,true,true))
     total++
   }
   target(box,'查看本档职责 →','#fishcore/'+r.id,'entry')
 }
 count(total)
}
// F135 end
function profile(p){
 const s=p.stats
 $('heading').textContent=p.name
 $('origin').textContent=p.duty+(p.id==='planner'?' · GPT-6.3 主会话用量未接入':'')
  const box=el(list,'div','','sheet'),strip=el(box,'div','','row')
  if(p.id==='assistant'){
    reminderList(box)
    box.append(strip)
  }
 for(const [title,n] of [['参与事项',p.tasks.length],['其中已验收',p.accepted],['已答复',s.answers],['已知 Token',s.tokens]]){
   const stat=el(strip,'div','','stat');el(stat,'small',title);el(stat,'b',fmt(n))
 }
 if(p.id!=='planner')el(box,'small',`累计 ${s.runs} 条记录 · 输入 ${fmt(s.inputs)}（含缓存） · 输出 ${fmt(s.outputs)} · 用量未知 ${s.unknown} 条`)
  if(p.id==='coordinator'){
    const resources=cache.get('resources')?.value
    const nav=el(box,'div','','fc-strip')
    target(nav,'模型设置','#assets/models')
    target(nav,'调用明细',resources?.calls?'#assets/calls':'#assets/models')
    target(nav,'账号与额度','#assets/accounts')
    el(box,'h2','今日部门调用')
    if(resources?.calls&&typeof resourceCalls==='function'){
     el(box,'small','统筹鱼按授权、档位和依赖排单。下方按实际调用列出请求参数，历史缺项不反推。')
     target(box,'核对岗位与候选顺序 →','#fishcore','entry')
     resourceCalls(box,resources)
    }
    else el(box,'small','当前服务版本尚未接入统一调用明细。')
    el(box,'h2','资源中心 · 账号与额度')
    for(const r of resources?.rows||[])if(r.group==='accounts'){
      const expired=r.stale||r.expires&&Date.now()>=r.expires*1000
      el(box,'p',r.name+' · '+(expired?'快照已过期':r.value))
      el(box,'small',r.note)
    }
    if(!resources)el(box,'p','账号快照暂不可读')
    el(box,'h2','派工检查')
    acceptanceView(el(box,'section','','acceptance'),cache.get('departments')?.value?.checks)
    const snapshot=overview?.steward
    if(snapshot){
      quotaView(el(box,'div',''),snapshot.rows)
      if(snapshot.unknown.length)el(box,'p',snapshot.unknown.join('、')+'：未登记单独派工窗口，账号可用量见资源中心。')
      el(box,'small','北京时间。剩余为采样值，可共享量另扣保底、其他占用、本地预占和结算。官方查询不清除未对账支出，可能低估余量。Max 另有强制检查。')
    }else el(box,'p','额度暂时无法读取')
    el(box,'h2','部门分账与排队建议')
    departmentViewList(el(box,'div','','dept-list'),cache.get('departments')?.value)
    el(box,'h2','本机统筹')
    el(box,'small','DS Max 仅按需提供常规建议，须单独授权并确认；不能审批或调整预算。')
   el(box,'p',`本地规则常开 · DeepSeek 建议${data.coordination.enabled?'已开启，逐次确认':'已关闭'}。仅发送流程计数和常规分类。`)
   el(box,'h2','本地队列 · 默认技术复核')
   for(const t of data.tasks.filter(t=>t.state!=='已验收'))
     target(box,`${t.id} · ${t.title}　→　${t.triage.route}`,'#'+t.id,'entry')
 }
// F135 start
 dutyLinks(box,p.id)
 if(p.id==='service')serviceSteps(box)
// F135 end
 if(data.fields.includes(p.id)){
   const r=data.department_routes?.[p.id]||data.routes[data.policy.mode]
   el(box,'small','普通新项目 · '+(p.id==='tester'?`独立测试 ${modelName(r.test)} · 项目整体验收 ${modelName(r.acceptance)}`:p.id==='review'?`回审 ${modelName(r.review)}`:`架构 ${modelName(r.architecture)} · 实现 ${modelName(r.implement)} · 自查 ${modelName(r.selfcheck)}`))
 }
 if(p.deliveries.length){
   el(list,'h2','已采用的原始交付')
   for(const d of p.deliveries)target(list,`${d.file} · ${d.task} 第 ${d.round} 轮`,'#'+d.task,'entry')
 }
 el(list,'h2','参与事项与回执')
 if(!p.tasks.length)el(list,'p','还没有参与记录')
 for(const t of data.tasks.filter(t=>p.tasks.includes(t.id))){
   const item=el(list,'div','')
   target(item,t.id+' · '+t.title,'#'+t.id);el(item,'small',t.state)
// F135 start
    if(p.id==='service')for(const e of t.events||[])if(e.source.startsWith('勤务鱼:'))el(item,'p',e.note,'fc-common')
// F135 end
   for(const r of t.runs.filter(r=>r.employee===p.id)){
     const values=[r.input,r.cached,r.written,r.output]
     const d=record(item,'emp'+r.id,`#${r.id} · ${r.state} · ${values.includes(null)?'用量未知':fmt(values.reduce((a,b)=>a+b,0))+' Token'}`,'查看回执')
     if(viewID!==d.id)continue
     el(d,'small',`${r.day} · ${r.model} · ${r.brief}`)
     if(r.baseline)baseline(d,r)
     el(d,'p',r.answer||'尚无答复')
   }
 }
// F135 start
  if(['service'].includes(p.id))return
// F135 end
 el(list,'h2','岗位关联工具 · 原目录，待授权')
 const rows=(lib?.tools||[]).filter(x=>x.roles.includes(p.role))
 if(!rows.length)el(list,'p','原目录没有同名岗位关联。')
 toolList(rows)
}
function show(){
 list.replaceChildren();$('filters').replaceChildren();$('matches').textContent=''
 const f=filters.get(route)
 if(route!=='assets/models')areaLinks()
  const p=page==='team'&&data.employees.find(x=>x.id===(data.aliases[detail]||detail))
 query.hidden=!!p;select.hidden=page!=='tools'
 $('heading').textContent=labels[page]
 $('back').hidden=!p
 $('back').textContent='← 全部员工';$('back').href='#team'
 if(page==='fishcore')fishCorePage(f)
 else if(p){
   profile(p)
 }
 else if(page==='structure')businessPage(f)
 else if(page==='services')servicePage()
 else if(page==='audit')auditPage(f)
 else if(page==='migration')inventoryPage(f)
 else if(['assets','database'].includes(page))currentResources(f)
 else if(page==='team'){
   $('origin').textContent='按岗位累计，独测归测试鱼'
   choose({'':'全部',active:'有参与记录'})
   const rows=data.employees.filter(x=>match(x.name,x.duty,x.tasks)&&(!f.kind||x.tasks.length))
   count(rows.length)
   groups(rows,x=>x.section,(grid,x)=>launch(grid,x.name,
     ({tester:'独立测试与项目验收 · ',review:'证据回审 · '}[x.id]||'')+`${x.tasks.length} 项参与 · `+(x.id==='planner'?'用量未接入':x.stats.runs?`${fmt(x.stats.tokens)} Token`+(x.stats.unknown?` · ${x.stats.unknown} 条未知`:''):'暂无回执'),
     '#team/'+x.id,x.id==='tester'?'green':data.fields.includes(x.id)?'blue':'purple'))
 }else if(page==='tools'){
// F135 start
   if(detail==='duties'||detail==='constitution')return dutyDirectory()
   const registry=el(list,'nav','','areas')
   target(registry,'岗位能力','#tools/duties')
   target(registry,'公司宪法','#tools/constitution')
   if(f.q.trim())for(const p of fullStatus?.employees||[]){
     if(lib.duties?.some(x=>x.owner===p.id&&match(x.name,x.title,x.id)))target(registry,p.name+' · 岗位能力','#tools/duties/'+p.id)
   }
// F135 end
   const scope=detail==='project'?route.split('/')[2]||'':''
   const tools=scopeTools(lib.tools,scope,lib.structure.modules.map(m=>m.id))
   const nav=el(list,'nav','','areas')
   target(nav,'全部工具 '+lib.tools.length,'#tools')
   target(nav,'待归属 '+lib.structure.unassigned.length,'#tools/project/unassigned')
   if(scope&&scope!=='unassigned')el(nav,'b',lib.structure.modules.find(m=>m.id===scope)?.name||'未知归属')
   $('origin').textContent=`批次 ${lib.active??'—'} · 草稿需在 OpenCode 发出`
   choose({'':'全部',...Object.fromEntries(Object.entries(kinds).map(([k,v])=>[k,v+' '+tools.filter(t=>t.kind===k).length]))})
   const rows=tools.filter(x=>(!f.kind||x.kind===f.kind)&&(!select.value||x.roles.includes(select.value))&&match(...Object.values(x),lib.abilities.find(a=>a.id===x.project_id)?.name))
   count(rows.length);toolList(rows)
 }else{
   const retained=new Set(lib.knowledge?.retained||[])
   $('origin').textContent=''
   if(lib.knowledge){
     choose({'':'全部课程',current:`本期 ${lib.knowledge.source_courses}`,retained:`历史保留 ${retained.size}`})
   }
   let rows=lib.courses||[]
   if(lib.knowledge&&f.kind)rows=rows.filter(r=>retained.has(r.id)===(f.kind==='retained'))
   rows=rows.filter(r=>readMatch(r,query.value));count(rows.length)
   for(const r of rows){
     const item=el(list,'div','');el(item,'small',(retained.has(r.id)?'历史保留 · ':'')+r.fields.join('、'))
     target(item,r.title,r.url)
     const d=el(item,'div','','course-source');d.id=r.id;el(d,'small',r.origins.join(' · '))
   }
 }
 if(viewID&&page!=='structure'){
   const row=[...list.querySelectorAll('.record')].find(e=>e.id===viewID)
   list.replaceChildren()
   const back=target(list,'← 返回'+labels[page],'#'+route,'return-list')
   if(row){row.querySelector('.inspect')?.remove();list.append(row)}
   else el(list,'p','未找到记录，请返回列表。')
   const [title,...meta]=(row?.querySelector('b')?.textContent||'记录详情').split('·')
   $('heading').textContent=title.trim()
   row?.querySelector('b')?.remove()
   $('origin').textContent=meta.join(' · ').trim()
   $('back').hidden=true
   back.focus({preventScroll:true})
 }
 query.parentElement.hidden=!!viewID||page==='structure'&&!!detail
 $('filters').hidden=query.parentElement.hidden
 document.title=$('heading').textContent+' · 鱼鱼公司'
}
