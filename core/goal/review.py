def methods(report):
    if type(report) is not str or not report.strip():
        raise ValueError
    rules = (
        ("并发", "一次", "race"),
        ("崩溃", "回滚", "rollback"),
        ("原号", "迟到", "late"),
        ("预算", "拒绝", "budget"),
    )
    return tuple(code for a, b, code in rules if a in report and b in report)


def counts(total, children):
    if type(total) is not int or not 1 <= total <= 32:
        raise ValueError
    if type(children) is not list or len(children) > total:
        raise ValueError
    if any(type(child) is not str or not child.strip() for child in children):
        raise ValueError
    received = len(children)
    if len(set(children)) != received:
        raise ValueError
    return received, total - received


def ready(state, remaining):
    if type(state) is not str or state not in ("active", "paused", "stopped", "review"):
        raise ValueError("invalid state")
    if type(remaining) is not int or not 0 <= remaining <= 32:
        raise ValueError("invalid remaining")
    return state == "review" and remaining == 0
