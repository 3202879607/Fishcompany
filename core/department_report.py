"""Local projections only. No leases, credentials or provider calls."""
from contextlib import closing
from datetime import date
import sqlite3
import time

from core import resources, steward


def item(name, detail, status):
    return dict(name=name, detail=detail, status=status)


def yuan(n):
    return f"{n//1000000}.{n%1000000:06}".rstrip("0").rstrip(".")+" 元"


def assets(db,now):
    from core.gpt_quota import latest
    rows=steward.samples(db)
    result=[]
    observed=latest(db,now)
    if observed:
        for profile in observed["profiles"]:
            parts=[f"采样 {steward.stamp(observed['observed'])} · 试算保底 {observed['reserve']}%"]
            for w in profile["windows"]:
                label="5 小时" if w["minutes"]==300 else "周"
                parts.append(f"{label}剩余 {w['remaining']}% · 扣后 {w['above_reserve']}% · 重置 {steward.stamp(w['reset'])}")
            active=observed.get("office")==profile["slot"]
            result.append(item("Codex 登录 "+profile["slot"]," · ".join(parts),profile["status"]+
                               (" · 采样时匹配 office" if active else " · 不自动切号")))
    for alias,name in steward.ASSETS.items():
        state=db.execute("SELECT state FROM asset_registry WHERE name=?",("managed.model."+alias,)).fetchone()
        status="线路待核实 · 不共享" if state and state[0]=="registered" else "未登记或已停用 · 不共享"
        windows=[r for r in rows if r["alias"]==alias]
        if not windows:
            result.append(item(name,"额度未知",status))
        for r in windows:
            unit=steward.UNITS[r["unit"]]
            left=steward.free(r,now)
            detail=(f"人工采样 {steward.stamp(r['observed'])} · 截止 {steward.stamp(r['expires'])}"
                    f" · 剩余 {r['remaining']}{unit} · 保底 {r['reserve']}{unit} · 占用 {r['held']}{unit}"
                    +" · 扣后 "+("未知，需刷新" if left is None else f"{left}{unit}"))
            result.append(item(name+" · "+steward.PERIODS[r["period"]],detail,status))
    return result


def queue(db,now,full):
    rows=db.execute("""SELECT q.ticket,q.task,q.state,q.priority,q.queued,m.max_calls,
        (SELECT count(*) FROM runs r WHERE r.task=q.task AND r.id>m.first_run) used FROM resource_requests q
        JOIN tasks t ON t.id=q.task AND t.revision=q.revision
        JOIN bindings b ON b.session=q.principal AND b.task=q.task
        JOIN mandates m ON m.task=q.task
        WHERE q.name=? AND q.state IN ('waiting','held') AND q.deadline>? AND q.queued<=?
        AND t.state='进行中' AND m.paused=0 AND m.expires>=?""",
        (resources.MODEL,now,now,date.today().isoformat())).fetchall()
    busy=db.execute("SELECT 1 FROM runs WHERE state IN ('已派发','待核对')").fetchone()
    # Same aging and tie break as lease_order.winner; do not advance the lease.
    def rank(r):
        return (r["state"]!="held",-min(2,r["priority"]+(now-r["queued"])//60),r["ticket"])
    limits=[]
    for window in steward.samples(db):
        if window["alias"] in steward.ACCOUNTS:
            info=steward.ledger.totals(db,window)
            if not steward.ledger.net(window,info,now):
                limits.append(window["alias"])
    warning=" · 派发前须核对线路保底"
    if limits:
        warning+="（"+'、'.join(sorted(set(limits)))+" 已到保底或待核）"
    result=[]
    for i,r in enumerate(sorted(rows,key=rank)):
        status=("委托次数已用完" if 0<=r["max_calls"]<=r["used"] else
                "公司日限已到" if full else "等待在途或核账" if busy else
                "持有时段" if r["state"]=="held" else "排队中" if i else "下一候选")
        result.append(item(r["task"],f"票 #{r['ticket']} · 有效优先级 {-rank(r)[1]}",status+warning))
    return result


def report(company):
    from core import coordination,gpt_quota,sharing
    now=int(time.time())
    checks=[]
    with company.db() as db:
        day,cap,used=company.quota(db)
        registered=assets(db,now)
        sample=gpt_quota.latest(db,now)
        slot=sample.get("office") if sample and sample["observed"]<=now<sample["observed"]+900 else None
        checks.append(dict(name="GPT · office",detail=("采样匹配登录 "+slot if slot else "未核实或已过期")
                           +" · codexapi 独立计费",attention=not slot))
        if slot:
            profile=next(r for r in sample["profiles"] if r["slot"]==slot)
            info=[("5 小时" if w["minutes"]==300 else "周")+f"剩余 {w['remaining']}%" for w in profile["windows"]]
            info.extend([profile["status"],"采样 "+steward.stamp(sample["observed"])])
            checks.append(dict(name="活动登录额度",detail=" · ".join(info),attention=profile["status"]!="只读"))
        p=sharing.policy(db)
        issue=sharing.reason(db,None)
        active=p and p["enabled"]
        summary=(f"本人 {p['owner']}% · 关键 {p['critical']}% · 占用 {p['held']}% · v{p['version']}" if p else "未配置 · v0")
        checks.append(dict(name="共享保底",detail=summary+" · "+(issue or ("已启用" if active else "未启用，沿用原派工授权")),
                           attention=not active or bool(issue)))
        checks.append(dict(name="日常统筹",detail="本机规则 · Max "+("需逐次确认" if coordination.policy(db)["enabled"] else "关闭"),attention=False))
        pending=db.execute("SELECT count(*) FROM runs WHERE state IN ('待核对','已停办·用量未知')").fetchone()[0]
        checks.append(dict(name="历史计量",detail=f"{pending} 笔用量待核 · 不按零计",attention=bool(pending)))
        tickets=queue(db,now,cap is not None and used>=cap)
        from core import operations
        shared={r["name"]:r for r in operations.report(db)["rows"]} if operations.policy(db)[0] else None
    return dict(day=day,checks=checks,groups=[
        dict(title="GPT 登记资产",items=registered),
        dict(title="模型时段顺序 · 仅供参考",items=tickets)])
