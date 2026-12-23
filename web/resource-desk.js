const openDepartments=new Set()
function drawCalls(parent,groups){
 if(!groups.length)el(parent,'p','暂无调用记录')
 for(const group of groups){
  const box=el(parent,'div','','call-group')
  const button=el(box,'button',group.name)
  button.type='button'
  button.id='dept-calls-'+group.name
  for(const text of [`共 ${group.total} 次`,`已答复 ${group.done} 次`,`计量未知 ${group.unknown} 次`])
   el(button,'span',text.replace(/(\d+) 次/,'$1\u00a0次'))
  const details=el(box,'div')
  const expand=value=>{
   button.setAttribute('aria-expanded',String(value))
   button.title=(value?'收起':'展开')+group.name+'调用明细'
   details.hidden=!value
   if(value)openDepartments.add(group.name)
   else openDepartments.delete(group.name)
   if(!value||details.childElementCount)return
   for(const item of group.items){
    const row=el(details,'div','','call-line')
    el(row,'b',`${item.role} · ${item.task}`)
    el(row,'span',`${item.model} / ${item.line} · ${item.id}`)
    if(item.mode)el(row,'small',[fcModes[item.mode],item.step,item.reason,
      item.thinking?'思考 '+item.thinking:'思考未记录',
      item.version==null?'历史版本未记录':`资源 v${item.version} · 职责 v${item.dutyVersion}`].filter(Boolean).join(' · '))
    const info=el(row,'small',`${item.state} · `)
    el(info,'span',item.tokens==null?'计量未知':`${item.tokens.toLocaleString('zh-CN')}\u00a0tokens`)
    if(item.estimate!=null)el(info,'span',' · 峰价估算 ¥'+item.estimate)
   }
  }
  expand(openDepartments.has(group.name))
  button.onclick=()=>expand(details.hidden)
 }
}

function drawModels(parent, data, save) {
  const profiles = data.profiles.slice();
  const catalog = data.catalog;
  const uses = data.uses;
  const root = el(parent, "div", "", "md-root");
  const top = el(root, "div", "", "md-top");
  const name = p => {
    const c = entry(p);
    return (c && c.name || p.model) + " · " + p.line;
  };
  const entry = p => catalog.find(c => c.model === p.model && c.line === p.line);
  const level = v => v==='default'?'默认':fcThinking[v]||v;
  const same = (a, b) => a.model === b.model && a.line === b.line &&
    level(a.thinking) === level(b.thinking);
  const refs = p => uses.filter(u => u.resource === p.id);
  const button = (box, text, fn, cls) => {
    const b = el(box, "button", text, cls || "");
    b.type = "button";
    b.onclick = () => { if (!busy) fn(); };
    return b;
  };
  const field = (box, label, type = "search") => {
    const l = el(box, "label", label);
    const input = el(l, "input", "");
    input.type = type;
    return input;
  };
  let busy = false;
  el(top, "strong", "共享模型配置");
  button(top, "＋ 新增配置", () => directory(true), "md-primary");
  const list = el(root, "div", "", "md-list");
  const sorted = profiles.map(p => ({ p, rows: refs(p) }))
    .sort((a, b) => Number(b.p.enabled) - Number(a.p.enabled) ||
      b.rows.length - a.rows.length);
  for (const { p, rows } of sorted) {
    const b = button(list, "", () => edit(p), "md-item");
    const label=el(b,"span","","md-name")
    const svg=document.createElementNS('http://www.w3.org/2000/svg','svg')
    svg.setAttribute('viewBox','0 0 24 24');svg.setAttribute('class',p.model);svg.setAttribute('aria-hidden','true')
    const path=document.createElementNS(svg.namespaceURI,'path')
    path.setAttribute('d',p.model==='ds'?'M13 2 4 14h7l-1 8 10-13h-8z':'M12 2 3 7v10l9 5 9-5V7z M3 7l9 5 9-5M12 12v10M7.5 4.5l9 5')
    path.setAttribute('stroke','currentColor');path.setAttribute('fill','none');path.setAttribute('stroke-width','1.8');path.setAttribute('stroke-linejoin','round')
    svg.append(path);label.append(svg)
    const text=el(label,'span')
    el(text,'b',fcModelName(p.model));el(text,'small',p.line)
    el(b, "span", "思考 · "+level(p.thinking) + (p.enabled ? "" : " · 已停用"), "md-level");
    el(b, "span", rows.length + "\u00a0条职责", "md-count");
    b.dataset.search=[name(p),fcModelName(p.model),level(p.thinking),p.thinking,...rows.map(r=>r.owner+' '+r.title)].join(' ').toLowerCase()
    el(b, "span", "调整", "md-edit");
  }
  const empty=el(list,'p',profiles.length?'没有匹配的配置，可在下方模型目录中查找。':'还没有模型配置。')
  parent.filterModels=word=>{
    for(const b of list.querySelectorAll('button'))b.hidden=!b.dataset.search.includes(word.trim().toLowerCase())
    empty.hidden=!!list.querySelector('button:not([hidden])')
    if(route==='assets/models')$('matches').textContent=`${list.querySelectorAll('button:not([hidden])').length} 组配置`
  }
  const foot = el(root, "div", "", "md-tools");
  button(foot, `模型目录 · ${catalog.length}`, () => directory(false));
  button(foot, "岗位与调用", () => jobs(uses));
  button(foot, "Flash Max 上限 · " + (data.limit ?? "默认 128K"), limits);

  const dialog = document.createElement("dialog")
  dialog.className="md-dialog"
  dialog.onclose=()=>{dialog.remove();root.dataset.dirty='false'}
  dialog.onclick=e=>{if(e.target.closest('a')){if(busy)e.preventDefault();else dialog.close()}}
  dialog.oncancel = e => { if (busy) e.preventDefault(); };
  function close() {
    if (!busy) dialog.close();
  }
  function page(title) {
    root.dataset.dirty='true'
    if(!dialog.isConnected)document.body.append(dialog)
    dialog.replaceChildren();
    dialog.setAttribute("aria-label", title);
    const head = el(dialog, "div", "", "md-top");
    const h = el(head, "h2", title);
    h.tabIndex = -1;
    button(head, "取消", close);
    if (!dialog.open) dialog.showModal();
    h.focus();
    dialog.scrollTop = 0;
    return el(dialog, "div", "", "md-body");
  }
  function feedback(box) {
    const node = el(box, "p", "", "md-error");
    node.setAttribute("role", "alert");
    node.tabIndex = -1;
    return text => {
      node.textContent = text;
      if (text) node.focus();
    };
  }
  async function commit(next, limit, error) {
    if (busy) return;
    busy = true;
    error("");
    const controls = [...dialog.querySelectorAll("button:enabled,input:enabled,select:enabled")];
    const focus = document.activeElement;
    controls.forEach(c => c.disabled = true);
    try {
      const result = await save(next.map(p => ({ ...p })), limit);
      if (result === false) return;
      dialog.close();
      document.querySelector('.md-root .md-primary')?.focus()
    } catch (e) {
      error("保存失败：" + (e && e.message || "请重试"));
    } finally {
      busy = false;
      controls.forEach(c => c.disabled = false);
      if (dialog.open && !document.activeElement.matches('.md-error')) focus?.focus();
    }
  }
  function search(box, label, items, values, render) {
    const input = field(box, label);
    const count = el(box, "p", "");
    count.setAttribute("aria-live", "polite");
    const results = el(box, "div", "", "md-results");
    function update() {
      const words = input.value.trim().toLowerCase().split(/\s+/);
      results.replaceChildren();
      let n = 0;
      for (const item of items) {
        const text = values(item).join(" ").toLowerCase();
        if (!words.every(w => text.includes(w))) continue;
        render(results, item);
        n++;
      }
      count.textContent = n ? `共 ${n} 项` : "没有匹配项，请更换关键词";
    }
    input.oninput = update;
    update();
    input.focus();
  }
  function directory(add) {
    const box = page(add ? "新增配置" : `模型目录（${catalog.length}）`);
    search(box, "搜索模型、线路或状态", add ? catalog.filter(c => c.usable) : catalog,
      c => [c.model, c.name, c.line, c.status, ...c.levels],
      (out, c) => {
        const row = el(out, "div", "", "md-row");
        if (c.usable) button(row,name(c), () => edit(null, c));
        else el(row, "strong", name(c));
        el(row, "p", [c.status, c.levels.map(level).join("、")].filter(Boolean).join(" · "));
      });
  }
  function job(out, u) {
    const row = el(out, "div", "", "md-row");
    const title = [u.owner, u.title].filter(Boolean).join(" · ") || "查看岗位";
    let url;
    try {
      if (u.href) url = new URL(u.href, document.baseURI);
    } catch {}
    if (url && u.href.startsWith('#fishcore/')) {
      const a = el(row, "a", title);
      a.href = url.href;
    } else el(row, "strong", title);
    el(row, "p", [fcModes[u.mode], u.source, fcModelName(u.model), u.line, level(u.thinking)]
      .filter(Boolean).join(" · "));
  }
  function jobs(rows) {
    const box = page("岗位与调用");
    const links=el(box,'div','','md-links')
    target(links,'在 FishCore 分配模型 →','#fishcore')
    target(links,'查看派工回执 →','#team/coordinator')
    search(box, "搜索所有者、岗位、职责或模型", rows,
      u => [u.owner, u.title, u.mode,fcModes[u.mode], u.duty, u.source, u.model,fcModelName(u.model), u.line, level(u.thinking)], job);
  }
  function newId() {
    let id;
    do {
      const bytes = crypto.getRandomValues(new Uint8Array(8));
      id = "p-" + Array.from(bytes, b => b.toString(16).padStart(2, "0")).join("");
    } while (profiles.some(p => p.id === id));
    return id;
  }
  function edit(p, c = entry(p), copy) {
    const box = page(p ? "调整共享配置" : copy ? "复制为新配置" : "新增配置");
    el(box, "h3", name(p || c));
    const rows = p ? refs(p) : [];
    const label = el(box, "label", "思考强度");
    const select = el(label, "select", "");
    const levels = c && c.levels.length ? c.levels.slice() : [p?.thinking || ""];
    if (p && !levels.includes(p.thinking)) levels.unshift(p.thinking);
    for (const v of levels) {
      const option = el(select, "option", level(v));
      option.value = v;
    }
    const initial = p?.thinking??levels.find(thinking=>!profiles.some(x=>same(x,{...c,thinking})));
    if (levels.includes(initial)) select.value = initial;
    select.focus()
    const impact = el(box, "p", "", "md-impact");
    impact.setAttribute("aria-live", "polite");
    const error = feedback(box);
    function update() {
      error("");
      impact.textContent = p
        ? `三档共 ${rows.length} 条职责。` + (select.value !== p.thinking
          ? `确认后一起从「${level(p.thinking)}」改为「${level(select.value)}」。` : "")
        : "另建独立配置，原岗位保持不变。";
    }
    select.onchange = update;
    update();
    const actions = el(box, "div", "", "md-actions");
    const next=button(actions, "预览变更", () => {
      if (!p && !c?.usable) return error("该模型不可新增");
      const draft = p ? { ...p, thinking: select.value } :
        { model: c.model, line: c.line, thinking: select.value, enabled: true };
      if (!p && profiles.some(x => same(x, draft)))
        return error("已有相同模型、线路和档位，请选择其他档位。");
      if (!p) {
        try { draft.id = newId(); }
        catch { return error("无法生成配置编号，请重试"); }
      }
      commit(p ? profiles.map(x => x === p ? draft : x) : [...profiles, draft], data.limit, error);
    }, "md-primary");
    if (!p) return;
    select.onchange=()=>{update();next.disabled=!c?.usable||select.value===p.thinking}
    select.onchange()
    if (c?.usable) button(actions, "复制为新配置", () => edit(null, c, p));
    if (!rows.length) {
      button(actions, p.enabled ? "停用" : "启用", () =>
        commit(profiles.map(x => x === p ? { ...x, enabled: !p.enabled } : x), data.limit, error));
      button(actions, "删除", () => commit(profiles.filter(x => x !== p), data.limit, error));
    } else {
      const toggle=button(box, `查看关联职责（${rows.length}）`,()=>{
        links.hidden=!links.hidden
        toggle.setAttribute('aria-expanded',String(!links.hidden))
        if(!links.childElementCount)rows.forEach(u=>job(links,u))
      })
      toggle.setAttribute('aria-expanded','false')
      const links=el(box,'div')
      links.hidden=true
    }
  }
  function limits() {
    const box = page("Flash Max 上限");
    const input = field(box, "留空使用官方默认，或填写 4096 至 393216 的整数", "text");
    input.inputMode = "numeric";
    input.value = data.limit ?? "";
    const error = feedback(box);
    input.oninput = () => error("");
    button(box, "预览变更", () => {
      const raw = input.value.trim();
      const n = raw ? Number(raw) : null;
      if (raw && (!/^\d+$/.test(raw) || n < 4096 || n > 393216)) {
        error("请输入 4096 至 393216 的整数，或留空。");
        input.focus();
        return;
      }
      commit(profiles, n, error);
    }, "md-primary");
    input.focus();
  }
}
function confirmModels(data,profiles,limit,plan){
 return new Promise(resolve=>{
  const dialog=el(document.body,'dialog','','model-confirm')
  const title=el(dialog,'h2','确认共享变更')
  title.id='model-confirm-title';dialog.setAttribute('aria-labelledby',title.id)
  const changes=[]
  const describe=p=>`${fcModelName(p.model)} · ${p.line} · ${p.thinking}${p.enabled?'':'（停用）'}`
  for(const old of data.managed){
   const next=profiles.find(p=>p.id===old.id)
   if(!next||describe(old)!==describe(next))changes.push(describe(old)+' → '+(next?describe(next):'删除'))
  }
  for(const p of profiles)if(!data.managed.some(x=>x.id===p.id))changes.push('新增 '+describe(p))
  if(limit!==data.limit)changes.push('所有 Flash Max 新请求上限：'+(limit??'官方默认 128K')+'，按上限预占。')
  for(const text of changes)el(dialog,'p',text)
  if(plan.merged)el(dialog,'p','将并入已有组，之后一起调整。','attention')
  const tasks=Object.keys(plan.tasks)
  el(dialog,'p',tasks.length?'以下事项需重新确认：'+tasks.join('、'):'没有进行中的事项需要重新确认。')
  el(dialog,'p','仅影响后续派工。专项、本机和历史回执不随岗位调整。')
  const details=el(dialog,'div','','model-impact')
  for(const [mode,keys] of Object.entries(plan.changes)){
   el(details,'h3',`${fcModes[mode]} · ${keys.length} 条职责`)
   for(const key of keys){
    const u=data.uses.find(x=>x.mode===mode&&x.duty===key)
    el(details,'div',u?`${u.owner} · ${u.title}（${key}）`:key)
   }
  }
  const bar=el(dialog,'div','','fc-strip')
  const cancel=el(bar,'button','取消')
  cancel.onclick=()=>dialog.close()
  el(bar,'button','确认保存','md-primary').onclick=()=>dialog.close('save')
  dialog.onclose=()=>{dialog.remove();resolve(dialog.returnValue==='save')}
  dialog.showModal();cancel.focus()
 })
}
let modelPanel
function resourceModels(panel,live,word=''){
 const data=live.settings
 if(!data){el(panel,'p','模型设置尚未接入，请核对服务版本。');return}
 if(!data.catalog){
  el(panel,'p','当前服务仅支持旧预设。共享编辑需切换新版服务。')
  for(const profile of data.profiles)el(panel,'p',`${profile.model} · ${profile.line} · ${profile.thinking}`)
  target(panel,'查看并编辑 FishCore 岗位 →','#fishcore','entry')
  return
 }
 if(!modelPanel||modelPanel.stamp!==data.stamp&&!modelPanel.node.querySelector('[data-dirty=true]')){
  const node=document.createElement('div')
  const state=modelPanel={node,stamp:data.stamp}
  drawModels(node,{...data,profiles:data.managed},async(profiles,limit)=>{
   if(document.documentElement.dataset.preview)throw Error('只读预览')
   const send=async token=>{
    const response=await fetch('/api/resource-models',{method:'POST',headers:{'Content-Type':'application/json'},
     body:JSON.stringify({profiles,limit,stamp:state.stamp,token}),signal:AbortSignal.timeout(12000)})
    const result=await response.json()
    if(!response.ok)throw Error(result.error||'请检查版本、模型目录和未结调用。')
    return result
   }
   const plan=await send('')
   if(!await confirmModels(data,profiles,limit,plan))return false
   const saved=await send(plan.token)
   state.stamp=saved.stamp
   live.settings=saved
   cache.delete('fishcore')
   modelPanel=null
   await refresh(true)
   if(page==='assets')notice('模型设置已保存 · v'+saved.version)
  })
 }
 if(modelPanel.stamp!==data.stamp){
  const b=el(panel,'button','配置已更新 · 放弃草稿并重新加载')
  b.onclick=()=>{modelPanel=null;show()}
 }
 modelPanel.node.filterModels(word)
 panel.append(modelPanel.node)
}
function resourceCalls(panel,live,word=''){
 if(!live?.calls){el(panel,'p','调用明细暂不可读');return}
 if(live.warning)el(panel,'p',live.warning,'attention')
 const groups=!word.trim()?live.calls:live.calls.map(g=>{
  const items=g.items.filter(x=>[g.name,x.task,x.model,x.line,x.role,x.state,x.id,x.thinking,x.step,x.reason,fcModes[x.mode]].join(' ').toLowerCase().includes(word.trim().toLowerCase()))
  return {...g,items,total:items.length,done:items.filter(x=>x.state==='已答复').length,unknown:items.filter(x=>x.tokens==null).length}
 }).filter(g=>g.total)
 el(panel,'small',`${live.observed} · 北京时间今日${word?'匹配':''} ${groups.reduce((n,g)=>n+g.total,0)} 次 · 含公开阅读，未发出不计`)
 drawCalls(panel,groups)
}
