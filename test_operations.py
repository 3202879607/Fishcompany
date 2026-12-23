import os
import time
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase, mock
import governance
import power
import fishcore
from company import Company
from core import operations as op, office_rotation as rot, steward


class Operations(TestCase):
    def setUp(self):
        temp=TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        env=mock.patch.dict(os.environ,OPENCODE_SESSION_ID="six")
        env.start()
        self.addCleanup(env.stop)
        self.c=Company(Path(temp.name))
        self.c.create("X","普通开发","后端")
        governance.project(self.c,"P","目标","项目鱼")
        governance.mandate(self.c,"X",1,"P","backend,tester,review","9999-12-31")
        governance.bind(self.c,"X")
        self.c.budget(10)
        self.args=self.c,"X",2,"backend","接口\n[实现鱼]\n实现\n[测试鱼]\n独测","业务"
        now=int(time.time())
        steward.save(self.c,"official","balance","fen",10000,0,0,now-1,now+600,True)
        op.switch(self.c,0,True)
        self.calls=[]

    def single(self,prompt):
        self.calls.append(prompt)
        return "架构或自查",(10,0,0,10)

    def pair(self,messages,key):
        self.calls.append(messages)
        test="测试鱼" in messages[0]["content"][:12]
        return "测试" if test else "实现",(10,0,0,10),str(len(self.calls)),power.HIGH if test else power.MODEL

    def execute(self,key=None):
        key=key or op.automate(*self.args)["approve"]
        return op.automate(*self.args,approve=key,single=self.single,pair=self.pair)

    def test_all_steps(self):
        result=self.execute()
        self.assertEqual(result["state"],"待项目鱼复核")
        self.assertEqual(len(self.calls),4)
        self.assertTrue(self.execute()["reused"])
        self.assertEqual(len(self.calls),4)
        rows=fishcore.read(self.c)["automation"]["rows"]
        self.assertEqual([r["spent"] for r in rows],[1,0,0,0,0])
        self.assertEqual(rows[0]["estimate"],"0.0002")
        self.assertEqual(sum(r["held"] for r in rows),0)
        with mock.patch.object(op,"today",return_value="2099-02-01"):
            self.assertFalse(any(r["spent"] for r in fishcore.read(self.c)["automation"]["rows"]))

    def test_capacity_changes_between_preview_and_claim(self):
        key=op.automate(*self.args)["approve"]
        original=op.claim
        def drift(*args):
            result=original(*args)
            op.CAPS["业务"]=0
            return result
        with mock.patch.dict(op.CAPS),mock.patch.object(op,"claim",side_effect=drift):
            with self.assertRaises(op.BudgetError):
                self.execute(key)
        self.assertFalse(self.calls)
        with self.c.db() as db:
            for table in ("automatic_jobs","auto_leases","department_holds","runs"):
                self.assertEqual(db.execute("SELECT count(*) FROM "+table).fetchone()[0],0)

    def test_two_previews_one_budget(self):
        from concurrent.futures import ThreadPoolExecutor
        from threading import Barrier
        fence=Barrier(2)
        def contend(n):
            with self.c.db() as db:
                op.require_budget(db,"X",2,"项目",op.today(),80)
            fence.wait(timeout=5)
            try:
                with self.c.db(True) as db:
                    run=db.execute("""INSERT INTO runs(task,revision,role,state,fingerprint)
                                      VALUES('X',2,'backend','已派发',?)""",(str(n),)).lastrowid
                    op.reserve(db,run,"official",128)
                return True
            except op.BudgetError:
                return False
        with mock.patch.dict(op.CAPS,项目=100), mock.patch.object(op,"charge",return_value=80):
            with ThreadPoolExecutor(2) as pool:
                self.assertCountEqual(pool.map(contend,[1,2]),[True,False])
            with self.c.db() as db:
                self.assertEqual(op.totals(db,"项目",op.today()),(0,80))
                self.assertEqual(db.execute("SELECT count(*) FROM runs").fetchone()[0],1)

    def test_backend_report(self):
        normal=op.automate(*self.args)
        report=op.automate(*self.args,other=True)
        self.assertNotEqual(normal["approve"],report["approve"])
        self.assertEqual(report["flow"]["thinking"],"max")
        def send(token):
            return op.automate(*self.args,other=True,approve=token,single=self.single,pair=self.pair)
        self.assertRaises(ValueError,send,normal["approve"])
        self.assertFalse(self.calls)
        self.assertEqual(send(report["approve"])["state"],"待项目鱼复核")
        self.assertTrue(send(report["approve"])["reused"])
        self.assertEqual(len(self.calls),4)

    def test_over(self):
        with mock.patch.dict(op.CAPS,业务=1):
            preview=op.automate(*self.args)
            key=preview["approve"]
            self.assertIn("仅提交",preview["action"])
            with self.c.db() as db:
                self.assertFalse(db.execute("SELECT 1 FROM operation_alerts").fetchone())
            with self.assertRaisesRegex(op.BudgetError,"差"):
                self.execute(key)
        self.assertRaisesRegex(ValueError,"未派工",self.execute,key)
        with self.c.db() as db:
            self.assertIn("业务部",str(steward.snapshot(db)["alerts"]))
            self.assertEqual(db.execute("SELECT count(*) FROM department_holds").fetchone()[0],0)
        self.assertEqual(len(self.calls),0)

    def test_disable_and_stale(self):
        key=op.automate(*self.args)["approve"]
        op.switch(self.c,1,False)
        self.assertRaises(ValueError,op.switch,self.c,1,True)
        self.assertRaises(ValueError,self.execute,key)
        op.switch(self.c,2,True)
        self.assertRaises(ValueError,self.execute,key)

    def test_owner_only_exact_shortfall(self):
        key=op.automate(*self.args)["approve"]
        with mock.patch.dict(op.CAPS,业务=1):
            self.assertRaises(op.BudgetError,self.execute,key)
            item,=fishcore.read(self.c)["automation"]["pending"]
            self.assertRaises(ValueError,op.decide_budget,self.c,item["id"],item["extra"]+1)
            data=op.decide_budget(self.c,item["id"],item["extra"])
            self.assertFalse(data["pending"])
            self.assertEqual(data["rows"][0]["limit"],1+item["extra"])
            self.assertRaises(ValueError,op.decide_budget,self.c,item["id"],item["extra"])
            with mock.patch.object(op,"today",return_value="2099-03-02"):
                self.assertEqual(fishcore.read(self.c)["automation"]["rows"][0]["limit"],1)
            self.assertFalse(self.calls)

    def test_crash_before_first_send(self):
        key=op.automate(*self.args)["approve"]
        with mock.patch.object(op,"before",side_effect=SystemExit):
            self.assertRaises(SystemExit,op.automate,*self.args,approve=key)
        self.assertEqual(self.execute(key)["state"],"进行中")
        with self.c.db(True) as db:
            db.execute("UPDATE auto_leases SET expires=1")
        self.assertEqual(fishcore.read(self.c)["automation"]["jobs"][0]["state"],"停止待核")
        self.assertEqual(self.execute(key)["state"],"待项目鱼复核")
        self.assertEqual(len(self.calls),4)

    def test_two_checkpoints(self):
        with mock.patch("squads.dispatch",side_effect=ValueError("中断")):
            self.assertRaises(ValueError,self.execute)
        self.assertEqual(len(self.calls),1)
        with mock.patch("squads.selfcheck",side_effect=ValueError("中断")):
            self.assertRaises(ValueError,self.execute)
        self.assertEqual(len(self.calls),3)
        self.assertEqual(self.execute()["state"],"待项目鱼复核")
        self.assertEqual(len(self.calls),4)

    def test_unknown_never_replays(self):
        def fail(*args):
            self.calls.append("sent")
            raise TimeoutError()
        with mock.patch.object(self,"pair",side_effect=fail):
            self.assertRaises(ValueError,self.execute)
        self.assertEqual(self.execute()["state"],"停止待核")
        self.assertEqual(len(self.calls),2)

    def test_manual_payer_persists(self):
        import squads
        args=self.args[:-1]
        token=op.PAYER.set("业务")
        try:
            key=squads.dispatch(*args)["approve"]
            result=squads.dispatch(*args,approve=key,transport=self.pair)
        finally:
            op.PAYER.reset(token)
        preview=squads.selfcheck(self.c,result["squad"])
        self.assertEqual(preview["payer"],"业务")
        squads.selfcheck(self.c,result["squad"],approve=preview["approve"],transport=self.single)
        with self.c.db() as db:
            self.assertEqual([r[0] for r in db.execute("SELECT payer FROM department_holds")],["业务","业务"])

    def snapshot(self,a,b):
        return dict(office="B",profiles=[dict(slot=s,status="5 小时额度未知",windows=[
            dict(remaining=v,expires=int(time.time())+60)]) for s,v in zip("AB",(a,b))])

    def test_rotation(self):
        with mock.patch.object(rot,"observe",return_value=(self.snapshot(6,5),{"A":"A"})),mock.patch.object(rot,"activate") as activate:
            self.assertEqual(op.office(self.c,"X",2),"A")
            activate.assert_called_once_with({"A":"A"},"B","A")
        with mock.patch.object(rot,"observe",return_value=(self.snapshot(5,5),{})),mock.patch.object(rot,"activate") as activate:
            self.assertRaises(ValueError,op.office,self.c,"X",2)
            activate.assert_not_called()
        self.assertFalse(fishcore.read(self.c)["automation"]["enabled"])
        self.assertRaises(ValueError,self.execute)
        op.switch(self.c,2,True)
        with self.c.db() as db:
            self.assertNotIn("已暂停自动派工",str(steward.snapshot(db)["alerts"]))

    def test_login_change(self):
        with mock.patch("core.gpt_quota.current_login",return_value="other"):
            self.assertRaises(ValueError,op.verify_login,"original")

    def test_high_unmetered_full_path(self):
        with self.c.db(True) as db:
            db.execute("UPDATE work_modes SET mode='performance'")
        def model(prompt, model):
            self.calls.append(model)
            return "样例",(10,0,0,2),str(len(self.calls))
        with mock.patch.object(rot,"observe",return_value=(self.snapshot(10,12),{"B":"current"})), \
             mock.patch("core.gpt_quota.current_login",return_value="current"), \
             mock.patch("economy.opencode",side_effect=model):
            p=op.automate(*self.args)
            result=op.automate(*self.args,approve=p["approve"])
        self.assertEqual(result["state"],"待项目鱼复核")
        self.assertEqual(len(self.calls),4)
        self.assertEqual(sum(r["spent"] for r in fishcore.read(self.c)["automation"]["rows"]),0)

    def test_stop_while_running(self):
        with mock.patch.object(self,"single",side_effect=lambda p: ("结果",(1,1,0,1))) as first:
            def finish(p):
                op.switch(self.c,1,False)
                return first(p)
            key=op.automate(*self.args)["approve"]
            self.assertRaises(ValueError,op.automate,*self.args,approve=key,single=finish,pair=self.pair)
        self.assertEqual(self.c.status()["used"],1)
        self.assertFalse(self.calls)
