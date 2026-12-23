"""One explicit, same-day handoff after a verified stage installation."""
from contextlib import nullcontext
from copy import copy
import json
from pathlib import Path

import governance
import power
from core import goal_drive, goal_worker, goals, operations
from core.goal.encoding import encode
from core.goal.relay import action
from core.goal.storage import has_table
from economy import digest
from mode_request import _unique_object

DDL = """CREATE TABLE IF NOT EXISTS goal_relays(
    previous TEXT PRIMARY KEY, child TEXT UNIQUE NOT NULL, seal TEXT UNIQUE NOT NULL,
    plan TEXT NOT NULL, phase TEXT NOT NULL)"""


def transaction(company, db):
    # Nested local operations share one writer. Never run a worker inside it.
    local = copy(company)
    local.db = lambda *args, **kwargs: nullcontext(db)
    return local


def bound(db, principal):
    row = db.execute("SELECT task FROM bindings WHERE session=?", (principal,)).fetchone()
    return row and row[0]


def roadmap(db, task, name):
    row = goal_drive.enrolled(db, task, name)
    if not row or digest(row["plan"]) != row["seal"]:
        raise ValueError("持续计划未确认")
    plan = json.loads(row["plan"])
    view = goals.project(db, task, name)
    governance.allowed(db, task, view["role"])
    if (plan["principal"] != governance.session_id() or view["state"] != "active"
            or view["next"].startswith("只读历史：") or plan["revision"] != view["revision"]
            or plan["epoch"] != view["epoch"] or power.excluded(task)):
        raise ValueError("持续目标、原会话或委托已变")
    return row["seal"], plan, view


def setup(local, db, p):
    child = p["child"]
    if governance.task_row(db, child, 1)["state"] != "进行中" or db.execute(
            "SELECT 1 FROM mandates WHERE task=?", (child,)).fetchone():
        raise ValueError("下一单已有变更")
    governance.bind(local, child)
    local.update(child, 1, "Goal 接续", p["marker"]+" 仅按独立确认契约办理，须另行验收")
    governance.mandate(local, child, 2, p["project"], p["roles"], p["expires"])
    goals.execute(local, "create", child, "delivery", 3, "relay", kind="general",
                  role=p["role"], objective=p["title"], criterion="独立验证、验收和回审",
                  steps=[p["title"]])
    return goal_worker.worker(local, child, "delivery", contract=p["contract"])


def prepare(company, task, name, contract, expires, approve):
    request = contract if isinstance(contract, dict) else json.loads(
        Path(contract).read_text(), object_pairs_hook=_unique_object)
    with company.db(True) as db:
        local = transaction(company, db)
        seal, plan, view = roadmap(db, task, name)
        n = view["recorded"] + 1
        if n >= len(plan["steps"]):
            raise ValueError("没有后续阶段")
        stage = plan["steps"][n]
        previous = db.execute("SELECT child FROM goal_stages191 WHERE seal=? AND stage=?",
                              (seal, n)).fetchone()
        if not previous or bound(db, plan["principal"]) != previous[0]:
            raise ValueError("请绑定当前阶段单")
        prev = previous[0]
        revision, state = db.execute("SELECT revision,state FROM tasks WHERE id=?", (prev,)).fetchone()
        if state != "进行中" or stage["under"] or power.excluded(prev):
            raise ValueError("仅普通进行中阶段可预订")
        if has_table(db, "goal_relays") and db.execute(
                "SELECT 1 FROM goal_relays WHERE previous=?", (prev,)).fetchone():
            raise ValueError("已有接续，请查状态")
        grant = db.execute("SELECT * FROM mandates WHERE task=?", (task,)).fetchone()
        role = view["role"]
        roles = [role, "tester", "review"]
        if (role not in ("backend", "designer", "frontend") or type(request) is not dict
                or request.get("payer") != "项目" or type(request.get("deliverables")) is not dict
                or len(request["deliverables"]) != 1 or not expires
                or expires > grant["expires"] or grant["max_calls"] != -1):
            raise ValueError("须明确单岗项目契约和不超过主单的期限")
        for r in roles:
            governance.allowed(db, task, r)
        reason = goal_drive.blocked(db, task, prev)
        if reason:
            raise ValueError(reason)
        child = goal_drive.next_id(db)
        if power.excluded(child):
            raise ValueError("不可预订专项")
        p = dict(task=task, name=name, drive=seal, version=view["version"], previous=prev,
                 revision=revision, child=child, stage=n+1, title=stage["title"], marker=stage["marker"],
                 project=grant["project"], expires=expires, role=role, roles=",".join(roles),
                 contract=request, day=operations.today())
        db.execute("SAVEPOINT reservation")
        company.create_in(db, child, p["title"], p["marker"]+" "+p["title"]+"；独立委托、验证与双岗验收")
        db.execute("INSERT INTO goal_stages191 VALUES(?,?,?)", (seal, n+1, child))
        db.execute("SAVEPOINT simulate")
        info = setup(local, db, p)
        db.execute("ROLLBACK TO simulate")
        p["worker"] = info["approve"]
        raw = encode(p)
        key = digest(raw)
        if approve is None:
            db.execute("ROLLBACK TO reservation")
            return dict(plan=p, preview=info, approve=key, effect="仅预留单号；本日上阶段验收后独立委托并派工")
        if approve != key:
            raise ValueError("接续预览已变")
        db.execute(DDL)
        db.execute("INSERT INTO goal_relays VALUES(?,?,?,?,'armed')", (prev, child, key, raw))
        company.record(db, prev, "Goal 预订下一阶段", child+" "+key)
        return dict(phase="armed", previous=prev, child=child, seal=key)


def load(db, row):
    if digest(row["plan"]) != row["seal"]:
        raise ValueError("接续记录已变")
    p = json.loads(row["plan"])
    seal, plan, view = roadmap(db, p["task"], p["name"])
    if (seal != p["drive"] or row["child"] != p["child"] or row["previous"] != p["previous"]
            or not db.execute("SELECT 1 FROM goal_stages191 WHERE seal=? AND child=? AND stage=?",
                              (seal, p["child"], p["stage"])).fetchone()):
        raise ValueError("阶段对应关系已变")
    return p, view


def launch(company, key):
    with company.db(True) as db:
        row = db.execute("SELECT * FROM goal_relays WHERE seal=?", (key,)).fetchone()
        if not row:
            raise ValueError("接续号无效")
        p, view = load(db, row)
        prev, child = p["previous"], p["child"]
        existing = db.execute("SELECT * FROM goal_workers196 WHERE task=? AND revision=3",
                              (child,)).fetchone() if has_table(db, "goal_workers196") else None
        step = action(row["phase"], dict(existing) if existing else None, p["worker"])
        if step == "stop":
            return dict(phase="cancelled")
        if bound(db, governance.session_id()) != (prev if step == "advance" else child):
            raise ValueError("原绑定已变")
        if step in ("read", "inspect"):
            return goal_worker.summary(db, existing)
        if p["day"] != operations.today():
            raise ValueError("跨日须重新核对")
        if step == "advance":
            if view["version"] != p["version"] or governance.task_row(
                    db, prev, p["revision"]+2)["state"] != "已验收":
                raise ValueError("原阶段尚未按本版验收")
            local = transaction(company, db)
            governance.bind(local, p["task"])
            result = goal_drive.drive(local, p["task"], p["name"], resume=p["drive"])
            if (result.get("child") != child or result["action"] != "work" or
                    [r["child"] for r in result["advanced"]] != [prev]):
                raise ValueError("前序证据或阶段不符")
            if setup(local, db, p)["approve"] != p["worker"]:
                raise ValueError("执行指纹已变")
            db.execute("UPDATE goal_relays SET phase='ready' WHERE seal=?", (key,))
        goal_drive.check_relay(db, db.execute("SELECT * FROM goal_relays WHERE seal=?", (key,)).fetchone())
    if step == "resume":
        return goal_worker.worker(company, child, "delivery", resume=p["worker"])
    return goal_worker.worker(company, child, "delivery", contract=p["contract"], approve=p["worker"])


def relay(company, task, name, contract=None, expires=None, approve=None, status=False,
          cancel=None, resume=None):
    if sum([contract is not None, status, cancel is not None, resume is not None]) != 1:
        raise ValueError("请选择一种接续操作")
    if contract is not None:
        return prepare(company, task, name, contract, expires, approve)
    if approve or expires:
        raise ValueError("仅预订接受确认和期限")
    with company.db(cancel is not None) as db:
        seal, _, _ = roadmap(db, task, name)
        rows = db.execute("""SELECT r.* FROM goal_relays r JOIN goal_stages191 s
            ON s.child=r.previous WHERE s.seal=? ORDER BY s.stage""", (seal,)).fetchall() if has_table(db,"goal_relays") else []
        if status:
            return [{k:r[k] for k in ("previous","child","seal","phase")} for r in rows]
        row = next((r for r in rows if r["seal"] == (cancel or resume)), None)
        if not row:
            raise ValueError("接续号无效")
        if cancel:
            db.execute("UPDATE goal_relays SET phase='cancelled' WHERE seal=?", (cancel,))
            return dict(phase="cancelled", child=row["child"])
    return launch(company, resume)


def after_submit(company, previous):
    with company.db() as db:
        if not has_table(db, "goal_stages191"):
            return
        row = db.execute("SELECT seal,phase FROM goal_relays WHERE previous=?",
                         (previous,)).fetchone() if has_table(db,"goal_relays") else None
        if not row:
            stage = db.execute("""SELECT d.task,d.name,s.stage,d.plan FROM goal_stages191 s
                JOIN goal_drives191 d USING(seal) WHERE s.child=?""",(previous,)).fetchone()
            if stage and stage["stage"] < len(json.loads(stage["plan"])["steps"]):
                return dict(state="hold",task=stage["task"],name=stage["name"],
                            reason="下一阶段未预订，未自动派工",next="绑定主单按原 drive 摘要续办")
            return
        if row["phase"]=="cancelled":
            return
    if row:
        return launch(company, row[0])
