"""Project live checks onto immutable local receipts. Only the notifier writes."""
from contextlib import closing
import json
import sqlite3

from economy import digest

KIND = "鱼小小 · 待核对"
LIMIT = "原有限次委托已用完，请核对范围"
EXPIRED = "岗位授权已过期，请确认是否继续"
CW = "Codex 重置监控异常，公告可能漏报，请核对追踪源"


def category(item):
    reason = item["reason"]
    if (reason.startswith("GPT ") and "准备切换至" in reason) or reason.startswith("DeepSeek 派工额度待刷新"):
        return "普通通知"
    if reason in (EXPIRED,LIMIT) or any(t in reason for t in ("需你决定","请确认分工","日预算不足","请所有者决定")):
        return "需我决定"
    return "系统异常"


def issue(item):
    # A delivery key must never be used as a renewal/approval token.
    reason = item["reason"]
    if reason.startswith("DeepSeek 预警触发时余额"):
        return item["id"]  # the account watcher knows the actual recovery cycle
    if "日预算不足" in reason:
        reason=reason.split("日预算不足")[0]+"日预算不足"
    return digest(json.dumps([item.get("task"),reason]))


def classify(items):
    # Prefer the latest operation, keeping original request IDs in FishCore.
    unique={issue(item):item for item in items}
    for item in unique.values():
        item["category"]=category(item)
    return sorted(unique.values(),key=lambda item:("需我决定","系统异常","普通通知").index(item["category"]))


def display(company,snapshot,path=None):
    return snapshot
