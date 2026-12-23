"""Quality evidence is independent of permission, spending and production decisions."""
import json
from economy import digest
import governance as g
from quality_scope import affected

# Only independently reviewed business boundaries may be excluded. Unknown files,
# all common executors and the entire web application remain in every scope.


DEPENDENCIES={}

def snapshot(files, areas):
    if not areas or not set(areas) <= DEPENDENCIES.keys():
        raise ValueError("范围未登记，请用全仓验证")
    return json.dumps([sorted(set(areas)),files],ensure_ascii=False)


def compatible(scope, build, files):
    areas,before=json.loads(scope)
    return (g.fingerprint(before)==build and
            not affected(before,files,set(areas),DEPENDENCIES))


def current(db,task,revision,sha,build,live=None):
    if build==(live if live is not None else g.build_id()):
        return True
    row=db.execute("""SELECT snapshot,report FROM quality_scopes JOIN checks USING(task,revision,sha)
                      WHERE task=? AND revision=? AND sha=?""",(task,revision,sha)).fetchone()
    if not row:
        return False
    scope,report=row
    if digest(report)!=sha or not report.endswith("范围指纹 "+digest(scope)):
        return False
    return compatible(scope,build,g.source_map())


def project(db,items):
    pending={r["task"]:r for r in db.execute("SELECT * FROM quality_followup")}
    for task in items:
        row=pending.get(task["id"])
        if not row or row["revision"]!=task["revision"]:
            continue
        if row["reason"]:
            task["qualityReason"]=row["reason"]
        if row["owner"]:
            task["ownerDecision"]=row["owner"]


def close(company,db,task,revision,sha,test,review,report,owner,recheck):
    from core import quality_close as qc
    if owner is not None and (not owner.strip() or len(owner)>200):
        raise ValueError("请写明需要所有者决定的事项")
    ok,pair=qc.receipts(db,task,revision,sha,test,review)
    qc.full_report(db,report,test,review)
    if digest(report)!=sha:
        raise ValueError("验收材料摘要不符")
    if recheck and (task==recheck or not report.endswith("；"+recheck_marker(db,recheck))):
        raise ValueError("补验材料与原单不一致")
    if ok:
        qc.accept(company,db,task,revision+1,f"测试 #{test}、独立回审 #{review}；只确认质量，不授权执行")
        if owner:
            db.execute("INSERT INTO quality_followup VALUES(?,?,?,?,?)",
                       (task,revision+2,"",owner.strip(),sha))
            company.record(db,task,"待所有者决定",owner.strip())
        if recheck:
            v=db.execute("SELECT revision FROM tasks WHERE id=?",(recheck,)).fetchone()[0]
            qc.accept(company,db,recheck,v,f"{task} 补验 #{test}、回审 #{review}，材料 {sha}，仅确认质量",
                      expected="待质量复验")
            db.execute("UPDATE quality_followup SET reason='',revision=? WHERE task=?",(v+1,recheck))
        return
    reason="；".join(f"{role}：{row[-1]}" for role,row,passed in zip(
        ("测试鱼","评审鱼"),pair,("质量验收通过","独立回审通过")) if row[-1]!=passed)
    db.execute("UPDATE tasks SET state='待质量复验' WHERE id=?",(task,))
    db.execute("INSERT INTO quality_followup VALUES(?,?,?,?,?)",
               (task,revision+1,reason,owner or "",sha))
    company.record(db,task,"质量部补验",reason)


def record_owner(company,task,revision,choice,reason):
    """Record an explicit decision only. This command has no execution capability."""
    if choice not in ("同意","拒绝") or not reason.strip():
        raise ValueError("需要明确的所有者决定与依据")
    with company.db(True) as db:
        g.task_row(db,task,revision)
        row=db.execute("SELECT owner FROM quality_followup WHERE task=? AND revision=? AND owner!=''",
                       (task,revision)).fetchone()
        if not row:
            raise ValueError("无此待决定事项")
        db.execute("UPDATE quality_followup SET owner='' WHERE task=?",(task,))
        company.record(db,task,"所有者决定 · "+choice,row[0]+" · "+reason)


def recheck_marker(db,target):
    row=db.execute("""SELECT q.revision,q.source,q.reason FROM quality_followup q JOIN tasks t
          ON t.id=q.task AND t.revision=q.revision JOIN evidence e ON e.task=q.task
          AND e.revision=q.revision-1 AND e.sha=q.source
          WHERE q.task=? AND t.state='待质量复验'""",(target,)).fetchone()
    if not row:
        raise ValueError("无此待质量复验单")
    return f"补验 {target} v{row[0]} 原件 {row[1]}：{row[2]}"
