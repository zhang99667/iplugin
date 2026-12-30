# 代理联调说明（业务侧交接与备选）

本页说明 `device-test` 在联调中怎么准备输入、调用 `mit-proxy` skill，以及怎么读回代理证据。mitmproxy 的启动参数、进程托管、手机代理链路与安全恢复只由 `mit-proxy` skill 维护，这里不复制命令细节。

## 职责分界

- **交给 `mit-proxy` skill 的**：mitmproxy 启停与重启、端口冲突保护、`map_local` 回放、流式大响应转发、CA 与联网探测透传、抓包落盘与响应导出、Android 手机 Wi-Fi / `adb reverse` 代理接入、`stop` 时先恢复手机原代理再停进程。
- **留在 `device-test`（或对应业务文档）的**：本地 mock 文件生成哪些字段、开关值与版本字段怎么改、改完配置要不要冷启以及冷启几次、业务接口参数核对、打点与计费口径、最终测试结论。

具体业务主题见对应文档；当前手百广告实验、物料和打点计费口径见 [手百广告联调业务说明](business/baidu-ads.md)。新增其他业务主题时在 `references/business/<domain>.md` 新建，不把业务段落加回本文件。

## 调用 `mit-proxy` 的交接契约

### 1. 业务侧先备好本地文件

- 文件在调用代理前生成并通过 JSON 解析校验（或目标格式本身的合法性校验）。路径用绝对路径；中文和空格路径 `mit-proxy` 脚本支持。
- 业务要求的版本/签名等防缓存字段在生成文件时改好。代理只负责把文件字节原样返回，不会替业务刷新版本字段。

### 2. 给 `mit-proxy` 的参数要点

- `--work-dir`：放在本轮证据目录下（例如 `<本轮证据目录>/mitm/`），不同轮次或并行实例分开目录。
- `--port`：默认 8889，显式避开 8888（Charles 常用端口）以及用户已在使用的其它代理实例；端口被占时让 `mit-proxy` 报错返回，由人决定换端口或处理占用者。
- `--map-local`：格式是 **`URL正则::本地文件路径`**（用 `::` 分隔，不要写成原生 mitmproxy 的 `|URL|文件`，也不要写成 `URL=文件` 让 query 里的 `=` 混淆切分）。URL 是正则且包含 query 时注意收口，例如 `id=123(&|$)`，避免 `id=123` 命中 `id=1230`；正则末尾加 `$` 锚点。
- `--save-body`：需要直接把响应 JSON 拿出来核对字段时，传入匹配目标接口 URL 的正则，响应体会导出到 `<work-dir>/bodies/` 并在 `flows.jsonl` 里记录 `body_file`。
- 手机接入：Android 优先 `--mode auto`（自动测 Wi-Fi 可达性，不可达时回退 USB `reverse`）；要走线上不映射的接口不写进 `--map-local`。
- 授权边界：回放改响应、设置手机代理、清理应用数据、强杀冷启应用都属于改变测试状态的操作，按用户授权执行。

### 3. 验证与业务生效顺序

1. 调 `mit-proxy start` 启动代理并接入手机（或在接入前先用 `verify` 在 Mac 侧自检）。
2. 调 `mit-proxy verify`：对回放接口用 `--expect-map <URL>` 确认代理实际返回的字节与本地文件 SHA-256 一致；对有流式媒体的场景用 `--stream-check <URL>` 确认流没被缓冲卡死。必要时加 `--from-phone --device <serial>` 从手机真实代理链路再验一遍。
3. 确认代理已生效后，再按具体业务文档的冷启/生效顺序操作应用（手百广告见 [手百广告联调业务说明](business/baidu-ads.md)），并核对本次新增请求里的业务参数。
4. 结束本轮测试时调 `mit-proxy stop --work-dir <dir>`。它会先恢复手机原代理并清理本实例的 `adb reverse`，再停止 Mac 代理。如果它返回手机离线未能恢复的 `warning`，必须把恢复手机代理的方法告诉用户。

## 从 `mit-proxy` 产物核对证据

`flows.jsonl` 每行一条 JSON 事件（无需解析 `.mitm`）：

- `event: "response"`：含 `ts`、`method`、`url`、`host`、`client_ip`、`status_code`、`content_type`、`body_bytes`、`body_streamed`、`body_file`、`error`。
- `event: "error"`：连接或 TLS 失败的错误摘要（如证书不受信任、客户端提前断开）。

核对业务命中时同时满足：

1. `ts` 在本轮代理启动之后（用 `status` 或 `mit-proxy.json` 的 `started_at` 界定时间窗；`flows.jsonl` 在同一 `work-dir` 重启后会追加，不能混入旧进程记录）。
2. 请求来自目标设备（多设备同时连代理时用 `client_ip` 或手机代理设置核对来源），URL/method/query 与目标接口一致。
3. 回放场景：HTTP 200，且 `verify --expect-map` 或 `bodies/` 导出文件证明响应内容与选定 mock 文件一致；走线上场景：确认该 URL 不在 `--map-local` 规则覆盖内，且实际返回了线上响应。
4. 原始 flow 会话文件 `<work-dir>/flows.mitm` 保留作完整复核；需要面板查看或深度回放时可用 `mitmweb` / `mitmdump -r` 读取（读取别的会话不要当作本轮新请求证据）。

代理未看到请求不等于客户端未发出请求：交叉验证要求见 [断点与证据关联](debugger-and-evidence.md)。

## Charles 5.2.3 备选（非 mitmproxy 时才用）

只有用户明确指定 Charles，或本机 `command -v mitmdump` 不存在时才用 Charles。用了 Charles 就只走终端 CLI 的 `--config` 冷启动，不打开窗口改规则，不用 Computer Use 点界面，也不要改 Mac 系统代理。

- 二进制：`/Applications/Charles.app/Contents/MacOS/Charles`（先用 `--version` 核对；本文核对过 Charles 5.2.3 的 `--config`、`--data`、`--headless`）。
- 冷启动形式：

  ```bash
  /Applications/Charles.app/Contents/MacOS/Charles \
    --config "$CHARLES_RUN/charles.xml" \
    --data "$CHARLES_RUN/data" \
    --headless
  ```

- 每次改规则都是完整冷启动：先生成并校验本轮 XML（确认引用的本地文件存在、JSON 可解析）→ 只退出本轮测试实例并确认进程与端口消失 → 用新 XML 替换本轮配置 → 带 `--config`、`--data`、`--headless` 重启，端口可连后再操作手机。正在运行的实例不会读取刚改完的 XML。
- 不改 `~/Library/Preferences/com.xk72.charles.config` 和 `~/Library/Application Support/Charles/profiles/default.cfg.xml`。需要注册信息时只把 `registrationConfiguration` 复制进本轮 XML；测试机已信任的 Charles 根证书可复制 `~/Library/Application Support/Charles/ca` 到本轮数据目录。
- Charles 的 Map Local query 是子串匹配，例如 `id=123` 也可能命中 `id=1230`；写匹配串时注意后续参数边界，并用抓到的真实 query 核对实际请求。走线上的接口不写 Map Local 规则。
- 本轮已经用 mitmproxy 跑起来后不要中途换 Charles；要换先完整停掉旧实例并用新代理重启，说明之前的会话不能作为本次证据。会话导出只用本轮实例自己的导出到本轮目录。
- 遇到直播或长流疑似被代理缓冲卡顿时，先用直连对照法确认是否为代理转发问题；本 Skill 若需排查 mitmproxy 的流式缓冲差异，可借助 `mit-proxy` 的 `stream_large_bodies` 配置做对照。
