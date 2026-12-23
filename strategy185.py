def strategy(reasons):
    allowed = {"权限", "预算", "外部等待", "缺材料", "结果不符", "重复", "未分类"}
    if type(reasons) is not list:
        raise ValueError("reasons 必须为 list")
    if any(type(r) is not str or r not in allowed for r in reasons):
        raise ValueError("非法失败原因")
    if not reasons:
        return "start"
    if "权限" in reasons or "预算" in reasons:
        return "halt"
    if reasons[-1] == "外部等待":
        return "wait"
    if reasons[-1] == "缺材料":
        return "supply"
    if reasons.count("结果不符") + reasons.count("重复") >= 2:
        return "change"
    return "compare"
