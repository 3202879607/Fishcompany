def choose(current, levels, threshold=5):
    if current not in ("A", "B") or type(levels) is not dict:
        return "unknown"
    if levels.keys() != {"A", "B"}:
        return "unknown"
    for value in levels.values():
        if value is not None and (type(value) is not int or not 0 <= value <= 100):
            return "unknown"
    if levels[current] is None:
        return "unknown"
    if levels[current] > threshold:
        return current
    other = "B" if current == "A" else "A"
    if levels[other] is None:
        return "unknown"
    return other if levels[other] > threshold else "pause"


def room(limit, spent, held, need):
    if any(type(x) is not int or x < 0 for x in (limit, spent, held, need)):
        return False
    return spent + held + need <= limit
