"""Use only verified existing OpenCode OAuth slots. Never persist account identifiers."""
import asyncio
import json
import os
import re
import subprocess
import time

from core import gpt_quota
from core.limits import choose

CLI = "/Applications/OpenCode.app/Contents/Resources/opencode-cli"


def selection(snapshot,threshold=5):
    levels = {}
    for row in snapshot["profiles"]:
        values = [w["remaining"] for w in row["windows"] if w["expires"] > time.time()]
        if row["status"] == "供应商限制使用":
            levels[row["slot"]] = 0
        elif values and len(values) == len(row["windows"]):
            levels[row["slot"]] = min(values)
        else:
            levels[row["slot"]] = None
    return choose(snapshot["office"], levels,threshold), levels


def api(method, path):
    env = {k:os.environ[k] for k in ("HOME","PATH","LANG","TMPDIR") if k in os.environ}
    return subprocess.run([CLI,"api",method,path],env=env,capture_output=True,
                          timeout=10,check=True).stdout


def activate(names, old, new):
    if os.environ.get("FISH_ALLOW_PROFILE_SWITCH") != "1":
        raise ValueError("自动切换账号默认关闭，请手工核对")
    rows = json.loads(api("get","/api/credential"))["data"]
    profiles = [r for r in rows if r["integrationID"] == "openai" and r["value"]["type"] == "oauth"]
    def name(row):
        return row["value"]["metadata"]["email"].strip().casefold()
    current, = [r for r in profiles if r["active"] is True]
    target, = [r for r in profiles if name(r) == names[new]]
    if (name(current) != names[old] or target["active"] is not False
            or not re.fullmatch(r"[A-Za-z0-9_-]+",target["id"])):
        raise ValueError("登录映射已变")
    api("post", "/api/credential/" + target["id"] + "/activate")
    if gpt_quota.current_login() != names[new]:
        raise ValueError("登录切换未确认")


def observe():
    names = {}
    async def read(home):
        value = await gpt_quota.probe(home)
        names["AB"[gpt_quota.HOMES.index(home)]] = value[0]
        return value
    snapshot = asyncio.run(gpt_quota.collect(5, read, match=True))
    return snapshot, names
