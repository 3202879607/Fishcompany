import unittest
from unittest.mock import patch
import governance
import test_drive191
import test_goal_worker196
from core import goals, goal_relay, goal_worker


class Relay(unittest.TestCase):
    single=test_goal_worker196.Worker.single
    pair=test_goal_worker196.Worker.pair
    request=test_goal_worker196.Worker.request
    deliver=test_drive191.Drive.deliver

    def setUp(self):
        self.start_tree=goal_worker.candidate_tree.start
        test_goal_worker196.Worker.setUp(self)
        goals.execute(self.c,"create","X","chain",2,"chain",kind="general",role="backend",
                      objective="推进",criterion="独立验收",steps=["第一步","第二步"])
        key=goals.execute(self.c,"drive","X","chain")["approve"]
        self.prev=goals.execute(self.c,"drive","X","chain",approve=key)["child"]
        governance.bind(self.c,self.prev)
        self.params=dict(contract=dict(self.request("service"),payer="项目"),expires="9999-12-31")

    def call(self,**kw):
        return goal_relay.relay(self.c,"X","chain",**kw)

    def arm(self):
        preview=self.call(**self.params)
        self.assertEqual(self.call(status=True),[])
        self.assertEqual(governance.context(self.c)["id"],self.prev)
        self.key=preview["approve"]
        self.child=self.call(**self.params,approve=self.key)["child"]
        self.assertFalse(self.calls)
        with self.c.db() as db:
            self.assertFalse(db.execute("SELECT 1 FROM mandates WHERE task=?",(self.child,)).fetchone())

    def accept(self):
        self.deliver(self.prev,"Goal:X/chain/1")

    def test_complete(self):
        self.arm()
        with self.assertRaises(ValueError):
            self.call(resume=self.key)
        self.accept()
        result=goal_relay.after_submit(self.c,self.prev)
        self.assertEqual(result["state"],"review",result)
        self.assertEqual(governance.context(self.c)["id"],self.child)
        self.assertEqual(self.call(resume=self.key),result)
        self.assertEqual(len(self.calls),4)

    def test_cancel(self):
        self.arm()
        self.call(cancel=self.key)
        self.accept()
        self.assertIsNone(goal_relay.after_submit(self.c,self.prev))
        self.assertEqual(self.call(resume=self.key)["phase"],"cancelled")
        self.assertFalse(self.calls)

    def test_revoke(self):
        self.arm()
        self.accept()
        governance.suspend(self.c,"X",2)
        with self.assertRaises(ValueError):
            self.call(resume=self.key)
        self.assertFalse(self.calls)

    def test_crash(self):
        self.arm()
        self.accept()
        with patch.object(goal_worker,"run",side_effect=SystemExit),self.assertRaises(SystemExit):
            self.call(resume=self.key)
        self.assertFalse(self.calls)
        self.assertEqual(self.call(resume=self.key)["state"],"review")
        self.assertEqual(len(self.calls),4)

    def test_invalid_receipt(self):
        self.arm()
        self.deliver(self.prev,"Goal:X/chain/1",answer="缺证")
        with self.assertRaises(ValueError):
            self.call(resume=self.key)
        with self.c.db() as db:
            self.assertFalse(db.execute("SELECT 1 FROM mandates WHERE task=?",(self.child,)).fetchone())
        self.assertFalse(self.calls)

    def test_cli(self):
        import fish,io,json
        from pathlib import Path
        from core import candidate_tree as tree
        from unittest.mock import Mock
        root=self.c.path.parent.resolve()/"source"
        tree.write_tree(root,{"a.py":b"original"})
        self.enterContext(patch.object(governance,"ROOT",root))
        self.enterContext(patch.object(tree,"start",self.start_tree))
        governance.mandate(self.c,self.prev,1,"P","tester,review","9999-12-31",8)
        folder=Path(tree.start(self.c,self.prev,2)["directory"])
        (folder/"a.py").write_text("changed")
        with patch.object(tree,"run",return_value=Mock(stdout="",stderr="Ran 4 tests in 1s\nOK",returncode=0)):
            sha=governance.verify(self.c,self.prev,2,"阶段 Goal:X/chain/1 已核")["sha"]
        ids=[]
        for role,text in (("tester","质量验收通过"),("review","独立回审通过")):
            args=(self.prev,role,"test",sha)
            ids.append(str(self.c.ask(*args,approve=self.c.ask(*args)["approve"],
                transport=lambda _:(text,(20,0,0,2)))["id"]))
        def cli(*args):
            out=io.StringIO()
            with patch("sys.argv",["fish.py",*args]),patch("sys.stdout",out),patch.object(fish,"Company",return_value=self.c):
                fish.main()
            return json.loads(out.getvalue())
        self.path.write_text(json.dumps(self.params["contract"]))
        args=["goal","relay","X","chain","--contract",str(self.path),"--expires",self.params["expires"]]
        key=cli(*args)["approve"]
        self.assertEqual(cli(*args,"--approve",key)["phase"],"armed")
        result=cli("submit",self.prev,"2",sha,"说明",*ids)
        self.assertEqual(result["state"],"已集成")
        self.assertEqual((root/"a.py").read_text(),"changed")
        self.assertEqual(len(result["relay"]["runs"]),4)
        self.assertEqual(result["relay"]["state"],"review")
        self.assertEqual(len(self.calls),4)

    def test_tamper_and_revision(self):
        self.arm()
        self.accept()
        for sql in ("UPDATE tasks SET revision=4 WHERE id=?",
                    "UPDATE checks SET report='篡改' WHERE task=?"):
            with self.c.db(True) as db:
                db.execute("UPDATE tasks SET revision=3 WHERE id=?",(self.prev,))
                db.execute(sql,(self.prev,))
            with self.assertRaises(ValueError):
                self.call(resume=self.key)
            with self.c.db() as db:
                self.assertFalse(db.execute("SELECT 1 FROM mandates WHERE task=?",(self.child,)).fetchone())
            self.assertFalse(self.calls)

    def test_suspend_between_calls(self):
        self.arm()
        self.accept()
        first=self.single
        def suspend(prompt):
            governance.suspend(self.c,"X",2)
            return first(prompt)
        self.single=suspend
        self.assertEqual(self.call(resume=self.key)["state"],"blocked")
        self.assertEqual(len(self.calls),1)

    def test_changed_contract(self):
        key=self.call(**self.params)["approve"]
        self.params["contract"]["goal"]="不同契约"
        with self.assertRaises(ValueError):
            self.call(**self.params,approve=key)
        self.assertFalse(self.call(status=True))
        self.assertFalse(self.calls)

    def test_concurrent(self):
        from concurrent.futures import ThreadPoolExecutor
        self.arm()
        self.accept()
        def wake(_):
            try:
                return self.call(resume=self.key)["state"]
            except ValueError:
                return "busy"
        with ThreadPoolExecutor(2) as pool:
            self.assertIn("review",list(pool.map(wake,range(2))))
        self.assertEqual(len(self.calls),4)

    def test_expired_or_wrong_session(self):
        self.arm()
        self.accept()
        for change in (patch.dict("os.environ",OPENCODE_SESSION_ID="other"),
                       patch.object(goal_relay.operations,"today",return_value="2099-01-01")):
            with change,self.assertRaises(ValueError):
                self.call(resume=self.key)
        self.assertFalse(self.calls)
