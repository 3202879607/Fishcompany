"""Private task trees and immutable validation inputs. Never copy runtime state."""
import hashlib
import json
from pathlib import Path
import os
import shutil
import subprocess
import sys
import tempfile
import zlib

import governance as g
from core import resources, shell_gate
from economy import digest
from quality_scope import affected

SCHEMA = """
CREATE TABLE IF NOT EXISTS development(
 task TEXT NOT NULL REFERENCES tasks, revision INTEGER NOT NULL, principal TEXT NOT NULL,
 base TEXT NOT NULL, PRIMARY KEY(task,revision));
CREATE TABLE IF NOT EXISTS resolved_inputs(
 task TEXT NOT NULL, revision INTEGER NOT NULL, approval TEXT NOT NULL,
 inputs TEXT NOT NULL, PRIMARY KEY(task,revision,approval));
CREATE TABLE IF NOT EXISTS candidate_blobs(
 hash TEXT PRIMARY KEY NOT NULL, data BLOB NOT NULL);
CREATE TABLE IF NOT EXISTS candidates(
 task TEXT NOT NULL, revision INTEGER NOT NULL, sha TEXT NOT NULL, build TEXT NOT NULL,
 baseline TEXT NOT NULL, files TEXT NOT NULL, areas TEXT NOT NULL, log TEXT NOT NULL,
 PRIMARY KEY(task,revision,sha), FOREIGN KEY(task,revision,sha) REFERENCES checks);
CREATE TABLE IF NOT EXISTS signatures(
 squad INTEGER NOT NULL REFERENCES squads, sha TEXT NOT NULL, verdict TEXT NOT NULL,
 PRIMARY KEY(squad,sha));
CREATE TABLE IF NOT EXISTS delivery_events(
 seq INTEGER PRIMARY KEY,task TEXT NOT NULL, revision INTEGER NOT NULL,
 build TEXT NOT NULL, state TEXT NOT NULL, reason TEXT NOT NULL, created INTEGER DEFAULT(unixepoch()));
CREATE INDEX IF NOT EXISTS delivery_latest ON delivery_events(task,revision,seq);
"""

FOLDERS=("web","plans","core","tests","data","skills",".opencode/plugins","scripts")
SUFFIXES=set(".py .json .js .ts .css .html .md .txt .sb .plist .svg .patch .sh .cjs".split())


def audit(db,task,rev,build,state,reason=""):
    db.execute("INSERT INTO delivery_events(task,revision,build,state,reason) VALUES(?,?,?,?,?)",
               (task,rev,build,state,reason))


def path(root,name):
    p=root/name
    if not p.is_relative_to(root) or p.resolve()!=p or not root.is_absolute():
        raise ValueError("拒绝链接或越界路径")
    return p


def read_tree(root,*,strict=False):
    if root.resolve()!=root or not root.is_dir():
        raise ValueError("工作区不存在或为链接")
    files={}
    if strict:
        for folder,allowed in ((".agents","skills"),(".opencode","plugins")):
            parent=path(root,folder)
            if parent.exists() and any(p.name!=allowed for p in parent.iterdir()):
                raise ValueError("工作区含未登记目录："+folder)
    for folder in (".",*FOLDERS):
        directory=path(root,folder)
        for p in directory.glob("*" if folder=="." else "**/*"):
            name=str(p.relative_to(root))
            if p.is_symlink():
                raise ValueError("源码含链接："+name)
            if p.is_dir():
                if strict and folder=="." and p.name not in {s.split("/")[0] for s in FOLDERS}|{"__pycache__"}:
                    raise ValueError("工作区含未登记目录："+name)
                continue
            if p.suffix not in SUFFIXES:
                if strict and p.name!=".DS_Store" and "__pycache__" not in p.parts:
                    raise ValueError("未登记输入："+name)
                continue
            if not p.is_file() or p.stat().st_nlink!=1:
                raise ValueError("仅接受独立普通文件："+name)
            files[name]=p.read_bytes()
    return files


def hashes(files):
    result={k:hashlib.sha256(v).hexdigest() for k,v in sorted(files.items())}
    affected(result,{},set(),{})
    return result


def write_tree(root,files):
    root.mkdir(mode=0o700,parents=True)
    for name,raw in files.items():
        p=path(root,name)
        p.parent.mkdir(parents=True,exist_ok=True)
        with p.open("xb") as f:
            f.write(raw)


def directory(company,task,rev,who):
    home=company.path.parent.resolve()
    return path(home,"development/"+digest(json.dumps([task,rev,who])))


def production(company):
    return company.path.resolve()==g.ROOT/".fish"/"company.sqlite"


def archive(company,task,revision):
    """Move a delivered, unchanged workspace out of active use; never delete it."""
    with company.db(True) as db:
        who=g.session_id()
        row=db.execute("""SELECT d.base,i.sha FROM development d JOIN installations i USING(task,revision)
            WHERE d.task=? AND d.revision=? AND d.principal=?""",(task,revision,who)).fetchone()
        if not row:
            raise ValueError("仅原会话可归档已集成工作区")
        root=directory(company,task,revision,who)
        target=path(company.path.parent.resolve(),"delivered/"+root.name)
        if target.exists() or not root.is_dir():
            raise ValueError("已归档或工作区缺失")
        base,files,_=candidate(db,task,revision,row[1])
        expected=json.loads(row[0])
        for name in affected(base,files,set(),{}):
            if name in files:
                expected[name]=files[name]
            else:
                expected.pop(name,None)
        if hashes(read_tree(root,strict=True))!=expected:
            raise ValueError("含未交付改动，保留工作区")
        target.parent.mkdir(mode=0o700,exist_ok=True)
        root.rename(target)
        return dict(directory=str(target))


def lane(db,company,task,rev):
    row=db.execute("SELECT principal,base FROM development WHERE task=? AND revision=?",(task,rev)).fetchone()
    if not row:
        return None
    if resources.identity(db)!=(row[0],task,rev):
        raise ValueError("仅原会话可用该工作区")
    return directory(company,task,rev,row[0]),json.loads(row[1])


def resolve(company,task,revision,names,approve=None):
    """After manual merging in the draft, accept the reviewed live inputs as new origins."""
    with company.db(True) as db:
        work=lane(db,company,task,revision)
        if not work or not names or len(set(names))!=len(names):
            raise ValueError("须指定独立工作区及不重复的冲突路径")
        root,base=work
        draft=read_tree(root,strict=True)
        source=read_tree(g.ROOT)
        edited,live=hashes(draft),hashes(source)
        rows={}
        for name in sorted(names):
            if base.get(name) in (live.get(name),edited.get(name)):
                raise ValueError("仅可核对双方都改动的文件")
            rows[name]=[base.get(name),live.get(name),edited.get(name)]
        inputs=json.dumps([task,revision,g.session_id(),rows])
        key=digest(inputs)
        if not approve:
            return dict(approve=key,original_live_merged=rows)
        if approve!=key:
            raise ValueError("冲突预览已变化，重新核对")
        for name in names:
            if name in live:
                base[name]=live[name]
            else:
                base.pop(name,None)
        for blobs,manifest in ((source,live),(draft,edited)):
            store(db,blobs,{k:manifest[k] for k in names if k in manifest})
        db.execute("INSERT INTO resolved_inputs VALUES(?,?,?,?)",(task,revision,key,inputs))
        db.execute("UPDATE development SET base=? WHERE task=? AND revision=?",
                   (json.dumps(base,sort_keys=True),task,revision))
        audit(db,task,revision,"","待复验","项目鱼已核对冲突："+", ".join(names[:5]))
        return dict(updated=sorted(names))


def start(company,task,revision):
    with company.db() as db:
        if path(company.path.parent.resolve(),"install-intent.json").exists():
            raise ValueError("主仓有未核对的集成记录")
        who,t,v=resources.identity(db)
        if (t,v)!=(task,revision):
            raise ValueError("工作区绑定或版本不符")
        active=lane(db,company,t,v)
        if active:
            if not active[0].is_dir():
                raise ValueError("工作区丢失，停止并核对原件")
            return dict(directory=str(active[0]),base=g.fingerprint(active[1]))
    root=directory(company,t,v,who)
    files=read_tree(g.ROOT)
    base=hashes(files)
    write_tree(root,files)
    if hashes(read_tree(g.ROOT))!=base:
        shutil.rmtree(root)
        raise ValueError("取基线期间主仓变化，请重取")
    with company.db(True) as db:
        if resources.identity(db)!=(who,t,v):
            raise ValueError("工作区登记期间绑定变更")
        store(db,files,base)
        db.execute("INSERT INTO development VALUES(?,?,?,?)",(t,v,who,json.dumps(base)))
        audit(db,t,v,g.fingerprint(base),"开发中")
    return dict(directory=str(root),base=g.fingerprint(base))


def store(db,files,manifest):
    known={r[0] for r in db.execute("SELECT hash FROM candidate_blobs")}
    for name,value in manifest.items():
        if value not in known:
            db.execute("INSERT INTO candidate_blobs VALUES(?,?)",(value,zlib.compress(files[name])))
            known.add(value)


def load(db,manifest):
    files={}
    for name,value in manifest.items():
        row=db.execute("SELECT data FROM candidate_blobs WHERE hash=?",(value,)).fetchone()
        if not row:
            raise ValueError("快照原件缺失")
        files[name]=zlib.decompress(row[0])
    if hashes(files)!=manifest:
        raise ValueError("快照内容与回执不符")
    return files


def run(files):
    """Always run a fixed suite on a new copy, with no production HOME or API configuration."""
    with tempfile.TemporaryDirectory(prefix="fish-check-") as tmp:
        home=Path(tmp).resolve()
        root=home/"src"
        write_tree(root,files)
        for script in shell_gate.scripts(root):
            shell_gate.inspect(script)
        env=dict(PATH=os.defpath,LANG="en_US.UTF-8",TMPDIR=str(home),HOME=str(home),
                 PYTHONDONTWRITEBYTECODE="1",PYTHONNOUSERSITE="1")
        if sys.platform!="darwin":
            raise ValueError("验证要求本机 macOS 沙箱")
        profile='''(version 1)(allow default)
          (deny network-outbound)(allow network-outbound (remote ip "localhost:*"))
          (deny file-write*)(allow file-write* (subpath (param "TMP")) (literal "/dev/null"))
          (deny file-write* (subpath (param "SRC")))
          (deny file-read* (subpath (param "PRIVATE")) (subpath (param "USERKEYS")))'''
        cmd=["/usr/bin/sandbox-exec","-D","TMP="+str(home),"-D","SRC="+str(root),
             "-D","PRIVATE="+str(g.ROOT/".fish"),"-D","USERKEYS="+str(Path.home()/".ssh"),
             "-p",profile,sys.executable,"-B","-m","unittest","discover","-v"]
        result=subprocess.run(cmd,cwd=root,env=env,capture_output=True,text=True,timeout=240)
        if hashes(read_tree(root,strict=True))!=hashes(files):
            raise ValueError("隔离源码发生变化")
        return result


def prepare(company,task,rev,work,area):
    from core.quality_gate import DEPENDENCIES
    root,base=work
    draft=read_tree(root,strict=True)
    edited=hashes(draft)
    live=read_tree(g.ROOT)
    baseline=hashes(live)
    original=live.copy()
    changes=affected(base,edited,set(),{})
    conflicts=[k for k in changes if base.get(k)!=baseline.get(k)]
    if conflicts:
        raise ValueError("同文件冲突，保留双方原件："+", ".join(conflicts[:5]))
    areas=set(area or ())
    if not areas<=DEPENDENCIES.keys():
        raise ValueError("业务范围未登记")
    for key in changes:
        parts=key.split("/",2)
        if len(parts)==3 and parts[0]=="businesses" and parts[1] in DEPENDENCIES:
            areas.add(parts[1])
        if key in edited:
            live[key]=draft[key]
        else:
            del live[key]
    if hashes(read_tree(root,strict=True))!=edited or hashes(read_tree(g.ROOT))!=baseline:
        raise ValueError("取候选期间发生写入，请重新取快照")
    from core.dependency_boundary import check
    check(original,live)
    manifest=hashes(live)
    return baseline,manifest,sorted(areas),live


def runtime_id():
    return digest(json.dumps([sys.version,sys.platform,os.uname().release,os.uname().machine,
                              hashlib.sha256(Path(sys.executable).read_bytes()).hexdigest()]))


def check_log(db,t,v,build,log):
    from core.verification_log import fingerprint
    row=db.execute("""SELECT stdout,stderr FROM verification_logs
                      WHERE id=? AND task=? AND revision=? AND build=? AND code=0""",(log,t,v,build)).fetchone()
    if not row:
        raise ValueError("验证原件缺失或版本不符")
    try:
        streams=list(map(zlib.decompress,row))
    except zlib.error:
        raise ValueError("验证日志损坏") from None
    if fingerprint(t,v,build,0,streams)!=log:
        raise ValueError("验证原件不匹配")


def validate(company,task,revision,work,summary,pair,area,recheck):
    from core import verification_log, quality_gate
    t,v=task,revision
    try:
        base,files,areas,source=prepare(company,t,v,work,area)
    except ValueError as exc:
        with company.db(True) as db:
            audit(db,t,v,"","冲突",str(exc))
        raise
    if recheck:
        areas=[]
        with company.db() as db:
            summary+="；"+quality_gate.recheck_marker(db,recheck)
    build=g.fingerprint(files)
    stamp=digest(json.dumps([base,files,areas]))
    runtime=runtime_id()
    from core.project_workspace import binding
    with company.db() as db:
        projects=binding(db,t,v)
    prefix=("流程指纹 "+pair+"\n" if pair else "")+projects+f"版本 {build}，候选 {stamp}，"
    suffix=f" 项通过。环境 {runtime}\n项目鱼说明：{summary}"
    with company.db(True) as db:
        old=db.execute("""SELECT c.sha,c.report,x.log FROM candidates x JOIN checks c USING(task,revision,sha)
                         WHERE x.task=? AND x.revision=? AND x.build=?""",(t,v,build))
        for key,text,log in old:
            if (text.startswith(prefix+"全量日志 "+log+"，") and text.endswith(suffix) and digest(text)==key):
                check_log(db,t,v,build,log)
                load(db,files)
                audit(db,t,v,build,"复用","同版、同流程、同说明，沿用完整验证")
                db.execute("INSERT OR REPLACE INTO delivery_heads VALUES(?,?,?)",(t,v,key))
                return dict(sha=key,report=text,log=dict(id=log),reused=True)
        audit(db,t,v,build,"验证中")
    try:
        result=run(source)
        log=verification_log.save(company,t,v,build,result)
        match=g.re.search(r"(?m)^Ran (\d+) tests? in",result.stderr)
        if result.returncode or not match or int(match[1])<1 or not result.stderr.strip().endswith("OK"):
            raise ValueError(f"测试未全部通过，查 verify-log {t} {v} {log['id']}")
    except (ValueError, OSError, subprocess.TimeoutExpired) as exc:
        with company.db(True) as db:
            audit(db,t,v,build,"验证失败",str(exc) if isinstance(exc,ValueError) else "验证环境异常或超时")
        raise ValueError("快照验证失败："+str(exc)) from exc
    report=prefix+"全量日志 "+log["id"]+"，退出码 0，原文 "+match[0]+" … OK，本仓隔离测试 "+match[1]+suffix
    sha=digest(report)
    with company.db(True) as db:
        from squads import manifest
        if not lane(db,company,t,v) or pair!=manifest(db,t,v) or projects!=binding(db,t,v):
            raise ValueError("验证期间绑定或流程变化")
        store(db,source,files)
        db.execute("INSERT OR IGNORE INTO materials VALUES(?,?,?)",(t,sha,report))
        db.execute("INSERT OR IGNORE INTO checks VALUES(?,?,?,?,?)",(t,v,sha,build,report))
        db.execute("INSERT OR IGNORE INTO candidates VALUES(?,?,?,?,?,?,?,?)",
                   (t,v,sha,build,json.dumps(base),json.dumps(files),json.dumps(areas),log["id"]))
        audit(db,t,v,build,"验证通过","待同版签署和质量双岗意见")
        db.execute("INSERT OR REPLACE INTO delivery_heads VALUES(?,?,?)",(t,v,sha))
    return dict(sha=sha,report=report,log=log,reused=False)


def candidate(db,t,v,sha):
    row=db.execute("""SELECT x.*,c.report FROM candidates x JOIN checks c USING(task,revision,sha)
                      WHERE x.task=? AND x.revision=? AND x.sha=?""",(t,v,sha)).fetchone()
    if not row:
        return None
    base,files,areas=map(json.loads,(row["baseline"],row["files"],row["areas"]))
    stamp=digest(json.dumps([base,files,areas]))
    if (digest(row["report"])!=sha or g.fingerprint(files)!=row["build"] or
            f"版本 {row['build']}，候选 {stamp}，全量日志 {row['log']}，" not in row["report"]):
        raise ValueError("候选材料不匹配")
    check_log(db,t,v,row["build"],row["log"])
    return base,files,areas
