import unittest
from copy import deepcopy
from core.goal.agenda import prioritize


class TestPrioritize(unittest.TestCase):
    def test_order_and_no_side_effects(self):
        groups = [
            ["reconcile"],
            ["inspect", "review"],
            ["change", "compare", "supply"],
            ["start", "drive", "team"],
            ["hold", "wait", "worker", "schedule", "paused"],
            ["stopped", "history", "task_accepted"],
        ]
        items = [{"name": a, "action": a, "failures": ["x"] * i,
                  "extra": {"receipt": [a]}} for i, g in enumerate(groups) for a in g]
        items.append({"name": "z", "action": "review", "failures": ["x", "x"]})
        items.reverse()
        original = deepcopy(items)
        expected = [a for g in groups for a in sorted(g)]
        expected.insert(1, "z")
        result = prioritize(items)
        self.assertIsNot(result, items)
        self.assertEqual(items, original)
        self.assertEqual(result, [{x["name"]: x for x in original}[n] for n in expected])

    def test_empty(self):
        items = []
        result = prioritize(items)
        self.assertEqual(result, [])
        self.assertIsNot(result, items)

    def test_invalid(self):
        x = {"name": "a", "action": "inspect", "failures": []}
        cases = [None, {}, [None], [{}], [x, dict(x, action="review")]]
        cases += [[dict(x, **{k: v})] for k, v in (("name", ""), ("name", 1), ("action", "unknown"), ("action", []), ("failures", "x"), ("failures", [1]))]
        cases += [[{k: v for k, v in x.items() if k != missing}] for missing in x]
        for items in cases:
            with self.subTest(items=items):
                self.assertRaises(ValueError, prioritize, items)


class AgendaIntegration(unittest.TestCase):
    def test_read_only_feedback(self):
        import tempfile
        from unittest.mock import patch
        from pathlib import Path
        from company import Company
        import governance
        from core.goals import execute
        self.enterContext(patch.dict("os.environ", OPENCODE_SESSION_ID="agenda-test"))
        c = Company(Path(self.enterContext(tempfile.TemporaryDirectory())))
        governance.project(c, "LAB", "goal", "lead")
        c.create("TASK", "example", "local")
        governance.mandate(c, "TASK", 1, "LAB", "backend,tester,review", "9999-12-31", "scope")
        governance.bind(c, "TASK")
        self.assertEqual(execute(c, "next", "TASK"), [])
        for name in ("a", "z"):
            execute(c, "create", "TASK", name, 2, "create"+name, kind="general",
                    role="backend", objective="导出", criterion="只生成一份", auto_steps=True)
        for i, reason in enumerate(["结果不符", "重复"], 1):
            execute(c, "retry", "TASK", "z", 2, "retry"+str(i), i, reason)
        original = execute(c, "show", "TASK", "z")
        agenda = execute(c, "next", "TASK")
        self.assertEqual([v["name"] for v in agenda], ["z", "a"])
        self.assertEqual(agenda[0], execute(c, "next", "TASK", "z"))
        self.assertEqual(agenda[0]["action"], "change")
        self.assertIn("只生成一份", agenda[0]["next"])
        self.assertEqual(original, execute(c, "show", "TASK", "z"))
        self.assertEqual(c.status()["used"], 0)
        with patch.dict("os.environ", OPENCODE_SESSION_ID="other"):
            self.assertRaises(ValueError, execute, c, "next", "TASK")
