"""Bind ordinary duty values to groups for one atomic preview/commit."""
import json
from copy import deepcopy
import fishcore
import power
from economy import digest
from resource_links import reconcile
from core.resource_desk import settings,identity,shared


def bind(sheets,groups):
    bound=deepcopy(sheets)
    for sheet in bound.values():
        for base in sheet["base"]:
            key=base["id"]
            if key not in sheet["applied"] and shared(key,base):
                sheet["applied"][key]=fishcore.profile(base)
        for key,row in [(r["id"],r) for r in sheet["rows"]]+list(sheet["applied"].items()):
            for c in row.get("candidates") or [row]:
                if shared(key,c):
                    c["resource"]=groups[identity(c)]
    return bound


def plan(db,home,old,items):
    from model_directory import choices
    options=choices(home)["options"]
    sheets={m:fishcore.sheet(db,m) for m in power.MODES}
    before=bind(sheets,{identity(p):p["id"] for p in old["managed"]})
    updated,changes=reconcile(before,old["managed"],items,options,merge=True)
    merged={}
    existing={p["id"] for p in old["managed"]}
    for p in items:
        key=identity(p)
        if key in merged:
            pair=[merged[key],p]
            if not all(x["enabled"] and x["id"] in existing for x in pair) or not any(x in old["managed"] for x in pair):
                raise fishcore.Conflict("重复配置，请编辑已有组合")
            merged[key]=next(x for x in pair if x in old["managed"])
        else:
            merged[key]=p
    usable={(x["model"],x["line"]) for x in old["catalog"] if x["usable"]}
    for p in items:
        if p not in old["managed"] and identity(p)[:2] not in usable:
            raise fishcore.Conflict("该线路尚未接入或目录同步失败")
    tasks={}
    for mode,keys in changes.items():
        sheet=updated[mode]
        original=sheets[mode]
        for row in [*sheet["rows"],*sheet["applied"].values()]:
            for c in row.get("candidates") or [row]:
                c.pop("resource",None)
        previous={r["id"]:r for r in original["rows"]}
        defaults={r["id"]:fishcore.profile(r) for r in original["base"]}
        fishcore.validate(sheet["rows"],original["base"],options,previous)
        live=[]
        for key,rule in list(sheet["applied"].items()):
            if key not in keys or rule==original["applied"].get(key,defaults.get(key)):
                if key not in original["applied"]:
                    del sheet["applied"][key]
                continue
            row={**previous[key],**rule}
            if not fishcore.runnable(row,options):
                raise fishcore.Conflict("职责不允许改派："+key)
            if "candidates" in rule:
                fishcore.candidates.validate(row,options)
            live.append(key)
        tasks.update(fishcore.impact(db,mode,live))
    return updated,changes,tasks,list(merged.values())


def apply(company,obj):
    if (set(obj)!={"stamp","profiles","limit","token"} or type(obj["token"])!=str
            or obj["limit"] is not None and (type(obj["limit"])!=int or not 4096<=obj["limit"]<=393216)):
        raise ValueError("配置参数无效")
    home=company.path.parent
    with company.db(True) as db:
        old=settings(db,home,full=True)
        if old["stamp"]!=obj["stamp"]:
            raise fishcore.Conflict("目录或岗位已变，请重载比对")
        items=obj["profiles"]
        updated,changes,tasks,final=plan(db,home,old,items)
        token=digest(json.dumps([obj["stamp"],items,obj["limit"],changes,tasks],sort_keys=True))
        if not obj["token"]:
            return dict(token=token,changes=changes,tasks=tasks,merged=len(items)-len(final))
        if obj["token"]!=token or db.execute("SELECT 1 FROM runs WHERE state IN ('已派发','待核对')").fetchone():
            raise fishcore.Conflict("影响已变或有未结调用，请重新预览")
        for mode in changes:
            sheet=updated[mode]
            fishcore.write_history(db,mode,sheet["rows"],sheet["applied"])
        for task,rev in tasks.items():
            db.execute("UPDATE tasks SET revision=revision+1 WHERE id=?",(task,))
            company.record(db,task,f"共享模型 v{old['version']+1}",f"重新确认事项 v{rev+1}")
        from core.resource_desk import write
        write(db,old["version"],final,obj["limit"])
        return settings(db,home,full=True)
