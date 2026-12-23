import json
import re


def _unique_object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("Invalid request")
        result[key] = value
    return result


def decode(body,*,departments=False):
    if type(body) is not bytes or not 1 <= len(body) <= (1024 if departments else 512):
        raise ValueError("Invalid request")

    try:
        data = json.loads(
            body.decode("utf-8", errors="strict"),
            object_pairs_hook=_unique_object,
        )
    except ValueError:
        raise ValueError("Invalid request") from None

    key="departments" if departments else "mode"
    if type(data) is not dict or set(data) != {key, "version", "confirmed"}:
        raise ValueError("Invalid request")

    mode = data[key]
    version = data["version"]

    if departments:
        from dept_rules import validate
        validate(mode)
    elif mode not in ("performance", "balanced", "economy"):
        raise ValueError("Invalid request")
    if type(version) is not str or not re.fullmatch(r"[0-9a-f]{64}", version):
        raise ValueError("Invalid request")
    if data["confirmed"] is not True:
        raise ValueError("Invalid request")

    return mode, version
