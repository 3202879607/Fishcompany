def group_calls(rows):
    groups = {}
    seen = set()
    for row in rows:
        if (type(row) is not dict or any(type(row.get(k)) is not str or not row[k]
                for k in ("id","department","state","model","line","role","task"))
                or "tokens" not in row or row["tokens"] is not None and
                (type(row["tokens"]) is not int or row["tokens"]<0)):
            raise ValueError("调用记录无效")
        key = row["id"]
        if key in seen:
            raise ValueError("重复的id")
        seen.add(key)
        name = row["department"]
        group = groups.setdefault(name, {
            "name": name, "total": 0, "done": 0,
            "unknown": 0, "items": []
        })
        group["total"] += 1
        group["done"] += row["state"] == "已答复"
        group["unknown"] += row["tokens"] is None
        group["items"].append(row)
    return list(groups.values())


def validate_profiles(items, options):
    if type(items) is not list or len(items)>32:
        raise ValueError("预设最多32个")
    result = []
    seen = set()
    fields = ("model", "line", "thinking")
    try:
        for item in items:
            if type(item) is not dict or set(item) != set(fields):
                raise ValueError("预设字段无效")
            key = tuple(item[k] for k in fields)
            if not all(isinstance(v, str) for v in key):
                raise ValueError("预设值必须为字符串")
            model, line, thinking = key
            if (model, line) not in (("gpt", "office"), ("ds", "official")):
                raise ValueError("模型或线路无效")
            levels=options[model][line]
            if type(levels) is not list or thinking not in levels:
                raise ValueError("思考选项无效")
            if key in seen:
                raise ValueError("重复预设")
            seen.add(key)
            result.append(item.copy())
    except (KeyError, TypeError) as exc:
        raise ValueError("预设或选项无效") from exc
    return result
