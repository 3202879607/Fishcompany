"""Read-only provider observations, separate from spend reservations and limits."""
import sqlite3
import threading
import time
from http.client import HTTPException
from economy import digest

SCHEMA="""
CREATE TABLE IF NOT EXISTS account_warning(
 id INTEGER PRIMARY KEY CHECK(id=1),version INTEGER NOT NULL,fen INTEGER NOT NULL,gpt INTEGER NOT NULL,
 observed INTEGER, balance INTEGER,low INTEGER NOT NULL,episode INTEGER NOT NULL,failed INTEGER NOT NULL);
INSERT OR IGNORE INTO account_warning VALUES(1,0,1000,5,NULL,NULL,0,0,0);
CREATE TABLE IF NOT EXISTS warning_history(episode INTEGER PRIMARY KEY,fen INTEGER,balance INTEGER);
"""


def low_balance(fen, limit, previous):
    if type(limit) is not int or limit <= 0 or type(previous) is not bool:
        raise ValueError("无效预警参数")
    if fen is None:
        return previous, False
    if type(fen) is not int or fen < 0:
        raise ValueError("无效余额")
    low = fen < limit
    return low, low and not previous


def read(db):
    row=db.execute("SELECT * FROM account_warning WHERE id=1").fetchone()
    result=dict(row)
    result["fresh"]=bool(row["observed"] and not row["failed"] and 0<=time.time()-row["observed"]<1800)
    return result


def sample(db,fen,at):
    old=read(db)
    if old["observed"] and at<=old["observed"]:
        return
    low,new=low_balance(fen,old["fen"],bool(old["low"]))
    if new:
        db.execute("INSERT INTO warning_history VALUES(?,?,?)",(old["episode"]+1,old["fen"],fen))
    db.execute("""UPDATE account_warning SET observed=?,balance=?,low=?,episode=episode+?,failed=0
                  WHERE id=1""",(at,fen,low,new))


def configure(company,version,fen,gpt):
    if (any(type(n)!=int for n in (version,fen,gpt)) or not 1<=fen<=99999900 or not 1<=gpt<=99):
        raise ValueError("预警范围有误")
    with company.db(True) as db:
        old=read(db)
        if old["version"]!=version:
            raise ValueError("预警设置已变")
        low,new=low_balance(old["balance"] if old["fresh"] else None,fen,bool(old["low"]))
        if new:
            db.execute("INSERT INTO warning_history VALUES(?,?,?)",(old["episode"]+1,fen,old["balance"]))
        db.execute("""UPDATE account_warning SET version=version+1,fen=?,gpt=?,low=?,episode=episode+?
                      WHERE id=1""",(fen,gpt,low,new))
        return read(db)


def current(db):
    if not db.execute("SELECT 1 FROM sqlite_master WHERE name='account_warning'").fetchone():
        return []
    r=read(db)
    if not r["fresh"] or not r["low"]:
        return []
    limit,balance=db.execute("SELECT fen,balance FROM warning_history WHERE episode=?",(r["episode"],)).fetchone()
    return [dict(id=digest(f"official-low:{r['episode']}"),task=None,revision=None,
                 reason=f"DeepSeek 预警触发时余额 {balance/100:.2f} 元，低于 {limit/100:.2f} 元，请打开 FishCore 核对。")]


def check(company):
    from balance_read import query_fen
    at=int(time.time())
    try:
        fen=query_fen(company)
    except (OSError,ValueError,HTTPException,TimeoutError):
        with company.db(True) as db:
            db.execute("UPDATE account_warning SET failed=1 WHERE observed IS NULL OR observed<=?",(at,))
        return
    with company.db(True) as db:
        sample(db,fen,at)


