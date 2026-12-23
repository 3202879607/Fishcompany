import json
from core.goal_queue import parse


def jobs(pairs):
    if not isinstance(pairs, list) or not 1 <= len(pairs) <= 8:
        raise ValueError("expected 1 to 8 pairs")
    result = []
    seen = set()
    for pair in pairs:
        if not isinstance(pair, str):
            raise ValueError("expected a string")
        name, sep, proof = pair.partition("=")
        if not sep or name in seen:
            raise ValueError("invalid pair or duplicate goal")
        seen.add(name)
        result.append(parse(json.dumps({"name": name, "proofs": [proof]})))
    return result
