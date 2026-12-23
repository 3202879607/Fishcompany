"""Single-owner company. Roles may advise; only explicit local commands decide."""
from datetime import date
import os
import re
from pathlib import Path
import subprocess
import sys

from economy import ROLES, digest

SCHEMA = """
CREATE TABLE IF NOT EXISTS projects(
    id TEXT PRIMARY KEY,goal TEXT NOT NULL,lead TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS mandates(
    task TEXT PRIMARY KEY REFERENCES tasks,project TEXT NOT NULL REFERENCES projects,
    roles TEXT NOT NULL,expires TEXT NOT NULL,max_calls INTEGER NOT NULL,
    first_run INTEGER NOT NULL,epoch INTEGER NOT NULL,paused INTEGER NOT NULL DEFAULT 0);
CREATE TABLE IF NOT EXISTS evidence(
    task TEXT REFERENCES tasks,revision INTEGER,sha TEXT NOT NULL,proof TEXT NOT NULL,
    test_run INTEGER REFERENCES runs,review_run INTEGER REFERENCES runs,
    PRIMARY KEY(task,revision));
CREATE TABLE IF NOT EXISTS decisions(
    task TEXT REFERENCES tasks,revision INTEGER,choice TEXT,reason TEXT,
    PRIMARY KEY(task,revision));
CREATE TABLE IF NOT EXISTS bindings(
    session TEXT PRIMARY KEY,task TEXT REFERENCES tasks);
CREATE TABLE IF NOT EXISTS checks(
    task TEXT REFERENCES tasks,revision INTEGER,sha TEXT,build TEXT,report TEXT,
    PRIMARY KEY(task,revision,sha));
CREATE TABLE IF NOT EXISTS quality_scopes(
    task TEXT, revision INTEGER, sha TEXT, snapshot TEXT NOT NULL,
    PRIMARY KEY(task,revision,sha), FOREIGN KEY(task,revision,sha) REFERENCES checks);
CREATE TABLE IF NOT EXISTS quality_followup(
    task TEXT PRIMARY KEY REFERENCES tasks, revision INTEGER, reason TEXT NOT NULL,
    owner TEXT NOT NULL, source TEXT NOT NULL);
"""

ROOT=Path(__file__).resolve().parent
from core import shell_gate


def source_map():
    sources=sorted([*shell_gate.scripts(ROOT),*ROOT.glob("*.py"),ROOT/"requirements.txt",*ROOT.glob("web/*.js"),
                    ROOT/"CONSTITUTION.md",ROOT/"AGENTS.md", ROOT/"web/board.html",ROOT/"web/board.css",
                    *ROOT.glob("core/**/*.py"),*ROOT.glob("data/**/*.py"),*ROOT.glob("skills/*/SKILL.md")])
    return {str(p.relative_to(ROOT)):digest(p.read_bytes().decode()) for p in sources}


def fingerprint(files):
    return digest("\n".join(f"{name}:{value}" for name,value in files.items()))


def build_id():
    return fingerprint(source_map())


def verify(company,task,revision,summary,*,area=None,recheck=None):
    """Only the fixed repository test suite may produce a check receipt."""
    from squads import manifest
    with company.db() as db:
        if task_row(db,task,revision)["state"]!="进行中":
            raise ValueError("仅验证进行中的交付")
        allowed(db,task)
        pair=manifest(db,task,revision)
        from core import candidate_tree
        work=candidate_tree.lane(db,company,task,revision)
    if work:
        return candidate_tree.validate(company,task,revision,work,summary,pair,area,recheck)
    if candidate_tree.production(company):
        raise ValueError("须先建立独立工作区")
    from core import quality_gate
    sources=source_map()
    build=fingerprint(sources)
    scope=quality_gate.snapshot(sources,area) if area else None
    for path in shell_gate.scripts(ROOT):
        shell_gate.inspect(path)
    result=subprocess.run([sys.executable,"-m","unittest","discover","-v"],cwd=ROOT,
                          env={"PATH":os.defpath,"LANG":"en_US.UTF-8"},
                          capture_output=True,text=True,timeout=120)
    from core.verification_log import save
    log=save(company,task,revision,build,result)
    match=re.search(r"(?m)^Ran (\d+) tests? in", result.stderr)
    if result.returncode or not match or int(match[1])<1 or not result.stderr.strip().endswith("OK"):
        raise ValueError(f"测试未全部通过，原件退出码 {result.returncode}，请用 verify-log {task} {revision} {log['id']} 查阅")
    if not (quality_gate.compatible(scope,build,source_map()) if scope else build==build_id()):
        raise ValueError("验证中源码改变")
    report=f"版本 {build}，本仓隔离测试 {match[1]} 项通过。\n项目鱼说明：{summary}"
    if recheck:
        if area:
            raise ValueError("历史补验须全仓验证")
        with company.db() as db:
            report+="；"+quality_gate.recheck_marker(db,recheck)
    if scope:
        report+=f"；复验范围 {','.join(sorted(set(area)))} 及依赖、共享文件，范围指纹 {digest(scope)}"
    if pair:
        report="流程指纹 "+pair+"\n"+report
    sha=digest(report)
    with company.db(True) as db:
        task_row(db,task,revision)
        if pair!=manifest(db,task,revision):
            raise ValueError("验证期间流程变化")
        db.execute("INSERT OR IGNORE INTO materials VALUES(?,?,?)",(task,sha,report))
        db.execute("INSERT OR IGNORE INTO checks VALUES(?,?,?,?,?)",(task,revision,sha,build,report))
        if scope:
            db.execute("INSERT OR IGNORE INTO quality_scopes VALUES(?,?,?,?)",(task,revision,sha,scope))
    return dict(sha=sha,report=report,log=log)


def task_row(db,task,revision):
    row=db.execute("SELECT * FROM tasks WHERE id=? AND revision=?",(task,revision)).fetchone()
    if not row:
        raise ValueError("请核对事项版本")
    return row


def project(company, project, goal, lead):
    if not all(v.strip() for v in (project,goal,lead)):
        raise ValueError("请输入项目、目标和责任人")
    with company.db(True) as db:
        db.execute("INSERT INTO projects VALUES(?,?,?)",(project,goal,lead))


def mandate(company,task,revision,project,roles,expires,calls="scope",*,upload_target=None,upload_sha=None):
    import power
    research=False
    names=sorted(set(roles.split(",")))
    scoped=calls=="scope"
    ordinary=(task not in power.SPECIAL and task!="F99"
              and set(names)<={"backend","frontend","designer","tester","review","coordinator"}
              and ("coordinator" not in names or bool(set(names)&{"backend","frontend","designer"})))
    if scoped:
        if not research and not ordinary:
            raise ValueError("专项及非普通开发岗位须指定次数")
        calls=-1
    elif type(calls)!=int or not 0<=calls<=50:
        raise ValueError("次数不合规")
    if not set(names)<=ROLES.keys() or date.fromisoformat(expires)<date.today():
        raise ValueError("岗位、有效期或次数不合规")
    with company.db(True) as db:
        row=task_row(db,task,revision)
        from core import operations
        if ordinary and calls>0 and operations.policy(db)[1]:
            calls=-1
            scoped=True
        if row["state"]!="进行中":
            raise ValueError("仅可分工进行中的事项")
        old=db.execute("SELECT * FROM mandates WHERE task=?",(task,)).fetchone()
        if old and old["project"]!=project:
            raise ValueError("禁止变更已有归属")
        first=db.execute("SELECT coalesce(max(id),0) FROM runs").fetchone()[0]
        epoch=old["epoch"]+1 if old else 1
        if upload_target is not None or upload_sha is not None:
            from core.service_transfer import register_order
            if names!=["service"] or calls!=0 or task in power.SPECIAL or task=="F99":
                raise ValueError("登记上传仅限普通本机勤务单")
            register_order(company,db,task,revision,epoch,upload_target,upload_sha)
        db.execute("INSERT OR REPLACE INTO mandates VALUES(?,?,?,?,?,?,?,0)",
                   (task,project,",".join(names),expires,calls,first,epoch))
        limit="范围内不限次" if scoped else f"本轮最多 {calls} 次辅助调用"
        company.record(db,task,f"岗位范围 {epoch}",
                       f"{project} · {'、'.join(ROLES[n][0] for n in names)} · 截至 {expires} · {limit}，外发需逐轮确认")
        db.execute("UPDATE tasks SET revision=revision+1 WHERE id=?",(task,))


def suspend(company,task,revision):
    with company.db(True) as db:
        task_row(db,task,revision)
        if not db.execute("UPDATE mandates SET paused=1 WHERE task=? AND paused=0",(task,)).rowcount:
            raise ValueError("无可暂停分工")
        db.execute("UPDATE tasks SET revision=revision+1,state='进行中' WHERE id=?",(task,))
        company.record(db,task,f"暂停 v{revision}","停止新派发，在途仍需核对。恢复需重新指定岗位范围。")


def allowed(db,task,role=None,remote=False):
    m=db.execute("SELECT * FROM mandates WHERE task=?",(task,)).fetchone()
    if not m:
        raise ValueError("须先指定项目和岗位范围")
    if m["paused"] or date.fromisoformat(m["expires"])<date.today():
        raise ValueError("已暂停或过期")
    if role:
        if remote or role not in m["roles"].split(","):
            raise ValueError("不在本地岗位授权内")
        daily=False
        if m["max_calls"]!=-1 and db.execute("SELECT count(*) FROM runs WHERE task=? AND id>? AND (?=0 OR day=?)",
                      (task,m["first_run"],daily,date.today().isoformat())).fetchone()[0]>=m["max_calls"]:
            raise ValueError("岗位额度不足")


def submit(company,task,revision,sha,proof,test,review,routine=False,*,quality=False,owner=None,recheck=None,require_queue=False):
    from squads import FIELDS, groups, manifest
    from core import integration
    if not proof.strip() or test==review:
        raise ValueError("需要两份独立意见和实测证据")
    approval=integration.key(task,revision,sha,proof,test,review,routine,quality,owner,recheck)
    prior=integration.replay(company,task,revision,approval)
    if prior:
        return prior
    with integration.guard(company,task,revision,sha,test,review,approval,require_queue) as (db,managed):
        t=task_row(db,task,revision)
        allowed(db,task)
        if t["state"]!="进行中" or db.execute(
                "SELECT 1 FROM runs WHERE task=? AND state IN ('已派发','待核对')",(task,)).fetchone():
            raise ValueError("当前不可提交")
        material=db.execute("SELECT body FROM materials WHERE task=? AND sha=?",(task,sha)).fetchone()
        if not material or digest(material[0])!=sha:
            raise ValueError("交付物未固定")
        check=db.execute("SELECT build FROM checks WHERE task=? AND revision=? AND sha=?",
                         (task,revision,sha)).fetchone()
        from core import quality_gate
        if not check or not managed and not quality_gate.current(db,task,revision,sha,check[0]):
            raise ValueError("缺少当前代码的隔离验证回执")
        current=groups(db,task,revision)
        from core.dispatch_plan import complete
        complete(db,task,revision,current)
        roles=db.execute("SELECT roles FROM mandates WHERE task=?",(task,)).fetchone()[0].split(",")
        if not current and (set(roles)&(FIELDS-{"tester","review"}) or
                db.execute("SELECT 1 FROM squads WHERE task=?",(task,)).fetchone()):
            raise ValueError("专业交付须有当前版本的架构、实现、自查和独立测试")
        if managed and current and not material[0].startswith("流程指纹 "+manifest(db,task,revision)+"\n"):
            raise ValueError("最新专业流程与候选不符")
        if any(not db.execute("SELECT 1 FROM signatures WHERE squad=? AND sha=?",(team["id"],sha)).fetchone()
               for team in current):
            raise ValueError("尚有流程缺少同版复核")
        import power, squads
        routes=power.routes(squads.current_mode(db,task))
        for run,role,step in [(test,"tester","acceptance"),(review,"review","review")]:
            route=db.execute("SELECT step FROM model_routes WHERE run=?",(run,)).fetchone()
            if route and route[0]!=step:
                raise ValueError("单步工作不能替代正式验收或回审")
            if not db.execute("""SELECT 1 FROM runs WHERE task=? AND revision=? AND role=?
                    AND id=? AND state='已答复' AND material=? AND length(answer)>0 AND model=?
                    AND brief NOT LIKE '架构设计：%'""",
                    (task,revision,role,run,sha,routes[step])).fetchone():
                raise ValueError("缺同版、同材料的测试或回审意见")
        from core import quality_close
        if (owner or recheck) and not quality:
            raise ValueError("分离决策和复验请用质量终验入口")
        if quality:
            if routine or not {"tester","review"}<=set(roles) or not db.execute(
                    "SELECT 1 FROM bindings WHERE session=? AND task=?",(session_id(),task)).fetchone():
                raise ValueError("质量终验须绑定当前事项并授权两岗")
        elif routine:
            if type(routine) is not bool or not db.execute(
                    "SELECT 1 FROM bindings WHERE session=? AND task=?",(session_id(),task)).fetchone():
                raise ValueError("普通终验须绑定当前事项")
            quality_close.routine(db,t,sha,test,review,roles,proof,material[0])
        db.execute("INSERT INTO evidence VALUES(?,?,?,?,?,?)",(task,revision,sha,proof,test,review))
        company.record(db,task,f"交付 v{revision}",f"{proof} · 测试意见 #{test} / 回审 #{review}，"+
                       ("质量部终验" if routine or quality else "待所有者判断"))
        db.execute("UPDATE tasks SET revision=revision+1,state='待所有者验收' WHERE id=?",(task,))
        if quality:
            quality_gate.close(company,db,task,revision,sha,test,review,material[0],owner,recheck)
        elif routine:
            quality_close.accept(company,db,task,revision+1,
                                 f"普通交付双岗通过 #{test}/#{review} · {sha}，不授权发布或扩权")
    if managed:
        return dict(integration.replay(company,task,revision,approval),reused=False)


def decide(company,task,revision,choice,reason):
    if choice not in ("accept","return") or not reason.strip():
        raise ValueError("须提供所有者决定及理由")
    with company.db(True) as db:
        t=task_row(db,task,revision)
        if t["state"]!="待所有者验收":
            raise ValueError("没有待审交付")
        if choice=="accept" and db.execute("SELECT 1 FROM mandates WHERE task=?",(task,)).fetchone():
            receipt=db.execute("""SELECT build,sha FROM checks JOIN evidence USING(task,revision,sha)
                                WHERE task=? AND revision=?""",(task,revision-1)).fetchone()
            from core import quality_gate
            if not receipt or not quality_gate.current(db,task,revision-1,receipt[1],receipt[0]):
                raise ValueError("版本已变，须退回重新验证")
        state="已验收" if choice=="accept" else "进行中"
        if choice=="return":
            import power
            if task not in power.SPECIAL:
                db.execute("INSERT OR REPLACE INTO work_modes VALUES(?,?)",(task,power.policy(db)["mode"]))
        db.execute("INSERT INTO decisions VALUES(?,?,?,?)",(task,revision,choice,reason))
        company.record(db,task,f"所有者决定 v{revision}",f"{state} · {reason}")
        db.execute("UPDATE tasks SET state=?,revision=revision+1 WHERE id=?",(state,task))


def session_id():
    value=os.environ.get("OPENCODE_SESSION_ID","")
    if not value:
        raise ValueError("缺少当前 OpenCode 会话")
    return digest(value)


def bind(company,task):
    with company.db(True) as db:
        if task=="-":
            db.execute("DELETE FROM bindings WHERE session=?",(session_id(),))
        else:
            db.execute("INSERT OR REPLACE INTO bindings VALUES(?,?)",(session_id(),task))


def context(company):
    with company.db() as db:
        row=db.execute("""SELECT t.id,t.revision,t.state FROM tasks t JOIN bindings b
                        ON t.id=b.task WHERE b.session=?""",(session_id(),)).fetchone()
        if not row or not re.fullmatch("[A-Za-z0-9_-]{1,40}",row[0]):
            return {}
        import squads
        return dict(row,mode=squads.current_mode(db,row[0]))
