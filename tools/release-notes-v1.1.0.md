# ADB 应用管理器 v1.1.0

Windows 上的 Android 应用管理工具，通过 adb 直接操作真机，单文件 EXE，已内置 adb，不需要另外装 platform-tools。

## 下载

- `AdbManager.exe` —— 双击即可运行，支持 Windows 10/11（自带 WebView2 运行时）

## 功能

- **应用清单**：列出设备上全部应用，区分系统 / 用户应用，名称与图标直接解析自 APK（支持中文名、自适应图标、VectorDrawable）
- **停用 / 启用**：`pm disable-user --user 0`，只改当前用户启用状态，可随时恢复；支持批量停用、批量启用
- **运行中（任务管理器）**：查看正在运行的进程、进程数、RSS 内存、前台 / 后台、整机内存水位，默认 4 秒自动刷新；可结束进程（`am force-stop`），并查看 PSS / Java 堆 / Native 堆构成
- **其他**：搜索、按类型/体积/状态排序、导出 CSV、深浅主题、简体中文 / 繁体中文 / English

## 使用前提

1. 手机开启「开发者选项 → USB 调试」
2. 数据线连接电脑，手机上允许调试授权
3. 双击运行，程序会自动识别设备并扫描

## 注意

- 停用系统应用请避开 `com.android.systemui`、`com.android.settings`、电话与桌面启动器
- 结束进程等同于 `am force-stop`，常驻应用会被系统重新拉起，属正常现象
- 使用前建议用「导出列表」保存一份当前状态

## 文件校验

- 版本：1.1.0
- 作者：NesonCalo
- 许可：MIT（内置 adb 来自 Google Platform-Tools，遵循其原始许可）