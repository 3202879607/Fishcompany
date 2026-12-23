"""Local queue and optional, advisory-only model. No model controls authorization."""
from datetime import date
import json
import time
import governance

SCHEMA = """
CREATE TABLE IF NOT EXISTS run_context(
 run INTEGER PRIMARY KEY REFERENCES runs, epoch INTEGER NOT NULL, enabled INTEGER NOT NULL,
 started_ns INTEGER NOT NULL, duration_ns INTEGER CHECK(duration_ns>=0));
CREATE TABLE IF NOT EXISTS coordination_policy(
 epoch INTEGER PRIMARY KEY,enabled INTEGER NOT NULL CHECK(enabled IN (0,1)),
 changed TEXT DEFAULT(datetime('now','localtime')));
CREATE TABLE IF NOT EXISTS coordination_samples(
 run INTEGER PRIMARY KEY REFERENCES runs, baseline TEXT NOT NULL, epoch INTEGER NOT NULL);
"""


def start(db,run,*,paired=False):
    current=policy(db)
    db.execute("INSERT INTO run_context VALUES(?,?,?,?,NULL)",
                (run,current["epoch"],current["enabled"] or paired,time.time_ns()))
    return time.monotonic_ns()


def finish(db,run,start_ns):
    db.execute("UPDATE run_context SET duration_ns=? WHERE run=? AND duration_ns IS NULL",
               (time.monotonic_ns()-start_ns,run))


def policy(db):
    row=db.execute("SELECT epoch,enabled FROM coordination_policy ORDER BY epoch DESC LIMIT 1").fetchone()
    return dict(epoch=row[0] if row else 0,enabled=bool(row and row[1]))


def switch(company, setting):
    if setting not in ("on","off"):
        raise ValueError("选择 on 或 off")
    with company.db(True) as db:
        enabled=setting=="on"
        if policy(db)["enabled"]!=enabled:
            db.execute("INSERT INTO coordination_policy(enabled) VALUES(?)",(enabled,))
        return policy(db)


def assess(db, task, risk="technical",*,completing=0):
    from triage import route
    row=db.execute("SELECT revision,state FROM tasks WHERE id=?",(task,)).fetchone()
    if not row:
        raise ValueError("无此事项")
    rev,state=row
    mandate=db.execute("SELECT * FROM mandates WHERE task=?",(task,)).fetchone()
    blocked=not mandate or bool(mandate["paused"]) or mandate["expires"]<date.today().isoformat()
    if not blocked:
        used=db.execute("SELECT count(*) FROM runs WHERE task=? AND id>? AND id!=?",(task,mandate["first_run"],completing)).fetchone()[0]
        blocked=mandate["max_calls"]!=-1 and used>=mandate["max_calls"]
    busy=bool(db.execute("SELECT 1 FROM runs WHERE task=? AND id!=? AND state IN ('已派发','待核对')",(task,completing)).fetchone())
    counts=db.execute("""SELECT count(*),count(CASE WHEN r.state='已答复' THEN 1 END),count(s.verdict)
        FROM squads s LEFT JOIN self_checks c ON c.squad=s.id
        LEFT JOIN runs r ON r.id=c.run WHERE s.task=? AND s.revision=?
        AND s.round=(SELECT max(x.round) FROM squads x WHERE x.task=s.task
                     AND x.revision=s.revision AND x.field=s.field)""",(task,rev)).fetchone()
    return dict(route=route(state,risk,blocked,busy),risk=risk,flows=counts[0],
                checked=counts[1],signed=counts[2])


def preview(db, task, risk):
    baseline=assess(db,task,risk)
    if baseline["route"]!="常规":
        raise ValueError("本地分流："+baseline["route"])
    epoch=policy(db)
    if not epoch["enabled"]:
        raise ValueError("统筹建议已关闭")
    governance.allowed(db,task,"coordinator")
    body=json.dumps(baseline,ensure_ascii=False,sort_keys=True)
    return body,epoch["epoch"]


def advise(company,task,risk,approve=None,transport=None,*,maximum=False):
    return company.ask(task,"coordinator","常规进度汇总",approve=approve,
                       coordination_risk=risk,transport=transport,maximum=maximum)
