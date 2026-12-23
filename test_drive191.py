import os
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from company import Company
from core import coordination, goals, operations
import governance
import power


class Drive(TestCase):
    def setUp(self):
        self.enterContext(patch.dict(os.environ,OPENCODE_SESSION_ID="lead"))
        self.c=c=Company(Path(self.enterContext(TemporaryDirectory())).resolve())
        governance.project(c,"P","实测","lead")
        c.create("A","跨阶段","质量门槛")
        governance.mandate(c,"A",1,"P","backend,tester,review","9999-12-31")
        governance.bind(c,"A")
        coordination.switch(c,"on")
        with c.db(True) as db:
            db.execute("INSERT INTO operation_policy VALUES(1,1,'')")
        goals.execute(c,"create","A","evolve",2,"start",kind="general",role="backend",
                      objective="自动推进",criterion="全部验证",steps=["首阶段","下一阶段"])
        c.create("F201","引导","Goal:A/evolve/1 先行试点")

    def drive(self,**kw):
        return goals.execute(self.c,"drive","A","evolve",**kw)

    def start(self,**kw):
        self.key=self.drive(**kw)["approve"]
        return self.drive(approve=self.key,**kw)

    def resume(self):
        return self.drive(resume=self.key)

    def deliver(self,child,marker,answer="独立回审通过",lines=None,header=None):
        report=(header or "验证通过\n阶段 ")+marker+" 已核对"
        sha=self.c.add(child,report)
        with self.c.db(True) as db:
            ids=[]
            for role,stage,text in [("tester","acceptance","质量验收通过"),("review","review",answer)]:
                n=db.execute("""INSERT INTO runs(task,revision,role,state,model,material,answer,lines)
                    VALUES(?,1,?,'已答复',?,?,?,?)""",(child,role,power.HIGH,sha,text,lines)).lastrowid
                db.execute("INSERT INTO model_routes VALUES(?,'balanced',?,'office',NULL,NULL)",(n,stage))
                ids.append(n)
            db.execute("INSERT INTO checks VALUES(?,1,?,'build',?)",(child,sha,report))
            db.execute("INSERT INTO installations VALUES(?,1,?,?,1,'build','key')",(child,sha,n))
            db.execute("INSERT INTO decisions VALUES(?,2,'accept','双岗')",(child,))
            db.execute("INSERT INTO evidence VALUES(?,1,?,'联测',?,?)",(child,sha,*ids))
            db.execute("UPDATE tasks SET state='已验收',revision=3 WHERE id=?",(child,))

    def test_first_word(self):
        self.start(first="F201")
        self.deliver("F201","Goal:A/evolve/1",header="流程指纹 "+"a"*64+"\n版本 1\n项目鱼说明：")
        self.assertEqual(self.resume()["child"],"F202")
        self.assertEqual(self.resume()["advanced"],[])

    def test_legacy_word_and_fingerprint_integrity(self):
        self.start(first="F201")
        self.deliver("F201","Goal:A/evolve/1",header="流程指纹 "+"a"*64+"\n版本 1\n项目鱼说明： 阶段 ")
        with self.c.db(True) as db:
            original=db.execute("SELECT report FROM checks WHERE task='F201'").fetchone()[0]
            changed=original.replace("a"*64,"b"+"a"*63)
            self.assertEqual(sum(a!=b for a,b in zip(original,changed)),1)
            db.execute("UPDATE checks SET report=? WHERE task='F201'",(changed,))
        self.assertEqual(self.resume()["action"],"hold")
        with self.c.db(True) as db:
            db.execute("UPDATE checks SET report=? WHERE task='F201'",(original,))
        self.assertEqual(self.resume()["child"],"F202")

    def test_first_word_wrong_scope(self):
        self.start(first="F201")
        self.deliver("F201","Goal:A/evolve/1",header="版本 1\n项目鱼说明：")
        with self.c.db(True) as db:
            db.execute("UPDATE events SET note='Goal:A/evolve/10 其他' WHERE task='F201' AND source='立项'")
        self.assertEqual(self.resume()["action"],"hold")

    def test_auto_restart_and_final(self):
        self.assertEqual(self.start(first="F201")["child"],"F201")
        self.assertEqual(self.drive(first="F201",approve=self.key)["resume"],self.key)
        with self.assertRaises(ValueError):
            self.drive(approve=self.key)
        self.deliver("F201","Goal:A/evolve/1")
        with ThreadPoolExecutor(2) as pool:
            results=list(pool.map(lambda i:self.resume(),range(2)))
        self.assertEqual(sum(r["created"] for r in results),1)
        self.assertEqual(sum(len(r["advanced"]) for r in results),1)
        self.c=Company.existing(self.c.path.parent)
        self.assertEqual(self.resume()["child"],"F202")
        with self.c.db() as db:
            self.assertFalse(db.execute("SELECT 1 FROM mandates WHERE task='F202'").fetchone())
            self.assertEqual(db.execute("SELECT count(*) FROM runs").fetchone()[0],2)
        self.deliver("F202","Goal:A/evolve/2")
        self.assertEqual(self.resume()["state"],"review")
        self.assertEqual(self.resume()["advanced"],[])
        history=goals.execute(self.c,"show","A","evolve")["history"]
        self.assertEqual([h["delivery"]["child"] for h in history[1:]],["F201","F202"])

    def test_recap_cross_stage_reuse(self):
        from unittest.mock import patch
        self.start(first="F201")
        for child,n in (("F201",1),("F202",2)):
            self.deliver(child,f"Goal:A/evolve/{n}")
            self.resume()
        recap=lambda: goals.execute(self.c,"recap","A","evolve")
        proofs=recap()["deliveries"]
        proofs[1]["review"]=proofs[0]["test"]
        with patch("core.goal_reuse.verified",side_effect=proofs),self.assertRaisesRegex(ValueError,"质量回执重复"):
            recap()
        self.assertTrue(recap()["ready_for_review"])

    def test_recap(self):
        def summary():
            return goals.execute(self.c,"recap","A","evolve")
        self.start(first="F201")
        self.assertEqual(summary()["remaining"],2)
        self.assertFalse(summary()["ready_for_review"])
        self.deliver("F201","Goal:A/evolve/1")
        self.resume()
        self.assertEqual(summary()["verified"],1)
        self.assertFalse(summary()["ready_for_review"])
        with patch.dict(os.environ,OPENCODE_SESSION_ID="peer"):
            governance.bind(self.c,"A")
            with self.assertRaises(ValueError):
                summary()
        self.deliver("F202","Goal:A/evolve/2")
        self.resume()
        result=summary()
        self.assertEqual((result["verified"],result["remaining"],result["state"]),(2,0,"review"))
        self.assertTrue(result["ready_for_review"])
        with self.c.db() as db:
            self.assertEqual(db.execute("SELECT state FROM tasks WHERE id='A'").fetchone()[0],"进行中")
        self.assertEqual([r["child"] for r in result["deliveries"]],["F201","F202"])
        self.assertEqual(result,summary())
        with self.c.db(True) as db:
            db.execute("DELETE FROM installations WHERE task='F201'")
        with self.assertRaises(ValueError):
            summary()

    def test_preview_scope_and_manual_bypass(self):
        p=self.drive()
        with self.assertRaises(ValueError):
            self.drive(first="F201",approve=p["approve"])
        with self.c.db() as db:
            self.assertFalse(db.execute("SELECT 1 FROM sqlite_master WHERE name='goal_drives191'").fetchone())
        self.c.create("B","无关","Goal:A/evolve/10 不可误认")
        with self.assertRaises(ValueError):
            self.drive(first="B")
        self.start()
        with self.assertRaises(ValueError):
            goals.execute(self.c,"record","A","evolve",2,"fake",1,"声称完成",self.c.add("A","自述"))
        with self.assertRaises(ValueError):
            self.drive(resume=self.key,first="F201")
        with patch.dict(os.environ,OPENCODE_SESSION_ID="another"):
            governance.bind(self.c,"A")
            with self.assertRaises(ValueError):
                self.resume()

    def test_wait_and_revoke(self):
        self.start(first="F201")
        goals.execute(self.c,"pause","A","evolve",2,"p",1,"暂停")
        self.deliver("F201","Goal:A/evolve/1")
        self.assertEqual(self.resume()["state"],"paused")
        goals.execute(self.c,"resume","A","evolve",2,"r",2,"续办")
        with patch.dict(operations.CAPS,项目=0):
            self.assertEqual(self.resume()["action"],"hold")
        with self.c.db(True) as db:
            db.execute("INSERT INTO quality_followup VALUES('F201',3,'','发布待决定','')")
        self.assertEqual(self.resume()["action"],"hold")
        governance.suspend(self.c,"A",2)
        with self.assertRaises(ValueError):
            self.resume()

    def test_unrelated_or_incomplete(self):
        self.start(first="F201")
        self.deliver("F201","Goal:A/evolve/10")
        self.assertEqual(self.resume()["action"],"hold")

    def test_rejected(self):
        self.start(first="F201")
        self.deliver("F201","Goal:A/evolve/1","需要补证")
        self.assertEqual(self.resume()["action"],"hold")

    def test_unknown_and_not_installed(self):
        self.start(first="F201")
        self.deliver("F201","Goal:A/evolve/1")
        with self.c.db(True) as db:
            db.execute("INSERT INTO runs(task,state) VALUES('F201','待核对')")
        self.assertEqual(self.resume()["reason"],"先核对原号")
        with self.c.db(True) as db:
            db.execute("UPDATE runs SET state='未发出' WHERE state='待核对'")
            db.execute("DELETE FROM installations")
        self.assertEqual(self.resume()["action"],"hold")
        self.assertEqual(goals.execute(self.c,"show","A","evolve")["recorded"],0)

    def test_no_recursive_drive(self):
        self.c.create("F9201","引导","Goal:A/evolve/1 先行试点")
        self.start(first="F9201")
        governance.bind(self.c,"F9201")
        governance.mandate(self.c,"F9201",1,"P","backend,tester,review","9999-12-31")
        goals.execute(self.c,"create","F9201","sub",2,"start",kind="general",role="backend",
                      objective="检查",criterion="复核",steps=["一步"])
        with self.assertRaisesRegex(ValueError,"递归"):
            goals.execute(self.c,"drive","F9201","sub")

    def test_partial(self):
        self.start(first="F201")
        self.deliver("F201","Goal:A/evolve/1",lines="1:1")
        with self.assertRaises(ValueError):
            self.resume()

    def test_reuse(self):
        goals.execute(self.c,"create","A","audit",2,"audit",kind="general",role="backend",
                      objective="实测",criterion="复核",steps=["复盘"])
        def read(stage=1,source="evolve"):
            return goals.execute(self.c,"reuse","A","audit",source=source,stage=stage)
        self.start(first="F201")
        with self.assertRaises(ValueError):
            read()
        self.deliver("F201","Goal:A/evolve/1 并发一次 私有记录")
        self.resume()
        before=goals.execute(self.c,"show","A","audit")
        self.c=Company.existing(self.c.path.parent)
        result=read()
        self.assertEqual(len(result["suggestions"]),1)
        self.assertNotIn("私有记录",str(result))
        self.assertEqual(before,goals.execute(self.c,"show","A","audit"))
        with self.assertRaises(ValueError):
            read(2)
        with self.assertRaises(ValueError):
            read(source="audit")
        with patch.dict(os.environ,OPENCODE_SESSION_ID="peer"):
            governance.bind(self.c,"A")
            with self.assertRaises(ValueError):
                read()
        with self.assertRaises(ValueError):
            goals.execute(self.c,"reuse","B","audit",source="evolve",stage=1)
        goals.execute(self.c,"create","A","other",2,"other",kind="general",role="tester",
                      objective="验收",criterion="检查",steps=["检查"])
        with self.assertRaises(ValueError):
            goals.execute(self.c,"reuse","A","other",source="evolve",stage=1)
        with self.c.db(True) as db:
            db.execute("UPDATE mandates SET expires='2000-01-01' WHERE task='A'")
        with self.assertRaises(ValueError):
            read()
        with self.c.db(True) as db:
            db.execute("UPDATE mandates SET expires='9999-12-31' WHERE task='A'")
            db.execute("DELETE FROM installations")
        with self.assertRaises(ValueError):
            read()

    def test_tracking_and_crash(self):
        self.c.create("MAIN","专项目标","不继承")
        self.start(first="F201",track=["2:MAIN"])
        self.deliver("F201","Goal:A/evolve/1")
        original=self.c.create_in
        def fail(*args,**kwargs):
            original(*args,**kwargs)
            raise RuntimeError("写后崩溃")
        with patch.object(self.c,"create_in",side_effect=fail),self.assertRaises(RuntimeError):
            self.resume()
        self.assertEqual(goals.execute(self.c,"show","A","evolve")["recorded"],0)
        self.assertEqual(self.resume()["child"],"F202")
        with self.c.db() as db:
            self.assertEqual(dict(db.execute("SELECT * FROM tracking_links")),{"F202":"MAIN"})
