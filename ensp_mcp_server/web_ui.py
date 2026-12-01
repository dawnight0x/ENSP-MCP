"""
Embedded HTTP server for runtime SSE and local UI pages.
"""

from __future__ import annotations

import http.server
import json
import logging
import queue
import socket
import threading
import webbrowser
from pathlib import Path
from urllib.parse import urlsplit

from .config import clear_registered_devices, collect_cleanup_device_names, registry_snapshot, remove_topology_devices, sync_topology_devices
from .console import disconnect_active_devices
from .runtime import publish, snapshot, subscribe
from .validation import validate_topology_payload

logger = logging.getLogger("ensp_mcp.web_ui")

PORT = 18080
ROOT_DIR = Path(__file__).resolve().parent.parent
TOPO_JSON = ROOT_DIR / "topology.json"

# 问题点 #1：静态文件白名单 —— HTTP 静态服务只允许下发 UI 所需的三个文件，
# 仓库根目录其余内容（devices.json / .git/ / Lib/ 等）一律 404，
# 防止明文凭据等敏感文件被下载、目录结构被列举。
_STATIC_FILES = frozenset({"/index.html", "/topo-viewer.css", "/topo-viewer.js"})

_server_lock = threading.Lock()
_server: http.server.ThreadingHTTPServer | None = None
_server_thread: threading.Thread | None = None


def _normalize_devices() -> list[dict[str, object]]:
    devices: list[dict[str, object]] = []
    # 问题点 #5：Web 线程遍历注册表时使用锁内快照，避免与 MCP 线程并发修改冲突
    for name, entry in registry_snapshot().items():
        if isinstance(entry, dict):
            port = int(entry.get("port", 23))
            username = entry.get("username", "")
            registry_source = str(entry.get("_source", "registry"))
        else:
            port = int(entry)
            username = ""
            registry_source = "legacy"
        devices.append(
            {
                "name": name,
                "port": port,
                "username": username,
                "host": "127.0.0.1",
                "source": "registry",
                "registrySource": registry_source,
            }
        )
    devices.sort(key=lambda item: str(item["name"]).lower())
    return devices


class UIRequestHandler(http.server.SimpleHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def __init__(self, *args, **kwargs):
        # 问题点 #1：directory 仍指向仓库根（静态文件实际所在位置），
        # 但 do_GET/do_HEAD 中有白名单门禁，未列名的路径不会交给基类处理。
        super().__init__(*args, directory=str(ROOT_DIR), **kwargs)

    def guess_type(self, path):
        guessed = super().guess_type(path)
        if guessed == "text/html":
            return "text/html; charset=utf-8"
        return guessed

    def handle(self):
        # 观察项 ③（日志降噪）：客户端在请求行到达前断开连接（关闭标签页、
        # 网络中断、进程退出）会触发 ConnectionResetError/ConnectionAbortedError/
        # 超时，socketserver 默认会打印完整 traceback。这类断连属正常现象，
        # 静默处理；真正的请求处理错误仍会正常抛出。
        try:
            super().handle()
        except (ConnectionError, socket.timeout):
            pass

    def _origin_allowed(self) -> bool:
        # 问题点 #2：Host/Origin 白名单 —— 仅接受指向本机回环地址（含实际
        # 绑定端口）的请求，阻断 DNS rebinding 与跨站读取 API 数据。
        port = self.server.server_address[1]
        allowed = {f"127.0.0.1:{port}", f"localhost:{port}"}
        host = (self.headers.get("Host") or "").strip().lower()
        if host not in allowed:
            return False
        origin = (self.headers.get("Origin") or "").strip().lower()
        if origin and urlsplit(origin).netloc not in allowed:
            return False
        return True

    def do_GET(self):
        if not self._origin_allowed():
            self.send_json(403, {"error": "request denied: host or origin not allowed"})
            return

        if self.path in {"", "/"}:
            self.send_response(302)
            self.send_header("Location", "/index.html")
            self.send_header("Content-Length", "0")
            self.end_headers()
            return

        if self.path == "/api/topology":
            if TOPO_JSON.exists():
                with TOPO_JSON.open("r", encoding="utf-8") as handle:
                    self.send_json(200, json.load(handle))
            else:
                self.send_json(404, {"error": "no topology loaded yet"})
            return

        if self.path == "/api/devices":
            self.send_json(200, {"devices": _normalize_devices()})
            return

        if self.path == "/api/runtime":
            self.send_json(200, snapshot())
            return

        if self.path == "/api/history":
            self.send_json(200, {"runs": snapshot().get("recent_requests", [])})
            return

        if self.path == "/api/runtime/stream":
            self._stream_runtime()
            return

        # 问题点 #1：静态文件白名单门禁（先剥离查询串；目录穿越等变体不在
        # 白名单内，一律 404），只有列名文件才交给基类下发。
        if urlsplit(self.path).path in _STATIC_FILES:
            super().do_GET()
            return

        self.send_json(404, {"error": "not found"})

    def do_HEAD(self):
        # 问题点 #1/#2：HEAD 与 GET 走同一道白名单与 Host 门禁，防止以 HEAD 绕过探测文件
        if not self._origin_allowed():
            self.send_json(403, {"error": "request denied: host or origin not allowed"})
            return
        if urlsplit(self.path).path in _STATIC_FILES:
            super().do_HEAD()
            return
        self.send_response(404)
        self.send_header("Content-Length", "0")
        self.end_headers()

    def do_POST(self):
        # 问题点 #2：POST 前置校验 —— Host/Origin 白名单 + 强制 application/json
        if not self._origin_allowed():
            self.send_json(403, {"error": "request denied: host or origin not allowed"})
            return
        content_type = self.headers.get("Content-Type", "").split(";")[0].strip().lower()
        if content_type != "application/json":
            self.send_json(415, {"error": "content-type must be application/json"})
            return

        if self.path == "/api/topology":
            length = int(self.headers.get("Content-Length", 0))
            body = self.rfile.read(length)
            try:
                data = json.loads(body)
                devices = validate_topology_payload(data)
                sync_summary = sync_topology_devices(devices, snapshot=(TOPO_JSON, data))
                publish(
                    "topology_synced",
                    text=f"Topology synced: {sync_summary['count']} devices ready",
                    payload={
                        "device_count": len(data.get("devices", [])),
                        "link_count": len(data.get("links", [])),
                        "registry_count": sync_summary["count"],
                        "created": sync_summary["created"],
                        "updated": sync_summary["updated"],
                        "skipped": sync_summary["skipped"],
                    },
                    extra={"status": "done"},
                )
                self.send_json(200, {"ok": True, "path": str(TOPO_JSON), "registry": sync_summary})
                logger.info(
                    "topology.json saved (%s devices, %s links)",
                    len(data.get("devices", [])),
                    len(data.get("links", [])),
                )
            except ValueError as exc:
                self.send_json(400, {"ok": False, "error": str(exc)})
            except Exception as exc:
                self.send_json(500, {"ok": False, "error": str(exc)})
            return

        if self.path == "/api/topology/clear":
            try:
                payload: dict[str, object] = {}
                if TOPO_JSON.exists():
                    with TOPO_JSON.open("r", encoding="utf-8") as handle:
                        payload = json.load(handle)
                    TOPO_JSON.unlink()

                payload_devices = payload.get("devices", []) if isinstance(payload, dict) else []
                topology_targets = collect_cleanup_device_names(payload_devices)
                registry_targets = list(registry_snapshot())  # 问题点 #5：锁内快照
                cleanup_targets = sorted({*topology_targets, *registry_targets})
                disconnect_summary = disconnect_active_devices(cleanup_targets)
                removed = remove_topology_devices(payload_devices)
                registry_removed = clear_registered_devices()
                removed_total = removed["count"] + registry_removed["count"]
                # 问题点 #3：文案如实描述 —— clear_registered_devices() 最终会清空
                # 全部注册项（含手动注册与 remove_topology_devices 刚恢复的条目），
                # 不再输出误导性的 "restored N preserved entries"。
                publish(
                    "topology_cleared",
                    text=(
                        f"Topology cleared: disconnected {disconnect_summary['count']} active consoles, "
                        f"removed all {removed_total} registered devices (including manually registered)"
                    ),
                    payload={
                        "topology_cleanup": removed,
                        "registry_cleanup": registry_removed,
                        "count": removed_total,
                    },
                    extra={"status": "done"},
                )
                self.send_json(
                    200,
                    {
                        "ok": True,
                        "registry": {
                            "topology_cleanup": removed,
                            "registry_cleanup": registry_removed,
                            "count": removed_total,
                        },
                        "connections": disconnect_summary,
                    },
                )
                logger.info("topology.json cleared (%s registry entries removed, registry now empty)", removed_total)
            except Exception as exc:
                self.send_json(500, {"ok": False, "error": str(exc)})
            return

        self.send_json(404, {"error": "not found"})

    def _stream_runtime(self):
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream; charset=utf-8")
        self.send_header("Cache-Control", "no-cache, no-transform")
        self.send_header("Connection", "keep-alive")
        # 问题点 #2：移除 Access-Control-Allow-Origin:*（页面与本服务同源加载，
        # 无需放开跨域；保留该头只会帮助恶意页面跨站读取 SSE 数据）
        self.end_headers()
        self.wfile.write(b": connected\n\n")
        self.wfile.flush()

        with subscribe() as events:
            while True:
                try:
                    event = events.get(timeout=15)
                    payload = json.dumps(event, ensure_ascii=False)
                    body = f"id: {event['id']}\ndata: {payload}\n\n".encode("utf-8")
                    self.wfile.write(body)
                    self.wfile.flush()
                except queue.Empty:
                    try:
                        self.wfile.write(b": ping\n\n")
                        self.wfile.flush()
                    except (BrokenPipeError, ConnectionResetError, OSError):
                        break
                except (BrokenPipeError, ConnectionResetError, OSError):
                    break

    def send_json(self, code, obj):
        body = json.dumps(obj, ensure_ascii=False).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        # 问题点 #2：不再返回 ACAO:*（同源页面无需跨域授权）
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, fmt, *args):
        first = args[0] if args else ""
        if isinstance(first, str) and "/api/" in first:
            return
        super().log_message(fmt, *args)


def start_ui_server(port: int = PORT, open_browser: bool = False) -> str | None:
    global _server, _server_thread
    with _server_lock:
        if _server is not None:
            url = f"http://127.0.0.1:{_server.server_port}"
            if open_browser:
                webbrowser.open(f"{url}/index.html")
            return url

        try:
            _server = http.server.ThreadingHTTPServer(("127.0.0.1", port), UIRequestHandler)
        except OSError:
            logger.exception("Unable to start embedded UI server on 127.0.0.1:%s", port)
            return None

        _server.daemon_threads = True
        url = f"http://127.0.0.1:{port}"

        def _serve() -> None:
            assert _server is not None
            logger.info("Embedded UI server running at %s", url)
            _server.serve_forever()

        _server_thread = threading.Thread(target=_serve, name="ensp-ui-server", daemon=True)
        _server_thread.start()

    if open_browser:
        webbrowser.open(f"{url}/index.html")
    return url
