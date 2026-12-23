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
