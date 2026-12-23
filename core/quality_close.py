"""Dual quality decisions. No publication, service, permission or payment actions."""
import json
import re

from economy import digest


def receipts(db,task,revision,sha,test,review):
    from core.quality_receipts import check
    rows=[]
    for run in (test,review):
        row=db.execute("""SELECT r.id,r.task,r.revision,r.material,r.role,m.step,r.model,r.state,r.answer
            FROM runs r JOIN model_routes m ON m.run=r.id
            WHERE r.id=? AND m.alias='office'""",(run,)).fetchone()
        if not row:
            raise ValueError("缺少质量部正式回执")
        rows.append(tuple(row))
    return check(task,revision,sha,rows),rows


def accept(company,db,task,revision,reason,*,expected="待所有者验收"):
    if not db.execute("""UPDATE tasks SET state='已验收',revision=revision+1
            WHERE id=? AND revision=? AND state=?""",(task,revision,expected)).rowcount:
        raise ValueError("待验收版本已变化")
    db.execute("INSERT INTO decisions VALUES(?,?,?,?)",(task,revision,"accept",reason))
    company.record(db,task,f"质量部终验 v{revision}",reason)


def full_report(db,report,test,review):
    for run in (test,review):
        lines,=db.execute("SELECT lines FROM runs WHERE id=?",(run,)).fetchone()
        if lines not in (None,"",f"1:{len(report.splitlines())}"):
            raise ValueError("两岗必须核完整验收材料")


def routine(db,t,sha,test,review,roles,proof,report):
    import power
    if (t["id"] in power.SPECIAL or t["id"] in ("F99","F156")
            or not set(roles)<={"backend","designer","frontend","tester","review","coordinator"}
            or not {"tester","review"}<=set(roles)):
        raise ValueError("仅普通交付可由质量部终验")
    if re.search(r"授权变更|变更授权|变更权限|权限变更|扩权|提权|修宪|调高预算|新增权限|生产切换|生产发布|修改预算|开通权限",
                 "\n".join((t["title"],t["scope"],report,proof))):
        raise ValueError("涉及授权或生产决定，须交所有者")
    ok,_=receipts(db,t["id"],t["revision"],sha,test,review)
    full_report(db,report,test,review)
    if not ok:
        raise ValueError("需两岗明确通过，保留异常交审")


