"""Authenticated streaming archives. The key stays on the workstation."""
import hashlib
import hmac
import json
import os
import re
import stat

from nacl.bindings import crypto_secretstream as stream

CHUNK=4*1024*1024
FINAL=stream.crypto_secretstream_xchacha20poly1305_TAG_FINAL
OVERHEAD=stream.crypto_secretstream_xchacha20poly1305_ABYTES
HEADER=stream.crypto_secretstream_xchacha20poly1305_HEADERBYTES


def secret(home, create=False):
    p=home/"backup-v1.key"
    if create and not os.path.lexists(p):
        with os.fdopen(os.open(p,os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600),"wb") as f:
            f.write(stream.crypto_secretstream_xchacha20poly1305_keygen())
            f.flush()
            os.fsync(f.fileno())
    with os.fdopen(os.open(p,os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK),"rb") as f:
        info=os.fstat(f.fileno())
        if (not stat.S_ISREG(info.st_mode) or info.st_mode&0o077 or info.st_uid!=os.getuid()
                or info.st_size!=32 or info.st_nlink!=1):
            raise ValueError("备份密钥权限或长度异常")
        return f.read()


def envelope(key, payload):
    body=json.dumps(payload,sort_keys=True,separators=(",",":")).encode()
    tag=hmac.digest(key,b"Fishcompany/manifest/v1\0"+body,"sha256").hex()
    return tag.encode()+b"\n"+body


def open_manifest(key, raw):
    tag,sep,body=raw.partition(b"\n")
    if not sep or not hmac.compare_digest(tag,hmac.digest(
            key,b"Fishcompany/manifest/v1\0"+body,"sha256").hex().encode()):
        raise ValueError("备份清单认证失败")
    return json.loads(body)


def transfer(src,dst,key,identity,*,restore=False):
    from core.backup_access import checkpoint
    checkpoint()
    if src.is_symlink() or not src.is_file() or src.stat().st_size==0:
        raise ValueError("非法备份来源")
    if not re.fullmatch(r"[a-zA-Z0-9_.:-]+",identity):
        raise ValueError("非法备份编号")
    state=stream.crypto_secretstream_xchacha20poly1305_state()
    extra=identity.encode()
    digest=hashlib.sha256()
    size=0
    with src.open("rb") as f, dst.open("xb") as target:
        os.fchmod(target.fileno(),0o600)
        if restore:
            header=f.read(HEADER)
            if len(header)!=HEADER:
                raise ValueError("备份头缺失")
            stream.crypto_secretstream_xchacha20poly1305_init_pull(state,header,key)
        else:
            target.write(stream.crypto_secretstream_xchacha20poly1305_init_push(state,key))
        while True:
            checkpoint()
            if restore:
                block=f.read(CHUNK+OVERHEAD)
                if len(block)<OVERHEAD:
                    raise ValueError("备份截断")
                plain,tag=stream.crypto_secretstream_xchacha20poly1305_pull(state,block,extra)
                target.write(plain)
            else:
                plain=f.read(CHUNK)
                tag=FINAL if len(plain)<CHUNK else 0
                target.write(stream.crypto_secretstream_xchacha20poly1305_push(state,plain,extra,tag))
            digest.update(plain)
            size+=len(plain)
            if tag==FINAL:
                if f.read(1):
                    raise ValueError("备份尾部异常")
                break
        target.flush()
        os.fsync(target.fileno())
    return dict(state="verified",size=size,sha=digest.hexdigest())
