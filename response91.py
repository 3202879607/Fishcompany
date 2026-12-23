def _require(condition):
    if not condition:
        raise ValueError


def _dict(value):
    _require(isinstance(value, dict))
    return value


def parse(data, model):
    data = _dict(data)
    _require(isinstance(model, str) and model and data.get("model") == model)
    _require(data.get("object") == "response")
    _require(data.get("status") == "completed")
    _require(data.get("error") is None)
    _require(data.get("incomplete_details") is None)
    _require(isinstance(data.get("id"), str) and data["id"])
    output = data.get("output")
    _require(isinstance(output, list))
    message = None
    for item in output:
        kind = _dict(item).get("type")
        if kind == "reasoning":
            continue
        _require(kind == "message" and message is None)
        message = item
    _require(message is not None and message.get("role") == "assistant")
    _require(message.get("status") == "completed")
    content = message.get("content")
    _require(isinstance(content, list) and content)
    parts = []
    for part in content:
        _require(_dict(part).get("type") == "output_text")
        _require(isinstance(part.get("text"), str))
        parts.append(part["text"])
    text = "".join(parts)
    _require(text.strip())
    usage = _dict(data.get("usage"))
    inp = usage.get("input_tokens")
    out = usage.get("output_tokens")
    total = usage.get("total_tokens")
    cached = _dict(usage.get("input_tokens_details")).get("cached_tokens")
    _require(all(type(n) is int for n in (inp, out, total, cached)))
    _require(inp > 0 and out > 0 and total == inp + out)
    _require(0 <= cached <= inp)
    return text, (inp - cached, cached, 0, out)
