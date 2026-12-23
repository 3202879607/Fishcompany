"""Only confirmed, locally generated archives. No remote execution of archive contents."""
from pathlib import Path
import ipaddress
import os
import json
import re
import subprocess

from core.service_desk import sha,check


def destination(home,target=None):
    path=home/("cloud-read.json" if target else "service-transfer.json")
    if (path.is_symlink() or not path.is_file() or path.stat().st_uid!=os.getuid()
            or path.stat().st_mode&0o077):
        raise ValueError("未登记目标或配置权限异常，停办并上报项目鱼")
    try:
        info=json.loads(path.read_text())[target or "shanghai"]
        return ssh_args(info)
    except (TypeError,KeyError,OverflowError) as exc:
        raise ValueError("目标登记不完整") from exc


def ssh_args(info):
    host=str(ipaddress.IPv4Address(info["host"]))
    user,port=info["user"],int(info["port"])
    if not re.fullmatch("[a-z][a-z0-9_-]*",user) or not 1<=port<=65535:
        raise ValueError("目标未登记")
    key,hosts=[Path(info[k]) for k in ("identity_file","known_hosts_file")]
    for p in (key,hosts):
        if (not p.is_file() or p.resolve()!=p or not p.is_relative_to(Path.home()/".ssh")
                or "%" in str(p) or any(c.isspace() for c in str(p))):
            raise ValueError("主机密钥配置异常")
    args=["/usr/bin/ssh","-F","/dev/null","-T","-i",str(key),"-p",str(port)]
    for opt in ("BatchMode=yes","IdentitiesOnly=yes","IdentityAgent=none","ConnectTimeout=8",
                "StrictHostKeyChecking=yes","GlobalKnownHostsFile=/dev/null","UpdateHostKeys=no",
                "UserKnownHostsFile="+str(hosts),"ClearAllForwardings=yes","ForwardAgent=no"):
        args.extend(["-o",opt])
    args.append(user+"@"+host)
    return args,sha(json.dumps(args).encode()+hosts.read_bytes())


def send(args,payload):
    digest=sha(payload)
    # The only interpolated value is a locally computed hex digest.
    command="""python3 -c 'import hashlib,sys,os,stat,pathlib
os.umask(0o077)
d=pathlib.Path.home()/"Fishcompany-incoming"
d.mkdir(mode=0o700,exist_ok=True)
if d.is_symlink() or d.stat().st_uid!=os.getuid() or d.stat().st_mode&0o077: sys.exit(1)
h=sys.argv[1]
p=d/(h+".zip")
data=sys.stdin.buffer.read(18*1024**2)
if hashlib.sha256(data).hexdigest()!=h: sys.exit(2)
with p.open("xb") as f:
 f.write(data)
 f.flush()
 os.fsync(f.fileno())
print(hashlib.sha256(p.read_bytes()).hexdigest())' """+digest
    result=subprocess.run([*args,command],input=payload,capture_output=True,check=True,timeout=90)
    if result.stdout.strip()!=digest.encode():
        raise ValueError("远端回执不一致")


def registered(db,target):
    # F51 lease states do not grant SSH access. Retirement withdraws the entry.
    if not db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='asset_registry'").fetchone():
        raise ValueError("无服务器登记")
    row=db.execute("SELECT version FROM asset_registry WHERE name=? AND state!='retired'",
                   ("managed.server.ap-"+target,)).fetchone()
    if not row:
        raise ValueError("服务器未登记或已退役")
    return row[0]


def register_order(company,db,task,revision,epoch,target,package_sha):
    from governance import session_id
    from transfer_scope import scope
    if not target or not scope(target,package_sha,package_sha) or not db.execute(
            "SELECT 1 FROM bindings WHERE session=? AND task=?",(session_id(),task)).fetchone():
        raise ValueError("须在绑定会话登记本次上传")
    version=registered(db,target)
    _,identity=destination(company.path.parent,target)
    company.record(db,task,f"上传范围 {epoch}",f"{revision+1} {target} {version} {package_sha} {identity}")


def check_order(db,task,revision,grant,target,package_sha,identity):
    version=registered(db,target)
    note=f"{revision} {target} {version} {package_sha} {identity}"
    if not db.execute("SELECT 1 FROM events WHERE task=? AND source=? AND session=? AND note=?",
                      (task,f"上传范围 {grant[1]}",grant[0],note)).fetchone():
        raise ValueError("本次交办未登记该服务器与包，或范围已变化")
    return version


def upload(company,task,revision,grant,result,payload,approve,confirmed,target=None,package_sha=None):
    from transfer_scope import scope
    target=scope(target,package_sha,sha(payload))
    city="首尔" if target=="seoul" else "上海"
    if target:
        args,identity=destination(company.path.parent,target)
        with company.db() as db:
            result.update(server=target,version=check_order(db,task,revision,grant,target,package_sha,identity))
        result["warning"]="项目鱼须核对所有者明确交办的服务器、文件和脱敏范围，仅新增。"
    else:
        args,identity=destination(company.path.parent)
        result["warning"]="外发前须由所有者核准文件、接收方及脱敏范围，不得上传私人资料。"
    result.update(target=city+"服务器 · ~/Fishcompany-incoming/"+result["archive"])
    token=sha(json.dumps([task,revision,grant,result,identity],sort_keys=True).encode())
    if not approve:
        return dict(result,approve=token)
    if approve!=token or confirmed is not True:
        raise ValueError("需要本次交办确认和目标指纹")
    permit=company.path.parent/"service-approvals"/token
    if not target and (permit.parent.is_symlink() or permit.is_symlink() or not permit.is_file()
            or permit.stat().st_uid!=os.getuid() or permit.stat().st_mode&0o077
            or permit.read_text().strip()!=token):
        raise ValueError("缺少所有者的独立外发批准记录，停办并上报项目鱼")
    key="勤务鱼:"+city+":"+result["sha256"]
    receipt=city+"读回一致 · "+result["sha256"]+" · "+identity
    with company.db(True) as db:
        if check(db,task,revision)!=grant:
            raise ValueError("授权过期")
        if target:
            check_order(db,task,revision,grant,target,package_sha,identity)
        if db.execute("SELECT 1 FROM events WHERE source=? AND note=?",(key+":完成",receipt)).fetchone():
            return dict(result,reused=True)
        if db.execute("SELECT 1 FROM events WHERE source=?",(key,)).fetchone():
            raise ValueError("待核对，禁止重发。请项目鱼核对原包")
        if db.execute("SELECT 1 FROM runs WHERE task=? AND state IN ('已派发','待核对')",(task,)).fetchone():
            raise ValueError("原单待核，禁止外发")
        company.record(db,task,key,"登记"+city+"传输 · "+result["archive"]+" · "+identity+" · "+token)
    try:
        send(args,payload)
    except (OSError,subprocess.SubprocessError,ValueError):
        with company.db(True) as db:
            company.record(db,task,key+":待核",city+"传输待核，禁止重发 · 上报项目鱼 GPT-6.3")
        raise ValueError("上报项目鱼：上传回执未知，先核对远端 SHA-256") from None
    with company.db(True) as db:
        company.record(db,task,key+":完成",receipt)
    return result
