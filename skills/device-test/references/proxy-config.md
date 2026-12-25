# 代理配置

这一步只准备本轮流量。规则改完并确认生效后，回到 SKILL 的设备操控步骤，不要把点按、启动应用和验收报告写在这里。

两个代理都只走终端或 CLI。Charles 的配置方式是 `--config` 冷启动，不是打开窗口改规则，也不用 Computer Use 点界面。

测试实例使用独立端口和独立数据目录。默认不要占用 `8888`，也不要改 Mac 系统代理。不要改用户正在使用的日常配置。证书、控制密码和完整抓包只留在本轮临时目录。

手机代理指向 Mac 的 Wi-Fi IPv4 和本轮端口，两端在同一个测试 Wi-Fi。只看到 `CONNECT`、TLS 错误或空响应体时，先核对 Wi-Fi、端口、手机 IP、证书和 Debug 包是否允许抓包。

结束时只停本轮进程。需要留会话时，退出前用本轮实例自己的导出，不从日常窗口里翻。

## 怎么选

- 优先 mitmproxy。一条规则是一个字符串：`|URL|本地文件`。agent 改这一行即可，不用写 XML，也不用操作窗口。
- Charles 只作备份。只有用户明确指定 Charles，或 `command -v mitmdump` 没有结果时才用。用了就只走 `--config` 冷启动，不要打开 Charles 窗口，也不要改用 Computer Use。
- 本轮已经用其中一个跑起来后，不要中途换另一个。要换就停掉当前实例，用新代理完整启动，并说明之前的会话不能当作这次的证据。

先确认版本再套命令：

```bash
mitmproxy --version
/Applications/Charles.app/Contents/MacOS/Charles --version
```

本文核对过 mitmproxy 12.x 的 `--map-local`，以及 Charles 5.2.3 的 `--config`、`--data`、`--headless`。版本更低时先停下来说明，不要猜参数。

## mitmproxy

用 `mitmdump`，不要开 `mitmweb` 窗口来点规则。

```bash
mitmdump \
  --listen-port "$PROXY_PORT" \
  --set confdir="$PROXY_RUN/conf" \
  --save-stream-file "$PROXY_RUN/flows" \
  --map-local "|https://afdconf.baidu.com/afd/platform|$PROXY_RUN/afd-platform.json"
```

- `--set confdir` 指向本轮目录，避免写进 `~/.mitmproxy`。测试机已经信任的证书可以放进该目录。
- 一条 `--map-local` 对应一个 URL 和一个本地文件。第一个字符是分隔符，后面是 URL 和文件路径，所以写成 `|URL|文件`。路径里有 `/` 时不要改用 `/` 当分隔符，末尾也不要再加一个分隔符。
- URL 按正则匹配，query 也写进去。`cmd=306` 要写成 `cmd=306(&|$)`，避免命中 `cmd=3062`。
- 某个接口要走线上时，不给它写 `--map-local`。
- 多个接口就重复传 `--map-local`。实验、普通物料、激励物料要在同一次启动里一起声明。
- 改规则、换文件或恢复线上时，先停掉本轮 `mitmdump`，确认端口消失，再用新参数启动。正在跑的进程不会吃进后补的参数。
- 启动后的 flow 文件只证明这次进程。上一次进程里的请求不要算进来。

本机没有 `mitmdump` 时不要安装到用户环境里，改用 Charles；两个都没有则停下来说明。

## Charles 5.2.3

二进制是 `/Applications/Charles.app/Contents/MacOS/Charles`。

```bash
/Applications/Charles.app/Contents/MacOS/Charles \
  --config "$CHARLES_RUN/charles.xml" \
  --data "$CHARLES_RUN/data" \
  --headless
```

每次改配置都是一次完整冷启动：

1. 先生成下一份 XML，并确认里面的本地文件存在、JSON 能解析。
2. 只退出本轮测试实例，确认进程和监听端口都消失。
3. 用新 XML 替换本轮配置。
4. 再用 `--config`、`--data`、`--headless` 启动，等端口可连后再操作手机。

正在运行的实例不会读取刚改完的 XML。窗口里点出来的规则不会进入下一次 `--config`，所以不要打开窗口补规则。终端导出不够时，只说明缺哪份导出，不用 Computer Use 去界面里看。

不要改 `~/Library/Preferences/com.xk72.charles.config`，也不要改 `~/Library/Application Support/Charles/profiles/default.cfg.xml`。需要注册信息时，只把其中的 `registrationConfiguration` 复制进本轮 XML。测试机已信任的根证书可以复制 `~/Library/Application Support/Charles/ca` 到本轮数据目录。

`Map Local` 用本地文件回放。一条规则对应一个 host、path 和必要的 query。走线上的接口不写规则。

Charles 5.2.3 的 query 是子串匹配。`action=feed&cmd=306` 也可能命中 `cmd=3062`。验收时再核对请求里的 `cmd` 恰好是目标值。实际 query 的参数顺序不同，或目标值后面还有参数时，用抓到的真实 query 更新匹配串。

## 广告实验和物料

手百广告实验响应走 `https://afdconf.baidu.com/afd/platform`。本地文件沿用线上结构：`error_code=0`、`error_message=success`，开关放在 `data.global`。以用户给出的线上响应为模板，只改本轮要验证的开关和 `data.sign`，保留其余字段。

`data.sign` 是客户端判断配置有没有变化的版本号。新增或修改任何开关时都换成新值。它对应下发内容的摘要，本地 mock 不必逐字节重算；改任意一位，并保证和手机已经保存的值不同即可。值相同的时候，代理即使返回了新的 `data.global`，客户端也会跳过更新。

开启组、关闭对照、恢复旧入口各自使用不同的 `data.sign`。只换广告物料、实验响应不变时，保持原来的 `sign`。

| 场景 | host | path | 匹配 |
| --- | --- | --- | --- |
| 实验配置 | `afdconf.baidu.com` | `/afd/platform` | 无 query |
| 普通信息流 306 | `mbd.baidu.com` | `/searchbox` | `action=feed&cmd=306`，以实际抓包为准 |
| 激励视频 | `mbd.baidu.com` | `/newspage/api/getvideoads` | 无 query |

这三项可以分别指定本地文件或走线上，并在一次启动里一起声明。换物料时保持当前实验文件和它的 `sign` 不变。

这类开关在应用冷启时读取，部分开关还会留在当前进程里。代理就绪后按这个顺序做，做完再回到设备步骤进场景：

1. 启动代理，只回放这一轮的实验响应。
2. `adb shell am force-stop <包名>` 后重新启动应用，等新的 `/afd/platform` 返回。
3. 核对响应里的 `error_code`、目标开关和 `data.sign`。
4. 再 force-stop 并冷启一次，让新进程读取刚保存的配置。

恢复线上时，去掉该 host 的回放规则并重新启动代理。确认手机拿到线上响应后，再冷启一次应用。没确认刷新成功时，写明客户端可能还留着本轮实验值。

命中证据至少包含：本次启动之后的新请求、HTTP 200、响应指向选定的本地文件，以及响应 JSON 和该文件一致。走线上时确认没有本地映射。证据只看终端导出的 flow、HAR 或响应 JSON。

## 手百广告打点和计费

打点、计费和实验配置是三条请求。查打点或计费时不要回放这几个 host，让它们走线上，再按同一次操作的时间把请求对上。域名不是固定写死的，先看本次流量；下面是 2026-12-25 鸿蒙手百短小融合评论区首楼的抓包结果。

| 用途 | 请求 | 怎么认 |
| --- | --- | --- |
| 打点 | `POST https://als.baidu.com/clog/clog` | 请求体里的 `da_page`、`da_type`、`da_area` |
| 计费跳转 | `GET https://m.baidu.com/baidu.php?url=…` | HTTP 200，响应是约 400 字节的 `window.location.replace(...)` |
| 三方监测 | 物料里的监测地址 | 域名不固定，可能在百度域名之外 |

`da_type` 以当次抓包为准。这次首楼曝光是 `103`，不带 `da_area`，前后没有 `baidu.php`。点击是 `2`，`da_area` 用现有区域名，例如图片是 `image`。每次点击后 1 秒内有一条 `baidu.php`。曝光没有这条请求，不能把同时间窗里的其他请求算成计费。

没看到 `baidu.php` 时，先在点击前后几秒列出全部 host，不要把计费域名预设成某一个。三方监测地址来自物料，没有站外请求不等于没有计费。留痕只写 host、path、状态码、`da_page`、`da_type`、`da_area` 和响应形态，不写账号、设备标识和落地页地址。
