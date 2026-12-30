---
name: mit-proxy
version: 0.1.0
description: 负责 mitmproxy 代理本身的启动、停止、重启、map_local 本地映射、流式转发、抓包导出、HTTPS 透传与手机代理链路接入和安全恢复。用户要求起一个 mit 代理、map_local 到本地文件、抓包看请求、配置手机走 8889 等端口代理、排查代理导致的断网/直播或长连接卡死/TLS 握手失败、或关掉代理并恢复手机网络时使用。只处理代理与网络转发，不包含业务开关含义、业务 mock 字段或验收判断。
tags: [mit-proxy, mitmproxy, mitmdump, mitmweb, map_local, proxy, capture, stream, adb, http_proxy]
---

# mit-proxy（纯代理层）

只负责 mitmproxy 与设备到代理之间的网络链路。调用方（如 `device-test` skill 或用户）准备好本地映射文件、URL 正则和验证目标后交给本 Skill；代理侧只保证按规则转发或回放、抓包可导出、手机网络链路健康，并在结束时安全恢复。

## 能力边界

- 负责：mitmproxy（`mitmdump` / `mitmweb`）生命周期与常驻托管、`map_local`、流式大响应转发、TLS 透传域名（`ignore_hosts`）、CA 复用与隔离配置目录、抓包二进制（`.mitm`）与可 grep 的 `flows.jsonl` / 响应体导出、Android 手机 Wi-Fi / `adb reverse` 代理接入与恢复、代理自检。
- 不负责：本地映射文件里写什么字段、开关值设多少、响应内版本/签名字段（如 `sign`）叫什么或怎么算、修改后业务配置何时在客户端生效（冷启/缓存语义）、业务用例是否通过、Charles 的配置操作。这些由调用方或对应业务 skill 处理。
- 不自动安装 mitmproxy 或 adb；缺二进制时停下来说明。默认不改 Mac 系统代理，默认不占 Charles 常用的 8888 端口，端口冲突时不杀别人的进程。

## 脚本位置与依赖

管理脚本为 `<skill-dir>/scripts/mit_proxy.py`（`<skill-dir>` 即本 `SKILL.md` 所在目录）。脚本只用 Python 3 标准库运行，无需向系统 Python 安装 `mitmproxy` 包；随附的 `flow_export.py` 由 mitmproxy 自身运行时加载。

脚本通过 `launchctl` 标签 `local.mit-proxy.p<port>` 托管代理进程，父终端或自动化会话退出后不会把代理带走。配置写在 `<work-dir>/conf`（隔离 `confdir`），首次启动复用 `~/.mitmproxy` 里已有的 CA 证书复制到该目录，不污染全局 `~/.mitmproxy/config.yaml`，也不会每次重启生成新 CA。

## 标准流程

### 1. 启动代理（默认只起 Mac 代理，不动手机）

`--map-local` 的格式是 `URL正则::本地文件路径`（可多次传）。**用 `::` 分隔而不要用 `=>`**：`::` 不含 shell 特殊字符，单双引号内都不会被 zsh 展开；正则末尾可带 `$` 锚点，路径可含空格和中文。

```bash
python3 "<skill-dir>/scripts/mit_proxy.py" start \
  --work-dir "/abs/path/to/round-evidence/mitm" \
  --port 8889 \
  --map-local '^https://api\.example\.com/config(\?.*)?$::/abs/path/mock-a.json' \
  --map-local '^https://api\.example\.com/item\?id=123(&|$)::/abs/path/mock-b.json' \
  --save-body 'api\.example\.com/'
```

- 默认引擎是 `mitmdump`（后台无窗口）。用户要看 Web 面板时加 `--engine mitmweb`（脚本自动带 `--no-web-open-browser`、面板绑定 `127.0.0.1:8081`，用 `--web-port` 改端口），启动返回 JSON 的 `web_url` 就是带 token 的面板地址。
- 默认已带 `--set stream_large_bodies=64k` 和 `--set connection_strategy=lazy`，并默认把 Android / 三星 / 华为荣耀系统联网探测域名放进 `ignore-hosts` 透传。一般不要关掉这些默认值（原因见 [排障参考](references/troubleshooting.md)）。
- `--save-body` 是把匹配 URL 的响应体额外导出到 `<work-dir>/bodies/`（用于直接读 JSON 核对）；不传也会把所有请求的元信息实时追加到 `<work-dir>/flows.jsonl`，并完整记录到 `<work-dir>/flows.mitm`。
- 每个并发实例使用不同的 `--port` 和 `--work-dir`。若端口已被占用，脚本会报错并列出占用进程，**不会杀掉占用进程**；确认是别的实例后再决定换端口还是让对方停掉。

### 2. 接入手机代理（按用户授权执行）

Android 用脚本接入（多台设备在线必须传 `--device <serial>`）：

```bash
python3 "<skill-dir>/scripts/mit_proxy.py" connect-phone \
  --work-dir "/abs/path/to/round-evidence/mitm" \
  --mode auto \
  --device "<serial>"
```

- `--mode auto`（推荐）：先试 Wi-Fi 直连 Mac 局域网 IPv4（设置前会从手机侧实测经该地址代理端口能否通，不通**不会改手机代理**，auto 自动回退 USB `adb reverse`）；用户明确要 Wi-Fi 直连用 `--mode wifi`，明确要 USB 转发用 `--mode reverse`。
- 也可在 `start` 时直接传 `--phone-mode auto --device <serial>` 一步完成。
- USB `adb reverse` 模式下，USB 拔插、`adbd` 重启或手机重启都会清空 `reverse`；一旦手机代理还是 `127.0.0.1:<port>` 就会断网。USB 断连后若手机需要继续有网，优先切 `--mode wifi` 或停止并恢复代理。
- 非 Android 设备（iOS / 鸿蒙）：脚本不自动改其系统代理；让它们在 WLAN 手动代理里填手机可达的 Mac IP 与 `--port`（同一可互通网段），HTTPS 解密需安装并信任 CA（路径 `<work-dir>/conf/mitmproxy-ca-cert.pem`，或经代理浏览器访问 `http://mitm.it` 下载；iOS 还需在“证书信任设置”开启完全信任）。有 SSL pinning 的域名只能 `--ignore-host` 透传或不解密。

### 3. 验证代理真的生效

改完配置或刚启动后，用脚本自检（**不要自己随手跑 curl 验证 `127.0.0.1` 目标**：`curl` 和 Python `urllib` 默认有 `NO_PROXY`/系统绕过列表，会绕过代理直连导致误判）：

```bash
# 在 Mac 侧经 127.0.0.1:<port> 验证（强制走代理，不受 NO_PROXY 影响）
python3 "<skill-dir>/scripts/mit_proxy.py" verify \
  --work-dir "/abs/path/to/round-evidence/mitm" \
  --expect-map 'https://api.example.com/config?from=app' \
  --url 'https://api.example.com/health' \
  --stream-check 'http://media.example.com/live/sample.flv'

# 或直接从 Android 手机经手机当前 http_proxy 发起验证
python3 "<skill-dir>/scripts/mit_proxy.py" verify \
  --work-dir "/abs/path/to/round-evidence/mitm" \
  --from-phone --device "<serial>" \
  --expect-map 'https://api.example.com/config?from=app' \
  --timeout 15
```

- `--expect-map URL`：用 URL 正则反查对应的本地映射文件，断言 HTTP 200 且响应体 SHA-256 与该文件逐字节一致。
- `--url URL`：断言请求经代理拿到 HTTP 响应（状态码 > 0）。
- `--stream-check URL`：断言超时时间内能收到首批字节（用于确认直播/长连接流没有被缓冲卡死）。

### 4. 修改规则与重启

- **只改 `map_local` 指向的本地文件内容**：mitmproxy 每次请求重新读取文件，**不需要重启代理**。但文件里的版本/签名字段是否影响客户端更新属于业务逻辑，由调用方判断。
- **改映射 URL 规则、增删 `--ignore-host`、换端口或换引擎**：用 `restart`（只传 `--work-dir` 和要覆盖的参数，其余沿用 `mit-proxy.json` 里记录的上次配置）：

```bash
python3 "<skill-dir>/scripts/mit_proxy.py" restart \
  --work-dir "/abs/path/to/round-evidence/mitm" \
  --map-local '^https://api\.example\.com/config::/abs/path/mock-new.json'
```

- 查询状态：`python3 "<skill-dir>/scripts/mit_proxy.py" status --work-dir "<dir>"`。

### 5. 停止与恢复网络（安全顺序）

```bash
python3 "<skill-dir>/scripts/mit_proxy.py" stop --work-dir "/abs/path/to/round-evidence/mitm"
```

- `stop` **先恢复手机原代理**（并清理本实例添加的 `adb reverse`），**再停止 Mac 代理进程**，防止代理停了手机仍指向代理端口导致全网断网。
- 若用户中途已手动改过手机 `http_proxy`（不再是本实例写入值），脚本不会覆盖用户设置，并在输出里说明；需要强制恢复原值时传 `--force-restore-phone`。
- 若 `stop` 时手机未通过 adb 连接，脚本会在 JSON 的 `warning` 中给出手机手动恢复方式；必须把这条风险转告用户。
- 默认不加 `--no-restore-phone`。抓包文件、`flows.jsonl` 和导出响应保留在 `--work-dir` 中不删除。

## 出问题时的处理顺序

代理/手机出现断网、直播或视频卡死、HTTPS 握手失败、`map_local` 没命中或代理未看到请求时，先读 [排障参考](references/troubleshooting.md)，按其中的对照步骤定位，不要反复盲杀进程或重装证书。
