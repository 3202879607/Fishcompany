"""Managed resource catalog. Permissions here only govern F51 ledger leases."""
import json
import re

from core import resources as r
from data import resource_inventory as inventory
import governance

SCHEMA="""
CREATE TABLE IF NOT EXISTS asset_registry(
 name TEXT PRIMARY KEY REFERENCES resources, project TEXT NOT NULL REFERENCES projects,
 manager TEXT NOT NULL, metadata TEXT NOT NULL, version INTEGER NOT NULL,
 state TEXT NOT NULL CHECK(state IN ('registered','active','frozen','retired')));
CREATE TABLE IF NOT EXISTS asset_grants(
 name TEXT REFERENCES asset_registry, task TEXT REFERENCES tasks, principal TEXT NOT NULL,
 epoch INTEGER NOT NULL, PRIMARY KEY(name,task));
CREATE TABLE IF NOT EXISTS asset_history(
 name TEXT REFERENCES asset_registry, version INTEGER, task TEXT REFERENCES tasks,
 action TEXT NOT NULL, state TEXT NOT NULL, target TEXT, at INTEGER NOT NULL,
 PRIMARY KEY(name,version));
CREATE TRIGGER IF NOT EXISTS asset_admission BEFORE INSERT ON resource_requests
 WHEN NEW.name GLOB 'managed.*' AND NOT EXISTS (
 SELECT 1 FROM asset_registry a JOIN mandates m ON m.task=NEW.task
 JOIN bindings b ON b.task=m.task AND b.session=NEW.principal
 WHERE a.name=NEW.name AND a.state='active' AND
 ((a.project=m.project AND a.manager=NEW.principal) OR EXISTS (
 SELECT 1 FROM asset_grants g WHERE g.name=a.name AND g.task=m.task
 AND g.epoch=m.epoch AND g.principal=NEW.principal)))
 BEGIN SELECT RAISE(ABORT,'managed resource denied'); END;
"""
KINDS=("device","server","disk","database","model","api","tool")


def actor(db,session,task):
    return db.execute("SELECT project FROM mandates WHERE task=?",(task,)).fetchone()[0],session


def allowed(db,name,session,task,operation="lease"):
    from asset_policy import permitted
    row=db.execute("SELECT * FROM asset_registry WHERE name=?",(name,)).fetchone()
    if not row:
        return False
    person=actor(db,session,task)
    grant=db.execute("""SELECT 1 FROM asset_grants g JOIN mandates m ON m.task=g.task
        WHERE g.name=? AND g.principal=? AND g.task=? AND g.epoch=m.epoch""",(name,session,task)).fetchone()
    return permitted(row["state"],(row["project"],row["manager"]),person,
                     {person} if grant else set(),operation)


def insert(db,name,item,who):
    session,task,_=who
    if not re.fullmatch(r"managed\.[a-z]+\.[a-z0-9_.-]+",name) or len(name)>80 or (
            item["kind"] not in KINDS or name.split(".")[1]!=item["kind"]):
        raise ValueError("受管编号或类型不符")
    metadata=json.dumps(item,sort_keys=True)
    old=db.execute("SELECT metadata FROM asset_registry WHERE name=?",(name,)).fetchone()
    if old:
        if old[0]!=metadata:
            raise ValueError("已有登记的来源变化")
        return False
    db.execute("INSERT INTO resources(name,kind,registered_by) VALUES(?,?,?)",(name,item["kind"],task))
    db.execute("INSERT INTO asset_registry VALUES(?,?,?,?,1,'registered')",
               (name,*actor(db,session,task),metadata))
    db.execute("INSERT INTO asset_history VALUES(?,1,?,'register','registered',NULL,?)",(name,task,int(r.time())))
    return True


def sync(company,approve=None):
    with company.db() as db:
        session,task,_=r.identity(db)
        if actor(db,session,task)[0]!="COMPANY":
            raise ValueError("仅公司核心组汇入目录")
    items=inventory.entries(company)
    summary=inventory.summary(items)
    if approve is None:
        return summary
    if approve!=summary["sha"]:
        raise ValueError("目录摘要已变")
    with company.db(True) as db:
        who=r.identity(db)
        if (session,task)!=who[:2] or not db.execute(
                "SELECT 1 FROM resources WHERE name='dataset.catalog'").fetchone():
            raise ValueError("目录授权变化")
        held=r.advance(db,"dataset.catalog",int(r.time()))
        if not held or tuple(held[k] for k in ("principal","task","revision"))!=who:
            raise ValueError("请先取得目录租约")
        prior={n for n, in db.execute("SELECT name FROM asset_registry WHERE name NOT LIKE 'managed.%.manual.%'")}
        if not prior<=items.keys():
            raise ValueError("登记缺件，禁止隐式移除")
        summary["added"]=sum(insert(db,n,i,who) for n,i in sorted(items.items()))
    return summary


def register(company,kind,key):
    if kind not in KINDS or type(key)!=str or not re.fullmatch("[a-z][a-z0-9_-]{0,39}",key):
        raise ValueError("只允许非敏感资源别名")
    name=f"managed.{kind}.manual.{key}"
    with company.db(True) as db:
        who=r.identity(db)
        added=insert(db,name,dict(kind=kind,source_id=key,catalog_state="手工登记"),who)
        if not allowed(db,name,*who[:2],"manage"):
            raise ValueError("登记冲突")
        return dict(name=name,added=added)


def change(company,name,version,action,target=None):
    from asset_policy import transition
    if type(version)!=int or version<1:
        raise ValueError("无效版本")
    with company.db(True) as db:
        session,task,_=r.identity(db)
        if not allowed(db,name,session,task,"manage"):
            raise ValueError("非当前资源管理会话或资源已退役")
        row=db.execute("SELECT * FROM asset_registry WHERE name=?",(name,)).fetchone()
        if row["version"]!=version:
            raise ValueError("资源版本冲突")
        state=row["state"]
        if action=="grant":
            if state!="active":
                raise ValueError("资源尚未启用")
            governance.allowed(db,target)
            identities=db.execute("""SELECT b.session,m.epoch FROM bindings b JOIN mandates m ON m.task=b.task
                JOIN tasks t ON t.id=b.task WHERE b.task=? AND t.state='进行中'""",(target,)).fetchall()
            if len(identities)!=1 or identities[0][0]==session:
                raise ValueError("目标须唯一绑定其他会话")
            if db.execute("SELECT 1 FROM asset_grants WHERE name=? AND task=?",(name,target)).fetchone():
                raise ValueError("请先撤回已有授权")
            db.execute("INSERT INTO asset_grants VALUES(?,?,?,?)",(name,target,*identities[0]))
        elif action=="revoke":
            if not db.execute("DELETE FROM asset_grants WHERE name=? AND task=?",(name,target)).rowcount:
                raise ValueError("未找到共享授权")
        else:
            if target is not None:
                raise ValueError("生命周期操作不允许目标")
            meta=json.loads(row["metadata"])
            if action=="activate" and meta.get("catalog_state") in (
                    "restricted","unavailable","待核实","已停用","规划中","登记启用（仅规划）"):
                raise ValueError("来源受限、未核实或停用，禁止启用")
            state=transition(state,action)
            if state!="active":
                db.execute("DELETE FROM asset_grants WHERE name=?",(name,))
        db.execute("UPDATE asset_registry SET version=version+1,state=? WHERE name=?",(state,name))
        now=int(r.time())
        db.execute("INSERT INTO asset_history VALUES(?,?,?,?,?,?,?)",
                   (name,version+1,task,action,state,target,now))
        r.advance(db,name,now)
        return dict(name=name,state=state,version=version+1)


def listing(company,kind=None):
    with company.db() as db:
        session,task,_=r.identity(db)
        result=[]
        for row in db.execute("""SELECT r.name,r.kind,r.fence,a.metadata,a.version,a.state FROM resources r
              LEFT JOIN asset_registry a USING(name) WHERE ? IS NULL OR r.kind=? ORDER BY r.name""",(kind,kind)):
            name=row["name"]
            item=dict(row)
            item["metadata"]=json.loads(row["metadata"]) if row["metadata"] else None
            item["policy"]="managed" if name.startswith("managed.") else "F51"
            item["can_manage"]=allowed(db,name,session,task,"manage")
            item["can_request"]=item["policy"]=="F51" or allowed(db,name,session,task)
            result.append(item)
        return result


def history(company,name):
    with company.db() as db:
        r.identity(db)
        return dict(lifecycle=[dict(x) for x in db.execute(
            "SELECT * FROM asset_history WHERE name=? ORDER BY version",(name,))],
            leases=[dict(x) for x in db.execute("""SELECT e.seq,e.ticket,e.action,e.at,q.task,q.fence
                FROM resource_events e JOIN resource_requests q USING(ticket)
                WHERE q.name=? ORDER BY e.seq""",(name,))])
