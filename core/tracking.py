"""Read-only tracking registry."""
from tracking_view import project




GROUPS={}
RETIRED_MANDATES=frozenset()
CLASSIFIED={}

def members(project_id, links):
    for main, (business, children) in GROUPS.items():
        if business == project_id:
            yield main
            yield from children
            yield from (child for child,parent in links.items() if parent==main)


def present(db, items, links=None):
    from core.quality_gate import project as quality
    quality(db, items)
    parents = {child: main for main, (_, children) in GROUPS.items() for child in children}
    if links is None:
        links = dict(db.execute("SELECT child,parent FROM tracking_links"))
    parents.update({k:v for k,v in links.items() if v})
    kinds = {t["id"]: CLASSIFIED[t["id"]][1] for t in items
             if t["id"] in CLASSIFIED and t["revision"] == CLASSIFIED[t["id"]][0]}
    rows = project(items, parents, kinds)
    index = {t["id"]: t for t in rows}
    for row in rows:
        key = row["id"]
        # The historical link outlives the active grouping. It never hides a
        # decision, a quality check or an open child of a closed main task.
        main = parents.get(key)
        if main in index and main not in parents and key not in GROUPS:
            row["relatedMain"] = main
            index[main].setdefault("relatedIds", []).append(key)
        if row.get("parentId"):
            main = row["parentId"]
            row["trackingNote"] = "配套交办"
            index[main].setdefault("childIds", []).append(key)
        elif row.get("tracking") == "待交付" and key in parents:
            row["trackingNote"] = "主单未在跟踪，单独列出"
        elif key in kinds and row["state"] == "进行中":
            row["trackingNote"] = CLASSIFIED[key][2]
    return rows
