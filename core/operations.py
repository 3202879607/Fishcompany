"""FishCore operating policy; all funding reservations share the runs transaction."""
from contextvars import ContextVar
from datetime import datetime, timezone, timedelta
import json
import time
import uuid
from decimal import Decimal, ROUND_CEILING
from flash_cost import estimate

from economy import digest
from core.usage_ledger import charge
from core.limits import room
import power

CAPS = {"业务":2000, "质量":2000, "经营":2000, "项目":3000,"知识":2000}
AUTO = ContextVar("approved_contract", default=None)
GOAL_GUARD = ContextVar("goal_dispatch_guard", default=None)
SCHEDULE_GUARD = ContextVar("goal_schedule_guard", default=None)
PAYER = ContextVar("commissioning_department", default=None)
SCHEMA = """
CREATE TABLE IF NOT EXISTS operation_policy(
 version INTEGER PRIMARY KEY, enabled INTEGER NOT NULL, reason TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS department_holds(
 run INTEGER PRIMARY KEY REFERENCES runs, day TEXT NOT NULL, payer TEXT NOT NULL, amount INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS operation_alerts(
 id TEXT PRIMARY KEY,task TEXT,revision INTEGER,reason TEXT,day TEXT);
CREATE TABLE IF NOT EXISTS automatic_jobs(
 fingerprint TEXT PRIMARY KEY, task TEXT,revision INTEGER,field TEXT,payer TEXT,state TEXT,
 UNIQUE(task,revision,field));
CREATE TABLE IF NOT EXISTS auto_leases(
 job TEXT PRIMARY KEY REFERENCES automatic_jobs(fingerprint), owner TEXT NOT NULL, expires INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS auto_steps(
 run INTEGER PRIMARY KEY REFERENCES runs, job TEXT NOT NULL REFERENCES automatic_jobs(fingerprint));
CREATE TABLE IF NOT EXISTS operation_resolved(id TEXT PRIMARY KEY, resolved INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS squad_payers(squad INTEGER PRIMARY KEY REFERENCES squads, payer TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS budget_requests(
 id TEXT PRIMARY KEY REFERENCES operation_alerts, payer TEXT NOT NULL, need INTEGER NOT NULL,
 remaining INTEGER NOT NULL, outcome TEXT, extra INTEGER NOT NULL DEFAULT 0);
"""


def today():
    return datetime.now(timezone(timedelta(hours=8))).date().isoformat()


def policy(db):
    if db.execute("SELECT 1 FROM sqlite_master WHERE name='operation_policy'").fetchone():
        row = db.execute("SELECT * FROM operation_policy ORDER BY version DESC LIMIT 1").fetchone()
        if row:
            return tuple(row)
    return 0,0,""


def switch(company, version, enabled):
    if type(version) is not int or type(enabled) is not bool:
        raise ValueError("开关参数无效")
    with company.db(True) as db:
        current, active, reason = policy(db)
        if current != version:
            raise ValueError("状态已变，请刷新")
        if bool(active) != enabled:
            db.execute("INSERT INTO operation_policy(enabled,reason) VALUES(?,'')",(enabled,))
            if enabled and reason:
                db.execute("INSERT OR REPLACE INTO operation_resolved SELECT id,? FROM operation_alerts WHERE reason=?",
                           (int(time.time()),reason))
            from core import coordination
            if coordination.policy(db)["enabled"] != enabled:
                db.execute("INSERT INTO coordination_policy(enabled) VALUES(?)",(enabled,))
        return report(db)


def accounting(db,payer,day):
    spent,held = Decimal(0),0
    for amount,state,a,b,c,d in db.execute("""SELECT amount,state,input,cached,written,output
            FROM department_holds h JOIN runs r ON r.id=h.run WHERE h.day=? AND h.payer=?""",(day,payer)):
        if state == "未发出":
            continue
        if state in ("已答复","已过期") and None not in (a,b,c,d):
            spent += estimate(a+c,b,d,peak=True)
        else:
            held += amount
    return spent,held


def totals(db,payer,day):
    spent,held=accounting(db,payer,day)
    return int((spent*100).to_integral_value(rounding=ROUND_CEILING)),held


def allowance(db,payer,day):
    extra=db.execute("""SELECT coalesce(sum(extra),0) FROM budget_requests JOIN operation_alerts USING(id)
                        WHERE payer=? AND day=?""",(payer,day)).fetchone()[0]
    return CAPS[payer]+extra


def decide_budget(company,key,extra):
    if type(key)!=str or type(extra)!=int or extra<0:
        raise ValueError("追加参数不符")
    with company.db(True) as db:
        day=today()
        row=db.execute("""SELECT payer,need,remaining FROM budget_requests b
            JOIN operation_alerts a USING(id) JOIN tasks t ON t.id=a.task AND t.revision=a.revision
            WHERE b.id=? AND outcome IS NULL AND a.day=? AND t.state='进行中'""",(key,day)).fetchone()
        if not row:
            raise ValueError("请示已失效")
        payer,need,left=row
        available=max(0,allowance(db,payer,day)-sum(totals(db,payer,day)))
        if extra and (left!=available or extra!=need-left):
            raise ValueError("余额或差额已变，请重新核对")
        db.execute("UPDATE budget_requests SET outcome=?,extra=? WHERE id=?",
                   ("当日追加" if extra else "次日再办",extra,key))
        db.execute("INSERT INTO operation_resolved VALUES(?,?)",(key,int(time.time())))
        return report(db)


def report(db):
    version, enabled, reason = policy(db)
    day = today()
    rows = []
    for name,base in CAPS.items():
        limit=allowance(db,name,day) if version else base
        exact,held=accounting(db,name,day) if version else (Decimal(0),0)
        spent=int((exact*100).to_integral_value(rounding=ROUND_CEILING))
        rows.append(dict(name=name,limit=limit,extra=limit-base,spent=spent,held=held,estimate=format(exact,'f'),
                         available=max(0,limit-spent-held)))
    jobs=[]
    if version:
        for task,rev,field,payer,state,expires in db.execute("""SELECT task,automatic_jobs.revision,field,payer,automatic_jobs.state,expires
                FROM automatic_jobs LEFT JOIN auto_leases ON job=fingerprint
                JOIN tasks t ON t.id=automatic_jobs.task AND t.revision=automatic_jobs.revision
                WHERE t.state='进行中' AND NOT EXISTS(
                  SELECT 1 FROM squads s WHERE s.task=t.id AND s.revision=t.revision
                  AND s.field=automatic_jobs.field AND s.accepted_build IS NOT NULL)"""):
            if state=="进行中" and (not expires or expires<=time.time()):
                state="停止待核"
            jobs.append(dict(task=task,revision=rev,field=field,payer=payer,state=state))
    pending=[]
    if version:
        pending=[dict(id=k,task=t,reason=r,extra=n) for k,t,r,n in db.execute("""SELECT b.id,task,reason,need-remaining
            FROM budget_requests b JOIN operation_alerts a USING(id)
            JOIN tasks t ON t.id=a.task AND t.revision=a.revision
            WHERE day=? AND outcome IS NULL AND t.state='进行中'""",(day,))]
    return dict(version=version,enabled=bool(enabled),reason=reason,day=day,rows=rows,jobs=jobs,pending=pending)


def check_schedule(db):
    guard=SCHEDULE_GUARD.get()
    if guard:
        guard(db)


def check(db):
    check_schedule(db)
    auto = AUTO.get()
    guard=GOAL_GUARD.get()
    if guard:
        guard(db)
    if auto and policy(db)[:2] != (auto["version"],1):
        raise ValueError("自动派工已停用或版本改变")
    if auto:
        import fishcore
        import squads
        from core.resources import identity
        if identity(db) != auto["identity"] or db.execute(
                "SELECT epoch FROM mandates WHERE task=?", (auto["task"],)).fetchone()[0] != auto["epoch"]:
            raise ValueError("自动派工绑定或事项版本已变")
        mode = squads.current_mode(db,auto["task"])
        from core import coordination
        if coordination.policy(db)!=dict(enabled=True,epoch=auto["coordination"]):
            raise ValueError("统筹鱼已停用或版本变化")
        if auto.get("order"):
            from core.dispatch_plan import validate_order
            validate_order(db,auto["task"],auto["identity"][2],auto["field"],auto["order"])
        if fishcore.sheet(db,mode)["version"] != auto["config"]:
            raise ValueError("FishCore 配置已变")
        if auto["ticket"] and ticket(db,auto["identity"]) != auto["ticket"]:
            raise ValueError("模型资源票已变")
        if "owner" in auto and not db.execute("SELECT 1 FROM auto_leases WHERE job=? AND owner=? AND expires>?",
                (auto["key"],auto["owner"],time.time())).fetchone():
            raise ValueError("自动流程已超时，请重新核对原单")
    return auto


def reserve(db, run, alias, size, limit=4096):
    auto = check(db)
    if auto:
        db.execute("INSERT INTO auto_steps VALUES(?,?)",(run,auto["key"]))
    if alias != "official" or not policy(db)[0]:
        return
    task,rev,role = db.execute("SELECT task,revision,role FROM runs WHERE id=?",(run,)).fetchone()
    from core.shared_day import assigned
    payer = assigned(task,role) or department(role)
    day = today()
    need = charge("fen","official",size+512,0,0,limit)
    require_budget(db,task,rev,payer,day,need)
    db.execute("INSERT INTO department_holds VALUES(?,?,?,?)",(run,day,payer,need))


def department(role):
    if AUTO.get():
        return AUTO.get()["payer"]
    return PAYER.get() or ("经营" if role in ("coordinator","ceo","assistant","service") else "项目")


def require_budget(db,task,rev,payer,day,need):
    spent,held=totals(db,payer,day)
    limit=allowance(db,payer,day)
    if not room(limit,spent,held,need):
        left=max(0,limit-spent-held)
        raise BudgetError(task,rev,f"{payer}部 DeepSeek 日预算不足：可用 {left} 分，需 {need} 分，"
                          f"差 {need-left} 分。请所有者决定追加或等次日。",(payer,need,left,day))


class BudgetError(ValueError):
    def __init__(self,task,revision,message,request):
        super().__init__(message)
        self.task,self.revision=task,revision
        self.request=request


def before(company,task,role):
    if task in power.SPECIAL or task=="F99" or role in ("knowledge",):
        return
    with company.db() as db:
        check(db)
        version,enabled,reason=policy(db)
        if reason and not enabled:
            raise ValueError(reason)
        if not enabled:
            return
        row=db.execute("SELECT revision FROM tasks WHERE id=? AND state='进行中'",(task,)).fetchone()
        if not row:
            return
        import governance
        governance.allowed(db,task,role)
        from company import HOME
        if company.path.resolve()==(HOME/"company.sqlite").resolve():
            from core.resources import identity
            if identity(db)[1]!=task:
                raise ValueError("须绑定当前交办")
        if db.execute("SELECT 1 FROM runs WHERE state IN ('已派发','待核对')").fetchone():
            raise ValueError("先核对在途执行")
    return office(company,task,row[0])


def verify_login(expected):
    if expected:
        from core.gpt_quota import current_login
        if current_login() != expected:
            raise ValueError("GPT 登录已改变，未发送")


def alert(company,task,rev,reason,*,pause=False,request=None):
    day=request[3] if request else today()
    with company.db(True) as db:
        key=digest(json.dumps([task,rev,reason,day,policy(db)[0] if pause else None]))
        db.execute("INSERT OR IGNORE INTO operation_alerts VALUES(?,?,?,?,?)",(key,task,rev,reason,day))
        if request:
            db.execute("INSERT OR IGNORE INTO budget_requests(id,payer,need,remaining) VALUES(?,?,?,?)",
                       (key,*request[:3]))
        if pause and policy(db)[1]:
            db.execute("INSERT INTO operation_policy(enabled,reason) VALUES(0,?)",(reason,))
            db.execute("INSERT INTO coordination_policy(enabled) VALUES(0)")
    from company import HOME
    if company.path.resolve() == (HOME/"company.sqlite").resolve():
        from core.steward import notify
        notify(company)


def office(company,task,rev):
    from core import office_rotation as rotation
    snapshot,names = rotation.observe()
    from core.account_alerts import read
    with company.db() as db:
        threshold=read(db)["gpt"]
    choice, _ = rotation.selection(snapshot,threshold)
    old = snapshot["office"]
    if choice == "pause":
        reason = f"GPT 两个账号余量均不高于 {threshold}%，已暂停自动派工，请所有者决定"
        alert(company,task,rev,reason,pause=True)
        raise ValueError(reason)
    if choice == "unknown":
        alert(company,task,rev,"GPT 登录或余量未核实，请检查后再派工")
        raise ValueError("GPT 登录或余量未核实")
    if choice != old:
        alert(company,task,rev,f"GPT {old} 余量不高于 {threshold}%，准备切换至 {choice}")
        try:
            with company.db(True) as db:
                check(db)
                if not policy(db)[1]:
                    raise ValueError("自动派工已关闭")
                if db.execute("SELECT 1 FROM runs WHERE state IN ('已派发','待核对')").fetchone():
                    raise ValueError("仍有在途请求")
                rotation.activate(names,old,choice)
        except Exception:
            alert(company,task,rev,"GPT 登录切换未确认，请所有者核对",pause=True)
            raise ValueError("GPT 切换未确认，已停止") from None
    return names[choice]


def ticket(db,owner):
    if not db.execute("SELECT 1 FROM resources WHERE name='model.dispatch'").fetchone():
        return None
    row=db.execute("""SELECT ticket,fence FROM resource_requests WHERE name='model.dispatch'
        AND principal=? AND task=? AND revision=? AND state='held' AND deadline>?""",
        (*owner,int(time.time()))).fetchone()
    if not row:
        raise ValueError("自动流程须先持有本单模型资源票")
    return tuple(row)


def resume(states):
    if states == []:
        return "arch"
    if states == ["已答复"]:
        return "pair"
    if states == ["已答复"] * 3:
        return "check"
    if states == ["已答复"] * 4:
        return "done"
    return "hold"


def claim(db,context,key,revision,field):
    """Take over only a known, expired lease with a complete receipt prefix."""
    check(db)
    args=(key,context["task"],revision,field,context["payer"])
    created=db.execute("INSERT OR IGNORE INTO automatic_jobs VALUES(?,?,?,?,?,'进行中')",args).rowcount
    row=db.execute("""SELECT state,expires FROM automatic_jobs LEFT JOIN auto_leases ON job=fingerprint
                      WHERE fingerprint=?""",(key,)).fetchone()
    if not row:
        raise ValueError("同一岗位已登记其他契约")
    now=int(time.time())
    if not created and (row[0]=="待项目鱼复核" or not row[1] or row[1]>now):
        return dict(state=row[0] if row[1] else "停止待核",reused=True)
    receipts=db.execute("""SELECT r.id,r.state,r.answer FROM auto_steps s JOIN runs r ON s.run=r.id
                            WHERE s.job=? ORDER BY r.id""",(key,)).fetchall()
    phase=resume([r["state"] if r["answer"] else None for r in receipts])
    if phase=="hold":
        db.execute("UPDATE automatic_jobs SET state='停止待核' WHERE fingerprint=?",(key,))
        return dict(state="停止待核",reused=True)
    context.update(key=key,owner=uuid.uuid4().hex)
    db.execute("INSERT OR REPLACE INTO auto_leases VALUES(?,?,?)",(key,context["owner"],now+300))
    db.execute("UPDATE automatic_jobs SET state='进行中' WHERE fingerprint=?",(key,))
    return receipts


def automate(company,task,revision,field,plan,payer,approve=None,other=False,*,single=None,pair=None,order_id=None):
    """A registered, redacted contract is the only trigger. No discovery of arbitrary files."""
    import fishcore
    import squads
    from core.resources import identity
    if task in power.SPECIAL or task=="F99" or field not in ("backend","frontend","designer") or payer not in CAPS:
        raise ValueError("仅普通开发三岗，必须明确委托部门")
    common,sep,_=plan.partition("\n[实现鱼]\n")
    if not sep or not common.strip() or "\n[测试鱼]\n" not in plan:
        raise ValueError("需要脱敏共同契约和两席独立说明")
    with company.db() as db:
        version,on,_=policy(db)
        if not on:
            raise ValueError("自动派工已关闭")
        m=squads.check(db,task,revision,field)
        if "review" not in m["roles"].split(","):
            raise ValueError("缺少回审授权")
        mode=squads.current_mode(db,task)
        from core.dispatch_plan import gates,validate_order
        coord_epoch=gates(db,task,mode)
        validate_order(db,task,revision,field,order_id)
        preview=squads.preview(task,revision,field,plan,1,mode,db,other=other)
        from core.router import route, output_limit
        route(db,task,mode,"architecture",field)
        route(db,task,mode,"other" if other else "implement",field)
        check_step="other_selfcheck" if other else "selfcheck"
        self_model,self_alias=route(db,task,mode,check_step,field)
        check_rule=fishcore.override(db,task,mode,field,check_step)
        check_maximum=bool(check_rule and check_rule["thinking"]=="max")
        check_limit=output_limit(task,field,check_step,self_alias,check_maximum,db)
        if self_model==power.MODEL and (check_maximum or check_limit!=4096):
            preview["selfcheck_max_tokens"]=check_limit
        context=dict(version=version,task=task,payer=payer,identity=identity(db),
                     coordination=coord_epoch,order=order_id,field=field,
                     config=fishcore.sheet(db,mode)["version"],epoch=m["epoch"])
        previous=db.execute("""SELECT fingerprint,state FROM automatic_jobs WHERE
                task=? AND revision=? AND field=?""",(task,revision,field)).fetchone()
        if not previous and db.execute("SELECT 1 FROM squads WHERE task=? AND revision=? AND field=?",
                                      (task,revision,field)).fetchone():
            raise ValueError("已有专业流程，禁止自动补发")
    brief="按此共同契约提出架构与停止条件："+common
    arch=company.ask(task,field,brief,architecture=True)
    key=digest(json.dumps([context,arch["approve"],preview,self_model],sort_keys=True))
    if previous and not order_id and previous[0]!=key:
        legacy={k:v for k,v in context.items() if k not in ("coordination","order","field")}
        old=digest(json.dumps([legacy,arch["approve"],preview,self_model],sort_keys=True))
        if previous[0]==old:
            key=old
    request_key=digest("budget-only:"+key)
    if approve and approve not in (key,request_key):
        raise ValueError("契约或配置变化，重新预览")
    if not previous:
        try:
            with company.db(bool(approve)) as db:
                if policy(db)[:2]!=(version,1):
                    raise ValueError("开关已更改")
                assert_capacity(company,db,task,m,preview,self_model,payer,field,order_id)
        except BudgetError as exc:
            if approve:
                raise
            return dict(approve=request_key,blocked=str(exc),payer=payer,
                        action="仅提交预算请示，不派工",flow=preview,architecture=arch,selfcheck=self_model)
    if approve==request_key:
        raise ValueError("请示条件已变，请重新预览；未派工")
    if not approve:
        with company.db() as db:
            limit=allowance(db,payer,today())
        return dict(approve=key,architecture=arch,flow=preview,selfcheck=self_model,
                    payer=payer,limit_fen=limit,mode=mode,version=version)
    with company.db() as db:
        context["ticket"]=ticket(db,context["identity"])
    token=AUTO.set(context)
    try:
        with company.db(True) as db:
            receipts=claim(db,context,key,revision,field)
            if isinstance(receipts,dict):
                return receipts
            # Another job may spend the remaining allowance after preview.
            # Recheck under the claim's write lock, even for a first claimant.
            if not receipts:
                assert_capacity(company,db,task,m,preview,self_model,payer,field,order_id)
        try:
            design=receipts[0] if receipts else company.ask(task,field,brief,architecture=True,approve=arch["approve"],transport=single)
            if design["state"]!="已答复" or not design["answer"]:
                raise ValueError("架构回执不完整")
            if len(receipts)>=3:
                with company.db() as db:
                    s=db.execute("""SELECT a.squad FROM seats a JOIN seats b USING(squad)
                        JOIN squads q ON q.id=a.squad WHERE a.run=? AND b.run=? AND q.fingerprint=?""",
                        (receipts[1][0],receipts[2][0],preview["approve"])).fetchone()
                    if not s:
                        raise ValueError("双席回执不匹配")
                    result=dict(squad=s[0],runs=dict(implement=receipts[1][0],test=receipts[2][0]),errors={})
            else:
                result=squads.dispatch(company,task,revision,field,plan,approve=preview["approve"],other=other,transport=pair)
            if result.get("errors") or result.get("reused"):
                raise ValueError("流程冲突或回执异常，先核对")
            verification=squads.selfcheck(company,result["squad"])
            checked=receipts[3] if len(receipts)==4 else squads.selfcheck(company,result["squad"],approve=verification["approve"],transport=single)
            if checked["state"]!="已答复":
                raise ValueError("自查回执不完整")
            with company.db(True) as db:
                check(db)
                db.execute("UPDATE automatic_jobs SET state='待项目鱼复核' WHERE fingerprint=?",(key,))
            return dict(result,architecture=design["id"],selfcheck=checked["id"],payer=payer,state="待项目鱼复核")
        except Exception:
            with company.db(True) as db:
                if db.execute("UPDATE auto_leases SET expires=1 WHERE job=? AND owner=?",(key,context["owner"])).rowcount:
                    db.execute("UPDATE automatic_jobs SET state='停止待核' WHERE fingerprint=?",(key,))
            raise
    finally:
        AUTO.reset(token)


def assert_capacity(company,db,task,grant,preview,self_model,payer,field,order_id=None):
    day,cap,used=company.quota(db)
    count=db.execute("SELECT count(*) FROM runs WHERE task=? AND id>?",(task,grant["first_run"])).fetchone()[0]
    if (cap is not None and cap-used<4) or (grant["max_calls"]!=-1 and grant["max_calls"]-count<4):
        raise ValueError("自动流程需要四个已授权席位")
    if db.execute("SELECT 1 FROM runs WHERE state IN ('已派发','待核对')").fetchone():
        raise ValueError("先核对在途执行")
    if field=="frontend" and not order_id:
        from core.work_plan import suggest
        task_row=dict(db.execute("SELECT * FROM tasks WHERE id=?",(task,)).fetchone())
        import squads
        task_row.update(mandate=dict(grant),mode=squads.current_mode(db,task),
                        squads=squads.summary(db,task),runs=[])
        schedule=suggest(db,task_row,day,{}).get("schedule")
        if schedule and "frontend" in schedule["graph"] and "frontend" not in schedule["ready"]:
            raise ValueError("前端依赖尚未签署，请核对上游")
    if preview["model"]==power.MODEL or self_model==power.MODEL:
        from core.steward import check_max
        check_max(db,task)
        size=sum(len(m["content"].encode()) for m in preview["messages"]["implement"])
        need=charge("fen","official",size+512,0,0,preview.get("max_tokens",4096)) if preview["model"]==power.MODEL else 0
        if self_model==power.MODEL:
            need+=charge("fen","official",512,0,0,preview.get("selfcheck_max_tokens",4096))
        require_budget(db,task,preview["revision"],payer,today(),need)
