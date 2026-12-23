"""Local operations use explicit inputs. No model output is executable."""
import hashlib
import io
import json
import os
import re
import zipfile
import governance
import power
from core import resources

ACTIONS={
    "inspect":("生成文件清单与校验值","none","仅核对逐项指定的仓库文件"),
    "pack":("打包指定文件","none","核对清单与指纹，生成新包，不覆盖"),
    "verify":("复核交付包","none","逐字节核对本机交付包"),
    "catchup":("补验遗漏交付包","none","仅本事项已确认的本机包，按原顺序补验，不上传"),
    "upload":("交接至上海服务器或首尔服务器","none","所有者明确交办后由项目鱼确认目标与包，仅新增、核验并留痕"),
    "consult":("复杂事务咨询","max","仅发送已授权的标准脱敏问题，结果由人审查"),
    "report":("停办并上报项目鱼","none","GPT-6.3 主会话接手，不自动调用模型"),
}
QUESTIONS={
    "migration":"增量更新存在同名定制模块，如何保留目标端权限、人员与数据？",
    "conflict":"交付清单与目标端版本不一致，如何分辨冲突并设计可回滚的合并？",
    "handover":"跨环境交接涉及多份依赖清单，如何安排离线验证和独立读回？",
}
REASONS={"unknown":"原回执待核，禁止重发","risk":"高风险操作需独立批准",
         "unsupported":"无已登记程序或授权","failed":"处理失败，请核对原结果"}


def choose(local,complex_task,authorized,blocked):
    if not all(type(v) is bool for v in (local,complex_task,authorized,blocked)):
        raise ValueError("条件须为布尔值")
    if blocked:
        return "report"
    if local:
        return "local"
    return "max" if complex_task and authorized else "report"


def check(db,task,revision):
    principal,bound,rev=resources.identity(db)
    if (task,revision)!=(bound,rev) or task in power.SPECIAL or task=="F99":
        raise ValueError("只接当前已绑定的普通事项")
    grant=db.execute("SELECT roles,epoch FROM mandates WHERE task=?",(task,)).fetchone()
    if "service" not in grant["roles"].split(","):
        raise ValueError("未授权勤务鱼")
    return principal,grant["epoch"]


def sha(data):
    return hashlib.sha256(data).hexdigest()


def package(root,files):
    if not 1<=len(files)<=200 or len(set(files))!=len(files):
        raise ValueError("须逐项指定 1–200 个不重复文件")
    manifest=[]
    stream=io.BytesIO()
    with zipfile.ZipFile(stream,"w") as archive:
        for name in sorted(files):
            path=root/name
            if (not re.fullmatch(r"(?:[\w-]+/)*[\w.-]+\.(?:py|js|css|html|md|svg|ts|cjs|txt)",name)
                    or path.resolve()!=path or not path.is_file() or path.stat().st_nlink!=1
                    or name.startswith(".") or "/." in name or stream.tell()+path.stat().st_size>16*1024**2):
                raise ValueError("仅允许仓库普通源码与文档，拒绝隐藏文件、链接和越界路径")
            data=path.read_bytes()
            if re.search(rb"(?i)-----BEGIN [\w ]*PRIVATE KEY|sk-[a-z0-9_-]{15,}|ghp_\w{20,}",data):
                raise ValueError("疑似凭据，停止打包")
            manifest.append(dict(file=name,bytes=len(data),sha256=sha(data)))
            archive.writestr(zipfile.ZipInfo(name),data)
    return stream.getvalue(),manifest


def pending(packs, done, limit):
    if type(packs) is not list or type(done) is not set:
        raise ValueError("包清单或回执格式错误")
    if type(limit) is not int or not 1 <= limit <= 20:
        raise ValueError("每批补验 1 至 20 份")
    for group in (packs, done):
        for digest in group:
            if type(digest) is not str or not re.fullmatch(r"[0-9a-f]{64}", digest):
                raise ValueError("无效的交付包摘要")
    return [d for d in dict.fromkeys(packs) if d not in done][:limit]


def backlog(db,task,limit):
    packs,done,epoch=[],set(),0
    for event,source,note in db.execute("SELECT id,source,note FROM events WHERE task=? ORDER BY id",(task,)):
        if not re.fullmatch(r"勤务鱼:[0-9a-f]{64}",source):
            continue
        if note.startswith("打包指定文件 · "):
            packs.append(note.split(" · ")[1])
        elif note.startswith("复核交付包 · "):
            epoch=event
            if note.endswith(" · 一致"):
                done.add(note.split(" · ")[1])
            else:
                done.discard(note.split(" · ")[1])
        elif note.startswith("补验遗漏交付包 · "):
            done.update(note.split(" · ")[1].split(","))
    return pending(packs,done,limit),epoch


def catchup(company,task,revision,grant,items,approve):
    if len(items)!=1 or not re.fullmatch(r"[1-9]|1[0-9]|20",items[0]):
        raise ValueError("指定每批补验数量 1 至 20")
    limit=int(items[0])
    with company.db(bool(approve)) as db:
        if check(db,task,revision)!=grant or db.execute(
                "SELECT 1 FROM runs WHERE task=? AND state IN ('已派发','待核对')",(task,)).fetchone():
            raise ValueError("授权变化或执行待核，停止补验")
        if approve and re.fullmatch("[0-9a-f]{64}",approve):
            previous=db.execute("SELECT note FROM events WHERE task=? AND source=?",
                                (task,"勤务鱼:"+approve)).fetchone()
            if previous and previous[0].startswith("补验遗漏交付包 · "):
                _,digests,epoch=previous[0].split(" · ")
                old=digests.split(",")
                if approve==sha(json.dumps([task,revision,grant,"catchup",limit,old,int(epoch)]).encode()):
                    return dict(action="catchup",verified=old,reused=True)
        batch,epoch=backlog(db,task,limit)
        token=sha(json.dumps([task,revision,grant,"catchup",limit,batch,epoch]).encode())
        if not approve:
            return dict(action="catchup",pending=batch,approve=token if batch else None)
        if not batch or approve!=token:
            raise ValueError("待验范围已变化，请重新预览")
        folder=company.path.parent.resolve()/"service"
        for digest in batch:
            path=folder/(digest+".zip")
            if (folder.is_symlink() or path.is_symlink() or not path.is_file()
                    or path.stat().st_size>18*1024**2 or sha(path.read_bytes())!=digest):
                raise ValueError(f"交付包 {digest} 缺失或变化，整批停办，请项目鱼核对")
        company.record(db,task,"勤务鱼:"+token,"补验遗漏交付包 · "+",".join(batch)+f" · {epoch}")
        return dict(action="catchup",verified=batch,reused=False)


def run(company,task,revision,action,items,approve=None,confirm_transfer=False,*,target=None,package_sha=None):
    if action!="upload" and (target is not None or package_sha is not None or confirm_transfer):
        raise ValueError("传输参数仅用于上传")
    if action not in ACTIONS:
        raise ValueError("未登记操作，停办并上报项目鱼")
    with company.db() as db:
        grant=check(db,task,revision)
        blocked=db.execute("SELECT 1 FROM runs WHERE task=? AND state IN ('已派发','待核对')",(task,)).fetchone()
    if action=="catchup":
        return catchup(company,task,revision,grant,items,approve)
    route=choose(action in ("inspect","pack","verify","upload"),action=="consult",True,bool(blocked))
    if route=="report" and action!="report":
        action,items="report",["unknown"]
    if action=="consult":
        if len(items)!=1 or items[0] not in QUESTIONS:
            raise ValueError("仅接受已登记的复杂事务编号")
        return company.ask(task,"service",items[0],stage="consult",approve=approve)
    if action=="report":
        if len(items)!=1 or items[0] not in REASONS:
            raise ValueError("请指定停办原因")
        result=dict(action=action,reason=REASONS[items[0]],next="项目鱼 · GPT-6.3 主会话")
    else:
        payload,manifest=package(governance.ROOT,items)
        result=dict(action=action,files=manifest,sha256=sha(payload),bytes=len(payload))
        folder=company.path.parent.resolve()/"service"
        dest=folder/(result["sha256"]+".zip")
        if folder.is_symlink() or dest.is_symlink():
            raise ValueError("拒绝链接目录或文件")
        result["archive"]=dest.name
        if action=="upload":
            from core.service_transfer import upload
            if not dest.is_file() or dest.read_bytes()!=payload:
                raise ValueError("请先确认打包并复核本机交付包")
            return upload(company,task,revision,grant,result,payload,approve,confirm_transfer,target,package_sha)
        if action=="verify":
            result["verified"]=dest.is_file() and sha(dest.read_bytes())==result["sha256"]
    token=sha(json.dumps([task,revision,grant,result],sort_keys=True).encode())
    if not approve:
        return dict(result,approve=token)
    if token!=approve:
        raise ValueError("范围或内容已变化，请重新预览")
    with company.db(True) as db:
        if check(db,task,revision)!=grant:
            raise ValueError("授权已变化")
        source="勤务鱼:"+token
        if db.execute("SELECT 1 FROM events WHERE task=? AND source=?",(task,source)).fetchone():
            return dict(result,reused=True)
        if action=="pack":
            folder.mkdir(mode=0o700,exist_ok=True)
            try:
                with dest.open("xb") as f:
                    os.fchmod(f.fileno(),0o600)
                    f.write(payload)
            except FileExistsError:
                if not dest.is_file() or sha(dest.read_bytes())!=result["sha256"]:
                    raise ValueError("原包异常，禁止覆盖，请上报项目鱼")
        note=ACTIONS[action][0]+" · "+result.get("reason",result.get("sha256",""))
        if action=="verify":
            note+=" · "+("一致" if result["verified"] else "缺失或不一致，请项目鱼核对")
        company.record(db,task,source,note)
    return result
