import hashlib, json

def stamp(group_id, plan_digest, members):
    if type(group_id) is not int or group_id <= 0:
        raise ValueError
    if type(plan_digest) is not str or len(plan_digest) != 64 or any(c not in "0123456789abcdef" for c in plan_digest):
        raise ValueError
    if type(members) is not list or len(members) != 2:
        raise ValueError
    seats = {}
    for m in members:
        if type(m) is not dict or set(m.keys()) != {"seat", "run", "artifact"}:
            raise ValueError
        seat, run, artifact = m["seat"], m["run"], m["artifact"]
        if type(seat) is not str or seat not in ("implement", "test"):
            raise ValueError
        if type(run) is not int or run <= 0:
            raise ValueError
        if type(artifact) is not str or not artifact.strip():
            raise ValueError
        if seat in seats:
            raise ValueError
        seats[seat] = (run, artifact)
    if seats["implement"][0] == seats["test"][0]:
        raise ValueError
    payload = {
        "group_id": group_id,
        "plan_digest": plan_digest,
        "members": [
            {"seat": s, "run": seats[s][0], "artifact": seats[s][1]}
            for s in ("implement", "test")
        ],
    }
    data = json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8")
    return hashlib.sha256(data).hexdigest()
