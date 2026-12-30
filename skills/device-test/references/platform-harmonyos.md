# 鸿蒙真机操作

本页说明 macOS 上的鸿蒙设备发现、应用启停、界面操控、截图和控件树。公共排障与证据关联规则见 [断点与证据关联](debugger-and-evidence.md)。

## 设备和应用

先找 `hdc`。已经在 PATH 里时直接使用；DevEco Studio 默认安装时，本机路径是 `/Applications/DevEco-Studio.app/Contents/sdk/default/openharmony/toolchains/hdc`。

```bash
HDC="${HDC:-/Applications/DevEco-Studio.app/Contents/sdk/default/openharmony/toolchains/hdc}"
"$HDC" list targets -v
```

- `list targets -v` 返回在线设备的 connect key、连接类型和状态；状态不是在线时不要当作可用设备。
- 只有一台设备在线时可以省略 `-t`；多台在线时后续命令一律在子命令前加 `-t <connect-key>`。
- 应用生命周期命令：

```bash
"$HDC" -t "$DEVICE" shell aa force-stop <bundle-name>
"$HDC" -t "$DEVICE" shell aa start -a <ability-name> -b <bundle-name>
```

- 只在需要重启应用时 force-stop。全局配置变更后是否需要冷启，按 [代理联调说明](proxy-config.md) 指向的对应业务规则处理；不要把每次操作都强杀或冷启当作默认动作。

## 操控界面

`hdc shell uitest` 提供屏幕采集、控件树和输入事件，不需要打开 DevEco Studio 窗口。

```bash
"$HDC" -t "$DEVICE" shell uitest dumpLayout -p /data/local/tmp/layout.json
"$HDC" -t "$DEVICE" file recv /data/local/tmp/layout.json evidence_YYYYMMDD/<case>-layout.json
```

`dumpLayout` 返回 JSON 树。节点的 `attributes` 里重点看 `bounds`、`type`、`text`、`clickable`、`id` 和 `description`。`bounds` 形如 `[left,top][right,bottom]`，坐标使用当前屏幕像素；先从当前页面读 bounds 再决定坐标，页面变化后重新 dump，不沿用上一屏的坐标。

```bash
"$HDC" -t "$DEVICE" shell uitest uiInput click <x> <y>
"$HDC" -t "$DEVICE" shell uitest uiInput swipe <x1> <y1> <x2> <y2> [velocity]
"$HDC" -t "$DEVICE" shell uitest uiInput keyEvent Back
"$HDC" -t "$DEVICE" shell uitest uiInput text <text>
"$HDC" -t "$DEVICE" shell uitest uiInput inputText <x> <y> <text>
```

- 每次操作后用 `dumpLayout` 或截图确认实际页面，再决定下一步。输入命令和参数以当前 `uitest` 帮助输出为准，不补造不存在的选择器。
- 可点击控件外面可能有全屏点击层。某个点按打开了非预期页面时，先核对当前页面，按 `Back` 返回，重新读控件树，再在目标节点内的另一位置重试，不要连续盲点。
- WebView、Surface、XComponent 或图片区域不在控件树里时，再用截图定位坐标，并记录这条动作是坐标操作。

## 截图和控件树证据

```bash
"$HDC" -t "$DEVICE" shell uitest screenCap -p /data/local/tmp/screen.png
"$HDC" -t "$DEVICE" file recv /data/local/tmp/screen.png evidence_YYYYMMDD/<case>.png
```

- 稳定页面用单张截图；动态图片、GIF、loading 或短暂弹层按 [断点与证据关联](debugger-and-evidence.md) 连续采多张截图或录屏。
- 验证动图时，连续截多张图并比较目标区域。macOS 可用 `sips -c <height> <width> --cropOffset <y> <x>` 裁出区域，再比较输出文件哈希。
- 截图和控件树一起归档；账号、通知和与 case 无关的画面不要放进报告。
