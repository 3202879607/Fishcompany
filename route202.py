def choose(state, strategy, pending, answered):
    if type(state) is not str or state not in ("active", "paused", "stopped", "review"):
        raise ValueError("invalid state")
    if type(strategy) is not str or strategy not in ("start", "compare", "change", "wait", "supply", "halt", "hold"):
        raise ValueError("invalid strategy")
    if type(pending) is not bool or type(answered) is not bool:
        raise ValueError("invalid flags")
    if pending:
        return "reconcile"
    if state != "active":
        return state
    if strategy in ("halt", "hold"):
        return "hold"
    if answered:
        return "inspect"
    return strategy
