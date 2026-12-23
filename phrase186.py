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
