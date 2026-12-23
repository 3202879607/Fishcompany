def summarize(rows):
    seen = {}
    for row in rows:
        rid = row.get("id")
        if isinstance(rid, bool) or not isinstance(rid, int) or rid <= 0:
            raise ValueError("invalid id")
        vals = []
        for k in ("input", "cached", "written", "output"):
            v = row.get(k)
            if v is None:
                vals.append(None)
            elif isinstance(v, bool) or not isinstance(v, int) or v < 0:
                raise ValueError("invalid metric")
            else:
                vals.append(v)
        key = (row.get("task"), row.get("state"), *vals)
        if rid in seen:
            if seen[rid] != key:
                raise ValueError("conflicting id")
        else:
            seen[rid] = key
    tasks = set()
    answers = 0
    tokens = 0
    inputs = 0
    outputs = 0
    unknown = 0
    complete = 0
    for task, state, i, c, w, o in seen.values():
        tasks.add(task)
        if state == "已答复":
            answers += 1
        if None in (i, c, w, o):
            unknown += 1
        else:
            complete += 1
            tokens += i + c + w + o
            inputs += i + c + w
            outputs += o
    return {
        "tasks": len(tasks),
        "runs": len(seen),
        "answers": answers,
        "tokens": tokens if complete else None,
        "unknown": unknown,
        "inputs": inputs if complete else None,
        "outputs": outputs if complete else None,
    }
