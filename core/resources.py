"""Local exclusive leases. Transactions guard the ledger, never arbitrary shell commands."""
from contextlib import contextmanager
from datetime import date
import re
from time import sleep,time

import governance

MODEL="model.dispatch"
SCHEMA="""
CREATE TABLE IF NOT EXISTS resources(
 name TEXT PRIMARY KEY, kind TEXT NOT NULL, registered_by TEXT NOT NULL,
 fence INTEGER NOT NULL DEFAULT 0, water INTEGER NOT NULL DEFAULT 0);
CREATE TABLE IF NOT EXISTS resource_requests(
 ticket INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT NOT NULL REFERENCES resources,
 task TEXT NOT NULL REFERENCES tasks, revision INTEGER NOT NULL, principal TEXT NOT NULL,
 request TEXT NOT NULL, priority INTEGER NOT NULL, ttl INTEGER NOT NULL,
 queued INTEGER NOT NULL, deadline INTEGER NOT NULL, state TEXT NOT NULL,
 fence INTEGER, granted INTEGER, UNIQUE(principal,task,request), UNIQUE(name,fence));
CREATE UNIQUE INDEX IF NOT EXISTS resource_exclusive ON resource_requests(name) WHERE state='held';
CREATE UNIQUE INDEX IF NOT EXISTS resource_one_waiter ON resource_requests(name,task)
 WHERE state IN ('held','waiting');
CREATE TABLE IF NOT EXISTS resource_events(
  seq INTEGER PRIMARY KEY, ticket INTEGER REFERENCES resource_requests, at INTEGER NOT NULL,
  action TEXT NOT NULL, detail TEXT);
CREATE TABLE IF NOT EXISTS model_wakes(
 seq INTEGER PRIMARY KEY, at INTEGER NOT NULL, cause TEXT NOT NULL,
 boundary INTEGER NOT NULL, holder INTEGER, waiting INTEGER NOT NULL,
 dispatched INTEGER NOT NULL, pending INTEGER NOT NULL, granted INTEGER);
"""


def identity(db):
    principal=governance.session_id()
    row=db.execute("""SELECT t.id,t.revision FROM bindings b JOIN tasks t ON b.task=t.id
                      WHERE b.session=? AND t.state='进行中'""",(principal,)).fetchone()
    if not row:
        raise ValueError("需要绑定进行中的事项")
    governance.allowed(db,row[0])
    return principal,row[0],row[1]


def register(company,name,kind):
    if (type(name)!=str or not re.fullmatch("[a-z][a-z0-9_.-]{1,79}",name)
            or kind not in ("workspace","dataset","device","model","service")
            or name.startswith("managed.") or (name==MODEL and kind!="model")):
        raise ValueError("资源名称或类型错误")
    with company.db(True) as db:
        _,task,_=identity(db)
        db.execute("INSERT INTO resources(name,kind,registered_by) VALUES(?,?,?) ON CONFLICT DO NOTHING",
                   (name,kind,task))
        row=db.execute("SELECT * FROM resources WHERE name=?",(name,)).fetchone()
        if row["kind"]!=kind:
            raise ValueError("资源类型冲突")
        return dict(row)


def event(db,ticket,now,action,detail=None):
    db.execute("INSERT INTO resource_events(ticket,at,action,detail) VALUES(?,?,?,?)",
               (ticket,now,action,detail))


def end(db,ticket,now,action):
    db.execute("UPDATE resource_requests SET state=? WHERE ticket=?",(action,ticket))
    event(db,ticket,now,action)


def advance(db,name,now,*,cause="check"):
    from core import assets
    row=db.execute("SELECT water FROM resources WHERE name=?",(name,)).fetchone()
    if not row or now<row[0]:
        raise ValueError("资源未登记或时钟回退")
    db.execute("UPDATE resources SET water=? WHERE name=?",(now,name))
    active=db.execute("""SELECT q.*,t.revision AS current,t.state AS phase,b.task AS bound,
                       m.paused,m.expires FROM resource_requests q JOIN tasks t ON t.id=q.task
                       LEFT JOIN bindings b ON b.session=q.principal
                       LEFT JOIN mandates m ON m.task=q.task
                       WHERE q.name=? AND q.state IN ('waiting','held')""",(name,)).fetchall()
    waiting=[]
    held=None
    for r in active:
        if r["deadline"]<=now:
            end(db,r["ticket"],now,"expired")
        elif (r["current"]!=r["revision"] or r["phase"]!="进行中" or r["bound"]!=r["task"]
              or r["paused"]!=0 or r["expires"]<date.today().isoformat()
              or name.startswith("managed.") and not assets.allowed(db,name,r["principal"],r["task"])):
            end(db,r["ticket"],now,"revoked")
        elif r["state"]=="held":
            held=r
        else:
            waiting.append((r["ticket"],r["priority"],r["queued"]))
    # Persist only committed checks with demand, in the same transaction as
    # the corresponding grant. A wake is never itself a grant.
    if name==MODEL and waiting:
        dispatched,pending=db.execute("""SELECT count(*) FILTER(WHERE state='已派发'),
            count(*) FILTER(WHERE state='待核对') FROM runs WHERE state IN ('已派发','待核对')""").fetchone()
        boundary=db.execute("SELECT max(seq) FROM resource_events").fetchone()[0]
        owner=held["ticket"] if held else None
        if dispatched or pending or held:
            db.execute("""INSERT INTO model_wakes(at,cause,boundary,holder,waiting,dispatched,pending)
                VALUES(?,?,?,?,?,?,?)""",(now,cause,boundary,owner,len(waiting),dispatched,pending))
            return held
    if held is None and waiting:
        from lease_order import winner
        eligible=waiting
        detail=None
        ticket=winner(eligible,now)
        fence=db.execute("UPDATE resources SET fence=fence+1 WHERE name=? RETURNING fence",(name,)).fetchone()[0]
        db.execute("""UPDATE resource_requests SET state='held',granted=?,deadline=?+ttl,fence=?
                      WHERE ticket=?""",(now,now,fence,ticket))
        event(db,ticket,now,"granted",detail)
        if name==MODEL:
            db.execute("""INSERT INTO model_wakes(at,cause,boundary,waiting,dispatched,pending,granted)
                VALUES(?,?,?,?,0,0,?)""",(now,cause,boundary,len(waiting),ticket))
        held=db.execute("SELECT * FROM resource_requests WHERE ticket=?",(ticket,)).fetchone()
    return held


def public(row):
    return {key:row[key] for key in ("ticket","name","task","revision","priority","queued","deadline","state","fence")}


def request(company,name,request,priority=1,ttl=90):
    from core import assets
    if (type(name)!=str or type(request)!=str or not re.fullmatch("[a-zA-Z0-9_.-]{1,80}",request)
            or type(priority)!=int or priority not in range(3) or type(ttl)!=int or not 5<=ttl<=300):
        raise ValueError("申请参数错误")
    with company.db(True) as db:
        principal,task,rev=identity(db)
        if name.startswith("managed.") and not assets.allowed(db,name,principal,task):
            raise ValueError("资源不可分配或未获授权")
        now=int(time())
        advance(db,name,now,cause="request")
        old=db.execute("SELECT * FROM resource_requests WHERE principal=? AND task=? AND request=?",
                       (principal,task,request)).fetchone()
        if old:
            if (old["name"],old["revision"],old["ttl"],old["priority"])!=(name,rev,ttl,priority):
                raise ValueError("同一请求内容变更")
            return public(old)
        if db.execute("""SELECT 1 FROM resource_requests WHERE name=? AND task=?
                         AND state IN ('held','waiting')""",(name,task)).fetchone():
            raise ValueError("此事项已有申请，请复用原请求号")
        ticket=db.execute("""INSERT INTO resource_requests
            (name,task,revision,principal,request,priority,ttl,queued,deadline,state)
            VALUES(?,?,?,?,?,?,?,?,?,'waiting')""",(name,task,rev,principal,request,priority,ttl,now,now+900)).lastrowid
        event(db,ticket,now,"queued")
        advance(db,name,now,cause="enqueue")
        return public(db.execute("SELECT * FROM resource_requests WHERE ticket=?",(ticket,)).fetchone())


def change(company,action,ticket,fence=None,sha=None):
    if type(ticket)!=int or (fence is not None and type(fence)!=int):
        raise ValueError("租约号错误")
    with company.db(True) as db:
        who=identity(db)
        row=db.execute("SELECT * FROM resource_requests WHERE ticket=?",(ticket,)).fetchone()
        if not row or who!=(row["principal"],row["task"],row["revision"]):
            raise ValueError("非本会话及本版申请")
        now=int(time())
        name=row["name"]
        held=advance(db,name,now,cause="change")
        current=db.execute("SELECT * FROM resource_requests WHERE ticket=?",(ticket,)).fetchone()
        if action=="cancel" and current["state"]=="waiting":
            end(db,ticket,now,"cancelled")
        elif not held or held["ticket"]!=ticket or held["fence"]!=fence:
            raise ValueError("未持有有效租约或代次不符")
        elif action=="renew":
            until=min(now+held["ttl"],held["granted"]+300)
            if until<=held["deadline"]:
                raise ValueError("续租未延长或连续占用到限")
            db.execute("UPDATE resource_requests SET deadline=? WHERE ticket=?",(until,ticket))
            event(db,ticket,now,"renewed")
        elif action=="release":
            end(db,ticket,now,"released")
            advance(db,name,now,cause="release")
        elif action=="record" and type(sha)==str and re.fullmatch("[0-9a-f]{64}",sha):
            prior=db.execute("SELECT detail FROM resource_events WHERE ticket=? AND action='recorded'",
                             (ticket,)).fetchone()
            if prior and prior[0]!=sha:
                raise ValueError("成果摘要冲突")
            if not prior:
                event(db,ticket,now,"recorded",sha)
        else:
            raise ValueError("操作或摘要错误")
        return public(db.execute("SELECT * FROM resource_requests WHERE ticket=?",(ticket,)).fetchone())


def dispatch_guard(db,task):
    """An optional reserved slot cannot override existing run or approval checks."""
    if not db.execute("SELECT 1 FROM resources WHERE name=?",(MODEL,)).fetchone():
        return
    now=int(time())
    held=advance(db,MODEL,now,cause="dispatch")
    if held and (task!=held["task"] or governance.session_id()!=held["principal"]):
        # Caller has performed read-only checks so far. Persist a newly promoted
        # waiter before declining this dispatch; retries must not reset its TTL.
        db.commit()
        raise ValueError("模型派发时段已被其他组预约，请申请 model.dispatch 排队")


def sweep(company):
    with company.db(True) as db:
        now=int(time())
        for name, in db.execute("SELECT name FROM resources").fetchall():
            advance(db,name,now,cause="sweep")
        return dict(resources=[dict(r) for r in db.execute("SELECT * FROM resources ORDER BY name")],
                    active=[public(r) for r in db.execute("""SELECT * FROM resource_requests
                        WHERE state IN ('waiting','held') ORDER BY ticket""")])
