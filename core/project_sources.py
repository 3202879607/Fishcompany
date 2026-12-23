"""Explicit local file sets. No checkout hooks, submodules or repository commands."""
import hashlib
import json
import os
from pathlib import Path
import re
import stat
import subprocess
import unicodedata
from zipfile import ZipFile

LIMIT=64*1024*1024


def seal(value):
    return hashlib.sha256(json.dumps(value,sort_keys=True,ensure_ascii=False,
                                     separators=(',',':')).encode()).hexdigest()


def hashes(files):
    return {k:hashlib.sha256(v).hexdigest() for k,v in files.items()}


def names(items):
    if not isinstance(items,list) or len(items)>4096:
        raise ValueError("文件清单无效或过大")
    seen=set()
    for item in items:
        if not isinstance(item,str) or len(item)>500 or any(
                c in "\\:" or unicodedata.category(c).startswith("C") for c in item):
            raise ValueError("路径无效")
        key=unicodedata.normalize("NFC",item.casefold())
        for part in key.split("/"):
            if (part in {"",".","..",".git",".fish",".ssh",".venv",".runtime","__pycache__"}
                    or part.startswith(".env") or part.endswith((".key",".pem",".sqlite",".db"))):
                raise ValueError("禁止路径或运行状态")
        if key in seen:
            raise ValueError("重复文件名")
        seen.add(key)
    return items


def regular(path):
    if path.resolve()!=path or not path.is_file() or path.stat().st_nlink!=1:
        raise ValueError("仅允许无链接普通文件")
    if path.stat().st_size>LIMIT:
        raise ValueError("文件过大")
    return path.read_bytes()


def collect(items,read):
    files={}
    size=0
    for key in names(items):
        data=read(key)
        size+=len(data)
        if size>LIMIT:
            raise ValueError("单项目超过64 MiB")
        files[key]=data
    return files


def scan(root):
    if root.resolve()!=root or not root.is_dir():
        raise ValueError("候选目录无效")
    def fail(error):
        raise error
    paths=[]
    for parent,dirs,files in os.walk(root,onerror=fail):
        if any((Path(parent)/d).is_symlink() for d in dirs):
            raise ValueError("禁止目录链接")
        paths.extend(str((Path(parent)/k).relative_to(root)) for k in files)
    return collect(paths,lambda k:regular(root/k))


def git_files(root,items):
    if not (root/'.git').is_dir() or (root/'.git').is_symlink():
        raise ValueError("需要独立 Git 仓库")
    def git(*args):
        return subprocess.run(["/usr/bin/git","--no-replace-objects","--literal-pathspecs",*args],
            cwd=root,env=dict(PATH=os.defpath,GIT_CONFIG_NOSYSTEM="1",GIT_CONFIG_GLOBAL="/dev/null",
            GIT_TERMINAL_PROMPT="0",GIT_ALLOW_PROTOCOL="",GIT_NO_LAZY_FETCH="1"),
            capture_output=True,timeout=20,check=True).stdout
    commit=git("rev-parse","--verify","HEAD^{commit}").decode().strip()
    def read(key):
        entry=git("ls-tree","-z",commit,"--",key)
        if not entry.startswith((b'100644 blob ',b'100755 blob ')):
            raise ValueError("仅允许已提交的 Git 普通文件")
        oid=entry.split(b'\t')[0].split()[2].decode()
        if int(git("cat-file","-s",oid))>LIMIT:
            raise ValueError("Git 文件过大")
        return git("cat-file","blob",oid)
    return collect(items,read),commit


def init_branch(root,history):
    """Independent Git metadata for the selected files; no remote or shared refs."""
    env=dict(PATH=os.defpath,GIT_CONFIG_NOSYSTEM="1",GIT_CONFIG_GLOBAL="/dev/null",
             GIT_AUTHOR_NAME="Workspace",GIT_AUTHOR_EMAIL="workspace@example.invalid",
             GIT_COMMITTER_NAME="Workspace",GIT_COMMITTER_EMAIL="workspace@example.invalid")
    def run(*args):
        subprocess.run(["/usr/bin/git","-c","core.hooksPath=/dev/null",*args],cwd=root,
                       env=env,timeout=30,capture_output=True,check=True)
    run("init","--bare","--template=","--initial-branch=task",str(history))
    env.update(GIT_DIR=str(history),GIT_WORK_TREE=str(root))
    run("add","--force","--all")
    run("commit","-m","Selected baseline")


def source(spec):
    mode=spec["mode"]
    root=Path(spec["path"])
    if not root.is_absolute() or not root.exists() or root.resolve()!=root:
        raise ValueError("需要规范的本机绝对路径")
    items=names(spec["files"])
    if not items:
        raise ValueError("未选择文件")
    if mode=="git":
        return git_files(root,items)
    if root.is_dir():
        return collect(items,lambda k:regular(root/k)),None
    if not root.is_file() or root.stat().st_size>LIMIT or root.stat().st_nlink!=1:
        raise ValueError("压缩包无效")
    with ZipFile(root) as z:
        names([entry.filename.rstrip("/") for entry in z.infolist()])
        def read(key):
            entry=z.getinfo(key)
            if entry.file_size>LIMIT or stat.S_IFMT(entry.external_attr>>16) not in (0,stat.S_IFREG):
                raise ValueError("压缩条目无效")
            return z.read(entry)
        return collect(items,read),None


def validate(spec):
    required={"mode","path","files","write","needs","skills","tests","artifacts"}
    if not isinstance(spec,dict) or not 1<=len(spec)<=16:
        raise ValueError("需要1至16个工程")
    for key,p in spec.items():
        if not re.fullmatch("[a-z][a-z0-9_-]{0,31}",key) or not isinstance(p,dict) or set(p)-{"build"}!=required:
            raise ValueError("工程编号或字段无效")
        if "build" in p and (p["build"]!="build.py" or p["mode"]=="read" or "build.py" not in p["files"]):
            raise ValueError("仅支持明确指定的 build.py")
        if p["mode"] not in ("read","snapshot","git") or not isinstance(p["path"],str):
            raise ValueError("接入方式无效")
        for field in ("write","files","skills","artifacts","needs"):
            names(p[field])
        names(list(set(p["files"]+p["write"])))
        if not set(p["skills"])<=set(p["files"]) or set(p["write"])&set(p["skills"]):
            raise ValueError("技能须来自清单且只读")
        if p["mode"]=="read":
            if p["write"] or p["artifacts"] or p["tests"] is not None:
                raise ValueError("只读工程不可写入或执行")
        elif not p["write"] or not p["artifacts"] or p["tests"] not in ("unittest","node"):
            raise ValueError("缺写入范围、产物或测试配置")
