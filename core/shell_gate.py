"""Check repository sh scripts as input only. Never execute the scripts."""
import os
from pathlib import Path
import subprocess


def scripts(root):
    paths=sorted([*root.glob("*.sh"), *(f for name in ("scripts","core","businesses","tests")
                                      for f in (root/name).rglob("*.sh"))])
    if any(p.resolve()!=p or not p.is_file() for p in paths):
        raise ValueError("拒绝脚本链接或特殊文件")
    return paths


def inspect(path):
    if path.resolve()!=path or not path.is_file():
        raise ValueError("拒绝脚本链接或特殊文件")
    raw=path.read_bytes()
    if b"\0" in raw:
        raise ValueError("脚本内容异常")
    def check(args):
        try:
            status=subprocess.run(args,input=raw,capture_output=True,timeout=15,
                                  env={"PATH":os.defpath,"LC_ALL":"C"})
        except subprocess.TimeoutExpired:
            raise ValueError(f"{path.name} 静态检查超时") from None
        if status.returncode:
            raise ValueError(f"{path.name} {args[0]} 检查失败，请本机核对")
    check(["/bin/sh","-n"])
    tool=next((str(p) for p in map(Path,("/opt/homebrew/bin/shellcheck","/usr/local/bin/shellcheck",
                                        "/usr/bin/shellcheck")) if p.is_file()),None)
    if not tool:
        raise ValueError("缺少 ShellCheck，脚本静态检查未通过")
    check([tool,"--norc","--shell=sh","-"])
