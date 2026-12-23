from unicodedata import category


def _valid_text(value, *, allow_empty=False):
    return (
        isinstance(value, str)
        and (allow_empty or bool(value))
        and value == value.strip()
        and all(category(char) != "Cc" for char in value)
    )


def draft(item, action, projects):
    actions = {
        "评测": ("tester", "用相同输入对照正常与失败样例，记录版本与证据"),
        "维护": ("planner", "核对来源、版本、依赖与角色映射，给出维护方案和回退步骤"),
    }
    kinds = {"skill": "技能", "plugin": "插件", "mcp": "MCP"}
    if not isinstance(item, dict):
        raise ValueError("item 必须是字典")
    if not isinstance(action, str) or action not in actions:
        raise ValueError("无效的 action")
    kind = item.get("kind")
    if not isinstance(kind, str) or kind not in kinds:
        raise ValueError("无效的 kind")
    identifier, name = item.get("id"), item.get("name")
    project_id = item.get("project_id", "")
    if not _valid_text(identifier) or not _valid_text(name):
        raise ValueError("无效的 id 或 name")
    if not _valid_text(project_id, allow_empty=True):
        raise ValueError("无效的 project_id")
    role, goal = actions[action]
    known = project_id in projects
    prefix = f"【原归属：{project_id}】" if project_id and not known else ""
    return {
        "role": role,
        "project": project_id if known else "capabilities",
        "title": f"{prefix}{action}{kinds[kind]}：{name}（{identifier}）",
        "goal": goal,
    }
