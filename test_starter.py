import tempfile
import unittest
from pathlib import Path
from datetime import date
from unittest.mock import patch
from company import Company
from core import dispatch_plan
import fishcore, governance, portfolio

class Starter(unittest.TestCase):
    def setUp(self):
        d=tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.c=Company(Path(d.name))

    def test_empty(self):
        self.assertEqual(portfolio.portfolio(self.c),dict(projects=[],work={}))
        state=self.c.status()
        self.assertEqual(state["tasks"],[])
        self.assertEqual(state["used"],0)
        self.assertEqual(len(state["employees"]),11)
        self.assertEqual(len(governance.build_id()),64)

    def test_registry(self):
        sheet=fishcore.read(self.c)
        people=set("planner coordinator ceo service assistant knowledge designer frontend backend tester review".split())
        self.assertEqual(set(sheet["people"]),people)
        self.assertEqual(len(sheet["sheets"]),3)
        for mode,s in sheet["sheets"].items():
            self.assertEqual({r["owner"] for r in s["rows"]},people)
            self.assertEqual(len(s["rows"]),len({r["id"] for r in s["rows"]}))

    @patch.dict("os.environ",OPENCODE_SESSION_ID="isolated-test")
    def test_project(self):
        c=self.c
        governance.project(c,"LAB","示例","项目鱼")
        c.create("TEST1","练习","隔离")
        c.create("TEST1","练习","隔离")
        with self.assertRaises(ValueError):c.create("TEST1","不同名称","隔离")
        governance.bind(c,"TEST1")
        governance.mandate(c,"TEST1",1,"LAB","backend,tester,review",date.today().isoformat(),0)
        again=Company(c.path.parent)
        self.assertEqual(portfolio.portfolio(again)["projects"][0]["ids"],["TEST1"])
        with self.assertRaises(ValueError):
            governance.mandate(c,"TEST1",1,"LAB","frontend",date.today().isoformat(),0)
        with self.assertRaises(ValueError):
            dispatch_plan.plan_work(c,"TEST1",2,dict(goal="test",payer="项目",acceptance="ok",deliverables={"service":"test"}))
        self.assertEqual(c.status()["used"],0)
