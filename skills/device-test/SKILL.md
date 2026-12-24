---
name: device-test
version: 0.2.2
description: 真机自动化测试流程助手。用于用户要求“跑自动化测试”“按用例测一遍”“跑完这些 case”“验收这条链路”“补截图/录屏证据”“生成验收报告”，或要在真机上改实验配置、回放物料、切换代理时；优先用 mitmproxy 的 `--map-local` 准备流量，没有 mitmdump 或用户指定 Charles 时才改用 Charles `--config` 冷启动，再用 Android CLI 按控件操控 Android 真机逐 case 执行、采证，并强制使用 html-report 产出 HTML 验收报告。iOS 步骤尚未写入。
tags: [device-test, android, automation, android-cli, adb, proxy, mitmproxy, charles, acceptance, evidence, html-report]
---

# 真机自动化测试

目标：按用例把真机测试跑成可追溯的闭环。代理只负责准备流量，后面的执行、判定和报告都在设备上完成。

当前只写了 Android。用户要测 iOS 时停下来说明步骤还没补，不要用 Android 命令硬套。

## 流程

1. 准备流量。本轮需要改响应、回放物料或对照线上时，先读 [代理配置](references/proxy-config.md)。优先用 mitmproxy，Charles 只作备份。不需要改流量就跳过，不要为了走流程空开代理。
2. 准备 Android 设备。确认包名、入口、设备和用例矩阵，打通本机服务到设备的通路。
3. 逐 case 操控手机。一次只跑矩阵里的一行，跑完立刻采证。
4. 判定并写验收报告。报告用 `html-report` 产出，不覆盖已有报告。

## 核心原则

- 以用户提供的方案、测试用例、技术文档、构造脚本、接口说明和实际包环境为准。
- 方案和结果分开：方案写“怎么测”，结果写“测了什么、结果是什么、证据在哪里”。
- 多条链路分别验收，例如宿主 App、SDK、内部入口、外部入口。不要用一条链路的结果代替另一条。
- 多端、多模块或多入口复用同一用例时，按“端 / 模块 / 链路 / 入口 × case”展开。case 名相同也不能合并、抽样或跳过。
- 每个 case 都要有状态：`通过`、`通过*`、`差异`、`失败`、`未测`。`未测` 必须说明原因。
- 每个结论都要有证据：代理导出、设备截图、录屏、logcat、dumpsys、接口响应，或“没有收到请求”的观察窗口。
- 验收报告必须新增或明确版本化。目标目录已有报告时不要覆盖，除非用户明确要求替换。
- 本轮临时进程结束前要停掉，包括本地服务、代理测试实例、logcat tail。用户明确要求保留时除外。
- 代理只通过终端或 CLI 改。Charles 只用 `--config` 冷启动，不打开窗口改规则，也不用 Computer Use 点界面。

## 1. 准备流量

需要回放实验配置、物料，或把某个接口恢复线上时，读 [代理配置](references/proxy-config.md)。

- 优先用 mitmproxy。一条 `--map-local` 就是一条本地回放，规则写成 `|URL|本地文件`，改规则就是停掉本轮进程再用新参数启动。
- Charles 只是备份。用户明确指定 Charles，或本机没有 `mitmdump` 时，才用 Charles 5.2.3 的 `--config` 冷启动独立 XML。不要打开窗口，也不要改用 Computer Use。
- 两个都不要改用户正在用的日常配置。测试实例用独立端口、独立数据目录。
- 某次需求专用的物料路径、端口和业务步骤留在该次自测手册，不写进本 skill。

不需要拦截流量时，这一步记为“未使用代理”，然后直接做设备准备。

## 2. 准备 Android 设备

- 找到用例表、本地服务、入口协议、目标包名和设备要求。
- 提取每条链路的请求方式、接口路径、query/body、预期返回、预期跳转、toast、兜底和上报。
- 建成执行矩阵。文档和脚本不一致时记下差异，优先按可执行脚本或用户确认的口径跑。
- 如需本地服务，先启动并记录端口和 base URL。
- App 访问本机回环地址时，执行 `adb reverse tcp:<port> tcp:<port>`。
- `adb devices` 确认目标真机在线。多台在线时先确认序列号，后续 `adb` 带 `-s`，`android` 带 `--device`。
- 确认本机有 `android` CLI。没有它时，点按只能降级到 adb，并在报告里写明。
- 验证设备到本机服务的通路时，优先用设备 shell，不要为了探活先打开浏览器：
  - 首选 `adb shell toybox wget -q -O - http://127.0.0.1:<port>/healthz`
  - toybox 没有 wget 时，依次试 `adb shell curl`、`adb shell busybox wget`
  - 设备 shell 没有 HTTP 工具时，才用 `am start -a android.intent.action.VIEW` 打开探活地址
- 保存探活命令输出，以及服务侧看到的请求日志。
- 每个 case 前清理残留：关掉拨号盘或目标 App，回到桌面，清空 logcat。

## 3. 逐 case 操控 Android

一次只跑矩阵中的一行：一个端、模块、链路或入口，加一个 case。时间、设备或包不够时，先说明剩下哪些行、卡在哪里，不要把某行标成“同上”。

进入场景前：

- 用文档或脚本里的入口启动。scheme 用 `adb shell am start`，普通启动用 `am start` 拉起启动 Activity。
- 实验开关要等新进程读取。代理已经换了实验响应后，按 [代理配置](references/proxy-config.md) 里的冷启顺序做完，再进场景。
- 点击、滑动、滚动、输入用 `android input`，按文字、resource-id 或 content-desc 选控件。不要先 `android layout` 读出坐标，再用 `adb shell input tap` 去点。坐标在页面还在动、文案重复，或 dump 和点击之间界面变了时会点偏，也多一次往返。
- 选择器是子串匹配，多个控件命中时会失败。用更长的文案、id，或加上 `clickable=true` 收窄。确实要取第一个时才加 `--match=first`。
- 控件树里没有目标时，先 `android layout --flat` 看现在屏幕上有什么。只有 WebView、Surface 或图片里的内容不在树里时，才截图确认位置，再用坐标点。
- 页面没到预期时先看 layout 和前台 Activity，不要连点把流程点出场景。

`android input` 示例：

```bash
android input tap --device=<serial> --wait=3000 "text=搜索,clickable=true"
android input text --device=<serial> "hello" "class=EditText,focused=true"
android input scroll --device=<serial> --dir=down --until="text=目标标题" "scrollable=true"
android input swipe --device=<serial> --dir=up "class=RecyclerView"
android input key --device=<serial> back
```

选择器字段：`text`、`id`、`class`、`desc`，外加 `clickable`、`scrollable`、`focused`、`enabled`。用 `/正则/` 包住值才是正则，否则按子串匹配。

跑完立刻留下：

- 代理或本地服务在这个时间窗里的请求。
- 前台 Activity、关键 logcat。
- 有界面结果时的截图或录屏。
- 预期“不请求”时，该时间窗内没有新增请求的日志。

常用命令：

```bash
adb devices -l
adb -s <serial> reverse tcp:<port> tcp:<port>
adb -s <serial> shell toybox wget -q -O - http://127.0.0.1:<port>/healthz
adb -s <serial> shell am force-stop <package>
adb -s <serial> shell am start -a android.intent.action.VIEW -d '<scheme>'
android layout --device=<serial> --flat
adb -s <serial> exec-out screencap -p > evidence_YYYYMMDD/<case>.png
adb -s <serial> shell logcat -c
adb -s <serial> shell dumpsys activity activities | rg -m 1 "topResumedActivity|mResumedActivity"
adb -s <serial> shell screenrecord --time-limit 8 /sdcard/<case>.mp4
adb -s <serial> pull /sdcard/<case>.mp4 evidence_YYYYMMDD/<case>.mp4
ffmpeg -y -i evidence_YYYYMMDD/<case>.mp4 -vf fps=1,scale=320:-1,tile=4x2 -frames:v 1 evidence_YYYYMMDD/<case>_contact.png
```

没有 `android` CLI 时才降级：用 `adb shell uiautomator dump` 看层级，用 `adb shell input` 点按。降级要写进报告，不要装 Appium、uiautomator2 或 Maestro 来代替这次操作。

logcat 只留和当前 case 相关的短片段：

```bash
adb -s <serial> shell logcat -d -v time | rg -i "uri=tel|Toast|NotificationService|REQUEST_FAILED|ActivityTaskManager|UBC|error|scheme"
```

## 4. 判定

- `通过`：请求和设备表现都符合预期。
- `通过*`：主行为符合预期，但 toast、设备策略、单个变体或视觉瞬态需要 caveat。
- `差异`：当前包和文档预期不同，差异可复现，并且有证据。
- `失败`：预期主行为没发生，也没有合理 caveat。
- `未测`：没执行。写清阻塞原因、缺什么条件，或哪一类变体延后。

## 采证

- 稳定界面用截图，例如号码、停留页、未拉起的拨号盘、错误页。
- toast、loading、短暂弹层用短录屏或连续截图。单张终帧只能证明最终状态。
- 这类录屏，以及要证明“没有 toast”的录屏，必须抽出关键帧或 contact sheet 放进报告。不要只在附录里放一个 `.mp4` 链接。
- 优先用 `ffmpeg` 从录屏生成 1fps contact sheet。录屏超过 8 秒但只看开头时保留 `-frames:v 1`，避免 `tile` 吐出多张图导致命令失败。
- 本机没有 `ffmpeg` 时，先试系统里已有的工具或 Python 视频库。仍然没有，且用户同意安装时再装。安装要写进报告的环境说明，不能悄悄忽略。
- 用 contact sheet 看 toast 时，分开业务 toast、系统 toast 和调试 toast。调试 toast 只能当 caveat，不能拿来判通过。
- 请求成功留代理导出或服务日志。请求失败留 HTTP 状态、错误或超时。
- 证据放进日期目录，例如 `evidence_YYYYMMDD/`。
- 文件名带上链路、case 和证据类型，例如 `sdk_tc06_final_YYYYMMDD.png`、`host_tc05_toast_YYYYMMDD.mp4`、`sdk_tc05_contact_YYYYMMDD.png`。抽帧和原录屏放同一目录。
- 每个 case 的结论下面直接放截图、录屏或日志链接。原始文件链接只是补充。
- SDK 或桥接链路要记下实际入口。外部入口要桥到内部入口时，写清桥接关系。

## 验收报告

HTML 报告必须走 `html-report`，不要手写另一套模板。

- 先读 `html-report` 的内容规则、视觉规则、组件和校验要求。
- 报告里写清抬头、摘要、分链路结果、逐 case 证据、证据来源和清理确认。
- 同名报告已存在时，换一个带轮次、日期或时间的文件名，并在抬头写明没有覆盖旧报告。
- 完成前运行 `html-report/scripts/check_html_report.py <html-file>`。失败就改到通过。
- 只有用户明确不要 HTML、只要 Markdown 时，才输出 Markdown。

复杂报告按这个顺序：

1. 文档抬头
2. 结论摘要
3. 各链路结果
4. 差异、失败和未测
5. 逐 case 证据
6. 提交前清理
7. 证据来源

每个 case 用独立卡片，卡片里直接嵌截图或录屏预览。总表加链接只能做补充，不能代替卡片里的图。toast、loading 这类过程优先放录屏和关键帧。

媒体块使用 `html-report` 的结构：

- 图片：`<figure class="media-evidence">`，带上 case 和结论，里面是 `<img>` 和 `<figcaption class="media-caption">`。
- 录屏：同一块里放关键帧或 contact sheet，再加 `<video controls preload="metadata">`。视频用相对路径，不要 base64。
- 证据默认放在 HTML 同目录的 `evidence_YYYYMMDD/`。caption 写清 case、结论和原文件链接。
- 不适合嵌预览的证据，仍要在 case 下给相对路径链接，链接文字写明类型和结论。

## 完成前检查

- 每条链路、矩阵里的每一行都有状态。相同 case 出现在多个端或入口时，也要分开写。
- 每个状态都有证据，或写了明确阻塞原因。
- 截图和录屏的路径存在，文件名能对回 case。
- toast、loading、短暂弹层和“无 toast”的录屏已经抽了关键帧，并和原视频一起出现在报告里。
- 报告由 `html-report` 生成，并通过 `check_html_report.py`。
- 没有覆盖旧报告。必须覆盖时，用户明确说过，或已经先备份。
- 方案、结果、待清理改动分开写。
- 临时服务和本轮代理已经停掉，或写明为什么还留着。
