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
