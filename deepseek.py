"""Official Flash endpoint only. No provider fallback, redirects or tool access."""
import http.client
import json
import os
from keychain import store
from flash_limit import NORMAL_LIMIT, OFFICIAL_DEFAULT, request_limit

MODEL = "deepseek-flash"
SERVED = (MODEL, "deepseek-v4.1-flash", "deepseek-v4.1-flash-1214")
MAX_TOKENS = NORMAL_LIMIT


def _count(value):
    return type(value) is int and 0 <= value < 2**53


def _usage(data):
    if not isinstance(data, dict):
        return None
    fields = ("prompt_cache_miss_tokens", "prompt_cache_hit_tokens", "completion_tokens",
              "prompt_tokens", "total_tokens")
    if not all(_count(data.get(k)) for k in fields):
        return None
    miss, hit, output, prompt, total = (data[k] for k in fields)
    if miss + hit == prompt and prompt + output == total:
        return miss, hit, 0, output


class Incomplete(ValueError):
    """Only fixed labels and checked counts may reach the shared event log."""
    def __init__(self, data, reason, body):
        label = {"length": "达到生成上限", "stop": "正常结束", "content_filter": "内容过滤",
                 "tool_calls": "工具调用"}.get(reason, "其他结束原因") if isinstance(reason, str) else "结束原因缺失"
        shape = "正文缺失或类型错误" if not isinstance(body, str) else "正文非空" if body.strip() else "正文为空"
        parts = ["回执不完整", label, shape]
        raw = data.get("usage")
        usage = _usage(raw)
        if usage is None:
            parts.append("用量缺失或不一致")
        else:
            parts.append(f"输入{usage[0]+usage[1]}，生成{usage[3]}")
            details = raw.get("completion_tokens_details")
            reasoning = details.get("reasoning_tokens") if isinstance(details, dict) else None
            if _count(reasoning) and reasoning <= usage[3]:
                parts.append(f"其中推理{reasoning}")
        super().__init__(" · ".join(parts))


def credential(home):
    key = os.getenv("DEEPSEEK_API_KEY", "").strip()
    if not key:
        key=store()
    if not key or not key.isascii() or any(ord(ch)<33 for ch in key):
        raise ValueError("请配置 DEEPSEEK_API_KEY")
    return key


def parse(data):
    if not isinstance(data, dict):
        raise Incomplete({}, None, None)
    actual = data.get("model")
    if actual not in SERVED:
        raise ValueError("非预期模型")
    choices = data.get("choices")
    if not isinstance(choices, list) or len(choices) != 1 or not isinstance(choices[0], dict):
        raise Incomplete(data, None, None)
    choice = choices[0]
    message = choice.get("message")
    content = message.get("content") if isinstance(message, dict) else None
    reason = choice.get("finish_reason")
    if reason != "stop" or not isinstance(content,str) or not content.strip():
        raise Incomplete(data, reason, content)
    tokens = _usage(data.get("usage"))
    if not data.get("id") or not tokens or not tokens[-1]:
        raise ValueError("计量不一致")
    return content, tokens, data["id"], actual


def request(messages, key, *, maximum=False,effort=None,max_tokens=None):
    if type(maximum) is not bool:
        raise ValueError("思考强度无效")
    max_tokens=request_limit(maximum,max_tokens)
    if effort not in (None,"low","high") or maximum and effort:
        raise ValueError("思考强度无效")
    settings = (dict(thinking={"type":"enabled"},reasoning_effort=effort or "max") if maximum or effort
                else dict(thinking={"type":"disabled"},temperature=0))
    if not maximum or max_tokens!=OFFICIAL_DEFAULT:
        settings["max_tokens"]=max_tokens
    body = json.dumps(dict(model=MODEL, messages=messages, stream=False, **settings))
    conn = http.client.HTTPSConnection("api.deepseek.com",timeout=240 if maximum else 120)
    try:
        conn.request("POST","/chat/completions",body,headers={
            "Content-Type":"application/json","Authorization":"Bearer "+key})
        response=conn.getresponse()
        if response.status!=200:
            raise RuntimeError(f"HTTP {response.status}")
        return parse(json.load(response))
    finally:
        conn.close()
