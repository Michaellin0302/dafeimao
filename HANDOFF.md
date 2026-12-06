# 交接说明

这本是给接手维护的同事看的。你拿到的是一份可以直接运行、也可以继续改的完整工程，不是编译后的黑盒。

## 你手上有什么

```
DaFeiMao/
├─ app.py                 程序入口
├─ core/                  纯逻辑：倒计时、存储、桌宠、主题、控件
├─ features/              界面：概览、便笺、待办、桌宠、设置
├─ tests/                 自动化测试
├─ docs/                  使用说明 PDF/DOCX、截图、开发维护手册
├─ tools/                 文档构建脚本（可选）
├─ AGENTS.md              给 AI 助手（DeepSeek Harness 等）的开发约定
├─ README.md              用户使用说明
├─ HANDOFF.md             本文件
├─ 启动.bat / 启动（调试）.bat
```

## 第一次运行

1. 装 Python 3.8+（python.org 官方安装包，勾选 *Add python.exe to PATH*）。
2. 双击 `启动.bat`。
3. 如果双击没反应，用 `启动（调试）.bat`，错误会留在窗口里。

不需要 `pip install`，程序只用标准库。

## 第一次开发

建议按这个顺序看：

1. `README.md` —— 用户视角，先知道它有哪些功能。
2. `docs/开发维护.md` —— 架构、数据格式、改法、坑，主要看这份。
3. `AGENTS.md` —— 如果你用 DeepSeek Harness / Codex 等 AI 助手，它会在项目里自动读到这些约定。
4. `app.py` 和 `features/overview.py` —— 从入口和一个页面开始读，最容易建立全局感。

常用命令：

```bash
python app.py                          # 带控制台运行
python tests/test_core.py              # 纯逻辑测试（52 个，不需要窗口）
python tests/test_ui_smoke.py          # 界面冒烟测试（9 个，会弹窗口）
python -m unittest discover -s tests   # 两组一起跑（61 个）
```

改动后至少把这两组测试跑一遍，当前基线是全过。

## 最常改的地方

| 想改什么 | 去哪里 |
| --- | --- |
| 配色、字号 | `core/theme.py` |
| 上下班/午休时间、提醒 | `core/countdown.py` + `features/settings.py` |
| 待办提醒规则 | `core/reminders.py` + `features/todos.py` |
| 每日一句语录 | `core/quotes.py` 的 `QUOTES` |
| 桌宠心情/精力、摸摸、陪玩 | `core/pet.py` |
| 桌宠长什么样 | `features/pet.py` 的 `_draw` |
| 页面布局 | `features/*.py` |
| 加一个新页面 | 新建 `features/xxx.py`，在 `app.py` 的 `NAV_ITEMS` / `TAB_CLASSES` 登记 |

## 交付给别人用

**打包必须附带 `docs/大肥猫-使用说明.pdf`**（先从 README 重新生成）。
把整个项目文件夹压缩成 zip（排除 `__pycache__`、`tests/_tmp*`、`data/`、`portable.txt`），
对方解压后双击 `启动.bat` 即可。数据在 `%APPDATA%\DaFeiMao\data.json`。

## 需要知道的几件事

- 这是 Windows 优先的项目：全局热键、桌宠透明背景都用了 Win32 API，
  非 Windows 会降级，但主界面和逻辑仍能跑。
- 数据只有一个 JSON，没有服务端、没有账号、不联网；备份就是复制 `data.json`。
- 界面是 DPI 感知的，新增控件请用 `theme.px()` / `theme.f()`，不要写死像素。
- 原生 `tk.Menu` 在 Windows 上很丑，右键菜单统一用 `core/widgets.py` 的 `ContextMenu`。
- 项目里没有密钥、没有个人数据；测试数据都是临时的。
- 如果改了 `README.md` 又想更新 PDF，可以看 `tools/build_readme_pdf.py` 的说明
  （需要 python-docx 和 LibreOffice，非必需）。

## 最后

代码不复杂，主要工作量在界面细节和数值手感上。遇到不确定的地方，先跑测试、再看
`docs/开发维护.md` 里对应的章节；改完记得在 100% 和 125% 缩放下各看一眼。
