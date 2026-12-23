"""Run one reviewed set of learning actions. Receipts live in the original ledgers."""
from contextlib import contextmanager
import fcntl
import json
from core.goal.storage import has_table
from core.goal.encoding import encode
import os
import re
import time
import uuid

from core import coordination, goal_memory, goals, learning, operations, resources
from economy import digest

SCHEMA="""CREATE TABLE IF NOT EXISTS goal_plans185(
    seal TEXT PRIMARY KEY, plan TEXT NOT NULL, created TEXT DEFAULT CURRENT_TIMESTAMP)"""


def scope(db,task):
    principal,bound,revision=resources.identity(db)
    version,enabled,_=operations.policy(db)
    coord=coordination.policy(db)
    if (bound!=task or not enabled or not coord["enabled"] or
            operations.PAYER.get() or operations.AUTO.get()):
        raise ValueError("本机队列须绑定原交办、启用统筹与自动派工，禁止嵌套")
    epoch=db.execute("SELECT epoch FROM mandates WHERE task=?",(task,)).fetchone()[0]
    return dict(task=task,revision=revision,principal=principal,epoch=epoch,
                day=operations.today(),policy=version,coordination=coord["epoch"])


def parse(raw):
    def unique(pairs):
        if len(dict(pairs))!=len(pairs):
            raise ValueError("计划字段重复")
        return dict(pairs)
    if type(raw)!=str or len(raw)>1024:
        raise ValueError("须使用短 JSON 对象")
    job=json.loads(raw,object_pairs_hook=unique)
    if type(job)!=dict or set(job) not in ({"name"},{"name","proofs"},{"name","source","lines"}):
        raise ValueError("只接受目标名、证据列表或公开摘要与行段")
    goals.key(job["name"])
    if "proofs" in job and (type(job["proofs"])!=list or not 1<=len(job["proofs"])<=4
            or not all(type(p) is str and re.fullmatch(r"(?:check:)?[a-f0-9]{64}|run:[1-9][0-9]{0,17}",p)
                       for p in job["proofs"])):
        raise ValueError("仅限已核准的本单证据引用")
    if "source" in job and (type(job["source"])!=str or not re.fullmatch("[a-f0-9]{64}",job["source"])
            or type(job["lines"])!=str or not re.fullmatch("[1-9][0-9]{0,6}:[1-9][0-9]{0,6}",job["lines"])):
        raise ValueError("请明确公开片段行段")
    return job


def preview(company,task,jobs,wait):
    if not jobs or not 1<=len(jobs)<=8:
        raise ValueError("单批限 1 至 8 个学习目标")
    selected=[parse(raw) for raw in jobs]
    if len({j["name"] for j in selected})!=len(selected):
        raise ValueError("目标重复")
    with company.db() as db:
        header=scope(db,task)
    entries=[]
    previews=[]
    for job in selected:
        with company.db() as db:
            view,_,_=learning.snapshot(db,task,job["name"])
            memory=goal_memory.recall(view)
        choice=memory["strategy"]
        if choice in ("halt","hold") or (choice in ("wait","supply") and "proofs" not in job):
            step=dict(action="hold",next=memory["next"])
        else:
            step=learning.cycle(company,task,**job)
        # A previously returned model answer is never copied into the plan.
        step.pop("answer",None)
        auth=step.get("approve")
        action=step["action"]
        entry=dict(job=job,seq=view["version"],action=action,key=auth,strategy=choice)
        entries.append(entry)
        previews.append(dict(name=job["name"],version=view["version"],strategy=choice,
                             objective=view["objective"],preview=step))
    plan=dict(scope=header,entries=entries,wait=wait)
    return plan,dict(task=task,day=header["day"],items=previews,wait=wait,
                     model_calls=sum(p["preview"].get("model_calls",0) for p in previews),
                     approve=digest(encode(plan)))


@contextmanager
def exclusive(company,task):
    path=company.path.parent/("goal185-"+digest(task)+".lock")
    with os.fdopen(os.open(path,os.O_CREAT|os.O_WRONLY|os.O_NOFOLLOW,0o600),"w") as f:
        try:
            fcntl.flock(f,fcntl.LOCK_EX|fcntl.LOCK_NB)
        except BlockingIOError:
            raise ValueError("本单已有学习队列，等原队列返回") from None
        yield


@contextmanager
def lease(company,expected,deadline=None,*,guard=None,request=None):
    # Recheck only the same request; do not hold a transaction during a wait.
    request=request or "goal185-"+uuid.uuid4().hex
    def fetch():
        if guard:
            with company.db() as db:
                guard(db)
        return resources.request(company,resources.MODEL,request,priority=0,ttl=270)
    ticket=fetch()
    try:
        while ticket["state"]=="waiting" and deadline is not None:
            left=deadline-time.monotonic()
            if left<=0:
                break
            time.sleep(min(5,left))
            ticket=fetch()
        with company.db() as db:
            if scope(db,expected["task"])!=expected:
                raise ValueError("取票期间授权已变")
        yield ticket["state"]=="held"
    finally:
        with company.db(True) as db:
            now=int(time.time())
            resources.advance(db,resources.MODEL,now,cause="change")
            row=db.execute("SELECT * FROM resource_requests WHERE ticket=?",(ticket["ticket"],)).fetchone()
            if row["state"] in ("waiting","held"):
                resources.end(db,row["ticket"],now,"released" if row["state"]=="held" else "cancelled")
                resources.advance(db,resources.MODEL,now,cause="release")


def receipt(db,task,entry):
    name=entry["job"]["name"]
    if entry["action"]=="record":
        n=len(entry["job"]["proofs"])
        row=db.execute("""SELECT seq FROM goal_events181 WHERE task=? AND name=? AND request=?""",
                       (task,name,digest(f"{entry['key']}:{n}"))).fetchone()
        if row and row[0]==entry["seq"]+n:
            return dict(state="已收证",version=row[0])
    elif has_table(db, "goal_calls182"):
        row=db.execute("""SELECT r.id,r.state,r.fingerprint FROM goal_calls182 c JOIN runs r ON r.id=c.run
                          WHERE c.task=? AND c.name=? AND c.seq=?""",(task,name,entry["seq"])).fetchone()
        if row:
            if row["fingerprint"]!=entry["key"] or row["state"]!="已答复":
                raise ValueError("原派发不符或未核清，仅查原回执")
            return dict(state="已答复",run=row["id"])


def process(company,plan,deadline=None):
    header=plan["scope"]
    task=header["task"]
    results=[]
    deferred=[]
    for entry in plan["entries"]:
        job=entry["job"]
        item=dict(name=job["name"],action=entry["action"])
        results.append(item)
        if not entry["key"]:
            item.update(state="未授权执行")
            continue
        try:
            with company.db() as db:
                if scope(db,task)!=header:
                    raise ValueError("计划授权或日期变化")
                done=receipt(db,task,entry)
                if done:
                    item.update(done,reused=True)
                    continue
                view,_,_=learning.snapshot(db,task,job["name"])
                if view["version"]!=entry["seq"]:
                    raise ValueError("目标已变，重新预览")
            if entry["action"]=="record":
                learning.cycle(company,task,approve=entry["key"],**job)
            else:
                with lease(company,header,deadline) as held:
                    if not held:
                        item.update(state="资源忙，待续办")
                        deferred.append((entry,item))
                        continue
                    learning.cycle(company,task,approve=entry["key"],**job)
            with company.db() as db:
                done=receipt(db,task,entry)
            if not done:
                raise ValueError("缺原回执，停止")
            item.update(done,reused=False)
        except ValueError as exc:
            item.update(state="停止待核",reason=str(exc))
            return results
    if deferred and plan["wait"] and deadline is None:
        pending=dict(plan,entries=[entry for entry,_ in deferred])
        retried=process(company,pending,time.monotonic()+plan["wait"])
        for (_,item),result in zip(deferred,retried):
            item.update(result)
    return results


def run(company,task,jobs=None,approve=None,resume=None,wait=None,*,collect_only=False):
    if resume is not None:
        if jobs is not None or approve is not None or wait is not None or not re.fullmatch("[a-f0-9]{64}",resume):
            raise ValueError("续办只接受原计划摘要")
        key=resume
    else:
        wait=0 if wait is None else wait
        if type(wait) is not int or not 0<=wait<=600:
            raise ValueError("自动等候须在 0 至 600 秒内")
        plan,report=preview(company,task,jobs,wait)
        if collect_only and (report["model_calls"] or
                any(i["preview"].get("model_calls") != 0 for i in report["items"]) or
                any(e["action"]!="record" or not e["key"] for e in plan["entries"])):
            raise ValueError("仅可确认全部就绪的本机收证步骤")
        if approve is None:
            return report
        if approve!=report["approve"]:
            raise ValueError("确认指纹不符，请核对计划")
        key=approve
    with exclusive(company,task):
        with company.db(True) as db:
            header=scope(db,task)
            db.execute(SCHEMA)
            if resume is not None:
                row=db.execute("SELECT plan FROM goal_plans185 WHERE seal=?",(key,)).fetchone()
                if not row or digest(row[0])!=key:
                    raise ValueError("未找到完整的已确认计划")
                plan=json.loads(row[0])
            if plan["scope"]!=header:
                raise ValueError("原计划已过期、换版或绑定不符")
            db.execute("INSERT OR IGNORE INTO goal_plans185(seal,plan) VALUES(?,?)",(key,encode(plan)))
        return dict(plan=key,results=process(company,plan))
