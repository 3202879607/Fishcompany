"""Offline goal lifecycle and isolation checks using a fresh ledger."""
import tempfile
import unittest
from datetime import date
from pathlib import Path
from unittest.mock import patch

from company import Company
from core import goals, goal_center
import governance


@patch.dict("os.environ", OPENCODE_SESSION_ID="example-only")
class PublicGoals(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.c = Company(Path(folder.name))
        governance.project(self.c, "LAB", "本地演示", "项目鱼")
        self.c.create("TASK01", "导出", "示例")
        governance.mandate(self.c, "TASK01", 1, "LAB", "backend,tester,review",
                           date.today().isoformat(), 1)

    def test_create_resume(self):
        governance.bind(self.c, "TASK01")
        def create():
            return goals.execute(self.c, "create", "TASK01", "export", 2, "first",
                                 kind="general", role="backend", objective="导出清单；失败后重试",
                                 criterion="重复提交只生成一份文件", auto_steps=True)
        self.assertFalse(create()["reused"])
        self.assertTrue(create()["reused"])
        view = goals.execute(Company(self.c.path.parent), "next", "TASK01", "export")
        self.assertTrue(view["readonly"])
        self.assertGreater(len(view["remaining"]), 2)
        self.assertEqual(self.c.status()["used"], 0)

    def test_board_scope(self):
        governance.bind(self.c, "TASK01")
        with self.c.db() as db:
            scope = goal_center.scope(db, "TASK01")
        body = dict(text="让后端鱼学习外部等待，验收：独立复现迟到回执", approve="")
        preview = goal_center.submit(self.c, scope, body)
        self.assertFalse(goals.execute(self.c, "list", "TASK01"))
        body["approve"] = preview["approve"]
        with patch.dict("os.environ", OPENCODE_SESSION_ID="other"):
            self.assertRaises(ValueError, goal_center.submit, self.c, scope, body)
        self.assertFalse(goal_center.submit(self.c, scope, body)["reused"])
        self.assertTrue(goal_center.submit(self.c, scope, body)["reused"])
        self.assertEqual(self.c.status()["used"], 0)
