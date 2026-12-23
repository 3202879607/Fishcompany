"""One bounded, pre-approved professional handoff per task revision."""
from core.goal.encoding import encode
import json
from core.goal.storage import has_table
from pathlib import Path
import subprocess
import sys
import time
import uuid

import governance
from core import candidate_tree, coordination, dispatch_plan, goal_drive, goal_queue
from core import goals, goal_team, operations, resources
from economy import digest
from mode_request import _unique_object
from core.goal.worker import decide
from core.goal.worker import advice

NEXT={
    "wait":"等待原计划唤醒，不要重复确认。",
    "observe":"查看原票与流程进度，等待四份回执。",
    "check":"先核对原票、原号及停止原因，禁止重发。",
    "inspect":"项目鱼审查架构、实现、独测与自查原件，隔离验证后另行验收。",
}

SCHEMA="""CREATE TABLE IF NOT EXISTS goal_workers196(
    task TEXT NOT NULL, revision INTEGER NOT NULL, name TEXT NOT NULL,
    principal TEXT NOT NULL, seal TEXT NOT NULL UNIQUE, plan TEXT NOT NULL,
    due INTEGER NOT NULL, deadline INTEGER NOT NULL, state TEXT NOT NULL,
    reason TEXT NOT NULL, PRIMARY KEY(task,revision))"""


def current(db,task,name):
    principal,bound,rev=resources.identity(db)
    if task!=bound:
        raise ValueError("仅允许当前绑定交办")
    if has_table(db, "goal_workers196"):
        row=db.execute("SELECT * FROM goal_workers196 WHERE task=? AND revision=?",(task,rev)).fetchone()
        if row and (row["name"]!=name or row["principal"]!=principal):
            raise ValueError("本版已有其他目标或会话领取")
        return row


class Stop(ValueError):
    """Only fixed local messages may be included in a notification."""


def context(db,task,name):
    header=goal_queue.scope(db,task)
    if not has_table(db, "goal_events181"):
        raise ValueError("请先建档通用目标")
    view=goals.project(db,task,name)
    who=db.execute("SELECT author FROM goal_events181 WHERE task=? AND name=? AND seq=1",
                   (task,name)).fetchone()[0]
    if (view["state"]!="active" or view["kind"]!="general" or view["epoch"]!=header["epoch"]
            or view["history"][0]["revision"]!=header["revision"] or who!=header["principal"]
            or goal_drive.enrolled(db,task,name) or goal_team.exists(db,task,name)):
        raise ValueError("须本版原会话的活动通用目标，不接管阶段主单或团队分工")
    governance.allowed(db,task,view["role"])
    return header,view


def guard(db,plan):
    h=plan["scope"]
    task=h["task"]
    if plan["name"]=="delivery" and has_table(db,"goal_relays"):
        relay=db.execute("SELECT * FROM goal_relays WHERE child=?", (task,)).fetchone()
        if relay and h["revision"]==3:
            if digest(relay["plan"])!=relay["seal"]:
                raise Stop("接续记录已变")
            if json.loads(relay["plan"])["worker"]==digest(encode(plan)):
                goal_drive.check_relay(db,relay)
    principal,bound,rev=resources.identity(db)
    view=goals.project(db,task,plan["name"])
    if ((principal,bound,rev)!=(h["principal"],task,h["revision"])
            or view["version"]!=plan["version"] or view["state"]!="active"
            or view["next"].startswith("只读历史：") or operations.today()!=h["day"]
            or operations.policy(db)[:2]!=(h["policy"],1)
            or coordination.policy(db)!=dict(enabled=True,epoch=h["coordination"])
            or goal_drive.enrolled(db,task,plan["name"]) or goal_team.exists(db,task,plan["name"])):
        raise Stop("目标、日期或授权已变")
    row=db.execute("SELECT state,due,deadline FROM goal_workers196 WHERE seal=?",
                   (digest(encode(plan)),)).fetchone()
    if not row or row[0]!="running" or not row[1]<=time.time()<row[2]:
        raise Stop("执行窗口无效")


def summary(db,row):
    result={k:row[k] for k in ("task","revision","name","state","reason","due","deadline","seal")}
    plan=json.loads(row["plan"])
    if digest(encode(plan))!=row["seal"]:
        raise ValueError("计划摘要不符")
    result["role"]=plan["role"]
    runs=db.execute("""SELECT r.id,r.state,a.squad,m.step FROM auto_steps s JOIN runs r ON r.id=s.run
        LEFT JOIN seats a ON a.run=r.id LEFT JOIN model_routes m ON m.run=r.id
        WHERE s.job=? ORDER BY r.id""",(plan["job"],)).fetchall()
    result["runs"]=[dict(r) for r in runs]
    ticket=db.execute("""SELECT ticket,state FROM resource_requests WHERE task=? AND revision=?
        AND principal=? AND name=? AND request GLOB ? ORDER BY ticket DESC LIMIT 1""",
        (row["task"],row["revision"],row["principal"],resources.MODEL,
         "goal196-"+row["seal"][:24]+"-*")).fetchone()
    result["ticket"]=dict(ticket) if ticket else None
    result["next"]=NEXT[advice(row["state"],[r["state"] for r in runs])]
    return result


def finish(company,row,state,reason):
    with company.db(True) as db:
        changed=db.execute("""UPDATE goal_workers196 SET state=?,reason=? WHERE seal=?
            AND state IN ('queued','running')""",(state,reason,row["seal"])).rowcount
        if changed:
            company.record(db,row["task"],"Goal 执行器",reason)
    if changed and state=="blocked":
        operations.alert(company,row["task"],row["revision"],"Goal 执行暂停："+reason)


def run(company,row):
    plan=json.loads(row["plan"])
    header=plan["scope"]
    task=header["task"]
    name=plan["name"]
    while True:
        with company.db() as db:
            live=current(db,task,name)
            if not live or live["seal"]!=row["seal"]:
                raise ValueError("计划已变")
            action=decide(int(time.time()),live["due"],live["deadline"],live["state"])
            if live["state"] in ("review","blocked"):
                return
            h,view=context(db,task,name)
            if h!=header or view["version"]!=plan["version"]:
                raise Stop("目标版本、策略或日期变化")
        if action!="wait":
            break
        time.sleep(min(5,max(.01,live["due"]-time.time())))
    if action!="claim":
        raise Stop("已过执行期限")
    with company.db(True) as db:
        db.execute("UPDATE goal_workers196 SET state='running',reason='等待模型票或执行中' WHERE seal=?",
                   (row["seal"],))
        guard(db,plan)
        old=db.execute("SELECT state FROM automatic_jobs WHERE fingerprint=?",(plan["job"],)).fetchone()
        if goal_team.unresolved(db,task) or old and old[0]=="停止待核":
            raise Stop("已有在途或异常回执，核对原号")
        ticket=db.execute("""SELECT request FROM resource_requests WHERE task=? AND revision=?
              AND principal=? AND name=? AND state IN ('waiting','held') AND deadline>?
              AND request GLOB ?""",(task,header["revision"],header["principal"],resources.MODEL,
              int(time.time()),"goal196-"+row["seal"][:24]+"-*")).fetchone()
    if not old or old[0]!="待项目鱼复核":
        due=time.monotonic()+min(600,max(0,row["deadline"]-time.time()))
        check=lambda db:guard(db,plan)
        request=ticket[0] if ticket else "goal196-"+row["seal"][:24]+"-"+uuid.uuid4().hex
        with goal_queue.lease(company,header,due,guard=check,request=request) as held:
            if not held:
                raise Stop("模型票等待超时")
            with company.db() as db:
                check(db)
            token=operations.GOAL_GUARD.set(check)
            try:
                dispatch_plan.plan_work(company,task,header["revision"],plan["contract"],plan["token"])
            finally:
                operations.GOAL_GUARD.reset(token)
    with company.db() as db:
        result=summary(db,row)
        job=db.execute("SELECT state FROM automatic_jobs WHERE fingerprint=?",(plan["job"],)).fetchone()
        if (not job or job[0]!="待项目鱼复核" or len(result["runs"])!=4 or
                any(r["state"]!="已答复" for r in result["runs"])):
            raise Stop("原流程尚未完成，核对四份回执")
    finish(company,row,"review","四份回执已齐，待项目鱼审查候选")


def worker(company,task,name,contract=None,approve=None,resume=None,status=False,delay=None,background=False):
    goals.key(task)
    goals.key(name)
    if (sum([contract is not None,resume is not None,bool(status)])!=1
            or contract is None and (approve is not None or delay is not None)
            or background and not (approve or resume)):
        raise ValueError("请分别使用预览确认、原号续办或查状态")
    if resume is not None and (not isinstance(resume,str) or len(resume)!=64):
        raise ValueError("仅接受原执行摘要")
    with company.db() as db:
        row=current(db,task,name)
        if status or resume is not None:
            if not row or not status and row["seal"]!=resume:
                raise ValueError("无匹配的原执行计划")
            info=summary(db,row)
            if status or row["state"] in ("review","blocked"):
                return info
            if json.loads(row["plan"]).get("scheduled") and not operations.SCHEDULE_GUARD.get():
                raise ValueError("限期计划只能由原调度续办")
        elif row:
            raise ValueError("本版已确认，请查 --status 或按原号续办")
        else:
            header,view=context(db,task,name)
    if contract is not None:
        delay=0 if delay is None else delay
        if type(delay)!=int or not 0<=delay<=3600:
            raise ValueError("延迟范围 0 至 3600 秒")
        request=contract if type(contract) is dict else json.loads(
            Path(contract).read_text(),object_pairs_hook=_unique_object)
        rev=header["revision"]
        p=dispatch_plan.plan_work(company,task,rev,request)
        if p.get("blocked") or p.get("selected")!=view["role"] or p.get("review") or p.get("signed"):
            raise ValueError("需核对岗位、预算、签署或已有流程")
        plan=dict(scope=header,name=name,role=view["role"],version=view["version"],contract=request,
                  token=p["approve"],job=p["preview"]["approve"],delay=delay)
        if operations.SCHEDULE_GUARD.get():
            plan["scheduled"]=True
        raw=encode(plan)
        seal=digest(raw)
        if approve is None:
            return dict(approve=seal,objective=view["objective"],step=view["current"],handoff=p,
                        delay=delay,window=900,day=header["day"],calls=4,next="仅执行所选一岗，候选须审查")
        if seal!=approve:
            raise ValueError("确认摘要变化，须重新预览")
        candidate_tree.start(company,task,rev)
        with company.db(True) as db:
            h,v=context(db,task,name)
            if h!=header or v["version"]!=plan["version"] or current(db,task,name):
                raise ValueError("确认期间计划变化或已领取")
            db.execute(SCHEMA)
            operations.check_schedule(db)
            due=int(time.time())+delay
            db.execute("INSERT INTO goal_workers196 VALUES(?,?,?,?,?,?,?,?,?,?)",
                       (task,rev,name,header["principal"],seal,raw,due,due+900,"queued","待唤醒"))
            company.record(db,task,"Goal 预授权",f"{name} · {plan['role']} · {seal[:16]}")
            row=current(db,task,name)
            info=summary(db,row)
    if background:
        from company import HOME
        if company.path.resolve()!=(HOME/"company.sqlite").resolve():
            raise ValueError("仅主仓可启动后台执行器")
        try:
            child=subprocess.Popen([sys.executable,"-B",str(governance.ROOT/"fish.py"),"goal","worker",
                                    task,name,"--resume",row["seal"]],cwd=governance.ROOT,
                                   stdin=subprocess.DEVNULL,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,
                                   start_new_session=True)
        except OSError:
            operations.alert(company,task,row["revision"],"Goal 未启动，请核原执行计划")
            raise
        return dict(info,pid=child.pid)
    with goal_queue.exclusive(company,"worker196-"+task):
        try:
            run(company,row)
        except Exception as error:
            cause=str(error) if isinstance(error,Stop) else "请查授权、目标状态、额度与原号"
            finish(company,row,"blocked",f"{name} · {cause}，禁止重发")
        with company.db() as db:
            return summary(db,current(db,task,name))
