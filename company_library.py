"""Build the company directory from local metadata only."""
from tool_draft import draft
import estate
import workspace
import structure


def attach(view, home):
    from pathlib import Path
    view["constitution"]=(Path(__file__).parent/"CONSTITUTION.md").read_text()
    from duty_catalog import PEOPLE,defaults
    from fishcore import kind
    view["duties"]=[dict(id=r["id"],owner=r["owner"],name=PEOPLE[r["owner"]],
                         title=r["title"],kind=kind(r),note=r["note"])
                    for r in defaults("balanced",{})]
    apps = workspace.catalog(view)
    inventory = estate.read(home)
    ids = {app["id"] for app in apps}
    for app in apps:
        if inventory["generation"] and app["id"] == "database":
            app["page"] = "database"
        app["target"] = "#"+app["page"] if app["page"] else None
    tools = view.get("tools", [])
    for tool in tools:
        try:
            tool["drafts"] = {action: draft(tool, action, ids) for action in ("维护", "评测")}
        except ValueError:
            tool["drafts"] = {}
    view.update(abilities=apps, estate=inventory,
                structure=structure.build(apps, inventory, tools, view.get("active")))
