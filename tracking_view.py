def project(tasks, parents, kinds):
    active = {task["id"] for task in tasks if task["state"] == "进行中"}
    targets = set(parents.values())
    categories = {"持续运行", "暂停", "留档"}
    result = []

    for task in tasks:
        item = task.copy()
        if item["state"] == "进行中":
            task_id = item["id"]
            kind = kinds.get(task_id)
            item["tracking"] = kind if kind in categories else "待交付"

            if task_id in parents:
                parent_id = parents[task_id]
                if (
                    parent_id in active
                    and parent_id != task_id
                    and parent_id not in parents
                    and task_id not in targets
                ):
                    item["tracking"] = "已归组"
                    item["parentId"] = parent_id

        result.append(item)

    return result
