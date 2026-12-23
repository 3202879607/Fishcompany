def transition(state, action):
    transitions = {
        ("registered", "activate"): "active",
        ("active", "freeze"): "frozen",
        ("frozen", "activate"): "active",
        ("registered", "retire"): "retired",
        ("frozen", "retire"): "retired",
    }
    if type(state) is not str or type(action) is not str:
        raise ValueError
    if (state, action) not in transitions:
        raise ValueError
    return transitions[state, action]


def permitted(state, owner, actor, grants, operation):
    if type(state) is not str or state not in (
        "registered", "active", "frozen", "retired"
    ):
        raise ValueError
    if type(operation) is not str or operation not in ("manage", "lease"):
        raise ValueError
    if type(grants) is not set:
        raise ValueError

    for identity in (owner, actor, *grants):
        if type(identity) is not tuple or len(identity) != 2:
            raise ValueError
        for value in identity:
            if type(value) is not str or not value or value != value.strip():
                raise ValueError

    if operation == "manage":
        return owner == actor and state != "retired"
    return state == "active" and (actor == owner or actor in grants)
