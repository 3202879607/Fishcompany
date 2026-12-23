"""Read-only projections for the local board. No externally supplied file names."""
from contextlib import closing
from pathlib import Path
import sqlite3
import time
import power
from employee_view import identity
from repair_guard import receipt

WEB = Path(__file__).with_name("web")
SCRIPTS = ("base", "work", "portfolio", "resource-desk", "catalog", "home", "fishcore", "goal-intent", "goal-center", "routes")


def page():
    html = (WEB / "board.html").read_text()
    scripts = "\n;\n".join((WEB / (name + ".js")).read_text() for name in SCRIPTS)
    return html.replace("/* styles */", (WEB / "board.css").read_text()).replace(
        "/* scripts */", scripts).encode()


def task_summary(row):
    return {
        "id": row["id"],
        "title": row["title"],
        "state": row["state"],
        "revision": row["revision"],
        "events": [] if row["created"] is None else [{
            "created": row["created"],
            "source": (row["source"] or "")[:100],
            "note": (row["note"] or "")[:140],
        }],
    }


def engine_state(home, now):
    pulse = home / "anchored-verified-native" / "pulse.sqlite"
    if not pulse.is_file():
        return "unknown"
    try:
        with closing(sqlite3.connect(pulse.resolve().as_uri()+"?mode=ro", uri=True, timeout=.1)) as db:
            row = db.execute("SELECT state,at FROM pulse WHERE id=1").fetchone()
    except (OSError, sqlite3.Error):
        return "unknown"
    if not row or row[0] not in ("running", "stopped", "failed"):
        return "unknown"
    if row[0] == "running" and (type(row[1]) is not int or not 0 <= now-row[1] < 120):
        return "stale"
    return row[0]


def overview(company):
    from core import steward, reminders
    import governance
    now = int(time.time())
    engine = engine_state(company.path.parent, now)
    with company.db() as db:
        day, cap, used = company.quota(db)
        tasks = []
        build = None
        for row in db.execute("""
            SELECT t.id,t.title,t.state,t.revision,e.created,e.source,e.note,
                   m.task IS NOT NULL AS mandated,c.build,c.sha
            FROM tasks t LEFT JOIN events e ON e.id=(
                SELECT max(id) FROM events WHERE task=t.id)
            LEFT JOIN mandates m ON m.task=t.id
            LEFT JOIN evidence v ON v.task=t.id AND v.revision=t.revision-1
            LEFT JOIN checks c ON c.task=v.task AND c.revision=v.revision AND c.sha=v.sha
            ORDER BY t.rowid DESC"""):
            item = task_summary(row)
            if row["state"] == "待所有者验收":
                if build is None:
                    build = governance.build_id()
                from core import quality_gate
                same=row["build"] and quality_gate.current(db,row["id"],row["revision"]-1,row["sha"],row["build"],build)
                item["receipt"] = receipt(row["mandated"], build if same else row["build"], build)
            tasks.append(item)
        from core.tracking import present
        tasks = present(db,tasks)
        from staff_tokens import summarize
        calls = db.execute("SELECT role,model,state,input,cached,written,output FROM runs WHERE day=?", (day,)).fetchall()
        waiting = db.execute("""SELECT count(*) FROM resource_requests
            WHERE name='model.dispatch' AND state='waiting' AND deadline>?""", (now,)).fetchone()[0]
        return dict(day=day, cap=cap, used=used, tasks=tasks, policy=power.policy(db),
                     engine=engine, waiting=waiting,steward=reminders.display(company,steward.snapshot(db,actions=True)),
                     staffTokens=summarize(r[1:] for r in calls),
                    participants=len({identity(r["role"]) for r in calls}),
                    pending=sum(r["state"] == "待核对" for r in calls))
