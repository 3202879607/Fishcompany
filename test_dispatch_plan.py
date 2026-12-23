import json
from unittest import TestCase

import fishcore
import governance
import power
import squads
import test_operations
from core import coordination,operations,dispatch_plan as dp


class Dispatch(TestCase):
    setUp=test_operations.Operations.setUp
    single=test_operations.Operations.single
    pair=test_operations.Operations.pair

    def plan(self,request,approve=None,rev=2):
        return dp.plan_work(self.c,"X",rev,request,approve,single=self.single,pair=self.pair)

    def request(self,*kinds):
        return dict(goal="页面",acceptance="可操作",payer="业务",
                    deliverables={k:self.args[4] for k in kinds})

    def change(self,rows,sheet):
        def send(action):
            return fishcore.save(self.c,json.dumps(dict(confirmed=True,mode="economy",
                version=sheet["version"],action=action,rows=rows)).encode())
        return send("commit:"+send("preview")["token"])

    def test_order(self):
        self.assertEqual(dp.order(["page","service","design"],set()),["designer","backend"])
        self.assertEqual(dp.order(["page"],set()),["frontend"])
        for k,d in [(["design","service","page"],{"designer","frontend"}),
                    (["design","design"],set()),(["service"],{"designer"})]:
            self.assertRaises(ValueError,dp.order,k,d)

    def test_dependency(self):
        governance.mandate(self.c,"X",2,"P","backend,frontend,tester,review","9999-12-31")
        req=self.request("page","service")
        preview=self.plan(req,rev=3)
        self.assertEqual(preview["selected"],"backend")
        self.assertEqual(preview["waiting"],["frontend"])
        self.assertFalse(self.calls)
        result=self.plan(req,preview["approve"],3)
        self.assertEqual(result["queue"][1]["state"],"等待上游签署")
        self.assertEqual(self.plan(req,rev=3)["review"],["backend"])
        self.assertEqual(len(self.calls),4)
        self.assertRaises(ValueError,self.plan,dict(req,payer="项目"),None,3)
        self.assertRaises(ValueError,operations.automate,self.c,"X",3,"frontend",self.args[4],"业务")
        with self.c.db(True) as db:
            self.assertRaises(ValueError,dp.complete,db,"X",3,squads.groups(db,"X",3))
            db.execute("UPDATE squads SET accepted_build='simulated'")
        preview=self.plan(req,rev=3)
        self.assertEqual(preview["selected"],"frontend")
        self.plan(req,preview["approve"],3)
        self.assertEqual(len(self.calls),8)
        self.assertEqual(self.c.status()["tasks"][0]["queue"][0]["state"],"已签署")

    def test_guards(self):
        req=self.request("service")
        key=self.plan(req)["approve"]
        self.assertRaises(ValueError,self.plan,self.request("page"))
        self.assertRaises(ValueError,self.plan,dict(req,goal="变更"),key)
        coordination.switch(self.c,"off")
        self.assertRaises(ValueError,self.plan,req,key)
        coordination.switch(self.c,"on")
        self.assertRaises(ValueError,self.plan,req,key)
        sheet=fishcore.read(self.c)["sheets"]["economy"]
        next(r for r in sheet["rows"] if r["id"]=="coordinator.queue")["enabled"]=False
        self.change(sheet["rows"],sheet)
        self.assertRaisesRegex(ValueError,"停用",self.plan,req)
        self.assertFalse(self.calls)

    def test_budget_only(self):
        from unittest.mock import patch
        with patch.dict(operations.CAPS,业务=1):
            req=self.request("service")
            p=self.plan(req)
            self.assertIn("仅提交",p["next"])
            self.assertRaises(operations.BudgetError,self.plan,req,p["approve"])
        with self.c.db() as db:
            self.assertFalse(db.execute("SELECT 1 FROM dispatch_orders").fetchone())
        self.assertFalse(self.calls)

    def test_custom_and_fixed(self):
        from unittest.mock import patch
        import model_directory as md
        with patch.object(md,"discover",return_value={power.HIGH:["high"]}):
            md.sync(self.c.path.parent)
        sheet=fishcore.read(self.c)["sheets"]["economy"]
        rows=sheet["rows"]
        row=next(r for r in rows if r["id"]=="backend.architecture")
        row["thinking"]="high"
        rows.append(dict(row,id="new-demo",title="不作为指令发送"))
        self.change(rows,sheet)
        a=self.c.ask("X","backend","分析",stage="new-demo")
        self.assertNotIn("不作为指令发送",a["preview"])
        self.assertEqual(a["model"],power.HIGH)
        self.assertEqual(self.c.ask("X","backend","说明",architecture=True)["thinking"],"high")
        self.assertRaises(ValueError,self.c.ask,"X","tester","分析",stage="new-demo")
        self.assertEqual(self.c.ask("X","backend","脚本",stage="script")["model"],power.MODEL)
        self.assertEqual(self.c.ask("X","tester","脚本",stage="script")["model"],power.HIGH)
