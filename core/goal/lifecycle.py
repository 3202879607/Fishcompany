def advance(state, index, total, event):
    if type(state) is not str or type(event) is not str:
        raise ValueError
    if type(index) is not int or type(total) is not int:
        raise ValueError
    if not 0 <= index < total <= 32:
        raise ValueError
    if state == "active":
        if event == "record":
            index += 1
            return ("review" if index == total else "active"), index
        if event == "retry":
            return state, index
        if event == "pause":
            return "paused", index
    if state == "paused" and event == "resume":
        return "active", index
    if state in ("active", "paused") and event == "stop":
        return "stopped", index
    raise ValueError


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
