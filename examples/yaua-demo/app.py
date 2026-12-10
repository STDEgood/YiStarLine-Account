"""最小示例：一个页面 + 一个 .yaua 文件。

    cd examples/yaua-demo
    python app.py

然后打开 http://127.0.0.1:5200/ ，点「使用 YiStarLine 登录」。

这个文件只做三件事：起一个页面、调用 yaua.login()、把用户名显示出来。
身份信息全部来自同目录的 .yaua —— 代码里没有任何 app_id / 密钥。
"""
from __future__ import annotations

import html
import sys
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from urllib.parse import urlsplit

ROOT = Path(__file__).resolve()
sys.path.insert(0, str(ROOT.parents[2] / "integration"))

import yaua  # noqa: E402  （就是上面那个单文件库）

PORT = 5200
USER = {"name": ""}


class Handler(BaseHTTPRequestHandler):
    def do_GET(self) -> None:  # noqa: N802
        path = urlsplit(self.path).path
        if path == "/login":
            try:
                user = yaua.login()
                USER["name"] = user.get("display_name") or user.get("username") or ""
            except Exception as exc:  # noqa: BLE001
                self.reply(f"<h1>登录失败</h1><p>{html.escape(str(exc))}</p><p><a href='/'>返回</a></p>")
                return
            self.send_response(302)
            self.send_header("Location", "/")
            self.end_headers()
            return
        self.reply(self.page())

    def reply(self, body: str) -> None:
        data = body.encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def page(self) -> str:
        config = yaua.load()
        name = html.escape(str(config.get("name") or "示例产品"))
        if USER["name"]:
            who = f"<p>已登录：<b>{html.escape(USER['name'])}</b></p>"
        else:
            who = "<p><a href='/login' style='padding:10px 16px;background:#2563eb;color:#fff;border-radius:10px;text-decoration:none'>使用 YiStarLine 登录</a></p>"
        return (
            "<!doctype html><meta charset='utf-8'><title>" + name + "</title>"
            "<body style='font-family:-apple-system,Segoe UI,sans-serif;max-width:560px;margin:80px auto;line-height:1.7'>"
            f"<h1 style='margin:0 0 6px'>{name}</h1>"
            "<p style='color:#666;margin:0 0 24px'>这个示例没有写任何 app_id，身份来自同目录的 "
            "<code>.yaua</code>。</p>" + who +
            "</body>"
        )

    def log_message(self, *args) -> None:
        return


if __name__ == "__main__":
    print(f"{yaua.load().get('name', '示例')} 已启动：http://127.0.0.1:{PORT}/")
    HTTPServer(("127.0.0.1", PORT), Handler).serve_forever()
