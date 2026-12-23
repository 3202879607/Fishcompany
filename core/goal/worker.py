def decide(now, due, deadline, state):
    if any(type(x) is not int or x < 0 for x in (now, due, deadline)):
        raise ValueError
    if due >= deadline:
        raise ValueError
    if type(state) is not str or state not in ("queued", "running", "review", "blocked"):
        raise ValueError
    if state in ("review", "blocked"):
        return state
    if now >= deadline:
        return "blocked"
    return "wait" if now < due else "claim"


def advice(state, states):
    if type(state) is not str or state not in ("queued", "running", "review", "blocked"):
        raise ValueError
    if type(states) is not list or len(states) > 4:
        raise ValueError
    if any(type(item) is not str or not item.strip() for item in states):
        raise ValueError
    if any(item != "已答复" for item in states):
        return "check"
    if state == "blocked":
        return "check"
    if state == "review":
        return "inspect" if len(states) == 4 else "check"
    if state == "queued" and not states:
        return "wait"
    return "observe"
