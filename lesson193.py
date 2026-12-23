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
