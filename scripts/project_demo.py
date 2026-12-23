"""Offline acceptance exercise. Works only on synthetic, disposable inputs."""
from datetime import date
import json
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
from zipfile import ZipFile


def demo(tmp):
    src=Path(__file__).resolve().parents[1]
    sys.path.insert(0,str(src))
    from core.candidate_tree import read_tree,write_tree
    root=tmp/"company"
    write_tree(root,read_tree(src))
    env=dict(PATH=os.environ["PATH"],HOME=str(tmp),OPENCODE_SESSION_ID="project-demo",LANG="en_US.UTF-8")

    def cli(*args,fail=False):
        r=subprocess.run([sys.executable,"-EB","fish.py",*args],cwd=root,env=env,
                         capture_output=True,text=True,timeout=300)
        if fail:
            assert r.returncode and "error:" in r.stderr,r.stdout
            return
        if r.returncode:
            raise RuntimeError(r.stderr[-600:])
        return json.loads(r.stdout or "{}")

    cli("project","LAB","Offline","lead")
    cli("create","DEMO","joint","synthetic")
    cli("bind","DEMO")
    cli("mandate","DEMO","1","LAB","backend,tester,review",date.today().isoformat(),"8")
    cli("develop","DEMO","2")
    cli("goal","create","DEMO","joint","2","first","general","backend","joint","passed","--step","validate")
    repo=tmp/"lib"
    repo.mkdir()
    (repo/"value.txt").write_text("1")
    (repo/"test_value.py").write_text("""import unittest,os
from pathlib import Path
class Test(unittest.TestCase):
    def test_value(self):
        self.assertEqual(Path('value.txt').read_text(),'2')
        self.assertEqual((Path(os.environ['FISH_OUT'])/'built.txt').read_text(),'2')
""")
    (repo/"build.py").write_text("from pathlib import Path\nimport os\n(Path(os.environ['FISH_OUT'])/'built.txt').write_bytes(Path('value.txt').read_bytes())\n")
    for args in [["init","-q","--template="],["add","."],["commit","-qm","demo"]]:
        subprocess.run(["/usr/bin/git","-c","user.name=Demo","-c","user.email=demo@example.invalid",
                        "-c","core.hooksPath=/dev/null",*args],cwd=repo,env=env,check=True)
    rules=tmp/"rules"
    rules.mkdir()
    (rules/"SKILL.md").write_text("Compare both inputs.")
    archive=tmp/"check.zip"
    with ZipFile(archive,"w") as z:
        z.writestr("test_joint.py","""from pathlib import Path
import os,unittest
class Joint(unittest.TestCase):
    def test_joint(self):
        root=Path(os.environ['FISH_DEPS'])
        self.assertEqual((root/'lib/built.txt').read_text(),'2')
        self.assertIn('both',(root/'rules/SKILL.md').read_text())
""")
    spec=dict(
        rules=dict(mode="read",path=str(rules),files=["SKILL.md"],write=[],skills=["SKILL.md"],
                   needs=[],tests=None,artifacts=[]),
        lib=dict(mode="git",path=str(repo),files=["test_value.py","value.txt","build.py"],
                 write=["value.txt"],skills=[],needs=[],build="build.py",tests="unittest",artifacts=["built.txt"]),
        joint=dict(mode="snapshot",path=str(archive),files=["test_joint.py"],write=["test_joint.py"],
                   skills=[],needs=["lib","rules"],tests="unittest",artifacts=["test_joint.py"]))
    manifest=tmp/"projects.json"
    manifest.write_text(json.dumps(spec))
    cmd=["goal","workspace","DEMO","joint"]

    def confirm(*args):
        key=cli(*cmd,*args)["approve"]
        return cli(*cmd,*args,"--approve",key)

    work=Path(confirm("open","--manifest",str(manifest))["directory"])
    failed=confirm("test")
    assert failed["report"]["blocked"]==["joint"] and failed["report"]["failed"]==["lib"],failed
    cli("verify","DEMO","2","blocked",fail=True)
    (work/"lib/value.txt").write_text("2")
    passed=confirm("test")
    assert passed["passed"] and cli(*cmd,"status")["inputs_match"],passed
    assert (repo/"value.txt").read_text()=="1"
    delivered=Path(passed["directory"])
    assert (delivered/"changes/lib/value.txt").read_text()=="2"
    if "--verify" in sys.argv:
        checked=cli("verify","DEMO","2","joint")
        assert "工程验收 " in checked["report"]
        print(checked["sha"])
    artifact=delivered/"artifacts/lib/built.txt"
    artifact.chmod(0o600)
    artifact.write_text("changed")
    assert not cli(*cmd,"status")["inputs_match"]
    cli("verify","DEMO","2","tampered",fail=True)
    print("OK: Git + read-only + ZIP; build, block, resume, joint, original intact, reject altered output")


if __name__=="__main__":
    with TemporaryDirectory() as folder:
        demo(Path(folder).resolve())
