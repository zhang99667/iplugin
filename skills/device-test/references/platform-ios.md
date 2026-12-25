# iOS 真机操作

本页说明 macOS 上的 iOS 设备发现、应用生命周期、屏幕采集和 LLDB。公共排障与证据关联规则见 [断点与证据关联](debugger-and-evidence.md)。

## 设备和应用

先检查 Xcode 命令行工具和设备状态：

```bash
xcodebuild -version
xcrun devicectl list devices
```

多台设备在线时，选定 UDID 并在后续命令中一直显式传入：

```bash
DEVICE_UDID="<device-udid>"
BUNDLE_ID="<app-bundle-id>"
xcrun devicectl device info details --device "$DEVICE_UDID"
xcrun devicectl device info apps --device "$DEVICE_UDID"
xcrun devicectl device info processes --device "$DEVICE_UDID" --search "<process-name>"
```

启动应用时可用应用 bundle identifier：

```bash
xcrun devicectl device process launch \
  --device "$DEVICE_UDID" \
  --terminate-existing \
  "$BUNDLE_ID"
```

只在本轮需要重启应用时终止进程。先用 `device info processes` 找到目标 PID，再调用 `device process terminate --device "$DEVICE_UDID" --pid <pid>`。安装或替换 App 会改变测试环境，只有用户要求时才执行。

## 操控界面

`devicectl` 可用于设备发现、应用启动、进程检查和屏幕采集。本地已验证的命令没有提供通用的点击、滑动或控件树操作，因此不要虚构相应子命令。

真机触屏操作按环境选择可用路径：

- 使用当前会话已经提供且授权的设备 UI 自动化能力。
- 如果工程已有 XCUITest 用例，使用现有 scheme 和目标设备执行，例如 `xcodebuild test -scheme <scheme> -destination 'platform=iOS,id=<device-udid>'`。
- 如果两种自动化路径都不可用，需要用户完成触屏动作时，明确列出精确步骤，并继续采集可由 Mac 端完成的断点、日志和流量证据。不要把尚未执行的动作记成已复现。

模拟器可用 `xcrun simctl` 启动、终止和打开 URL。`simctl io` 支持截图与录屏，实际触屏序列通过现有 XCUITest 执行。

```bash
xcrun simctl list devices booted
xcrun simctl launch booted <bundle-id>
xcrun simctl terminate booted <bundle-id>
xcrun simctl openurl booted '<url>'
xcrun simctl io booted screenshot evidence_YYYYMMDD/<case>.png
xcrun simctl io booted recordVideo evidence_YYYYMMDD/<case>.mp4
```

## LLDB 断点

优先从 `devicectl device info processes` 确认 PID，再通过 Xcode 自带 LLDB 选择设备并附加进程。

```text
xcrun lldb
(lldb) device select <device-udid>
(lldb) device process attach -p <pid>
(lldb) breakpoint set --file BBAExample.m --line 123
(lldb) breakpoint list
(lldb) thread backtrace
(lldb) frame variable
(lldb) continue
```

也可以按进程名附加：

```text
(lldb) device process attach -n <process-name>
```

断点位置应来自当前源码和实际调用链。命中后记录时间、断点位置、调用栈、关键参数和命中次数，再继续进程观察后续行为。调试附加受设备信任、开发者模式、应用签名和调试符号影响。附加失败时保留失败信息，改用可用的 Xcode 调试入口和其他证据继续排查。

## 日志和屏幕证据

- 真机日志可在 Xcode 的 Devices and Simulators 控制台或 macOS Console 中按设备和进程筛选。记录筛选条件与观察时间。
- 模拟器日志可使用 Xcode 控制台或模拟器对应的系统日志流。
- 真机截图和短录屏：

```bash
xcrun devicectl device capture screenshot \
  --device "$DEVICE_UDID" \
  --destination evidence_YYYYMMDD/<case>.png

xcrun devicectl device capture screen-record \
  --device "$DEVICE_UDID" \
  --destination evidence_YYYYMMDD/<case>.mp4 \
  --duration 8
```

稳定画面用截图。手势、loading、短暂弹层等过程用录屏或连续截图。排障时把文件名和动作时间对应起来，验收报告还要在 case 卡片中展示关键帧或 contact sheet。
