"""Owner observations and local escalation. No provider calls or account changes."""
from datetime import date, datetime, timezone, timedelta
import json
import time

from capacity import available
from core import usage_ledger as ledger
from core import reminders
from economy import digest
import power

PERIODS = {"short":"短周期","day":"每日","week":"每周","balance":"余额"}
UNITS = {"calls":"次","tokens":" Token","percent":"%","fen":"分"}
ACCOUNTS = {"office":"GPT · office","official":"DeepSeek · official"}
ASSETS = {"gpt1":"GPT 账号 1","gpt2":"GPT 账号 2"}


def save(company, alias, period, unit, remaining, reserve, held, observed, expires, confirmed,
         enforce=False, *, source="人工核对"):
    values = remaining, reserve, held, observed, expires
    if (confirmed is not True or type(enforce) is not bool or alias not in ACCOUNTS|ASSETS or period not in PERIODS or unit not in UNITS
            or available(*values,int(time.time())) is None or max(values)>=2**53
            or expires>=253402214400 or (unit=="percent" and max(values[:3])>100)):
        raise ValueError("须核实账号、单位、非负整数与有效时间")
    with company.db(True) as db:
        if alias in ASSETS and (enforce or source!="人工核对" or not db.execute(
                "SELECT 1 FROM asset_registry WHERE name=? AND state='registered'",
                ("managed.model."+alias,)).fetchone()):
            raise ValueError("仅允许对已登记的未映射资产做人工记录，不可用于派工")
        db.execute("""CREATE TABLE IF NOT EXISTS quota_samples(
            alias TEXT NOT NULL,period TEXT NOT NULL,unit TEXT NOT NULL,
            remaining INTEGER NOT NULL,reserve INTEGER NOT NULL,held INTEGER NOT NULL,
            observed INTEGER NOT NULL,expires INTEGER NOT NULL,
            PRIMARY KEY(alias,period,unit,observed))""")
        key=alias,period,unit
        old=db.execute("""SELECT remaining,reserve,held,observed,expires FROM quota_samples
            WHERE alias=? AND period=? AND unit=? ORDER BY observed DESC LIMIT 1""",key).fetchone()
        if old and tuple(old)==values:
            meta=db.execute("""SELECT source,enforce FROM quota_windows WHERE alias=? AND period=?
                AND unit=? AND observed=?""",(*key,observed)).fetchone() if ledger.installed(db) else None
            if tuple(meta or ("人工核对",False))!=(source,enforce):
                raise ValueError("同次采样策略冲突")
            return {"saved":False,"reused":True}
        if old and old["observed"]>=observed:
            raise ValueError("采样时间倒退或同次数据冲突")
        db.execute("INSERT INTO quota_samples VALUES(?,?,?,?,?,?,?,?)",(*key,*values))
        ledger.register(db,key,observed,source,enforce)
        if key==("official","balance","fen") and source=="官方查询":
            from core.account_alerts import sample
            sample(db,remaining,observed)
        return {"saved":True}


def samples(db):
    if not db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='quota_samples'").fetchone():
        return []
    return db.execute("""SELECT * FROM quota_samples JOIN (
        SELECT alias,period,unit,max(observed) observed FROM quota_samples GROUP BY alias,period,unit
        ) USING(alias,period,unit,observed) ORDER BY alias,period,unit""").fetchall()


def free(row,now):
    return available(row["remaining"],row["reserve"],row["held"],row["observed"],row["expires"],now)


def check_max(db,task):
    if db.execute("SELECT 1 FROM runs WHERE state IN ('已派发','待核对')").fetchone():
        raise ValueError("先核对在途执行")
    if db.execute("SELECT 1 FROM model_blocks WHERE task=? AND alias='official'",(task,)).fetchone():
        raise ValueError("已停用统筹账号")
    now=int(time.time())
    windows=[row for row in samples(db) if row["alias"]=="official"]
    if not windows:
        raise ValueError("统筹额度未知，请先核实 official 额度")
    for row in windows:
        if not free(row,now):
            raise ValueError("统筹额度已到保底或快照过期，请核对")
        info=ledger.totals(db,row)
        if ledger.net(row,info,now) is None:
            raise ValueError("统筹额度待核，请刷新官方余额并保留未知预占")
    return digest(json.dumps([tuple(row) for row in windows]))


def unchanged(db,task,key):
    """Ignore this call's in-flight status, but reject stale quota evidence."""
    now=int(time.time())
    windows=[row for row in samples(db) if row["alias"]=="official"]
    return (bool(windows) and all(free(row,now) for row in windows)
            and digest(json.dumps([tuple(row) for row in windows]))==key
            and not db.execute("SELECT 1 FROM model_blocks WHERE task=? AND alias='official'",(task,)).fetchone())


def stamp(ts):
    return datetime.fromtimestamp(ts,timezone(timedelta(hours=8))).strftime("%Y-%m-%d %H:%M:%S")


def snapshot(db, *, actions=False):
    from core import sharing,gpt_quota
    now=int(time.time())
    rows,alerts=[],[]
    def alert(task,rev,reason,identity):
        alerts.append(dict(task=task,revision=rev,reason=reason,
                           id=digest(json.dumps(["assistant",task,rev,reason,identity]))))
    for task,rev,run in db.execute("SELECT task,revision,id FROM runs WHERE state='待核对' ORDER BY id"):
        alert(task,rev,f"调用 #{run} 回执待核对，暂停重发",run)
    issue=sharing.reason(db,None)
    if issue:
        sample=gpt_quota.latest(db,now)
        alert(None,None,issue,sample and sample["observed"])
    seen=set()
    for r in samples(db):
        alias=r["alias"]
        if alias in ASSETS:
            if now>=r["expires"] or not free(r,now):
                alert(None,None,f"{ASSETS[alias]} · {PERIODS[r['period']]}（{UNITS[r['unit']]}）"
                      +("待刷新" if now>=r["expires"] else "已到保底"),[alias,r["expires"]])
            continue
        seen.add(alias)
        info=ledger.totals(db,r)
        amount=ledger.net(r,info,now)
        status="待刷新" if amount is None else "已到保底" if not amount else "已登记"
        name=ACCOUNTS[alias]
        rows.append(dict(name=name,period=PERIODS[r["period"]],unit=UNITS[r["unit"]],
                         remaining=r["remaining"],reserve=r["reserve"],held=r["held"],available=amount,
                         observed=stamp(r["observed"]),expires=stamp(r["expires"]),status=status,**info))
        if (alias,r["period"],r["unit"])==("official","balance","fen") and now>=r["expires"]:
            from core.account_alerts import read
            acct=read(db)
            if acct["fresh"] and not acct["low"]:
                # The independent balance observation is NOT dispatch permission.
                alert(None,None,"DeepSeek 派工额度待刷新，最近一次余额查询正常",r["expires"])
            elif not acct["fresh"]:
                alert(None,None,"DeepSeek 余额暂时无法核实，派工额度待刷新",r["expires"])
        elif not amount:
            alert(None,None,f"{name} · {PERIODS[r['period']]}（{UNITS[r['unit']]}）{status}，请核对额度",
                  [alias,r["period"],r["unit"],r["expires"]])
    from core.tracking import CLASSIFIED,RETIRED_MANDATES
    for task,rev,paused,expires,limit,used in db.execute("""SELECT t.id,t.revision,m.paused,m.expires,
            m.max_calls,(SELECT count(*) FROM runs r WHERE r.task=t.id AND r.id>m.first_run)
            FROM tasks t JOIN mandates m ON t.id=m.task WHERE t.state='进行中' ORDER BY t.id"""):
        if task in power.SPECIAL or paused:
            continue
        archived=task in RETIRED_MANDATES or (task in CLASSIFIED and CLASSIFIED[task][0]==rev
                                      and CLASSIFIED[task][1] in ("留档","暂停"))
        if not archived and limit!=0 and expires<date.today().isoformat():
            alert(task,rev,reminders.EXPIRED,expires)
            if actions:
                alerts[-1]["renewal"]=dict(day=date.today().isoformat(),
                                          left=None if limit<0 else max(0,limit-used))
        elif not archived and limit>0 and used>=limit:
            alert(task,rev,reminders.LIMIT,limit)
        for run, in db.execute("""SELECT id FROM runs WHERE task=? AND revision=? AND role='coordinator'
                AND state='已答复' AND brief LIKE 'DS Max ·%' AND answer LIKE '%请所有者决定%'""",(task,rev)):
            alert(task,rev,f"统筹建议 #{run} 需你决定，请查看回执",run)
        from core.assignment import answer
        for run,body,raw in db.execute("""SELECT r.id,s.baseline,r.answer FROM runs r
                JOIN coordination_samples s ON s.run=r.id WHERE r.task=? AND r.revision=?
                AND r.role='coordinator' AND r.state='已答复' AND s.baseline LIKE '%"candidates"%'
                AND r.answer NOT LIKE '%请所有者决定%'""",(task,rev)):
            if answer(body,raw) is None:
                alert(task,rev,f"职责咨询 #{run} 无有效候选，请确认分工",run)
    if db.execute("SELECT 1 FROM sqlite_master WHERE name='operation_alerts'").fetchone():
        from core.operations import today
        alerts.extend(dict(id=k,task=t,revision=v,reason=r) for k,t,v,r in db.execute(
            """SELECT id,task,revision,reason FROM operation_alerts WHERE day=?
               AND id NOT IN (SELECT id FROM operation_resolved) ORDER BY rowid""",(today(),)))
    from core.account_alerts import current
    alerts.extend(current(db))
    return dict(rows=rows,unknown=[v for k,v in ACCOUNTS.items() if k not in seen],alerts=reminders.classify(alerts))


def decide_expiry(company,payload):
    """Only a current expired mandate can be extended. Never reset first_run."""
    if (type(payload) is not dict or set(payload)!={"id","day","choice","confirmed"}
            or payload["confirmed"] is not True or payload["choice"] not in ("Y","N")
            or type(payload["id"]) is not str or type(payload["day"]) is not str):
        raise ValueError("无效授权选择")
    with company.db(True) as db:
        alert=next((a for a in snapshot(db,actions=True)["alerts"]
                    if a["id"]==payload["id"] and "renewal" in a),None)
        today=date.today().isoformat()
        if not alert or today!=payload["day"] or today!=alert["renewal"]["day"]:
            raise ValueError("提醒已变更")
        task,rev=alert["task"],alert["revision"]
        if payload["choice"]=="Y":
            if alert["renewal"]["left"]==0:
                raise ValueError("授权次数已用尽")
            db.execute("UPDATE mandates SET expires=?,epoch=epoch+1 WHERE task=?",(today,task))
            note=f"原岗位续至 {today} 当日结束，保留原有次数和用量"
        else:
            db.execute("UPDATE mandates SET paused=1,epoch=epoch+1 WHERE task=?",(task,))
            note="暂停岗位授权，不再新派发"
        db.execute("UPDATE tasks SET revision=revision+1 WHERE id=?",(task,))
        company.record(db,task,f"工作台授权选择 v{rev}",note)
        return dict(task=task,revision=rev+1,note=note)


