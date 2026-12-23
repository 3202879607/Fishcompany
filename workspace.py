"""Read models. A historical skill association never grants tool access."""
import json
from pathlib import Path

from economy import ROLES
from staff_metrics import summarize
from employee_view import identity,owner
from staff_section import section


def employees(tasks, fields):
    people = {}

    def add(key, name, duty, role):
        people[key] = dict(id=key, name=name, duty=duty, role=role, section=section(key),
                           tasks=[], rows=[], deliveries=[])

    add("planner", "项目鱼", "统筹交付、专业架构、合并与复核", "项目鱼")
    for key, (name, duty) in ROLES.items():
        add(key, name, duty, name)
    for task in tasks:
        people["planner"]["tasks"].append(task["id"])
        if any(e.get("source","").startswith("勤务鱼:") for e in task.get("events",[])):
            people["service"]["tasks"].append(task["id"])
        seats = {m["run"]:owner(s["field"],m["seat"])
                 for s in task["squads"] for m in s["members"]}
        for squad in task["squads"]:
            if not squad["verdict"] or len(squad["files"]) != 2:
                continue
            for seat, name in zip(("implement", "test"), squad["files"]):
                people[owner(squad["field"],seat)]["deliveries"].append(
                    dict(task=task["id"], file=name, round=squad["round"]))
        for run in task["runs"]:
            key = seats.get(run["id"],identity(run["role"]))
            person = people[key]
            run["employee"] = key
            if task["id"] not in person["tasks"]:
                person["tasks"].append(task["id"])
            person["rows"].append(dict(run, task=task["id"]))
    for person in people.values():
        rows = person.pop("rows")
        person["stats"] = summarize(rows)
        person["stats"]["tasks"] = len(person["tasks"])
        person["accepted"] = sum(t["state"]=="已验收" and t["id"] in person["tasks"] for t in tasks)
    return list(people.values())


def aliases(fields):
    return {f"{key}.{step}":identity(f"{key}.{step}") for key in fields for step in ("implement","test")}


def catalog(library):
    icons = {}
    by_id = {p["id"]:p for p in library.get("projects", [])}
    groups = {key:group for group, keys in {}.items() for key in keys.split()}
    native = {"capabilities":"tools"}
    entries = []
    for key in dict.fromkeys([*groups, *by_id]):
        if key not in by_id:
            continue
        app = icons.get(key, {})
        entries.append(dict(id=key, name=app.get("name", by_id[key]["title"]),
                            icon=app.get("icon", "M3 5h7l2 2h9v12H3z"),
                            group=groups.get(key,"其他"), page=native.get(key),
                            action=app.get("action","查阅业务登记信息")))
    return entries
