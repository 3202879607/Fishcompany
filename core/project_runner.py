"""Offline checks on disposable copies of reviewed projects, never on their originals."""
import os
import hashlib
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile

from core.project_sources import scan,hashes


def materialize(root,files,readonly=False):
    root.mkdir(mode=0o700,parents=True)
    for key,data in files.items():
        target=root/key
        target.parent.mkdir(parents=True,exist_ok=True)
        with target.open("xb") as out:
            out.write(data)
        if readonly:
            target.chmod(0o400)


def runtime(spec):
    tools={"python":str(Path(sys.executable).resolve())}
    if any(p["tests"]=="node" for p in spec.values()):
        node=shutil.which("node")
        if not node:
            raise ValueError("缺少 Node")
        tools["node"]=str(Path(node).resolve())
    versions={}
    for k,v in tools.items():
        with open(v,"rb") as binary:
            versions[k]=[v,hashlib.file_digest(binary,"sha256").hexdigest()]
    return versions


PROFILE="""(version 1)(allow default)
(deny network*)(deny file-write*)
(allow file-write* (subpath (param "TMP")) (literal "/dev/null"))
(deny file-write* (subpath (param "SRC")))
(deny file-read* (subpath "/Users") (subpath "/Volumes") (subpath "/private/var/folders"))
(allow file-read-metadata (subpath "/private/var/folders"))
(allow file-read* (subpath (param "TMP")) (subpath (param "PY")) (literal (param "TOOL")))
"""


def invoke(home,program,args,building=False):
    if sys.platform!="darwin" or not Path("/usr/bin/sandbox-exec").is_file():
        raise ValueError("外部执行需要 macOS sandbox-exec")
    root=home/"src"
    command=["/usr/bin/sandbox-exec","-D","TMP="+str(home),"-D","SRC="+str(root),
             "-D","PY="+str(Path(sys.base_prefix).resolve()),"-D","TOOL="+program,
             "-p",PROFILE,"--",program,*args]
    env=dict(PATH=os.defpath,HOME=str(home),TMPDIR=str(home),LANG="en_US.UTF-8",
             FISH_DEPS=str(root/"deps"),FISH_OUT=str(home/"out" if building else root/"artifacts"))
    return subprocess.run(command,cwd=root/"project",env=env,timeout=90,capture_output=True,
                          text=True,errors="replace")


def test_count(kind,result):
    if result.returncode:
        return 0
    if kind=="unittest":
        match=re.search(r"(?m)^Ran ([1-9]\d*) tests? in [^\n]+\n\nOK\s*\Z",result.stderr)
    else:
        match=re.search(r"(?m)^# pass ([1-9]\d*)$",result.stdout)
        if re.search(r"(?m)^# (skipped|todo|fail|cancelled) [1-9]",result.stdout):
            return 0
    return int(match[1]) if match else 0


def check(p,files,deps,tools):
    with tempfile.TemporaryDirectory(prefix="project-check-") as tmp:
        home=Path(tmp).resolve()
        src=home/"src"
        materialize(src/"project",files)
        materialize(src/"deps",deps)
        outputs=files
        build_log=""
        if p.get("build"):
            (home/"out").mkdir()
            built=invoke(home,tools["python"][0],["-IBS","build.py"],True)
            if built.returncode:
                return built,{},0
            build_log=built.stdout+built.stderr
            outputs=scan(home/"out")
        if not set(p["artifacts"])<=outputs.keys():
            raise ValueError("缺声明产物")
        selected={k:outputs[k] for k in p["artifacts"]}
        materialize(src/"artifacts",selected)
        kind=p["tests"]
        if kind=="node":
            result=invoke(home,tools["node"][0],["--test","--test-reporter=tap"])
        else:
            result=invoke(home,tools["python"][0],["-EBS","-m","unittest","discover","-v"])
        count=test_count(kind,result)
        result.stdout=build_log+result.stdout
        if scan(src/"artifacts")!=selected or scan(src/"project")!=files or scan(src/"deps")!=deps:
            raise ValueError("执行期间输入被更改")
        return result,selected,count


def pipeline(spec,inputs,tools,guard,save):
    from core.project_order import schedule
    graph={k:p["needs"] for k,p in spec.items()}
    passed,failed=set(),set()
    results,products={},{}
    while True:
        ready,blocked=schedule(graph,passed,failed)
        if not ready:
            return dict(projects=results,blocked=blocked,failed=sorted(failed)),products
        for key in ready:
            guard()
            p=spec[key]
            if p["mode"]=="read":
                passed.add(key)
                results[key]=dict(state="read")
                products[key]=inputs[key]
                continue
            deps={f"{d}/{k}":v for d in p["needs"] for k,v in products[d].items()}
            result,files,count=check(p,inputs[key],deps,tools)
            guard()
            record=save(key,result)
            results[key]=dict(state="passed" if count else "failed",tests=count,log=record,
                              dependencies=hashes(deps),artifacts=hashes(files))
            if count:
                passed.add(key)
                products[key]=files
            else:
                failed.add(key)
