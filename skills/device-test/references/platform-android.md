# Android 真机操作

本页只放 Android 设备命令和交互细节。公共排障与证据关联规则见 [断点与证据关联](debugger-and-evidence.md)。

## 设备和应用

- 用 `adb devices -l` 确认在线设备。多台设备时后续命令都加 `-s <serial>`。
- 先确认目标包名、应用版本、入口和用例。不要用另一个入口的结果代替目标链路。
- 普通启动使用 `adb shell monkey -p <package> 1` 或项目提供的启动方式。scheme 入口使用 `adb shell am start -a android.intent.action.VIEW -d '<scheme>'`。
- 仅在本轮需要重启应用时执行 `adb shell am force-stop <package>`。代理回放配置变更后是否需要冷启及冷启顺序，按 [代理联调说明](proxy-config.md) 指向的对应业务规则执行。
- App 要访问 Mac 上的本地服务时执行 `adb reverse tcp:<port> tcp:<port>`。优先用设备 shell 验证服务连通，再进场景。

## 操控界面

优先使用可按控件属性定位的 `android` CLI，避免把容易过期的屏幕坐标当成稳定选择器。

```bash
android input tap --device=<serial> --wait=3000 "text=搜索,clickable=true"
android input text --device=<serial> "hello" "class=EditText,focused=true"
android input scroll --device=<serial> --dir=down --until="text=目标标题" "scrollable=true"
android input swipe --device=<serial> --dir=up "class=RecyclerView"
android input key --device=<serial> back
android layout --device=<serial> --flat
```

选择器可使用 `text`、`id`、`class`、`desc`，以及 `clickable`、`scrollable`、`focused`、`enabled`。值默认按子串匹配，用 `/正则/` 才按正则匹配。多个控件可能命中时，缩小选择范围；只有明确要取首个结果时才用 `--match=first`。

页面还在变化、文案重复或控件树没有目标时，先查看当前 layout。只有 WebView、Surface、图片等界面内容不在控件树里时，才结合截图使用坐标操作。动作没有到预期页面时先查当前界面和前台 Activity，不要连续盲点。

本机没有 `android` CLI 时，可用 `adb shell uiautomator dump` 检查控件树，再用 `adb shell input` 操作。记录采用的降级方式。不要为了单次排查临时安装新的自动化框架。

## 日志与证据

每个动作窗口按需保留代理或本地服务请求、前台 Activity、相关 logcat、截图或录屏。对预期不请求的 case，保留同一观察窗口的代理记录。

```bash
adb -s <serial> shell logcat -c
adb -s <serial> shell dumpsys activity activities | rg -m 1 "topResumedActivity|mResumedActivity"
adb -s <serial> exec-out screencap -p > evidence_YYYYMMDD/<case>.png
adb -s <serial> shell screenrecord --time-limit 8 /sdcard/<case>.mp4
adb -s <serial> pull /sdcard/<case>.mp4 evidence_YYYYMMDD/<case>.mp4
adb -s <serial> shell logcat -d -v time | rg -i "REQUEST_FAILED|ActivityTaskManager|error|scheme"
```

稳定画面用截图。toast、loading、短暂弹层等过程用短录屏或连续截图，不能只凭终态截图下结论。录屏需要在报告中展示关键帧，原视频作为补充证据。

Android 调试器随构建和工程配置选择。设置断点前先确认目标进程、符号和当前运行包匹配，再按公共证据规则记录命中和调用栈。
