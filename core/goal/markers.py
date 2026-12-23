def matches(report, stage, scope):
    if not all(isinstance(s, str) and s.strip() for s in (report, stage, scope)):
        return False
    if stage in report.split():
        return True
    _, _, line = report.partition("\n")
    text = line.removeprefix("项目鱼说明：")
    return bool(text != line and scope.startswith(stage + " ")
                and text.startswith(stage) and text.split()[:1] == [stage])
