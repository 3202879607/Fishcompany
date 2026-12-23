"""Local planning. Never treat text, elapsed time or an empty queue as evidence."""
import json
from core.goal.storage import has_table
import re

import governance
from core import goal_drive, goal_memory, goal_team, goals, goal_worker, operations
from core.goal.feedback import choose
from core.goal.lifecycle import closed


def propose(objective,criterion):
    steps=["记录当前结果、授权边界与可复现的失败样例"]
    parts=re.split(r"[；;。]",objective)
    for part in parts:
        part=part.strip()
        if part and "落实："+part not in steps:
            steps.append("落实："+part)
    if len(steps)==1:
        raise ValueError("请说明实际目标")
    if any(word in objective+criterion for word in ("恢复","重试","重启","调度","并发")):
        steps.append("中断后重开，核对原回执、并发重复和失效拒发")
    if any(word in objective+criterion for word in ("预算","额度","权限","授权")):
        steps.append("对照允许与拒绝场景，核对授权和实际用量")
    steps.extend(["验证："+criterion,"独立复查失败反例，汇总原件与未解决项"])
    if len(steps)>32 or any(len(s)>80 for s in steps):
        raise ValueError("请用分号拆分短目标，或用 --step 明确步骤，原文不会被截断")
    return steps


def recommend(c, task, name=None):
    """Single goal or ordered agenda from one read transaction."""
    from core.goal.agenda import prioritize
    with c.db() as db:
        principal = governance.session_id()
        if not db.execute("SELECT 1 FROM bindings WHERE session=? AND task=?", (principal, task)).fetchone():
            raise ValueError("请核对当前交办绑定")
        if not has_table(db, "goal_events181"):
            if name is None:
                return []
            raise ValueError("目标不存在")
        if name is not None:
            goals.key(name)
            return suggestion(db, task, name, principal)
        names = db.execute("SELECT name FROM goal_events181 WHERE task=? AND seq=1", (task,))
        return prioritize([suggestion(db, task, row[0], principal) for row in names])


def suggestion(db, task, name, principal):
    v=goals.project(db,task,name)
    memory=goal_memory.recall(v)
    def result(action,hint,runs=()):
        return dict(task=task,name=name,version=v["version"],state=v["state"],action=action,
                    current=v["current"],remaining=v["steps"][v["recorded"]:],
                    criterion=v["criterion"],failures=memory["failures"],next=hint,
                    runs=list(runs),readonly=True,revisit=memory["revisit"])
    decision=choose(v["state"],memory["strategy"],goal_team.unresolved(db,task),False)
    if decision=="reconcile":
        return result(decision,"核对本单在途或未知原号，禁止重复派工")
    team=goal_team.exists(db,task,name)
    drive=goal_drive.enrolled(db,task,name)
    if not team and not drive:
        for index,event in enumerate(h for h in v["history"] if h["action"]=="record"):
            try:
                mark=goals.evidence(db,task,event["revision"],event["proof"],
                                    v["kind"]=="learn",index,v["role"],name)
            except ValueError:
                mark=None
            if not mark or mark!=event.get("fingerprint"):
                return result("reconcile",f"第 {index+1} 步原件不符，复核后再推进")
    if db.execute("SELECT state FROM tasks WHERE id=?",(task,)).fetchone()[0]=="已验收":
        try:
            proof=goal_drive.delivery(db,task,v["revision"])
        except ValueError:
            proof=None
        action=closed(v["state"],bool(proof))
        if not proof:
            return result(action,"交办已结案，完整双岗或集成原件待核")
        hint="交办已验收并集成，目标材料已齐；未单独判定目标通过"
        if action=="history":
            hint="交办已验收并集成，保留目标原进度，不再派工"
        return result(action,hint,[proof["test"],proof["review"]])
    if v["state"]!="active" or v["next"].startswith("只读历史："):
        return result("hold" if v["state"]=="active" else v["state"],v["next"])
    if v["revision"]!=v["history"][0]["revision"]:
        return result("hold","交办版本已变，重新核对委托和目标")
    if decision=="hold":
        return result("hold",memory["next"])
    if team:
        try:
            batch=goal_team.recommend_batch(db,v,principal)
        except ValueError:
            return result("hold","分工、权限或依赖状态待复核，暂停建议")
        return dict(result("team" if batch["batch"] else "hold",batch["next"]),**batch)
    if drive:
        return result("drive","用 goal recap 复核阶段原件，再按原摘要续办")
    runs=[]
    if v["kind"]=="learn" and has_table(db, "goal_calls182"):
        row=db.execute("""SELECT r.id,r.state FROM goal_calls182 c JOIN runs r ON r.id=c.run
            WHERE c.task=? AND c.name=? AND c.seq=?""",(task,name,v["version"])).fetchone()
        if row:
            if row["state"]!="已答复":
                return result("reconcile","核对学习原号，禁止重发",[row["id"]])
            runs=[row["id"]]
    if v["kind"]=="general" and has_table(db, "goal_workers196"):
        row=db.execute("SELECT * FROM goal_workers196 WHERE task=? AND revision=? AND name=?",
                       (task,v["revision"],name)).fetchone()
        if row:
            if row["principal"]!=principal:
                return result("hold","请原会话核对专业流程")
            info=goal_worker.summary(db,row)
            if json.loads(row["plan"])["version"]==v["version"]:
                runs=[r["id"] for r in info["runs"]]
                if info["state"]!="review" or len(runs)!=4 or any(r["state"]!="已答复" for r in info["runs"]):
                    return result("reconcile" if info["state"] in ("blocked","review") else "worker",
                                  info["next"],runs)
    action=choose(v["state"],memory["strategy"],False,bool(runs))
    if action=="inspect":
        return result(action,"复核原回执与当前验收条件，未核准前不收证",runs)
    hint = memory["next"]
    if action == "change":
        hint = f"当前步骤已失败 {len(memory['failures'])} 次，改用不同方法；对照原基线验证：{v['criterion']}"
    elif action == "start" and memory["revisit"]:
        hint += "；复查已换过方法的步骤：" + "、".join(memory["revisit"])
    return result(action,hint,runs)
