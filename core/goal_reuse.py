"""Local suggestions from explicitly selected, verified goal stages."""
from core.goal.encoding import encode
import json
import governance
from core import goals, goal_drive, resources
from economy import digest
from core.goal.review import counts, independent, methods, ready

GUIDES={
    "race":"同时提交两次相同请求，核对最终只产生一份记录。",
    "rollback":"在写入中途模拟退出，重启后核对原进度与重复操作次数。",
    "late":"让原回执迟到，核对恢复只读取已确认原号，统计实际发送次数。",
    "budget":"模拟余额不足，核对停止派发、保留原记录且未自动追加。",
}


def verified(db,view,stage):
    task,name=view["task"],view["name"]
    prior=goal_drive.enrolled(db,task,name)
    if not prior or digest(prior["plan"])!=prior["seal"] or not 1<=stage<=view["recorded"]:
        raise ValueError("来源阶段未收证")
    plan=json.loads(prior["plan"])
    if (plan["revision"]!=view["revision"] or plan["epoch"]!=view["epoch"]
            or plan["principal"]!=governance.session_id()):
        raise ValueError("来源计划失效")
    item=[e for e in view["history"] if e["action"]=="record"][stage-1]
    row=db.execute("""SELECT t.id,t.revision FROM goal_stages191 s JOIN tasks t ON t.id=s.child
        WHERE s.seal=? AND s.stage=? AND t.state='已验收'""",(prior["seal"],stage)).fetchone()
    if not row or goal_drive.blocked(db,task,row[0]):
        raise ValueError("来源阶段待核")
    proof=goal_drive.receipt(db,*row,goal_drive.marker(task,name,stage))
    if (not proof or item.get("delivery")!=proof or
            digest(encode(proof))!=item["proof"] or
            goals.evidence(db,task,view["revision"],item["proof"],False,stage-1,view["role"],name)!=item["proof"]):
        raise ValueError("来源证据不符")
    return proof


def reuse(company,task,name,source,stage):
    if goals.key(name)==goals.key(source) or type(stage) is not int:
        raise ValueError("须指定另一目标的已验收阶段")
    with company.db() as db:
        principal,bound,rev=resources.identity(db)
        if task!=bound or not goal_drive.enrolled(db,task,source):
            raise ValueError("仅当前主单的持续目标可作为来源")
        target=goals.project(db,task,name)
        origin=goals.project(db,task,source)
        epoch=db.execute("SELECT epoch FROM mandates WHERE task=?",(task,)).fetchone()[0]
        governance.allowed(db,task,target["role"])
        for view in (target,origin):
            owner=db.execute("SELECT author FROM goal_events181 WHERE task=? AND name=? AND seq=1",
                             (task,view["name"])).fetchone()[0]
            if (owner!=principal or view["role"]!=target["role"] or view["kind"]!="general"
                    or view["epoch"]!=epoch or view["history"][0]["revision"]!=rev):
                raise ValueError("限原会话、本版同岗通用目标")
        if target["state"]!="active" or origin["state"] not in ("active","review"):
            raise ValueError("目标已暂停或关闭")
        proof=verified(db,origin,stage)
        report=db.execute("SELECT report FROM checks WHERE task=? AND revision=? AND sha=?",
                          (proof["child"],proof["revision"],proof["sha"])).fetchone()[0]
        return dict(task=task,name=name,source=source,stage=stage,delivery=proof,
                    suggestions=[GUIDES[k] for k in methods(report)],readonly=True,
                    caution="关键词匹配，仅供本机复查。当前目标须另行实测与验收。")


def recap(company,task,name):
    goals.key(name)
    with company.db() as db:
        principal,bound,rev=resources.identity(db)
        prior=goal_drive.enrolled(db,task,name) if bound==task else None
        if not prior or digest(prior["plan"])!=prior["seal"]:
            raise ValueError("请核对原绑定及持续计划")
        plan=json.loads(prior["plan"])
        view=goals.project(db,task,name)
        governance.allowed(db,task,view["role"])
        epoch=db.execute("SELECT epoch FROM mandates WHERE task=?",(task,)).fetchone()[0]
        if ((plan["task"],plan["name"],plan["principal"],plan["revision"],plan["epoch"])
                !=(task,name,principal,rev,epoch) or view["epoch"]!=epoch
                or [s["title"] for s in plan["steps"]]!=view["steps"]):
            raise ValueError("核对原会话、版本和委托")
        proofs=[verified(db,view,n) for n in range(1,view["recorded"]+1)]
        if not independent(proofs):
            raise ValueError("阶段或质量回执重复，须复核原件")
        done,left=counts(len(view["steps"]),[r["child"] for r in proofs])
        return dict(task=task,name=name,state=view["state"],verified=done,remaining=left,
                    ready_for_review=ready(view["state"],left),
                    current=view["current"],deliveries=proofs,readonly=True,
                    scope="仅核对各阶段交付，不证明生产运行或主单终验。")
