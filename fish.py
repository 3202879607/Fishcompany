"""Local workbench with opt-in, assignment-scoped goal creation."""
import argparse
import difflib
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
import sqlite3
import sys

from company import Company, ROLES
import business
import governance
import squads
from core import coordination
import power
import company_library


def server(company, port, *, readonly=False, goal_task=None):
    from core import goal_center
    goal_scope=None
    if goal_task is not None:
        with company.db() as db:
            goal_scope=goal_center.scope(db,goal_task)
    from threading import Lock
    import time
    quota_lock=Lock()
    quota_history={}
    latest_quota=None
    from cloud_status import CloudStatus
    cloud=CloudStatus()
    class Board(BaseHTTPRequestHandler):
        def do_POST(self):
            nonlocal latest_quota
            if readonly:
                return self.send_error(403)
            from mode_request import decode
            host=f"127.0.0.1:{self.server.server_port}"
            departments=self.path=="/departments"
            if self.path not in ("/api/goals","/mode","/api/resource-quota","/api/resource-cloud","/api/fishcore","/api/resource-models","/api/automation","/api/account-warnings","/api/expiry") and not departments:
                return self.send_error(404)
            if (self.headers.get("Host")!=host or self.headers.get("Origin")!="http://"+host
                    or self.headers.get("Sec-Fetch-Site")!="same-origin"
                    or self.headers.get_content_type()!="application/json"
                    or self.headers.get("Transfer-Encoding")):
                return self.send_error(403)
            try:
                size=int(self.headers.get("Content-Length","0"))
                if not 1<=size<=(524288 if self.path=="/api/fishcore" else 8192 if self.path in ("/api/resource-models","/api/goals") else 1024 if departments else 512):
                    raise ValueError
                body=self.rfile.read(size)
                if self.path=="/api/goals":
                    from mode_request import _unique_object
                    payload=json.loads(body,object_pairs_hook=_unique_object)
                    try:
                        result=goal_center.submit(company,goal_scope,payload)
                        code=200
                    except ValueError as exc:
                        result,code={"error":str(exc)},409
                    except sqlite3.Error:
                        return self.send_error(503)
                    data=json.dumps(result,ensure_ascii=False).encode()
                    self.send_response(code)
                    self.send_header("Content-Type","application/json; charset=utf-8")
                    self.send_header("Cache-Control","no-store")
                    self.send_header("Content-Length",str(len(data)))
                    self.end_headers()
                    self.wfile.write(data)
                    return
                if self.path in ("/api/automation","/api/account-warnings","/api/expiry"):
                    from core.operations import switch,decide_budget
                    from mode_request import _unique_object
                    payload=json.loads(body,object_pairs_hook=_unique_object)
                    if type(payload) is not dict or payload.get("confirmed") is not True:
                        raise ValueError
                    try:
                        if self.path=="/api/expiry":
                            from core.steward import decide_expiry
                            result=decide_expiry(company,payload)
                        elif self.path=="/api/account-warnings":
                            from core import account_alerts,steward
                            if set(payload)!={"version","fen","gpt","confirmed"}:
                                raise ValueError
                            result=account_alerts.configure(company,payload["version"],payload["fen"],payload["gpt"])
                        elif set(payload)=={"version","enabled","confirmed"}:
                            result=switch(company,payload["version"],payload["enabled"])
                        elif set(payload)=={"request","extra","confirmed"}:
                            result=decide_budget(company,payload["request"],payload["extra"])
                        else:
                            raise ValueError
                        data=json.dumps(result).encode()
                    except sqlite3.Error:
                        return self.send_error(503)
                    except ValueError:
                        return self.send_error(409)
                    self.send_response(200)
                    self.send_header("Content-Type","application/json")
                    self.send_header("Cache-Control","no-store")
                    self.send_header("Content-Length",str(len(data)))
                    self.end_headers()
                    self.wfile.write(data)
                    return
                if self.path in ("/api/fishcore","/api/resource-models"):
                    import fishcore
                    from core import resource_desk
                    try:
                        result=(resource_desk if self.path=="/api/resource-models" else fishcore).save(company,body)
                        code=200
                    except fishcore.Conflict as err:
                        code,result=409,dict(error=str(err))
                    except (ValueError,TypeError,RecursionError):
                        code,result=400,dict(error="请检查职责、负责人和模型线路是否匹配。")
                    except sqlite3.Error:
                        return self.send_error(503)
                    data=json.dumps(result).encode()
                    self.send_response(code)
                    self.send_header("Content-Type","application/json")
                    self.send_header("Cache-Control","no-store")
                    self.send_header("Content-Length",str(len(data)))
                    self.end_headers()
                    self.wfile.write(data)
                    return
                if self.path=="/api/resource-cloud":
                    if body!=b'{"query":true}':
                        return self.send_error(400)
                    result=cloud.query(company.path.parent)
                    if result is None:
                        return self.send_error(429)
                    data=json.dumps(result).encode()
                    self.send_response(200)
                    self.send_header("Content-Type","application/json")
                    self.send_header("Cache-Control","no-store")
                    self.send_header("Content-Length",str(len(data)))
                    self.end_headers()
                    self.wfile.write(data)
                    return
                if self.path=="/api/resource-quota":
                    if body!=b'{"query":true}':
                        return self.send_error(400)
                    from resource_center import query
                    if not quota_lock.acquire(blocking=False):
                        return self.send_error(429)
                    try:
                        started=time.monotonic()
                        if latest_quota is None or started-latest_quota[0]>=30:
                            latest_quota=(started,query(company,quota_history))
                        result=latest_quota[1]
                        data=json.dumps(result,ensure_ascii=False).encode()
                    finally:
                        quota_lock.release()
                    self.send_response(200)
                    self.send_header("Content-Type","application/json; charset=utf-8")
                    self.send_header("Cache-Control","no-store")
                    self.send_header("Content-Length",str(len(data)))
                    self.end_headers()
                    self.wfile.write(data)
                    return
                mode,version=decode(body,departments=departments)
            except ValueError:
                return self.send_error(400)
            try:
                (power.configure if departments else power.switch)(company,mode,version)
            except ValueError:
                return self.send_error(409)
            self.send_response(204)
            self.end_headers()

        def do_GET(self):
            if self.headers.get("Host") != f"127.0.0.1:{self.server.server_port}":
                return self.send_error(403)
            if self.path == "/":
                import board_view
                data = board_view.page()
                if readonly:
                    data=data.replace(b'<html lang="zh-CN">',b'<html lang="zh-CN" data-preview="true">',1)
                    data=data.replace(b'<nav class="tabs"', '<small>验收预览 · 只读</small><nav class="tabs"'.encode(),1)
                mime = "text/html"
            elif self.path=="/api/goals":
                try:
                    data=json.dumps(goal_center.read(company,goal_scope,readonly),ensure_ascii=False).encode()
                except ValueError:
                    return self.send_error(403)
                except sqlite3.Error:
                    return self.send_error(503)
                mime="application/json"
            elif self.path=="/api/portfolio":
                from portfolio import portfolio
                try:
                    data=json.dumps(portfolio(company),ensure_ascii=False,separators=(",",":")).encode()
                except (sqlite3.Error,ValueError,OSError):
                    return self.send_error(503)
                mime="application/json"
            elif self.path=="/api/fishcore":
                import fishcore
                data=json.dumps(fishcore.read(company),ensure_ascii=False).encode()
                mime="application/json"
            elif self.path=="/api/resources":
                from resource_center import report
                try:
                    result=report(company)
                    result["cloud"]=cloud.latest
                    cached=latest_quota
                    if cached:
                        quota=cached[1]
                        result["quotaAt"]=quota["at"]
                        result["rows"]=[dict(row,expires=row.get("expires") or quota["expires"]) for row in quota["rows"]]+[
                            row for row in result["rows"] if row["group"]!="accounts"]
                    data=json.dumps(result,ensure_ascii=False).encode()
                except (sqlite3.Error,ValueError,OSError):
                    return self.send_error(503)
                mime="application/json"
            elif self.path=="/api/departments":
                from core.department_report import report
                try:
                    data=json.dumps(report(company),ensure_ascii=False).encode()
                except (sqlite3.Error,ValueError,OSError):
                    return self.send_error(503)
                mime="application/json"
            elif self.path=="/api/overview":
                import board_view
                try:
                    data=json.dumps(board_view.overview(company),ensure_ascii=False,separators=(",",":")).encode()
                except (sqlite3.Error,ValueError,OSError):
                    return self.send_error(503)
                mime="application/json"
            elif self.path=="/practice":
                report=company.path.parent/"academy"/"练习记录.html"
                if not report.is_file() or report.is_symlink():
                    return self.send_error(404)
                # Display older frozen exports without rewriting their evidence.
                data=(report.read_bytes().replace(b"<details><summary>",b"<section><h3>")
                      .replace(b"</summary>",b"</h3>").replace(b"</details>",b"</section>")
                      .replace(b"details{padding:",b"section{padding:")
                      .replace(b"summary{cursor:pointer;",b"h3{"))
                mime="text/html"
            elif self.path in ("/status","/library"):
                view = company.status() if self.path=="/status" else business.library(company)
                if self.path=="/library":
                    company_library.attach(view,company.path.parent)
                    view["practice"]=(company.path.parent/"academy"/"练习记录.html").is_file()
                else:
                    path=company.path.parent/"estate.sqlite"
                    if path.exists():
                        view["inventory"]=str(path.stat().st_mtime_ns)
                data = json.dumps(view, ensure_ascii=False).encode()
                mime = "application/json"
            else:
                return self.send_error(404)
            etag=None
            if self.path in ("/api/overview","/status"):
                from hashlib import sha256
                etag='"'+sha256(data).hexdigest()+'"'
                if self.headers.get("If-None-Match")==etag:
                    self.send_response(304)
                    self.send_header("ETag",etag)
                    self.send_header("Cache-Control","no-store")
                    self.end_headers()
                    return
            self.send_response(200)
            if etag:
                self.send_header("ETag",etag)
            self.send_header("Content-Type", mime+"; charset=utf-8")
            self.send_header("Cache-Control","no-store")
            self.send_header("X-Content-Type-Options","nosniff")
            self.send_header("Cross-Origin-Resource-Policy","same-origin")
            if self.path=="/practice":
                self.send_header("Content-Security-Policy","sandbox; default-src 'none'; style-src 'unsafe-inline'")
            self.send_header("Content-Security-Policy",
                "default-src 'none'; connect-src 'self'; script-src 'unsafe-inline'; "
                "style-src 'unsafe-inline'; frame-ancestors 'none'; base-uri 'none'")
            self.send_header("Content-Length",str(len(data)))
            self.end_headers()
            self.wfile.write(data)

    return ThreadingHTTPServer(("127.0.0.1",port), Board)


def compare(before, after):
    return "\n".join(difflib.unified_diff(before.split("\n"), after.split("\n"),
                     fromfile="原文", tofile="新版", lineterm="")) or "完全相同"


def main():
    parser = argparse.ArgumentParser(description="鱼鱼公司 · 项目鱼工作台")
    subs = parser.add_subparsers(dest="op", required=True)
    from core.goals import register
    register(subs)
    owner=subs.add_parser("owner-record",help="只记录明确的所有者决定，不执行")
    owner.add_argument("task")
    owner.add_argument("revision",type=int)
    owner.add_argument("choice",choices=("同意","拒绝"))
    owner.add_argument("reason")
    from core import service_desk
    log=subs.add_parser("verify-log",help="本机读取当前事项验证摘要或原文行段")
    log.add_argument("task")
    log.add_argument("revision",type=int)
    log.add_argument("log_id")
    log.add_argument("--channel",choices=("summary","stdout","stderr"),default="summary")
    log.add_argument("--first",type=int,default=1)
    log.add_argument("--last",type=int,default=40)
    desk=subs.add_parser("service",help="勤务鱼：本机标准操作、授权咨询或停办上报")
    desk.add_argument("task")
    desk.add_argument("revision",type=int)
    desk.add_argument("action",choices=service_desk.ACTIONS)
    desk.add_argument("items",nargs="+")
    desk.add_argument("--approve")
    desk.add_argument("--target",choices=("shanghai","seoul"),help="项目鱼按所有者明确交办指定登记服务器")
    desk.add_argument("--package-sha",help="交办范围内已核对的本机包 SHA-256，与 --target 同用")
    desk.add_argument("--confirm-transfer",action="store_true",help="项目鱼确认所有者交办、脱敏清单和目标")
    subs.add_parser("integration-recover",help="仅原会话核对中断日志，未落账则回滚已知写入")
    resolve=subs.add_parser("develop-resolve",help="在独立目录人工合并后，预览核定指定文件的新起点")
    resolve.add_argument("task")
    resolve.add_argument("revision",type=int)
    resolve.add_argument("names",nargs="+")
    resolve.add_argument("--approve")
    archive=subs.add_parser("develop-archive",help="归档已集成且无未交付改动的工作区")
    archive.add_argument("task")
    archive.add_argument("revision",type=int)
    work=subs.add_parser("develop",help="创建或继续原会话独立开发目录")
    work.add_argument("task")
    work.add_argument("revision",type=int)
    handoff=subs.add_parser("handoff",help="项目鱼交契约，统筹鱼按档位、授权和依赖安排下一岗")
    handoff.add_argument("task")
    handoff.add_argument("revision",type=int)
    handoff.add_argument("request",type=Path)
    handoff.add_argument("--approve")
    auto = subs.add_parser("auto-flow",help="普通开发脱敏契约：架构、实现、独测、自查")
    auto.add_argument("task")
    auto.add_argument("revision",type=int)
    auto.add_argument("field",choices=("backend","frontend","designer"))
    auto.add_argument("plan")
    auto.add_argument("--payer",required=True,choices=("业务","质量","经营","项目","知识"))
    auto.add_argument("--approve")
    auto.add_argument("--other",action="store_true")
    advice = subs.add_parser("duty-advice",help="脱敏职责咨询，默认仅预览")
    advice.add_argument("task")
    advice.add_argument("--approve")
    advice.add_argument("--payer",choices=("业务","质量","经营","项目","知识"))
    service = subs.add_parser("local-report",help="本机一次性白名单服务，默认关闭")
    service.add_argument("task")
    service.add_argument("action",choices=("status","preview","arm","stop","run"))
    service.add_argument("--material")
    service.add_argument("--expires",type=int)
    service.add_argument("--approve")
    worker = subs.add_parser("report-worker",help="前台等待已批准的单次本机报告，默认不启动")
    worker.add_argument("task")
    worker.add_argument("--seconds",type=int,default=60)
    from core import assets
    subs.add_parser("asset-sync").add_argument("--approve")
    subs.add_parser("asset-list").add_argument("--kind",choices=assets.KINDS+("workspace","dataset","service"))
    subs.add_parser("asset-history").add_argument("name")
    item=subs.add_parser("asset-register")
    item.add_argument("kind",choices=assets.KINDS)
    item.add_argument("key")
    change=subs.add_parser("asset-change")
    change.add_argument("name")
    change.add_argument("version",type=int)
    change.add_argument("action",choices=["activate","freeze","retire","grant","revoke"])
    change.add_argument("target",nargs="?")
    subs.add_parser("memory-id",help="当前会话的接收方指纹")
    carry=subs.add_parser("memory-carry",help="接续同项目同会话已交付事项的指定记忆")
    carry.add_argument("task")
    carry.add_argument("name")
    carry.add_argument("version",type=int)
    for action in ("put","search","history","withdraw","rollback","grant","revoke","backup","restore"):
        cmd=subs.add_parser("memory-"+action)
        if action!="search":
            cmd.add_argument("name")
        if action not in ("search","history","grant","revoke"):
            cmd.add_argument("expected",type=int)
        if action=="put":
            cmd.add_argument("--batch",type=int)
            cmd.add_argument("--course",type=int)
        if action=="restore":
            cmd.add_argument("token")
        if action in ("grant","revoke","rollback","restore"):
            cmd.add_argument("version",type=int)
        if action in ("grant","revoke"):
            cmd.add_argument("target")
        if action=="grant":
            cmd.add_argument("recipient")
    subs.add_parser("model-audit",help="按事项查询路由与用量").add_argument("task")
    account=subs.add_parser("model-account",help="限制绑定事项的账号；变更会升版")
    account.add_argument("task")
    account.add_argument("revision",type=int)
    account.add_argument("alias",choices=["office","official","local","codexapi"])
    account.add_argument("action",choices=["disable","restore"])
    registry=subs.add_parser("resource-register",help="登记本机共享资源")
    registry.add_argument("name")
    registry.add_argument("kind",choices=["workspace","dataset","device","model","service"])
    lease=subs.add_parser("resource-request",help="按会话和事项排队；复用请求号查询结果")
    lease.add_argument("name")
    lease.add_argument("request")
    lease.add_argument("--priority",type=int,default=1)
    lease.add_argument("--ttl",type=int,default=90)
    subs.add_parser("resource-status",help="回收失效租约并列出当前占用和队列")
    for action in ("release","renew","cancel","record"):
        cmd=subs.add_parser("resource-"+action)
        cmd.add_argument("ticket",type=int)
        if action!="cancel":
            cmd.add_argument("fence",type=int)
        if action=="record":
            cmd.add_argument("sha")
    subs.add_parser("metrics",help="只读核算模型用量、统筹样本和同版岗位追加轮次")
    choice=subs.add_parser("pair-choice",help="只记录已盲评建议的采纳决定，不执行建议")
    choice.add_argument("run",type=int)
    choice.add_argument("decision",choices=["adopt","reject"])
    subs.add_parser("pair-report",help="查看常规判断同快照对照，不显示答复").add_argument("task")
    for action in ("advise","rate","reverse"):
        pair=subs.add_parser("pair-"+action,description="单次常规对照，不修改全局统筹开关")
        if action=="advise":
            pair.add_argument("task")
        else:
            pair.add_argument("run",type=int)
        pair.add_argument("--approve")
    subs.add_parser("steward",help="查看本机统筹提示和账号额度快照")
    balance=subs.add_parser("balance-refresh",help="只读查询官方 DS 人民币余额，金额单位分")
    for name in ("reserve","held","ttl"):
        balance.add_argument(name,type=int)
    balance.add_argument("--confirmed",action="store_true",required=True)
    balance.add_argument("--enforce",action="store_true")
    snapshot=subs.add_parser("quota-snapshot",help="记录所有者已核对的账号窗口，不改变预算或授权")
    subs.add_parser("department-report",help="只读查看账号登记、部门账和模型排队建议")
    gpt=subs.add_parser("gpt-quota",help="通过本机 Codex 查询双登录额度，不切号")
    gpt.add_argument("reserve",type=int,help="试算保底百分比")
    gpt.add_argument("--save",action="store_true",help="在本机追加脱敏观测")
    gpt.add_argument("--match",action="store_true",help="仅在内存核对活动 office 登录")
    guard=subs.add_parser("office-guard",help="配置本人、关键事项及未计占用的百分比门槛")
    for name in ("version","owner","critical","held"):
        guard.add_argument(name,type=int)
    guard.add_argument("--priority")
    guard.add_argument("--disable",action="store_true")
    guard.add_argument("--confirmed",required=True,action="store_true")
    snapshot.add_argument("alias",choices=("office","official","gpt1","gpt2"))
    snapshot.add_argument("period",choices=("short","day","week","balance"))
    snapshot.add_argument("unit",choices=("calls","percent","tokens","fen"))
    for name in ("remaining","reserve","held","observed","expires"):
        snapshot.add_argument(name,type=int)
    snapshot.add_argument("--confirmed",action="store_true",required=True)
    snapshot.add_argument("--enforce",action="store_true",help="派工前强制检查此窗口余额")
    for op, keys in {"create":"task title scope", "note":"task revision source note",
                     "squad":"task revision field plan", "flow":"task revision field plan",
                     "selfcheck":"squad", "artifact":"squad seat",
                     "power":"mode version",
                     "coordination":"setting","advise":"task risk","triage":"task risk",
                     "adopt":"squad implementation tests",
                     "sign":"squad sha verdict","mode":"task revision mode",
                     "project":"project goal lead", "add":"task path",
                     "mandate":"task revision project roles expires calls",
                     "verify":"task revision summary",
                     "suspend":"task revision","submit":"task revision sha proof test review",
                     "decide":"task revision choice reason","bind":"task","context":"",
                     "compare":"before after", "ask":"task role brief", "status":"",
                     "budget":"calls", "close":"run evidence", "serve":""}.items():
        sub = subs.add_parser(op)
        if op=="mandate":
            sub.add_argument("--upload-target",choices=("shanghai","seoul"))
            sub.add_argument("--upload-sha",help="项目鱼按所有者交办登记的包 SHA-256")
        for key in keys.split():
            if op=="mandate" and key=="calls":
                sub.add_argument(key,nargs="?",default="scope",type=lambda v:v if v=="scope" else int(v))
                continue
            if op=="budget":
                sub.add_argument(key,type=lambda value: value if value=="off" else int(value))
                continue
            sub.add_argument(key, type=int if key in ("revision","calls","run","expected","test","review","squad") else str,
                             choices=ROLES if key=="role" else None)
        if op in ("sync","tools"):
            sub.add_argument("--approval")
        if op=="create":
            sub.add_argument("--under",help="新单归入已登记主单跟踪，不继承其授权")
        if op in ("verify","submit"):
            sub.add_argument("--recheck",help="本单补验的原事项编号")
        if op=="verify":
            sub.add_argument("--area",action="append",help="核定业务目录，可重复；未核清依赖时省略，按全仓验证")
        if op=="submit":
            sub.add_argument("--owner",help="单独登记尚需所有者决定的具体问题，不执行")
            sub.add_argument("--routine",action="store_true",help="确认普通无风险交付，须两岗明确通过")
        if op in ("squad","flow"):
            sub.add_argument("--other",action="store_true",help="设计、前端或后端普通临时报告，按 FishCore 其他设置实现与自查")
            sub.add_argument("--round",dest="round_no",type=int,default=1)
            sub.add_argument("--approve")
        if op in ("ask","advise","selfcheck","flow","squad"):
            sub.add_argument("--payer",choices=("业务","质量","经营","项目","知识"))
        if op in ("adopt","selfcheck","advise"):
            sub.add_argument("--approve")
        if op=="advise":
            sub.add_argument("--max",dest="maximum",action="store_true",help="仅常规统筹，启用官方 DS 最大思考")
        if op == "ask":
            sub.add_argument("--stage",help="本档职责步骤，如 script、analysis 或已应用的 new- 编号")
            sub.add_argument("--public-excerpt",action="store_true",help="确认社区选段来自已核实的公开来源")
            sub.add_argument("--architecture",action="store_true")
            sub.add_argument("--material",default="")
            sub.add_argument("--lines")
            sub.add_argument("--approve")
        if op == "serve":
            sub.add_argument("--goal-task",help="明确开放当前绑定普通交办的目标中心")
            sub.add_argument("--readonly",action="store_true")
            sub.add_argument("--port",type=int,default=8078)
    a = vars(parser.parse_args())
    op = a.pop("op")
    try:
        if op=="metrics":
            from company import HOME
            from core.metrics import report
            print(json.dumps(report(HOME/"company.sqlite"),ensure_ascii=False,indent=2))
            return
        if op == "compare":
            print(compare(*(Path(a[key]).read_bytes().decode() for key in ("before","after"))))
            return
        c = Company()
        if op=="goal":
            from core.goals import execute
            if a["action"]=="relay":
                from core.goal_relay import relay
                a.pop("action")
                print(json.dumps(relay(c,**a),ensure_ascii=False,indent=2))
                return
            if a.pop("interactive", False):
                if (not a.get("collect") or a.get("approve") is not None
                        or not sys.stdin.isatty() or not sys.stderr.isatty()):
                    raise ValueError("交互确认仅限终端 --collect，不能同时指定 --approve")
                preview=execute(c,**a)
                print(json.dumps(preview,ensure_ascii=False,indent=2),file=sys.stderr)
                print("核对目标、证据和顺序，输入完整 approve 指纹确认；回车取消：",file=sys.stderr,flush=True)
                answer=sys.stdin.readline().rstrip("\r\n")
                if answer!=preview["approve"]:
                    raise ValueError("已取消，未收证")
                a["approve"]=answer
            print(json.dumps(execute(c,**a),ensure_ascii=False,indent=2))
            return
        if op=="develop-resolve":
            from core.candidate_tree import resolve
            print(json.dumps(resolve(c,**a),ensure_ascii=False))
            return
        if op=="develop-archive":
            from core.candidate_tree import archive
            print(json.dumps(archive(c,**a),ensure_ascii=False))
            return
        if op=="integration-recover":
            from core.integration import recover
            print(json.dumps(recover(c),ensure_ascii=False))
            return
        if op in ("develop","verify") or (op=="handoff" and a.get("approve")):
            from core import candidate_tree
            workspace=candidate_tree.start(c,a["task"],a["revision"])
            if op=="develop":
                print(json.dumps(workspace,ensure_ascii=False))
                return
        if op=="owner-record":
            from core.quality_gate import record_owner
            record_owner(c,**a)
            return
        if op=="verify-log":
            from core.verification_log import read
            print(json.dumps(read(c,**a),ensure_ascii=False,indent=2))
            return
        if op=="service":
            print(json.dumps(service_desk.run(c,**a),ensure_ascii=False,indent=2))
            return
        if op=="handoff":
            from core.dispatch_plan import plan_work
            from mode_request import _unique_object
            a["request"]=json.loads(a["request"].read_text(),object_pairs_hook=_unique_object)
            result=plan_work(c,**a)
            if a.get("approve"):
                result["workspace"]=workspace
            print(json.dumps(result,ensure_ascii=False,indent=2))
            return
        if op in ("ask","advise","selfcheck","flow","squad","duty-advice"):
            from core.operations import PAYER
            PAYER.set(a.pop("payer",None))
        if op=="auto-flow":
            from core.operations import automate
            a["plan"]=Path(a["plan"]).read_text()
            print(json.dumps(automate(c,**a),ensure_ascii=False,indent=2))
            return
        if op in ("duty-advice","local-report","report-worker"):
            from core.assignment import consult
            from core.local_service import service,worker
            result={"duty-advice":consult,"local-report":service,"report-worker":worker}[op](c,**a)
            print(json.dumps(result,ensure_ascii=False,indent=2))
            return
        if op.startswith("pair-"):
            from core import paired
            fn={"pair-advise":paired.advise,"pair-report":paired.report,"pair-rate":paired.rate,
                "pair-reverse":paired.reverse,"pair-choice":paired.choice}[op]
            print(json.dumps(fn(c,**a),ensure_ascii=False,indent=2))
            return
        if op.startswith("asset-"):
            fn={"asset-sync":assets.sync,"asset-list":assets.listing,"asset-change":assets.change,
                "asset-register":assets.register,"asset-history":assets.history}[op]
            print(json.dumps(fn(c,**a),ensure_ascii=False,indent=2))
            return
        if op.startswith("memory-"):
            from core import memory
            action=op.removeprefix("memory-")
            if action=="id":
                action="reader_id"
            if action in ("put","search"):
                text=sys.stdin.read(8194)
                if len(text)>8192:
                    raise ValueError("输入过长")
                a["body" if action=="put" else "query"]=text.removesuffix("\n")
            if action in ("grant","revoke"):
                a["revoke"]=action=="revoke"
                action="share"
            print(json.dumps(getattr(memory,action)(c,**a),ensure_ascii=False,indent=2))
            return
        if op in ("model-audit","model-account"):
            from core import router
            result=(router.report if op=="model-audit" else router.restrict)(c,**a)
            print(json.dumps(result,ensure_ascii=False,indent=2))
            return
        if op.startswith("resource-"):
            from core import resources
            action=op.removeprefix("resource-")
            handler={"request":resources.request,"register":resources.register,"status":resources.sweep}.get(action)
            result=handler(c,**a) if handler else resources.change(c,action,**a)
            print(json.dumps(result,ensure_ascii=False,indent=2))
            return
        if op == "serve":
            with server(c,a["port"],readonly=a["readonly"],goal_task=a["goal_task"]) as http:
                print(f"http://127.0.0.1:{http.server_port}/", flush=True)
                http.serve_forever()
            return
        if op == "add":
            print(c.add(a["task"],Path(a["path"]).read_bytes().decode()))
            return
        if op == "note":
            c.update(**a)
            return
        if op=="office-guard":
            from core.sharing import configure
            a.pop("confirmed")
            result=configure(c,**a)
        elif op=="gpt-quota":
            from core.gpt_quota import refresh
            result=refresh(c,**a)
        elif op=="department-report":
            from core.department_report import report
            result=report(c)
        elif op=="balance-refresh":
            from balance_read import refresh
            result=refresh(c,**a)
        elif op in ("steward","quota-snapshot"):
            from core import steward
            if op=="quota-snapshot":
                result=steward.save(c,**a)
            else:
                with c.db() as db:
                    result=steward.snapshot(db)
        elif op=="coordination":
            result=coordination.switch(c,**a)
        elif op=="triage":
            with c.db() as db:
                result=coordination.assess(db,**a)
        elif op=="advise":
            result=coordination.advise(c,**a)
        elif op=="power":
            result=power.switch(c,**a)
        elif op in ("squad","flow"):
            a["plan"]=Path(a["plan"]).read_bytes().decode()
            from core import operations
            payer=operations.PAYER.get()
            with c.db() as db:
                auto=(op=="flow" and a["round_no"]==1 and payer and
                      a["field"] in ("backend","frontend","designer") and
                      a["task"] not in power.SPECIAL and a["task"]!="F99" and
                      operations.policy(db)[1])
            if auto:
                a.pop("round_no")
                operations.PAYER.set(None)
                result=operations.automate(c,payer=payer,**a)
            else:
                result=squads.dispatch(c,**a)
            if result.get("errors"):
                parser.error(json.dumps(result,ensure_ascii=False))
        elif op=="artifact":
            print(squads.artifact(c,**a),end="")
            return
        elif op in ("sign","mode","adopt","selfcheck"):
            if op=="adopt" and a.get("approve"):
                from core import candidate_tree,resources
                with c.db() as db:
                    _,task,rev=resources.identity(db)
                candidate_tree.start(c,task,rev)
            result=getattr(squads,op)(c,**a)
        elif op in ("project","mandate","suspend","verify","submit","decide","bind","context"):
            if op=="submit":
                a["require_queue"]=True
                if not a["routine"]:
                    a["quality"]=True
            result=getattr(governance,op)(c,**a)
            if op=="submit" and result and result.get("state")=="已集成":
                try:
                    from core.goal_relay import after_submit
                    follow=after_submit(c,a["task"])
                    if follow:
                        result["relay"]=follow
                except Exception as exc:
                    # Installation is already committed. Do not suggest resubmitting.
                    result["relay"]=dict(state="hold",reason=str(exc) if isinstance(exc,ValueError)
                                         else "接续异常，核对原号",next="查 goal relay --status，勿重交")
        else:
            result = getattr(c,op)(**a)
        if result is not None:
            if (op in ("ask","advise","duty-advice") and result.get("account")=="official"
                    and a.get("task") not in power.SPECIAL and a.get("task")!="F99"
                    and a.get("role") not in ("knowledge",)):
                from core.operations import department
                result["payer"]=department(a.get("role","coordinator"))
            print(json.dumps(result,ensure_ascii=False,indent=2))
    except (ValueError, OSError, sqlite3.Error) as err:
        parser.error(str(err))


if __name__ == "__main__":
    main()
