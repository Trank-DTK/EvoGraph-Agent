"""Launch a local workstation. Only an explicit foreground session may enable review."""
import argparse
import secrets
import socket
import webbrowser
from threading import Thread
from time import sleep

import httpx
import uvicorn

from .server import create_app

HOST, PORT = "127.0.0.1", 8787
URL = f"http://{HOST}:{PORT}/"


def existing():
    try:
        with socket.create_connection((HOST, PORT), timeout=0.5):
            pass
    except OSError:
        return False
    try:
        with httpx.Client(trust_env=False, timeout=5) as client:
            status = client.get(URL + "api/status", headers={"X-EvoGraph": "sandbox"})
            return status.raise_for_status().json()["workbench"] is True
    except (httpx.HTTPError, ValueError, KeyError, TypeError):
        raise SystemExit("端口 8787 已被占用，请确认原服务。") from None


def open_ready(server):
    for _ in range(150):
        if server.started:
            webbrowser.open(URL)
            return
        sleep(0.1)


def main():
    parser = argparse.ArgumentParser(description="EvoGraph Windows 本地工作台")
    parser.add_argument("--review", action="store_true", help="在控制台生成本次启动的人工审核口令")
    parser.add_argument("--open", action="store_true", help="就绪后打开浏览器")
    args = parser.parse_args()
    if existing():
        if args.review:
            raise SystemExit("请先关闭已运行的工作台。")
        if args.open:
            webbrowser.open(URL)
        print("工作台已在运行", URL)
        return
    token = secrets.token_urlsafe(24) if args.review else None
    if token:
        print("本次人工审核口令（仅限本机审核人使用）", token, flush=True)
    config = uvicorn.Config(create_app(review_token=token), host=HOST, port=PORT,
                            proxy_headers=False, access_log=False)
    server = uvicorn.Server(config)
    if args.open:
        Thread(target=open_ready, args=(server,), daemon=True).start()
    server.run()


if __name__ == "__main__":
    main()
