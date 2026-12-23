import re


def required(name, kind, source, storage):
    if type(name) is not str or type(kind) is not str or type(source) is not str:
        raise ValueError

    if not re.fullmatch(r"[a-z][a-z0-9_.-]{0,55}", source) or ".." in source:
        raise ValueError

    if name != "managed." + kind + "." + source:
        raise ValueError

    if kind == "database":
        if type(storage) is not str or storage not in ("mac", "work", "archive"):
            raise ValueError
        if source in ("hermes.dialogue", "knowledge.postgres") or source.startswith("manual."):
            raise ValueError
        if storage == "mac":
            return (name, "managed.device.mac")
        return (name, "managed.disk." + storage)

    if storage is not None:
        raise ValueError

    if kind == "disk" and source in ("work", "archive"):
        return (name,)

    if kind == "device" and source == "mac":
        return (name,)

    if kind == "tool" and source == "opencode.coordination-plugin":
        return (name, "managed.device.mac")

    raise ValueError
