# AGENTS.md

给接手这个项目的 AI 助手（以及人类）看的开发约定。用户文档见 `README.md`，完整维护手册见
`docs/开发维护.md`，交接步骤见 `HANDOFF.md`。

## 项目是什么

「大肥猫」：一个 Windows 桌面小工具，包含下班倒计时、便笺、待办和桌宠。数据存本地 JSON，运行时离线。

有两条线：

- **V1（稳定版 1.10.2）**：纯 Python 标准库 + tkinter，入口 `app.py`。不再往里加功能。
- **V2（当前版本 2.1.0-R12）**：主界面 pywebview（WebView2）+ HTML/CSS/JS，桌宠独立 Tk 进程，
  所有写入走一个本地 HTTP API。入口 `app_v2.py`。

## V2 环境与命令（当前主线）

- Python 3.8+；**唯一第三方依赖 pywebview**（`requirements-v2.txt`），
  桌宠只用标准库 tkinter。运行时离线、不要现场 `pip install`。
- 启动：`启动-V2.bat`（`pythonw app_v2.py`）。没有 WebView2 时会明确提示，不会退回浏览器。
- 一键自检：`python -X utf8 tools/selfcheck.py`（不弹窗）；
  加 `--with-ui` 会跑真实 WebView2 窗口（会短暂弹窗）。
- 单独工具：
  - `tools/jscheck.py` 编码 / `node --check` / 前端调用与后端路由是否对得上
  - `tools/reminder_check.py` 提醒卡（到点 / 安静暂存 / 恢复 / 稍后 / 完成）
  - `tools/pet_check.py` 桌宠进程（位置记忆 / 安静 / 交互）
  - `tools/webview_check.py` 真实窗口五页无 JS 错误
  - `tools/click_check.py` 主界面按钮（小结 / 安静 / Teams / 先放这里）
  - `tools/perf_check.py` 启动性能（目标：窗口 <1s、可点击 <2s）
- 测试：`python -m unittest discover -s tests`（V1 逻辑 + 界面冒烟 + V2 回归）。

## V2 目录地图

```
app_v2.py             主进程：本地 HTTP 服务 + pywebview 窗口 + 桌宠进程管理 + 单实例
pet_app.py            桌宠：独立进程的透明 Tk 窗口（不嵌主界面、不占 WebView2）
backend/
  api.py              本地 HTTP（127.0.0.1 + 一次性 token + 路径穿越拦截）
  actions.py          全部业务动作（唯一写入口，返回 state）
  state.py            组装前端 state：loading / ready / empty / failed 分开
v2_ui/
  index.html          四个页面（概览 / 便笺 / 待办 / 设置）+ 骨架 + 提醒卡容器 + 弹层
  app.js              状态机与渲染（无框架）
  host.js             pywebview 宿主桥（hide/show/topmost/quit/pet_toggle）
  styles.css          五套主题（跟随系统 / 浅蓝 / 深绿 / 暖橙 / 暖纸）、1200×780 参考布局、hover/focus/selected
core/store.py         唯一数据文件、原子写、备份、schema 迁移
tests/test_v2.py      V2 回归测试
tools/*.py            自检工具（不参与运行时）
```

## V2 代码约定（比 V1 更强）

- **所有写入必须经过 `backend/actions.py`**，不要在主界面里直接改 JSON；`Store` 是唯一写者。
- **主界面不直接调 `window.pywebview.api`**，一律走 `window.DaFeiMaoHost`（`v2_ui/host.js`）。
  没有宿主时按钮要明确禁用，不做「点了没反应」的死按钮。
- **数据状态三态分开**：`loading` / `ready` / `empty` / `failed`。读不到数据就显示失败 + 重试，
  绝不用「0 条待办 / 0 张便笺」冒充。
- **文案规则**：不催、不比较（不写「比昨天」「成为更好的自己」）、不把完成待办说成照顾自己、
  桌宠不喊饿。`tests/test_v2.py::TextRuleTests` 会拦。
- **本地服务端口**要避开浏览器的危险端口（6000 等），否则 WebView2 白屏。
- **文件编码**：`.py` / `.js` / `.css` / `.html` / `.md` 一律 UTF-8；`.bat` / `.vbs` 用 ANSI(GBK) + CRLF，
  否则 cmd 解析会炸。
- 前端调用的每个接口都必须在 `backend/api.py` 有路由，`tools/jscheck.py` 会查。

## V1 环境与命令（稳定版，只修不扩）

- Python 3.8+（Windows 官方安装包，自带 tkinter）。
- 不需要 `pip install`；请勿引入第三方运行时依赖。
- 运行：`python app.py`（无控制台用 `pythonw app.py` / `启动.bat`）。
- 逻辑测试：`python tests/test_core.py`（52 个，不需要窗口）
- 界面冒烟测试：`python tests/test_ui_smoke.py`（9 个，会短时间弹出窗口，需要桌面环境）
- 两组一起跑：`python -m unittest discover -s tests`（61 个，也会带上界面测试）
- 文档构建（打包必做）：`python tools/build_readme_pdf.py` 生成 DOCX，再运行 `powershell -ExecutionPolicy Bypass -File tools/docx_to_pdf.ps1` 生成同目录 PDF。

提交前至少跑逻辑和界面两组；当前基线是 52 + 9（共 61）全过。

## 目录地图

```
app.py                窗口外壳、模式切换、定时器、热键、单实例、重绘与退出
core/
  countdown.py        上下午/午休时间模型、倒计时状态机（纯逻辑）
  pet.py              桌宠状态、心情/精力恢复、摸摸/陪玩、等级、外观（纯逻辑）
  reminders.py        待办提醒的日期/分钟解析、到点判断（纯逻辑）
  quotes.py           每日一句本地语录库（按日期稳定选句）
  store.py            JSON 存储、默认数据、旧版本迁移、原子写入
  theme.py            配色、字体、DPI 缩放（SCALE / px / f）
  widgets.py          扁平按钮、开关、进度条、滚动容器、右键菜单等
  hotkey.py           Ctrl+Shift+H 全局热键（独立线程）
  single.py           单实例 + 唤起已有窗口
features/             四个页面 + 桌宠窗口 + 今日小结弹窗（概览 / 便笺 / 待办 / 设置）
tests/                纯逻辑测试 + 界面冒烟测试
docs/                 使用说明 PDF/DOCX、截图、开发维护手册
tools/                文档构建脚本（非运行时）
```

## 代码约定（重要）

- **尺寸必须用 `theme.px(...)`**：程序是 DPI 感知的，直接写像素会在 125%/150% 缩放下错位。
- **字体必须用 `theme.f(...)` / `theme.digits(...)`**：内部用负像素字号实现缩放。
- **Canvas 画图**：按设计坐标绘制后调用 `canvas.scale("all", 0, 0, theme.SCALE, theme.SCALE)`，
  字体已经缩放，不要再手动乘一次。
- **不要用原生 `tk.Menu`**：统一用 `core.widgets.ContextMenu`，否则样式会突兀。
- **保存数据**：改完 `self.store.data` 后调用 `self.app.mark_dirty()`，不要自己写 JSON；
  关闭/切页时由 App 统一 flush。
- **页面协议**：页面是 `tk.Frame`，构造签名 `(master, app)`；可选 `on_show()`、`soft_tick()`、
  `flush()`。新页面注册到 `app.py` 的 `NAV_ITEMS` 与 `TAB_CLASSES`。
- **颜色/间距**：优先用 `core/theme.py` 的常量，不要在页面里散落十六进制颜色。
- **平台**：主要面向 Windows；非 Windows 上热键/任务栏/桌宠透明会降级，改动时保留 try/except。

## 关键机制

- `App` 无边框（`overrideredirect`），自绘标题栏；紧凑标签 / 完整面板两种模式。
- 主循环：`_tick` 每 500ms 刷新倒计时；`_slow_tick` 每 4s 处理保存、心跳、桌宠状态更新。
- 时间模型：上午 `morning_start→morning_end`、午休 `lunch_start→lunch_end`、
  下午 `afternoon_start→afternoon_end`；有效工时只算上午+下午。
- 数据迁移：旧版 `work_start/work_end` 会自动拆成六段时间（`Store._migrate`）。
- 桌宠是独立的透明 `Toplevel`；右键菜单是自绘的 `ContextMenu`。
- 待办提醒：`core/reminders.py` 解析到分钟；`App._check_todo_reminders` 到点标记 `reminded`
  并让桌宠说话（桌宠藏着时退回状态栏），不响铃。
- 每日一句：`core/quotes.py` 按日期取模选句，概览页显示，不联网。
- 默认不置顶：`always_on_top` 默认 False，只有用户点「置顶」才设置 `-topmost`。
- 数据继承：没有本地存档时，`Store._find_previous_data` 会找 `%APPDATA%`、同目录旧版文件夹的
  `data.json` / `data.bak`，复制进来后再用默认字段合并（`dict.get` / `setdefault` 兼容旧档）。
- 「隐身」是 `withdraw()`；再次运行 `启动.bat` 会通过 `show.request` 唤起已有实例。

## 修改时容易踩的坑

- 改设置字段时，同时改 `DEFAULT_SETTINGS`、`SettingsTab.refresh/_apply_*`、`countdown.settings_times`
  和相关测试；旧数据要留迁移。
- 改倒计时阶段名时，搜索 `phase`：`features/overview.py` 的阶段标签、`app.py` 的下班提醒都依赖它。
- 改待办字段时，同步 `features/todos.py` 的添加表单/`TodoDialog`、`Store._normalize` 和相关测试。
- 改桌宠画法时，坐标以 224×252 为基准；注意不要压到顶部气泡（y < 62）。
- 改窗口尺寸/布局后，分别在 100% 和 125% 缩放下截图检查。
- UI 测试会真的开窗口并抢焦点；不要在没有桌面的 CI 环境里跑。
- `tests/_tmp*` 是测试临时目录，不要提交。

## 发布

**每次打包必须附带 `docs/大肥猫-使用说明.pdf`**（从 README 重新生成，不能拿旧版凑数）。
把整个项目文件夹（排除 `__pycache__`、`tests/_tmp*`、`data/`、`portable.txt`）打成 zip；
解压后双击 `启动.bat`。数据目录是 `%APPDATA%\DaFeiMao`，便携模式靠 `portable.txt`。
