"""Explicit Codex account reads. No turns, account changes or persisted identities."""
import asyncio
import json
import os
import subprocess
from pathlib import Path
import time

from gpt_windows import windows

CLI=Path("/Applications/ChatGPT.app/Contents/Resources/codex-cli/CodexCLI.app/Contents/MacOS/codex")
HOMES=(Path.home()/".codex",Path.home()/".codex-b")


async def probe(home):
    if home.is_symlink() or not home.is_dir():
        raise ValueError()
    env={k:os.environ[k] for k in ("HOME","PATH","LANG","TMPDIR","HTTPS_PROXY","NO_PROXY") if k in os.environ}
    proc=await asyncio.create_subprocess_exec(
        str(CLI),"app-server",cwd=home,env=dict(env,CODEX_HOME=str(home)),
        stdin=asyncio.subprocess.PIPE,stdout=asyncio.subprocess.PIPE,stderr=asyncio.subprocess.DEVNULL)

    async def rpc(number,method,params):
        request=dict(method=method,params=params)
        if number:
            request["id"]=number
        proc.stdin.write(json.dumps(request).encode()+b"\n")
        await proc.stdin.drain()
        while number:
            response=json.loads(await proc.stdout.readline())
            if response.get("id")==number:
                return response["result"]
    try:
        await rpc(1,"initialize",{"clientInfo":{"name":"fish_quota","version":"1.0"}})
        await rpc(None,"initialized",{})
        account=(await rpc(2,"account/read",{"refreshToken":False}))["account"]
        identity=account["email"].strip().casefold()
        if not identity:
            raise ValueError()
        return identity,await rpc(3,"account/rateLimits/read",{})
    finally:
        if proc.returncode is None:
            try:
                proc.terminate()
                await asyncio.wait_for(proc.wait(),2)
            except TimeoutError:
                proc.kill()
                await proc.wait()
            except ProcessLookupError:
                pass


def current_login():
    """Compare in memory only. Never return credentials to the UI or log CLI output."""
    cli="/Applications/OpenCode.app/Contents/Resources/opencode-cli"
    try:
        raw=subprocess.run([cli,"api","get","/api/credential"],capture_output=True,
                           timeout=8,check=True,env={k:os.environ[k] for k in
                           ("HOME","PATH","TMPDIR","LANG") if k in os.environ})
        active,=[row for row in json.loads(raw.stdout)["data"]
                 if row["integrationID"]=="openai" and row["active"] is True]
        value=active["value"]
        if value["type"]=="oauth":
            return value["metadata"]["email"].strip().casefold()
    except (OSError,subprocess.SubprocessError,ValueError,KeyError,TypeError,AttributeError):
        pass
    return None


async def collect(reserve,read=probe,match=False):
    if type(reserve) is not int or not 0<=reserve<=100:
        raise ValueError("保底须为0至100的整数百分比")
    start=int(time.time())
    replies=await asyncio.gather(*(asyncio.wait_for(read(h),15) for h in HOMES),return_exceptions=True)
    login=current_login() if match else None
    office=None
    now=int(time.time())
    rows=[]
    identities=set()
    accounts=set()
    for slot,reply in zip("AB",replies):
        row=dict(slot=slot,status="未知",windows=[])
        rows.append(row)
        if isinstance(reply,BaseException):
            continue
        identity,data=reply
        if not identity or not start<=now<start+900:
            continue
        identities.add(identity)
        if identity==login:
            office=slot
        account=data.get("accountId") if type(data) is dict else None
        if isinstance(account,str) and account.strip():
            if account in accounts:
                identities.clear()
            accounts.add(account)
        try:
            limits=windows(data,now)
        except ValueError:
            continue
        row["status"]="只读" if len(limits)==2 else ("5 小时额度未知" if 300 not in limits else "周额度未知")
        if data.get("ordinaryUsageAllowed") is False:
            row["status"]="供应商限制使用"
        for minutes in sorted(limits):
            left,reset=limits[minutes]
            if reset>=253402214400:
                row.update(status="未知",windows=[])
                break
            row["windows"].append(dict(minutes=minutes,remaining=left,reset=reset,
                                       expires=min(start+900,reset),above_reserve=max(0,left-reserve)))
    if len(identities)<2:
        office=None
        for row in rows:
            row.update(status="身份重复或未核实",windows=[])
    return dict(observed=start,reserve=reserve,profiles=rows,office=office)


def refresh(company,reserve,save=False,match=False):
    result=asyncio.run(collect(reserve,match=match))
    if save:
        with company.db(True) as db:
            if db.execute("SELECT 1 FROM runs WHERE state IN ('已派发','待核对')").fetchone():
                raise ValueError("在途派工结束前不能替换额度观测")
            db.execute("CREATE TABLE IF NOT EXISTS gpt_observations(at INTEGER PRIMARY KEY,body TEXT NOT NULL)")
            if db.execute("SELECT 1 FROM gpt_observations WHERE at>=?",(result["observed"],)).fetchone():
                raise ValueError("存在同秒或更新的观测")
            db.execute("INSERT INTO gpt_observations VALUES(?,?)",(result["observed"],json.dumps(result)))
    return result


def latest(db,now):
    if not db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='gpt_observations'").fetchone():
        return None
    row=db.execute("SELECT body FROM gpt_observations ORDER BY at DESC LIMIT 1").fetchone()
    if not row:
        return None
    result=json.loads(row[0])
    if not result["observed"]<=now<result["observed"]+900:
        result["office"]=None
    for profile in result["profiles"]:
        valid=[w for w in profile["windows"] if result["observed"]<=now<w["expires"]]
        if len(valid)!=len(profile["windows"]):
            profile.update(status="部分采样失效" if valid else "采样已失效",windows=valid)
    return result
