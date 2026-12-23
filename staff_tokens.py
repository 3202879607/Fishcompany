def summarize(rows):
    result = {"gpt": {"tokens": 0, "missing": 0},
              "deepseek": {"tokens": 0, "missing": 0}}
    for model, state, *fields in rows:
        if not isinstance(model, str):
            continue
        model = model.lower()
        if model.startswith(("deepseek-", "opencode/deepseek-")):
            group = result["deepseek"]
        elif model.startswith("openai/gpt-"):
            group = result["gpt"]
        else:
            continue
        if len(fields) == 4 and all(type(v) is int and v >= 0 for v in fields):
            group["tokens"] += sum(fields)
        else:
            group["missing"] += 1
    return result
