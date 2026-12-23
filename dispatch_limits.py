"""Read-only hints. The dispatch transaction still checks all permissions."""
from datetime import date
from time import time

import power
from core import router, resources
from dept_rules import PREPARATION, resolve
from economy import ROLES


def reasons(*, remaining, daily, busy, reserved, blocked, paired, tester):
    for value in (remaining, daily):
        if value is not None and (type(value) is not int or value < 0):
            raise ValueError("剩余次数必须为非负整数或 None")
    for value in (busy, reserved, blocked, paired, tester):
        if type(value) is not bool:
            raise ValueError("状态参数必须为 bool")
    required = 2 if paired else 1
    result = []
    if remaining is not None and remaining < required:
        result.append("项目次数不足")
    if daily is not None and daily < required:
        result.append("公司日余量不足")
    if busy:
        result.append("在途或待核")
    if reserved:
        result.append("他组已预约")
    if blocked:
        result.append("账号已停用")
    if paired and not tester:
        result.append("缺测试岗授权")
    return result


def preview(db, task, daily, config):
    grant = task["mandate"]
    if not grant:
        return []
    roles = grant["roles"].split(",")
    key = task["id"]
    remaining = None
    if grant["max_calls"] != -1:
        count = db.execute("SELECT count(*) FROM runs WHERE task=? AND id>?",
                           (key, grant["first_run"])).fetchone()[0]
        remaining = max(0, grant["max_calls"] - count)
    busy = bool(db.execute("SELECT 1 FROM runs WHERE state IN ('已派发','待核对')").fetchone())
    reserved = bool(db.execute("""SELECT 1 FROM resource_requests
        WHERE name=? AND state='held' AND deadline>? AND task<>?""",
        (resources.MODEL, int(time()), key)).fetchone())
    disabled = {r[0] for r in db.execute("SELECT alias FROM model_blocks WHERE task=?", (key,))}
    holds = []
    if grant["paused"]:
        holds.append("授权暂停")
    if grant["expires"] < date.today().isoformat():
        holds.append("授权过期")
    rows = []
    for role in roles:
        if role not in ("backend","frontend","designer","knowledge"):
            continue
        steps = []
        for step,title in [*PREPARATION.items(),("architecture","架构设计"),
                           ("implement","实现与独测"),("selfcheck","自查")]:
            from fishcore import override
            rule=override(db,key,task["mode"],role,step)
            model = {"ds":power.MODEL,"gpt":power.HIGH}[rule["model"] if rule else resolve(config,task["mode"],role,step)]
            accounts = [router.ACCOUNTS[model]]
            paired = step == "implement"
            if paired:
                accounts.append(router.ACCOUNTS[power.HIGH])
            why = reasons(remaining=remaining, daily=daily, busy=busy, reserved=reserved,
                          blocked=bool(disabled.intersection(accounts)), paired=paired,
                           tester="tester" in roles)
            if rule and not rule["enabled"]:
                why.append("FishCore 已停用")
            if rule and rule["thinking"]=="max":
                title+=" · Max"
            if "office" in accounts:
                from core.sharing import reason
                issue=reason(db,key)
                if issue:
                    why.append(issue)
            steps.append(dict(title=title,account=" + ".join(accounts),reasons=holds+why))
        rows.append(dict(name=ROLES[role][0],steps=steps))
    return rows
