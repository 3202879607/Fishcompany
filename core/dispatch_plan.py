"""Local coordinator: turn deliverables, not employee names, into a signed work order."""
import json
from contextvars import ContextVar

import fishcore
import power
import squads
from economy import digest
from core import coordination, operations, resources, router

ROLES={"design":"designer","service":"backend","page":"frontend"}
INTAKE=ContextVar("dispatch_complexity",default=None)
SCHEMA="""
CREATE TABLE IF NOT EXISTS dispatch_complex(
 task TEXT NOT NULL,revision INTEGER NOT NULL,PRIMARY KEY(task,revision));
CREATE TABLE IF NOT EXISTS dispatch_orders(
 task TEXT NOT NULL, revision INTEGER NOT NULL, intent TEXT NOT NULL, payer TEXT NOT NULL,
 roles TEXT NOT NULL, PRIMARY KEY(task,revision));
CREATE TABLE IF NOT EXISTS dispatch_confirmations(
 token TEXT PRIMARY KEY, task TEXT NOT NULL, revision INTEGER NOT NULL,
 field TEXT NOT NULL, created TEXT DEFAULT CURRENT_TIMESTAMP);
"""


def order(kinds, done):
    if not isinstance(kinds,list) or not kinds or any(type(k)!=str or k not in ROLES for k in kinds):
        raise ValueError("交付类型须为 design、service 或 page")
    required={ROLES[k] for k in kinds}
    if len(required)!=len(kinds) or not isinstance(done,set) or not done<=required:
        raise ValueError("交付类型重复或签署范围不符")
    upstream=required-{"frontend"}
    if "frontend" in done and not upstream<=done:
        raise ValueError("上游变更，须重新核对前端")
    return [r for r in ROLES.values() if r in required-done and (r!="frontend" or upstream<=done)]


def gates(db,task,mode):
    policy=coordination.policy(db)
    if not policy["enabled"]:
        raise ValueError("统筹鱼已停用")
    sheet=fishcore.sheet(db,mode)
    for row in sheet["rows"]:
        if row["id"] in fishcore.LOCAL_GATES and not row["enabled"]:
            raise ValueError(row["id"]+" 已停用，不能跳过必需职责")
    for who,step in (("tester","test"),("tester","acceptance"),("review","review")):
        router.route(db,task,mode,step,who)
    return policy["epoch"]


def validate_order(db,task,rev,field,intent):
    row=db.execute("SELECT intent,roles FROM dispatch_orders WHERE task=? AND revision=?",(task,rev)).fetchone()
    if row and row[0]!=intent:
        raise ValueError("已有统筹排单，须按原契约预览")
    if not row:
        return
    roles=json.loads(row[1])
    if field not in roles:
        raise ValueError("岗位不属于本单")
    if field=="frontend":
        done={s["field"] for s in squads.groups(db,task,rev) if s["accepted_build"]}
        if not set(roles)-{"frontend"}<=done:
            raise ValueError("前端依赖尚未签署")


def complete(db,task,rev,teams):
    row=db.execute("SELECT roles FROM dispatch_orders WHERE task=? AND revision=?",(task,rev)).fetchone()
    if row and set(json.loads(row[0]))!={s["field"] for s in teams}:
        raise ValueError("统筹排单尚未全部完成")


def progress(db,task,rev):
    row=db.execute("SELECT roles,payer FROM dispatch_orders WHERE task=? AND revision=?",(task,rev)).fetchone()
    if not row:
        return []
    teams={s["field"]:s for s in squads.groups(db,task,rev)}
    states=dict(db.execute("""SELECT field,CASE WHEN state='进行中' AND
        (expires IS NULL OR expires<=unixepoch()) THEN '停止待核' ELSE state END
        FROM automatic_jobs LEFT JOIN auto_leases ON job=fingerprint
        WHERE task=? AND revision=?""",(task,rev)))
    roles=json.loads(row["roles"])
    waiting=any(r!="frontend" and (r not in teams or not teams[r]["accepted_build"]) for r in roles)
    return [dict(field=r,payer=row["payer"],state="已签署" if r in teams and teams[r]["accepted_build"]
                 else states.get(r,"等待上游签署" if r=="frontend" and waiting else "待项目鱼确认")) for r in roles]


def plan_work(company,task,revision,request,approve=None,*,single=None,pair=None):
    complex_task=request.get("complex",False) if type(request)==dict else False
    if type(complex_task)!=bool:
        raise ValueError("复杂任务标记须为布尔值")
    token=INTAKE.set((task,complex_task))
    try:
        return _plan(company,task,revision,request,approve,single=single,pair=pair)
    finally:
        INTAKE.reset(token)


def _plan(company,task,revision,request,approve,*,single,pair):
    if task in power.SPECIAL or task=="F99":
        raise ValueError("专项走独立授权")
    if type(request)!=dict or set(request)-{"complex"}!={"goal","acceptance","payer","deliverables"}:
        raise ValueError("须提交目标、验收条件、委托部门和交付物")
    payer=request["payer"]
    items=request["deliverables"]
    if (type(items)!=dict or type(payer)!=str or payer not in operations.CAPS or
            any(type(v)!=str or not v.strip() for v in [request["goal"],request["acceptance"],*items.values()])):
        raise ValueError("请核对脱敏契约与委托部门")
    kinds=list(items)
    order(kinds,set())
    roles=[r for k,r in ROLES.items() if k in items]
    intent=digest(json.dumps(request,sort_keys=True))
    with company.db() as db:
        for role in roles:
            grant=squads.check(db,task,revision,role)
        if "review" not in grant["roles"].split(","):
            raise ValueError("缺少回审授权")
        mode=squads.current_mode(db,task)
        epoch=gates(db,task,mode)
        version,on,_=operations.policy(db)
        if not on:
            raise ValueError("自动派工已关闭")
        existing=db.execute("SELECT intent FROM dispatch_orders WHERE task=? AND revision=?",(task,revision)).fetchone()
        if existing and existing[0]!=intent:
            raise ValueError("同版契约已登记，变更须升版")
        teams={s["field"]:s for s in squads.groups(db,task,revision)}
        if not existing and (teams or db.execute("SELECT 1 FROM automatic_jobs WHERE task=? AND revision=?",
                                                 (task,revision)).fetchone()):
            raise ValueError("已有专业流程，不接管旧单")
        done={r for r in roles if r in teams and teams[r]["accepted_build"]}
        ready=order(kinds,done)
        waiting=[r for r in roles if r not in ready and r not in done]
        config=fishcore.sheet(db,mode)["version"]
        identity=resources.identity(db)
        signatures={r:teams[r]["accepted_build"] for r in done}
        jobs=dict(db.execute("SELECT field,state FROM automatic_jobs WHERE task=? AND revision=?",(task,revision)))
        for role in roles:
            for stage in ("architecture","implement","selfcheck"):
                router.route(db,task,mode,stage,role)
    # Only the redacted common portion goes to architecture. The two seats stay isolated.
    prefix="目标："+request["goal"]+"\n验收："+request["acceptance"]+"\n"
    if "[实现鱼]" in prefix or "[测试鱼]" in prefix:
        raise ValueError("目标和验收条件不能包含分席标记")
    contracts={ROLES[k]:prefix+v for k,v in items.items()}
    if any(text.count("\n[实现鱼]\n")!=1 or text.count("\n[测试鱼]\n")!=1 or
           text.index("\n[实现鱼]\n")>text.index("\n[测试鱼]\n") for text in contracts.values()):
        raise ValueError("每份契约须有独立实现和测试段")
    for kind,body in items.items():
        role=ROLES[kind]
        if not body.partition("\n[实现鱼]\n")[0].strip():
            raise ValueError("缺少共同契约")
        squads.preview(task,revision,role,contracts[role],1,mode)
    pending=[r for r in ready if jobs.get(r)!="待项目鱼复核"]
    result=dict(coordinator="统筹鱼",task=task,revision=revision,payer=payer,mode=mode,
                ready=pending,waiting=waiting,review=[r for r in ready if r not in pending],
                signed=sorted(done),next="项目鱼确认" if pending else "项目鱼复核集成" if ready else "质量部验收和回审")
    if not pending:
        return result
    # model.dispatch is exclusive. Confirm one slot at a time.
    field=pending[0]
    args=company,task,revision,field,contracts[field],payer
    preview=operations.automate(*args,order_id=intent)
    if request.get("complex"):
        result["complex"]=True
    if preview.get("blocked"):
        result.update(next=preview["action"],blocked=preview["blocked"])
    token=digest(json.dumps([intent,result,preview,identity,config,epoch,version,grant["epoch"],signatures],sort_keys=True))
    if not approve:
        return dict(result,selected=field,preview=preview,approve=token)
    if token!=approve:
        raise ValueError("统筹计划已变，请重新预览")
    if preview.get("blocked"):
        return operations.automate(*args,approve=preview["approve"],order_id=intent)
    with company.db(True) as db:
        for role in roles:
            if squads.check(db,task,revision,role)["epoch"]!=grant["epoch"]:
                raise ValueError("授权已变")
        latest={s["field"]:s for s in squads.groups(db,task,revision)}
        if ({r:s["accepted_build"] for r,s in latest.items() if s["accepted_build"]}!=signatures
                or not existing and latest):
            raise ValueError("流程已变，请重新预览")
        if (resources.identity(db)!=identity or operations.policy(db)[:2]!=(version,1)
                or gates(db,task,mode)!=epoch or fishcore.sheet(db,mode)["version"]!=config):
            raise ValueError("授权或配置改变")
        resources.dispatch_guard(db,task)
        operations.ticket(db,identity)
        db.execute("INSERT OR IGNORE INTO dispatch_orders VALUES(?,?,?,?,?)",
                   (task,revision,intent,payer,json.dumps(roles)))
        if db.execute("SELECT intent FROM dispatch_orders WHERE task=? AND revision=?",(task,revision)).fetchone()[0]!=intent:
            raise ValueError("已有其他契约")
        if request.get("complex"):
            db.execute("INSERT OR IGNORE INTO dispatch_complex VALUES(?,?)",(task,revision))
        if db.execute("INSERT OR IGNORE INTO dispatch_confirmations(token,task,revision,field) VALUES(?,?,?,?)",
                      (token,task,revision,field)).rowcount:
            tier={"economy":"低档","balanced":"中档","performance":"高档"}[mode]
            company.record(db,task,"统筹鱼排单 "+token[:16],
                           f"{payer}部委托 · {fishcore.PEOPLE[field]} · {tier} · 项目鱼已确认")
    executed=operations.automate(*args,approve=preview["approve"],single=single,pair=pair,order_id=intent)
    with company.db() as db:
        return dict(executed,coordinator="统筹鱼",queue=progress(db,task,revision))
