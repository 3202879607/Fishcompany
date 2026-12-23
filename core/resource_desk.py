"""Shared read model for the resource centre and coordinator."""
import json
import sqlite3
from contextlib import closing
from core.shared_day import LANES, assigned
from mode_request import _unique_object
from model_directory import choices,load
from economy import ROLES,digest,HIGH,LOCAL
import deepseek
from core import openai_client
from model_profiles import validate_profiles, group_calls
from flash_limit import configured
from flash_cost import estimate


def registry(db):
    if db.execute("SELECT 1 FROM sqlite_master WHERE name='resource_profiles'").fetchone():
        row=db.execute("SELECT version,profiles,cap FROM resource_profiles ORDER BY version DESC LIMIT 1").fetchone()
        if row:
            return row[0],json.loads(row[1]),row[2]
    return 0,[],None


def managed(items):
    # Old presets had no ID and never implied a binding.
    return [dict(p,id=p.get("id") or "p-"+digest(json.dumps(p,sort_keys=True))[:16],
                 enabled=p.get("enabled",True)) for p in items]


def catalog(home,options):
    known={("office",HIGH):("gpt","普通岗位 · 按职责授权"),
           ("official",deepseek.MODEL):("ds","普通岗位 · 按职责授权"),
           ("local",LOCAL):("qwen","本机专用 · 知识任务"),
           ("codexapi",openai_client.MODEL):("gpt","未配置")}
    result=[]
    for line,info in load(home).get("lines",{}).items():
        for name,variants in info["models"].items():
            model,status=known.get((line,name),("catalog:"+line+":"+name,"待接入 · 暂无执行器"))
            usable=model in ("gpt","ds") and line in ("office","official") and info.get("ok") is True
            result.append(dict(model=model,name=name,line=line,usable=usable,
                status=status if info.get("ok") else "目录同步失败 · 待读回",
                levels=options.get(model,{}).get(line,variants),updated=info.get("updated")))
    return result


def identity(c):
    return c["model"],c["line"],c["thinking"]


def shared(key,c):
    import fishcore
    return (key in fishcore.ALLOWED or key.startswith("new-")) and (
        (c["model"],c["line"]) in (("gpt","office"),("ds","official")))


def usages(sheets):
    import fishcore
    for mode,sheet in sheets.items():
        base={r["id"]:r for r in sheet["base"]}
        for row in sheet["rows"]:
            key=row["id"]
            active=sheet["applied"].get(key)
            live=active or base.get(key)
            levels=[]
            if live:
                levels.append((live,"已应用" if active else "默认" if key in fishcore.ALLOWED else "专项 / 登记"))
            if not live or fishcore.profile(row)!=fishcore.profile(live):
                levels.append((row,"方案 · 未应用"))
            for rule,source in levels:
                for c in rule.get("candidates") or [rule]:
                    if c["model"]=="none":
                        continue
                    owner=row["owner"]
                    yield dict(mode=mode,duty=key,owner=fishcore.PEOPLE[owner],title=row["title"],
                        model=c["model"],line=c["line"],thinking=c["thinking"],resource=None,
                        source=source+(" · 已停用" if not rule["enabled"] or not c["enabled"] else "")
                            +{"busy":" · 忙时","complex":" · 仅复杂"}.get(c.get("condition"),""),
                        href=f"#fishcore/{owner}/{mode}/{key}")


def settings(db,home,*,full=False):
    import fishcore,power
    options=choices(home)["options"]
    version,items,limit=registry(db)
    result=dict(version=version,profiles=items,managed=managed(items),limit=limit,effective=configured(db),
                    options={k:options[k] for k in ("gpt","ds")})
    if full:
        sheets={mode:fishcore.sheet(db,mode) for mode in power.MODES}
        result.update(current=power.policy(db)["mode"],uses=list(usages(sheets)),catalog=catalog(home,options))
        groups={identity(p):p for p in result["managed"]}
        used={p["id"] for p in groups.values()}
        for u in result["uses"]:
            if shared(u["duty"],u):
                if identity(u) not in groups:
                    p=managed([{k:u[k] for k in ("model","line","thinking")}])[0]
                    while p["id"] in used:
                        p["id"]="p-"+digest(p["id"])[:16]
                    used.add(p["id"])
                    groups[identity(u)]=p
                u["resource"]=groups[identity(u)]["id"]
        result["managed"]=list(groups.values())
        result["stamp"]=digest(json.dumps([version,result["current"],[s["version"] for s in sheets.values()],
                                           result["catalog"]],sort_keys=True))
    return result


def save(company,body):
    obj=json.loads(body.decode(),object_pairs_hook=_unique_object)
    if isinstance(obj,dict) and "stamp" in obj:
        from core.group_edit import apply
        return apply(company,obj)
    if (type(obj)!=dict or set(obj)!={"version","confirmed","profiles","limit"} or obj["confirmed"] is not True
            or type(obj["version"])!=int or obj["limit"] is not None and
            (type(obj["limit"])!=int or not 4096<=obj["limit"]<=393216)):
        raise ValueError("配置参数无效")
    with company.db(True) as db:
        old=settings(db,company.path.parent)
        if any("id" in p for p in old["profiles"]):
            raise ValueError("请刷新后使用共享配置")
        if old["version"]!=obj["version"] or db.execute("SELECT 1 FROM runs WHERE state IN ('已派发','待核对')").fetchone():
            raise ValueError("版本变化或有未结调用")
        items=validate_profiles(obj["profiles"],old["options"])
        write(db,obj["version"],items,obj["limit"])
        return settings(db,company.path.parent)


def write(db,version,items,limit):
    db.execute("""CREATE TABLE IF NOT EXISTS resource_profiles(
            version INTEGER PRIMARY KEY,profiles TEXT NOT NULL,cap INTEGER CHECK(cap BETWEEN 4096 AND 393216),
            changed INTEGER NOT NULL DEFAULT (unixepoch()))""")
    db.execute("INSERT INTO resource_profiles(version,profiles,cap) VALUES(?,?,?)",
               (version+1,json.dumps(items),None if limit==131072 else limit))


def total(values):
    return sum(values) if isinstance(values,(tuple,list)) and len(values)==4 and all(type(x)==int and x>=0 for x in values) else None


def metering(line,usage):
    tokens=total(usage)
    cost=None
    if line=="official" and tokens is not None:
        a,b,c,d=usage
        cost=format(estimate(a+c,b,d,peak=True),".6f")
    return dict(tokens=tokens,estimate=cost)


def calls(db,home,day):
    rows=[]
    for rid,task,role,model,line,state,payer,auto,mode,step,effort,version,epoch,reason,*usage in db.execute("""
        SELECT r.id,r.task,r.role,r.model,m.alias,r.state,h.payer,coalesce(j.payer,p.payer),m.mode,m.step,
        cfg.thinking,cfg.version,cfg.duty_version,cr.reason,
        r.input,r.cached,r.written,r.output FROM runs r LEFT JOIN model_routes m ON m.run=r.id
        LEFT JOIN route_settings cfg ON cfg.run=r.id LEFT JOIN candidate_receipts cr ON cr.run=r.id
        LEFT JOIN department_holds h ON h.run=r.id LEFT JOIN auto_steps a ON a.run=r.id
        LEFT JOIN automatic_jobs j ON j.fingerprint=a.job LEFT JOIN seats s ON s.run=r.id
        LEFT JOIN squad_payers p ON p.squad=s.squad
        WHERE coalesce(h.day,r.day)=? AND r.state!='未发出' ORDER BY r.id DESC""",(day,)):
        dept=payer or assigned(task,role) or auto or ("质量" if role in ("tester","review") else
              "经营" if role in ("coordinator","service","ceo","assistant") else "项目")
        rows.append(dict(id=f"#{rid}",task=task,role=ROLES.get(role,(role,))[0],model=model or "未知模型",
                         line=line or "未知线路",state=state,department=dept+"部",mode=mode,step=step,thinking=effort,
                         version=version,dutyVersion=epoch,reason=reason,**metering(line,usage)))
    warning=""
    return group_calls(rows),warning
