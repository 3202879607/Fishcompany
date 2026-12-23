import re
from copy import deepcopy


_ID = re.compile(r"p-[a-z0-9]{1,32}")
_FIELDS = frozenset(("id", "model", "line", "thinking", "enabled"))
_BINDING = ("model", "line", "thinking")
_ROUTES = {"gpt": "office", "ds": "official"}


def _require(condition, message):
    if not condition:
        raise ValueError(message)


def _binding(item):
    return tuple(item[key] for key in _BINDING)


def _index(resources, options=None, *, merge=False):
    _require(isinstance(resources, list), "资源必须为列表")
    if options is not None:
        _require(len(resources) <= 32, "资源数量超过32")
    index = {}
    bindings = set()
    for item in resources:
        _require(isinstance(item, dict) and item.keys() == _FIELDS,
                 "资源字段不合法")
        rid = item["id"]
        _require(isinstance(rid, str) and _ID.fullmatch(rid), "资源ID不合法")
        _require(rid not in index, "资源ID重复")
        _require(type(item["enabled"]) is bool, "启用状态必须为布尔值")
        model, line, thinking = binding = _binding(item)
        _require(isinstance(model, str) and isinstance(line, str)
                 and _ROUTES.get(model) == line, "模型或线路不合法")
        if options is not None:
            allowed = options[model][line]
            _require(not isinstance(allowed, (str, bytes))
                     and any(type(value) is type(thinking) and value == thinking
                             for value in allowed), "思考强度不合法")
            _require(merge or binding not in bindings, "资源三元组重复")
            bindings.add(binding)
        index[rid] = item
    return index


def _sync_reference(item, before, after):
    if "resource" not in item:
        return
    rid = item["resource"]
    _require(isinstance(rid, str) and rid in before, "资源引用失效")
    original = before[rid]
    _require(original["enabled"], "引用了已停用资源")
    _require(all(type(item[key]) is type(original[key])
                 and item[key] == original[key] for key in _BINDING),
             "资源引用与职责配置不匹配")
    _require(rid in after, "仍被引用的资源不能删除")
    current = after[rid]
    _require(current["enabled"], "仍被引用的资源不能停用")
    for key in _BINDING:
        item[key] = deepcopy(current[key])


def _sync_duty(duty, before, after):
    _require(isinstance(duty, dict), "职责格式不合法")
    result = deepcopy(duty)
    if "candidates" not in result:
        _sync_reference(result, before, after)
        return result

    _require("resource" not in result, "候选职责的引用必须挂在候选上")
    candidates = result["candidates"]
    _require(isinstance(candidates, list), "候选必须为列表")
    primary = None
    for candidate in candidates:
        _require(isinstance(candidate, dict)
                 and type(candidate["enabled"]) is bool, "候选格式不合法")
        _sync_reference(candidate, before, after)
        if (primary is None and candidate["enabled"]
                and candidate["condition"] == "always"):
            primary = candidate
    _require(primary is not None, "缺少启用的常规候选")
    for key in _BINDING:
        result[key] = deepcopy(primary[key])
    return result


def reconcile(sheets, old, new, options, *, merge=False):
    try:
        _require(isinstance(sheets, dict), "档位数据必须为字典")
        _require(isinstance(options, dict), "模型选项必须为字典")
        before = _index(old)
        after = _index(new, options, merge=merge)
        for rid in before.keys() & after.keys():
            _require(_binding(before[rid])[:2] == _binding(after[rid])[:2],
                     "已有资源不能更换模型或线路")

        updated = deepcopy(sheets)
        changes = {}
        for mode, sheet in sheets.items():
            _require(isinstance(sheet, dict)
                     and isinstance(sheet["rows"], list)
                     and isinstance(sheet["applied"], dict), "档位格式不合法")
            target = updated[mode]
            changed = {}
            rows = []
            for duty in sheet["rows"]:
                synced = _sync_duty(duty, before, after)
                duty_id = duty["id"]
                rows.append(synced)
                if synced != duty:
                    changed[duty_id] = None
            target["rows"] = rows

            applied = {}
            for duty_id, duty in sheet["applied"].items():
                synced = _sync_duty(duty, before, after)
                applied[duty_id] = synced
                if synced != duty:
                    changed[duty_id] = None
            target["applied"] = applied
            if changed:
                changes[mode] = list(changed)
        return updated, changes
    except (KeyError, TypeError, IndexError, AttributeError) as exc:
        raise ValueError("资源、职责或模型选项格式不合法") from exc
