"""Bounded learning cycles. Only approved inputs can reach a model."""
import json
import re

import governance
import power
from core import coordination, goals, operations, resources, goal_memory
from economy import digest
from core.goal.learning import advice, decide

SCHEMA = """CREATE TABLE IF NOT EXISTS goal_calls182(
    task TEXT NOT NULL, name TEXT NOT NULL, seq INTEGER NOT NULL,
    action TEXT NOT NULL, run INTEGER UNIQUE NOT NULL REFERENCES runs,
    PRIMARY KEY(task,name,seq),
    FOREIGN KEY(task,name,seq) REFERENCES goal_events181(task,name,seq))"""


def snapshot(db,task,name):
    goals.key(name)
    principal,bound,rev=resources.identity(db)
    if task!=bound or task in power.SPECIAL or task in ("F99","F178"):
        raise ValueError("只接受本会话绑定的普通学习交办")
    if not db.execute("SELECT 1 FROM sqlite_master WHERE name='goal_events181'").fetchone():
        raise ValueError("请先建立学习目标")
    view=goals.project(db,task,name)
    if view["kind"]!="learn":
        raise ValueError("仅调度四轮学习目标")
    governance.allowed(db,task,view["role"])
    if db.execute("SELECT epoch FROM mandates WHERE task=?",(task,)).fetchone()[0]!=view["epoch"]:
        raise ValueError("学习委托已改变")
    retries=0
    for event in reversed(view["history"]):
        if event["action"]=="record":
            break
        retries+=int(event["action"]=="retry")
    action=decide(view["state"],view["recorded"],retries,False)
    context=(name,rev,view["epoch"],view["version"],action,principal,
             operations.policy(db)[:2],coordination.policy(db)["epoch"])
    return view,retries,context


def current(db,task,context):
    name,rev,epoch,version,_,principal,policy,coord=context
    row=db.execute("""SELECT t.revision,m.epoch,m.paused,m.expires,MAX(g.seq)
        FROM tasks t JOIN mandates m ON m.task=t.id JOIN goal_events181 g ON g.task=t.id
        WHERE t.id=? AND g.name=? AND t.state='进行中' GROUP BY t.id""",(task,name)).fetchone()
    return bool(row and (row[0],row[1],row[2],row[4])==(rev,epoch,0,version)
                and db.execute("SELECT 1 FROM bindings WHERE task=? AND session=?",(task,principal)).fetchone()
                and operations.policy(db)[:2]==policy
                and coordination.policy(db)==dict(enabled=True,epoch=coord)
                and row[3]>=governance.date.today().isoformat())


def seal(fingerprint,context):
    return digest(json.dumps(["learning182",fingerprint,context]))


def assignment(view,action):
    if action=="guide" and view["role"] in ("backend","frontend","designer"):
        return view["role"],"research"
    if action=="exam":
        return ("review","evidence") if view["role"]=="tester" else ("tester","reproduce")
    if action=="judge":
        return "coordinator",None
    raise ValueError("该步骤须提供已复核的本机证据")


def authorize(db,task,context,role,stage,material,lines,maximum):
    view,_,expected=snapshot(db,task,context[0])
    action=expected[4]
    if context!=expected or (role,stage)!=assignment(view,action):
        raise ValueError("目标或派发步骤已改变")
    if not operations.policy(db)[1] or not coordination.policy(db)["enabled"]:
        raise ValueError("自动派工或统筹建议关闭")
    governance.allowed(db,task,role)
    if action=="judge":
        if not maximum or material or lines:
            raise ValueError("裁判仅接收本机计数")
        return ("学习反复停滞。按阶段、失败次数和已收材料数建议下一步。"
                "只答一个英文词：改换方法 revise、等待外部条件 wait、需人工决定 escalate。")
    if (maximum or not re.fullmatch(r"[0-9a-f]{64}",material or "")
            or not re.fullmatch(r"[1-9][0-9]{0,6}:[1-9][0-9]{0,6}",lines or "")):
        raise ValueError("仅限确认的公开片段及行段")
    if action=="guide":
        return ("针对公开片段给出基线、对照指标、可隔离实操的方法与失败反例。"
                +goal_memory.guide(view))
    return "仅据公开能力描述，另拟一道不同场景的无提示复测题。不要答案、提示或通过结论。"


def summary(db,task,context):
    view,retries,_=snapshot(db,task,context[0])
    reasons=[]
    for event in reversed(view["history"]):
        if event["action"]=="record":
            break
        if event["action"]=="retry":
            reasons.append(goal_memory.reason(event["note"]))
        if len(reasons)==3:
            break
    return json.dumps({"阶段":view["current"],"已收证据数":view["recorded"],
                       "本阶段失败次数":retries,"最近原因类别":reasons},ensure_ascii=False,sort_keys=True)


def claim(db,task,context,run):
    name,_,_,version,action=context[:5]
    db.execute(SCHEMA)
    if not db.execute("INSERT OR IGNORE INTO goal_calls182 VALUES(?,?,?,?,?)",
                      (task,name,version,action,run)).rowcount:
        raise ValueError("已登记派发，只核原回执")


def result(action,row):
    out=dict(action=action,run=row["id"],state=row["state"])
    if row["state"]!="已答复":
        return dict(out,next="停办，核对原回执")
    if action=="judge":
        word=advice(row["answer"])
        return dict(out,advice=word,next={"revise":"调整方法后复练","wait":"等待外部条件",
            "escalate":"交项目鱼核对","hold":"输出不合规，停止"}[word])
    return dict(out,answer=row["answer"],next="请复核导读" if action=="guide" else "待无提示作答与独立复核")


def batch(db,task,view,context,proofs,approve):
    name,rev,epoch,version,_,principal=context[:6]
    index=view["recorded"]
    if type(proofs) is not list or not 1<=len(proofs)<=4-index:
        raise ValueError("证据数量超出当前步骤")
    items=[]
    seen={e.get("fingerprint") for e in view["history"]}
    for ref in proofs:
        ref=goals.text(ref,80)
        mark=goals.evidence(db,task,rev,ref,True,index,view["role"],name)
        if mark in seen:
            raise ValueError("证据已使用")
        seen.add(mark)
        items.append(dict(revision=rev,action="record",note="已确认收集："+goals.LEARN[index],
                          proof=ref,fingerprint=mark))
        index+=1
    key=seal(digest(json.dumps([task,items])),context)
    if approve is None:
        return dict(action=decide(view["state"],view["recorded"],0,True),
                    steps=items,approve=key,model_calls=0)
    if approve!=key:
        raise ValueError("计划或证据已改变，请重新预览")
    operations.check_schedule(db)
    for offset,item in enumerate(items,1):
        goals.append(db,task,name,version+offset,epoch,principal,digest(f"{key}:{offset}"),item)
    return goals.project(db,task,name)


def cycle(company,task,name,proofs=None,source=None,lines=None,approve=None):
    with company.db(bool(proofs and approve)) as db:
        view,retries,context=snapshot(db,task,name)
        action=context[4]
        info=dict(action=action,version=view["version"],next=view["next"],retries=retries)
        if action=="hold":
            return info
        if db.execute("SELECT 1 FROM sqlite_master WHERE name='goal_calls182'").fetchone():
            if db.execute("""SELECT 1 FROM goal_calls182 c JOIN runs r ON r.id=c.run
                WHERE c.task=? AND c.name=? AND r.state IN ('待核对','已派发')""",
                (task,name)).fetchone():
                raise ValueError("有未核清的学习派发，先核对原号")
            old=db.execute("""SELECT r.id,r.state,r.answer,c.action FROM goal_calls182 c
                JOIN runs r ON r.id=c.run WHERE c.task=? AND c.name=? AND c.seq=?""",
                (task,name,view["version"])).fetchone()
            if old and (proofs is None or old["state"]!="已答复"):
                return result(old["action"],old)
        if proofs is not None:
            if source or lines:
                raise ValueError("收集证据和外发须分开")
            return batch(db,task,view,context,proofs,approve)
        if action=="wait" or (action!="judge" and not source and not lines):
            return info
        role,stage=assignment(view,action)
    options=dict(stage=stage,learning=context,approve=approve)
    if action=="judge":
        if source or lines:
            raise ValueError("裁判不接受外部材料")
        options.update(maximum=True,coordination_risk="routine")
    else:
        options.update(material=source,lines=lines,public_excerpt=action=="guide")
    if approve is not None and not approve:
        raise ValueError("确认指纹为空")
    reply=company.ask(task,role,"",**options)
    if approve is None:
        return dict(info,role=role,model_calls=1,**reply)
    return result(action,reply)
