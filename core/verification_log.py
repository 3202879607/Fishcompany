"""Keep test diagnostics local. Only an explicit lookup returns log text."""
import hashlib
import json
import zlib

def fold(raw):
    import re
    pat = re.compile(rb'test_\w+ \([\w.]+\) \.\.\. ok\n')
    out = bytearray()
    folded = 0
    pos = 0
    n = len(raw)
    while pos < n:
        nl = raw.find(b'\n', pos)
        end = n if nl < 0 else nl + 1
        line = raw[pos:end]
        if pat.fullmatch(line):
            folded += 1
        else:
            out += line
        pos = end
    return bytes(out), folded



def summarize(raw):
    brief, count = fold(raw)
    if not count:
        return raw, 0
    candidate = f"已折叠 {count} 条通过记录\n".encode() + brief
    return (candidate, count) if len(candidate) < len(raw) else (raw, 0)


def fingerprint(task, revision, build, code, streams):
    header = [task, revision, build, code, *[hashlib.sha256(s).hexdigest() for s in streams]]
    return hashlib.sha256(json.dumps(header).encode()).hexdigest()


def save(company, task, revision, build, result):
    streams = [s.encode() for s in (result.stdout, result.stderr)]
    key = fingerprint(task, revision, build, result.returncode, streams)
    brief, count = summarize(streams[1])
    with company.db(True) as db:
        db.execute("""CREATE TABLE IF NOT EXISTS verification_logs(
            id TEXT PRIMARY KEY, task TEXT, revision INTEGER, build TEXT,
            code INTEGER, stdout BLOB, stderr BLOB)""")
        db.execute("INSERT OR IGNORE INTO verification_logs VALUES(?,?,?,?,?,?,?)",
                   (key, task, revision, build, result.returncode, *map(zlib.compress, streams)))
    return dict(id=key, exit_code=result.returncode, folded=count,
                stderr_bytes=len(streams[1]), summary_bytes=len(brief))


def read(company, task, revision, log_id, channel, first, last):
    from core.resources import identity
    with company.db() as db:
        if identity(db)[1:] != (task, revision):
            raise ValueError("只可读取当前绑定事项及版本")
        if not db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='verification_logs'").fetchone():
            raise ValueError("未找到本版原件")
        row = db.execute("""SELECT build,code,stdout,stderr FROM verification_logs
                            WHERE task=? AND revision=? AND id=?""",(task,revision,log_id)).fetchone()
    if not row:
        raise ValueError("未找到本版原件")
    try:
        streams = list(map(zlib.decompress, row[2:]))
    except zlib.error:
        raise ValueError("日志原件不可读") from None
    if fingerprint(task, revision, row[0], row[1], streams) != log_id:
        raise ValueError("日志原件已变化")
    if channel not in ("stdout","stderr","summary") or not 1 <= first <= last < first+200:
        raise ValueError("按通道读取，每次最多 200 行")
    data = streams[0] if channel=="stdout" else streams[1]
    if channel=="summary":
        data = summarize(data)[0]
    lines = data.decode().splitlines(keepends=True)
    return dict(build=row[0], exit_code=row[1], channel=channel, total=len(lines),
                first=first, lines=lines[first-1:last])
