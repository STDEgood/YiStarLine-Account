"""局域网设备发现与同步（可选功能，默认关闭）。

设计要点：
- 只同步「应用注册信息」这类不含密钥的元数据，绝不同步密码哈希、secret.key、恢复码与令牌。
- 配对采用一次性 6 位配对码换取长期同步令牌，令牌只保存在双方本机。
- 发现使用 UDP 广播（端口 8612），同步走普通 HTTP（同一端口）。
"""
from __future__ import annotations

import json
import secrets
import socket
import threading
import time
import urllib.error
import urllib.request

from . import config, security

BEACON_PORT = 8612
BEACON_MAGIC = "YAUA-LAN-1"
PAIR_TTL = 600


class SyncEngine:
    def __init__(self, store: "object", base_url_provider):
        self.store = store
        self._base_url = base_url_provider
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self._peers: dict[str, dict] = {}
        self._lock = threading.Lock()

    # ------------------------------------------------------------------ 身份
    def device_id(self) -> str:
        did = self.store.meta_get("sync_did", "")
        if not did:
            did = "ydv_" + security.new_secret(10).replace("-", "").replace("_", "")[:12]
            self.store.meta_set("sync_did", did)
        return did

    def device_name(self) -> str:
        return self.store.meta_get("sync_name", "") or socket.gethostname()

    def set_device_name(self, name: str) -> None:
        self.store.meta_set("sync_name", (name or "").strip()[:40])

    # ------------------------------------------------------------------ 配对码
    def pairing_code(self) -> str:
        code = self.store.meta_get("sync_pair_code", "")
        issued = int(self.store.meta_get("sync_pair_ts", "0") or 0)
        if not code or time.time() - issued > PAIR_TTL:
            code = f"{int.from_bytes(secrets.token_bytes(4), 'big') % 1000000:06d}"
            self.store.meta_set("sync_pair_code", code)
            self.store.meta_set("sync_pair_ts", str(int(time.time())))
        return code

    def verify_pair_code(self, code: str) -> bool:
        issued = int(self.store.meta_get("sync_pair_ts", "0") or 0)
        if time.time() - issued > PAIR_TTL:
            return False
        return str(code).strip() == self.store.meta_get("sync_pair_code", "")

    def consume_pair_code(self) -> None:
        self.store.meta_set("sync_pair_code", "")
        self.store.meta_set("sync_pair_ts", "0")

    # ------------------------------------------------------------------ 对端
    def add_peer(self, peer: dict) -> None:
        host = (peer.get("host") or "").strip()
        port = int(peer.get("port") or config.DEFAULT_PORT)
        if not host:
            raise ValueError("缺少主机地址")
        token = security.new_secret(24)
        self.store.upsert_sync_peer(host, port, peer.get("did", ""), peer.get("name", ""), token)
        with self._lock:
            self._peers[f"{host}:{port}"] = {
                "host": host, "port": port, "did": peer.get("did", ""),
                "name": peer.get("name", ""), "token": token,
            }

    def peers(self) -> list[dict]:
        return self.store.list_sync_peers()

    def load_peers(self) -> None:
        rows = self.store.list_sync_peers()
        with self._lock:
            self._peers = {
                f"{row['host']}:{row['port']}": {
                    "host": row["host"], "port": row["port"], "did": row["did"],
                    "name": row["name"], "token": row["token"],
                }
                for row in rows
            }

    # ------------------------------------------------------------------ 数据
    def snapshot(self) -> dict:
        apps = []
        for app in self.store.list_apps():
            if app.get("is_demo"):
                continue
            apps.append({
                "app_id": app["app_id"],
                "name": app["name"],
                "description": app.get("description") or "",
                "redirect_uris": app.get("redirect_uris") or [],
                "scopes": app.get("scopes") or [],
                "public_code": app.get("public_code") or "",
                "publisher": app.get("publisher_name") or "",
                "allowed_regions": app.get("allowed_regions") or "",
                "protect": {
                    "verified": bool(app.get("verified_at")),
                    "level": app.get("verify_level") or "",
                    "certificate_id": app.get("certificate_id") or "",
                },
            })
        return {
            "did": self.device_id(),
            "name": self.device_name(),
            "version": config.APP_VERSION,
            "taken_at": int(time.time()),
            "apps": apps,
        }

    def merge(self, payload: dict) -> dict:
        """把对端的应用元数据合并进来：只新增或更新，不删除本地应用，不同步任何密钥。"""
        added = updated = 0
        for item in payload.get("apps") or []:
            app_id = (item.get("app_id") or "").strip()
            if not app_id:
                continue
            local = self.store.get_app(app_id)
            if local is None:
                self.store.import_app_metadata(item)
                added += 1
            else:
                if self.store.refresh_app_metadata(app_id, item):
                    updated += 1
        return {"added": added, "updated": updated}

    # ------------------------------------------------------------------ HTTP
    @staticmethod
    def _request(url: str, token: str, payload: dict | None = None, timeout: float = 4.0) -> dict:
        data = json.dumps(payload).encode("utf-8") if payload is not None else None
        req = urllib.request.Request(
            url, data=data, method="POST" if data is not None else "GET",
            headers={
                "Content-Type": "application/json",
                "X-YAUA-Sync": token,
                "X-YL-Client": "yistarline-account",
            },
        )
        try:
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                return json.loads(resp.read().decode("utf-8"))
        except urllib.error.HTTPError as exc:
            raise RuntimeError(f"HTTP {exc.code}") from exc
        except (urllib.error.URLError, socket.timeout) as exc:
            raise RuntimeError(f"无法连接：{exc}") from exc

    def sync_peer(self, host: str, port: int, token: str) -> dict:
        base = f"http://{host}:{port}"
        remote = self._request(f"{base}/api/sync/snapshot", token)
        result = self.merge(remote)
        mine = self.snapshot()
        pushed = self._request(f"{base}/api/sync/merge", token, {"apps": mine["apps"]})
        return {
            "peer": remote.get("name") or host,
            "pulled_apps": len(remote.get("apps") or []),
            "pushed_apps": int(pushed.get("added", 0)) + int(pushed.get("updated", 0)),
            "added": result["added"],
            "updated": result["updated"],
        }

    def sync_all(self) -> list[dict]:
        self.load_peers()
        results = []
        with self._lock:
            peers = list(self._peers.values())
        for peer in peers:
            try:
                result = self.sync_peer(peer["host"], peer["port"], peer["token"])
                self.store.touch_sync_peer(peer["host"], peer["port"], ok=True)
                result.update({"host": peer["host"], "port": peer["port"], "ok": True})
            except Exception as exc:  # noqa: BLE001
                self.store.touch_sync_peer(peer["host"], peer["port"], ok=False, error=str(exc))
                result = {"host": peer["host"], "port": peer["port"], "ok": False, "error": str(exc)}
            results.append(result)
        return results

    def pair(self, host: str, port: int, code: str) -> dict:
        base = f"http://{host}:{port}"
        reply = self._request(f"{base}/api/sync/pair", "", {
            "code": code,
            "did": self.device_id(),
            "name": self.device_name(),
            "port": self._current_port(),
        })
        token = reply.get("token") or ""
        if not token:
            raise RuntimeError("对端没有返回同步令牌")
        self.add_peer({"host": host, "port": port, "did": reply.get("did", ""), "name": reply.get("name", "")})
        self.store.set_sync_peer_token(host, port, token)
        with self._lock:
            key = f"{host}:{port}"
            if key in self._peers:
                self._peers[key]["token"] = token
        return {"ok": True, "peer": reply.get("name") or host}

    # ------------------------------------------------------------------ 发现
    def start(self) -> None:
        if self._thread and self._thread.is_alive():
            return
        self._stop.clear()
        self._thread = threading.Thread(target=self._beacon_loop, name="yaua-beacon", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()

    def _beacon_loop(self) -> None:
        sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        try:
            sock.bind(("", BEACON_PORT))
        except OSError:
            sock.close()
            return
        sock.settimeout(1.0)
        last_send = 0.0
        while not self._stop.is_set():
            now = time.time()
            if now - last_send > 3:
                payload = json.dumps({
                    "magic": BEACON_MAGIC,
                    "did": self.device_id(),
                    "name": self.device_name(),
                    "port": self._current_port(),
                }).encode("utf-8")
                try:
                    sock.sendto(payload, ("255.255.255.255", BEACON_PORT))
                except OSError:
                    pass
                last_send = now
            try:
                data, addr = sock.recvfrom(2048)
            except socket.timeout:
                continue
            except OSError:
                break
            try:
                info = json.loads(data.decode("utf-8"))
            except (UnicodeDecodeError, json.JSONDecodeError):
                continue
            if info.get("magic") != BEACON_MAGIC or info.get("did") == self.device_id():
                continue
            with self._lock:
                self._peers[f"{addr[0]}:{info.get('port')}"] = {
                    "host": addr[0], "port": int(info.get("port") or config.DEFAULT_PORT),
                    "did": info.get("did", ""), "name": info.get("name", ""), "token": "",
                }
        sock.close()

    def _current_port(self) -> int:
        try:
            return int((self._base_url() or "").rsplit(":", 1)[-1])
        except (TypeError, ValueError):
            return config.DEFAULT_PORT

    def discovered(self) -> list[dict]:
        with self._lock:
            return [
                {"host": p["host"], "port": p["port"], "did": p.get("did", ""), "name": p.get("name", "")}
                for p in self._peers.values() if not p.get("token")
            ]
