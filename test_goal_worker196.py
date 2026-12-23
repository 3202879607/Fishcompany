import json
import os
from pathlib import Path
import subprocess
import sys
import time
from unittest import TestCase
from unittest.mock import patch

from company import Company
import governance
import test_dispatch_plan
from core import dispatch_plan, goal_worker, goals, operations, resources


class Worker(TestCase):
    single=test_dispatch_plan.Dispatch.single
    pair=test_dispatch_plan.Dispatch.pair
    request=test_dispatch_plan.Dispatch.request

    def setUp(self):
        test_dispatch_plan.Dispatch.setUp(self)
        resources.register(self.c,resources.MODEL,"model")
        goals.execute(self.c,"create","X","demo",2,"start",kind="general",role="backend",
                      objective="离线执行",criterion="独立验收",steps=["架构与候选"])
        self.path=self.c.path.parent/"contract.json"
        self.path.write_text(json.dumps(self.request("service")))
        self.enterContext(patch.object(goal_worker.candidate_tree,"start"))
        real=dispatch_plan.plan_work
        self.enterContext(patch.object(dispatch_plan,"plan_work",side_effect=lambda *a:
            real(*a,single=self.single,pair=self.pair)))

    def call(self,**kw):
        return goals.execute(self.c,"worker","X","demo",**kw)

    def start(self,delay=0):
        self.key=self.call(contract=self.path,delay=delay)["approve"]
        return self.call(contract=self.path,delay=delay,approve=self.key)

    def test_complete_and_reopen(self):
        result=self.start()
        self.assertEqual(result["state"],"review",result)
        self.assertEqual(len(self.calls),4)
        self.assertEqual(len(result["runs"]),4)
        self.assertEqual([r["step"] for r in result["runs"]],["architecture","implement","test","selfcheck"])
        self.assertEqual(result["ticket"]["state"],"released")
        self.assertIn("项目鱼审查",result["next"])
        self.assertNotIn("架构或自查",str(result))
        self.c=Company.existing(self.c.path.parent)
        self.path.unlink()
        self.assertEqual(self.call(resume=self.key),result)
        self.assertEqual(self.call(status=True),result)
        self.assertEqual(len(self.calls),4)
        self.assertEqual(goals.execute(self.c,"show","X","demo")["recorded"],0)
        with self.c.db() as db:
            self.assertEqual(db.execute("SELECT state FROM resource_requests").fetchone()[0],"released")

    def test_preview_and_change(self):
        key=self.call(contract=self.path)["approve"]
        self.path.write_text(json.dumps(dict(self.request("service"),goal="改动")))
        with self.assertRaises(ValueError):
            self.call(contract=self.path,approve=key)
        with patch.dict(os.environ,OPENCODE_SESSION_ID="peer"):
            governance.bind(self.c,"X")
            with self.assertRaises(ValueError):
                self.call(contract=self.path)
        with self.c.db() as db:
            self.assertFalse(db.execute("SELECT 1 FROM resource_requests").fetchone())
        self.assertFalse(self.calls)

    def test_pause_after_approval(self):
        def pause(_):
            goals.execute(self.c,"pause","X","demo",2,"stop",1,"人工暂停")
        with patch.object(goal_worker.time,"sleep",side_effect=pause):
            self.assertEqual(self.start(60)["state"],"blocked")
        self.assertEqual(self.call(resume=self.key)["state"],"blocked")
        with self.c.db() as db:
            self.assertEqual(db.execute("SELECT count(*) FROM operation_alerts").fetchone()[0],1)
        self.assertFalse(self.calls)

    def test_crash_after_dispatch(self):
        with patch.object(goal_worker,"finish",side_effect=SystemExit),self.assertRaises(SystemExit):
            self.start()
        self.c=Company.existing(self.c.path.parent)
        self.assertEqual(self.call(resume=self.key)["state"],"review")
        self.assertEqual(len(self.calls),4)

    def test_unknown(self):
        def unknown(_):
            raise TimeoutError
        self.single=unknown
        r=self.start()
        self.assertEqual(r["state"],"blocked")
        self.assertEqual(len(r["runs"]),1)
        self.assertIn("禁止重发",r["next"])
        self.assertEqual(self.call(resume=self.key),r)

    def test_pause_between_seats(self):
        first=self.single
        def pause(prompt):
            goals.execute(self.c,"pause","X","demo",2,"pause",1,"暂停")
            return first(prompt)
        self.single=pause
        self.assertEqual(self.start()["state"],"blocked")
        self.assertEqual(len(self.calls),1)

    def test_crash_then_day_change(self):
        with patch.object(goal_worker,"run",side_effect=SystemExit),self.assertRaises(SystemExit):
            self.start()
        with patch.object(operations,"today",return_value="2099-01-01"):
            self.assertEqual(self.call(resume=self.key)["state"],"blocked")
        self.assertFalse(self.calls)

    def test_resume_waiting_ticket(self):
        with patch.object(goal_worker,"run",side_effect=SystemExit),self.assertRaises(SystemExit):
            self.start()
        original=resources.request(self.c,resources.MODEL,"goal196-"+self.key[:24]+"-test",priority=0,ttl=270)
        self.assertEqual(original["state"],"held")
        self.c=Company.existing(self.c.path.parent)
        self.assertEqual(self.call(resume=self.key)["state"],"review")
        with self.c.db() as db:
            self.assertEqual([tuple(r) for r in db.execute("SELECT ticket,state FROM resource_requests")],
                             [(original["ticket"],"released")])
        self.assertEqual(len(self.calls),4)

    def test_busy_then_wake(self):
        from core import goal_queue
        original=resources.request
        requests=[]
        def busy(*a,**kw):
            requests.append(a[2])
            if len(requests)==1:
                ticket=original(*a,**kw)
                return dict(ticket,state="waiting")
            return original(*a,**kw)
        with patch.object(resources,"request",side_effect=busy),patch.object(goal_queue.time,"sleep"):
            self.assertEqual(self.start()["state"],"review")
        self.assertEqual(len(requests),2)
        self.assertEqual(len(set(requests)),1)
        self.assertEqual(len(self.calls),4)

    def test_budget_after_confirmation(self):
        with patch.object(goal_worker,"run",side_effect=SystemExit),self.assertRaises(SystemExit):
            self.start()
        with patch.dict(operations.CAPS,业务=0):
            self.assertEqual(self.call(resume=self.key)["state"],"blocked")
        self.assertFalse(self.calls)

    def test_concurrent_resume(self):
        from concurrent.futures import ThreadPoolExecutor
        with patch.object(goal_worker,"run",side_effect=SystemExit),self.assertRaises(SystemExit):
            self.start()
        def fire(i):
            try:
                return self.call(resume=self.key)["state"]
            except ValueError:
                return "已占用"
        with ThreadPoolExecutor(2) as pool:
            self.assertIn("review",list(pool.map(fire,[1,2])))
        self.assertEqual(len(self.calls),4)

    def test_process_wake_and_race(self):
        root=self.c.path.parent
        # The isolated CLI has a temporary ledger and local transports only.
        script=root/"fish.py"
        script.write_text(f"""
import sys,os,time
sys.path.insert(0,{str(Path(__file__).resolve().parent)!r})
from pathlib import Path
import fish,company,governance
from core import dispatch_plan,candidate_tree
import test_operations
root=Path(__file__).parent
company.HOME=root
governance.ROOT=root
c=company.Company.existing(root)
fish.Company=lambda:c
candidate_tree.start=lambda *a:None
original=dispatch_plan.plan_work
class Local:
    calls=[]
    def single(self,prompt):
        with (root/"calls").open("a") as f:print(os.getpid(),time.time(),"single",file=f)
        return test_operations.Operations.single(self,prompt)
    def pair(self,messages,key):
        with (root/"calls").open("a") as f:print(os.getpid(),time.time(),"pair",file=f)
        return test_operations.Operations.pair(self,messages,key)
local=Local()
dispatch_plan.plan_work=lambda *a:original(*a,single=local.single,pair=local.pair)
fish.main()
""")
        base=[sys.executable,"-B",str(script),"goal","worker","X","demo"]
        args=["--contract",str(self.path),"--delay","3"]
        seal=json.loads(subprocess.check_output(base+args))["approve"]
        import select
        from contextlib import closing
        with closing(select.kqueue()) as queue:
            meta=json.loads(subprocess.check_output(base+args+["--approve",seal,"--background"]))
            self.assertEqual(meta["state"],"queued")
            self.assertFalse((root/"calls").exists())
            event=select.kevent(meta["pid"],filter=select.KQ_FILTER_PROC,
                                flags=select.KQ_EV_ADD|select.KQ_EV_ONESHOT,fflags=select.KQ_NOTE_EXIT)
            queue.control([event],0,0)
            with subprocess.Popen(base+["--resume",seal],stdout=subprocess.PIPE,stderr=subprocess.PIPE) as rival:
                self.assertTrue(queue.control([],1,15))
                rival.communicate(timeout=15)
        records=[line.split() for line in (root/"calls").read_text().splitlines()]
        self.assertEqual(len(records),4)
        self.assertEqual(len({r[0] for r in records}),1)
        self.assertIn(int(records[0][0]),(meta["pid"],rival.pid))
        self.assertTrue(all(float(r[1])>=meta["due"] for r in records))
        self.assertEqual(self.call(status=True)["state"],"review")
        self.assertEqual(len(self.call(resume=seal)["runs"]),4)

    def test_crash_past_deadline(self):
        with patch.object(goal_worker,"run",side_effect=SystemExit),self.assertRaises(SystemExit):
            self.start()
        self.c=Company.existing(self.c.path.parent)
        end=self.call(status=True)["deadline"]
        with patch.object(time,"time",return_value=end):
            self.assertEqual(self.call(resume=self.key)["state"],"blocked")
        self.assertEqual(self.call(resume=self.key)["state"],"blocked")
        self.assertFalse(self.calls)
