"""Owner-scoped local service. Output and consumption commit together or roll back."""
from datetime import date
from html import escape
import json
import time

import governance
import power
import squads
import fishcore
from core.resources import identity
from core.schedule import ready
from economy import digest
from mode_request import _unique_object


SERVICE = "report.v1"
GRAPH = {"校验": [], "排版": ["校验"], "核对": ["排版"]}
SCHEMA = """CREATE TABLE IF NOT EXISTS local_permits(
    task TEXT NOT NULL, revision INTEGER NOT NULL, service TEXT NOT NULL,
    principal TEXT NOT NULL, stamp TEXT NOT NULL, material TEXT NOT NULL,
    expires INTEGER NOT NULL, state TEXT NOT NULL, output TEXT,
    PRIMARY KEY(task,revision,service))"""


def validate(raw):
    if len(raw.encode()) > 16384:
        raise ValueError("摘要过长")
    data = json.loads(raw, object_pairs_hook=_unique_object)
    if (type(data) is not dict or set(data) != {"date","title","items"}
            or type(data["date"]) is not str or data["date"] != date.today().isoformat()
            or type(data["items"]) is not dict or not 1 <= len(data["items"]) <= 30):
        raise ValueError("需要今日日期、标题和 1 至 30 项指标")
    for value in [data["title"], *data["items"], *data["items"].values()]:
        if type(value) is not str or not value.strip() or len(value) > 180:
            raise ValueError("标题、指标及带单位的值须为非空短文本")
    return data


def render(data):
    rows = "".join(f"<dt>{escape(k)}</dt><dd>{escape(v)}</dd>" for k,v in data["items"].items())
    title = escape(data["title"])
    return ('<!doctype html><html lang="zh-CN"><meta charset="utf-8">'
            '<meta name="viewport" content="width=device-width,initial-scale=1">'
            '<meta http-equiv="Content-Security-Policy" content="default-src \'none\'">'
            f'<title>{title}</title><main><h1>{title}</h1><time>{data["date"]}</time>'
            f'<dl>{rows}</dl></main></html>')


def build(raw):
    done = set()
    while pending := ready(GRAPH, done):
        step = pending[0]
        if step == "校验":
            data = validate(raw)
        elif step == "排版":
            page = render(data)
        elif step == "核对":
            if page.count("<dd>") != len(data["items"]) or "<script" in page:
                raise ValueError("输出核对失败")
        else:
            raise ValueError("未登记步骤")
        done.add(step)
    return page


def snapshot(db, task, rev, principal, material, expires):
    if task in power.SPECIAL or task == "F99":
        raise ValueError("专项不接入普通本机服务")
    governance.allowed(db, task, "coordinator")
    if db.execute("SELECT 1 FROM runs WHERE task=? AND state IN ('已派发','待核对')", (task,)).fetchone():
        raise ValueError("先核对原请求")
    if type(expires) is not int or not int(time.time()) < expires <= int(time.time()) + 3600:
        raise ValueError("许可须在一小时内有效")
    row = db.execute("SELECT body FROM materials WHERE task=? AND sha=?", (task,material)).fetchone()
    if not row or digest(row[0]) != material:
        raise ValueError("本单摘要不存在或已变化")
    validate(row[0])
    epoch = db.execute("SELECT epoch FROM mandates WHERE task=?", (task,)).fetchone()[0]
    mode = squads.current_mode(db, task)
    version = fishcore.sheet(db, mode)["version"]
    stamp = digest(json.dumps([principal, task, rev, SERVICE, material, expires, epoch, mode, version]))
    return row[0], stamp


def service(company, task, action="status", material=None, expires=None, approve=None, *, expected=None):
    """No timer, network, shell, model or arbitrary filesystem destination."""
    if action not in ("status","preview","arm","stop","run"):
        raise ValueError("未知动作")
    with company.db(action in ("arm","stop","run")) as db:
        principal, bound, rev = identity(db)
        if expected is not None and (principal,bound,rev) != expected:
            raise ValueError("执行前绑定版本变化")
        if task != bound:
            raise ValueError("仅限当前绑定")
        key = (task,rev,SERVICE)
        exists = db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='local_permits'").fetchone()
        permit = db.execute("SELECT * FROM local_permits WHERE task=? AND revision=? AND service=?",key).fetchone() if exists else None
        state = permit["state"] if permit else "关闭"
        if permit and permit["principal"] != principal:
            raise ValueError("仅原会话可操作")
        if state == "已授权" and permit["expires"] <= int(time.time()):
            state = "过期"
        result = dict(task=task, revision=rev, service=SERVICE, state=state, max_calls=0)
        if permit:
            result.update(expires=permit["expires"], material=permit["material"])
        if action == "status":
            return result
        if action == "stop":
            if state == "已授权":
                db.execute("UPDATE local_permits SET state='已停用' WHERE task=? AND revision=? AND service=?",key)
                result["state"] = "已停用"
            return result
        from core.operations import policy
        version,enabled,_ = policy(db)
        if version and not enabled and state != "已完成":
            raise ValueError("FishCore 自动派工已停用")
        if action in ("preview","arm"):
            if permit:
                raise ValueError("本版已有许可记录，请核对原单")
            raw, stamp = snapshot(db,task,rev,principal,material,expires)
            if action == "preview":
                return dict(result, approve=stamp, expires=expires, material=material,
                            preview=validate(raw), steps=list(GRAPH))
            if approve != stamp:
                raise ValueError("需所有者确认同一版许可")
            db.execute(SCHEMA)
            db.execute("INSERT INTO local_permits VALUES(?,?,?,?,?,?,?,'已授权',NULL)",
                       (*key,principal,stamp,material,expires))
            return dict(result,state="已授权")
        if state == "已完成":
            governance.allowed(db,task,"coordinator")
            return dict(result, html=permit["output"], reused=True)
        if state != "已授权":
            raise ValueError("未启用或已停用、过期")
        raw, stamp = snapshot(db,task,rev,principal,permit["material"],permit["expires"])
        if stamp != permit["stamp"]:
            raise ValueError("授权或配置变化")
        page = build(raw)
        if not db.execute("""UPDATE local_permits SET state='已完成',output=?
                WHERE task=? AND revision=? AND service=? AND state='已授权' AND expires>?""",
                (page,*key,int(time.time()))).rowcount:
            raise ValueError("许可失效")
        return dict(result,state="已完成",html=page,reused=False)


def worker(company, task, *, seconds=60, clock=time.monotonic, pause=time.sleep):
    """Foreground worker: one binding and revision, one output, never self-arms."""
    if type(seconds) is not int or not 1 <= seconds <= 3600:
        raise ValueError("只允许前台等待 1 至 3600 秒")
    end = clock() + seconds
    with company.db() as db:
        target = identity(db)
        if target[1] != task:
            raise ValueError("仅限当前绑定")
    while clock() < end:
        status = service(company,task)
        if status["revision"] != target[2]:
            raise ValueError("绑定版本已变化")
        if status["state"] == "已授权":
            return service(company,task,"run",expected=target)
        if status["state"] != "关闭":
            return status
        pause(min(1,max(0,end-clock())))
    return dict(task=task,state="等待结束")
