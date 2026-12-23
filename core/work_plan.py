"""Advisory view of a task. No dispatch, reservation or inference calls."""
import fishcore
import power
import re
from core.routing import classify
from duty_catalog import PEOPLE


def suggest(db, task, day, sheets):
    text = task["title"] + "\n" + task["scope"]
    path, business = classify(text)
    active = [s for s in task["squads"] if s["revision"] == task["revision"]]
    if path in ("例行业务","待确认") and (active or any(
            word in text for word in ("施工", "实施", "重构", "建设", "上线", "改版"))):
        path = "正式项目"
    if any(word in text for word in ("对外", "外发", "长期服务", "自动运行", "每日", "定期")):
        path = "正式项目"
    elif any(word in text for word in ("开发", "新增", "改造", "接口")):
        path = "正式项目"
    elif path == "待确认" and any(word in text for word in ("前端", "后端", "施工", "实现")):
        path = "正式项目"

    blocks, steps = [], []
    plan = dict(path=path, business=business, delivery="待确认", blocks=blocks,
                steps=steps, can_dispatch=False)
    if any(r["state"] in ("待核对", "已派发") for r in task["runs"]):
        blocks.append("原请求在途或待核对，查原回执，禁止重发")
    if task["state"]=="待质量复验":
        plan.update(path="原单查阅",delivery="质量部补验")
        steps.extend(["测试鱼："+task.get("qualityReason","核对原始证据"),"评审鱼：独立回审补验证据"])
        return plan
    if task["state"] != "进行中":
        blocks.append(task["state"] + " · 仅查原记录，不重新派工")
        plan["path"] = "原单查阅"
        return plan
    if task["id"] in power.SPECIAL or task["id"] == "F99":
        plan["path"] = "独立专项"
        blocks.append("按专项原授权核对，普通职责不适用")
        return plan
    grant=task["mandate"]
    if grant and set(grant["roles"].split(","))=={"service"}:
        plan.update(path="标准勤务",delivery=PEOPLE["service"])
        if grant["paused"] or grant["expires"]<day:
            blocks.append("勤务授权暂停或过期")
        steps.extend(["勤务鱼 · 本机清单、打包与核验，执行前核对指纹",
                      "复杂事务仅授权后咨询官方 DeepSeek Max；受阻停办，上报项目鱼 GPT-6.3"])
        if "上传" in text:
            steps.append("所有者明确交办后，项目鱼核对上海或首尔目标和包摘要，仅新增并核验回执")
        if any(k in text for k in ("外发","删除","覆盖","发布","重启")):
            blocks.append("高风险操作须另批，禁止凭普通勤务授权执行")
        return plan
    if re.search(r"(?:不需要|不用|禁止|不要|无需|暂不|不再|不)[^，。；\n]{0,4}(?:发布|外发|开发|复用|定时|网页|客户)", text):
        plan.update(path="待确认", business="待确认")
        blocks.append("发现否定条件，请核对排除范围")
        return plan
    if business == "待确认":
        blocks.append("请核对业务归属")
    if path == "待确认":
        blocks.append("请明确交付物、受众及使用期限")
        return plan
    if path == "例行业务":
        plan["delivery"] = business
        steps.append("先查已有结果或模板，复核日期、版本和使用许可")
        return plan

    plan["delivery"] = "项目鱼"
    if path == "正式项目":
        blocks.append("核对项目范围、维护人和授权；新增排程或外发须另批")
    else:
        steps.append("先查模板；仅需新开发时按以下分工，临时职责须显式指定")
    grant = task["mandate"]
    if not grant or grant["paused"] or grant["expires"] < day:
        blocks.append("授权缺失、暂停或过期")
        return plan
    roles = set(grant["roles"].split(","))
    if active:
        blocks.append("本版已有岗位流程，先查进度与产物，勿重复派发")
    limits = {reason for row in task.get("dispatch", []) for step in row["steps"]
              for reason in step["reasons"] if reason in ("公司日余量不足","项目次数不足","在途或待核","他组已预约")}
    blocks.extend(sorted(limits))
    if not {"tester", "review"} <= roles:
        blocks.append("质量岗位授权不完整")
    mode = task["mode"]
    if mode not in sheets:
        sheet = fishcore.sheet(db, mode)
        sheets[mode] = {r["id"]: r for r in sheet["base"]}
    candidates = []
    for role, hints in (("designer", ("设计", "网页", "样稿", "页面")),
                        ("backend", ("接口", "后端", "数据库", "服务端")),
                        ("frontend", ("网页", "前端", "页面", "工作台"))):
        if any(h in text for h in hints) or any(s["field"] == role for s in active):
            candidates.append(role)
    if not candidates:
        blocks.append("需明确专业交付物，暂不匹配执行职责")
        return plan
    from core.assignment import stages
    plan["schedule"] = stages(task, candidates)
    for role in candidates:
        name = PEOPLE[role]
        if role not in roles:
            blocks.append(name + "未获本单授权")
            continue
        other = path == "临时协作" and role in fishcore.REPORT_ROLES
        for step in (("other",) if other else ("implement", "selfcheck")):
            key = role + "." + step
            override = fishcore.override(db, task["id"], mode, role, step)
            row = override or sheets[mode][key]
            if not row["enabled"]:
                blocks.append(key + " 已停用")
                continue
            model = {"gpt": "GPT-6.3", "ds": "DeepSeek Flash"}[row["model"]]
            label = {"other":"其他（实现与自查）","implement":"实现","selfcheck":"自查"}[step]
            steps.append(f"{name} · {label} · {model} / {row['thinking']} / {row['line']}")
    steps.append("专业架构、独测、整体验收与回审 · GPT-6.3；质量部终验，发布另由所有者决定")
    return plan
