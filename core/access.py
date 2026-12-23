"""F63: bounded metadata reads, never user-selected files, queries or commands."""
from hashlib import sha256
import json
import os
from pathlib import Path
import shutil
import sqlite3
import stat

from core import resources as r
from data import catalog

PLUGIN=Path(__file__).resolve().parents[1]/".opencode/plugins/company/index.ts"
SCHEMA="""
CREATE TABLE IF NOT EXISTS metadata_reads(
 id INTEGER PRIMARY KEY, ticket INTEGER NOT NULL REFERENCES resource_requests,
 parent_ticket INTEGER REFERENCES resource_requests, started INTEGER NOT NULL,
 finished INTEGER, state TEXT NOT NULL CHECK(state IN ('pending','returned','failed','abandoned')));
CREATE UNIQUE INDEX IF NOT EXISTS metadata_pending ON metadata_reads(ticket) WHERE state='pending';
"""


def _guard(db,name,leases,database_only,*,fixed_index=None):
    from access_policy import required
    principal,task,rev=r.identity(db)
    epoch=db.execute("SELECT epoch FROM mandates WHERE task=?",(task,)).fetchone()[0]
    if type(name)!=str or type(leases) not in (tuple,list) or not 1<=len(leases)<=2:
        raise ValueError("需要受管编号和对应租约")
    row=db.execute("""SELECT a.metadata,a.project FROM asset_registry a
        JOIN resources r USING(name) WHERE name=? AND a.state='active'""",(name,)).fetchone()
    if not row or row["project"]!="COMPANY":
        raise ValueError("未启用的受管来源")
    meta=json.loads(row["metadata"])
    if fixed_index is not None:
        if (name not in fixed_index or fixed_index[name][0]!=meta or
                fixed_index[name][1] in ("blocked","deferred")):
            raise ValueError("资源声明不匹配或不可启用")
        names=(required(name,meta["kind"],meta["source_id"],meta.get("storage"))
               if meta["kind"]=="database" else (name,"managed.device.mac"))
    else:
        names=required(name,meta["kind"],meta["source_id"],meta.get("storage"))
    if len(names)!=len(leases) or (database_only and meta["kind"]!="database"):
        raise ValueError("资源类型或依赖租约不符")
    now=int(r.time())
    stamps=[]
    for resource,pair in zip(names,leases):
        if (type(pair) not in (list,tuple) or len(pair)!=2 or
                any(type(x)!=int or not 0<x<2**63 for x in pair)):
            raise ValueError("票号或代次不符")
        asset=db.execute("""SELECT a.version,a.metadata,r.kind FROM asset_registry a
            JOIN resources r USING(name) WHERE name=? AND a.project='COMPANY' AND a.state='active'""",
            (resource,)).fetchone()
        if not asset or asset["kind"]!=resource.split(".")[1]:
            raise ValueError("登记类型或状态不符")
        info=json.loads(asset["metadata"])
        if info["kind"]!=asset["kind"] or (
                not (fixed_index is not None and resource==name)
                and info["source_id"]!=resource.split(".",2)[2]):
            raise ValueError("资源来源与租约不符")
        held=r.advance(db,resource,now)
        if not held or tuple(held[k] for k in ("task","principal","revision","ticket","fence"))!=(
                task,principal,rev,*pair):
            raise ValueError("当前版本缺少有效资源或存储租约")
        stamps.append((resource,*asset,*pair))
    return (principal,task,rev,epoch,stamps),meta,now


def _tool():
    if PLUGIN.resolve(strict=True)!=PLUGIN:
        raise OSError
    fd=os.open(PLUGIN,os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK)
    with os.fdopen(fd,"rb") as file:
        before=os.fstat(fd)
        if not stat.S_ISREG(before.st_mode) or before.st_nlink!=1 or not 0<before.st_size<=1048576:
            raise OSError
        data=file.read(1048577)
        after=PLUGIN.lstat()
        if (len(data)!=before.st_size or not os.path.samestat(before,after)
                or before.st_ctime_ns!=after.st_ctime_ns or PLUGIN.resolve(strict=True)!=PLUGIN):
            raise OSError
        return dict(bytes=len(data),sha256=sha256(data).hexdigest(),executed=False)


def _read(home,meta):
    if meta["kind"]=="database":
        return catalog._schema(home,meta)
    if meta["kind"]=="tool":
        return _tool()
    key=meta["source_id"]
    root=catalog.ROOTS[key]
    if root.resolve(strict=True)!=root or (key!="mac" and not root.is_mount()):
        raise OSError
    before=root.stat()
    usage=shutil.disk_usage(root)
    if not os.path.samestat(before,root.stat()):
        raise OSError
    return dict(total_bytes=usage.total,free_bytes=usage.free)


def _start(db,name,ticket,parent,start):
    if db.execute("SELECT 1 FROM metadata_reads WHERE ticket=? AND state='pending'",(ticket,)).fetchone():
        raise ValueError("存在未决读取；核对后释放旧票重新申请")
    for pending,old in db.execute("""SELECT m.id,m.ticket FROM metadata_reads m
        JOIN resource_requests q USING(ticket) WHERE q.name=? AND m.state='pending'
        AND q.state NOT IN ('held','waiting')""",(name,)).fetchall():
        db.execute("UPDATE metadata_reads SET state='abandoned',finished=? WHERE id=?",(start,pending))
        r.event(db,old,start,"read-abandoned")
    seq=db.execute("""INSERT INTO metadata_reads(ticket,parent_ticket,started,state)
        VALUES(?,?,?,'pending')""",(ticket,parent,start)).lastrowid
    r.event(db,ticket,start,"read-start")
    return seq


def read(company,name,leases,*,database_only=False):
    if type(leases) not in (list,tuple) or not all(type(pair) in (list,tuple) for pair in leases):
        raise ValueError("无效租约")
    leases=tuple(tuple(pair) for pair in leases)
    with company.db(True) as db:
        token,meta,start=_guard(db,name,leases,database_only)
        ticket=leases[0][0]
        parent=leases[1][0] if len(leases)==2 else None
        seq=_start(db,name,ticket,parent,start)
    try:
        result=_read(company.path.parent,meta)
    except (OSError,ValueError,RuntimeError,sqlite3.Error,KeyError,ImportError):
        result=None
    with company.db(True) as db:
        try:
            current,_,now=_guard(db,name,leases,database_only)
        except ValueError:
            # Do not strand a valid target ticket after losing its parent lease.
            current,now=None,max(start,int(r.time()))
        if current!=token or now-start>=30:
            result=None
        state="returned" if result is not None else "failed"
        if db.execute("""UPDATE metadata_reads SET finished=?,state=? WHERE id=? AND state='pending'""",
                      (now,state,seq)).rowcount!=1:
            raise ValueError("观察已失效")
        r.event(db,ticket,now,"read-"+state)
    if result is None:
        raise ValueError("读取失败或授权已变，未返回数据")
    return dict(name=name,read=seq,metadata=result)
