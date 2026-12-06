# macOS 版验证清单

> **这份清单存在的原因**：macOS 版是按 Tk / Cocoa 的公开行为写的，
> 但**开发环境是 Windows，没有任何一行在真 Mac 上跑过**。
> 请按顺序逐条验收，任何一条不符合都在对应编号后面记下来。

## 0. 前置条件

```bash
# 必须 macOS 11+，Python 3.11–3.14（64 位）
python3 --version
python3 -c "import platform; print(platform.machine())"   # arm64 或 x86_64

cd 应用文件
python3 -m pip install --user pyinstaller
```

---

## 1. 源码直接跑（先验这个，别急着打包）

```bash
cd 应用文件
python3 app_v2.py --smoke
```

**期望**：打印 `state status:` / `version:` / `clock:` 三行，无异常。

- [ ] 通过

如果这里就崩，先看 `~/Library/Application Support/DaFeiMao/error.log`。

---

## 2. 主窗口

```bash
python3 app_v2.py
```

**逐项确认**：

- [ ] 窗口能打开，不是空白
- [ ] 便笺页能新建、能保存、重启后还在
- [ ] 待办页能新增、勾选完成
- [ ] 概览页时钟在走
- [ ] 设置里的开关点了有反应
- [ ] 没有 Dock 图标闪烁异常

> 已知差异：macOS 上窗口圆角由系统绘制，和 Windows 版略有不同，属正常。

---

## 3. 数据目录

```bash
ls -la ~/Library/Application\ Support/DaFeiMao/
```

**期望**：有 `data.json`。

- [ ] 通过
- [ ] 注：如果落在别的位置，把实际路径记下来

> 说明：`core/config.py` 的 `data_dir()` 用的是 `APPDATA` 或 `XDG_CONFIG_HOME`，
> 在 macOS 上两者都没有时会退到 `~/.config/DaFeiMao`。
> **如果落在 `~/.config` 而不是 `~/Library/Application Support`，
> 这不算 bug，但请告诉我，我改一下更符合 mac 习惯。**

---

## 4. 单实例

开两个终端，各跑一次 `python3 app_v2.py`。

- [ ] 第二个进程立刻退出（不是开两个窗口）
- [ ] 第二个进程会让第一个窗口弹到前面

> 实现：`core/single.py` 的 `_acquire_flock()`，用 `fcntl.flock` 锁
> `instance.flock`。**这段没有在 mac 上验证过**，重点看这里。

---

## 5. 桌宠（最可能需要调的地方）

```bash
DAIFEIMAO_DEBUG=1 python3 app_v2.py
```

**逐项确认**：

- [ ] 桌宠出现在屏幕右下角
- [ ] **背景是透明的**（能看到桌面壁纸，不是一块灰色方块）
- [ ] 猫的边缘有没有明显白边/黑边/彩边（这是 mac 透明窗口的已知弱点）
- [ ] 单击猫 → 有小跳 + 气泡说话
- [ ] 拖动猫 → 能移动，松手后位置被记住
- [ ] 双击猫 → 主窗口弹出
- [ ] 右键猫 → 菜单能出来
- [ ] 菜单点「新增待办」→ 能弹出输入框、能保存
- [ ] 菜单点「新增便签」→ 多行输入能用
- [ ] 菜单点「陪它玩一下」→ 跳得比「摸摸」明显更高
- [ ] 猫的尾巴/耳朵在动（`pet_motion` 动画）

> **第 2 项如果失败**（背景不透明），说明当前 Tk 版本不接受
> `systemTransparent`。请把 Tk 版本告诉我：
> ```bash
> python3 -c "import tkinter; print(tkinter.TkVersion, tkinter.Tcl().eval('info patchlevel'))"
> ```
> 备选方案是把整个桌宠换成 PyObjC 直接建 NSWindow，那样能拿到真透明。
>
> **第 3 项（边缘彩边）**：这是 Tk 透明窗口的固有限制。如果很难看，
> 同样建议换 PyObjC。这一点是我最没把握的地方。

---

## 6. 全局热键

- [ ] 按 Ctrl+Shift+H 主窗口能隐藏/显示
- [ ] 第一次按的时候系统有提示「需要辅助功能权限」

> 实现：`core/hotkey.py` 的 `_start_mac()`，用 Quartz `CGEventTap`。
> **需要装 pyobjc**：`python3 -m pip install --user pyobjc-framework-Quartz`
> 没装的话热键会自动变成不可用（不崩），这是预期行为。
>
> 授权路径：系统设置 → 隐私与安全性 → 辅助功能 → 勾选终端/Python。

---

## 7. 提醒卡

- [ ] 设置里把「上班时每小时提醒喝水休息」打开
- [ ] 把系统时间改到工作日的 `09:20`（或在设置里把上班时间改到"现在"）
- [ ] 右下角出现喝水提醒卡
- [ ] 点「喝过了」→ 卡片消失
- [ ] 点「稍后 10 分钟」→ 卡片消失，10 分钟后（改时间验证）再出现
- [ ] 开「安静一会儿」→ 提醒卡不再弹

> 这些是纯 Python 逻辑，Windows 上已测过 8 条用例；
> mac 上主要确认**卡片能正常渲染**（字体、宽度）。

---

## 8. 打包

```bash
cd 应用文件
pyinstaller --clean --noconfirm build_dafeimao_mac.spec
```

**期望**：`dist/大肥猫.app`

- [ ] 打包成功
- [ ] `open dist/大肥猫.app` 能启动
- [ ] 打包版里桌宠也能出来（这是最容易坏的：资源路径）
- [ ] 打包版数据目录和源码版是同一个（便笺能接着用）

如果打包版起不来：
```bash
# 从终端启动能看到报错
./dist/大肥猫.app/Contents/MacOS/大肥猫
```

---

## 9. 签名（可选，但别人装了会警告）

未签名的 app 在别人机器上会被 Gatekeeper 拦。

```bash
# 有开发者证书时：
codesign --deep --force --options runtime \
  --sign "Developer ID Application: 你的名字 (TEAMID)" \
  dist/大肥猫.app

# 然后公证（需要 app-specific password）
xcrun notarytool submit dist/大肥猫.app \
  --apple-id 你的appleid --team-id TEAMID --password 应用专用密码 --wait
xcrun stapler staple dist/大肥猫.app
```

- [ ] 已签名并公证（如果只自己用可跳过）

---

## 已知的平台差异（不是 bug）

| 项 | Windows | macOS |
|---|---|---|
| 桌宠透明 | 逐像素真透明，边缘锐利 | 窗口级透明色，**边缘可能有极淡的彩边** |
| 桌宠气泡 | 画在位图里 | 画在 Canvas 上，字体用 PingFang SC |
| 圆角窗口 | DWM 设置 | 系统自动 |
| 全局热键 | Win32 `RegisterHotKey` | Quartz `CGEventTap`（需 pyobjc + 辅助功能权限） |
| 单实例 | 命名互斥体 | `fcntl.flock` |
| 系统托盘 | 无 | 无（用 `LSUIElement` 隐藏 Dock 图标） |

---

## 出问题先看这两个文件

```bash
cat ~/Library/Application\ Support/DaFeiMao/error.log
cat ~/Library/Application\ Support/DaFeiMao/pet-startup.log
# 或（如果数据在 ~/.config）
cat ~/.config/DaFeiMao/error.log
```
