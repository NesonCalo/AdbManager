# ADB 应用管理器

一个 Windows 桌面工具：通过 adb 查看已连接 Android 设备上装了哪些应用、哪些被停用，并且可以停用/启用应用（含系统应用）。

界面用 Python + WebView2 实现，最终打包成单文件 EXE，内置 adb，无需额外安装。

![主界面](assets/screenshot.png)

## 功能

- **应用清单**：读取设备上全部包名，区分系统应用与用户安装应用，并统计各自数量。
- **任务管理器**：切到「运行中」视图可以看当前正在跑的进程——每个应用的进程数、内存（RSS）、前台/后台、以及真机总内存水位条；默认 4 秒自动刷新，也可以手动刷新。
- **结束进程**：对选中的应用执行 `am force-stop`，等同于任务管理器里的「结束任务」，二次确认后执行；Android 系统可能把常驻应用重新拉起，这属于系统行为。
- **进程详情**：选中进程后按需读取 `dumpsys meminfo`，显示 PSS / RSS / Java 堆 / Native 堆 / PID / Activities 数量，比只看一个总数更有判断依据。
- **启用状态**：一次性读取 `dumpsys package` 的真实状态，区分「已启用 / 已停用 / 已卸载（当前用户）」，不靠猜测。
- **真实名称与图标**：直接从设备拉取 APK，解析 `resources.arsc` 与 Android 二进制 XML，取出中文应用名和自适应图标（矢量图转 SVG 后由 WebView 渲染）。
- **停用 / 启用**：`pm disable-user --user 0` / `pm enable`，只改当前用户的启用状态，随时可恢复。
- **批量操作**：勾选多个应用后批量停用或启用，逐条执行并统计成功数。
- **筛选与搜索**：按全部 / 用户应用 / 系统应用切换，支持只看停用、按名称/大小/状态排序、按名称或包名搜索。
- **导出与日志**：导出当前列表为 CSV；右侧终端实时显示每条 adb 命令与返回结果，可一键复制。
- **主题与语言**：深色 / 浅色主题，简体中文 / 繁体中文 / English 三种界面语言，选择会记住。

## 使用方法

1. 手机开启「开发者选项 → USB 调试」，用数据线连接电脑，手机上允许调试授权。
2. 双击 `AdbManager.exe`，程序会自动识别设备并开始扫描（首次扫描需要读取 APK，约几十秒，之后走本地缓存，很快）。
3. 左侧点选应用查看详情；点「停用应用」会二次确认，停用后可随时点「启用应用」恢复。
4. 需要看谁在占内存时，点左上角「运行中」：列表按内存从大到小排，蓝字表示该应用有多个进程，绿色「运行中」是当前前台应用；点某一行看内存构成，点「结束进程」即可把它杀掉。

如果程序没有自动找到 adb，可以设置环境变量 `ADB_PATH` 指向 `adb.exe`，或把 `platform-tools` 文件夹放到 EXE 同目录。

## 界面

深色主题的应用列表：

![应用列表](assets/screenshot.png)

浅色主题 + 批量选择：

![批量模式](assets/screenshot-batch.png)

运行中的进程（任务管理器）：

![运行中](assets/screenshot-procs.png)

## 关于「停用」而不是「卸载」

系统应用无法真正卸载，用户态卸载（`pm uninstall --user 0`）对系统分区应用通常无效。本工具默认提供的是**停用**：应用从桌面和后台消失，但数据保留、可随时恢复，风险可控。

详情页也保留了「卸载（当前用户）」按钮，仅对支持的应用有效，操作前请确认你不需要该应用的数据。

## 停用系统应用的注意事项

- 不要停用 `com.android.systemui`、`com.android.settings`、`com.android.phone`、包管理器（`com.android.packageinstaller` / `com.google.android.packageinstaller`）以及厂商的桌面启动器，否则可能出现黑屏、无法进入设置、无法卸载应用等情况。
- 若真的停用了关键组件，可以进入 Recovery 或通过 `adb shell pm enable <包名>` 恢复。
- 使用本工具造成的设备异常，需自行承担；建议操作前记录原始状态（用「导出列表」保存一份 CSV）。

## 关于「结束进程」

进程视图里的「结束进程」执行的是 `am force-stop <包名>`，会立刻终止该应用的全部进程，未保存的数据会丢。两点需要知道：

- 常驻型应用（系统界面、输入法、推送服务）被杀后通常几秒内被系统重新拉起，这是 Android 的正常行为，不是操作没生效。
- 状态栏里的「RSS 合计」是把各进程的 RSS 直接相加，共享内存会被多个进程重复计算，所以数值可能大于手机的物理内存；单个应用的相对大小仍然可比。要判断真实占用看详情里的 PSS。

## 技术实现

| 模块 | 说明 |
| --- | --- |
| `main.py` | 创建 1480×940 窗口（pywebview + Edge WebView2），跟随系统深色标题栏 |
| `api.py` | 暴露给前端的 JS API：设备列表、扫描、停用/启用、卸载、导出、元数据推送 |
| `core/adb.py` | 定位 adb（环境变量 → 程序目录 → PATH → WinGet），封装命令执行与 `exec-out cat` 拉取 APK |
| `core/scanner.py` | 单次 `dumpsys package` 解析全部包信息，2~3 秒拿到几百个应用 |
| `core/procs.py` | 进程视图：一条 shell 里同时取 `ps -A`、`/proc/meminfo`、ResumedActivity，约 1 秒一次往返；`dumpsys meminfo` 按需读取详情 |
| `core/apkmeta.py` | APK 元数据：`AndroidManifest.xml` + `resources.arsc` 取应用名，自适应图标取前景/背景 |
| `core/axml.py` `core/arsc.py` | 自实现的 Android 二进制 XML 与资源表解析（含稀疏偏移、紧凑条目等新版编码） |
| `core/vectordrawable.py` | VectorDrawable 转 SVG，交给 WebView 渲染，图标不失真 |
| `core/cache.py` | 元数据缓存到 `%LOCALAPPDATA%\AdbManager\cache\<序列号>`，按包名去重 |
| `ui/` | 纯 HTML/CSS/JS 界面，深浅双主题，三语言 |

## 从源码运行与构建

```powershell
python -m venv .venv
.venv\Scripts\pip install pywebview pyinstaller pillow
.venv\Scripts\python main.py          # 开发运行
.venv\Scripts\pythonw main.pyw        # 无控制台运行
```

打包（内置 adb，单文件）：

```powershell
.venv\Scripts\pyinstaller --noconfirm --clean --onefile --noconsole ^
  --name AdbManager --icon assets\app.ico --version-file tools\version_info.txt ^
  --add-data "ui;ui" --add-data "assets;assets" ^
  --add-binary "platform-tools\adb.exe;platform-tools" ^
  --add-binary "platform-tools\AdbWinApi.dll;platform-tools" ^
  --add-binary "platform-tools\AdbWinUsbApi.dll;platform-tools" ^
  --collect-submodules webview --hidden-import clr main.py
```

依赖：Windows 10/11（自带 WebView2 运行时）、Python 3.9+（源码运行）。

## 许可

MIT License，见 [LICENSE](LICENSE)。

内置的 `adb.exe` 与 `AdbWinApi.dll` / `AdbWinUsbApi.dll` 来自 Google Android SDK Platform-Tools，遵循其原始许可（Android SDK License），本仓库仅作随包分发。

## 作者

NesonCalo · 2026