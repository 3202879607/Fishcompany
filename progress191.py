def decide(state, child, verified, blocked):
    if type(state) is not str or state not in ("active", "paused", "stopped", "review"):
        raise ValueError("invalid state")
    if type(child) is not str or child not in ("missing", "open", "accepted", "other"):
        raise ValueError("invalid child")
    if type(verified) is not bool or type(blocked) is not bool:
        raise ValueError("invalid boolean")
    if state != "active" or blocked:
        return "hold"
    if verified and child != "accepted":
        return "hold"
    if child == "missing":
        return "open"
    if child == "open":
        return "work"
    if child == "accepted" and verified:
        return "advance"
    return "hold"
