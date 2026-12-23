def decide(state, index, retries, ready):
    if type(state) is not str or state not in ("active", "paused", "stopped", "review"):
        raise ValueError("invalid state")
    if type(index) is not int or not 0 <= index <= 4:
        raise ValueError("invalid index")
    if (index == 4) != (state == "review"):
        raise ValueError("invalid state and index combination")
    if type(retries) is not int or retries < 0:
        raise ValueError("invalid retries")
    if type(ready) is not bool:
        raise ValueError("invalid ready")
    if state != "active":
        return "hold"
    if ready:
        return "record"
    if retries >= 2:
        return "judge"
    if index == 0:
        return "guide"
    if index == 2:
        return "exam"
    return "wait"


def advice(text):
    if type(text) is str and text in ("revise", "wait", "escalate"):
        return text
    return "hold"


def parse(text, roles):
    if type(text) is not str or not 1 <= len(text) <= 320 or not text.isprintable():
        raise ValueError
    text = text.strip()
    if text.startswith("让"):
        text = text[1:].lstrip()
    matches = [name for name in roles if text.startswith(name)]
    if len(matches) != 1:
        raise ValueError
    name = matches[0]
    rest = text[len(name):]
    if rest.count("，验收：") != 1:
        raise ValueError
    goal, criteria = map(str.strip, rest.split("，验收："))
    if not goal or not criteria:
        raise ValueError
    kind = "learn" if goal.startswith(("学习", "学会")) else "general"
    return roles[name], kind, goal, criteria
