from math import ceil, isfinite


def windows(data, now):
    if type(data) is not dict or type(now) is not int or now < 0:
        raise ValueError
    mapping = data.get("rateLimitsByLimitId")
    if mapping is not None and type(mapping) is not dict:
        raise ValueError
    limit = mapping.get("codex") if mapping else data.get("rateLimits")
    if type(limit) is not dict:
        raise ValueError
    limit_id = limit.get("limitId")
    if limit_id is not None and (type(limit_id) is not str or limit_id != "codex"):
        raise ValueError
    result = {}
    for key in ("primary", "secondary"):
        window = limit.get(key)
        if window is None:
            continue
        if type(window) is not dict:
            raise ValueError
        mins = window.get("windowDurationMins")
        used = window.get("usedPercent")
        reset = window.get("resetsAt")
        if type(mins) is not int or mins not in (300, 10080) or mins in result:
            raise ValueError
        if type(used) not in (int, float) or not 0 <= used <= 100 or not isfinite(used):
            raise ValueError
        if type(reset) is not int or reset <= now:
            raise ValueError
        result[mins] = (100 - ceil(used), reset)
    if not result:
        raise ValueError
    return result
