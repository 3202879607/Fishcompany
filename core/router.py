"""Local model admission. Aliases refer to existing provider adapters, never secrets."""
import power
from core import resources

from core.openai_client import MODEL as API_MODEL

ACCOUNTS={power.HIGH:"office",power.MODEL:"official",power.LOCAL:"local"}


def accounts(task):
    return ACCOUNTS
SCHEMA="""
CREATE TABLE IF NOT EXISTS model_blocks(
 task TEXT REFERENCES tasks, alias TEXT NOT NULL, PRIMARY KEY(task,alias));
CREATE TABLE IF NOT EXISTS candidate_receipts(
 run INTEGER PRIMARY KEY REFERENCES runs, reason TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS route_settings(
 run INTEGER PRIMARY KEY REFERENCES runs, thinking TEXT, version INTEGER, duty_version INTEGER);
CREATE TABLE IF NOT EXISTS model_routes(
 run INTEGER PRIMARY KEY REFERENCES runs, mode TEXT NOT NULL, step TEXT NOT NULL,
 alias TEXT NOT NULL, ticket INTEGER REFERENCES resource_requests, fence INTEGER,
 CHECK((ticket IS NULL)=(fence IS NULL)));
"""


def route(db,task,mode,step,role=None):
    from account_route import resolve
    from dept_rules import PREPARATION,resolve as model_for
    from fishcore import override,EXTRA_STAGES
    if role in ("service",) and step in ("other","other_selfcheck"):
        raise ValueError("临时报告只限已接入专业岗位")
    if role=="service" and (step!="consult" or task in power.SPECIAL or task=="F99"):
        raise ValueError("勤务鱼仅允许已授权普通事务的 Max 咨询")
    if step=="test":
        role="tester"
    rule=override(db,task,mode,role,step)
    if rule and not rule["enabled"]:
        raise ValueError("此档职责已由所有者停用")
    routes=(power.effective(db,task,mode,role) if role in
            ("backend","frontend","designer","knowledge","tester","review") else power.routes(mode))
    if f"{role}.{step}" in EXTRA_STAGES or isinstance(step,str) and step.startswith("new-"):
        if task in power.SPECIAL or task=="F99":
            raise ValueError("专项不接普通岗位步骤")
        default=power.HIGH
        if step in ("script","analysis") and role!="tester":
            base={"script":"implement","analysis":"selfcheck"}[step]
            default={"gpt":power.HIGH,"ds":power.MODEL}[model_for(power.departments(db)[1],mode,role,base)]
        routes["review"]={"gpt":power.HIGH,"ds":power.MODEL}[rule["model"]] if rule else default
        step="review"
    if step in ("other","other_selfcheck"):
        step="implement" if step=="other" else "selfcheck"
        routes[step]={"gpt":power.HIGH,"ds":power.MODEL}[rule["model"]]
    if step in PREPARATION:
        if task in power.SPECIAL or role not in ("backend","frontend","designer","knowledge"):
            raise ValueError("仅普通专业岗位可分步研读")
        key=rule["model"] if rule else model_for(power.departments(db)[1],mode,role,step)
        # Use a copy of the six-seat account map; the audit records the original step.
        routes["architecture"]={"gpt":power.HIGH,"ds":power.MODEL}[key]
        step="architecture"
    if role=="service":
        routes["review"]=power.MODEL
        step="review"
    if step=="coordination":
        routes["review"]=power.MODEL
        step="review"
    blocked={r[0] for r in db.execute("SELECT alias FROM model_blocks WHERE task=?",(task,))}
    try:
        return resolve(routes,step,accounts(task),blocked)
    except PermissionError:
        raise ValueError("该事项已停用指定账号，禁止回退") from None


def restrict(company,task,revision,alias,action):
    """Change only the bound task. A change invalidates its previews and leases."""
    if alias not in accounts(task).values() or action not in ("disable","restore"):
        raise ValueError("未知账号或动作")
    with company.db(True) as db:
        if resources.identity(db)[1:]!=(task,revision):
            raise ValueError("仅可调整当前绑定事项及版本")
        if action=="disable":
            changed=db.execute("INSERT OR IGNORE INTO model_blocks VALUES(?,?)",(task,alias))
        else:
            changed=db.execute("DELETE FROM model_blocks WHERE task=? AND alias=?",(task,alias))
        if not changed.rowcount:
            return revision
        db.execute("UPDATE tasks SET revision=revision+1 WHERE id=?",(task,))
        company.record(db,task,f"账号限制 v{revision+1}",f"{alias} {action}")
        return revision+1


def output_limit(task,role,step,alias,maximum=False,db=None):
    import flash_limit
    if maximum is True:
        return flash_limit.output_limit(role,step,alias,True,db)
    if task in power.SPECIAL or task=="F99":
        return 4096
    return flash_limit.output_limit(role,step,alias)


def record(db,run,mode,step,*,size=0,maximum=False):
    task,expected,role=db.execute("SELECT task,model,role FROM runs WHERE id=?",(run,)).fetchone()
    model,alias=route(db,task,mode,step,role)
    if (role in ("tester","review") and (model,alias)!=(power.HIGH,"office")
            or (step=="coordination")!=(role=="coordinator")):
        raise ValueError("岗位与路由不一致")
    if role=="service" and (not maximum or model!=power.MODEL or alias!="official"):
        raise ValueError("勤务咨询仅限官方 Max")
    if model!=expected:
        raise ValueError("派发模型不符")
    slot=db.execute("""SELECT ticket,fence FROM resource_requests
        WHERE name=? AND state='held' AND task=?""",(resources.MODEL,task)).fetchone()
    db.execute("INSERT INTO model_routes VALUES(?,?,?,?,?,?)",
               (run,mode,step,alias,*(slot or (None,None))))
    from fishcore import override
    rule=override(db,task,mode,role,step)
    from core.resource_desk import registry
    from fishcore import latest
    effort="max" if maximum else rule["thinking"] if rule else {"office":"default","official":"normal"}.get(alias)
    db.execute("INSERT INTO route_settings VALUES(?,?,?,?)",(run,effort,registry(db)[0],latest(db,mode)[0]))
    if rule and rule.get("candidates"):
        index=next(i for i,c in enumerate(rule["candidates"],1) if all(
            c[k]==rule[k] for k in ("model","line","thinking","condition")))
        why="仅复杂" if rule["condition"]=="complex" else "常规及复杂"
        db.execute("INSERT INTO candidate_receipts VALUES(?,?)",(run,f"候选 {index} · {why} · {rule['thinking']}"))
    from core.usage_ledger import reserve
    from core.sharing import guard
    guard(db,run,alias)
    from core import operations
    limit=output_limit(task,role,step,alias,maximum,db)
    operations.reserve(db,run,alias,size,limit)
    reserve(db,run,alias,size,maximum,limit)


def validate_usage(usage):
    if (type(usage) not in (tuple,list) or len(usage)!=4 or
            any(type(n)!=int or not 0<=n<2**63 for n in usage) or not usage[-1]):
        raise ValueError("计量不一致")


def check_slot(db,run):
    row=db.execute("SELECT ticket,fence FROM model_routes WHERE run=?",(run,)).fetchone()
    if not row:
        raise ValueError("缺少路由审计")
    now=int(resources.time())
    held=None
    if row[0] is not None:
        held=resources.advance(db,resources.MODEL,now,cause="route")
        if not held or (held["ticket"],held["fence"])!=tuple(row):
            raise ValueError("预约已过期，禁止继续派发")
    


def report(company,task):
    with company.db() as db:
        row=db.execute("SELECT revision FROM tasks WHERE id=?",(task,)).fetchone()
        if not row:
            raise ValueError("未知事项")
        blocked=[r[0] for r in db.execute("SELECT alias FROM model_blocks WHERE task=? ORDER BY alias",(task,))]
        runs=[dict(r) for r in db.execute("""SELECT run,revision,role,mode,step,alias,model,ticket,fence,
            state,input,cached,written,output FROM model_routes JOIN runs ON runs.id=run
            WHERE task=? ORDER BY run""",(task,))]
        prior=db.execute("SELECT count(*) FROM runs WHERE task=? AND id NOT IN (SELECT run FROM model_routes)",(task,)).fetchone()[0]
        return dict(task=task,revision=row[0],accounts=dict(accounts(task)),blocked=blocked,runs=runs,unrouted=prior,
                    unknown=sum(any(r[k] is None for k in ("input","cached","written","output")) for r in runs))
