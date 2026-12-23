"""Explicit, read-only access to the official DeepSeek balance endpoint."""
import http.client
import json
import re
import time

import deepseek


class BalanceUnavailable(ValueError):
    """Transient failure of the read-only official balance request."""


def cny_fen(data):
    if type(data) is not dict or data.get("is_available") is not True:
        raise ValueError()
    infos = data.get("balance_infos")
    if type(infos) is not list or not infos:
        raise ValueError()
    seen = set()
    result = None
    for info in infos:
        if type(info) is not dict:
            raise ValueError()
        currency = info.get("currency")
        if type(currency) is not str or currency not in ("CNY", "USD") or currency in seen:
            raise ValueError()
        seen.add(currency)
        amount = info.get("total_balance")
        if type(amount) is not str or not re.fullmatch(r"[0-9]{1,12}(?:\.[0-9]{1,12})?", amount):
            raise ValueError()
        if currency == "CNY":
            whole, _, fraction = amount.partition(".")
            result = int(whole) * 100 + int((fraction + "00")[:2])
    if result is None:
        raise ValueError()
    return result


def refresh(company, reserve, held, ttl, confirmed=False, enforce=False):
    from core.steward import save
    if (confirmed is not True or type(ttl) is not int or not 1 <= ttl <= 86400
            or any(type(n) is not int or not 0 <= n < 2**53 for n in (reserve,held))):
        raise ValueError("须确认查询、保底分、其他占用分和有效秒数")
    observed=int(time.time())
    amount=query_fen(company)
    result=save(company,"official","balance","fen",amount,reserve,held,observed,observed+ttl,
                confirmed,enforce,source="官方查询")
    return dict(result,remaining_fen=amount,observed=observed)


def refresh_if_expired(company):
    with company.db() as db:
        row=db.execute("""SELECT * FROM quota_samples JOIN quota_windows USING(alias,period,unit,observed)
            WHERE alias='official' AND period='balance' AND unit='fen'
            ORDER BY observed DESC LIMIT 1""").fetchone()
        if not row or row["source"]!="官方查询":
            raise ValueError("缺少官方余额策略")
        if row["expires"]>time.time():
            return
    refresh(company,row["reserve"],row["held"],row["expires"]-row["observed"],
            confirmed=True,enforce=bool(row["enforce"]))


def query_fen(company):
    """Read the provider balance without changing dispatch limits."""
    from mode_request import _unique_object
    key=deepseek.credential(company.path.parent)
    conn=http.client.HTTPSConnection("api.deepseek.com",timeout=15)
    try:
        conn.request("GET","/user/balance",headers={"Authorization":"Bearer "+key})
        response=conn.getresponse()
        if response.status in (502,503,504):
            raise BalanceUnavailable("官方余额暂时不可用")
        if response.status!=200:
            raise ValueError()
        body=response.read(65537)
        if len(body)>65536:
            raise ValueError()
        amount=cny_fen(json.loads(body.decode("utf-8"),object_pairs_hook=_unique_object))
    except BalanceUnavailable:
        raise
    except (TimeoutError,ConnectionError,http.client.IncompleteRead):
        raise BalanceUnavailable("官方余额不可核实，未更新；请核对账号和币种") from None
    except (ValueError,OSError,http.client.HTTPException,RecursionError):
        raise ValueError("官方余额不可核实，未更新；请核对账号和币种") from None
    finally:
        conn.close()
    return amount
