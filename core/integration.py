"""One fenced installer. SQLite commits the evidence and the installation receipt together."""
from contextlib import contextmanager
import json
import os
from pathlib import Path
import tempfile
import time

import governance as g
from core import candidate_tree as tree, quality_gate, quality_close, resources
from economy import digest
from core.merge_policy import evaluate

SCHEMA="""
CREATE TABLE IF NOT EXISTS delivery_heads(
 task TEXT NOT NULL, revision INTEGER NOT NULL, sha TEXT NOT NULL,
 PRIMARY KEY(task,revision), FOREIGN KEY(task,revision,sha) REFERENCES candidates);
CREATE TABLE IF NOT EXISTS installations(
 task TEXT NOT NULL, revision INTEGER NOT NULL, sha TEXT NOT NULL, ticket INTEGER NOT NULL,
 fence INTEGER NOT NULL, build TEXT NOT NULL, approval TEXT NOT NULL,
 PRIMARY KEY(task,revision), UNIQUE(ticket));
CREATE TABLE IF NOT EXISTS combined_checks(
 task TEXT NOT NULL,revision INTEGER NOT NULL,sha TEXT NOT NULL,build TEXT NOT NULL,
 log TEXT NOT NULL, PRIMARY KEY(task,revision,sha,build));
"""
MAIN="workspace.main"


def present(db,tasks):
    """Project current revision only. A closed delivery retains its own counters."""
    import squads
    for task in tasks:
        t,v=task["id"],task["revision"]
        if task["state"]=="已验收":
            v-=2
        last=db.execute("""SELECT build,state,reason FROM delivery_events
            WHERE task=? AND revision=? ORDER BY seq DESC LIMIT 1""",(t,v)).fetchone()
        if not last:
            continue
        build,state,reason=last
        counts=dict(db.execute("""SELECT state,count(*) FROM delivery_events
                  WHERE task=? AND revision=? GROUP BY state""",(t,v)))
        tests=counts.get("验证中",0)+counts.get("组合验证中",0)
        calls,tokens=db.execute("""SELECT count(*),coalesce(sum(coalesce(input,0)+coalesce(output,0)),0)
                                  FROM runs WHERE task=? AND revision=?""",(t,v)).fetchone()
        next_step={"开发中":"项目鱼完成修改后验证","验证中":"等待本机隔离测试",
                   "组合验证中":"等待组合版本全量回归","组合通过":"项目鱼核对集成票",
                   "验证失败":"项目鱼检查验证日志后复验","冲突":"项目鱼核对双方文件，保留原件",
                   "集成等待":"项目鱼用原提交参数续办","已集成":"查看同版交付回执",
                   "已回滚":"项目鱼核对原件后重新排队"}.get(state,"项目鱼核对影响范围后复验")
        if state in ("验证通过","复用"):
            sha=db.execute("SELECT sha FROM delivery_heads WHERE task=? AND revision=?",(t,v)).fetchone()
            pending=[]
            if sha:
                for team in squads.groups(db,t,v):
                    if not db.execute("SELECT 1 FROM signatures WHERE squad=? AND sha=?",(team["id"],sha[0])).fetchone():
                        pending.append("项目鱼签署 #"+str(team["id"]))
                for role,name in (("tester","测试鱼"),("review","评审鱼")):
                    if not db.execute("""SELECT 1 FROM runs WHERE task=? AND revision=? AND material=?
                         AND role=? AND state='已答复'""",(t,v,sha[0],role)).fetchone():
                        pending.append(name)
            reason="待"+"、".join(pending) if pending else "项目鱼待核双岗原件和主仓变更"
            next_step="补齐同版回执" if pending else "核对后提交集成"
        task["integration"]=dict(state=state,version=build[:12],reason=reason,next=next_step,
            tests=tests,repeats=max(0,tests-1),calls=calls,tokens=tokens,
            reused=counts.get("复用",0)+counts.get("组合通过",0))


def key(task,revision,sha,proof,test,review,routine,quality,owner,recheck):
    return digest(json.dumps([task,revision,sha,proof,test,review,routine,quality,owner,recheck]))


def replay(company,t,v,approval):
    with company.db() as db:
        row=db.execute("SELECT * FROM installations WHERE task=? AND revision=?",(t,v)).fetchone()
        if not row:
            return None
        if row["approval"]!=approval or not db.execute(
                "SELECT 1 FROM development WHERE task=? AND revision=? AND principal=?",
                (t,v,g.session_id())).fetchone():
            raise ValueError("已集成，提交参数或原会话不符")
        return dict(state="已集成",build=row["build"],ticket=row["ticket"],reused=True)


def record(c,t,v,sha,state,reason):
    with c.db(True) as db:
        row=db.execute("SELECT build FROM candidates WHERE task=? AND revision=? AND sha=?",(t,v,sha)).fetchone()
        tree.audit(db,t,v,row[0] if row else "",state,reason)


def check_tree(db,c,t,v,sha):
    """Compare the actual reviewed delta, not all changes visible in the checkout."""
    root,origin=tree.lane(db,c,t,v)
    candidate=tree.candidate(db,t,v,sha)
    if not candidate:
        raise ValueError("缺少本版只读候选")
    base,files,areas=candidate
    report=db.execute("SELECT report FROM checks WHERE task=? AND revision=? AND sha=?",(t,v,sha)).fetchone()[0]
    from core.project_workspace import recheck
    recheck(db,t,v,report)
    if not report.split("\n项目鱼说明：",1)[0].endswith("环境 "+tree.runtime_id()):
        raise ValueError("运行环境变化，请复验")
    current=tree.read_tree(g.ROOT)
    live=tree.hashes(current)
    result=evaluate(base,files,live,set(areas),quality_gate.DEPENDENCIES)
    changed=result["changes"]
    for label,paths in (("同文件冲突",result["conflicts"]),("依赖或共享输入已变",result["affected"])):
        if paths:
            raise ValueError(label+"："+", ".join(paths[:5]))
    edited=tree.hashes(tree.read_tree(root,strict=True))
    delta=tree.affected(origin,edited,set(),{})
    if delta!=changed or any(files.get(k)!=edited.get(k) or origin.get(k)!=base.get(k) for k in delta):
        raise ValueError("工作区在验证后改变，须重新验证")
    patch=tree.load(db,{k:files[k] for k in changed if k in files})
    for name in changed:
        if name in patch:
            current[name]=patch[name]
        else:
            del current[name]
    combined=g.fingerprint(tree.hashes(current))
    return current,live,changed,combined,combined!=g.fingerprint(files)


def combined_check(c,t,v,sha,source,build):
    from core.verification_log import save
    with c.db() as db:
        old=db.execute("SELECT log FROM combined_checks WHERE task=? AND revision=? AND sha=? AND build=?",
                       (t,v,sha,build)).fetchone()
        if old:
            tree.check_log(db,t,v,build,old[0])
            return
    record(c,t,v,sha,"组合验证中","主仓存在无关变动")
    result=tree.run(source)
    log=save(c,t,v,build,result)
    if result.returncode or not g.re.search(r"(?m)^Ran [1-9]\d* tests? in",result.stderr) or not result.stderr.strip().endswith("OK"):
        raise ValueError("组合版本验证失败，核对日志 "+log["id"])
    with c.db(True) as db:
        db.execute("INSERT OR IGNORE INTO combined_checks VALUES(?,?,?,?,?)",(t,v,sha,build,log["id"]))
        tree.audit(db,t,v,build,"组合通过","无关变动：保留原意见，已补组合全量回归")


def acquire(c,t,v,sha,approval):
    # The existing scheduler provides FIFO within priority, aging and bounded leases.
    resources.register(c,MAIN,"workspace")
    with c.db() as db:
        prior=db.execute("""SELECT request,state FROM resource_requests
            WHERE name=? AND task=? AND revision=? ORDER BY ticket DESC LIMIT 1""",(MAIN,t,v)).fetchone()
    request="merge-"+approval[:32]+"-"+str(time.time_ns())
    if prior and prior["state"] in ("waiting","held"):
        if not prior["request"].startswith("merge-"+approval[:32]+"-"):
            raise ValueError("已有其他工作区申请，须核对并释放原票")
        request=prior["request"]
    ticket=resources.request(c,MAIN,request,ttl=90)
    if ticket["state"]!="held":
        with c.db() as db:
            holder=db.execute("SELECT task FROM resource_requests WHERE name=? AND state='held'",(MAIN,)).fetchone()
        raise ValueError(f"集成等待 #{ticket['ticket']} · "+(holder[0]+" 持票" if holder else "票已失效或前序排队")+"，原参数续办")
    return ticket


def journal(c):
    return tree.path(c.path.parent.resolve(),"install-intent.json")


def flush(folder):
    fd=os.open(folder,os.O_RDONLY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def replace(p,raw,mode):
    p.parent.mkdir(parents=True,exist_ok=True)
    fd,name=tempfile.mkstemp(dir=p.parent,prefix=".install-")
    try:
        with os.fdopen(fd,"wb") as f:
            f.write(raw)
            os.fchmod(fd,mode)
            f.flush()
            os.fsync(fd)
        os.replace(name,p)
        flush(p.parent)
    finally:
        Path(name).unlink(missing_ok=True)


def actual(p):
    if p.is_symlink():
        raise ValueError("目标为链接")
    return tree.hashlib.sha256(p.read_bytes()).hexdigest() if p.exists() else None


def apply_one(name,old,new,data,mode):
    p=tree.path(g.ROOT,name)
    if actual(p)!=old:
        raise ValueError("安装时目标已变："+name)
    if new is None:
        p.unlink()
        flush(p.parent)
    else:
        replace(p,data,mode)


def recover(c):
    """Never replay a delivery. Roll back incomplete writes only if every path is recognized."""
    with c.db(True) as db:
        marker=journal(c)
        if not marker.exists():
            return dict(state="无中断")
        intent=json.loads(marker.read_text())
        t,v,sha=intent["task"],intent["revision"],intent["sha"]
        if not db.execute("SELECT 1 FROM development WHERE task=? AND revision=? AND principal=?",
                          (t,v,g.session_id())).fetchone():
            raise ValueError("仅原会话可恢复")
        base,files,_=tree.candidate(db,t,v,sha)
        keys=tree.affected(base,files,set(),{})
        committed=db.execute("SELECT 1 FROM installations WHERE task=? AND revision=? AND sha=?",(t,v,sha)).fetchone()
        state={k:actual(tree.path(g.ROOT,k)) for k in keys}
        for k,h in state.items():
            if h not in (base.get(k),files.get(k)) or (committed and h!=files.get(k)):
                raise ValueError("恢复目标含未知改动，停止："+k)
        if not committed:
            before=tree.load(db,{k:base[k] for k in keys if k in base})
            for k,h in state.items():
                if h!=base.get(k):
                    apply_one(k,h,base.get(k),before.get(k),intent["modes"][k]&0o777)
            tree.audit(db,t,v,g.fingerprint(files),"已回滚","未结案，保留候选待核")
        marker.unlink()
        flush(marker.parent)
        return dict(task=t,state="已集成" if committed else "已回滚")


@contextmanager
def guard(c,t,v,sha,test,review,approval,require_queue):
    with c.db() as db:
        managed=tree.lane(db,c,t,v)
    if not managed:
        if require_queue or tree.production(c):
            raise ValueError("须先使用 develop 建立独立工作区并验证")
        with c.db(True) as db:
            yield db,False
        return
    ticket=None
    installed=False
    try:
        with c.db() as db:
            if journal(c).exists():
                raise ValueError("主仓有中断记录，先由原会话执行 integration-recover")
            passed,_=quality_close.receipts(db,t,v,sha,test,review)
            if not passed:
                raise ValueError("双岗未明确通过，保留工作区补验")
            source,live,changes,build,extra=check_tree(db,c,t,v,sha)
        # Rollback bytes must survive a crash before the installation transaction commits.
        before={k:tree.path(g.ROOT,k).read_bytes() for k in changes if k in live}
        previous={k:live[k] for k in changes if k in live}
        if tree.hashes(before)!=previous:
            raise ValueError("主仓变动，停止安装")
        with c.db(True) as db:
            tree.store(db,before,previous)
        if extra:
            combined_check(c,t,v,sha,source,build)
        ticket=acquire(c,t,v,sha,approval)
        with c.db(True) as db:
            held=resources.advance(db,MAIN,int(time.time()))
            if (not held or held["ticket"]!=ticket["ticket"] or held["fence"]!=ticket["fence"]
                    or journal(c).exists()):
                raise ValueError("租约失效或存在中断，停止安装")
            if check_tree(db,c,t,v,sha)[3]!=build:
                raise ValueError("集成排队期间基线改变，原单续办")
            yield db,True
            if db.execute("SELECT state FROM tasks WHERE id=?",(t,)).fetchone()[0]!="已验收":
                raise ValueError("未获质量终验，拒绝写入")
            paths={k:tree.path(g.ROOT,k) for k in changes}
            modes={k:(p.stat().st_mode&0o777 if p.exists() else 0o644) for k,p in paths.items()}
            intent=dict(task=t,revision=v,sha=sha,modes=modes)
            replace(journal(c),json.dumps(intent).encode(),0o600)
            installed=True
            expected=tree.hashes(source)
            for k in sorted(changes,key=lambda k:0 if k not in live else 1 if k in expected else 2):
                if held["deadline"]<=time.time():
                    raise ValueError("主仓租约到期")
                apply_one(k,live.get(k),expected.get(k),source.get(k),modes[k])
            if g.fingerprint(tree.hashes(tree.read_tree(g.ROOT)))!=build or held["deadline"]<=time.time():
                raise ValueError("集成后摘要或票期不符")
            db.execute("INSERT INTO installations VALUES(?,?,?,?,?,?,?)",
                       (t,v,sha,held["ticket"],held["fence"],build,approval))
            resources.end(db,held["ticket"],int(time.time()),"released")
            tree.audit(db,t,v,build,"已集成",f"同版双岗通过 · {len(changes)} 个文件")
        recover(c)
    except Exception as exc:
        if installed:
            recover(c)
        if ticket:
            try:
                resources.change(c,"release",ticket["ticket"],ticket["fence"])
            except ValueError:
                pass
        reason=str(exc) if isinstance(exc,ValueError) else "集成异常，检查本机日志"
        state="集成等待" if reason.startswith("集成等待") else "冲突" if "冲突" in reason else "待复验"
        record(c,t,v,sha,state,reason)
        raise
