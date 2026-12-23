"""One local macOS credential; never use argv, stdout or the project database."""
import ctypes as ct
import sys

SERVICE = b"local.fishcompany.empty.deepseek"
ACCOUNT = b"api.deepseek.com"


def store(secret=None):
    return _store(SERVICE,ACCOUNT,secret)


def openai():
    return _store(b"local.fishcompany.empty.codexapi",b"api.openai.com",None)


def _store(service,account,secret):
    if sys.platform!="darwin":
        raise ValueError("请使用 DEEPSEEK_API_KEY")
    api=ct.CDLL("/System/Library/Frameworks/Security.framework/Security")
    length=ct.c_uint32()
    buf=ct.c_void_p()
    key=(None,len(service),service,len(account),account)
    if secret is not None:
        raw=secret.encode("ascii")
        status=api.SecKeychainAddGenericPassword(*key,len(raw),raw,None)
        if status not in (0,-25299):
            raise ValueError(f"钥匙串写入失败 {status}")
    status=api.SecKeychainFindGenericPassword(*key,ct.byref(length),ct.byref(buf),None)
    if status:
        raise ValueError(f"钥匙串不可用 {status}")
    try:
        result=ct.string_at(buf,length.value).decode("ascii")
        if secret is not None and result!=secret:
            raise ValueError("已有不同配置，不覆盖")
        return result
    finally:
        api.SecKeychainItemFreeContent(None,buf)
