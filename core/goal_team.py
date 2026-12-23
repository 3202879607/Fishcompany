"""Bound sessions coordinate local work. Dispatch and payment stay with the original executors."""
import json
from core.goal.storage import has_table
from core.goal.encoding import encode
import re

import governance
import power
from core import coordination, goals, operations, quality_close, resources
from economy import digest


def register(commands):
    team=commands.add_parser("team",help="分解、领取和验收普通多步目标")
    ops=team.add_subparsers(dest="operation",required=True)
    for op in ("plan","board","claim","release","deliver","accept"):
        cmd=ops.add_parser(op)
        cmd.add_argument("task")
        cmd.add_argument("name")
        if op=="plan":
            cmd.add_argument("--part",dest="parts",action="append",required=True,
                             help="按步骤填写 岗位:估算分:前置编号列表，如 frontend:20:1,2")
            cmd.add_argument("--approve")
        elif op=="claim":
            cmd.add_argument("role")
            cmd.add_argument("intent",help="本单唯一领取请求号，续查复用")
            cmd.add_argument("--step",type=int,help="默认领取本岗首个可负担步骤")
        elif op in ("release","deliver"):
            cmd.add_argument("claim",help="原领取号")
            if op=="deliver":
                cmd.add_argument("run",type=int)
            cmd.add_argument("summary",help="可共享的退回理由或结果摘要")
        elif op=="accept":
            cmd.add_argument("check",help="含协作摘要的完整验证回执 SHA")
            cmd.add_argument("tester",type=int)
            cmd.add_argument("reviewer",type=int)


SCHEMA=(
    """CREATE TABLE IF NOT EXISTS goal_teams188(
      task TEXT NOT NULL,name TEXT NOT NULL,rev INTEGER NOT NULL,epoch INTEGER NOT NULL,
      leader TEXT NOT NULL,plan TEXT NOT NULL,seal TEXT NOT NULL,quality TEXT,
      PRIMARY KEY(task,name))""",
    """CREATE TABLE IF NOT EXISTS goal_claims188(
      task TEXT NOT NULL,name TEXT NOT NULL,step INTEGER NOT NULL,claim TEXT PRIMARY KEY,
      principal TEXT NOT NULL,intent TEXT NOT NULL,requested INTEGER,day TEXT NOT NULL,
      cost INTEGER NOT NULL,floor INTEGER NOT NULL,state TEXT NOT NULL,summary TEXT,
      run INTEGER UNIQUE REFERENCES runs,mark TEXT,created TEXT DEFAULT CURRENT_TIMESTAMP,
      FOREIGN KEY(task,name) REFERENCES goal_teams188, UNIQUE(task,intent),UNIQUE(task,name,mark))""",
    """CREATE UNIQUE INDEX IF NOT EXISTS goal_active188 ON goal_claims188(task,name,step)
       WHERE state!='released'""")


def exists(db,task,name):
    return bool(has_table(db, "goal_teams188")
                and db.execute("SELECT 1 FROM goal_teams188 WHERE task=? AND name=?",(task,name)).fetchone())


def parse(parts,steps):
    from core.goal.scheduling import ready
    if not isinstance(parts,list) or len(parts)!=len(steps):
        raise ValueError("每一步须有一份岗位分工")
    rows=[]
    for raw,title in zip(parts,steps):
        if type(raw)!=str or not re.fullmatch(
                r"(backend|designer|frontend):(0|[1-9]\d{0,5}):([1-9]\d?(,[1-9]\d?)*)?",raw,re.ASCII):
            raise ValueError("分工格式为 岗位:估算分:前置编号列表")
        role,cost,deps=raw.split(":")
        rows.append(dict(title=title,role=role,cost=int(cost),deps=list(map(int,deps.split(","))) if deps else []))
    if len({r["role"] for r in rows})<2:
        raise ValueError("协作至少需要两个专业岗位")
    try:
        ready([r["deps"] for r in rows],set(),set())
    except ValueError:
        raise ValueError("依赖编号无效、重复或存在循环，请重新核对") from None
    return rows


def balance(db):
    day=operations.today()
    spent,held=operations.totals(db,"项目",day)
    limit=operations.allowance(db,"项目",day)
    planned=0
    if has_table(db, "goal_claims188"):
        planned=db.execute("""SELECT coalesce(sum(c.cost),0) FROM goal_claims188 c
            JOIN goal_teams188 p USING(task,name) JOIN tasks t ON t.id=c.task
            JOIN mandates m ON m.task=t.id WHERE c.day=? AND c.state='busy' AND t.revision=p.rev
            AND t.state='进行中' AND m.epoch=p.epoch AND m.paused=0 AND m.expires>=?""",
            (day,governance.date.today().isoformat())).fetchone()[0]
    return dict(day=day,department="项目",limit=limit,spent=spent,held=held,planned=planned,
                available=max(0,limit-spent-held-planned))


def setup(db,view,principal,parts,approve=None):
    task,name,rev=view["task"],view["name"],view["revision"]
    from core.goal_drive import enrolled
    if enrolled(db,task,name):
        raise ValueError("请在独立阶段单下分工")
    if (view["state"]!="active" or view["recorded"] or
        db.execute("SELECT author FROM goal_events181 WHERE task=? AND name=? AND seq=1",
                   (task,name)).fetchone()[0]!=principal):
        raise ValueError("仅原建档会话可分解尚未收证的活动目标")
    rows=parse(parts,view["steps"])
    for role in {r["role"] for r in rows}|{"tester","review"}:
        governance.allowed(db,task,role)
    seal=digest(encode([task,name,rev,view["version"],view["epoch"],principal,rows]))
    old=exists(db,task,name) and db.execute("SELECT seal FROM goal_teams188 WHERE task=? AND name=?",(task,name)).fetchone()
    if old and old[0]!=seal:
        raise ValueError("已有分工，不得覆盖")
    if approve is None:
        return dict(task=task,name=name,revision=rev,objective=view["objective"],criterion=view["criterion"],
                    parts=rows,budget=balance(db),approve=seal)
    if seal!=approve:
        raise ValueError("计划变化，请重新预览")
    if not old:
        for ddl in SCHEMA:
            db.execute(ddl)
        db.execute("INSERT INTO goal_teams188 VALUES(?,?,?,?,?,?,?,NULL)",
                   (task,name,rev,view["epoch"],principal,encode(rows),seal))
    return dict(seal=seal,reused=bool(old))


def unresolved(db,task):
    return bool(db.execute("SELECT 1 FROM runs WHERE task=? AND state IN ('待核对','已派发')",(task,)).fetchone())


def snapshot(db,team,view,principal):
    from core.goal.scheduling import ready
    task,name=team["task"],team["name"]
    rows=json.loads(team["plan"])
    claims={c["step"]:c for c in db.execute(
        "SELECT * FROM goal_claims188 WHERE task=? AND name=? AND state!='released'",(task,name))}
    done={i for i,c in claims.items() if c["state"]=="done"}
    available=ready([r["deps"] for r in rows],done,set(claims)-done)
    money=balance(db)
    enabled=coordination.policy(db)["enabled"] and operations.policy(db)[1] and not unresolved(db,task)
    for i,r in enumerate(rows,1):
        r.update(step=i,waiting=[j for j in r["deps"] if j not in done])
        if i in claims:
            c=claims[i]
            r.update(state=c["state"],claim=c["claim"],mine=c["principal"]==principal,
                     summary=c["summary"],run=c["run"],day=c["day"])
        elif view["state"]!="active" or not enabled:
            r["state"]="hold"
        elif i not in available:
            r["state"]="blocked"
        elif r["cost"]>money["available"]:
            r["state"]="budget"
        else:
            r["state"]="ready"
    releases=[dict(row) for row in db.execute("""SELECT step,claim,summary FROM goal_claims188
        WHERE task=? AND name=? AND state='released' ORDER BY rowid DESC LIMIT 10""",(task,name))]
    board=dict(task=task,name=name,revision=team["rev"],state=view["state"],parts=rows,
               objective=view["objective"],criterion=view["criterion"],releases=releases,
               done=len(done),budget=money,quality=json.loads(team["quality"]) if team["quality"] else None)
    if len(done)==len(rows):
        payload=[team["seal"],[(claims[i]["run"],claims[i]["mark"],claims[i]["summary"])
                              for i in range(1,len(rows)+1)]]
        board["marker"]="Goal188:"+digest(encode(payload))
        board["evidence"]=[f"{r['step']}.{r['role']} #{r['run']} {r['summary']}" for r in rows]
        board["verification"]=board["marker"]+" "+" ".join(f"{r['role']}#{r['run']}" for r in rows)
    return board


def recommend_batch(db, view, principal):
    """Rebuild the next batch from the same snapshot, without claiming anything."""
    from core.goal.selection import plan_batch
    task,name=view["task"],view["name"]
    team=db.execute("SELECT * FROM goal_teams188 WHERE task=? AND name=?", (task,name)).fetchone()
    if (team["rev"],team["epoch"]) != (view["revision"],view["epoch"]):
        raise ValueError("分工版本已变")
    for role in {r["role"] for r in json.loads(team["plan"])} | {"tester","review"}:
        governance.allowed(db,task,role)
    board=snapshot(db,team,view,principal)
    rows=board["parts"]
    available=board["budget"]["available"]
    releases=dict(db.execute("""SELECT step,count(*) FROM goal_claims188
        WHERE task=? AND name=? AND state='released' GROUP BY step""",(task,name)))
    chosen=plan_batch(rows,available,releases)
    batch=[{k:rows[i-1][k] for k in ("step","role","title","cost")} for i in chosen]
    reconsider=[r["step"] for r in rows if r["state"]=="ready" and releases.get(r["step"],0)>=2]
    if batch:
        hint="建议领取："+ "、".join(f'{r["step"]}.{r["title"]}' for r in batch)
    elif any(r["state"]=="budget" for r in rows):
        hint="余额不足，停止新增领取建议"
    else:
        hint="没有可推荐步骤，核对在途、前置回执和调度状态"
    if reconsider:
        hint+="；多次退回，先复查分工和方法："+ "、".join(map(str,reconsider))
    return dict(batch=batch,available_fen=available,estimated_fen=sum(r["cost"] for r in batch),
                reconsider=reconsider,next=hint)


def take(db,team,board,principal,role,intent,step=None):
    task,name=team["task"],team["name"]
    goals.key(intent)
    if type(role)!=str or role not in {r["role"] for r in board["parts"]}:
        raise ValueError("岗位不在分工内")
    if step is not None and (type(step)!=int or not 1<=step<=len(board["parts"])):
        raise ValueError("步骤编号无效")
    old=db.execute("SELECT * FROM goal_claims188 WHERE task=? AND intent=?",(task,intent)).fetchone()
    if old:
        actual=board["parts"][old["step"]-1]["role"] if old["name"]==name else None
        if (old["principal"],actual,old["requested"])!=(principal,role,step):
            raise ValueError("领取请求号冲突")
        return assignment(board,old["step"],old["claim"],old["state"],True)
    governance.allowed(db,task,role)
    candidate=next((r for r in board["parts"] if r["role"]==role and r["state"]=="ready"
                    and (step is None or r["step"]==step)),None)
    if not candidate:
        raise ValueError("无可领步骤，请查依赖、当前占用、策略和项目部余额")
    number=candidate["step"]
    key="G188-"+digest(encode([team["seal"],number,intent,principal]))[:24]
    floor=db.execute("SELECT coalesce(max(id),0) FROM runs").fetchone()[0]
    db.execute("""INSERT INTO goal_claims188(task,name,step,claim,principal,intent,requested,day,cost,floor,state)
                  VALUES(?,?,?,?,?,?,?,?,?,?,'busy')""",
               (task,name,number,key,principal,intent,step,board["budget"]["day"],candidate["cost"],floor))
    return assignment(board,number,key,"busy",False)


def assignment(board,number,key,state,reused):
    part=board["parts"][number-1]
    inputs=[board["parts"][i-1] for i in part["deps"]]
    return dict(step=number,claim=key,state=state,reused=reused,role=part["role"],
                title=part["title"],objective=board["objective"],criterion=board["criterion"],
                estimated_fen=part["cost"],inputs=[dict(step=r["step"],summary=r["summary"],run=r["run"])
                                                  for r in inputs])


def finish(db,team,view,board,principal,claim,summary,run=None):
    task,name,rev=team["task"],team["name"],team["rev"]
    summary=goals.text(summary,120)
    c=db.execute("SELECT * FROM goal_claims188 WHERE task=? AND name=? AND claim=?",
                 (task,name,goals.key(claim))).fetchone()
    if not c or (c["principal"]!=principal and (run is not None or team["leader"]!=principal)):
        raise ValueError("仅原领取者交证或退回，原建档会话可撤回未完成领取")
    if c["state"]!="busy":
        if (c["run"],c["summary"])==(run,summary):
            return dict(state=c["state"],reused=True)
        raise ValueError("领取已结束")
    if unresolved(db,task):
        raise ValueError("在途或未知，须先核对原号")
    if run is None:
        db.execute("UPDATE goal_claims188 SET state='released',summary=? WHERE claim=?",(summary,claim))
        return dict(state="released",reused=False)
    part=board["parts"][c["step"]-1]
    source=db.execute("""SELECT r.brief,m.step,s.plan,s.principal FROM runs r
        JOIN model_routes m ON m.run=r.id LEFT JOIN seats a ON a.run=r.id
        LEFT JOIN squads s ON s.id=a.squad WHERE r.task=? AND r.revision=? AND r.role=?
        AND r.id=? AND r.id>? AND r.state='已答复'""",(task,rev,part["role"],run,c["floor"])).fetchone()
    if (not source or source["step"] not in ("implement","research","architecture")
            or source["principal"] not in (None,principal)
            or not re.search(r"(?<![a-zA-Z0-9_-])"+re.escape(claim)+r"(?![a-zA-Z0-9_-])",
                             source["plan"] or source["brief"] or "")):
        raise ValueError("须本单本版领取后、含领取号的原岗位正式实现、研读或架构回执")
    mark=goals.evidence(db,task,rev,f"run:{run}",False,0,part["role"],name)
    if db.execute("SELECT 1 FROM goal_claims188 WHERE run=? OR (task=? AND name=? AND mark=?)",
                  (run,task,name,mark)).fetchone():
        raise ValueError("回执或内容重复")
    db.execute("UPDATE goal_claims188 SET state='done',summary=?,run=?,mark=? WHERE claim=?",
               (summary,run,mark,claim))
    # Parallel results are durable immediately. Only append the contiguous prefix to V1.1.
    seq=view["version"]
    for i in range(view["recorded"]+1,len(board["parts"])+1):
        row=db.execute("SELECT * FROM goal_claims188 WHERE task=? AND name=? AND step=? AND state='done'",
                       (task,name,i)).fetchone()
        if not row:
            break
        seq+=1
        goals.append(db,task,name,seq,view["epoch"],row["principal"],digest(row["claim"]),
                     dict(action="record",revision=rev,note=row["summary"],proof=f"run:{row['run']}",
                          fingerprint=row["mark"],claim=row["claim"]))
    return dict(state="done",reused=False)


def accept(db,team,board,check,tester,reviewer):
    task,rev=team["task"],team["rev"]
    if (board["state"]!="review" or "marker" not in board or type(check)!=str
            or any(type(n)!=int or not 0<n<2**63 for n in (tester,reviewer))):
        raise ValueError("须全部交证并提供两岗回执")
    row=db.execute("""SELECT c.sha,c.report FROM checks c LEFT JOIN delivery_heads h USING(task,revision)
        WHERE c.task=? AND c.revision=? AND (h.sha IS NULL OR h.sha=c.sha)
        ORDER BY c.rowid DESC LIMIT 1""",(task,rev)).fetchone()
    if (not row or row[0]!=check or digest(row[1])!=check or board["verification"] not in row[1]):
        raise ValueError("须在最新完整验证说明中包含本目标协作摘要")
    if unresolved(db,task):
        raise ValueError("在途或待核，暂停验收")
    if not quality_close.receipts(db,task,rev,check,tester,reviewer)[0]:
        raise ValueError("质量双岗未通过")
    quality_close.full_report(db,row[1],tester,reviewer)
    receipt=dict(check=check,tester=tester,reviewer=reviewer)
    if board["quality"] and board["quality"]!=receipt:
        raise ValueError("已有质量结论")
    db.execute("UPDATE goal_teams188 SET quality=? WHERE task=? AND name=?",
               (encode(receipt),task,team["name"]))
    return dict(quality=receipt,reused=bool(board["quality"]))


def execute(company,task,name,operation,**args):
    goals.key(name)
    with company.db(operation!="board" and not (operation=="plan" and args.get("approve") is None)) as db:
        principal,bound,rev=resources.identity(db)
        if task!=bound or power.excluded(task, "drive"):
            raise ValueError("仅当前绑定普通交办可协作")
        if not has_table(db, "goal_events181"):
            raise ValueError("请先建立多步通用目标")
        view=goals.project(db,task,name)
        grant=db.execute("SELECT epoch,roles FROM mandates WHERE task=?",(task,)).fetchone()
        roles=set(grant["roles"].split(","))
        if (view["kind"]!="general" or grant["epoch"]!=view["epoch"]
                or view["role"] not in roles or not {"tester","review"}<=roles):
            raise ValueError("仅原委托且具备双质量岗的通用目标")
        if operation=="plan":
            return setup(db,view,principal,**args)
        if not exists(db,task,name):
            raise ValueError("请先确认协作计划")
        team=db.execute("SELECT * FROM goal_teams188 WHERE task=? AND name=?",(task,name)).fetchone()
        if (team["rev"]!=rev or team["epoch"]!=grant["epoch"]
                or not all(r["role"] in roles for r in json.loads(team["plan"]))):
            raise ValueError("版本或委托变化，停止协作")
        board=snapshot(db,team,view,principal)
        if operation=="board":
            return board
        if operation=="accept":
            if principal!=team["leader"]:
                raise ValueError("仅原建档会话可关联质量回执")
            return accept(db,team,board,**args)
        if operation=="claim":
            if view["state"]!="active":
                raise ValueError("当前状态不可领取")
            return take(db,team,board,principal,**args)
        if operation=="release" and "run" not in args:
            return finish(db,team,view,board,principal,**args)
        if (operation=="deliver" and type(args.get("run")) is int and 0<args["run"]<2**63
                and view["state"] in ("active","review")):
            return finish(db,team,view,board,principal,**args)
        raise ValueError("当前状态或回执不允许交证")
