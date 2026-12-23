"""Read-only, revision-scoped accounting. No prompts or responses in reports."""
from collections import Counter, defaultdict
from contextlib import closing
import sqlite3

from core import coordination
from flash_cost import estimate
from usage_rollup import aggregate


def usage(rows):
    result=aggregate([(r["id"],r["model"],tuple(r[k] for k in ("input","cached","written","output")))
                      for r in rows])
    flash=result.get("deepseek-flash")
    if flash and flash["tokens"] is not None:
        miss,hit,_,out=flash["tokens"]
        flash["known_estimate_cny"]=[str(estimate(miss,hit,out,peak=p)) for p in (False,True)]
    return result


def report(path):
    with closing(sqlite3.connect(path.as_uri()+"?mode=ro",uri=True)) as db:
        db.row_factory=sqlite3.Row
        db.execute("PRAGMA trusted_schema=OFF")
        db.execute("BEGIN")
        return summarize(db)


def summarize(db):
    runs=list(db.execute("""SELECT r.id,task,revision,role,model,state,input,cached,written,output,
        c.epoch,c.enabled,c.duration_ns,s.run AS sample FROM runs r
        LEFT JOIN run_context c ON c.run=r.id LEFT JOIN coordination_samples s ON s.run=r.id
        ORDER BY r.id"""))
    sent=[r for r in runs if r["state"]!="未发出"]
    groups=defaultdict(list)
    for r in sent:
        groups[r["task"],r["revision"]].append(r)
    rounds=defaultdict(Counter)
    for task,rev,field,n in db.execute("SELECT task,revision,field,round FROM squads ORDER BY round"):
        if n!=rounds[task,rev][field]+1:
            raise ValueError("专业流程轮次缺失")
        rounds[task,rev][field]+=1
    fields=defaultdict(Counter)
    for counts in rounds.values():
        for field,n in counts.items():
            fields[field].update(versions=1,repeated=int(n>1),extra_rounds=n-1)
    submitted=set(map(tuple,db.execute("SELECT task,revision FROM evidence")))
    versions=[]
    for key in sorted(groups.keys()|rounds.keys()|submitted):
        rows=groups[key]
        contexts={r["enabled"] for r in rows}
        switch=("未知" if not contexts or None in contexts else "混合" if len(contexts)>1
                else "开" if 1 in contexts else "关")
        durations=[r["duration_ns"] for r in rows if r["duration_ns"] is not None]
        versions.append(dict(task=key[0],revision=key[1],submitted=key in submitted,
            rounds=dict(rounds[key]),switch=switch,models=usage(rows),
            timed=len(durations),known_duration_ns=sum(durations) if durations else None,
            advice=sum(r["sample"] is not None and r["state"]=="已答复" for r in rows)))
    cohorts=defaultdict(Counter)
    for v in versions:
        if v["submitted"] and v["rounds"]:
            cohort=cohorts[",".join(sorted(v["rounds"]))]
            cohort.update(submitted=1,with_advice=int(v["advice"]>0),
                          extra_rounds=sum(n-1 for n in v["rounds"].values()))
            cohort[v["switch"]]+=1
    return dict(through=runs[-1]["id"] if runs else None,policy=coordination.policy(db),
                states=Counter(r["state"] for r in runs),models=usage(sent),fields=fields,
                submitted_by_fields=cohorts,versions=versions,
                limits="未发出剔除；其余按派发记录计，含待核对。Token依次为输入、缓存读、缓存写、输出。"
                       "同岗组合未控制难度；追加轮次不等于个人失误。无配对实验，节约与成长未证实。")
