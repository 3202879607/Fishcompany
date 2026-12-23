"""Local board: one explicitly selected assignment for the server lifetime."""
import json
import re
import governance
import power
from economy import digest, ROLES
from core import goals, goal_memory, resources, operations


def scope(db,task):
    principal,bound,rev=resources.identity(db)
    if task!=bound or task in power.SPECIAL or task in ("F99","F178"):
        raise ValueError("请绑定进行中的普通交办")
    epoch=db.execute("SELECT epoch FROM mandates WHERE task=?",(task,)).fetchone()[0]
    return principal,task,rev,epoch


def roles(db,expected):
    task=expected[1]
    if scope(db,task)!=expected:
        raise ValueError("绑定、版本或委托变化，请重开目标中心")
    names=db.execute("SELECT roles FROM mandates WHERE task=?",(task,)).fetchone()[0]
    return {ROLES[r][0]:r for r in names.split(",") if r in ROLES}


def read(company,expected,readonly):
    if not expected:
        return dict(task=None)
    _,task,revision,epoch=expected
    with company.db() as db:
        allowed=roles(db,expected)
        items=[]
        if db.execute("SELECT 1 FROM sqlite_master WHERE name='goal_events181'").fetchone():
            for (name,) in db.execute("""SELECT name FROM goal_events181 WHERE task=? AND seq=1
                                        AND epoch=? ORDER BY rowid DESC""",(task,epoch)):
                view=goals.project(db,task,name)
                if view["role"] not in allowed.values():
                    continue
                memory=goal_memory.recall(view)
                steps=[dict(step=s["step"],failures=s["failures"],utc=s["utc"])
                       for s in memory["steps"]]
                items.append(dict(name=name,role=ROLES[view["role"]][0],objective=view["objective"],
                    criterion=view["criterion"],total=len(view["steps"]),state=view["state"],
                    current=view["current"],next=memory["next"],steps=steps,
                    failures=memory["failures"],revisit=memory["revisit"]))
        report=operations.report(db)
        budget=[r for r in report["rows"] if r["name"] in ("项目","经营")] if report["version"] else []
        decisions=[p["reason"] for p in report["pending"] if p["task"]==task]
        title=db.execute("SELECT title FROM tasks WHERE id=?",(task,)).fetchone()[0]
        return dict(task=task,title=title,revision=revision,roles=list(allowed),items=items,
                    day=report["day"],budget=budget,decisions=decisions,readonly=readonly)


def normalize(text):
    text=goals.text(text)
    text=re.sub(r"^请(?=让)","",text)
    return re.sub(r"[，,；;。] *验收(?:标准|条件)? *(?:[:：]|是) *","，验收：",text)


def submit(company,expected,body):
    from core.goal.learning import parse
    if (not expected or type(body)!=dict or set(body)!={"text","approve"}
            or type(body["approve"])!=str):
        raise ValueError("请从已绑定的目标中心重新预览")
    _,task,rev,_=expected
    with company.db() as db:
        allowed=roles(db,expected)
        try:
            sentence=normalize(body["text"])
            role,kind,objective,criterion=parse(sentence,allowed)
        except ValueError:
            raise ValueError("请用已授权的岗位开头，按“岗位＋目标，验收：完成条件”填写一行") from None
        governance.allowed(db,task,role)
    spec=goals.definition(kind,role,objective,criterion,None if kind=="learn" else ["提交成果与验证"])
    token=digest(json.dumps([expected,spec],sort_keys=True))
    name="G-"+digest(json.dumps([task,expected[3],spec],sort_keys=True))[:16]
    if not body["approve"]:
        return dict(task=task,revision=rev,role=ROLES[role][0],objective=objective,criterion=criterion,
                    steps=spec["steps"],approve=token,name=name)
    if token!=body["approve"]:
        raise ValueError("内容或范围变化，请重新预览")
    if kind=="learn":
        spec.pop("steps")
    result=goals.execute(company,"create",task,name,rev,token,expected_scope=expected,**spec)
    return dict(name=name,reused=result["reused"])
