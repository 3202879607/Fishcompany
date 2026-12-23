"""Opt-in guard on the active office login. Never chooses a login or grants authority."""
import time

from core import gpt_quota
from headroom import headroom


def policy(db):
    if not db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='office_policy'").fetchone():
        return None
    row=db.execute("SELECT * FROM office_policy ORDER BY version DESC LIMIT 1").fetchone()
    return dict(row) if row else None


def configure(company,version,owner,critical,held,priority=None,disable=False):
    if headroom([100,100],owner,critical,held,False) is None or owner+critical>100:
        raise ValueError("须分别提供本人、关键任务及其他占用百分比")
    with company.db(True) as db:
        old=policy(db)
        if version!=(old["version"] if old else 0):
            raise ValueError("策略版本变化")
        if priority and not db.execute("SELECT 1 FROM tasks WHERE id=? AND state='进行中'",(priority,)).fetchone():
            raise ValueError("关键事项须在进行中")
        if db.execute("SELECT 1 FROM runs WHERE state IN ('已派发','待核对')").fetchone():
            raise ValueError("请先核对在途请求")
        db.execute("""CREATE TABLE IF NOT EXISTS office_policy(version INTEGER PRIMARY KEY,
                   owner INTEGER,critical INTEGER,held INTEGER,priority TEXT,enabled INTEGER)""")
        db.execute("INSERT INTO office_policy VALUES(?,?,?,?,?,?)",
                   (version+1,owner,critical,held,priority,not disable))
        return policy(db)


def room(snapshot,p,task):
    if not snapshot or snapshot.get("office") not in ("A","B"):
        return None
    matches=[r for r in snapshot["profiles"] if r["slot"]==snapshot["office"]]
    if len(matches)!=1:
        return None
    profile=matches[0]
    if profile["status"]!="只读" or {w["minutes"] for w in profile["windows"]}!={300,10080}:
        return None
    return headroom([w["remaining"] for w in profile["windows"]],p["owner"],p["critical"],
                    p["held"],bool(task and task==p["priority"]))


def reason(db,task):
    p=policy(db)
    if not p or not p["enabled"]:
        return ""
    sample=gpt_quota.latest(db,int(time.time()))
    value=room(sample,p,task)
    if value is None:
        return "office 登录或双窗待核"
    if not value:
        return "office 已到保底"
    if (db.execute("SELECT 1 FROM sqlite_master WHERE name='office_admissions'").fetchone()
            and db.execute("SELECT 1 FROM office_admissions WHERE observed=?",(sample["observed"],)).fetchone()):
        return "上批已使用观测，请重新核实"
    return ""


def guard(db,run,alias):
    if alias!="office":
        return
    p=policy(db)
    if not p or not p["enabled"]:
        return
    task=db.execute("SELECT task FROM runs WHERE id=?",(run,)).fetchone()[0]
    sample=gpt_quota.latest(db,int(time.time()))
    if not room(sample,p,task):
        raise ValueError("office 额度未知或已到保底")
    db.execute("""CREATE TABLE IF NOT EXISTS office_admissions(
                run INTEGER PRIMARY KEY,observed INTEGER,batch INTEGER,version INTEGER)""")
    batch=db.execute("SELECT squad FROM seats WHERE run=?",(run,)).fetchone()
    group=batch[0] if batch else -run
    if db.execute("SELECT 1 FROM office_admissions WHERE observed=? AND batch<>?",
                  (sample["observed"],group)).fetchone():
        raise ValueError("请先刷新 office 额度")
    db.execute("INSERT INTO office_admissions VALUES(?,?,?,?)",(run,sample["observed"],group,p["version"]))


def check_login(company,run):
    with company.db() as db:
        check=_binding(db,run)
    if not check:
        return
    p,task,slot=check
    import asyncio
    current=asyncio.run(gpt_quota.collect(p["owner"],match=True))
    if current["office"]!=slot or not room(current,p,task):
        raise ValueError("登录或额度发生变化，未派发")
    with company.db(True) as db:
        from core import router
        if _binding(db,run)!=check:
            raise ValueError("额度或策略已更新")
        router.check_slot(db,run)
        from core.usage_ledger import recheck
        recheck(db,run)


def _binding(db,run):
    p=policy(db)
    if not p or not p["enabled"]:
        return
    route=db.execute("SELECT alias FROM model_routes WHERE run=?",(run,)).fetchone()
    if not route or route[0]!="office":
        return
    saved=gpt_quota.latest(db,int(time.time()))
    row=db.execute("""SELECT r.task,a.observed FROM runs r JOIN office_admissions a ON a.run=r.id
            JOIN tasks t ON r.task=t.id AND r.revision=t.revision WHERE r.id=? AND r.state='已派发'
            AND t.state='进行中' AND a.version=?""",(run,p["version"])).fetchone()
    if not row or not room(saved,p,row[0]) or row[1]!=saved["observed"]:
        raise ValueError("额度已失效")
    return p,row[0],saved["office"]
