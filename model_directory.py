"""Daily, read-only model discovery. Never persist provider settings or credentials."""
import fcntl
import http.client
import json
import os
import shutil
import subprocess
import time
from datetime import datetime, timezone, timedelta
from concurrent.futures import ThreadPoolExecutor

import deepseek
import economy
import keychain
from core import openai_client
from model_name import valid_id

BJ=timezone(timedelta(hours=8))
EFFORTS=("minimal","low","medium","high","xhigh","max","ultra")
DS=("normal","low","high","max")


def fetch(client,path,headers):
    try:
        client.request("GET",path,headers=headers)
        res=client.getresponse()
        if res.status!=200:
            raise ValueError("model list unavailable")
        return json.loads(res.read(2_000_000))
    finally:
        client.close()


def discover(line,home):
    if line=="office":
        cli=shutil.which("opencode") or "/Applications/OpenCode.app/Contents/Resources/opencode-cli"
        out=subprocess.run([cli,"api","get","/api/model"],capture_output=True,timeout=25,check=True)
        entries=json.loads(out.stdout)["data"]
        return {m["providerID"]+"/"+m["id"]:[v["id"] for v in m.get("variants",[]) if valid_id(v.get("id"))]
                for m in entries if m.get("enabled") and valid_id(m["providerID"]) and valid_id(m["id"])}
    if line=="local":
        result=fetch(http.client.HTTPConnection("127.0.0.1",11434,timeout=6),"/api/tags",{})
        return {m["name"]:[] for m in result["models"] if valid_id(m["name"])}
    if line=="official":
        client=http.client.HTTPSConnection("api.deepseek.com",timeout=12)
        key=deepseek.credential(home)
    elif line=="codexapi":
        client=http.client.HTTPSConnection(openai_client.HOST,timeout=12)
        key=keychain.openai()
    else:
        raise ValueError("unregistered line")
    result=fetch(client,"/v1/models",{"Authorization":"Bearer "+key})
    return {m["id"]:list(DS) if line=="official" and m["id"] in (*deepseek.SERVED,"deepseek-v4-pro") else []
            for m in result["data"] if valid_id(m["id"])}


def load(home):
    try:
        return json.loads((home/"model-directory.json").read_text())
    except (OSError,ValueError):
        return {}


def sync(home,now=None):
    stamp=(now or datetime.now(BJ)).strftime("%Y-%m-%d %H:%M")
    with (home/"model-directory.lock").open("a") as lock:
        fcntl.flock(lock,fcntl.LOCK_EX)
        old=load(home)
        if old.get("day")==stamp[:10]:
            return old
        def one(line):
            try:
                models=discover(line,home)
                if not models and line!="local":
                    raise ValueError("empty")
                return dict(models=models,updated=stamp,ok=True)
            except Exception:
                return {**old.get("lines",{}).get(line,{"models":{}}),"ok":False}
        lines=("office","official","local","codexapi")
        with ThreadPoolExecutor(4) as pool:
            data=dict(day=stamp[:10],lines=dict(zip(lines,pool.map(one,lines))))
        path=home/"model-directory.json"
        tmp=path.with_suffix(".tmp")
        tmp.write_text(json.dumps(data,sort_keys=True))
        os.replace(tmp,path)
        return data


def maintain(home):
    while True:
        try:
            sync(home)
        except OSError:
            pass
        time.sleep(900)


def choices(home):
    directory=load(home)
    entries=directory.get("lines",{})
    variants=entries.get("office",{}).get("models",{}).get(economy.HIGH,[])
    gpt=["default",*(v for v in EFFORTS if v in variants)]
    options={"gpt":{"office":gpt,"codexapi":["default"]},"ds":{"official":list(DS)},
             "qwen":{"local":["default"]},"none":{"local":["off"]}}
    for line,info in entries.items():
        for name,levels in info["models"].items():
            if (line,name) in {("office",economy.HIGH),("official",deepseek.MODEL),
                               ("local",economy.LOCAL),("codexapi",openai_client.MODEL)}:
                continue
            options["catalog:"+line+":"+name]={line:levels if "normal" in levels else ["default",*levels]}
    return dict(day=directory.get("day"),options=options,lines={k:dict(ok=v["ok"],updated=v.get("updated"),count=len(v["models"]))
                                       for k,v in entries.items()})
