"""F59: project the published catalog into non-secret lease identifiers."""
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path
import re

import business
import estate
from data import catalog


TYPES={"计算设备":"device","外接硬盘":"disk","云服务器":"server",
       "模型账号":"model","模型服务":"model","本地模型":"model"}


def entries(company):
    home=company.path.parent
    published=estate.read(home)
    dbs={d["id"]:d for d in published["databases"]}
    if dbs:raise ValueError("未登记外部来源")
    source=business.library(company)
    batch=source["active"]
    extra={t["id"]:[t["owner"]] for t in source["tools"]}
    result={}
    def add(kind,key,**meta):
        slug=re.sub("[^a-z0-9_.-]","-",key.lower())
        name=f"managed.{kind}.{slug}"
        if name in result or len(name)>80:
            raise ValueError("资源编号冲突或过长")
        result[name]=dict(kind=kind,source_id=key,**meta)

    for item in published["assets"]:
        add(TYPES[item["kind"]],item["id"],catalog_state=item["status"],generation=published["generation"])
    for item in dbs.values():
        add("database",item["id"],storage=item["storage"],engine=item["engine"],
            groups=sorted(item["projects"]),catalog_state=item["state"],copy=item["copy"],
            generation=published["generation"])
    for tool in source["tools"]:
        key=tool["id"]
        group=tool["project_id"] or extra[key][0]
        add("tool",key,groups=[group],tool_kind=tool["kind"],batch=batch,catalog_state=tool["status"])
    # Adapter declarations only: neither endpoint configuration nor account access.
    return result


def digest(items):
    return sha256(json.dumps(items,sort_keys=True,separators=(",",":")).encode()).hexdigest()


def summary(items):
    return dict(sha=digest(items),total=len(items),counts=dict(Counter(i["kind"] for i in items.values())))
