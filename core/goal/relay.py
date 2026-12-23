import re


def action(phase, worker, expected):
    if type(expected) is not str or not re.fullmatch(r"[0-9a-f]{64}", expected):
        raise ValueError
    if type(phase) is not str or phase not in ("armed", "ready", "cancelled"):
        raise ValueError
    if worker is not None and (
        not isinstance(worker, dict) or not {"seal", "state"} <= worker.keys()
    ):
        raise ValueError
    if phase == "cancelled":
        return "stop"
    if phase == "armed":
        if worker is not None:
            raise ValueError
        return "advance"
    if worker is None:
        return "start"
    if type(worker["seal"]) is not str or worker["seal"] != expected:
        raise ValueError
    state = worker["state"]
    actions = {"queued": "resume", "running": "inspect", "review": "read", "blocked": "read"}
    if type(state) is not str or state not in actions:
        raise ValueError
    return actions[state]
