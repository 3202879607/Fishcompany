"""Rebuild local goal memory from the one authoritative event stream."""
from core.goal.feedback import strategy

HINTS={
    "start":"按原步骤推进",
    "compare":"先对照失败样例，复现差异后再练习",
    "change":"改用不同方法，保留原基线和否决条件",
    "wait":"等外部条件满足，先查原回执",
    "supply":"补齐缺失材料及可核对出处",
    "halt":"先复核权限或预算，不自动派发",
}


def reason(note):
    return next((key for key in ("权限","预算","外部等待","缺材料","结果不符","重复")
                 if key in note),"未分类")


def recall(view):
    stages=[]
    failures=[]
    first=None
    last=None
    for item in view["history"]:
        if item["action"]=="retry":
            failures.append(reason(item["note"]))
            first=first or item["utc"]
            last=item["utc"]
        elif item["action"]=="record":
            stages.append(dict(step=view["steps"][len(stages)],failures=failures,
                               proof=item["proof"],utc=item["utc"],note=item["note"],
                               strategy=strategy(failures)))
            failures=[]
            first=last=None
    choice=strategy(failures)
    # Keep the original baseline visible after a change in method, even after
    # the step has advanced. Never infer that a recorded approach was effective.
    comparisons=[s["step"] for s in stages if s["strategy"]=="change"]
    active=view["state"]=="active" and not view["next"].startswith("只读历史：")
    return dict(task=view["task"],name=view["name"],version=view["version"],state=view["state"],
                revisit=comparisons,
                steps=stages,current=view["current"],failures=failures,first_failure=first,
                last_failure=last,strategy=choice if active else "hold",
                next=HINTS[choice] if active and failures else view["next"])


def guide(view):
    # No notes, prior answers or identifiers enter the prompt.
    choice=recall(view)["strategy"]
    return HINTS[choice]+"。" if choice in ("change","compare","supply") else ""
