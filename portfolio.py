"""Presentation-only business references. Never assign mandates or grant access."""
from employee_view import identity
from economy import ROLES
from core.tracking import members, present


def linked_work(tasks, ids):
    allowed = set(ids)
    seen = set()
    result = {"ids": [], "active": 0, "pending": 0, "accepted": 0}
    states = {"进行中": "active", "待所有者验收": "pending", "待质量复验":"pending", "已验收": "accepted"}
    for task in tasks:
        tid = task["id"]
        if tid not in allowed or tid in seen:
            continue
        seen.add(tid)
        result["ids"].append(tid)
        state = states.get(task["state"], task["state"])
        if state == "active" and task.get("tracking","待交付") != "待交付":
            continue
        if state in ("active", "pending", "accepted"):
            result[state] += 1
    return result


def portfolio(company):
    with company.db() as db:
        items = [dict(r) for r in db.execute("""
            SELECT t.id,t.title,t.state,t.revision,p.lead,m.project,
                   e.created,e.source,substr(e.note,1,160) note
              FROM tasks t LEFT JOIN mandates m ON m.task=t.id
              LEFT JOIN projects p ON p.id=m.project
              LEFT JOIN events e ON e.id=(SELECT max(id) FROM events WHERE task=t.id)
             ORDER BY e.created DESC,e.id DESC""")]
        registry = dict(db.execute("SELECT child,parent FROM tracking_links"))
        items = present(db,items,registry)
        work = {item["id"]: item for item in items}
        for item in items:
            item.update(people={}, calls=0, unknown=0, tokens=0, deliveries=[])
        for r in db.execute("""
            SELECT task,role,count(*) n,count(*)-count(input) unknown,
                   sum(input+cached+written+output) tokens FROM runs GROUP BY task,role"""):
            item = work[r["task"]]
            role = identity(r["role"])
            item["people"][role] = ROLES[role][0] if role in ROLES else role
            item["calls"] += r["n"]
            item["unknown"] += r["unknown"]
            item["tokens"] += r["tokens"] or 0
        for r in db.execute("""
            SELECT task,revision,substr(proof,1,200) proof,test_run,review_run
            FROM evidence ORDER BY revision DESC"""):
            work[r["task"]]["deliveries"].append(dict(r))
        projects = []
        for row in db.execute("SELECT id,goal FROM projects ORDER BY id"):
            key=row["id"]
            links=linked_work(items,[i["id"] for i in items if i["project"]==key])
            projects.append(dict(id=key,name=key,goal=row["goal"],**links))
    return dict(projects=projects, work=work)
