"""Advance a bounded roadmap using installed, independently verified deliveries."""
from core.goal.encoding import encode
import json
from core.goal.storage import has_table
import re

import governance
import power
from core import coordination, goal_team, goals, operations, quality_close, resources, tracking
from economy import digest
from core.goal.lifecycle import decide

SCHEMA=(
    """CREATE TABLE IF NOT EXISTS goal_drives191(
        task TEXT NOT NULL,name TEXT NOT NULL,seal TEXT UNIQUE NOT NULL,plan TEXT NOT NULL,
        PRIMARY KEY(task,name))""",
    """CREATE TABLE IF NOT EXISTS goal_stages191(
        seal TEXT NOT NULL REFERENCES goal_drives191(seal),stage INTEGER NOT NULL,
        child TEXT NOT NULL UNIQUE REFERENCES tasks,PRIMARY KEY(seal,stage))""")


def enrolled(db,task,name):
    if has_table(db, "goal_drives191"):
        return db.execute("SELECT seal,plan FROM goal_drives191 WHERE task=? AND name=?",(task,name)).fetchone()


def marker(task,name,number):
    return f"Goal:{task}/{name}/{number}"


def stages(db,view,first,track,principal):
    task,name=view["task"],view["name"]
    if view["recorded"] or view["state"]!="active":
        raise ValueError("仅从尚未收证的活动目标开始")
    if first is not None:
        goals.key(first)
        if (first==task or power.excluded(first, "drive")
                or not db.execute("""SELECT 1 FROM events WHERE task=? AND source='立项'
                    AND session=? AND instr(note,?)=1 AND id>(
                        SELECT id FROM events WHERE task=? AND source='立项')""",
                    (first,principal,marker(task,name,1)+" ",task)).fetchone()):
            raise ValueError("首单须由同会话立项，且范围以原目标第一阶段标记和空格开头")
    rows=[dict(number=i,title=title,marker=marker(task,name,i),under=None)
          for i,title in enumerate(view["steps"],1)]
    for item in track or []:
        match=re.fullmatch(r"([1-9][0-9]?):([A-Z][A-Za-z0-9_-]*)",item)
        if not match or int(match[1])>len(rows) or not db.execute("SELECT 1 FROM tasks WHERE id=? AND state=? AND id NOT IN (SELECT child FROM tracking_links)",(match[2],"进行中")).fetchone():
            raise ValueError("须指定有效阶段和已登记的跟踪主单")
        row=rows[int(match[1])-1]
        if row["under"] or first and row["number"]==1:
            raise ValueError("不可重复指定或改挂首单")
        row["under"]=match[2]
    return rows


def receipt(db,child,rev,tag):
    if not tag:
        return None
    return delivery(db,child,rev,stage=tag)


def delivery(db,child,rev,*,stage=None):
    row=db.execute("""SELECT e.sha,e.test_run,e.review_run,c.report FROM evidence e
        JOIN checks c USING(task,revision,sha) JOIN installations i USING(task,revision,sha)
        JOIN decisions d ON d.task=e.task AND d.revision=e.revision+1 AND d.choice='accept'
        WHERE e.task=? AND e.revision=? AND (c.build=i.build OR EXISTS(
          SELECT 1 FROM combined_checks x WHERE x.task=e.task AND x.revision=e.revision
            AND x.sha=e.sha AND x.build=i.build))""",(child,rev-2)).fetchone()
    if not row or digest(row["report"])!=row["sha"]:
        return None
    sha,test,review,report=row
    if stage is not None:
        from core.goal.markers import matches
        scope=db.execute("SELECT note FROM events WHERE task=? AND source='立项' ORDER BY id LIMIT 1",
                         (child,)).fetchone()
        # A professional verification adds exactly one manifest header.
        body=re.sub(r"\A流程指纹 [a-f0-9]{64}\n", "", report, count=1)
        body=re.sub(r"\A工程验收 [a-f0-9]{64}\n", "", body, count=1)
        if not scope or not matches(body,stage,scope[0]):
            return None
    if not quality_close.receipts(db,child,rev-2,sha,test,review)[0]:
        return None
    quality_close.full_report(db,report,test,review)
    return dict(child=child,revision=rev-2,sha=sha,test=test,review=review)


def blocked(db,task,child):
    if not coordination.policy(db)["enabled"] or not operations.policy(db)[1]:
        return "统筹或自动派工关闭"
    if db.execute("SELECT 1 FROM runs WHERE task IN (?,?) AND state IN ('已派发','待核对')",
                  (task,child)).fetchone():
        return "先核对原号"
    if db.execute("SELECT 1 FROM quality_followup WHERE task IN (?,?) AND (owner!='' OR reason!='')",
                  (task,child)).fetchone():
        return "待决定或质量复验"
    if child and db.execute("SELECT 1 FROM mandates WHERE task=?",(child,)).fetchone():
        governance.allowed(db,child)
    day=operations.today()
    if sum(operations.totals(db,"项目",day))>=operations.allowance(db,"项目",day):
        return "项目部共享日额已用完"
    if db.execute("""SELECT 1 FROM budget_requests b JOIN operation_alerts a USING(id)
          WHERE a.task IN (?,?) AND a.day=? AND b.outcome IS NULL""",(task,child,day)).fetchone():
        return "等待预算决定"


def next_id(db):
    nums=[int(t[1:]) for t, in db.execute("SELECT id FROM tasks") if re.fullmatch(r"F[0-9]{1,9}",t)]
    return "F"+str(max([190,*nums])+1)


def check_relay(db,row):
    if digest(row["plan"]) != row["seal"] or row["phase"]!="ready":
        raise ValueError("接续已取消或记录已变")
    p=json.loads(row["plan"])
    task,name=p["task"],p["name"]
    prior=enrolled(db,task,name)
    view=goals.project(db,task,name)
    governance.allowed(db,task,p["role"])
    if (not prior or digest(prior["plan"])!=p["drive"] or prior["seal"]!=p["drive"]
            or view["state"]!="active" or view["next"].startswith("只读历史：")
            or view["version"]!=p["version"]+1 or view["recorded"]!=p["stage"]-1
            or view["revision"]!=json.loads(prior["plan"])["revision"]
            or p["day"]!=operations.today() or row["child"]!=p["child"]):
        raise ValueError("接续已暂停或过期")


def tick(company,db,view,plan,seal):
    task,name=view["task"],view["name"]
    result=dict(task=task,name=name,resume=seal,advanced=[])
    for _ in range(2):
        index=view["recorded"]
        result.update(state=view["state"],recorded=index,current=view["current"])
        if view["state"]!="active":
            return dict(result,action="hold",reason=view["next"])
        stage=plan["steps"][index]
        number,tag=stage["number"],stage["marker"]
        row=db.execute("""SELECT t.id,t.state,t.revision FROM goal_stages191 s JOIN tasks t ON t.id=s.child
                          WHERE seal=? AND stage=?""",(seal,number)).fetchone()
        child=row[0] if row else None
        status={"进行中":"open","已验收":"accepted"}.get(row[1],"other") if row else "missing"
        reason=blocked(db,task,child)
        proof=receipt(db,child,row[2],tag) if status=="accepted" and not reason else None
        action=decide(view["state"],status,bool(proof),bool(reason))
        if action=="hold":
            return dict(result,action=action,child=child,reason=reason or "阶段状态或完整质量证据待核")
        if action=="open":
            child=next_id(db)
            company.create_in(db,child,stage["title"],tag+" "+stage["title"]+"；独立委托、验证与双岗验收",
                              under=stage["under"])
            db.execute("INSERT INTO goal_stages191 VALUES(?,?,?)",(seal,number,child))
        if action in ("open","work"):
            return dict(result,action="work",child=child,marker=tag,created=action=="open",
                        next="核对当前委托和进度，验证说明须单独保留阶段标记；有后续阶段可在提交前用 goal relay 预订，未确认不自动派工")
        text=encode(proof)
        sha=digest(text)
        db.execute("INSERT OR IGNORE INTO materials VALUES(?,?,?)",(task,sha,text))
        goals.append(db,task,name,view["version"]+1,view["epoch"],plan["principal"],
                     digest(f"{seal}:{number}"),dict(action="record",revision=view["revision"],
                     note=f"{child} 已集成，测试 #{proof['test']}、回审 #{proof['review']}",
                     proof=sha,fingerprint=sha,delivery=proof))
        result["advanced"].append(proof)
        view=goals.project(db,task,name)
    raise ValueError("阶段映射异常")


def drive(company,task,name,first=None,track=None,approve=None,resume=None):
    goals.key(task)
    goals.key(name)
    with company.db(approve is not None or resume is not None) as db:
        principal,bound,rev=resources.identity(db)
        if bound!=task or power.excluded(task, "drive"):
            raise ValueError("仅当前绑定普通主单")
        if not has_table(db, "goal_events181"):
            raise ValueError("须先创建通用目标")
        if (has_table(db, "goal_stages191")
                and db.execute("SELECT 1 FROM goal_stages191 WHERE child=?",(task,)).fetchone()):
            raise ValueError("阶段单不得递归开立计划")
        view=goals.project(db,task,name)
        owner=db.execute("SELECT author FROM goal_events181 WHERE task=? AND name=? AND seq=1",
                         (task,name)).fetchone()[0]
        governance.allowed(db,task,view["role"])
        epoch=db.execute("SELECT epoch FROM mandates WHERE task=?",(task,)).fetchone()[0]
        if (owner!=principal or view["kind"]!="general" or view["epoch"]!=epoch
                or goal_team.exists(db,task,name)):
            raise ValueError("须原会话、原委托且未登记团队分工")
        prior=enrolled(db,task,name)
        if resume is not None:
            if (any(v is not None for v in (first,track,approve)) or not prior or prior[0]!=resume
                    or digest(prior[1])!=resume):
                raise ValueError("续办仅接受原确认摘要")
            plan=json.loads(prior[1])
            if plan["revision"]!=rev or plan["epoch"]!=epoch or plan["principal"]!=principal:
                raise ValueError("原授权已变化")
            return tick(company,db,view,plan,resume)
        if prior:
            if approve is not None:
                old=json.loads(prior[1])
                links=[f"{s['number']}:{s['under']}" for s in old["steps"] if s["under"]]
                if approve!=prior[0] or old["first"]!=first or sorted(track or [])!=sorted(links):
                    raise ValueError("已确认计划不可改参")
            return dict(task=task,name=name,resume=prior[0],next="使用 --resume 续办")
        if (first and has_table(db, "goal_drives191")
                and db.execute("""SELECT 1 FROM goal_drives191 WHERE task=?
                    UNION ALL SELECT 1 FROM goal_stages191 WHERE child=?""",(first,first)).fetchone()):
            raise ValueError("首单已关联其他计划")
        rows=stages(db,view,first,track,principal)
        plan=dict(task=task,name=name,revision=rev,epoch=epoch,version=view["version"],
                  principal=principal,first=first,steps=rows)
        raw=encode(plan)
        seal=digest(raw)
        if approve is None:
            return dict(task=task,name=name,revision=rev,first=first,steps=rows,approve=seal,
                        effect="逐阶段自动立项与收证；不委托、不派工、不发布")
        if approve!=seal:
            raise ValueError("计划变化，请重核")
        for ddl in SCHEMA:
            db.execute(ddl)
        db.execute("INSERT INTO goal_drives191 VALUES(?,?,?,?)",(task,name,seal,raw))
        if first:
            db.execute("INSERT INTO goal_stages191 VALUES(?,?,?)",(seal,1,first))
        return tick(company,db,view,plan,seal)
