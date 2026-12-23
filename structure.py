"""Read-only business boundaries. References never confer access or writer ownership."""
from resource_index import index


def build(apps, estate, tools, batch):
    modules = {a["id"]: a for a in estate["abilities"]}
    visible = {a["id"]: a for a in apps}
    ids = list(dict.fromkeys([*visible, *modules]))
    databases = {d["id"]: d for d in estate["databases"]}
    assets = {a["id"]: a for a in estate["assets"]}
    links = []
    outside = {}
    for db in databases.values():
        for owner in db["projects"]:
            if owner in ids:
                links.append([owner, db["id"]])
            else:
                outside.setdefault(owner, []).append(db["id"])
    refs = index(ids, links) if ids else {}
    assigned = {key: [] for key in ids}
    pending = []
    for tool in tools:
        assigned.get(tool.get("project_id"), pending).append(
            {"kind": tool["kind"], "id": tool["id"], "name": tool["name"]})
    rows = []
    for key in ids:
        app = visible.get(key, {})
        module = modules.get(key, {})
        dbs = [databases[k] for k in refs[key]]
        rows.append(dict(id=key, name=app.get("name") or module["name"],
                         group=app.get("group", "待核业务"), source=module.get("source"),
                         page=app.get("page"), target=app.get("target"),
                         adapter="native" if app.get("page") else "platform" if app else "pending",
                         databases=refs[key], tables=sum(len(d["tables"]) for d in dbs),
                         storage=sorted({d["storage"] for d in dbs}),
                         shared=[d["id"] for d in dbs if len(d["projects"])>1],
                         tools=assigned[key], pending=module.get("pending")))
    return dict(version=1, batch=batch, generation=estate["generation"], modules=rows,
                external=outside, unassigned=pending,
                assets=list(assets), services=[j["label"] for j in estate["jobs"]],
                unlinked=[d["id"] for d in databases.values() if not d["projects"]])
