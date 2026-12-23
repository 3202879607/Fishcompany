"""Stable duty IDs; titles are editable labels, never executable instructions."""
from economy import ROLES
from dept_rules import resolve

PEOPLE={"planner":"项目鱼",**{key:v[0] for key,v in ROLES.items()}}
REPORT_ROLES=("designer","frontend","backend")
PROS={
    "knowledge":("理解整理目标与资料范围","研读公开来源与引用规则","设计知识结构和检索方案","整理资料、编写索引与引用","验证检索命中与原文定位","复核来源、版本和缺证"),
    "designer":("梳理用户目标和关键操作","调研公开设计案例","设计信息层级与交互路径","制作 HTML 样稿与视觉规范","比较桌面和窄屏方案","检查可读性、状态与操作反馈"),
    "frontend":("核对页面需求和数据来源","调研浏览器兼容性","规划组件、路由与状态","实现页面、表单与接口联调","浏览器联测和布局测量","检查键盘、窄屏、刷新与返回"),
    "backend":("核对数据边界和接口需求","研读公开协议与接口文档","设计接口、存储和迁移方案","实现服务、校验与数据处理","隔离验证、重试与恢复演练","检查权限、并发、幂等和回退"),
}
STEPS=("understand","research","architecture","implement","experiment","selfcheck")
LABELS=("理解","社区研读","架构","实现","实验","自查")
EXTRA={
    "planner":[("intake","确认需求和验收范围","gpt"),("assign","提交需求、委托部门与验收契约","gpt"),
               ("inspect","审查各岗产物与独立反例","gpt"),("merge","制定代码集成方案","gpt"),
               ("integrate","本机合并已审查的代码","none"),("verify","固定版本与隔离验证回执","none"),
               ("submit","汇总证据、风险和交付结果","gpt")],
    "ceo":[("inventory","汇总预算和资源占用数据","none"),("priority","评估优先级与资源取舍","gpt"),
           ("risk","评估跨部门风险与升级建议","gpt")],
    "coordinator":[("queue","按生效档位和依赖排单、派工","none"),("conflict","检测资源冲突","none"),
                   ("routine","常规进度与排队建议","ds"),("max","复杂冲突、学习停滞分析与升级建议","max"),
                   ("watch","检查额度预警阈值","none"),("dedup","合并重复异常提醒","none")],
    "assistant":[("summary","汇报已核实进度","gpt"),("escalate","整理需所有者决定的问题","gpt"),
                 ("notify","发送异常提醒和待决定事项","none"),("inbox","归档本机收件与交付回执","none")],
    "knowledge":[("course","整理课程线索与岗位学习材料","gpt")],
    "tester":[("test","从契约独立设计测试与反例","gpt"),("script","编写自动化测试脚本","gpt"),
              ("regression","执行隔离回归","none"),("reproduce","现场复现与异常分析","gpt"),
              ("acceptance","整体验收与风险判断","gpt")],
    "review":[("version","比对版本与回执指纹","none"),("evidence","复核测试证据与遗漏","gpt"),
              ("review","独立回审与发布风险判断","gpt")],
}

ANALYSIS={"designer":"分析布局测量结果与可读性","frontend":"分析浏览器差异和交互异常",
          "backend":"分析重试、恢复和数据一致性异常","knowledge":"分析检索遗漏和引用偏差"}
SCRIPTS={"designer":"编写样稿布局测量脚本","frontend":"编写浏览器联测脚本",
         "backend":"编写重试与恢复验证脚本","knowledge":"编写检索与引用定位测试脚本"}
OLD_TITLES={
    "planner.merge":"审查产物、合并代码与验证","coordinator.queue":"本机排队、预占与资源冲突检查",
    "coordinator.watch":"额度预警和异常去重","assistant.inbox":"整理本机收件与交付回执",
    "tester.regression":"执行隔离回归与现场复现","tester.acceptance":"项目整体验收与风险说明",
    "review.evidence":"复核版本、测试证据与遗漏",
}
NOTES={"ceo.risk":"普通经营风险按档",
       "tester.test":"独测 · 设计覆盖范围和失败条件",
       "tester.script":"独测 · 与测试设计可在同一次模型调用中完成",
       "tester.regression":"本机运行既有脚本，采集结果和错误日志",
       "tester.reproduce":"按需分析复现条件和日志，实际操作在本机执行",
       "tester.acceptance":"依据实测证据判断覆盖是否充分和剩余风险"}


def defaults(mode,config):
    rows=[]
    def add(role,step,title,model,note):
        key=role+"."+step
        rows.append(dict(id=key,owner=role,title=title,note=NOTES.get(key,note),enabled=True,
                         model="ds" if model=="max" else model,
                         thinking={"max":"max","ds":"normal","none":"off"}.get(model,"default"),
                         line={"max":"official","ds":"official","gpt":"office"}.get(model,"local")))
    for role in PEOPLE:
        if role in PROS:
            for step,title,label in zip(STEPS,PROS[role],LABELS):
                if step=="experiment":
                    add(role,"script",SCRIPTS[role],resolve(config,mode,role,"implement"),"实现阶段 · 验证准备")
                model="none" if step=="experiment" else resolve(config,mode,role,step)
                add(role,step,title,model,label)
                if step=="experiment":
                    add(role,"analysis",ANALYSIS[role],resolve(config,mode,role,"selfcheck"),"自查阶段 · 结果分析")
        if role=="service":
            from core.service_desk import ACTIONS
            for step,(title,model,note) in ACTIONS.items():
                add(role,step,title,model,note)
            continue
        for step,title,model in EXTRA.get(role,[]):
            add(role,step,title,model,"专项" if role in ("knowledge",) else "岗位职责")
        if role in REPORT_ROLES:
            title="其他 · 临时报告" if role=="backend" else "其他 · 临时报告与样稿"
            add(role,"other",title,"max","仅明确指定的临时任务，含实现和自查")
        else:
            add(role,"other","其他 · 临时事项","none","待指定执行方式")
            rows[-1]["enabled"]=False
    return rows
