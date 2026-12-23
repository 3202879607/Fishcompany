"""Company inventory. Separate read model, versioned imports and reversible publication."""
from contextlib import closing
from datetime import datetime
from pathlib import Path
import json
import sqlite3

from asset_gate import blockers
from economy import digest

SCHEMA="""
CREATE TABLE IF NOT EXISTS generations(id INTEGER PRIMARY KEY,sha TEXT UNIQUE NOT NULL,observed TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS publications(id INTEGER PRIMARY KEY,generation INTEGER NOT NULL REFERENCES generations,action TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS assets(g INTEGER REFERENCES generations,id TEXT,kind TEXT,name TEXT,status TEXT,detail TEXT,
 PRIMARY KEY(g,id));
CREATE TABLE IF NOT EXISTS abilities(g INTEGER REFERENCES generations,id TEXT,name TEXT,source INTEGER,
 PRIMARY KEY(g,id));
CREATE TABLE IF NOT EXISTS databases(g INTEGER REFERENCES generations,id TEXT,name TEXT,engine TEXT,
 storage TEXT,state TEXT,copy TEXT,bytes INTEGER,PRIMARY KEY(g,id), FOREIGN KEY(g,storage) REFERENCES assets(g,id));
CREATE TABLE IF NOT EXISTS relations(g INTEGER,db TEXT,ability TEXT,PRIMARY KEY(g,db,ability),
 FOREIGN KEY(g,db) REFERENCES databases(g,id));
CREATE TABLE IF NOT EXISTS objects(g INTEGER,db TEXT,name TEXT,PRIMARY KEY(g,db,name),
 FOREIGN KEY(g,db) REFERENCES databases(g,id));
CREATE TABLE IF NOT EXISTS jobs(g INTEGER REFERENCES generations,label TEXT,ready INTEGER,PRIMARY KEY(g,label));
"""


def connect(home,write=False):
    path=home/"estate.sqlite"
    db=sqlite3.connect(path.as_uri()+("?mode=rwc" if write else "?mode=ro"),uri=True)
    db.row_factory=sqlite3.Row
    db.execute("PRAGMA foreign_keys=ON")
    if write:
        db.executescript(SCHEMA)
        db.execute("BEGIN IMMEDIATE")
    return db


def current(db):
    row=db.execute("SELECT generation FROM publications ORDER BY id DESC LIMIT 1").fetchone()
    return row[0] if row else None


def publish(home,data,*,expected_generation=None):
    if not all(data.get(k) for k in ("assets","abilities","databases")):
        raise ValueError("空清单")
    sha=digest(json.dumps(data,sort_keys=True,ensure_ascii=False))
    with closing(connect(home,True)) as db,db:
        old=current(db)
        if expected_generation is not None and old!=expected_generation:
            raise ValueError("登记批次已变，重新采集")
        prior=db.execute("SELECT id FROM generations WHERE sha=?",(sha,)).fetchone()
        if prior:
            if old!=prior[0]:
                raise ValueError("旧清单不能自动重放")
            return old
        g=db.execute("INSERT INTO generations(sha,observed) VALUES(?,?)",
            (sha,datetime.now().astimezone().isoformat(timespec="seconds"))).lastrowid
        for name in ("assets","abilities","jobs"):
            for row in data[name]:
                db.execute(f"INSERT INTO {name} VALUES(?"+",?"*len(row)+")",(g,*row))
        for item in data["databases"]:
            key=item["id"]
            db.execute("INSERT INTO databases VALUES(?,?,?,?,?,?,?,?)",
                       (g,key,item["name"],item["engine"],item["storage"],item["state"],item["copy"],item["bytes"]))
            for table,column in (("relations","projects"),("objects","tables")):
                db.executemany(f"INSERT INTO {table} VALUES(?,?,?)",((g,key,x) for x in item[column]))
        for table in ("assets","abilities","databases"):
            if db.execute(f"SELECT id FROM {table} WHERE g=? EXCEPT SELECT id FROM {table} WHERE g=?",(old,g)).fetchone():
                raise ValueError("缺少原登记："+table)
        db.execute("INSERT INTO publications(generation,action) VALUES(?,'publish')",(g,))
        return g


def rollback(home,expected):
    with closing(connect(home,True)) as db,db:
        row=db.execute("SELECT generation FROM publications WHERE action='publish' AND generation<? ORDER BY id DESC LIMIT 1",(expected,)).fetchone()
        if expected!=current(db) or not row:
            raise ValueError("不可回退")
        db.execute("INSERT INTO publications(generation,action) VALUES(?,'restore')",(row[0],))


def read(home):
    if not (home/"estate.sqlite").is_file():
        return dict(generation=None,assets=[],databases=[],abilities=[],jobs=[])
    with closing(connect(home)) as db:
        db.execute("BEGIN")
        g=current(db)
        def rows(table):
            return [dict(r) for r in db.execute(f"SELECT * FROM {table} WHERE g=? ORDER BY rowid",(g,))]
        if not g:
            raise ValueError("缺少已发布批次")
        result={k:rows(k) for k in ("assets","databases","abilities","jobs")}
        result.update(generation=g,observed=db.execute("SELECT observed FROM generations WHERE id=?",(g,)).fetchone()[0])
        dbs={r["id"]:r for r in result["databases"]}
        for r in dbs.values():
            r.update(tables=[],projects=[])
        for table,key,col in (("objects","tables","name"),("relations","projects","ability")):
            for r in rows(table):
                dbs[r["db"]][key].append(r[col])
        for a in result["abilities"]:
            affected=[d for d in dbs.values() if a["id"] in d["projects"]]
            a["dbs"]=[d["id"] for d in affected]
            # A verified rehearsal copy does not establish production parity or writer ownership.
            proof={"source":bool(a["source"])}
            a["pending"]=blockers([a["id"]],{a["id"]:proof})[0].split(":",1)[1].split(",")
        return result
