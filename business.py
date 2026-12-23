"""Read-only imports. A generation is a snapshot, never a source of execution rights."""
from datetime import date
import json
import re
from urllib.parse import urlsplit

from economy import digest
from tool_cards import cards


SCHEMA = """
CREATE TABLE IF NOT EXISTS editions(
    sha TEXT PRIMARY KEY, payload TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS imports(
    id INTEGER PRIMARY KEY, sha TEXT UNIQUE NOT NULL REFERENCES editions,
    previous INTEGER REFERENCES imports, imported TEXT DEFAULT (datetime('now','localtime')));
CREATE TABLE IF NOT EXISTS switches(
    id INTEGER PRIMARY KEY, active INTEGER REFERENCES imports, action TEXT NOT NULL,
    happened TEXT DEFAULT (datetime('now','localtime')));
"""


def encode(data):
    return json.dumps(data,ensure_ascii=False,sort_keys=True,separators=(",",":"))


def snapshot(db):
    row = db.execute("""SELECT i.id,i.sha,e.payload FROM switches s
        LEFT JOIN imports i ON i.id=s.active LEFT JOIN editions e ON i.sha=e.sha
        ORDER BY s.id DESC LIMIT 1""").fetchone()
    if not row or not row[0]:
        return None,{}
    if digest(row[2]) != row[1]:
        raise ValueError("快照校验失败")
    return row[0],json.loads(row[2])


def describe(data):
    reports = data.get("reports",{})
    return dict(projects=len(data.get("projects",[])), days=len(reports),
                items=sum(len(row["items"]) for row in reports.values()),
                courses=len(data.get("courses",[])))


def library(company):
    with company.db() as db:
        active,data = snapshot(db)
        history = [dict(row) for row in db.execute("SELECT * FROM switches ORDER BY id DESC")]
    data.update(reports={},courses=[],tools=[],projects=[])
    from pathlib import Path
    for key,(title,roles) in {'project-delivery': ('项目交付', ['planner']), 'frontend-delivery': ('前端交付', ['frontend']), 'backend-reliability': ('后端可靠性', ['backend']), 'product-design': ('产品设计', ['designer']), 'product-teardown': ('产品拆解', ['designer', 'frontend', 'backend']), 'role-learning': ('岗位学习', ['knowledge'])}.items():
        path=Path(__file__).parent/"skills"/key/"SKILL.md"
        data["tools"].append(dict(id=key,name=title,kind="skill",roles=roles,owner=roles[0],project_id="",description="skills/"+key+"/SKILL.md",status="已登记" if path.is_file() else "缺文件"))
    references={}
    for report in data.get("reports",{}).values():
        for entry in report["items"]:
            references.setdefault(entry["url"],[]).append(entry["id"])
    for row in data.get("courses",[]):
        row["reports"]=references.get(row["url"],[])
    return dict(active=active,history=history,counts=describe(data),**data)
