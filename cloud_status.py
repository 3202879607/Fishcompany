"""Only the two locally registered machines. No remote input from HTTP."""
from concurrent.futures import ThreadPoolExecutor
import ipaddress
import json
import os
from pathlib import Path
import re
import subprocess
from threading import Lock
import time

NODES={"shanghai":"上海服务器","seoul":"首尔服务器"}
READ="LC_ALL=C awk '/^Mem(Total|Available):/ {print}' /proc/meminfo; LC_ALL=C df -Pk / | tail -1"


def config(home):
    p=home/"cloud-read.json"
    stat=p.lstat()
    if p.is_symlink() or not p.is_file() or stat.st_uid!=os.getuid() or stat.st_mode&0o077:
        raise ValueError
    return json.loads(p.read_text())


def read(info):
    host=str(ipaddress.IPv4Address(info["host"]))
    user=info["user"]
    port=int(info["port"])
    if not re.fullmatch("[a-z][a-z0-9_-]*",user) or not 1<=port<=65535:
        raise ValueError
    paths=[]
    for key in ("identity_file","known_hosts_file"):
        path=Path(info[key])
        if (not path.is_file() or path.resolve()!=path or not path.is_relative_to(Path.home()/".ssh")
                or "%" in str(path) or any(ch.isspace() for ch in str(path))):
            raise ValueError
        paths.append(str(path))
    cmd=["/usr/bin/ssh","-F","/dev/null","-nT","-i",paths[0],"-p",str(port)]
    for opt in ("BatchMode=yes","IdentitiesOnly=yes","IdentityAgent=none","ConnectTimeout=5",
                "StrictHostKeyChecking=yes","GlobalKnownHostsFile=/dev/null","UpdateHostKeys=no",
                "UserKnownHostsFile="+paths[1],"ClearAllForwardings=yes","ForwardAgent=no"):
        cmd.extend(["-o",opt])
    proc=subprocess.run([*cmd,user+"@"+host,READ],timeout=8,capture_output=True)
    if proc.returncode or len(proc.stdout)>4096:
        raise ValueError
    return proc.stdout.decode()


def observe(entry):
    from cloud_memory import memory
    try:
        text=read(entry)
    except (OSError,subprocess.SubprocessError,KeyError,ValueError,TypeError):
        return {"online":None}
    result={"online":True}
    try:
        result["ram"]=memory(text)
    except ValueError:
        pass
    try:
        fields=text.splitlines()[-1].split()
        total,used,free=[int(v)*1024 for v in fields[1:4]]
        if fields[-1]=="/" and 0<=free<=total and 0<=used<=total-free and total>0:
            result["disk"]=(total,free)
            result["used"]=used
    except (ValueError,IndexError):
        pass
    return result


class CloudStatus:
    def __init__(self):
        self.lock=Lock()
        self.latest=None

    def query(self,home):
        if not self.lock.acquire(blocking=False):
            return None
        try:
            now=int(time.time())
            if self.latest and 0<=now-self.latest["at"]<30:
                return self.latest
            try:
                registered=config(home)
                if not isinstance(registered,dict):
                    raise ValueError
            except (ValueError,OSError):
                registered={}
            with ThreadPoolExecutor(max_workers=2) as pool:
                results=pool.map(observe,[registered.get(k,{}) for k in NODES])
                self.latest=dict(at=now,nodes=dict(zip(NODES,results)))
            return self.latest
        finally:
            self.lock.release()
