"""Planning only. No task text or caller-supplied labels enter a model request."""
import json
import power
from core.schedule import ready
from duty_catalog import PEOPLE


def labels(text):
    return [tag for tag, words in {
        "layout": ("排版", "设计", "样稿", "界面"),
        "page": ("网页", "页面", "前端", "工作台"),
        "data": ("接口", "后端", "数据库", "服务端"),
        "report": ("报告", "报表", "摘要"),
    }.items() if any(word in text for word in words)]


def packet(db, task):
    if task["id"] in power.SPECIAL or task["id"] == "F99":
        raise ValueError("专项不可咨询普通职责")
    tags = labels(task["title"] + "\n" + task["scope"])
    roles = db.execute("SELECT roles FROM mandates WHERE task=?", (task["id"],)).fetchone()[0].split(",")
    import squads
    import fishcore
    mode = squads.current_mode(db,task["id"])
    options = [r for r in ("designer","frontend","backend") if r in roles
               and all((fishcore.override(db,task["id"],mode,r,k) or {"enabled":True})["enabled"]
                       for k in ("implement","selfcheck"))]
    if not tags or len(options) < 2:
        raise ValueError("无可脱敏标签或无需多岗比较")
    return json.dumps(dict(tags=tags, candidates=options), sort_keys=True)


def answer(body, raw):
    if isinstance(raw, str) and raw.strip() in json.loads(body)["candidates"]:
        return raw.strip()
    return None


def consult(company, task, approve=None, transport=None):
    result = company.ask(task, "coordinator", "", coordination_risk="routine",
                         maximum=True, duty_advice=True, approve=approve, transport=transport)
    if "preview" in result:
        return result
    with company.db() as db:
        body, epoch = db.execute("SELECT baseline,epoch FROM coordination_samples WHERE run=?",
                                 (result["id"],)).fetchone()
        from core.coordination import policy
        current = db.execute("SELECT revision,state FROM tasks WHERE id=?", (task,)).fetchone()
        valid = (tuple(current) == (result["revision"], "进行中") and result["state"] == "已答复"
                 and policy(db) == dict(enabled=True, epoch=epoch))
    role = answer(body, result["answer"]) if valid else None
    return dict(run=result["id"], candidate=role, can_dispatch=False,
                next="项目鱼复核" if role else "鱼小小请示所有者")


def stages(task, roles):
    """Logical readiness only. Only a signed latest round counts as integrated."""
    graph, done = {}, set()
    for role in roles:
        graph[role] = [r for r in ("designer","backend") if r in roles] if role == "frontend" else []
        latest = next((s for s in task["squads"] if s["revision"] == task["revision"]
                       and s["field"] == role), None)
        if latest and latest["verdict"]:
            done.add(role)
    graph["tester"] = list(roles)
    graph["review"] = ["tester"]
    # A historical sign-off may predate a newly detected prerequisite.
    try:
        queue = ready(graph, done)
    except ValueError:
        return dict(graph=graph, ready=[], conflict=True)
    return dict(graph=graph, ready=queue, conflict=False)


def enrich(tasks, policy):
    counts = {}
    for t in tasks:
        if t["id"] in power.SPECIAL or t["id"] == "F99":
            continue
        tags = labels(t["title"] + "\n" + t["scope"])
        if "report" in tags and t["plan"]["business"] != "待确认":
            key = t["plan"]["business"]
            counts[key] = counts.get(key, 0) + 1
    for t in tasks:
        p = t["plan"]
        if p["path"] in ("独立专项","原单查阅"):
            continue
        advice = next((r for r in t["runs"] if r["revision"] == t["revision"]
                       and "candidates" in r.get("baseline", {})), None)
        if advice:
            valid = (advice["state"] == "已答复" and policy["enabled"]
                     and advice["advice_epoch"] == policy["epoch"])
            role = answer(json.dumps(advice["baseline"]),advice["answer"]) if valid else None
            if role:
                p["steps"].append(f"Max 首岗建议：{PEOPLE[role]} · 仅供项目鱼复核")
            else:
                p["blocks"].append("职责咨询无有效结论，请鱼小小核对原回执或请示")
        if p["path"] == "待确认" or p["business"] == "待确认":
            p["steps"].append("鱼小小待请示：请确认业务归属或交付范围")
        if "report" in labels(t["title"] + "\n" + t["scope"]):
            count = counts.get(p["business"], 0)
            p["steps"].append("可查本机模板 report.v1 · 仅限已核准的内部摘要")
            if count >= 2:
                p["steps"].append(f"同一业务有 {count} 项报告需求，建议评估标准服务；不自动订阅")
        schedule = p.get("schedule")
        if not schedule:
            continue
        if schedule["conflict"]:
            p["blocks"].append("已有签署与当前依赖不一致，先核对版本")
        else:
            names = "、".join(PEOPLE[r] for r in schedule["ready"])
            p["steps"].append("依赖顺序建议（仍须核权）：先核对" + names + "的进度")
            for role, deps in schedule["graph"].items():
                if deps:
                    name = "测试鱼整体验收" if role == "tester" else PEOPLE[role]
                    p["steps"].append(name + "的前置：" + "、".join(PEOPLE[r] for r in deps))
