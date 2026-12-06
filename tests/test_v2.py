"""V2 回归测试：HTTP API、静态资源安全、前端契约、文案规则。

不需要 WebView2；只起本地 HTTP 服务，全部在临时目录里跑。

2.1 起「小世界」下线，这里额外守住：
- 前端不再引用农场 / 鱼塘页面（否则切页会白屏）
- 已删除的接口必须 404，而不是 500
- state 里不再出现 farm / fish
"""
from __future__ import annotations

import http.client
import json
import os
import re
import sys
import tempfile
import unittest
import urllib.error
import urllib.request
from pathlib import Path
from urllib.parse import urlparse

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

os.environ.setdefault("DAIFEIMAO_HOME", tempfile.mkdtemp(prefix="dfm-test-"))

from core.store import Store  # noqa: E402
from backend.actions import Actions  # noqa: E402
from backend.api import LocalApiServer  # noqa: E402

# 小世界功能的接口，一个都不能再被注册
REMOVED_ROUTES = (
    "farm/plant", "farm/plant_all", "farm/water", "farm/water_all", "farm/harvest",
    "farm/buy_seed", "farm/sell", "farm/sell_all", "farm/buy_plot",
    "fish/cast", "fish/buy_bait", "fish/sell", "fish/sell_all",
    "fish/release", "fish/tank_add", "fish/tank_remove",
    "pet/feed", "pet/buy_treat",
)

# 小世界从页面到脚本的一切痕迹
REMOVED_FRONTEND = (
    "page-farm", "page-fishing", "renderFarm", "renderFishing",
    "farmAction", "fishingAction", "ov-farm-sub", "ov-fish-sub",
    "summary-harvest", "shopSheet", "storeSheet", "plotAction",
)


class ApiServerCase(unittest.TestCase):
    """起一个真实 HTTP 服务，用完关掉。"""

    @classmethod
    def setUpClass(cls):
        cls.folder = Path(tempfile.mkdtemp(prefix="dfm-api-"))
        cls.store = Store(cls.folder / "data.json")
        cls.actions = Actions(cls.store)
        cls.server = LocalApiServer(cls.actions)
        cls.server.start()
        cls.token = cls.server.token
        cls.origin = cls.server.origin()

    @classmethod
    def tearDownClass(cls):
        cls.server.stop()

    # ---------------------------------------------------------- helpers
    def call(self, action, body=None, token=None, method=None):
        use_token = self.token if token is None else token
        url = f"{self.origin}/api/{action}?token={use_token}"
        data = json.dumps(body).encode("utf-8") if body is not None else None
        req = urllib.request.Request(
            url, data=data,
            headers={"X-DaFeiMao-Token": use_token, "Content-Type": "application/json"},
            method=method or ("POST" if body is not None else "GET"))
        try:
            with urllib.request.urlopen(req, timeout=10) as resp:
                return resp.status, json.loads(resp.read())
        except urllib.error.HTTPError as exc:
            raw = exc.read()
            try:
                return exc.code, json.loads(raw)
            except Exception:
                return exc.code, {}

    def raw_path(self, path):
        parsed = urlparse(self.origin)
        conn = http.client.HTTPConnection(parsed.hostname, parsed.port, timeout=5)
        conn.putrequest("GET", path, skip_host=False, skip_accept_encoding=True)
        conn.endheaders()
        resp = conn.getresponse()
        body = resp.read(200)
        conn.close()
        return resp.status, body


class AuthTests(ApiServerCase):
    def test_rejects_missing_token(self):
        status, payload = self.call("state", token="")
        self.assertEqual(status, 403)
        self.assertFalse(payload["ok"])

    def test_rejects_wrong_token(self):
        status, _ = self.call("state", token="x" * 20)
        self.assertEqual(status, 403)

    def test_accepts_valid_token(self):
        status, payload = self.call("state")
        self.assertEqual(status, 200)
        self.assertIn(payload["status"], ("ready", "empty"))

    def test_unknown_route_404(self):
        status, _ = self.call("does/not/exist")
        self.assertEqual(status, 404)


class RemovedRouteTests(ApiServerCase):
    def test_world_routes_are_gone(self):
        """删掉的功能必须明确 404，不能留一个会 500 的半死接口。"""
        for route in REMOVED_ROUTES:
            status, payload = self.call(route, {})
            self.assertEqual(status, 404, f"{route} 应该已经删除，实际 {status}")
            self.assertFalse(payload.get("ok"))

    def test_state_payload_has_no_world_data(self):
        status, payload = self.call("state")
        self.assertEqual(status, 200)
        body = payload if "clock" in payload else payload.get("state", {})
        self.assertNotIn("farm", body)
        self.assertNotIn("fish", body)
        self.assertNotIn("harvest", body.get("summary", {}))


class StaticSafetyTests(ApiServerCase):
    def test_index_and_assets_served(self):
        for path in ("/index.html", "/app.js", "/styles.css", "/assets/icon.png"):
            status, _ = self.raw_path(path)
            self.assertEqual(status, 200, path)

    def test_path_traversal_blocked(self):
        """静态资源不需要 token，所以这层必须自己挡住 ../。"""
        attacks = [
            "/assets/../data/data.json",
            "/assets/..%2fdata%2fdata.json",
            "/assets/%2e%2e/data/data.json",
            "/assets/../bootstrap.py",
            "/assets/../app_v2.py",
            "/../data/data.json",
        ]
        for path in attacks:
            status, body = self.raw_path(path)
            self.assertEqual(status, 404, f"{path} 应被拒绝，实际 {status}")
            self.assertNotIn(b"bootstrap", body)

    def test_asset_prefix_cannot_leave_assets(self):
        # /assets/ 下的正常文件仍然可用
        status, _ = self.raw_path("/assets/icon.png")
        self.assertEqual(status, 200)


class ActionTests(ApiServerCase):
    def test_todo_roundtrip(self):
        status, added = self.call("todo/add", {"text": "API 测试待办"})
        self.assertEqual(status, 200)
        self.assertTrue(added["ok"], added)
        todo_id = added["id"]
        _, toggled = self.call("todo/toggle", {"id": todo_id})
        self.assertTrue(toggled["ok"])
        self.assertEqual(toggled["state"]["summary"]["done"], 1)
        _, deleted = self.call("todo/delete", {"id": todo_id})
        self.assertTrue(deleted["ok"])

    def test_note_roundtrip(self):
        _, added = self.call("note/add", {"title": "API 便笺", "body": "第一行"})
        self.assertTrue(added["ok"], added)
        note_id = added["state"]["notes"][0]["id"]
        _, saved = self.call("note/save", {"id": note_id, "title": "改过", "body": "正文"})
        self.assertTrue(saved["ok"])
        self.assertEqual(saved["state"]["notes"][0]["title"], "改过")

    def test_pet_interactions(self):
        # 这几个都是 POST 路由；传空 body 才会走 POST（helper 按 body 判方法）
        _, patted = self.call("pet/pat", {})
        self.assertTrue(patted["ok"], patted)
        self.assertIn("state", patted)
        _, played = self.call("pet/play", {})
        self.assertTrue(played["ok"], played)
        _, slept = self.call("pet/sleep", {})
        self.assertTrue(slept["ok"])

    def test_bad_setting_key_returns_readable_error(self):
        _, payload = self.call("settings/set", {"key": "morningStart", "value": "08:00"})
        self.assertFalse(payload["ok"])
        self.assertIn("不认识的设置项", payload["error"])

    def test_snake_case_setting_works(self):
        _, payload = self.call("settings/set", {"key": "morning_start", "value": "08:15"})
        self.assertTrue(payload["ok"], payload)
        self.assertEqual(self.store.settings["morning_start"], "08:15")

    def test_setting_schedule_overflow_rejected(self):
        _, payload = self.call("settings/set", {"key": "morning_end", "value": "20:00"})
        self.assertFalse(payload["ok"])
        self.assertIn("24:00", payload["error"])
        # 失败后不能留下半改的脏值
        self.assertEqual(self.store.settings["morning_end"], "12:00")


class ContractTests(unittest.TestCase):
    """前后端契约：前端用到的每个接口都必须有路由，引用的每个元素都必须存在。"""

    def test_every_frontend_action_has_route(self):
        app_js = (ROOT / "v2_ui" / "app.js").read_text(encoding="utf-8")
        actions = set(re.findall(r"api\('([^']+)'", app_js))
        api_src = (ROOT / "backend" / "api.py").read_text(encoding="utf-8")
        missing = [a for a in sorted(actions) if f'"{a}"' not in api_src]
        self.assertEqual(missing, [], f"这些前端调用没有后端路由: {missing}")

    def test_frontend_has_no_world_leftovers(self):
        html = (ROOT / "v2_ui" / "index.html").read_text(encoding="utf-8")
        app_js = (ROOT / "v2_ui" / "app.js").read_text(encoding="utf-8")
        for token in REMOVED_FRONTEND:
            self.assertNotIn(token, html, f"index.html 还残留 {token}")
            self.assertNotIn(token, app_js, f"app.js 还残留 {token}")

    def test_nav_pages_exist(self):
        """导航里的 data-page 都要有对应的页面容器，否则点了是白屏。"""
        html = (ROOT / "v2_ui" / "index.html").read_text(encoding="utf-8")
        pages = set(re.findall(r'class="page[^"]*" id="page-([a-z]+)"', html))
        targets = set(re.findall(r'data-page="([a-z]+)"', html))
        self.assertEqual(sorted(targets - pages), [], f"导航指向不存在的页面: {targets - pages}")
        self.assertNotIn("farm", pages)
        self.assertNotIn("fishing", pages)

    def test_settings_time_inputs_use_snake_case(self):
        app_js = (ROOT / "v2_ui" / "app.js").read_text(encoding="utf-8")
        # 不允许再出现把 t-morning-start 转成 morningStart 的写法
        self.assertNotIn("c.toUpperCase()", app_js)
        self.assertIn("replace(/-/g, '_')", app_js)

    def test_no_reference_to_missing_ids(self):
        """render() 里访问不存在的元素会让整页渲染中断。"""
        app_js = (ROOT / "v2_ui" / "app.js").read_text(encoding="utf-8")
        html = (ROOT / "v2_ui" / "index.html").read_text(encoding="utf-8")
        ids = set(re.findall(r'\bid="([^"]+)"', html))
        refs = set(re.findall(r"\$\('#([A-Za-z0-9_-]+)'", app_js))
        refs |= set(re.findall(r"getElementById\('([A-Za-z0-9_-]+)'\)", app_js))
        missing = sorted(refs - ids)
        self.assertEqual(missing, [], f"JS 引用了不存在的元素: {missing}")


class TextRuleTests(unittest.TestCase):
    """文案规则：不催、不比较、不把完成待办说成照顾自己、桌宠不喊饿。"""

    BANNED = ["比昨天", "成为更好的自己", "你还没", "快点", "又偷懒"]

    def test_ui_copy_rules(self):
        sources = [ROOT / "v2_ui" / "app.js", ROOT / "v2_ui" / "index.html",
                   ROOT / "backend" / "state.py", ROOT / "core" / "pet.py"]
        for path in sources:
            text = path.read_text(encoding="utf-8")
            for word in self.BANNED:
                self.assertNotIn(word, text, f"{path.name} 出现禁用语：{word}")

    def test_pet_never_begs_for_food(self):
        pet_py = (ROOT / "core" / "pet.py").read_text(encoding="utf-8")
        for word in ("我饿了", "喂我", "你是不是把我忘了"):
            self.assertNotIn(word, pet_py, f"core/pet.py 出现索取型文案：{word}")


class DataDirTests(unittest.TestCase):
    def test_branding_is_dafeimao(self):
        from core import config
        self.assertEqual(config.APP_NAME, "大肥猫")
        self.assertEqual(config.APP_ID, "DaFeiMao")
        self.assertEqual(config.LEGACY_APP_ID, "ZhuoJiao")

    def test_schema_is_four_after_world_removal(self):
        from core import config
        self.assertEqual(config.SCHEMA_VERSION, 4)


if __name__ == "__main__":
    unittest.main(verbosity=2)
