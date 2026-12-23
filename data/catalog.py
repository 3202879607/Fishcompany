"""Read only registered metadata. File locations and connection details stay local."""
from contextlib import closing
from hashlib import sha256
import json
from pathlib import Path
import sqlite3

import estate

ROOTS={"mac":Path.home()}
PG="knowledge.postgres"


def locations(home, records):
    if records:raise ValueError("未登记外部来源")
    return {}


def checked(volume,name):
    root=ROOTS[volume]
    if volume!="mac" and not root.is_mount():
        raise OSError("offline")
    p=root/name
    if Path(name).is_absolute() or ".." in Path(name).parts or p.resolve(strict=True)!=p:
        raise OSError("invalid path")
    if not p.is_file() or not p.stat().st_size or p.stat().st_dev!=root.stat().st_dev:
        raise OSError("invalid source")
    return p


def sqlite_tables(p,*,offline=False):
    wal,shm,journal=[Path(str(p)+suffix) for suffix in ("-wal","-shm","-journal")]
    def evidence():
        if any(q.is_symlink() or (q.exists() and not q.is_file()) for q in (p,wal,shm,journal)):
            raise OSError("unsafe journal")
        if journal.exists() or wal.exists()!=shm.exists() or (offline and wal.exists()):
            raise OSError("journal pending")
        stat=p.stat()
        return stat.st_ino,stat.st_size,stat.st_mtime_ns,wal.exists()
    before=evidence()
    uri=p.as_uri()+("?mode=ro" if before[-1] else "?mode=ro&immutable=1")
    with closing(sqlite3.connect(uri,uri=True,timeout=1)) as db:
        db.execute("PRAGMA trusted_schema=OFF")
        db.execute("PRAGMA query_only=ON")
        tables=[("main",name) for name, in db.execute(
            "SELECT name FROM sqlite_schema WHERE type='table' AND name NOT GLOB 'sqlite_*'")]
    if before!=evidence():
        raise OSError("changed during scan")
    return tables


def duck_tables(p):
    import duckdb
    wal=Path(str(p)+".wal")
    if wal.is_symlink() or wal.exists():
        raise OSError("pending WAL")
    try:
        with duckdb.connect(str(p),read_only=True,config={
                "threads":1,"enable_external_access":False}) as db:
            return db.execute("""SELECT schema_name,table_name FROM duckdb_tables()
                WHERE NOT internal AND NOT temporary""").fetchall()
    except duckdb.Error:
        raise OSError("metadata unavailable") from None


def postgres():
    raise ValueError("未登记外部数据库")

def inspect(record, paths):
    key=record["id"]
    if key=="hermes.dialogue" or record["state"]=="restricted":
        return [],"restricted"
    try:
        if key==PG:
            rows,state=postgres()
        else:
            p=checked(*paths[key])
            rows=(duck_tables if record["engine"]=="DuckDB" else sqlite_tables)(p)
            state="ready"
    except PermissionError:
        return [],"restricted"
    except (OSError,sqlite3.Error,RuntimeError):
        return [],"unavailable"
    if any(not name or "." in name for pair in rows for name in pair):
        return [],"partial"
    return [f"{s}.{t}" for s,t in rows],state


def _source(home,meta):
    inventory=estate.read(home)
    records={r["id"]:r for r in inventory["databases"]}
    paths=locations(home,records)
    key=meta["source_id"]
    record=records.get(key)
    if (not record or key not in paths or key=="hermes.dialogue" or record["state"]!="ready"
            or inventory["generation"]!=meta["generation"] or record["engine"]!=meta["engine"]
            or record["storage"]!=meta["storage"] or record["copy"]!="verified"):
        raise ValueError("登记不匹配")
    path=checked(*paths[key])
    before=path.stat()
    if before.st_nlink!=1:
        raise ValueError("多重链接")
    return record,path,before


def static_stamp(home,meta):
    record,path,s=_source(home,meta)
    suffixes=("-wal","-shm","-journal") if record["engine"]=="SQLite" else (".wal",)
    for suffix in suffixes:
        try:
            Path(str(path)+suffix).lstat()
        except FileNotFoundError:
            continue
        raise ValueError("非静态库")
    return s.st_dev,s.st_ino,s.st_size,s.st_ctime_ns,s.st_mtime_ns


def _schema(home,meta):
    from catalog_delta import compare
    record,path,before=_source(home,meta)
    if record["engine"]=="SQLite":
        rows=sqlite_tables(path,offline=True)
    elif record["engine"]=="DuckDB":
        rows=duck_tables(path)
    else:
        raise ValueError("引擎不支持")
    after=_source(home,meta)[2]
    if (not before.st_ino or not before.st_dev or not before.st_size
            or any(getattr(before,k)!=getattr(after,k) for k in
                   ("st_dev","st_ino","st_size","st_mtime_ns","st_ctime_ns","st_nlink"))):
        raise ValueError("文件变化")
    verdict=compare(record["tables"],[f"{s}.{t}" for s,t in rows],"ready")
    return dict(tables=len(rows),status=verdict["status"],generation=meta["generation"])


def audit(company,name,leases):
    """The CLI and public catalog API require both database and storage leases."""
    from core.access import read
    return read(company,name,leases,database_only=True)
