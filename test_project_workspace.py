import json
import os
from pathlib import Path
from subprocess import CompletedProcess
from tempfile import TemporaryDirectory
from unittest import TestCase, mock
from zipfile import ZipFile

from company import Company
import governance as g
from core import candidate_tree as tree, goals, integration, project_runner as runner
from core.project_sources import names,source
from core.project_workspace import origin


class Projects(TestCase):
    def setUp(self):
        tmp=Path(self.enterContext(TemporaryDirectory())).resolve()
        self.enterContext(mock.patch.dict(os.environ,OPENCODE_SESSION_ID="sample"))
        self.enterContext(mock.patch.object(g,"ROOT",tmp/"company"))
        tree.write_tree(g.ROOT,{"a.py":b"pass"})
        self.c=c=Company(tmp/"ledger")
        g.project(c,"P","demo","lead")
        c.create("A","demo","local")
        g.bind(c,"A")
        g.mandate(c,"A",1,"P","backend,tester,review","2099-01-01",8)
        tree.start(c,"A",2)
        goals.execute(c,"create","A","demo",2,"first",kind="general",role="backend",
                      objective="check",criterion="passed",steps=["join"])
        self.src=tmp/"origin"
        tree.write_tree(self.src,{"a.py":b"base","SKILL.md":b"local"})
        self.file=tmp/"plan.json"
        self.spec=dict(mode="snapshot",path=str(self.src),files=["a.py","SKILL.md"],
                       write=["a.py"],needs=[],skills=["SKILL.md"],tests="unittest",artifacts=["a.py"])
        self.file.write_text(json.dumps({"app":self.spec}))

    def call(self,op,**opts):
        return goals.execute(self.c,"workspace","A","demo",operation=op,**opts)

    def approve(self,op,**opts):
        key=self.call(op,**opts)["approve"]
        return self.call(op,approve=key,**opts)

    def test_evidence_chain(self):
        root=Path(self.approve("open",manifest=str(self.file))["directory"])
        (root/"app/a.py").write_bytes(b"next")
        self.assertEqual((self.src/"a.py").read_bytes(),b"base")
        result=CompletedProcess([],0,"","Ran 1 test in 0.1s\n\nOK\n")
        with mock.patch.object(tree,"run",return_value=result),mock.patch.object(runner,"invoke",return_value=result):
            with self.assertRaises(ValueError):
                g.verify(self.c,"A",2,"missing")
            tested=self.approve("test")
            self.assertTrue(tested["passed"])
            checked=g.verify(self.c,"A",2,"joint")
        self.assertIn("工程验收 ",checked["report"])
        with self.c.db() as db:
            args=(db,self.c,"A",2,checked["sha"])
            integration.check_tree(*args)
            for f in [root/"app/a.py",root/"app/SKILL.md",self.src/"a.py",
                      Path(tested["directory"])/"logs/app.json",Path(tested["directory"])/"artifacts/app/a.py"]:
                raw=f.read_bytes()
                f.chmod(0o600)
                f.write_bytes(b"other")
                with self.subTest(file=f),self.assertRaises(ValueError):
                    integration.check_tree(*args)
                f.write_bytes(raw)

    def test_authority(self):
        token=self.call("open",manifest=str(self.file))["approve"]
        (self.src/"a.py").write_text("changed")
        with self.assertRaises(ValueError):
            self.call("open",manifest=str(self.file),approve=token)
        root=Path(self.approve("open",manifest=str(self.file))["directory"])
        self.assertEqual(self.call("skills",project="app")["skills"][0]["text"],"local")
        with self.assertRaises(ValueError):
            self.call("skills",project="other")
        key=self.call("test")["approve"]
        (root/"app/a.py").write_text("edited")
        with self.assertRaises(ValueError):
            self.call("test",approve=key)
        (root/"app/extra.py").write_text("out")
        with self.assertRaises(ValueError):
            self.call("test")
        with mock.patch.dict(os.environ,OPENCODE_SESSION_ID="other"),self.assertRaises(ValueError):
            self.call("status")
        g.suspend(self.c,"A",2)
        with self.assertRaises(ValueError):
            self.call("test",approve=key)

    def test_pause_and_revoke_receipt(self):
        self.approve("open",manifest=str(self.file))
        result=CompletedProcess([],0,"","Ran 1 test in 0.1s\n\nOK\n")
        with mock.patch.object(tree,"run",return_value=result),mock.patch.object(runner,"invoke",return_value=result):
            self.approve("test")
            checked=g.verify(self.c,"A",2,"joint")
            goals.execute(self.c,"pause","A","demo",2,"hold",1,"pause")
            with self.assertRaises(ValueError):
                self.call("test")
            with self.c.db() as db,self.assertRaises(ValueError):
                integration.check_tree(db,self.c,"A",2,checked["sha"])

    def test_read_and_archive(self):
        with self.assertRaises(ValueError):
            origin({"ref":dict(self.spec,mode="read")})
        with self.assertRaises(ValueError):
            origin({"a":self.spec,"b":self.spec})
        for items in [["a","A"],[".env"],["./a"],["../a"],["x\\a"],["a//b"],["/abs"],["x/.git/y"]]:
            with self.assertRaises(ValueError):
                names(items)
        z=self.src/"data.zip"
        with ZipFile(z,"w") as out:
            out.writestr("x",b"ok")
        self.assertEqual(source(dict(self.spec,path=str(z),files=["x"]))[0],{"x":b"ok"})
        with ZipFile(z,"a") as out:
            out.writestr("../other",b"no")
        with self.assertRaises(ValueError):
            source(dict(self.spec,path=str(z),files=["x"]))
        (self.src/"link").symlink_to(self.src/"a.py")
        with self.assertRaises(ValueError):
            source(dict(self.spec,files=["link"]))

    def test_failure_blocks_join(self):
        spec={"a":self.spec,"b":self.spec,"join":dict(self.spec,needs=["a","b"])}
        def run(p,files,deps,tools):
            return None,files,int(files["a.py"]!=b"bad")
        with mock.patch.object(runner,"check",side_effect=run):
            data={k:{"a.py":v} for k,v in zip(spec,[b"bad",b"good",b"test"])}
            report,_=runner.pipeline(spec,data,{},lambda:None,lambda k,r:k)
        self.assertEqual(report["blocked"],["join"])
        self.assertEqual(report["failed"],["a"])
        self.assertEqual(report["projects"]["b"]["state"],"passed")

    def test_no_tests_and_skips(self):
        for raw in ["Ran 0 tests in 0s\n\nOK","Ran 2 tests in 0s\n\nOK (skipped=1)"]:
            self.assertEqual(runner.test_count("unittest",CompletedProcess([],0,"",raw)),0)
        self.assertEqual(runner.test_count("node",CompletedProcess([],0,"# pass 1\n# skipped 1\n","")),0)
