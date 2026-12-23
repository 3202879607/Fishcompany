"""Local evidence journal. A checkpoint never grants execution authority."""
import json
from core.goal.storage import has_table
import re

import governance
from economy import digest
from core.goal.lifecycle import advance

LEARN = ("基线与导读", "隔离实操", "独立换题复测", "成果转化与验证")
NEXT = ("记录原问题、对照指标、项目版本及许可范围", "用授权样例复现，保留对照结果",
        "测试鱼另出新题，记录无提示复测回执", "提交本版验证回执，说明实际入口和未落地项")
SCHEMA = """CREATE TABLE IF NOT EXISTS goal_events181(
    task TEXT NOT NULL REFERENCES tasks, name TEXT NOT NULL, seq INTEGER NOT NULL,
    epoch INTEGER NOT NULL, author TEXT NOT NULL, request TEXT NOT NULL,
    payload TEXT NOT NULL, created TEXT DEFAULT CURRENT_TIMESTAMP,
    PRIMARY KEY(task,name,seq), UNIQUE(task,request))"""


def register(subs):
    p = subs.add_parser("goal", help="本机目标与学习证据；cycle/run 确认后可派发")
    commands = p.add_subparsers(dest="action", required=True)
    from core import project_workspace
    project_workspace.register(commands)
    relay=commands.add_parser("relay",help="确认一次验收后接续，默认仅预览")
    relay.add_argument("task")
    relay.add_argument("name")
    which=relay.add_mutually_exclusive_group(required=True)
    which.add_argument("--contract")
    which.add_argument("--status",action="store_true")
    which.add_argument("--resume")
    which.add_argument("--cancel")
    relay.add_argument("--expires")
    relay.add_argument("--approve")
    nxt=commands.add_parser("next",help="从原件规划当前动作，只读，不派工")
    nxt.add_argument("task")
    nxt.add_argument("name", nargs="?", help="省略时按处理顺序列出本单全部目标")
    worker=commands.add_parser("worker",help="预览并限时执行一个已确认的专业岗位契约")
    worker.add_argument("task")
    worker.add_argument("name")
    mode=worker.add_mutually_exclusive_group(required=True)
    mode.add_argument("--contract",help="同 handoff 的脱敏 JSON 文件")
    mode.add_argument("--resume",help="重启原执行计划")
    mode.add_argument("--status",action="store_true",help="只读本版执行进度")
    worker.add_argument("--delay",type=int,help="确认后延迟唤醒秒数，0–3600")
    worker.add_argument("--approve")
    worker.add_argument("--background",action="store_true",help="独立进程执行，继承当前绑定")
    drive=commands.add_parser("drive",help="预览阶段计划；确认后按独立质量回执自动推进")
    drive.add_argument("task")
    drive.add_argument("name")
    drive.add_argument("--first",help="已关联的第一阶段引导单")
    drive.add_argument("--track",action="append",help="指定展示归属，如 2:MAIN；不继承权限")
    drive.add_argument("--approve",help="确认阶段计划摘要")
    drive.add_argument("--resume",help="续办已确认的原计划")
    from core.goal_team import register as register_team
    register_team(commands)
    memory=commands.add_parser("memory",help="从目标原件重建各步记忆与建议")
    memory.add_argument("task")
    memory.add_argument("name")
    reuse=commands.add_parser("reuse",help="从同单另一目标的已验收阶段提取本机复查建议")
    reuse.add_argument("task")
    reuse.add_argument("name")
    reuse.add_argument("source")
    reuse.add_argument("stage",type=int)
    recap=commands.add_parser("recap",help="逐阶段核验持续目标交付，仅读取原件")
    recap.add_argument("task")
    recap.add_argument("name")
    run=commands.add_parser("run",help="预览并连续执行明确选定的学习计划")
    run.add_argument("task")
    group=run.add_mutually_exclusive_group(required=True)
    group.add_argument("--collect",nargs="+",help="一次收证：目标名=证据引用，最多八组")
    run.add_argument("--interactive",action="store_true",help="仅 --collect：终端预览后输入完整指纹确认")
    group.add_argument("--targets", nargs="+", help="按名称批量预览学习目标，最多八项，共用一次指纹确认")
    group.add_argument("--job",action="append",dest="jobs",help="单目标 JSON，可重复，最多八项")
    group.add_argument("--resume",dest="resume",help="续办原计划摘要")
    run.add_argument("--approve",help="确认整份预览指纹")
    run.add_argument("--wait",type=int,help="其他步骤先行后，模型票自动等候总秒数（0–600）")
    cycle=commands.add_parser("cycle",help="预览学习调度；--approve 确认本版计划")
    cycle.add_argument("task")
    cycle.add_argument("name")
    cycle.add_argument("--proof",action="append",dest="proofs",help="顺序提供已复核证据，可重复")
    cycle.add_argument("--public",dest="source",help="已确认可外发的本单公开材料摘要")
    cycle.add_argument("--lines",help="公开片段起止行，例如 1:3")
    cycle.add_argument("--approve")
    for action in ("list","show","create","record","retry","pause","resume","stop"):
        cmd = commands.add_parser(action)
        cmd.add_argument("task")
        if action == "list":
            continue
        cmd.add_argument("name", help="本交办内唯一的目标编号")
        if action == "show":
            continue
        cmd.add_argument("revision", type=int, help="当前交办版本")
        cmd.add_argument("request", help="本交办内唯一的操作编号，重试复用")
        if action == "create":
            cmd.add_argument("kind", choices=["learn","general"])
            cmd.add_argument("role")
            cmd.add_argument("objective")
            cmd.add_argument("criterion", help="可核验的完成条件")
            how=cmd.add_mutually_exclusive_group()
            how.add_argument("--step", action="append", dest="steps")
            how.add_argument("--auto-steps",action="store_true",help="本机按目标和验收条件拟定步骤")
        else:
            cmd.add_argument("version", type=int, help="最近读回的目标版本")
            cmd.add_argument("note", help="脱敏结论、失败原因或操作理由")
            if action == "record":
                cmd.add_argument("proof", help="本单材料摘要、run:编号 或 check:验证摘要")


def text(value, limit=320):
    if (type(value) is not str or not value.strip() or len(value)>limit
            or not value.isprintable()):
        raise ValueError("请用非空单行可共享摘要")
    return value.strip()


def key(value):
    if type(value) is not str or not re.fullmatch(r"[a-zA-Z0-9_-]{1,64}",value):
        raise ValueError("编号须为 1–64 位字母、数字、下划线或连字符")
    return value


def definition(kind, role, objective, criterion, steps=None,auto_steps=False):
    if auto_steps:
        if kind!="general" or steps is not None or auto_steps is not True:
            raise ValueError("自动拆解仅接受未指定步骤的通用目标")
        from core.goal_planning import propose
        steps=propose(text(objective),text(criterion))
    if kind == "learn" and steps is None:
        steps = list(LEARN)
    elif kind != "general" or not isinstance(steps,list) or not 1<=len(steps)<=32:
        raise ValueError("学习固定四轮；通用目标须提供 1–32 个 --step")
    steps = [text(s,80) for s in steps]
    if len(set(steps)) != len(steps):
        raise ValueError("步骤名称重复")
    return dict(kind=kind,role=key(role),objective=text(objective),criterion=text(criterion),steps=steps)


def evidence(db, task, rev, proof, learn, index, role, name):
    # Only reference receipts. No filesystem, credential or network access.
    if re.fullmatch(r"run:[1-9][0-9]{0,17}",proof):
        row=db.execute("""SELECT role,answer FROM runs WHERE task=? AND revision=?
            AND id=? AND state='已答复'""",(task,rev,int(proof[4:]))).fetchone()
        if not row or not (row["answer"] or "").strip():
            raise ValueError("缺本版有效答复")
        if has_table(db, "goal_calls182"):
            call=db.execute("SELECT action,name FROM goal_calls182 WHERE run=?",(int(proof[4:]),)).fetchone()
            if call and (call[0]!="guide" or index!=0 or row["role"]!=role or call[1]!=name):
                raise ValueError("出题或诊断不是学习证据，导读仅限第一轮")
        if learn and index==2:
            examiner="review" if role=="tester" else "tester"
            if row["role"]!=examiner:
                raise ValueError("独立换题须引用指定质量岗回执")
        fingerprint=digest(row["answer"].strip())
    elif re.fullmatch(r"check:[0-9a-f]{64}",proof):
        row=db.execute("""SELECT report FROM checks c WHERE task=? AND revision=? AND sha=?
                       AND NOT EXISTS(SELECT 1 FROM checks newer WHERE newer.task=c.task
                       AND newer.revision=c.revision AND newer.rowid>c.rowid)""",
                       (task,rev,proof[6:])).fetchone()
        if not row or digest(row[0])!=proof[6:]:
            raise ValueError("缺本版验证回执")
        fingerprint=digest(row[0].strip())
    else:
        row=db.execute("SELECT body FROM materials WHERE task=? AND sha=?",(task,proof)).fetchone()
        if not row or not row[0].strip() or digest(row[0])!=proof:
            raise ValueError("缺本单材料")
        fingerprint=digest(row[0].strip())
    if learn and ((index==2 and not proof.startswith("run:")) or
                  (index==3 and not proof.startswith("check:"))):
        raise ValueError("第三轮须独立质量岗答复，第四轮须本版验证回执")
    return fingerprint


def project(db,task,name):
    rows=db.execute("""SELECT seq,epoch,request,payload,created FROM goal_events181
        WHERE task=? AND name=? ORDER BY seq""",(task,name)).fetchall()
    if not rows:
        raise ValueError("目标不存在")
    state,index="active",0
    history=[]
    for r in rows:
        item=json.loads(r["payload"])
        if r["seq"]==1:
            spec=item["definition"]
        else:
            state,index=advance(state,index,len(spec["steps"]),item["action"])
        history.append(dict(item,version=r["seq"],request=r["request"],utc=r["created"]))
    step=spec["steps"][index] if state in ("active","paused") else None
    hint={"paused":"已暂停，保留当前步骤","review":"材料已齐，待独立验收","stopped":"已终止"}.get(state)
    if state=="active":
        hint=NEXT[index] if spec["kind"]=="learn" else step
        if spec["kind"]=="learn" and index==2 and spec["role"]=="tester":
            hint=hint.replace("测试鱼","评审鱼")
    status=db.execute("""SELECT t.revision,t.state,m.epoch FROM tasks t LEFT JOIN mandates m
                         ON m.task=t.id WHERE t.id=?""",(task,)).fetchone()
    try:
        governance.allowed(db,task,spec["role"])
        if status["state"]!="进行中" or status["epoch"]!=rows[0]["epoch"]:
            raise ValueError("交办已关闭或委托已改变")
    except ValueError as exc:
        if state in ("active","paused"):
            hint="只读历史："+str(exc)
    return dict(task=task,revision=status["revision"],name=name,**spec,state=state,version=rows[-1]["seq"],
                epoch=rows[0]["epoch"],recorded=index,current=step,next=hint,history=history)


def append(db,task,name,seq,epoch,principal,request,item):
    db.execute("""INSERT INTO goal_events181(task,name,seq,epoch,author,request,payload)
        VALUES(?,?,?,?,?,?,?)""",(task,name,seq,epoch,principal,request,json.dumps(item,ensure_ascii=False)))


def execute(company,action,task=None,name=None,revision=None,request=None,version=None,
            note=None,proof=None,*,expected_scope=None,**fields):
    if action=="workspace":
        from core import project_workspace
        def authorize(db):
            who=governance.session_id()
            row=db.execute("""SELECT t.revision,m.epoch FROM tasks t JOIN mandates m ON t.id=m.task
              JOIN bindings b ON t.id=b.task JOIN development d ON t.id=d.task AND t.revision=d.revision
              WHERE t.id=? AND t.state='进行中' AND b.session=? AND d.principal=?""",(task,who,who)).fetchone()
            if not row:
                raise ValueError("请绑定、委托并建立本版开发工作区")
            view=project(db,task,name)
            governance.allowed(db,task,view["role"])
            if view["kind"]!="general" or view["epoch"]!=row[1] or view["state"] not in ("active","review"):
                raise ValueError("须为原委托的有效通用目标")
            return [task,row[0],name,who,row[1]]
        return project_workspace.execute(company,authorize,**fields)
    if action=="next":
        from core.goal_planning import recommend
        return recommend(company,task,name)
    if action=="worker":
        from core.goal_worker import worker
        return worker(company,task,name,**fields)
    if action=="recap":
        from core.goal_reuse import recap
        return recap(company,task,name)
    if action=="reuse":
        from core.goal_reuse import reuse
        return reuse(company,task,name,**fields)
    if action=="drive":
        from core.goal_drive import drive
        return drive(company,task,name,**fields)
    if action=="team":
        from core.goal_team import execute as collaborate
        return collaborate(company,task,name,**fields)
    if action=="run":
        from core.goal_queue import run
        targets = fields.pop("targets", None)
        collect = fields.pop("collect", None)
        if collect is not None or targets is not None:
            if (fields.get("jobs") is not None or fields.get("resume") is not None
                    or collect is not None and targets is not None):
                raise ValueError("仅可选一种计划来源")
            from core.goal.collection import jobs
            items = jobs(collect) if collect is not None else [{"name": target} for target in targets]
            fields["jobs"] = [json.dumps(item, ensure_ascii=False) for item in items]
        return run(company,task,collect_only=collect is not None,**fields)
    if action=="memory":
        from core.goal_memory import recall
        return recall(execute(company,"show",task,name))
    if action=="cycle":
        from core.learning import cycle
        return cycle(company,task,name,**fields)
    write=action not in ("list","show")
    with company.db(write) as db:
        principal=governance.session_id()
        if not db.execute("SELECT 1 FROM bindings WHERE session=? AND task=?",
                          (principal,task)).fetchone():
            raise ValueError("请核对当前交办绑定")
        if write:
            if governance.task_row(db,task,revision)["state"]!="进行中":
                raise ValueError("交办已关闭")
            governance.allowed(db,task)
            epoch=db.execute("SELECT epoch FROM mandates WHERE task=?",(task,)).fetchone()[0]
            if expected_scope is not None and expected_scope!=(principal,task,revision,epoch):
                raise ValueError("绑定或委托已改变，请重新核对")
            db.execute(SCHEMA)
        elif not has_table(db, "goal_events181"):
            if action=="list":
                return []
            raise ValueError("目标不存在")
        if action=="list":
            result=[]
            for row in db.execute("SELECT name FROM goal_events181 WHERE task=? AND seq=1 ORDER BY name",(task,)):
                view=project(db,task,row[0])
                view.pop("history")
                result.append(view)
            return result
        key(name)
        if action=="show":
            return project(db,task,name)
        key(request)
        item=dict(action=action,revision=revision)
        if action=="create":
            item["definition"]=definition(**fields)
            role=item["definition"]["role"]
            seq=1
        else:
            view=project(db,task,name)
            role=view["role"]
            if view["epoch"]!=epoch:
                raise ValueError("原委托已改变，保留历史，另建目标")
            if type(version) is not int or version<1:
                raise ValueError("目标版本无效")
            seq=version+1
            item["note"]=text(note)
            if action=="record":
                item["proof"]=text(proof,80)
        governance.allowed(db,task,role)
        old=db.execute("SELECT * FROM goal_events181 WHERE task=? AND request=?",(task,request)).fetchone()
        if old:
            prior=json.loads(old["payload"])
            prior.pop("fingerprint",None)
            if (old["name"],old["seq"],old["epoch"],old["author"],prior)!=(name,seq,epoch,principal,item):
                raise ValueError("操作编号冲突")
            return dict(project(db,task,name),reused=True,applied=seq)
        if action in ("record","retry"):
            from core.goal_team import exists
            from core.goal_drive import enrolled
            if enrolled(db,task,name):
                raise ValueError("持续目标仅按已验收阶段推进")
            if exists(db,task,name):
                raise ValueError("协作目标请按领取号交证或退回")
        if action=="create":
            if db.execute("SELECT 1 FROM goal_events181 WHERE task=? AND name=?",(task,name)).fetchone():
                raise ValueError("目标编号重复")
        else:
            if version!=view["version"]:
                raise ValueError("目标已变化，请先读回")
            try:
                advance(view["state"],view["recorded"],len(view["steps"]),action)
            except ValueError:
                raise ValueError("当前状态不允许此操作") from None
            if action=="record":
                mark=evidence(db,task,revision,item["proof"],view["kind"]=="learn",
                              view["recorded"],role,name)
                if any(h.get("fingerprint")==mark for h in view["history"]):
                    raise ValueError("证据已使用")
                item["fingerprint"]=mark
        append(db,task,name,seq,epoch,principal,request,item)
        return dict(project(db,task,name),reused=False,applied=seq)
