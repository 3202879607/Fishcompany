def aggregate(rows):
    if type(rows) is not list:
        raise ValueError("rows must be a list")

    seen_runs = set()
    result = {}

    for row in rows:
        if type(row) is not tuple or len(row) != 3:
            raise ValueError("each row must be a tuple of length 3")

        run, model, counts = row

        if type(run) is not int or run <= 0 or run in seen_runs:
            raise ValueError("run must be a unique positive integer")
        seen_runs.add(run)

        if type(model) is not str or not model or model != model.strip():
            raise ValueError("invalid model")

        if type(counts) is not tuple or len(counts) != 4:
            raise ValueError("counts must be a tuple of length 4")

        for count in counts:
            if count is not None and (type(count) is not int or count < 0):
                raise ValueError("invalid token count")

        if model not in result:
            result[model] = {"calls": 0, "unknown": 0, "tokens": None}

        totals = result[model]
        totals["calls"] += 1

        if any(count is None for count in counts):
            totals["unknown"] += 1
            continue

        if totals["tokens"] is None:
            totals["tokens"] = [0, 0, 0, 0]

        for index, count in enumerate(counts):
            totals["tokens"][index] += count

    return result
