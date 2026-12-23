"""Single-use F59 operation leases and fenced publication for independent backups."""
from contextlib import contextmanager
from contextvars import ContextVar
import os
import re
import stat
from tempfile import TemporaryDirectory

from core import resources as r

_active=ContextVar("backup_job",default=None)
SCHEMA="""
CREATE TABLE IF NOT EXISTS backup_runs(
 ticket INTEGER PRIMARY KEY REFERENCES resource_requests, scope TEXT NOT NULL,
 action TEXT NOT NULL, state TEXT NOT NULL, started INTEGER NOT NULL, batch TEXT);
CREATE TABLE IF NOT EXISTS backup_segments(
 batch TEXT PRIMARY KEY, ticket INTEGER NOT NULL REFERENCES backup_runs,
 position INTEGER NOT NULL, proof BLOB NOT NULL);
CREATE TABLE IF NOT EXISTS restore_extents(
 ticket INTEGER PRIMARY KEY REFERENCES backup_runs, recovery INTEGER NOT NULL,
 position INTEGER NOT NULL, proof BLOB NOT NULL, UNIQUE(recovery,position));
CREATE INDEX IF NOT EXISTS restore_latest ON restore_extents(recovery,ticket);
"""


def checkpoint():
    job=_active.get()
    if job is not None:
        with job.company.db(True) as db:
            job.guard(db)


def _quarantine(home):
    root=home/".backup-quarantine"
    root.mkdir(mode=0o700,exist_ok=True)
    info=root.lstat()
    if (root.resolve(strict=True)!=root or not root.is_dir() or info.st_uid!=os.getuid()
            or info.st_mode&0o077 or info.st_dev!=home.stat().st_dev):
        raise ValueError("明文隔离区不可信")
    return root


def scratch(home):
    job=_active.get()
    if job is None:
        raise ValueError("缺少备份操作租约")
    checkpoint()
    return TemporaryDirectory(dir=_quarantine(home),prefix=f".private-{job.ticket}-")


def _seal(home,ticket):
    """Seal interrupted plaintext in place. Never follow links or delete a residue."""
    root=_quarantine(home)
    count=0
    for path in root.glob(f".private-{ticket}-*"):
        info=path.lstat()
        if (not stat.S_ISDIR(info.st_mode) or info.st_uid!=os.getuid()
                or info.st_dev!=root.stat().st_dev or info.st_mode&0o077):
            raise ValueError("异常残件，保持中断状态")
        if info.st_mode&0o700:
            fd=os.open(path,os.O_DIRECTORY|os.O_NOFOLLOW|os.O_RDONLY)
            try:
                if not os.path.samestat(info,os.fstat(fd)):
                    raise ValueError("残件身份变化")
                os.fchmod(fd,0)
            finally:
                os.close(fd)
        if path.lstat().st_mode&0o777:
            raise ValueError("残件未能封闭")
        count+=1
    return count


def operation_ticket():
    token=os.environ.get("FISH_BACKUP_LEASE","")
    if not re.fullmatch("[1-9][0-9]{0,18}:[1-9][0-9]{0,18}",token):
        raise ValueError("需要 FISH_BACKUP_LEASE=操作票号:代次")
    return tuple(map(int,token.split(":")))


class Job:
    def __init__(self,home,scope,action,sources,*,rehearsal=False):
        from company import Company
        from backup_policy import required
        self.ticket,self.fence=operation_ticket()
        self.scope,self.action=scope,action
        self.names=required(scope,action,sources)
        if rehearsal:
            if (scope,action)!=("full","check"):
                raise ValueError("演练权限不符")
            self.names+=("managed.tool.manual.inventory-rehearse","managed.disk.work")
        self.operation=f"managed.tool.manual.{scope}-{action}"
        ledger=home/"company.sqlite"
        if not ledger.is_file() or ledger.resolve(strict=True)!=ledger:
            raise ValueError("缺少公司账本")
        self.company=Company(home)
        self.token=None
        self.publication=False
        self.publishing=False

    def guard(self,db):
        who=r.identity(db)
        project,epoch=db.execute("SELECT project,epoch FROM mandates WHERE task=?",(who[1],)).fetchone()
        if self.scope=="full" and project!="COMPANY":
            raise ValueError("全库备份与恢复仅限核心组")
        now=int(r.time())
        stamps=[]
        for name in self.names:
            asset=db.execute("""SELECT version FROM asset_registry WHERE name=?
                AND project='COMPANY' AND state='active'""",(name,)).fetchone()
            held=r.advance(db,name,now) if asset else None
            if not held or tuple(held[k] for k in ("principal","task","revision"))!=who:
                raise ValueError("缺少有效的备份依赖租约")
            pair=held["ticket"],held["fence"]
            if name==self.operation and pair!=(self.ticket,self.fence):
                raise ValueError("操作票或代次不符")
            stamps.append((name,asset[0],pair,held["deadline"]))
        current=who,epoch,stamps
        if self.token is not None and self.token!=current:
            raise ValueError("租约或授权版本已变化")
        if min(x[-1] for x in stamps)<=int(r.time()):
            raise ValueError("备份租约到期")
        self.token=current
        return now

    def batch(self,value):
        if not re.fullmatch(r"[0-9]{8}T[0-9]{6}Z-[a-f0-9]{12}",value):
            raise ValueError("批次无效")
        with self.company.db(True) as db:
            self.guard(db)
            db.execute("UPDATE backup_runs SET batch=? WHERE ticket=?",(value,self.ticket))

    def finish(self,source=None,target=None,*,commit=None):
        with self.company.db(True) as db:
            now=self.guard(db)
            if db.execute("""UPDATE backup_runs SET state='complete'
                    WHERE ticket=? AND state='pending'""",(self.ticket,)).rowcount!=1:
                raise ValueError("重复提交")
            r.event(db,self.ticket,now,"backup-complete")
            if commit is not None:
                commit(db)
                self.guard(db)
            if source is not None:
                if os.path.lexists(target) or source.is_symlink():
                    raise ValueError("目标已存在或链接异常")
                # macOS RENAME_EXCL refuses existing files and empty directories.
                import ctypes
                rename=ctypes.CDLL(None,use_errno=True).renamex_np
                self.publishing=True
                if rename(os.fsencode(source),os.fsencode(target),4):
                    self.publishing=False
                    raise OSError(ctypes.get_errno(),"隔离发布失败")
        self.publication=True


@contextmanager
def operation(home,scope,action,sources=(),*,rehearsal=False):
    if _active.get() is not None:
        raise ValueError("禁止嵌套备份")
    job=Job(home,scope,action,sources,rehearsal=rehearsal)
    with job.company.db(True) as db:
        now=job.guard(db)
        if db.execute("SELECT 1 FROM backup_runs WHERE ticket=?",(job.ticket,)).fetchone():
            raise ValueError("操作票已使用，须核对后重新申请")
        if db.execute("SELECT 1 FROM backup_runs WHERE scope=? AND state='pending'",(scope,)).fetchone():
            raise ValueError("存在中断操作，须先隔离残件并核对")
        db.execute("INSERT INTO backup_runs VALUES(?,?,?,'pending',?,NULL)",
                   (job.ticket,scope,action,now))
        r.event(db,job.ticket,now,"backup-start")
    token=_active.set(job)
    try:
        yield job
        if not job.publication:
            raise ValueError("操作未完成")
    except BaseException:
        if job.publishing:
            # Filesystem and SQLite do not share a commit. Require reconciliation.
            raise
        with job.company.db(True) as db:
            if db.execute("""UPDATE backup_runs SET state='failed'
                    WHERE ticket=? AND state='pending'""",(job.ticket,)).rowcount:
                r.event(db,job.ticket,int(r.time()),"backup-failed")
        raise
    finally:
        _active.reset(token)


def close_interrupted(company,ticket):
    """Only the original manager can acknowledge an inspected, expired run."""
    from core.assets import allowed
    if type(ticket)!=int or not 0<ticket<2**63:
        raise ValueError("无效票号")
    with company.db(True) as db:
        session,task,_=r.identity(db)
        row=db.execute("""SELECT q.name,q.state FROM backup_runs b JOIN resource_requests q USING(ticket)
            WHERE b.ticket=? AND b.state='pending'""",(ticket,)).fetchone()
        if not row or not allowed(db,row["name"],session,task,"manage"):
            raise ValueError("无权关闭或操作未中断")
        now=int(r.time())
        held=r.advance(db,row["name"],now)
        if (not held or held["ticket"]==ticket or held["principal"]!=session
                or held["task"]!=task):
            raise ValueError("先核对原进程并取得新操作票")
        sealed=_seal(company.path.parent,ticket)
        if sealed:
            r.event(db,ticket,now,"backup-sealed",str(sealed))
        db.execute("UPDATE backup_runs SET state='unknown' WHERE ticket=?",(ticket,))
        r.event(db,ticket,now,"backup-unknown")
