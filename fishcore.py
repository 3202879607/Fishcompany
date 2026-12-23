"""Owner's per-tier duty plans. Only explicit overrides reach ordinary dispatch."""
import json
import re
from duty_catalog import PEOPLE, PROS, defaults, OLD_TITLES, REPORT_ROLES
from duty_merge import merge
from economy import digest
from mode_request import _unique_object
import power
import model_directory
from core import candidates

STEPS=("understand","research","implement","selfcheck")
ALLOWED={role+"."+step for role in PROS for step in STEPS}
ALLOWED.update(role+".other" for role in REPORT_ROLES)
EXTRA_STAGES={
    **{role+"."+step:label for role in PROS for step,label in
       (("script","编写验证脚本"),("analysis","分析验证结果"))},
    "ceo.priority":"评估优先级","ceo.risk":"分析经营风险",
    "assistant.summary":"汇总交付证据","assistant.escalate":"整理待决定事项",
    "tester.script":"独立设计测试脚本","tester.reproduce":"分析复现条件",
    "review.evidence":"复核测试证据","knowledge.course":"整理课程线索",
}
FIXED={r+".architecture" for r in PROS}|{"tester.test","tester.acceptance","review.review",
    "tester.script","tester.reproduce","review.evidence"}
ALLOWED.update(EXTRA_STAGES)
ALLOWED.update(FIXED)
CUSTOM_ROLES={"designer","backend","frontend","ceo","assistant","tester","review"}
LOCAL_GATES={"coordinator.queue","coordinator.conflict","coordinator.dedup",
             "planner.intake","planner.assign","planner.inspect","planner.merge","planner.integrate",
             "planner.verify","planner.submit","tester.regression","review.version"}


def kind(row):
    key=row["id"]
    if key.startswith("service."):
        return {"service.consult":"max","service.report":"report"}.get(key,"local")
    if key in FIXED:
        return "fixed"
    if key in ALLOWED:
        return "live"
    if key.startswith("new-") or key.endswith(".other"):
        return "missing"
    if key.startswith("planner."):
        return "lead"
    if key.startswith("knowledge."):
        return "special"
    if row["model"]=="none":
        return "local"
    return "special"
FIELDS={"id","owner","title","note","enabled","model","thinking","line"}


def latest(db,mode):
    if db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='duty_history'").fetchone():
        row=db.execute("SELECT id,plan,applied FROM duty_history WHERE mode=? ORDER BY id DESC LIMIT 1",(mode,)).fetchone()
        if row:
            return row[0],json.loads(row[1]),json.loads(row[2])
    return 0,None,{}


def override(db,task,mode,role,step):
    if role=="service" and step=="consult":
        return dict(enabled=True,model="ds",thinking="max",line="official")
    if isinstance(step,str) and step.startswith("new-"):
        rule=latest(db,mode)[2].get(step)
        if (not rule or role not in CUSTOM_ROLES or rule.get("owner")!=role
                or task in power.SPECIAL or task=="F99"):
            raise ValueError("自定义职责未应用或超出授权范围")
        return candidates.resolve(db,task,rule)
    if step in ("other","other_selfcheck"):
        from other_duty import check_other
        check_other(role,task in power.SPECIAL or task=="F99")
        return candidates.resolve(db,task,latest(db,mode)[2].get(role+".other",dict(enabled=True,model="ds",thinking="max",line="official")))
    if task in power.SPECIAL or task=="F99" or f"{role}.{step}" not in ALLOWED:
        return None
    rule=candidates.resolve(db,task,latest(db,mode)[2].get(role+"."+step))
    # Owner's one-revision Flash trial. Preserve disabled duties and account routing.
    return rule


def compatible_rows(base,plan):
    if plan is None:
        return base
    catalog={r["id"]:r for r in base}
    # Old plans already contain this ID, so merging missing IDs alone cannot upgrade it.
    for i,r in enumerate(plan):
        if (r["id"]=="backend.other" and r["owner"]=="backend" and not r["enabled"]
                and r["model"]=="none" and "backend.other" in catalog):
            report=catalog["backend.other"].copy()
            if r["title"]!="其他 · 临时事项":
                report["title"]=r["title"]
            if r["note"] not in ("待指定，仅记录方案","待指定执行方式"):
                report["note"]=r["note"]
            plan=[*plan[:i],report,*plan[i+1:]]
            break
    existing={r["id"] for r in plan}
    if catalog.keys() <= existing:
        return plan
    rows=merge(base,plan)
    if "tester.script" in existing:
        return rows
    for row in rows:
        key=row["id"]
        if key in OLD_TITLES and row["title"]==OLD_TITLES[key]:
            row["title"]=catalog[key]["title"]
        if key.startswith("tester.") and row["note"]=="岗位职责":
            row["note"]=catalog[key]["note"]
    return rows


def sheet(db,mode):
    if mode not in power.MODES:
        raise ValueError("未知档位")
    epoch,plan,applied=latest(db,mode)
    generation,config=power.departments(db)
    base=defaults(mode,config)
    return dict(rows=compatible_rows(base,plan),base=base,applied=applied,
                version=digest(json.dumps([epoch,generation,base],sort_keys=True)))


def read(company):
    from core.operations import report
    with company.db() as db:
        policy=power.policy(db)
        reports={}
        for task,rev,mode in policy["active"]:
            for role, in db.execute("""SELECT DISTINCT field FROM squads JOIN seats ON squad=squads.id
                    JOIN model_routes USING(run) WHERE task=? AND revision=? AND step='other'""",(task,rev)):
                reports.setdefault(mode+"."+role,[]).append(task)
        from core import account_alerts
        from core.resource_desk import settings
        return dict(people=PEOPLE,current=policy["mode"],allowed=sorted(ALLOWED),automation=report(db),
                    kinds={r["id"]:kind(r) for r in defaults(policy["mode"],policy["departments"])},
                    gates=sorted(LOCAL_GATES),
                    custom_roles=sorted(CUSTOM_ROLES),
                    runtime=policy,warnings=account_alerts.read(db),
                    slot={},
                    recent=[dict(r) for r in db.execute("""SELECT r.id,r.task,r.role,r.model,r.state,m.mode,m.step,m.alias,c.reason
                        FROM model_routes m JOIN runs r ON r.id=m.run LEFT JOIN candidate_receipts c ON c.run=m.run
                        ORDER BY r.id DESC LIMIT 60""")],
                    directory=model_directory.choices(company.path.parent),resources=settings(db,company.path.parent,full=True),
                    reports=reports,
                    sheets={mode:sheet(db,mode) for mode in power.MODES})


def validate(rows,base,options=None,previous=None):
    from duty_choice import validate_choice
    # Preserve the original custom capacity (200 rows minus 59 built-ins).
    if type(rows)!=list or not len(base)<=len(rows)<=len(base)+141:
        raise ValueError("保留原职责，每档最多新增 141 条")
    fixed={r["id"] for r in base}
    service={r["id"]:r for r in base if r["owner"] in ("service",)}
    seen=set()
    for r in rows:
        if (type(r)!=dict or set(r)-{"candidates"}!=FIELDS or type(r["enabled"])!=bool or
                any(type(r[k])!=str for k in FIELDS-{"enabled"}) or r["owner"] not in PEOPLE):
            raise ValueError("请核对负责人和启停状态")
        key=r["id"]
        if (key in service or r["owner"]=="service") and service.get(key)!=r:
            raise ValueError("勤务操作及模型由公司宪法固定")
        if (key in ALLOWED and r["model"] in ("qwen","none") and previous
                and profile(r)!=profile(previous.get(key,{}))):
            raise ValueError("普通派工不能选择未接入的本机线路")
        if (previous and "candidates" in previous.get(key,{}) and "candidates" not in r):
            raise ValueError("候选列表缺失")
        if "candidates" in r and (not previous or r!=previous.get(key)):
            candidates.validate(r,options)
        if key in seen or key not in fixed and not re.fullmatch(r"new-[a-z0-9-]{1,48}",key):
            raise ValueError("职责编号不符或重复")
        seen.add(key)
        if not r["title"].strip() or len(r["title"])>120 or len(r["note"])>300:
            raise ValueError("职责须为 1–120 字，说明不超过 300 字")
        for text in (r["title"],r["note"]):
            if re.search(r"[\x00-\x1f\ud800-\udfff]|sk-[a-z0-9_-]{12,}|bearer\s+|PRIVATE KEY",text,re.I):
                raise ValueError("请移除控制字符或敏感内容")
        if options is None:
            validate_choice(r["model"],r["thinking"],r["line"])
        elif r["thinking"] not in options.get(r["model"],{}).get(r["line"],[]):
            if not previous or profile(r)!=profile(previous.get(key,{})):
                raise ValueError("未登记的模型或思考强度")
    if not fixed<=seen:
        raise ValueError("内置职责只能停用")


class Conflict(ValueError):
    pass


def profile(row):
    result={k:row.get(k) for k in ("enabled","model","thinking","line")}
    if "candidates" in row:
        result["candidates"]=row["candidates"]
    return result


def impact(db,mode,keys):
    policy=power.policy(db)
    tasks={}
    for task,rev,current in policy["active"]:
        if current!=mode or task in power.SPECIAL or task=="F99":
            continue
        for key in keys:
            if key.startswith("new-"):
                tasks[task]=rev
                break
            role=key.split(".")[0]
            if role not in policy["scopes"].get(task,[]):
                continue
            if key.endswith(".other") and not db.execute("""SELECT 1 FROM squads
                    JOIN seats ON squad=squads.id JOIN model_routes USING(run)
                    WHERE task=? AND revision=? AND field=? AND step='other'""",(task,rev,role)).fetchone():
                continue
            tasks[task]=rev
            break
    return tasks


def runnable(r,options):
    custom=r["id"].startswith("new-") and r["owner"] in CUSTOM_ROLES
    return ((custom or r["id"] in ALLOWED and r["owner"]==r["id"].split(".")[0])
            and (r["id"] not in FIXED and r["owner"] not in ("tester","review") or (r["model"],r["line"])==("gpt","office"))
            and r["model"] in ("gpt","ds") and r["line"] in ("office","official")
            and r["thinking"] in options.get(r["model"],{}).get(r["line"],[]))


def save(company,body):
    data=json.loads(body.decode(),object_pairs_hook=_unique_object)
    if type(data)!=dict or set(data)!={"mode","version","action","rows","confirmed"} or data["confirmed"] is not True:
        raise ValueError("需要明确确认")
    mode,action,rows=data["mode"],data["action"],data["rows"]
    with company.db(True) as db:
        old=sheet(db,mode)
        if old["version"]!=data["version"]:
            raise Conflict("此档已更新，草稿保留")
        options=model_directory.choices(company.path.parent)["options"]
        previous={r["id"]:r for r in old["rows"]}
        validate(rows,old["base"],options,previous)
        from core.resource_desk import registry,identity,shared
        disabled={identity(p) for p in registry(db)[1] if not p.get("enabled",True)}
        for row in rows:
            key=row["id"]
            if action=="reset:"+key:
                row=next(r for r in old["base"] if r["id"]==key)
            if any(shared(key,c) and identity(c) in disabled for c in row.get("candidates") or [row]):
                raise Conflict("该共享配置已停用，请先在资源中心启用")
        active=old["applied"].copy()
        if type(action)!=str:
            raise ValueError("无效操作")
        if action=="save" and any(r.get("candidates")!=previous.get(r["id"],{}).get("candidates") for r in rows):
            raise ValueError("更改候选须先预览再确认")
        if action=="preview" or action.startswith("commit:"):
            updated=[]
            recorded=[]
            for r in rows:
                key=r["id"]
                before=previous.get(key,{})
                if before==r:
                    continue
                if key.startswith("new-") and runnable(r,options):
                    active[key]=dict(profile(r),owner=r["owner"])
                    updated.append(key)
                elif key.startswith("new-") and key in active:
                    raise ValueError("请先停用或删除原自定义职责，再更改为未授权线路")
                elif runnable(r,options) and profile(before)!=profile(r) and active.get(key)!=profile(r):
                    active[key]=profile(r)
                    updated.append(key)
                else:
                    recorded.append(key)
            for key in sorted(previous.keys()-{r["id"] for r in rows}):
                (updated if active.pop(key,None) else recorded).append(key)
            tasks=impact(db,mode,updated)
            token=digest(json.dumps([mode,old["version"],rows,updated,recorded,tasks],sort_keys=True))
            if action=="preview":
                return dict(updated=updated,recorded=recorded,tasks=tasks,token=token)
            if action!="commit:"+token:
                raise Conflict("影响范围已变，请重新确认")
        elif action!="save":
            if rows!=old["rows"] or type(action)!=str:
                raise ValueError("请先保存本档")
            verb,_,key=action.partition(":")
            if key not in ALLOWED or verb not in ("apply","reset"):
                raise ValueError("此项不支持直接派工")
            role=key.split(".")[0]
            r=next(r for r in rows if r["id"]==key)
            if verb=="reset":
                active.pop(key,None)
            else:
                if not runnable(r,options):
                    raise ValueError("改派及专项线路需独立授权")
                active[key]=profile(r)
            tasks=impact(db,mode,[key])
        if active!=old["applied"]:
            if db.execute("SELECT 1 FROM runs WHERE state IN ('已派发','待核对')").fetchone():
                raise Conflict("有在途请求，未保存，请稍后重试")
            for task,rev in tasks.items():
                db.execute("UPDATE tasks SET revision=revision+1 WHERE id=?",(task,))
                company.record(db,task,f"FishCore v{rev+1}",action)
        if rows!=old["rows"] or active!=old["applied"]:
            write_history(db,mode,rows,active)
        return sheet(db,mode)


def write_history(db,mode,rows,active):
    db.execute("""CREATE TABLE IF NOT EXISTS duty_history(id INTEGER PRIMARY KEY,
                       mode TEXT,plan TEXT,applied TEXT,changed TEXT DEFAULT CURRENT_TIMESTAMP)""")
    db.execute("INSERT INTO duty_history(mode,plan,applied) VALUES(?,?,?)",
               (mode,json.dumps(rows),json.dumps(active)))
