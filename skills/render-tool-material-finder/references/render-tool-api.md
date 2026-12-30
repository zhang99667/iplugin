# Render Tool 同源接口公共执行通道

NativeAds、Trace、Workbox 和映射/特征/选项查询默认都通过本通道调用接口。本文件只负责“如何在已登录 Edge 里发同源请求并安全拿回裁剪结果”；各业务参数与流程分别见：

- Trace 查询、轮询、报告与结果：[render-tool-trace-api.md](render-tool-trace-api.md)（默认 API）
- NativeAds 元数据接口：[render-tool-nativeads-api.md](render-tool-nativeads-api.md)
- Workbox 物料与测试桩接口：[render-tool-workbox.md](render-tool-workbox.md)
- 编码、广告位与特征映射中的 `/api/feature`、`/api/getPlaceMap`：[render-tool-mappings.md](render-tool-mappings.md)

## 先避开两个已实测的坑

1. **不要直接在 `tab.playwright.evaluate` 或 `locator.evaluate` 里写 `fetch`**。Browser Use 的 `evaluate` 官方定义就是 `read-only page scope`，运行时会用只读代理包装 `window`/`document`。实测里面没有 `fetch`、`XMLHttpRequest`、`performance` 和 `document.createElement`（分别报 `TypeError: fetch is not a function`、`XMLHttpRequest is not a constructor` 等）。这不是 Edge 页面不能调接口，而是该执行环境屏蔽了网络 API。同样不要在 `evaluate` 里创建 `<script>` 标签绕过沙箱——`createElement` 也被屏蔽了。
2. **同源 `fetch` 不是“外部客户端重放”**。在已登录 `https://render.baidu-int.com` 页面主世界调用 `fetch("/api/...", {credentials: "same-origin"})`，Cookie 由浏览器自动附加且全程不离开浏览器。它和页面自己发出的请求等价，不需要把任何凭据拿出来。

## 凭据边界（精确范围，不作为回退 UI 的理由）

- 默认在已确认的 `https://render.baidu-int.com` 页面主上下文发相对同源地址 `/api/...`（公共脚本已校验 `location.origin` 和 URL 前缀，`credentials: "same-origin"`，且 `redirect: "error"` 防止 302 追到登录域）。
- “禁止把 Cookie/token 交给外部客户端重放”只约束以下行为：向用户索要 Cookie/token；读取 `document.cookie`；调用 CDP 的 `Network.getCookies`、`Network.getAllCookies`、`Storage.getCookies`；导出 Cookie jar / `storageState`；把 Cookie、token、鉴权头复制给 shell `curl`、外部 Python/Node 脚本、另一个浏览器 profile 或非 Render Tool 域名；把凭据写进文件、日志或回复。
- 上述边界**不限制页内同源 `fetch`，也不是改点页面控件的理由**。遇到 401/403、HTML 登录页或重定向失败（`redirect: "error"`），先让用户在正常浏览器会话里登录一次；仍失败就停止说明阻塞，绝不抓 Cookie 去 `curl` 重试。

## 路径 A（默认首选）：CDP `Runtime.evaluate` 在页面主世界跑 `fetch`

Edge 的 `extension` 类型标签页支持官方 `cdp` capability。原始 `Runtime.evaluate` 不传 `contextId`，直接在页面主世界执行，拥有原生 `fetch`；`render-api.js` 内置了请求构造、业务 `errno` 判断和白名单投影，完整原始响应不会跨工具边界回传。

### 准备页面上下文（不点表单）

复用 Edge 中任意一个已登录的 `https://render.baidu-int.com` 页面（`/trace`、`/nativeadsMetimaterial`、`/workbox` 均可，同源 Cookie 共享）。不要导航掉用户正在看的标签页状态。没有可用标签页时，用 `browser.tabs.new()` 新建一个打开普通入口（如 `https://render.baidu-int.com/trace`）一次即可——**只提供同源页面上下文和登录态，不需要点“创建查询任务”、选时间下拉或点查询**。得到句柄后记为 `tab`。

### 加载脚本与调用骨架（在 `cua_repl` / 浏览器 JS REPL 中执行一次）

`<SKILL_DIR>` 替换为本次读取的 `SKILL.md` 所在目录的绝对路径（不要写死插件版本号）：

```js
var fsMod = await import("node:fs");
var vmMod = await import("node:vm");
var skillDir = "<SKILL_DIR>"; // 本次 SKILL.md 所在目录的绝对路径
// 用 vm 沙箱加载脚本，并用 var 持久化（REPL 顶层重复 const 会触发重声明告警）。
var renderApi = vmMod.runInNewContext(
  fsMod.readFileSync(skillDir + "/scripts/render-api.js", "utf8") + "\nrenderApi;",
  {URL, URLSearchParams},
);
var createRenderClient = vmMod.runInNewContext(
  fsMod.readFileSync(skillDir + "/scripts/render-client.js", "utf8") + "\ncreateRenderClient",
  {URL, URLSearchParams, renderApi},
);

// tab 是 https://render.baidu-int.com 下的标签页句柄。
// browser 供路径 B 使用：await cua.getBrowser({id: browserId}) 或 agent.browsers.get(browserId)。
// 若用 browser.tabs.get(id) 获取 tab，可避免 cua.getTab 自动输出初始 AX 树。
var rtClient = createRenderClient({tab, browser, vm: vmMod});
await rtClient.ready;
var callApi = async function callApi(opts) { return await rtClient.callApi(opts); };
```

`callApi` 由已测的 `scripts/render-client.js` 驱动，自动完成：**优先路径 A（CDP `Runtime.evaluate` 页面主世界 `fetch`）；CDP 未开启、不支持或单次只读 GET 通道抖动时，只读 GET 自动走路径 B（复用一个本客户端自有的同源辅助标签页），无需手工切换**。任务结束或需要清理时调用 `await rtClient.close()`：它只会关闭本客户端自己创建的辅助页，绝不触碰用户标签页。若中途用户开启了 Full CDP 或主标签页已更换，先 `await rtClient.close()` 再创建一个新 `rtClient`。

返回约定（所有 `mode` 统一）：

- 只有 `res.ok === true` 时 `res.data` 才有效，且 `data` 已经是白名单裁剪结果。
- `res.ok === false`（HTTP 错误、HTML 登录页、`errno !== 0`、网络失败、结构不符）**没有任何空列表 `data`**，不能当成“0 条记录”“列表里没有已有任务”或“未命中”。
- **绝不打印 `expression` 或请求 `body` 原文**：`buildFetchExpression` 会把 `cuid` 等条件编码进 `expression`/`body` 字符串，打印它们等于泄露设备标识。调试只输出 `callApi` 返回的白名单对象、`stage`、`errno`、`errmsg`。
- **一次 `callApi` 只发一个接口请求**。轮询间隔在 REPL 外层用 `await tab.playwright.waitForTimeout(ms)` 实现，串行候选也在外层逐个执行；不要把几分钟的 `sleep` + 循环塞进一次 `Runtime.evaluate`（会触发 CDP 命令超时，且无法区分任务是否已受理）。任何 POST 都绝不自动重发。

### `render-api.js` 的模式速查

| `mode` | 适用接口 | `args`（除注明外可省） | 成功时的 `data` |
| --- | --- | --- | --- |
| `user-info` | `GET /api/user-info` | `{}` | `{name, userName}`（不含 `deviceMap`） |
| `task-list` | `GET /api/trace-task` | `expected?`, `excludeIds?`（字符串数组，传入才计算 `newInPage/newMatches`）, `limit?`（默认 20，最大 200） | `{current, total, pageCount, tasks, matchedInPage, matches, newInPage, newMatches, truncated}` |
| `task-detail` | `GET /api/trace-task?id=...` | `rowExpected?`, `limit?`（默认 50，最大 500） | `{task, state, stateText, done, failed, terminal, progress, counts, filteredCount, returnedRows, truncated, rows}` |
| `trace-mt` | `GET /api/getTraceMtDetail` | `index?`（默认 0）, `expected?`（`ideaId/placeId/mts/cmatch`） | `{found, adCount, index, ad, match?}` |
| `nativeads-page` | `GET /api/getMtDetail?mode=all...` | `{page}`（必填，须等于响应 `info.current`） | `{current, total, rows}`（已裁剪，**不要再传给 `nativeAds.readPage`**） |
| `nativeads-detail` | `GET /api/getMtDetail?mode=oneWithExtInfo...` | `expected?`（`ideaId/placeId/mts/cmatch`） | 行标量字段 + `match?`（在页内核对 `req.ads`，不传出 `req`） |
| `place-map` | `GET /api/getPlaceMap` | `placeId`/`cmatch`/`srcId`/`productId` **至少一个** + `limit?` | `{totalMatched, returned, truncated, rows}` |
| `feature` | `GET /api/feature` | `{keyword}`（必填） + `limit?` | `{totalMatched, returned, truncated, rows}` |
| `options` | `GET /api/nativeads-getMetiMtCat` 等选项 GET | `limit?`（默认 50） | 有界 `items` 或 `groups` 及 `dataKeys`，不回传大对象 |
| `errno` | `POST /api/trace-task`、Workbox POST、`DELETE /api/trace-task` | `{}` | `{}` 或 `{id}`（仅当响应确实带 ID） |

`task-list` 的 `expected` 支持 `_id, creator, mode, pattern, state, cuid, ideaId, placeId, mtId, adTitle, startTime, endTime, minCreateTimeMs`；其中 `cuid` **只在页内比较，绝不写进返回对象**。`startTime/endTime` 自动按时间戳对齐 ISO 字符串、epoch 毫秒或站点本地无时区格式。`task-detail` 的 `rowExpected` 支持 `traceId, ideaId, placeId, mtId, adTitle, index`；返回行不含 `cuid/baiduid/userId`。

NativeAds 的地址继续用 `scripts/nativeads.js` 生成（同样用 `vmMod.runInNewContext(fsMod.readFileSync("<SKILL_DIR>/scripts/nativeads.js", "utf8") + "\nnativeAds;", {URL, URLSearchParams})` 加载并赋给 `var nativeAds`，调 `nativeAds.list(filters, pn)` / `nativeAds.detail(row)`），再传给对应的 `nativeads-page` / `nativeads-detail` 模式。

如果 REPL 状态被重置导致 `renderApi`/`vmMod` 变量丢失，重新执行一次上面的加载代码即可。

### 自定义单次页内逻辑（仅内置 mode 不够时）

若 Workbox 连接需要先在页内读取 `req`/`sourceJSON`、在内存里拼好 `connect-stub` 请求体再 POST（避免大对象跨工具边界来回传），可在路径 A 的 `cdp.send("Runtime.evaluate", ...)` 里写一个自包含 async IIFE：**先检查 `location.origin === "https://render.baidu-int.com"`，用 `JSON.stringify` 作为数据嵌入参数，`credentials: "same-origin"`，只在返回前投影状态码、白名单 ID/字段**。不要把用户输入直接拼进表达式字符串。

### Full CDP 开关与权限分流

- Edge 扩展标签页支持 `cdp` capability，但 Full CDP 还需要在 Codex 配置目录的 `browser/config.toml` 中开启：`full_cdp_access_enabled = true`（或在 Browser settings 中开启 Full CDP access）。`<CODEX_HOME>` 通常是 `~/.codex`，其他运行时按实际 Codex 配置目录。
- 报 `Full CDP access is disabled in browser config` 或当前 tab 没有 `cdp` capability：这是**通道未启用**，不是安全拒绝，也不是业务失败。向用户说明一次开启该开关后即可全程页内 `fetch`；agent 代写配置前必须征得用户明确同意，不擅自修改安全开关。未开启时按下面的路径 B（GET）和路径 C（仅非写不可的写操作单步）继续推进能推进的部分。
- 若报 `browser security policy`、`denied`、`declined`、企业策略禁止或用户拒绝授权：这是**安全/权限拒绝**。禁止换辅助标签页、换域名或 UI 去绕过同一个被拒绝的动作，停止并如实说明。来源授权弹窗按浏览器正常授权流程处理。

## 路径 B（CDP 未开启时的只读 GET 兜底：同源辅助标签页 + 分片解析）

适用所有**只读 GET**：Trace 任务列表、任务详情/报告、原始请求 GET、NativeAds 列表/详情/选项、`getPlaceMap`、`feature`、Workbox 只读 GET。**不适用于 POST/DELETE**（浏览器导航只会发 GET，绝不能把写参数塞进 URL 假装 POST）。

做法：在同一 Edge profile 新开一个不干扰主标签页的辅助页，导航到完整 `https://render.baidu-int.com/api/...` URL，由浏览器自动携带会话 Cookie；再在 REPL 里读取文本、解析并复用 `renderApi` 的同一套白名单裁剪。

这部分逻辑已经封装在上文的 `rtClient.callApi`（`scripts/render-client.js`）里并有离线单元测试，**直接调 `callApi` 即可，不要在会话里重抄一份维护**。它内部保护的关键约束如下，理解有助于判断返回错误：

- 用 `browser.tabs.new()` + `helper.goto()` 导航（不用 `cua.getTab`/`createBrowserTab` 自动吐整页 JSON AX 快照的方式），同一个客户端的多次 GET 串行复用这一个 `ownedHelper`。
- `goto` 报 `Page.navigate` 超时时先读当前 `helper.url()`，只有 `origin`、`pathname` 和全部查询参数（含 `t`）都与本次目标完全一致才继续读正文；跳转到 SSO 或其他地址立即返回 `ok:false, stage:"helper-url", error:"url-mismatch"`（只回 `actualOrigin` 源信息，不回跳登录后的长参数链接），不会误读上一次残留页面。
- 只读沙箱允许读 `el.textContent`：按每片 150000 字符分片读回并校验总长度一致（避开单次字符串返回上限，大映射也不截断），再在 REPL 本地用 mock `fetch`（零网络请求）跑同一个已测的 `pageWorker` 解析和 `errno`/白名单裁剪。返回 HTML 登录页时返回 `stage:"parse"`，绝不当作空列表。
- 只有本客户端 `close()` 会关闭这个自有 `ownedHelper`；若任务由你手工另开过辅助页，也只关闭你自己明确创建的那个句柄。

## 路径 C（迫不得已才用 UI，且只限必要单步）

只有以下情况使用界面操作，并优先配合上文接口完成其余步骤：

1. 当前步骤是 POST/DELETE，CDP 未开启且用户选择不开启 Full CDP（例如普通 Trace 新建任务那一次提交、Workbox 那一次连接/断开）。此时：**查重列表、轮询进度、读取结果仍走路径 B 的 GET 接口**，只把那一次写操作放到页面完成，不因打开了一个弹窗就把全流程改成点页面。
2. 未在接口文档核实的复杂分支（例如 Workbox 特殊碎片结构无法确认安全转换，或用户明确要求查凤巢新任务的专属表单字段）且接口/选项接口无法确认。
3. 用户明确要求在页面上操作、看交互效果、实况预览或保留弹窗给自己继续操作。

最小 UI 操作规则：按已确认参数一次填完并提交一次，不反复抓整页 AX 树或靠点控件“确认参数是否正确”；提交后超时/丢响应/提示不明时，先重读接口列表或状态，**绝不重复点击提交/连接/断开按钮，也不换另一种入口重试同一未确认请求**。任务失败（`state=3/9`）也不能靠重开一个新任务当作重试。

## 输出最小化

只通过 `nodeRepl.write(JSON.stringify(...))` 输出白名单结果；不要把原始 `payload`、完整 `req/res/text/sourceJSON`、设备标识（`cuid/baiduid`）、用户标识、客户端 IP、Cookie/请求头、二维码或实况链接写到工具输出、仓库或回复。Trace 链接定位所需的 `remote` 是 Render Tool 服务端地址参数，不属于客户端/设备 IP，可保留在核验后的行链接里。
