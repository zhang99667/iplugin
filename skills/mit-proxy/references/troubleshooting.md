# mitmproxy 代理排障参考（纯代理与网络链路）

本页只覆盖 mitmproxy、证书、系统联网探测和手机到 Mac 的网络链路，不涉及任何 App 的业务字段或业务验收结论。

## 1. 手机突然没网 / WLAN 显示“不可上网”

按下面顺序查（只读命令，先取证再改）：

1. 手机当前代理指向哪里、USB 转发还在不在：

   ```bash
   adb -s <serial> shell settings get global http_proxy
   adb -s <serial> reverse --list
   adb -s <serial> shell ip -f inet addr show wlan0
   ipconfig getifaddr en0
   ```

2. 对照三种典型根因：

   | 现象组合 | 根因 | 处理 |
   | --- | --- | --- |
   | 手机代理是 `127.0.0.1:<port>`，但 `reverse --list` 为空 | USB 拔插、`adbd` 重启或手机重启清空了 `adb reverse`，手机请求打到手机自身端口（无人监听） | 重插 USB 后重跑 `connect-phone --mode reverse`，或切 `--mode wifi`（手机到 Mac 可达时），或先关手机代理恢复网络 |
   | 手机代理是 `<MacIP>:<port>`，手机 ping 不通或 TCP 连不上该 IP/端口 | 手机 Wi-Fi 与 Mac 不在同一可路由网段，或跨网段路由/隔离阻断（`ECONNREFUSED` 或超时） | 用 `connect-phone`（先实测可达才改手机代理，auto 会回退 `adb reverse`）；不要未测可达就强行写 `http_proxy` |
   | 手机能连到代理，但 WLAN 仍显示不可上网，`dumpsys connectivity` 出现 `PARTIAL_CONNECTIVITY` / `isUsable: false` | Android `NetworkMonitor` 的 HTTPS `generate_204` 探测不信任 mitmproxy CA | 确认 `ignore-hosts` 已放行系统探测域名（本 Skill 默认放行）；必要时重启本实例让规则生效 |

3. 验证 `NetworkMonitor` 探测详情：

   ```bash
   adb -s <serial> logcat -d -t 1500 | rg 'NetworkMonitor|validation'
   adb -s <serial> shell dumpsys connectivity | rg -i 'VALIDATED|PARTIAL_CONNECTIVITY|isUsable'
   ```

   - 若日志里 `PROBE_HTTPS ... Probe failed ... CertPathValidatorException: Trust anchor ... not found`，而 `PROBE_HTTP ... ret=204` 正常，就是 HTTPS 系统探测被解密后证书不信任导致的，用 `--ignore-host` 放行对应探测域名即可，不用动手机 CA。
   - 应急手动恢复手机上网（确认不需要再走代理时）：`adb -s <serial> shell settings put global http_proxy :0`。**关代理的正确顺序永远是先改回手机代理、再停 Mac 代理进程。**

## 2. 直播 FLV / 长连接视频 / 大响应卡住或 0 字节

典型表现：播放器连得上但一直 loading，几十秒后报连接超时，随后出现错误浮层，界面上点的位置实际落在错误层上。

- 根因：mitmproxy 默认 `stream_large_bodies` 为空（不流式转发），会等响应体完整收完再发给客户端。直播 FLV 等无限流永远不会收完，客户端在内部超时前收不到任何字节。
- 诊断对照实验（用同一个流地址对比直连和走代理 6 秒内的首字节与字节数）：

  ```bash
  URL='<流地址>'
  # 直连对照（curl 测直连没有走代理，不用改 --noproxy）
  curl -o /dev/null -sS --max-time 6 -w 'direct: code=%{http_code} ttfb=%{time_starttransfer}s size=%{size_download}\n' "$URL"
  # 强制经代理对照（--noproxy '' 防止 NO_PROXY 绕过代理）
  curl --noproxy '' -x http://127.0.0.1:<port> -o /dev/null -sS --max-time 6 \
    -w 'proxy: code=%{http_code} ttfb=%{time_starttransfer}s size=%{size_download}\n' "$URL"
  ```

  若直连 `ttfb` 零点几秒且有 MB 级字节、走代理 `size=0`，即为代理缓冲问题。也可用本 Skill 的 `verify --stream-check "$URL"` 直接断言。
- 修复：本 Skill 默认设置 `--set stream_large_bodies=64k`（`mit-proxy.json` 的 `stream_threshold` 可调，`restart` 时生效）。注意对流式转发的响应体不能再靠 `response` hook 整体修改。
- 若只想彻底绕过某些媒体/推流域名不解密也不经过 HTTP 转发，给这些域名加 `--ignore-host '<host正则>'`（直连透传）。

## 3. `map_local` 没命中或行为异常

- **验证请求被绕过代理**：测试地址是 `127.0.0.1` / `localhost` / `.local` 时，`curl` 与 Python `urllib` 默认的 `NO_PROXY` / macOS 系统代理例外会直接绕过代理，表现为“请求成功、但代理 flow 数没增加”。本 Skill 的 `verify` 已内置防绕过处理（HTTP 强制 absolute-form 发到代理端口，HTTPS 强制 CONNECT，手机 curl 带 `--noproxy ''`）。
- **格式与匹配语义**：
  - 传给脚本的格式为 `URL正则::本地文件路径`，脚本转换成 mitmproxy 的 `<sep>正则<sep>路径`（前导分隔符，末尾不加）。
  - mitmproxy URL 匹配默认按 `re.search` 搜索完整 `pretty_url`（含 `http(s)://` 和 query）。想精确匹配整条 URL 时自己加 `^...$` 锚点；带 query 时用 `(\?.*)?$` 或 `(&|$)` 收口，避免参数名前缀误匹配。
  - 路径包含 `/` 时不要用 `/` 当 mitmproxy 分隔符（脚本已自动选分隔符规避）。
- **连接策略导致上游先超时**：mitmproxy 默认 `connection_strategy=eager`，收到 `CONNECT` 就先向上游建连，上游不可达时连 `map_local` 都会超时。本 Skill 默认设置 `connection_strategy=lazy`，先跑本地映射，命中后不连接上游。
- **改文件不重启、改规则要重启**：
  - 只改映射目标文件内容：`map_local` 每次请求重读文件，无需重启代理。
  - 改映射规则本身（URL 正则或文件路径）、端口、`ignore-hosts` 等启动参数：进程内不会自动吃新 CLI 参数，用 `restart` 重启本实例。
  - 新进程重启后，上一个进程的 flow 文件不要算作本轮命中证据（本 Skill 默认每次启动用 `<work-dir>/flows.mitm` 重新写流，索引追加在 `flows.jsonl`，判断时请按时间戳过滤到本次 `started_at` 之后）。
- **客户端自身缓存或版本字段跳过更新**：代理返回了新内容，但客户端按响应内的版本/摘要字段（常见为 `sign` 之类字段）与本地持久化值比对，相同则不更新。这属于业务协议：由调用方在生成 mock 文件时刷新该字段，并触发客户端重新拉取。代理侧只能证明“发出的字节与本地文件一致”（用 `verify --expect-map` 确认这一点即可区分责任）。

## 4. HTTPS 证书报错 / 只看到 CONNECT

先分清三类不同原因，处理方式完全不同：

| 表现 | 原因 | 处理 |
| --- | --- | --- |
| 报错对象是系统联网探测域名（`connectivitycheck.*`、`connectivity.samsung.*`） | 系统探测不信任用户 CA | `ignore-hosts` 透传（默认已配），不要反复重装证书 |
| 报错对象是普通 App 接口，`Client does not trust the proxy's certificate`，且该设备从没装过当前 CA | 手机未信任当前 confdir 使用的 CA | 让流量经过代理后浏览器开 `http://mitm.it` 安装证书（iOS 还需开启证书完全信任）；Android 部分 App 不信任用户 CA，需 Debug/可抓包配置 |
| 同一台手机昨天能抓、今天突然握手失败，或换了新 `work-dir` 后全部握手失败 | `confdir` 里生成了全新的 CA（和旧的 SHA-256 不同），手机信任的还是旧证书 | 本 Skill 默认 `--reuse-ca-from ~/.mitmproxy` 且 `work-dir/conf` 内 CA 文件跨重启保持不动；检查手机信任的证书指纹与 `<work-dir>/conf/mitmproxy-ca-cert.pem` 是否一致 |

查看 CA 指纹对比：

```bash
openssl x509 -in "<work-dir>/conf/mitmproxy-ca-cert.pem" -noout -fingerprint -sha256 -subject
openssl x509 -in ~/.mitmproxy/mitmproxy-ca-cert.pem -noout -fingerprint -sha256 -subject
```

若目标 App 自身做了证书固定（SSL pinning），即使系统信任 CA 也会拒绝连接（常见报错 `tls alert certificate unknown` / `certificate pin failure`）。代理层解法是 `--ignore-host '<pinning域名正则>'` 让该 host 直连透传（放弃查看其 HTTPS 内容）；是否允许绕过业务抓包由调用方决定。一旦只透传不解密，该 host 在 `flows.jsonl` 里不会有普通 HTTP 响应记录。

## 5. 端口、进程与持久化注意事项

- **后台进程被回收**：`nohup cmd &` 或普通 `... &` 在自动化 exec 会话退出时可能被进程组清理一起杀掉。本 Skill 统一用 `launchctl submit`（标签 `local.mit-proxy.p<port>`）托管，并用 `/usr/bin/script -qF` 包裹保证控制台日志实时写盘。
- **不要直接杀 `mitmweb`/`mitmdump` 后只清手机一半状态**：手动排障时，若用了本 Skill 启动的实例，优先用 `mit_proxy.py stop --work-dir ...`（它按安全顺序处理手机代理和 `adb reverse`）。只有在脱离脚本直接操作时才手工保证“先恢复手机代理，再停进程”。
- **不要覆盖 `~/.mitmproxy/config.yaml` 或默认启动占用 8888**：避免和别人的 Charles / 日常抓包打架。脚本全部用 `--set confdir=<work-dir>/conf` 和命令行参数，不写全局配置。
- **macOS 局域网 IP 变化**：Mac 换网或重连 Wi-Fi 后 `en0` IP 可能变化；Wi-Fi 代理模式下若手机突然不通，先查 `ipconfig getifaddr en0`，用 `connect-phone --mode auto --host-ip <新IP>` 重新接入（或退回 `reverse`）。
