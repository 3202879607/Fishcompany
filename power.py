"""One company policy with optimistic concurrency across all open assignments."""
from economy import digest, HIGH, LOCAL
from deepseek import MODEL
import json

MODES=("performance","balanced","economy")
SPECIAL={}

SCHEMA="""
CREATE TABLE IF NOT EXISTS power_history(
 epoch INTEGER PRIMARY KEY, mode TEXT NOT NULL CHECK(mode IN ('performance','balanced','economy')),
 changed TEXT DEFAULT(datetime('now','localtime')));
"""


def migrate(db):
    """Expand both legacy CHECK constraints in one write transaction."""
    for table,columns in (("power_history","epoch,mode,changed"),("work_modes","task,mode")):
        ddl=db.execute("SELECT sql FROM sqlite_master WHERE type='table' AND name=?",(table,)).fetchone()[0]
        if "'balanced'" in ddl:
            continue
        updated=ddl.replace("'performance'","'performance','balanced'")
        if updated==ddl:
            raise ValueError("未知模式表结构")
        db.execute(f"ALTER TABLE {table} RENAME TO {table}_previous")
        db.execute(updated)
        db.execute(f"INSERT INTO {table}({columns}) SELECT {columns} FROM {table}_previous")
        db.execute(f"DROP TABLE {table}_previous")


def departments(db):
    if db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='department_history'").fetchone():
        row=db.execute("SELECT epoch,config FROM department_history ORDER BY epoch DESC LIMIT 1").fetchone()
        if row:
            return row[0],json.loads(row[1])
    return 0,{}


def effective(db,task,mode,field):
    result=routes(mode,field)
    if task not in SPECIAL and field in ("backend","frontend","designer","knowledge"):
        _,config=departments(db)
        if config:
            from dept_rules import resolve
            for step in ("implement","selfcheck"):
                result[step]={"gpt":HIGH,"ds":MODEL}[resolve(config,mode,field,step)]
        from fishcore import override
        for step in ("implement","selfcheck"):
            rule=override(db,task,mode,field,step)
            if rule:
                result[step]={"gpt":HIGH,"ds":MODEL}[rule["model"]]
    return result


def policy(db):
    row=db.execute("SELECT epoch,mode FROM power_history ORDER BY epoch DESC LIMIT 1").fetchone()
    epoch,mode=tuple(row) if row else (0,"economy")
    tasks=[list(r) for r in db.execute("""SELECT t.id,t.revision,w.mode FROM tasks t
            LEFT JOIN work_modes w ON w.task=t.id WHERE t.state='进行中' ORDER BY t.id""")]
    dedicated=[t for t,_,_ in tasks if t in SPECIAL or t=="F99"]
    generation,config=departments(db)
    scopes={task:roles.split(",") for task,roles in db.execute(
        "SELECT m.task,m.roles FROM mandates m JOIN tasks t ON t.id=m.task WHERE t.state='进行中' ORDER BY m.task")}
    duty_version=0
    if db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='duty_history'").fetchone():
        duty_version=db.execute("SELECT coalesce(max(id),0) FROM duty_history").fetchone()[0]
    return dict(mode=mode,departments=config,scopes=scopes,version=digest(json.dumps(
                ["professional-v4",epoch,tasks,dedicated,generation,config,scopes,duty_version])),
                active=tasks,dedicated=dedicated)


def configure(company,config,version):
    from dept_rules import validate,resolve,PREPARATION
    validate(config)
    with company.db(True) as db:
        old=policy(db)
        if old["version"]!=version or db.execute("SELECT 1 FROM runs WHERE state IN ('已派发','待核对')").fetchone():
            raise ValueError("请重新核对版本和在途请求")
        if old["departments"]==config:
            return old
        db.execute("""CREATE TABLE IF NOT EXISTS department_history(
            epoch INTEGER PRIMARY KEY,config TEXT NOT NULL,changed TEXT DEFAULT CURRENT_TIMESTAMP)""")
        body=json.dumps(config,sort_keys=True)
        db.execute("INSERT INTO department_history(config) VALUES(?)",(body,))
        for task,v,mode in old["active"]:
            if task in old["dedicated"]:
                continue
            roles=set(old["scopes"].get(task,())) & {"backend","frontend","designer","knowledge"}
            if any(resolve(old["departments"],mode,role,step)!=resolve(config,mode,role,step)
                   for role in roles for step in (*PREPARATION,"implement","selfcheck")):
                db.execute("UPDATE tasks SET revision=revision+1 WHERE id=?",(task,))
                company.record(db,task,f"部门设置 v{v+1}",body)
        return policy(db)


def switch(company,mode,version):
    if mode not in MODES:
        raise ValueError("无效模式")
    with company.db(True) as db:
        old=policy(db)
        if old["version"]!=version:
            raise ValueError("模式或事项版本已变，请刷新重新确认")
        if db.execute("SELECT 1 FROM runs WHERE state IN ('已派发','待核对')").fetchone():
            raise ValueError("仍有请求在途或待核对，未切换")
        changes=[(t,v) for t,v,m in old["active"] if m!=mode and t not in old["dedicated"]]
        if changes or old["mode"]!=mode:
            db.execute("INSERT INTO power_history(mode) VALUES(?)",(mode,))
        for task,v in changes:
            db.execute("INSERT OR REPLACE INTO work_modes VALUES(?,?)",(task,mode))
            db.execute("UPDATE tasks SET revision=revision+1 WHERE id=?",(task,))
            company.record(db,task,f"执行模式 v{v+1}",mode)
        return policy(db)


def routes(mode,field="backend"):
    from step_policy import routes as resolve
    return resolve(mode,HIGH,MODEL,LOCAL,field)


def excluded(task, area="ordinary"):
    """Keep the live special-mode registry separate from legacy entry rules."""
    from core.task_policy import excluded as check
    return check(task, SPECIAL, area)


