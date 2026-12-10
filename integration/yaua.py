"""yaua.py — 一个文件接入 YiStarLine Account（YAUA）。

用法：把 `.yaua` 放到项目根目录，然后

    import yaua

    user = yaua.login()        # 第一次：打开浏览器授权；之后直接返回
    print(user["display_name"])

`.yaua` 就是一个 JSON 文件，记录这个项目是谁、用什么身份登录：

    {
      "name": "YiStarLine Notes",
      "code": "YLP-7K2M-9QRT-4WXZ",
      "redirect": "http://127.0.0.1:{port}/sso/callback",
      "scopes": ["profile"]
    }

- `code` 是应用码（开发者页每个应用都有），第一次授权不需要预先登记；
- 也可以用 `app_id` + `secret`（应用已在异机登记过时更省事）；
- `redirect` 里的 `{port}` 会自动替换成本地回调服务实际使用的端口。

登录结果会缓存在同目录的 `.yaua.cache`（含访问令牌，建议加入 .gitignore）。

命令行：

    python yaua.py init          # 生成一个 .yaua 模板
    python yaua.py status        # 检查服务与配置
    python yaua.py login         # 交互式登录并打印用户
"""
from __future__ import annotations

import json
import os
import secrets
import sys
import threading
import time
import urllib.error
import urllib.request
import webbrowser
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from socketserver import TCPServer
from urllib.parse import parse_qs, urlencode, urlsplit

FILE_NAME = ".yaua"
CACHE_NAME = ".yaua.cache"
PORTS = list(range(8600, 8630))
TEMPLATE = {
    "name": "你的产品名",
    "code": "YLP-XXXX-XXXX-XXXX",
    "redirect": "http://127.0.0.1:{port}/sso/callback",
    "scopes": ["profile"],
}


# ---------------------------------------------------------------- 文件
def find(start: str | Path | None = None) -> Path | None:
    """从当前目录（或给定目录）逐级向上查找 .yaua。"""
    here = Path(start or os.getcwd()).resolve()
    for folder in [here, *here.parents]:
        candidate = folder / FILE_NAME
        if candidate.is_file():
            return candidate
    # 兼容：脚本所在目录
    script_dir = Path(sys.argv[0]).resolve().parent
    candidate = script_dir / FILE_NAME
    return candidate if candidate.is_file() else None


def load(path: str | Path | None = None) -> dict:
    """读取 .yaua；找不到时抛出 FileNotFoundError。"""
    file = Path(path) if path else find()
    if not file or not file.is_file():
        raise FileNotFoundError(f"找不到 {FILE_NAME}，请先在项目根目录运行 `python yaua.py init`")
    data = json.loads(file.read_text(encoding="utf-8"))
    data.setdefault("redirect", f"http://127.0.0.1:{{port}}/sso/callback")
    data.setdefault("scopes", ["profile"])
    data["_path"] = str(file)
    return data


def init(path: str | Path = FILE_NAME, force: bool = False) -> Path:
    file = Path(path)
    if file.exists() and not force:
        return file
    file.write_text(json.dumps(TEMPLATE, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return file


def cache_file(config: dict) -> Path:
    return Path(config["_path"]).with_name(CACHE_NAME)


def save_cache(config: dict, payload: dict) -> None:
    payload = dict(payload)
    payload["saved_at"] = int(time.time())
    cache_file(config).write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")


def read_cache(config: dict) -> dict | None:
    file = cache_file(config)
    if not file.is_file():
        return None
    try:
        return json.loads(file.read_text(encoding="utf-8"))
    except ValueError:
        return None


# ---------------------------------------------------------------- 服务
def discover(timeout: float = 0.5) -> str:
    for port in PORTS:
        base = f"http://127.0.0.1:{port}"
        try:
            with urllib.request.urlopen(base + "/api/v1/health", timeout=timeout) as resp:
                if json.loads(resp.read().decode("utf-8")).get("app") == "YiStarLine Account":
                    return base
        except (OSError, ValueError, urllib.error.URLError):
            continue
    return f"http://127.0.0.1:{PORTS[0]}"


def _post(url: str, payload: dict) -> dict:
    body = json.dumps(payload).encode("utf-8")
    request = urllib.request.Request(url, data=body, method="POST")
    request.add_header("Content-Type", "application/json")
    try:
        with urllib.request.urlopen(request, timeout=10) as resp:
            return json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        raw = exc.read().decode("utf-8", "replace")
        try:
            error = json.loads(raw).get("error", {})
        except ValueError:
            error = {}
        raise RuntimeError(error.get("message") or f"HTTP {exc.code}") from None


# ---------------------------------------------------------------- 登录
def _callback_server(path: str, port: int = 0):
    captured: dict = {}
    done = threading.Event()
    page = (
        "<!doctype html><meta charset='utf-8'><title>登录成功</title>"
        "<body style='font-family:-apple-system,Segoe UI,sans-serif;display:grid;place-items:center;"
        "height:100vh;margin:0;color:#111'><div style='text-align:center'>"
        "<h2 style='margin:0 0 8px'>登录成功</h2>"
        "<p style='color:#666;margin:0'>可以关闭此窗口，回到应用继续。</p></div>"
    ).encode("utf-8")

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self) -> None:  # noqa: N802
            parts = urlsplit(self.path)
            if parts.path != path:
                self.send_response(404)
                self.end_headers()
                return
            query = parse_qs(parts.query)
            captured.update(
                ticket=(query.get("ticket") or [""])[0],
                state=(query.get("state") or [""])[0],
                error=(query.get("error") or [""])[0],
            )
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(page)))
            self.end_headers()
            self.wfile.write(page)
            done.set()

        def log_message(self, *args) -> None:
            return

    class Server(TCPServer):
        allow_reuse_address = True

    return Server(("127.0.0.1", port), Handler), captured, done


def login(open_browser: bool = True, timeout: float = 180.0, config: dict | None = None,
          base_url: str = "") -> dict:
    """完整登录：起本地回调 → 打开浏览器 → 等回调 → 兑换 → 写缓存，返回 user。"""
    config = config or load()
    base = (base_url or config.get("base") or discover()).rstrip("/")
    redirect_template = config.get("redirect") or "http://127.0.0.1:{port}/sso/callback"
    callback_path = urlsplit(redirect_template).path or "/sso/callback"
    fixed_port = 0
    if "{port}" not in redirect_template:
        fixed_port = urlsplit(redirect_template).port or 0

    server, captured, done = _callback_server(callback_path, fixed_port)
    port = server.server_address[1]
    redirect = redirect_template.replace("{port}", str(port))
    state = secrets.token_hex(8)

    if config.get("app_id"):
        query = {"app_id": config["app_id"]}
    else:
        query = {"code": config.get("code", "")}
    query.update({"redirect_uri": redirect, "state": state, "popup": "1", "name": config.get("name", "")})
    url = f"{base}/sso/authorize?{urlencode(query)}"

    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        if open_browser:
            webbrowser.open(url)
        if not done.wait(timeout):
            raise TimeoutError("等待浏览器授权超时")
    finally:
        server.shutdown()
        server.server_close()

    if captured.get("error"):
        raise RuntimeError("授权未完成：" + captured["error"])

    if config.get("app_id"):
        payload = {"app_id": config["app_id"], "ticket": captured["ticket"]}
        if config.get("secret"):
            payload["app_secret"] = config["secret"]
    else:
        payload = {"client_id": config.get("code", ""), "ticket": captured["ticket"]}

    info = _post(base + "/api/v1/ticket/redeem", payload)
    user = info.get("user", {})
    save_cache(config, {"user": user, "access_token": info.get("access_token", ""), "base_url": base})
    return user


def whoami() -> dict | None:
    """返回缓存里的用户（不上网）；没有登录过则为 None。"""
    try:
        config = load()
    except FileNotFoundError:
        return None
    cache = read_cache(config)
    return (cache or {}).get("user") or None


def status() -> dict:
    config = load()
    base = config.get("base") or discover()
    try:
        with urllib.request.urlopen(base + "/api/v1/health", timeout=2) as resp:
            health = json.loads(resp.read().decode("utf-8"))
    except (OSError, ValueError):
        health = {}
    return {
        "file": config["_path"],
        "name": config.get("name", ""),
        "mode": "app_id" if config.get("app_id") else "app_code",
        "code": config.get("code", ""),
        "service": health.get("app", "未运行"),
        "version": health.get("version", ""),
        "base_url": base,
        "logged_in": bool(whoami()),
    }


def main(argv: list[str]) -> int:
    command = argv[1] if len(argv) > 1 else "status"
    if command == "init":
        file = init(force="--force" in argv)
        print(f"已生成 {file}，把 code 改成你的应用码即可")
        return 0
    if command == "status":
        info = status()
        print(f"配置文件 : {info['file']}")
        print(f"产品名称 : {info['name']}")
        print(f"接入方式 : {info['mode']} ({info['code']})")
        print(f"本机服务 : {info['service']} {info['version']}".rstrip())
        print(f"服务地址 : {info['base_url']}")
        print("登录状态 : " + ("已登录" if info["logged_in"] else "未登录"))
        return 0
    if command == "login":
        user = login()
        print("登录成功：" + (user.get("display_name") or user.get("username") or ""))
        return 0
    print("用法：python yaua.py [init|status|login]")
    return 1


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
