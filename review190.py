def ready(state, remaining):
    if type(state) is not str or state not in ("active", "paused", "stopped", "review"):
        raise ValueError("invalid state")
    if type(remaining) is not int or not 0 <= remaining <= 32:
        raise ValueError("invalid remaining")
    return state == "review" and remaining == 0
