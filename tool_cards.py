def cards(items):
    if not isinstance(items, list):
        raise ValueError("items must be list")
    kinds = ("skill", "plugin", "mcp")
    seen = {}
    out = []
    for item in items:
        if not isinstance(item, dict):
            raise ValueError("item must be dict")
        for key in ("id", "name", "kind", "owner"):
            v = item.get(key)
            if not isinstance(v, str) or not v.strip():
                raise ValueError("invalid " + key)
        kind = item["kind"]
        if kind not in kinds:
            raise ValueError("invalid kind")
        pid = item.get("project_id", "")
        if not isinstance(pid, str):
            raise ValueError("invalid project_id")
        desc = item.get("description", "")
        if not isinstance(desc, str):
            raise ValueError("invalid description")
        status = item.get("status", "")
        if not isinstance(status, str):
            raise ValueError("invalid status")
        roles = item.get("roles", [])
        if not isinstance(roles, list):
            raise ValueError("invalid roles")
        for r in roles:
            if not isinstance(r, str):
                raise ValueError("invalid role")
        roles = sorted(set(roles))
        rec = {
            "id": item["id"],
            "name": item["name"],
            "kind": kind,
            "owner": item["owner"],
            "project_id": pid,
            "roles": roles,
            "description": desc,
            "status": status,
        }
        key = (kind, item["id"])
        if key in seen:
            if seen[key] != rec:
                raise ValueError("conflict")
            continue
        seen[key] = rec
        out.append(rec)
    out.sort(key=lambda r: (r["kind"], r["id"]))
    return out
