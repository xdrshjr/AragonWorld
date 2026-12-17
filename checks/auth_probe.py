"""认证/取票耗时探针：连续多轮请求并输出分段统计与 Server-Timing。"""

import argparse
import math
import os
import secrets
import statistics
import time

import httpx

DEFAULT_URL = os.getenv("BAY_PROBE_URL", "http://127.0.0.1:8000")


def parse_timing(header):
    """把 Server-Timing 响应头解析为 {分段名: 毫秒}。"""
    result = {}
    for entry in (header or "").split(","):
        name, _, rest = entry.strip().partition(";")
        for item in rest.split(";"):
            key, _, value = item.partition("=")
            if key.strip() == "dur" and value:
                try:
                    result[name.strip()] = float(value)
                except ValueError:
                    pass
    return result


def timed(client, method, path, **kwargs):
    """发一次请求，返回 (耗时ms, 状态码, Server-Timing 分段)。"""
    started = time.perf_counter()
    response = client.request(method, path, **kwargs)
    elapsed = round((time.perf_counter() - started) * 1000, 1)
    timing = parse_timing(response.headers.get("Server-Timing", ""))
    return elapsed, response.status_code, timing


def summarize(rows):
    """计算 min/median/p95/max（毫秒）。"""
    values = sorted(row["ms"] for row in rows)
    if not values:
        return {}
    p95_index = max(0, math.ceil(0.95 * len(values)) - 1)
    return {
        "count": len(values),
        "min": values[0],
        "median": round(statistics.median(values), 1),
        "p95": values[p95_index],
        "max": values[-1],
    }


def run_rounds(rounds, request):
    """收集 rounds 次 request(index) 的结果。"""
    rows = []
    for index in range(rounds):
        elapsed, status, timing = request(index)
        rows.append(
            {
                "round": index + 1,
                "ms": elapsed,
                "status": status,
                "timing": timing,
            }
        )
    return rows


def client_for(base, **extra):
    """构造不读系统代理的 httpx 客户端。"""
    return httpx.Client(base_url=base, trust_env=False, **extra)


def new_creds():
    """生成一对合法的随机测试凭据。"""
    return {
        "username": "probe_" + secrets.token_hex(4),
        "password": secrets.token_hex(8),
    }


def make_account(base):
    """注册一个临时账号并返回其凭据。"""
    creds = new_creds()
    with client_for(base) as client:
        response = client.post("/api/auth/register", json=creds)
        response.raise_for_status()
    return creds


def probe_register(base, rounds):
    """测量 /api/auth/register 新账号注册。"""
    with client_for(base) as client:

        def request(index):
            return timed(
                client,
                "POST",
                "/api/auth/register",
                json=new_creds(),
            )

        return run_rounds(rounds, request)


def probe_login(base, rounds, creds, password=None):
    """测量 /api/auth/login（正确密码或指定错误密码）。"""
    with client_for(base) as client:

        def request(index):
            payload = {
                "username": creds["username"],
                "password": password if password is not None else creds["password"],
            }
            return timed(client, "POST", "/api/auth/login", json=payload)

        return run_rounds(rounds, request)


def probe_unknown(base, rounds):
    """测量不存在用户名的登录耗时。"""
    with client_for(base) as client:

        def request(index):
            return timed(
                client,
                "POST",
                "/api/auth/login",
                json=new_creds(),
            )

        return run_rounds(rounds, request)


def probe_disabled(base, rounds):
    """测量停用账号登录；无管理员凭据时返回 (None, 说明)。"""
    admin_user = os.getenv("BAY_PROBE_ADMIN_USER")
    admin_password = os.getenv("BAY_PROBE_ADMIN_PASSWORD")
    if not admin_user or not admin_password:
        return None, "skip: BAY_PROBE_ADMIN_USER/PASSWORD not set"
    creds = make_account(base)
    with client_for(base, headers={"X-Bay-Client": "admin"}) as admin:
        response = admin.post(
            "/api/auth/login",
            json={"username": admin_user, "password": admin_password},
        )
        if response.status_code != 200:
            return None, "skip: admin login returned %d" % response.status_code
        overview = admin.get("/api/admin/overview").json()
        account = next(
            row
            for row in overview["accounts"]
            if row["username"] == creds["username"]
        )
        changed = admin.put(
            "/api/admin/accounts/" + account["id"], json={"disabled": True}
        )
        changed.raise_for_status()
    return probe_login(base, rounds, creds), None


def probe_tickets(base, rounds):
    """测量登录后 POST /api/tickets 取票。"""
    creds = new_creds()
    with client_for(base) as client:
        registered = client.post("/api/auth/register", json=creds)
        registered.raise_for_status()

        def request(index):
            return timed(client, "POST", "/api/tickets", json={"kind": "player"})

        return run_rounds(rounds, request)


def print_report(name, rows):
    """打印单类请求的统计与每轮 Server-Timing。"""
    stats = summarize(rows)
    print("\n== %s (%d rounds) ==" % (name, stats["count"]))
    print(
        "min {min}  median {median}  p95 {p95}  max {max}  ms".format(**stats)
    )
    for row in rows:
        timing = " ".join(
            "%s;dur=%g" % (key, value) for key, value in row["timing"].items()
        )
        print(
            "  #%-2d %8.1f ms  status %s  %s"
            % (row["round"], row["ms"], row["status"], timing)
        )


def main():
    parser = argparse.ArgumentParser(description="认证/取票耗时探针")
    parser.add_argument("--url", default=DEFAULT_URL)
    parser.add_argument("--rounds", type=int, default=10)
    args = parser.parse_args()
    base = args.url.rstrip("/")
    rounds = max(1, args.rounds)
    creds = make_account(base)
    report = {
        "register": probe_register(base, rounds),
        "login_correct": probe_login(base, rounds, creds),
        "login_wrong": probe_login(base, rounds, creds, secrets.token_hex(8)),
        "unknown_user": probe_unknown(base, rounds),
    }
    disabled_rows, note = probe_disabled(base, rounds)
    if disabled_rows is None:
        print("disabled: " + note)
    else:
        report["disabled"] = disabled_rows
    report["tickets"] = probe_tickets(base, rounds)
    for name, rows in report.items():
        print_report(name, rows)
    print("\n注：app;dur 为服务端总耗时，客户端总耗时与它的差值即网关+网络。")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
