import re


def memory(text):
    if not isinstance(text, str):
        raise ValueError
    values = {}
    for line in text.splitlines():
        key, _, value = line.partition(":")
        key = key.strip()
        if key not in ("MemTotal", "MemAvailable"):
            continue
        match = re.fullmatch(r"[ \t]*([0-9]+)[ \t]+kB[ \t]*", value)
        if key in values or not match:
            raise ValueError
        values[key] = int(match.group(1)) * 1024
    if len(values) != 2 or not values["MemTotal"] or values["MemAvailable"] > values["MemTotal"]:
        raise ValueError
    return values["MemTotal"], values["MemAvailable"]
