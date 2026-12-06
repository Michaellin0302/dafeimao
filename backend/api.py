"""本地 HTTP API：主界面 / 桌宠 / 提醒窗 / Edge fallback 共用的唯一入口。

设计约束（见 05_ARCHITECTURE.md）：
- 只绑定 127.0.0.1，随机端口；每次启动生成一次性 token，前端从 URL 片段里取，
  其它网页拿不到 token，也就调不了接口。
- 所有写操作串行（一把锁），Store 是唯一写者，不做双进程同时写 JSON。
- 静态资源只从 v2_ui / assets 目录读，路径穿越直接被拒。
- 这一层不依赖 webview / tkinter，方便单独测试和「浏览器里预览」。
"""
from __future__ import annotations

import json
import mimetypes
import os
import secrets
import threading
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Dict, Optional, Tuple
from urllib.parse import parse_qs, unquote, urlparse

from backend.actions import ActionError, Actions

UI_DIR = Path(__file__).resolve().parent.parent / "v2_ui"
ASSET_DIRS = [
    Path(__file__).resolve().parent.parent / "assets",
    Path(__file__).resolve().parent.parent / "features" / "assets",
]

API_PREFIX = "/api/"


class LocalApiServer:
    def __init__(self, actions: Actions, host: str = "127.0.0.1", port: int = 0, host_api=None):
        self.actions = actions
        self.token = secrets.token_urlsafe(24)
        self.lock = threading.Lock()
        self._server: Optional[ThreadingHTTPServer] = None
        self._thread: Optional[threading.Thread] = None
        self.host = host
        self.requested_port = port
        self.port = 0
        # 宿主能力（唤起主窗口 / 退出程序）；由 app_v2 在窗口建好后注入
        self.host_api = host_api
        self.on_quit = lambda: None

    # ------------------------------------------------------------ 生命周期
    def start(self) -> str:
        handler_factory = _make_handler(self)
        self._server = ThreadingHTTPServer((self.host, self.requested_port), handler_factory)
        self._server.daemon_threads = True
        self.port = self._server.server_address[1]
        self._thread = threading.Thread(target=self._server.serve_forever, name="dafeimao-http", daemon=True)
        self._thread.start()
        return self.origin()

    def origin(self) -> str:
        return f"http://{self.host}:{self.port}"

    def stop(self):
        if self._server is not None:
            try:
                self._server.shutdown()
            except Exception:
                pass
            try:
                self._server.server_close()
            except Exception:
                pass

    # ------------------------------------------------------------ 路由
    def call(self, method: str, query: Dict, body: Dict) -> Tuple[int, Dict]:
        actions = self.actions

        def host_action(name: str) -> Dict:
            """调宿主（主窗口）的能力；没有窗口时给出明确说明，而不是假装成功。"""
            callback = getattr(self.host_api, name, None) if self.host_api is not None else None
            if callback is None:
                return {"ok": False, "error": "主窗口没有在运行，这一步做不了。"}
            try:
                result = callback()
                return {"ok": True, **(result if isinstance(result, dict) else {})}
            except Exception as exc:
                _log_exception(exc)
                return {"ok": False, "error": "这一步没成功。"}

        routes = {
            ("GET", "state"): lambda: actions.state(),
            ("GET", "pet/status"): lambda: host_action("pet_status"),
            ("GET", "info"): lambda: actions.info(),
            ("POST", "todo/add"): lambda: actions.add_todo(
                body.get("text", ""), body.get("due", ""), body.get("remind_date", ""),
                body.get("remind_time", ""), body.get("priority", 2), body.get("remind_at", "")),
            ("POST", "todo/toggle"): lambda: actions.toggle_todo(body.get("id", "")),
            ("POST", "todo/delete"): lambda: actions.delete_todo(body.get("id", "")),
            ("POST", "todo/snooze"): lambda: actions.snooze_reminder(body.get("id", ""), body.get("minutes", 10)),
            ("POST", "todo/dismiss"): lambda: actions.dismiss_reminder(body.get("id", "")),
            ("POST", "todo/clear_reminder"): lambda: actions.clear_reminder(body.get("id", "")),
            ("POST", "rest/ack"): lambda: actions.rest_ack(),
            ("POST", "rest/snooze"): lambda: actions.rest_snooze(body.get("minutes", 10)),
            ("POST", "note/add"): lambda: actions.add_note(
                body.get("title", ""), body.get("body", ""), body.get("color", "blue"), bool(body.get("quick"))),
            ("POST", "note/save"): lambda: actions.save_note(
                body.get("id", ""), body.get("title", ""), body.get("body", ""), body.get("color")),
            ("POST", "note/delete"): lambda: actions.delete_note(body.get("id", "")),
            ("POST", "pet/pat"): lambda: actions.pet_pat(),
            ("POST", "pet/play"): lambda: actions.pet_play(),
            ("POST", "pet/sleep"): lambda: actions.pet_sleep(),
            ("POST", "pet/hide"): lambda: actions.pet_hide(),
            ("POST", "mood/set"): lambda: actions.set_daily_mood(body.get("value", "")),
            ("POST", "pet/show"): lambda: actions.pet_show(),
            ("POST", "pet/move"): lambda: actions.pet_move(body.get("x", 0), body.get("y", 0)),
            ("GET", "pet/state"): lambda: actions.pet_state(),
            ("GET", "pet/say"): lambda: actions.pet_say(),
            ("POST", "settings/set"): lambda: actions.set_setting(body.get("key", ""), body.get("value")),
            ("POST", "settings/workday"): lambda: actions.set_workdays(body.get("day", 1), bool(body.get("active"))),
            ("POST", "quiet"): lambda: actions.set_quiet(body.get("mode", "off"), body.get("minutes", 0)),
            ("POST", "summary/opened"): lambda: actions.mark_summary_opened(),
            ("POST", "undo"): lambda: actions.undo(body.get("undo") or {}),
            ("POST", "data/open"): lambda: actions.open_data_folder(),
            ("POST", "open_main"): lambda: host_action("show_main"),
            ("POST", "quit"): lambda: host_action("quit"),
        }
        route = routes.get((method, query.get("action", "")))
        if route is None:
            return HTTPStatus.NOT_FOUND, {"ok": False, "error": "没有这个接口"}
        try:
            action_name = query.get("action", "")
            if action_name in ("open_main", "quit", "pet/status"):
                # Never hold the Store lock while entering another UI thread.
                return HTTPStatus.OK, route()
            if not self.lock.acquire(timeout=2):
                return HTTPStatus.SERVICE_UNAVAILABLE, {"ok": False, "error": "正在保存上一项操作，请稍后查看结果。"}
            try:
                result = route()
            finally:
                self.lock.release()
            if action_name in ("pet/show", "pet/hide") and self.host_api:
                self.host_api.sync_pet()
            return HTTPStatus.OK, result
        except ActionError as exc:
            return HTTPStatus.OK, {"ok": False, "error": str(exc)}
        except Exception as exc:  # 不把 traceback 丢给前端，但要留下日志
            _log_exception(exc)
            return HTTPStatus.INTERNAL_SERVER_ERROR, {"ok": False, "error": "这一步没成功，数据没有改动。"}


def _log_exception(exc: Exception):
    try:
        from core.config import log_file

        with open(log_file(), "a", encoding="utf-8") as handle:
            import traceback

            handle.write("\n--- API error ---\n")
            traceback.print_exception(type(exc), exc, exc.__traceback__, file=handle)
    except Exception:
        pass


def _safe_join(root: Path, relative: str) -> Optional[Path]:
    """把 URL 相对路径解析到 root 下，越界一律拒绝。

    必须用 relative_to 做「目录包含」判断，不能只用 startswith：
    C:\\app\\assets-evil 以 C:\\app\\assets 开头，但它是另一个目录。
    """
    try:
        root = root.resolve()
        candidate = (root / unquote(relative)).resolve()
        try:
            candidate.relative_to(root)
        except ValueError:
            return None
        return candidate if candidate.is_file() else None
    except Exception:
        return None


def _make_handler(owner: "LocalApiServer"):
    class Handler(BaseHTTPRequestHandler):
        server_version = "DaFeiMao/2"
        protocol_version = "HTTP/1.1"

        def log_message(self, fmt, *args):  # 安静：不往控制台刷日志
            return

        # -- 鉴权 ----------------------------------------------------------
        def _authorized(self, query: Dict) -> bool:
            token = self.headers.get("X-DaFeiMao-Token") or (query.get("token") or [""])[0]
            if not token:
                token = query.get("t", [""])[0]
            # 定长比较，避免通过响应时间猜 token
            return bool(token) and secrets.compare_digest(str(token), owner.token)

        # -- 响应 ----------------------------------------------------------
        def _send(self, status: int, payload: Optional[Dict] = None, raw: bytes = b"",
                  content_type: str = "application/json; charset=utf-8"):
            self.send_response(int(status))
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(raw)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.end_headers()
            if raw:
                self.wfile.write(raw)

        def _json(self, status: int, payload: Dict):
            body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
            self._send(status, payload, body)

        def _read_body(self) -> Dict:
            try:
                length = int(self.headers.get("Content-Length") or 0)
            except ValueError:
                length = 0
            if length <= 0:
                return {}
            data = self.rfile.read(length)
            try:
                parsed = json.loads(data.decode("utf-8"))
                return parsed if isinstance(parsed, dict) else {}
            except Exception:
                return {}

        # -- GET -----------------------------------------------------------
        def do_GET(self):
            parsed = urlparse(self.path)
            query = parse_qs(parsed.query)
            if parsed.path.startswith(API_PREFIX):
                if not self._authorized(query):
                    self._json(HTTPStatus.FORBIDDEN, {"ok": False, "error": "token 不对"})
                    return
                action = parsed.path[len(API_PREFIX):].strip("/")
                status, payload = owner.call("GET", {"action": action, **{k: v[0] for k, v in query.items()}}, {})
                self._json(status, payload)
                return
            self._serve_static(parsed.path)

        def do_POST(self):
            parsed = urlparse(self.path)
            query = parse_qs(parsed.query)
            if not parsed.path.startswith(API_PREFIX):
                self._json(HTTPStatus.NOT_FOUND, {"ok": False, "error": "not found"})
                return
            if not self._authorized(query):
                self._json(HTTPStatus.FORBIDDEN, {"ok": False, "error": "token 不对"})
                return
            body = self._read_body()
            action = parsed.path[len(API_PREFIX):].strip("/")
            status, payload = owner.call("POST", {"action": action, **{k: v[0] for k, v in query.items()}}, body)
            self._json(status, payload)

        # -- 静态资源 ------------------------------------------------------
        def _serve_static(self, path: str):
            if path in ("", "/"):
                path = "/index.html"
            relative = unquote(path.lstrip("/"))
            # URL 里带 .. 的一律拒绝（包括分段编码成 %2e%2e 的）。
            # 静态资源不需要 token，所以这层必须自己挡住，否则
            # /assets/../data/data.json 之类能直接读到用户存档。
            parts = relative.replace("\\", "/").split("/")
            if ".." in parts or "." in parts:
                self._not_found()
                return
            target = _safe_join(UI_DIR, relative)
            if target is None:
                # 图标等公共素材；/assets/art/... 这类 URL 要去掉前缀再找
                if relative.startswith("assets/"):
                    stripped = relative[len("assets/"):]
                    for root in ASSET_DIRS:
                        if root.name == "assets":
                            target = _safe_join(root, stripped)
                            if target:
                                break
                for root in ASSET_DIRS:
                    if target:
                        break
                    target = _safe_join(root, relative)
            if target is None:
                self._not_found()
                return
            try:
                raw = target.read_bytes()
            except Exception:
                self._send(HTTPStatus.INTERNAL_SERVER_ERROR, raw=b"", content_type="text/plain")
                return
            ctype = mimetypes.guess_type(str(target))[0] or "application/octet-stream"
            if ctype.startswith("text/") or ctype in ("application/javascript", "application/json"):
                ctype += "; charset=utf-8"
            self._send(HTTPStatus.OK, raw=raw, content_type=ctype)

        def _not_found(self):
            body = "<!doctype html><meta charset='utf-8'><p>没有这个文件。</p>".encode("utf-8")
            self._send(HTTPStatus.NOT_FOUND, raw=body, content_type="text/html; charset=utf-8")

    return Handler


def serve_in_thread(actions: Actions, port: int = 0) -> LocalApiServer:
    server = LocalApiServer(actions, port=port)
    server.start()
    return server
