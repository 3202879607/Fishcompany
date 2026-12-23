"""Resolve before confirmation only. No transport retries or provider fallback."""
from contextlib import closing
import fcntl
from pathlib import Path
import sqlite3

READING="knowledge.reading"


def choose_candidate(rows, complex_task=False):
    if not isinstance(rows,list) or not rows or type(complex_task)!=bool:
        raise ValueError("候选或复杂度无效")
    for row in rows:
        if (not isinstance(row,dict) or type(row.get("enabled"))!=bool
                or row.get("condition") not in ("always","complex")):
            raise ValueError("候选条件有误")
    return next((r for r in rows if r["enabled"] and
                 (r["condition"]=="always" or complex_task)),None)


def validate(row,options):
    import fishcore
    key=row["id"]
    choices=row["candidates"]
    reading=key==READING
    custom=key.startswith("new-") and row["owner"] in fishcore.CUSTOM_ROLES
    if (not custom and (key.split(".")[0]!=row["owner"] or
            not reading and key not in fishcore.ALLOWED) or
            key in fishcore.FIXED or row["owner"] in ("tester","review")
            or type(choices)!=list or not 1<=len(choices)<=3):
        raise ValueError("此职责不支持该候选组合")
    seen=set()
    for i,c in enumerate(choices):
        if (type(c)!=dict or set(c)!={"model","line","thinking","enabled","condition"}
                or type(c["enabled"])!=bool or any(type(v)!=str for k,v in c.items() if k!="enabled")):
            raise ValueError("候选格式不符")
        model,line,thinking=c["model"],c["line"],c["thinking"]
        identity=(model,thinking=="max")
        if options is None:
            from duty_choice import validate_choice
            validate_choice(model,thinking,line)
        if (identity in seen or line!={"ds":"official","gpt":"office","qwen":"local"}.get(model)
                or options is not None and thinking not in options.get(model,{}).get(line,[])):
            raise ValueError("候选重复或线路未授权")
        seen.add(identity)
        if reading:
            if (i==0 and c!=dict(model="qwen",line="local",thinking="default",enabled=True,condition="always")
                    or i>0 and (model!="ds" or c["condition"]!="busy" or thinking not in ("normal","max"))
                    or not row["enabled"] or len(choices)>2):
                raise ValueError("公开阅读仅可配置本机和授权忙时分流")
        elif model=="qwen" or c["condition"] not in ("always","complex"):
            raise ValueError("不支持的模型或条件")
    primary=choices[0] if reading else choose_candidate(choices)
    if not primary or any(row[k]!=primary[k] for k in ("model","thinking","line")):
        raise ValueError("普通任务首选与方案不符")


def resolve(db,task,rule):
    if not rule or not rule.get("candidates"):
        return rule
    from core.dispatch_plan import INTAKE
    pending=INTAKE.get()
    complex_task=pending[1] if pending and pending[0]==task else bool(db.execute(
        "SELECT 1 FROM dispatch_complex c JOIN tasks t ON t.id=c.task AND t.revision=c.revision WHERE c.task=?",
        (task,)).fetchone())
    selected=choose_candidate(rule["candidates"],complex_task)
    return {**rule,**selected,"enabled":rule["enabled"]}


