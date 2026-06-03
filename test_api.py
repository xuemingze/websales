# -*- coding: utf-8 -*-
"""test_api.py — 登录并拉取 /api/profit 的最小验证脚本

账号密码不再硬编码在脚本中，每次运行时从 stdin 弹出输入。
"""
import sys
import urllib.request
import urllib.parse
import http.cookiejar
import json

URL = "http://127.0.0.1:5000"
MONTH = "2026-05"


def _prompt(label: str) -> str:
    sys.stdout.write(f"{label}: ")
    sys.stdout.flush()
    return input("").strip()


def main() -> None:
    username = _prompt("请输入登录账号")
    password = _prompt("请输入登录密码")

    # Cookie jar to store session
    jar = http.cookiejar.CookieJar()
    opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(jar))

    # Login
    login_data = urllib.parse.urlencode({
        "username": username,
        "password": password,
    }).encode()
    req = urllib.request.Request(f"{URL}/login", login_data)
    resp = opener.open(req)
    print("login status:", resp.status)

    # Get profit API
    profit_resp = opener.open(f"{URL}/api/profit?month={MONTH}")
    data = json.loads(profit_resp.read().decode())
    for k, v in data.items():
        print(f"  {k}: {v}")


if __name__ == "__main__":
    main()
