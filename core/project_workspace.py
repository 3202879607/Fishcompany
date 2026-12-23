"""A local, revision-bound project catalog and joint verification receipt."""
import json
from pathlib import Path
import shutil
import subprocess
import tempfile
from zipfile import BadZipFile
from mode_request import _unique_object

from core import project_runner as runner
from core.project_sources import hashes,init_branch,regular,scan,seal,source,validate

SCHEMA="""CREATE TABLE IF NOT EXISTS project_spaces(
 task TEXT,rev INTEGER,goal TEXT,location TEXT UNIQUE,plan TEXT,receipt TEXT,
 PRIMARY KEY(task,rev,goal))"""


def register(commands):
    cmd=commands.add_parser("workspace",help="本地多工程：登记、隔离开发、联合验证与产物")
    cmd.add_argument("task")
    cmd.add_argument("name")
    cmd.add_argument("operation",choices=["open","status","skills","test"])
    cmd.add_argument("--project",help="仅在 skills 下指定工程，读取已登记的本机规则")
    cmd.add_argument("--manifest",help="项目鱼审核的本地 JSON 清单")
    cmd.add_argument("--approve",help="确认预览的准确版本")


def origin(spec):
    from core.project_order import schedule
    validate(spec)
    graph={k:p["needs"] for k,p in spec.items()}
    schedule(graph,set(),set())
    sinks=set(graph).difference(*graph.values())
    if len(spec)>1 and (len(sinks)!=1 or spec[next(iter(sinks))]["mode"]=="read"):
        raise ValueError("联合项目须汇入唯一可执行的联合测试工程")
    files,base={},{}
    for k,p in spec.items():
        files[k],commit=source(p)
        base[k]=dict(commit=commit,files=hashes(files[k]))
    return files,base


def inputs(root,plan):
    spec=plan["projects"]
    if set(p.name for p in root.iterdir())!=set(spec):
        raise ValueError("工程目录与登记不一致")
    snapshots={}
    for k,p in spec.items():
        files=scan(root/k)
        new=hashes(files)
        old=plan["base"][k]["files"]
        if any(old.get(n)!=new.get(n) and n not in p["write"] for n in old.keys()|new.keys()):
            raise ValueError("超出授权写入范围："+k)
        snapshots[k]=files
    tools=runner.runtime(spec)
    token=seal([plan,{k:hashes(v) for k,v in snapshots.items()},tools])
    return snapshots,tools,token


def existing(db,task,rev):
    if not db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='project_spaces'").fetchone():
        return []
    return db.execute("SELECT * FROM project_spaces WHERE task=? AND rev=? ORDER BY goal",(task,rev)).fetchall()


def binding(db,task,rev):
    records=[]
    for row in existing(db,task,rev):
        plan=json.loads(row["plan"])
        event=db.execute("SELECT payload FROM goal_events181 WHERE task=? AND name=? ORDER BY seq DESC LIMIT 1",
                         (task,row["goal"])).fetchone()
        if not event or json.loads(event[0])["action"] in ("pause","stop"):
            raise ValueError("外部工程目标已暂停或停止")
        receipt=json.loads(row["receipt"] or "null")
        location=Path(row["location"])
        if not receipt or receipt["failed"] or receipt["blocked"]:
            raise ValueError("外部工程尚未全部通过")
        _,_,token=inputs(location/"src",plan)
        if token!=receipt["token"] or hashes(scan(location/"delivery"))!=receipt["files"]:
            raise ValueError("外部工程源码、产物或日志已变")
        if origin(plan["projects"])[1]!=plan["base"]:
            raise ValueError("上游基线已变，请另版接入")
        records.append([row["goal"],receipt])
    return "工程验收 "+seal(records)+"\n" if records else ""


def recheck(db,task,rev,report):
    marker=binding(db,task,rev)
    actual=[s for s in report.partition("\n项目鱼说明：")[0].splitlines() if s.startswith("工程验收 ")]
    if actual!=marker.splitlines():
        raise ValueError("外部工程验收版本不符")


def open_space(company,auth,manifest,approve):
    spec=json.loads(regular(Path(manifest).absolute()),object_pairs_hook=_unique_object)
    files,base=origin(spec)
    with company.db(True) as db:
        scope=auth(db)
        task,rev,goal=scope[:3]
        plan=dict(scope=scope,projects=spec,base=base)
        token=seal(plan)
        if approve is None:
            return dict(approve=token,projects=spec,base=base)
        if token!=approve:
            raise ValueError("工程清单或版本已变")
        db.execute(SCHEMA)
        parent=company.path.parent.resolve()/"projects"
        location=parent/seal(scope)
        if location.resolve()!=location or location.exists() or any(r["goal"]==goal for r in existing(db,task,rev)):
            raise ValueError("已有工作区，请查 status")
        location.mkdir(mode=0o700,parents=True)
        try:
            for k,p in spec.items():
                runner.materialize(location/"src"/k,files[k],p["mode"]=="read")
                if p["mode"]=="git":
                    init_branch(location/"src"/k,location/"history"/k)
            db.execute("INSERT INTO project_spaces VALUES(?,?,?,?,?,NULL)",
                       (task,rev,goal,str(location),json.dumps(plan)))
        except Exception:
            shutil.rmtree(location)
            raise
    return dict(directory=str(location/"src"),catalog=token)


def run_tests(company,auth,plan,location,files,tools,token):
    import fcntl
    scope=plan["scope"]
    def guard():
        with company.db() as db:
            if auth(db)!=scope:
                raise ValueError("委托或版本改变")
    logs={}
    def save(key,result):
        data=json.dumps([result.returncode,result.stdout,result.stderr],ensure_ascii=False).encode()
        logs["logs/"+key+".json"]=data
        return hashes({key:data})[key]
    with (location/"lock").open("a") as lock:
        fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        with company.db(True) as db:
            if auth(db)!=scope:
                raise ValueError("授权变化")
            db.execute("UPDATE project_spaces SET receipt=NULL WHERE location=?",(str(location),))
        if inputs(location/"src",plan)[2]!=token or origin(plan["projects"])[1]!=plan["base"]:
            raise ValueError("输入或项目基线已改变")
        report,products=runner.pipeline(plan["projects"],files,tools,guard,save)
        payload=dict(logs)
        changes={}
        for k,outputs in products.items():
            if plan["projects"][k]["mode"]!="read":
                payload.update({f"artifacts/{k}/{n}":v for n,v in outputs.items()})
                base=plan["base"][k]["files"]
                current=hashes(files[k])
                changes[k]={n:current.get(n) for n in sorted(base.keys()|current.keys())
                            if current.get(n)!=base.get(n)}
                payload.update({f"changes/{k}/{n}":files[k][n] for n in changes[k] if n in files[k]})
        report.update(token=token,tools=tools,changes=changes,
                      base=plan["base"],graph={k:p["needs"] for k,p in plan["projects"].items()})
        payload["receipt.json"]=json.dumps(report,sort_keys=True,ensure_ascii=False).encode()
        report["files"]=hashes(payload)
        target=location/"delivery"
        with tempfile.TemporaryDirectory(dir=location) as tmp:
            staged=Path(tmp)/"delivery"
            runner.materialize(staged,payload,True)
            if hashes(scan(staged))!=report["files"]:
                raise ValueError("产物不符")
            with company.db(True) as db:
                if auth(db)!=scope or inputs(location/"src",plan)[2]!=token:
                    raise ValueError("验证期间版本改变")
                if target.exists():
                    archive=Path(tempfile.mkdtemp(dir=location,prefix="prior-"))
                    target.rename(archive/"delivery")
                staged.rename(target)
                db.execute("UPDATE project_spaces SET receipt=? WHERE location=?",
                           (json.dumps(report),str(location)))
        return dict(directory=str(target),report=report,passed=not report["failed"] and not report["blocked"])


def execute(company,auth,operation,manifest=None,approve=None,project=None):
    try:
        with company.db() as db:
            scope=auth(db)
            row=next((r for r in existing(db,*scope[:2]) if r["goal"]==scope[2]),None)
        if (operation=="skills")!=(project is not None) or (approve and operation in ("skills","status")):
            raise ValueError("请核对操作参数")
        if operation=="open" and manifest:
            return open_space(company,auth,manifest,approve)
        if operation not in ("test","status","skills") or manifest or not row:
            raise ValueError("先用 open --manifest 登记本单工程")
        plan=json.loads(row["plan"])
        if scope!=plan["scope"]:
            raise ValueError("非原授权或会话")
        location=Path(row["location"])
        files,tools,token=inputs(location/"src",plan)
        if operation=="skills":
            paths=plan["projects"][project]["skills"]
            return dict(project=project,authority=False,skills=[
                dict(path=k,sha256=plan["base"][project]["files"][k],
                     text=files[project][k].decode("utf-8")) for k in paths])
        if operation=="status":
            receipt=json.loads(row["receipt"] or "null")
            return dict(directory=str(location/"src"),projects=plan["projects"],base=plan["base"],
                        token=token,last=receipt,inputs_match=bool(receipt and receipt["token"]==token
                        and origin(plan["projects"])[1]==plan["base"]
                        and hashes(scan(location/"delivery"))==receipt["files"]))
        if approve is None:
            return dict(approve=token,tools=tools,projects=plan["projects"],files={k:hashes(v) for k,v in files.items()})
        if approve!=token:
            raise ValueError("请复核当前测试输入")
        return run_tests(company,auth,plan,location,files,tools,token)
    except (OSError,KeyError,TypeError,BadZipFile,subprocess.SubprocessError) as exc:
        raise ValueError("外部工程未完成："+type(exc).__name__) from exc
