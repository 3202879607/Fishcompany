"""Session-bound local memory. Only ciphertext and routing metadata enter SQLite."""
from contextlib import contextmanager
from datetime import date
import hashlib
import hmac
import json
import os
from pathlib import Path
import re
from tempfile import TemporaryDirectory

from nacl.exceptions import CryptoError
from nacl.secret import Aead

import business
from core import resources
from data import vault
import governance
from knowledge_query import query as knowledge_query
from memory_policy import visible


SCHEMA="""
CREATE TABLE IF NOT EXISTS memory_versions(
 owner TEXT NOT NULL, name TEXT NOT NULL, version INTEGER NOT NULL CHECK(version>0),
 payload BLOB NOT NULL, created INTEGER NOT NULL DEFAULT(unixepoch()),
 PRIMARY KEY(owner,name,version));
CREATE TABLE IF NOT EXISTS memory_grants(
 owner TEXT NOT NULL,name TEXT NOT NULL,version INTEGER NOT NULL,reader TEXT NOT NULL,
 PRIMARY KEY(owner,name,version,reader),
 FOREIGN KEY(owner,name,version) REFERENCES memory_versions);
CREATE INDEX IF NOT EXISTS memory_reader ON memory_grants(reader);
CREATE TABLE IF NOT EXISTS memory_log(
 seq INTEGER PRIMARY KEY, actor TEXT NOT NULL, owner TEXT NOT NULL, name TEXT NOT NULL,
 action TEXT NOT NULL, version INTEGER NOT NULL, peer TEXT, at INTEGER DEFAULT(unixepoch()));
"""


def encode(value):
    return json.dumps(value,separators=(",",":"),ensure_ascii=True)


def principal(db,task,session):
    governance.allowed(db,task)
    project,epoch=db.execute("SELECT project,epoch FROM mandates WHERE task=?",(task,)).fetchone()
    return encode([project,task,session,epoch])


def log(db,actor,owner,name,action,version,peer=None):
    db.execute("""INSERT INTO memory_log(actor,owner,name,action,version,peer)
                VALUES(?,?,?,?,?,?)""",(actor,owner,name,action,version,peer))


@contextmanager
def access(c):
    with c.db(True) as db:
        session,task,_=resources.identity(db)
        owner=principal(db,task,session)
        key=vault.secret(c.path.parent)
        box=Aead(hmac.digest(key,b"Fishcompany/memory/v1","sha256"))
        try:
            yield db,owner,box
        except CryptoError:
            raise ValueError("记忆认证失败") from None


def check(name,version):
    if (type(name)!=str or not re.fullmatch("[a-z][a-z0-9_.-]{0,63}",name)
            or type(version)!=int or not 0<=version<2**63-1):
        raise ValueError("记忆编号或版本无效")


def head(db,owner,name,expected):
    check(name,expected)
    last=db.execute("SELECT max(version) FROM memory_versions WHERE owner=? AND name=?",
                    (owner,name)).fetchone()[0] or 0
    if last!=expected:
        raise ValueError("记忆版本冲突")


def unpack(box,owner,name,version,payload):
    return json.loads(box.decrypt(payload,encode([owner,name,version]).encode()))


def read(db,box,owner,name,version):
    check(name,version)
    row=db.execute("SELECT payload FROM memory_versions WHERE owner=? AND name=? AND version=?",
                   (owner,name,version)).fetchone()
    if not row:
        raise ValueError("记忆不可用")
    return unpack(box,owner,name,version,row[0])


def append(db,box,owner,name,expected,data,action):
    head(db,owner,name,expected)
    version=expected+1
    payload=bytes(box.encrypt(encode(data).encode(),encode([owner,name,version]).encode()))
    db.execute("INSERT INTO memory_versions(owner,name,version,payload) VALUES(?,?,?,?)",
               (owner,name,version,payload))
    db.execute("DELETE FROM memory_grants WHERE owner=? AND name=?",(owner,name))
    log(db,owner,owner,name,action,version)
    return dict(name=name,version=version)


def put(c,name,expected,body,*,batch=None,course=None):
    if (type(body)!=str or not body.strip() or len(body.encode())>8192 or "\0" in body or
            re.search(r"(?i)sk-[\w-]{15,}|-----BEGIN [\w ]*PRIVATE KEY|authorization:\s*bearer|(?:api_key|password)\s*=",body)):
        raise ValueError("正文为空、超限或疑似含凭据")
    with access(c) as (db,owner,box):
        source=None
        if batch is not None or course is not None:
            if type(course)!=int or course<0 or type(batch)!=int:
                raise ValueError("需要知识批次及课程序号")
            active,view=business.snapshot(db)
            items=knowledge_query(dict(view,active=active),"courses",batch=batch,offset=course,limit=1)["items"]
            if not items:
                raise ValueError("课程不存在")
            source=dict(batch=batch,course=course,sha=hashlib.sha256(items[0]["url"].encode()).hexdigest())
        return append(db,box,owner,name,expected,dict(body=body,source=source),"put")


def withdraw(c,name,expected):
    with access(c) as (db,owner,box):
        if not read(db,box,owner,name,expected):
            raise ValueError("已撤回")
        return append(db,box,owner,name,expected,None,"withdraw")


def reader_id(c):
    with access(c) as (_,owner,_box):
        return hashlib.sha256(owner.encode()).hexdigest()


def share(c,name,version,target,*,recipient=None,revoke=False):
    with access(c) as (db,owner,box):
        head(db,owner,name,version)
        if not read(db,box,owner,name,version):
            raise ValueError("记忆不可用")
        if revoke:
            db.execute("""DELETE FROM memory_grants WHERE owner=? AND name=? AND
                          json_extract(reader,'$[1]')=?""",(owner,name,target))
        else:
            rows=db.execute("""SELECT session FROM bindings JOIN tasks ON id=task
                               WHERE task=? AND state='进行中'""",(target,)).fetchall()
            if len(rows)!=1 or target==json.loads(owner)[1]:
                raise ValueError("目标必须是唯一绑定的另一进行中事项")
            reader=principal(db,target,rows[0][0])
            if recipient!=hashlib.sha256(reader.encode()).hexdigest():
                raise ValueError("接收方身份已变或未经核对")
            db.execute("INSERT OR IGNORE INTO memory_grants VALUES(?,?,?,?)",(owner,name,version,reader))
        log(db,owner,owner,name,"revoke" if revoke else "grant",version,target)


def search(c,query):
    if type(query)!=str or not query.strip() or len(query.encode())>512:
        raise ValueError("检索词无效")
    with access(c) as (db,actor,box):
        rows=[]
        grants=set()
        sources={}
        reader=tuple(json.loads(actor))
        # Filter by exact principal and current head before decrypting.
        for owner,name,v,payload in db.execute("""
            SELECT m.owner,m.name,m.version,m.payload FROM memory_versions m
            JOIN mandates a ON a.task=json_extract(m.owner,'$[1]')
            JOIN tasks t ON t.id=a.task
            WHERE a.project=json_extract(m.owner,'$[0]') AND a.epoch=json_extract(m.owner,'$[3]')
            AND NOT a.paused AND a.expires>=? AND t.state='进行中'
            AND (m.owner=? OR EXISTS(SELECT 1 FROM memory_grants g WHERE
                (g.owner,g.name,g.version,g.reader)=(m.owner,m.name,m.version,?)))
            AND m.version=(SELECT max(version) FROM memory_versions
                WHERE owner=m.owner AND name=m.name)""",(date.today().isoformat(),actor,actor)):
            data=unpack(box,owner,name,v,payload)
            who=tuple(json.loads(owner))
            rows.append((who,name,v,data["body"] if data else None))
            if who!=reader:
                grants.add((who,name,v,reader))
            sources[who,name]=data and data["source"]
        result=[]
        for who,name,v,body in visible(rows,reader,grants,query)[:50]:
            log(db,actor,encode(who),name,"read",v)
            result.append(dict(project=who[0],task=who[1],name=name,version=v,body=body,source=sources[who,name]))
        log(db,actor,actor,"","search",len(result))
        return result


def history(c,name):
    check(name,0)
    with access(c) as (db,owner,box):
        events=[dict(r) for r in db.execute("""SELECT seq,action,version,at,
            coalesce(peer,json_extract(actor,'$[1]')) AS task FROM memory_log
            WHERE owner=? AND name=? ORDER BY seq""",(owner,name))]
        log(db,owner,owner,name,"history",0)
        return events


def rollback(c,name,expected,version):
    with access(c) as (db,owner,box):
        data=read(db,box,owner,name,version)
        if not data:
            raise ValueError("不能恢复撤回标记")
        return append(db,box,owner,name,expected,data,f"rollback:{version}")


def snapshot_path(c,token):
    if type(token)!=str or not re.fullmatch("[0-9a-f]{32}",token):
        raise ValueError("快照编号无效")
    return c.path.parent/f"memory-{token}.enc"


def decode_snapshot(c,box,owner,name,token):
    path=snapshot_path(c,token)
    if path.is_symlink() or not path.is_file() or path.stat().st_size>64*1024*1024:
        raise ValueError("快照不可用")
    raw=box.decrypt(path.read_bytes(),encode(["snapshot",owner,name,token]).encode())
    data=json.loads(raw)
    for version,payload in enumerate(data["versions"],1):
        unpack(box,owner,name,version,bytes.fromhex(payload))
    return data


def backup(c,name,expected):
    with access(c) as (db,owner,box):
        head(db,owner,name,expected)
        if not expected:
            raise ValueError("无可备份版本")
        versions=[r[0].hex() for r in db.execute("""SELECT payload FROM memory_versions
            WHERE owner=? AND name=? ORDER BY version""",(owner,name))]
        if len(versions)!=expected:
            raise ValueError("版本链不完整")
        events=[dict(r) for r in db.execute("""SELECT seq,version,action,at FROM memory_log
            WHERE owner=? AND name=? ORDER BY seq""",(owner,name))]
        token=os.urandom(16).hex()
        raw=encode(dict(versions=versions,events=events)).encode()
        if len(raw)>64*1024*1024-64:
            raise ValueError("快照超限")
        sealed=box.encrypt(raw,encode(["snapshot",owner,name,token]).encode())
        dest=snapshot_path(c,token)
        with TemporaryDirectory(dir=c.path.parent) as tmp:
            stage=Path(tmp)/"sealed"
            with stage.open("xb") as f:
                os.fchmod(f.fileno(),0o600)
                f.write(sealed)
                f.flush()
                os.fsync(f.fileno())
            os.link(stage,dest)
        decode_snapshot(c,box,owner,name,token)
        log(db,owner,owner,name,"backup",expected)
        return dict(snapshot=token,versions=expected,events=len(events),sha=hashlib.sha256(sealed).hexdigest())


def restore(c,name,expected,token,version):
    """Recover a selected version as a fresh head. Never import a historical grant."""
    with access(c) as (db,owner,box):
        head(db,owner,name,expected)
        check(name,version)
        data=decode_snapshot(c,box,owner,name,token)
        if not 1<=version<=len(data["versions"]):
            raise ValueError("快照版本不存在")
        chosen=unpack(box,owner,name,version,bytes.fromhex(data["versions"][version-1]))
        if not chosen:
            raise ValueError("不能恢复撤回标记")
        if expected==0:
            # Fresh ledger only: reconstruct the authenticated chain, never the ACL.
            db.execute("DELETE FROM memory_grants WHERE owner=? AND name=?",(owner,name))
            for n,payload in enumerate(data["versions"],1):
                db.execute("INSERT INTO memory_versions(owner,name,version,payload) VALUES(?,?,?,?)",
                           (owner,name,n,bytes.fromhex(payload)))
            for event in data["events"]:
                log(db,owner,owner,name,f"archived:{event['at']}:{event['action']}",event["version"])
            expected=len(data["versions"])
        return append(db,box,owner,name,expected,chosen,f"restore:{token}:{version}")


def carry(c,task,name,version):
    """Explicitly bring one live head forward within the same project and session."""
    with access(c) as (db,owner,box):
        project,current,session,_=json.loads(owner)
        source=principal(db,task,session)
        if (task==current or json.loads(source)[0]!=project or not db.execute(
                "SELECT 1 FROM tasks WHERE id=? AND state IN ('待所有者验收','待质量复验','已验收')",(task,)).fetchone()):
            raise ValueError("不可接续该事项")
        head(db,source,name,version)
        data=read(db,box,source,name,version)
        if not data:
            raise ValueError("记忆已经撤回")
        log(db,owner,source,name,"carry",version,current)
        return append(db,box,owner,name,0,data,f"carry:{task}:{version}")
