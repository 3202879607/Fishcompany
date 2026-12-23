def closed(state, verified):
    if type(state) is not str or state not in ("active", "paused", "stopped", "review"):
        raise ValueError
    if type(verified) is not bool:
        raise ValueError
    if not verified:
        return "reconcile"
    if state == "review":
        return "task_accepted"
    return "history"
