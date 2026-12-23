def route(state, risk, blocked, busy):
    if (type(state) is not str
            or state not in ("进行中", "待所有者验收", "待质量复验", "已验收")
            or type(risk) is not str
            or risk not in ("routine", "technical", "critical")
            or type(blocked) is not bool
            or type(busy) is not bool):
        raise ValueError
    if state == "已验收":
        return "完成"
    if state == "待质量复验":
        return "质量部"
    if state == "待所有者验收":
        return "所有者"
    if busy:
        return "核对在途"
    if blocked:
        return "核对授权"
    if risk == "critical":
        return "所有者"
    if risk == "technical":
        return "项目鱼"
    return "常规"
