"""Local resources and read-only account snapshots for the resource page."""
from contextlib import closing
from http.client import HTTPConnection, HTTPException
import json
from pathlib import Path
import shutil
import sqlite3
import subprocess
import time

from core import resource_desk, gpt_quota, steward
from resource_size import capacity
from quota_history import merge


DATABASES = (
    ("company", "公司 · 交办与派工", "company.sqlite"),
)


def row(group, name, value, note, project=""):
    return dict(group=group, name=name, value=value, note=note, project=project)


def databases(home):
    for project,name,rel in DATABASES:
        path=home/rel
        try:
            if path.resolve(strict=True)!=home.resolve()/rel or not path.is_file():
                raise ValueError
            if any(Path(str(path)+suffix).is_symlink() for suffix in ("-wal","-shm","-journal")):
                raise ValueError
            stat=path.stat()
            if not stat.st_size:
                raise ValueError
            wal=Path(str(path)+"-wal")
            stamp=max(stat.st_mtime,wal.lstat().st_mtime if wal.is_file() else 0)
            with closing(sqlite3.connect(path.resolve().as_uri()+"?mode=ro",uri=True,timeout=.1)) as db:
                db.execute("PRAGMA trusted_schema=OFF")
                tables=db.execute("SELECT count(*) FROM sqlite_schema WHERE type='table' AND name NOT LIKE 'sqlite_%'").fetchone()[0]
            value=f"可读 · {tables} 张表" if tables else "未发现业务表"
            note=f"本机 .fish/{rel} · 文件更新 {steward.stamp(stamp)}"
        except (ValueError,RuntimeError,OSError,sqlite3.Error):
            value,note="未能读取",f"核对本机 .fish/{rel} 的位置和权限"
        yield dict(row("data", name,value,note,project),kind="database")


def accounts(sample,now,fen=None):
    profiles={p["slot"]:p for p in (sample or {}).get("profiles",[])}
    for slot in "AB":
        profile=profiles.get(slot,{})
        current=bool(sample and sample["observed"]<=now<sample["observed"]+900)
        windows={w["minutes"]:w for w in profile.get("windows",[]) if current and now<w["expires"]}
        values=[]
        notes=[]
        for minutes,title in [(300,"5 小时"),(10080,"周额度")]:
            w=windows.get(minutes)
            values.append(title+" "+(f"{w['remaining']}%" if w else "未知"))
            if w:
                notes.append(title+"重置 "+steward.stamp(w["reset"]))
        if current:
            notes.extend([profile.get("status","未核实"),"查询 "+steward.stamp(sample["observed"])])
            if not sample.get("office"):
                notes.append("当前登录未匹配")
        else:
            notes.append("缺少有效读数，请查询额度")
        active=current and sample.get("office")==slot
        until=min([sample["observed"]+900]+[w["expires"] for w in windows.values()]) if current else 0
        yield dict(row("accounts","GPT · "+slot+(" · 当前 office" if active else ""),
                       "剩余 "+" / ".join(values)," · ".join(notes)),expires=until,
                   windows=[dict(title="周额度" if n==10080 else "5 小时额度",left=w["remaining"])
                            for n,w in windows.items()])
    yield row("accounts","DeepSeek API",f"余额 ¥{fen/100:.2f}" if fen is not None else "余额未知",
              "官方人民币余额 · "+steward.stamp(now) if fen is not None else "请查询额度或核对官方接口")


def query(company, history=None):
    from balance_read import query_fen
    try:
        sample=gpt_quota.refresh(company,0,match=True)
    except (OSError,ValueError,RuntimeError,TimeoutError):
        sample=None
    try:
        fen=query_fen(company)
    except (OSError,ValueError,RuntimeError,HTTPException):
        fen=None
    now=int(time.time())
    rows=list(accounts(sample,now,fen))
    readings={"balance":fen}
    for slot,r in zip("AB",rows):
        for w in r["windows"]:
            readings[slot,w["title"]]=w["left"]
    # Keep only numbers and success times, local to this board server. Never
    # feed historical values into the dispatch budget or the office selector.
    saved=merge(history or {},readings,now)
    if history is not None:
        history.update(saved)
    for slot,r in zip("AB",rows):
        stale=[]
        for label in ("5 小时额度","周额度"):
            key=slot,label
            if key not in readings and key in saved:
                value,at=saved[key]
                stale.append(f"{label}上次 {value}% · 已过期 {steward.stamp(at)}")
        if stale:
            r["note"]=" · ".join(stale+[r["note"]])
        if not r["windows"]:
            r["note"]=r["note"].replace("缺少有效读数，请查询额度","暂未取得读数")
        elif len(r["windows"])==1 and not stale:
            w=r["windows"][0]
            r["value"]=f"剩余 {w['title']} {w['left']}%"
            r["note"]=r["note"].replace("额度未知","额度未返回")
    if fen is None:
        r=rows[-1]
        r["note"]="暂未取得余额"
        if "balance" in saved:
            amount,at=saved["balance"]
            r.update(value=f"上次余额 ¥{amount/100:.2f}",note="已过期 · "+steward.stamp(at),stale=True)
    return dict(rows=rows,at=now,expires=now+900)


def devices():
    try:
        def sysctl(key):
            return subprocess.check_output(["/usr/sbin/sysctl","-n",key],text=True,timeout=1).strip()
        yield row("devices","本机",sysctl("machdep.cpu.brand_string"),f"统一内存 {int(sysctl('hw.memsize'))/2**30:g} GiB")
    except (OSError,ValueError,subprocess.SubprocessError):
        yield row("devices","本机","配置未知","系统信息读取失败")
    for name,path in [("内置盘",Path("/"))]:
        try:
            if path.is_symlink() or not path.is_mount():
                raise OSError
            disk=shutil.disk_usage(path)
            yield dict(row("devices",name,capacity(disk.total,disk.free),str(path)+" · 已挂载"),
                       disk=(disk.total,disk.free))
        except (ValueError,OSError):
            yield row("devices",name,"未确认挂载",str(path))


def local_models():
    try:
        with closing(HTTPConnection("127.0.0.1",11434,timeout=.6)) as client:
            client.request("GET","/api/tags")
            response=client.getresponse()
            if response.status!=200:
                raise ValueError
            names=[str(m["name"])[:120] for m in json.loads(response.read(262144))["models"]]
        yield row("models","Ollama · 本地模型",f"已安装 {len(names)} 个","、".join(names) or "无已安装模型")
    except (HTTPException,OSError,ValueError,TypeError,KeyError):
        yield row("models","Ollama · 本地模型","无法连接","请核对本机 Ollama 服务")


def services():
    try:
        raw=subprocess.check_output(["/bin/launchctl","list"],text=True,timeout=1)
        states={line.split()[2]:line.split()[0] for line in raw.splitlines() if len(line.split())==3}
    except (OSError,subprocess.SubprocessError):
        states={}
    for key,name,project in [("board","公司工作台","company"),("native","本机引擎","company")]:
        pid=states.get("local.fishcompany."+key)
        yield row("data",name,"进程运行中" if pid and pid.isdigit() else "已加载 · 空闲" if pid=="-" else "未确认加载",
                  "本机服务 · "+key+" · 进程状态不代表业务成功",project)


def report(company):
    home=company.path.parent
    now=int(time.time())
    day=steward.stamp(now)[:10]
    with company.db() as db:
        rows=list(accounts(gpt_quota.latest(db,now),now))
        for sample in steward.samples(db):
            if (sample["alias"],sample["period"],sample["unit"])==("official","balance","fen"):
                rows[-1].update(value=f"余额 ¥{sample['remaining']/100:.2f}",expires=sample["expires"],
                                note="派工余额采样 · "+steward.stamp(sample["observed"]),stale=now>=sample["expires"])
        calls,warning=resource_desk.calls(db,home,day)
        settings=resource_desk.settings(db,home,full=True)
    rows.extend(devices())
    import estate
    try:
        assets=estate.read(home)["assets"]
    except (sqlite3.Error,OSError,ValueError):
        assets=[]
    from cloud_status import NODES
    for key,name in NODES.items():
        asset=next((a for a in assets if a["kind"]=="云服务器" and a["name"]==name),None)
        note=asset["detail"].split(" · 未探测")[0] if asset else "腾讯云"
        rows.append(dict(row("devices",name,"待查询",note),node=key))
    rows.extend(databases(home))
    rows.extend(services())
    return dict(rows=rows,observed=steward.stamp(now),calls=calls,warning=warning,settings=settings)
