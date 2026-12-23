"""Bind each run to its quota windows in the dispatch transaction.

The run receipt is the sole settlement record. Rereading it cannot charge twice.
"""
from decimal import ROUND_CEILING
import time

from flash_cost import estimate


def installed(db):
    return db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='quota_windows'").fetchone()


def register(db, key, observed, source, enforce):
    db.execute("""CREATE TABLE IF NOT EXISTS quota_windows(
        alias TEXT,period TEXT,unit TEXT,observed INTEGER,source TEXT,enforce INTEGER,
        PRIMARY KEY(alias,period,unit,observed))""")
    db.execute("""CREATE TABLE IF NOT EXISTS quota_holds(
        alias TEXT,period TEXT,unit TEXT,observed INTEGER,run INTEGER REFERENCES runs,
        amount INTEGER, PRIMARY KEY(alias,period,unit,observed,run))""")
    prior=db.execute("""SELECT enforce FROM quota_windows WHERE alias=? AND period=? AND unit=?
                        ORDER BY observed DESC LIMIT 1""",key).fetchone()
    if source=="官方查询" and prior and prior[0] and not enforce:
        raise ValueError("刷新不能撤销强制检查，请保留 --enforce")
    db.execute("INSERT INTO quota_windows VALUES(?,?,?,?,?,?)",(*key,observed,source,enforce))
    # Provider balance has no transaction watermark. Only a reconciled owner
    # observation can retire earlier charges. Never retire in-flight calls.
    db.execute("""INSERT INTO quota_holds
        SELECT alias,period,unit,?,run,amount FROM quota_holds JOIN runs ON runs.id=run
        WHERE alias=? AND period=? AND unit=? AND observed=(
          SELECT max(observed) FROM quota_windows WHERE alias=? AND period=? AND unit=? AND observed<?)
        AND (state IN ('已派发','待核对') OR ?='官方查询') AND state!='未发出'""",
        (observed,*key,*key,observed,source))


def charge(unit,alias,miss,hit,written,output):
    if unit=="calls":
        return 1
    if unit=="tokens":
        return miss+hit+written+output
    if unit=="fen" and alias=="official":
        # Round up per receipt, not a statement of supplier billing.
        return int((estimate(miss+written,hit,output,peak=True)*100).to_integral_value(rounding=ROUND_CEILING))
    return None


def totals(db,row):
    key=tuple(row[k] for k in ("alias","period","unit","observed"))
    info=dict(source="人工核对",enforced=False,pending=0,settled=0,warning="")
    if not installed(db):
        return info
    meta=db.execute("""SELECT source,enforce FROM quota_windows
        WHERE alias=? AND period=? AND unit=? AND observed=?""",key).fetchone()
    if meta:
        info.update(source=meta[0],enforced=bool(meta[1]))
    for amount,state,miss,hit,written,output,run,task in db.execute("""SELECT amount,state,input,cached,written,output,run,task
            FROM quota_holds JOIN runs ON runs.id=run
            WHERE alias=? AND period=? AND unit=? AND observed=?""",key):
        if state=="未发出":
            continue
        if state in ("已答复","已过期") and None not in (miss,hit,written,output):
            actual=charge(row["unit"],row["alias"],miss,hit,written,output)
            if actual is None:
                info.update(settled=None,warning="无法换算，请核对快照")
            else:
                info["settled"]+=actual
                if amount is not None and actual>amount:
                    info["warning"]="超出预占，请对账"
        else:
            if amount is None:
                info.update(pending=None,warning="预占量未知")
            elif info["pending"] is not None:
                info["pending"]+=amount
            # Only a later official balance can bound a closed request. Keep its
            # full hold; an unresolved send or unknown hold still blocks.
            if (state=="已停办·用量未知" and key[:3]==("official","balance","fen")
                    and info["source"]=="官方查询" and amount and amount>0
                    and db.execute("""SELECT 1 FROM events WHERE task=? AND source=?
                        AND CAST(strftime('%s',created,'utc') AS INTEGER)<?""",
                        (task,f"停办 #{run}",key[3])).fetchone()):
                continue
            if state!="已派发":
                info["warning"]="用量待核，保留预占"
    return info


def net(row,info,now):
    if info["warning"] or not row["observed"]<=now<row["expires"]:
        return None
    return max(0,row["remaining"]-row["reserve"]-row["held"]-info["pending"]-info["settled"])


def reserve(db,run,alias,size,maximum=False,limit=4096):
    from core.steward import samples
    for row in samples(db):
        if row["alias"]!=alias:
            continue
        key=tuple(row[k] for k in ("alias","period","unit","observed"))
        info=totals(db,row)
        if not installed(db) or not db.execute("""SELECT 1 FROM quota_windows WHERE
                alias=? AND period=? AND unit=? AND observed=?""",key).fetchone():
            register(db,key[:3],key[3],"人工核对",False)
        amount=1 if row["unit"]=="calls" else None
        if alias=="official":
            amount=charge(row["unit"],alias,size+512,0,0,limit)
        if maximum or info["enforced"]:
            left=net(row,info,int(time.time()))
            if amount is None or left is None or left<amount:
                raise ValueError("额度不足、已过期或无法估算，未派发")
        db.execute("INSERT INTO quota_holds VALUES(?,?,?,?,?,?)",(*key,run,amount))


def recheck(db,run):
    """Before each seat, a newly active limit must also cover this reservation."""
    from core.steward import samples
    if not installed(db):
        return
    alias=db.execute("SELECT alias FROM model_routes WHERE run=?",(run,)).fetchone()[0]
    for row in samples(db):
        if row["alias"]!=alias:
            continue
        info=totals(db,row)
        if not info["enforced"]:
            continue
        key=tuple(row[k] for k in ("alias","period","unit","observed"))
        held=db.execute("""SELECT amount FROM quota_holds WHERE alias=? AND period=? AND unit=?
                           AND observed=? AND run=?""",(*key,run)).fetchone()
        if (not held or held[0] is None or net(row,info,int(time.time())) is None
                or row["remaining"]<row["reserve"]+row["held"]+info["pending"]+info["settled"]):
            raise ValueError("窗口变化或超出预占，停止派发")
