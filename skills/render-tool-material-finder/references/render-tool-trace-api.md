# Render Tool `/trace` 默认 API 参考

Trace 默认通过接口完成任务列表查重、已有任务复用、创建、轮询、结果读取和链接生成，**不需要先点“创建查询任务”弹窗或时间控件来确认参数**。只有接口在当前环境确实无法完成的单个步骤（见下）才回退最小 UI；UI 细节另见 [render-tool-trace-ui.md](render-tool-trace-ui.md)（纯兜底时阅读）。

接口依据：2026-12-30 核对的线上前端包（`common.62f26adb958b7276071c.js` / `app.3124376d3464feb04ade.js`）及历史实测请求。字段或业务码变化时以当前返回为准，不猜测；接口结构异常先停止重试并说明，必要时最小 UI 只读核对。

## 1. 通道与 `callApi`（直接用上文公共客户端）

先按 [render-tool-api.md](render-tool-api.md) 的“加载脚本与调用骨架”一次性加载 `renderApi`、`rtClient` 和 `callApi`（底层实现都在已测的 `scripts/render-client.js` 中，无需在会话里重抄函数体）。准备好：

- `tab`：已登录 `https://render.baidu-int.com` 下的 Edge 标签页句柄（提供同源上下文；路径 A 在这里执行主世界 `fetch`）。
- `browser`：通过 `await cua.getBrowser({id: browserId})`（或当前环境的 `agent.browsers.get(browserId)`）获取，供路径 B 开辅助标签页使用。

之后所有 Trace 接口调用统一用 `await callApi({method, url, body, mode, args})`。它**一次只发一个请求**，不会把写操作偷偷重发，也不会在安全拒绝时绕过限制；结束时调用 `await rtClient.close()` 清理它自有的辅助页。

`stage` 错误分流速查（`res.ok === false` 时看这里）：

| `stage` | 含义 | 允许的处理 |
| --- | --- | --- |
| `business` | HTTP 200 但 `errno !== 0`（参数/权限业务错误） | 报告 `errno`/`errmsg`；不当 0 结果，不因此触发新建任务 |
| `http` | HTTP 非 2xx（如 401/403） | 确认登录态/权限；不抓 Cookie、不循环重试 |
| `parse` | 返回 HTML 登录页或非 JSON | 让用户在正常浏览器登录一次；可用路径 B 只读复核一次，仍失败即停 |
| `fetch` | 页内 `fetch` 抛错（含 `redirect: "error"` 拦下登录跳转或网络失败） | 只读 GET 可短暂退避后重读；若是写请求失败但 `callApi` 已归为下面 `post-unknown` 则按未知处理 |
| `helper-url` | 辅助页实际 URL 与请求路径/参数不符（如被重定向到登录页） | 说明会话/登录态异常或导航失败，停止重试，不读旧正文；其中 `actualOrigin` 仅供判断来源 |
| `helper` / `helper-read` | 辅助标签页句柄异常或文本分片长度不一致 | 可重新创建 `rtClient` 再试一次只读 GET；仍失败说明阻塞 |
| `security-denied` | 安全策略、企业策略或用户拒绝授权 | **停止并说明，禁止换辅助页、换域名或改 UI 绕过** |
| `post-unknown` | POST 已尝试派发但传输超时/断连，**状态未知、可能已受理** | 只重查任务列表用 `excludeIds` 差集找任务；**绝不重发 POST，也不改点 UI 提交** |
| `post-needs-ui-or-cdp` | POST **确定未派发**（Full CDP 未开启、tab 无 CDP 通道或派发前被配置拦截） | ① 请用户开启 Full CDP（代写配置须先获明确同意）后回接口提交；或 ② 最小 UI 只做**这一次**创建提交，随后回接口查列表/轮询/读结果 |
| `js` / `cdp` | 表达式自身 JS 异常或返回层级异常 | 停止盲试并检查调用参数/脚本加载是否正确；POST 场景为保守起见也先重查列表确认未产生新任务，不重发 |

调试输出只打印 `callApi` 返回的对象或 `stage/errmsg`；**不要打印 `body` 或 `buildFetchExpression` 返回的 `expression` 字符串**，因为里面内嵌了 `cuid` 等查询条件。

使用该入口时的铁律：

- `res.ok !== true` 一律不能用 `res.data` 当结果；尤其列表接口 `ok:false` **不能**当成“没有已有任务”去新建任务。
- `stage === "security-denied"`：停止相关操作并向用户说明权限/安全拒绝，不改走其他路径。
- `stage === "post-unknown"`：POST **可能已受理**。只能重查任务列表定位是否已生成，**绝不重发 POST，也不改成点 UI 提交按钮**。
- `stage === "post-needs-ui-or-cdp"`：POST **确定尚未发送**（CDP 未开启或派发前被配置拦截）。此时两条合规选择：① 建议用户在 Browser settings 开启 Full CDP access（或在 Codex `browser/config.toml` 设 `full_cdp_access_enabled = true`，代写配置须先获用户同意），开启后回到接口提交；② 用户不开启或需立即推进时，**只用页面做一次创建提交（路径 C）**，随后立刻回到本参考用 `callApi`（GET 辅助页）轮询和读结果，不继续点 UI 查结果。
- 主流程需要批量 Trace 且尚未开启 Full CDP 时，可一次性向用户说明“开启 Full CDP 后可全程接口、零点击”；未获回复前先用路径 B 查重和读已有结果，把能接口完成的部分做完，确需新建时按用户选择或上面第②步执行。

## 2. 接口与参数对照

所有相对路径都在 `https://render.baidu-int.com` 下。URL builder 的 `now` 参数只是防缓存 `t` 毫秒时间戳，调用时通常省略用默认当前时间，**不是业务时间窗**。

| 用途 | 方法与地址 | 调用方式（`callApi` 参数） | 说明 |
| --- | --- | --- | --- |
| 当前用户 | `GET /api/user-info?t=<ms>` | `{url: "/api/user-info?t=" + Date.now(), mode: "user-info"}` | `data.name` 用作 `creator`；`ok:false` 时先确认登录态，不猜用户名 |
| 任务列表 | `GET /api/trace-task?t=<ms>&fields[...]=...` | `{url: renderApi.taskListUrl({page, creator, isFcTask}), mode: "task-list", args}` | `data` 为任务数组，`info` 为分页；`fields[parentId][$exists]=false` 排除子项；非凤巢省略 `isFcTask` |
| 任务详情（报告+结果行） | `GET /api/trace-task?t=<ms>&id=<任务_id>` | `{url: renderApi.taskDetailUrl({id: reportId, isFcTask}), mode: "task-detail", args: {rowExpected, limit}}` | `reportId` 就是任务 `_id`；凤巢任务带 `isFcTask: true`，普通任务省略 |
| 创建普通任务 | `POST /api/trace-task?t=<ms>` | `{method: "POST", url: "/api/trace-task?t=" + Date.now(), body: renderApi.createTaskBody(input, {creator}), mode: "errno"}` | JSON body 为 `{fields: {...}}`；前端不依赖响应里的新 ID，统一重查列表锁定 |
| 单条原始请求核验 | `GET /api/getTraceMtDetail` | `{url: renderApi.mtDetailUrl({taskId: reportId, remote: row.remote, traceId: row.traceId, protocolType: row.protocolType, isFcTask}), mode: "trace-mt", args: {index: idx, expected}}` | `taskId` 参数填任务 `_id`（不是数字 `traceId`）；`idx` 来自已核验的 `row.index`；页内只回传目标广告标量与 `match` |
| 删除任务（极少用） | `DELETE /api/trace-task?t=<ms>` | `{method: "DELETE", url: "/api/trace-task?t=" + Date.now(), body: renderApi.deleteTaskBody({id, isFcTask}), mode: "errno"}` | 仅用户明确要求删除且唯一确认后执行；`ok:true` 后再 GET 详情确认 |

### 列表与详情响应要点

- `GET /api/trace-task` 成功时 `data` 是**任务数组**，`info` 是分页信息（如 `{current, total}`）；`mode: "task-list"` 返回的 `total` 取自 `info.total`（可能为 `null`），`pageCount` 是本页实际条数。查重时不要只看第一页有限条数就断言全库无匹配：需要更大覆盖时先提高 `args.limit`（最大 200）核对 `pageCount`，或串行翻第 2、3 页（设上限并说明覆盖范围）。
- `GET /api/trace-task?id=<reportId>` 成功时 `data` 是**单个任务对象**：
  - `state`：状态码（见下表）。
  - `tracedInstanceNumber` / `instanceListLength`：页面“任务进度”的分子/分母，百分比只是展示参考，完成以 `state === 2` 为准。
  - `matchedTraceNumber`：页面显示的检索结果数；与 `traceResult.length`（原始平铺行数）和不同 `traceId` 数（聚合去重口径）**不是同一个数字**，汇报时分开标明口径。
  - `traceResult`：非特征模式的平铺结果行数组（前端在渲染时自己按 `traceId` 聚合成父子行）。行内可直接核对的白名单字段包括 `traceId, remote, index, ideaId, placeId, mtId, adTitle, osType, isDeeplink, transType, bidType, cached, searchTime, freshInfo, protocolType`；`rowExpected` 的多键是在**同一行**上同时匹配，不会跨行拼条件。
  - 查询条件字段（如 `startTime, endTime, mode, pattern, creator, ideaId, placeId, mtId`）也在任务对象上，`mode: "task-detail"` 的 `task` 字段已按白名单返回主要项。

### 状态码与终态

来自前端 `TASK_STATE` / `stateTextMap`：

| `state` | 含义 | 是否终态 | 处理 |
| --- | --- | --- | --- |
| `0` | 待开始（READY） | 否 | 继续跟踪同一 `reportId` |
| `1` | 运行中（RUNNING） | 否 | 继续跟踪同一 `reportId` |
| `2` | 已完成（DONE） | 是 | 读取并核验结果；只有终态完成且已核对范围，才能判“未命中” |
| `3` | 失败（FAIL） | 是 | 报告失败状态与可见错误，**不重建新任务当重试** |
| `6` | 任务配置中（APPLY_OPENING） | 否 | 继续跟踪 |
| `7` | 运行中 / 挂起执行中（HOLDING） | 否 | 继续跟踪，不当成功也不当空结果 |
| `8` | 挂起中（HANGING） | 否（非完成） | 按未完成如实报告进度，不擅自当作命中或零命中 |
| `9` | 超出重试次数（RETRY_OVERCOUNT） | 是（失败） | 报告失败，不自动新建替代 |

`mode: "task-detail"` 已给出 `done`（`state===2`）、`failed`（`3` 或 `9`）、`terminal`（`2/3/9`）。

## 3. 三种场景与普通创建体（`createTaskBody`）

`renderApi.createTaskBody(input, {creator})` 只构造**普通（非凤巢）**任务，返回 `{fields}`，内部已强制：

- `state: 0`、`creator`、`createTime`（当前 UTC ISO 字符串）；
- `startTime`/`endTime` 转为 `toISOString()`（与前端 `Date` JSON 序列化一致）；调用方传入必须带时区（如 `"2026-12-30T08:00:00+08:00"`）或为 `Date`/epoch 毫秒，避免无时区字符串歧义；
- 时间窗必须 `startTime < endTime`，且在最近 48 小时内、不晚于当前时间（允许 5 分钟时钟误差）。总回看范围遵守页面“可查 48 小时”口径，不能把更早历史需求偷换成最近 48 小时。

| 场景 | `scenario` | 模式字段 | 条件字段规则 | 限制 |
| --- | --- | --- | --- | --- |
| 全量 cuid 查询 | `newCuid` | `pattern: "2", mode: "4"` | 只传单个 `cuid`（不含逗号/`#`/空白）+ 起止时间；其他筛选字段按前端一致清空为 `""` | `cuid` 接口**不支持**同传 `placeId/ideaId/mtId` 过滤（前端会清空），脚本对此直接报错；范围条件在结果行里核对。数据延迟约 1 小时 |
| 抽样 / 片段信息 | `fragment` | `pattern: "1", mode: "1"` | `cuid` 固定为 `""`（不能传 `cuid`）；时间窗 + **至少一个** `ideaId`/`placeId`/`mtId` 精确单值；可叠加 `adTitle, isDeeplink, name, userId, planId, transType, bidType` 收窄 | 不猜正则、逗号列表或多值 OR；多个候选逐个串行。`mtId` 是数字样式 ID，**不是** NativeAds 记录 `_id`，组合样式不擅自拆后缀。每小时 20 分更新上一小时数据（以当前提示为准） |
| 抽样 / 根据物料特征查询 | 禁止 | — | — | 本 Skill 禁用：不创建、不跟进轮询、不重试。用户明确指定的已有旧报告可只读查看 |
| 旧自动窗口 `cuid`（`mode: "2"`） | 不使用 | — | — | 会自动改成最近 4 小时窗口，容易丢掉用户指定时段；统一用显式时间窗的 `newCuid` |

补充边界：

- **凤巢任务**：只读任务列表、详情和原始请求支持按任务实际类型传 `isFcTask: true`；但凤巢**新建**表单用的是 `query/channelPage/sourceId/tplId/...` 另一组字段，不属于 `createTaskBody` 已核实的普通 `fields` 结构。用户明确要求新建凤巢任务时，先核对当前 `CreateFcTraceForm` 字段或用最小 UI 完成这一次创建，**不要硬套普通创建体再带 `isFcTask: true`**。
- **单次任务时间跨度**：页面可选窗口上限以后端实际校验为准。若创建返回 `errno !== 0` 且 `errmsg` 明确指向时间跨度/范围参数（即业务拒绝、任务未创建），可以把窗口拆成不重叠的更小段**串行**查询；拆分产生的每个新任务都计入用户/主流程的“最多建 N 个任务”总预算，预算不够就停下说明，不无限拆段。
- **数据更新时点**：用户窗口中早于数据更新能力的部分单独标“待更新 / 尚未覆盖”（如最近一小时尚未到更新时间），只把已覆盖且完成的部分判为“已核对未命中”。

## 4. 标准串行执行流程

严格遵守主流程的建任务权限、样本目标（找样本达到有效数即停，默认 1；逐项核对按输入逐项给结果）和“最多建 N 个任务”总预算（含 NativeAds 回退和窗口拆分的全部新建任务）。用户说“不建任务 / 只看已有 / 只查已入库”时绝不进入新建步骤。

### 第 1 步：拿 `creator` 并确认会话可用

```js
const me = await callApi({url: `/api/user-info?t=${Date.now()}`, mode: "user-info"});
if (!me.ok || !me.data?.name) {
  // 登录失效、HTML 响应、安全拒绝或结构变化：停止创建，向用户说明需要正常登录或权限处理。
  throw new Error("Render Tool 会话或 user-info 接口不可用: " + (me.error || me.errmsg || me.stage));
}
const creator = me.data.name;
```

若用脚本或连续 REPL 语句执行多步编排，按顺序 `await` 执行；若分多次工具调用，用 REPL 持久化变量保存 `creator`、`reportId`、`knownIds` 等，不要把 CUID 值打印出来。

### 第 2 步：先查任务列表查重与复用

构造 `expected` 描述本次目标（字段名用 `task-list` 支持的键）：

- `newCuid`：`{creator: creator, mode: "4", pattern: "2", cuid: targetCuid, startTime: startIso, endTime: endIso}`（`startIso/endIso` 用与创建一致的 UTC ISO 字符串）。**这里绝不能放 `placeId`/`ideaId`**：因为 `newCuid` 任务记录里这些字段被清空为 `""`，放进 `expected` 会永远匹配不到已有任务而误建新的；范围条件只在拿到 `reportId` 后的结果行里核对。
- `fragment`：`{creator: creator, mode: "1", pattern: "1", ideaId: targetIdeaId, startTime: startIso, endTime: endIso}`（按本次实际精确条件填 `ideaId/placeId/mtId`）。

查询：

```js
const listRes = await callApi({
  url: renderApi.taskListUrl({page: 1, creator}),
  mode: "task-list",
  args: {expected, limit: 100},
});
if (!listRes.ok) throw new Error("任务列表查询未成功，禁止继续新建: " + (listRes.errmsg || listRes.error || listRes.stage));
```

复用判定：

- 自动复用优先找 `state === 2`（已完成）且**模式、起止时间、精确条件、查询人、数据更新时点**都满足本次要求的任务；`state` 为运行中的同条件自有任务也可在条件完全匹配时复用跟踪，不另建。
- 借用他人创建的任务必须条件完全一致且数据覆盖时点满足，汇报时说明是已有报告；`matchedTraceNumber === 0` 的旧空报告若早于数据更新时点或条件不完全一致，**不能**用来证明本次未命中。
- 第一页没命中但 `pageCount` 较大或需要扩大覆盖时，用 `page: 2, 3...` 有界翻页核对后再决定是否新建；`ok:false` 绝不视为 0 匹配。

### 第 3 步：允许新建时只提交一次，并锁定新 `_id`

1. **先记旧集合**：提交前拉一次第 1 页任务列表（用 `args: {limit: 200}` 让 `tasks` 覆盖整页，确认 `pageCount <= tasks.length`；若页大小超过 200，再拉第 2 页补齐 `knownIds` 或同时加 `minCreateTimeMs` 辅助），把全部任务 `_id` 存为字符串数组 `knownIds`。
2. **发一次 POST**：

   ```js
   const body = renderApi.createTaskBody(
     {scenario: "fragment", startTime: startIso, endTime: endIso, ideaId: targetIdeaId, ...(targetPlaceId ? {placeId: targetPlaceId} : {})},
     {creator},
   );
   const created = await callApi({method: "POST", url: `/api/trace-task?t=${Date.now()}`, body, mode: "errno"});
   ```

3. **按 POST 结果分流，任何不确定都不重发**：
   - `created.ok === true`：说明创建接口已受理，进入第 4 小步重查列表锁定 `_id`（`created.data?.id` 若存在且与列表一致可作辅助，不单独依赖）。
   - `created.stage === "business"`（明确 `errno !== 0`）：任务未被受理。报告 `errmsg`；属于时间跨度参数问题时按第 3 节拆小窗口规则处理，其余参数错误先修正条件再决定是否消耗一次新建预算。不能把参数错误当 0 命中，也不盲目重发同一 body。
   - `created.stage === "post-unknown"`、`stage === "fetch"`、`stage === "js"` 或其他非 `business` 的失败：**状态未知，可能已受理**。只执行第 4 小步的列表查找，**不重发 POST、不改 UI 点提交**。
   - `created.stage === "post-needs-ui-or-cdp"`：确定未发送。按第 1 节两条合规选择（开启 Full CDP 后接口提交，或**最小 UI 只提交这一次创建**）执行；UI 提交后同样进入第 4 小步重查列表拿 `_id`，不要在 UI 里继续翻报告。

4. **重查列表做差集定位新任务**（即使 POST 超时也要做）：

   ```js
   var findNewTask = async function findNewTask() {
     for (let attempt = 0; attempt < 4; attempt++) {
       const res = await callApi({
         url: renderApi.taskListUrl({page: 1, creator}),
         mode: "task-list",
         args: {expected: {...expected, creator}, excludeIds: knownIds, limit: 20},
       });
       if (res.ok && res.data.newInPage >= 1) {
         // newMatches 已按 createTime 降序，第一个为最新匹配任务。
         return {reportId: res.data.newMatches[0]._id, multiple: res.data.newInPage > 1};
       }
       // 未定位到时只等待并重读列表；不重新提交。
       await tab.playwright.waitForTimeout(3000 + attempt * 2000);
     }
     return null;
   };
   ```

   - 返回 `{reportId}`：锁定该 `_id` 作为唯一 `reportId` 进入轮询；若 `multiple` 为 true，向用户简要说明存在多个同条件新任务、已锁定最新一个（不擅自删除）。
   - 返回 `null`：再核对第 2 页或检查 `expected` 条件是否过严（`mode/pattern` 已按字符串兼容数值差异），确认仍找不到则报告“提交后未能在任务列表定位新任务，状态未知”，给出脱敏查询条件和提交时间。**禁止**因找不到行而重新创建。

### 第 4 步：串行轮询锁定的同一任务

对同一个 `reportId` 调详情接口；在同一时刻只推进一个候选新建任务，不并发建任务或为了试探开多个任务：

```js
const detail = await callApi({
  url: renderApi.taskDetailUrl({id: reportId, isFcTask}),
  mode: "task-detail",
  args: {limit: 50},
});
if (!detail.ok) {
  // 轮询 GET 网络抖动可退避后重读同一 reportId（只读幂等）；401/权限/结构异常则停止说明，不当 0 命中。
}
```

- 默认等待节奏（用户未指定时）：首次读取后按 `15s -> 30s -> 60s -> 后续每 60s` 间隔复查同一 `reportId`，用 `await tab.playwright.waitForTimeout(ms)` 等待。用户指定等待时长或要求等到完成时按用户要求。
- 到 `done === true`（`state === 2`）才进入“已完成结果核验”。到 `failed === true`（`3` 或 `9`）报告失败状态，不以重建任务代替处理。
- 超过当前合理等待预算仍未终态：保留并交付 `reportId`、当前 `state`/`stateText`、`progress`（`traced/total`）、实际查询时间窗与恢复方法，明确说明“任务仍在运行，不是 0 命中”，不继续提交下一个候选新建任务。用户明确要求一直等完成的除外。

### 第 5 步：读取并核验结果（先用 `traceResult`，按需才查原始请求）

1. **完成态与范围核对**：确认 `detail.data.done === true`，核对任务 `startTime/endTime` 与目标窗口、未更新时段单列。
2. **用 `traceResult` 行先筛候选**：传 `rowExpected` 和合适的 `limit` 过滤，例如 `newCuid` 时核对未传给接口的 `placeId`/`ideaId`：

   ```js
   const filtered = await callApi({
     url: renderApi.taskDetailUrl({id: reportId, isFcTask}),
     mode: "task-detail",
     args: {rowExpected: {placeId: String(targetPlaceId), ideaId: String(targetIdeaId)}, limit: 100},
   });
   ```

   - `filtered.data.filteredCount` 是匹配行总数，`rows` 受 `limit` 截断（看 `truncated`）；若 `truncated: true` 不要把前 100 条当成全部覆盖。需要全部命中时按输入逐项核对规则报告覆盖范围。
   - 汇报计数分开写：`traceResult` 平铺行数（`counts.rawRows`）、不同 `traceId` 数（`counts.distinctTraceIds`）、服务端 `matchedTraceNumber`，不混用不同聚合维度。
   - 核对请求时间（行内 `searchTime` 等时间字段）是否落在目标时间范围内；行字段缺失时不要直接判未命中，转下一步查该行详情。

3. **行字段不够时查单条原始请求**（如 `cmatch`、组合样式、扩展字段）：

   先确认 `row.index` 存在且是非负整数，再对候选行逐个调用 `mtDetailUrl`（只针对候选行调用，别无差别对全量行猛刷）：

   ```js
   const row = filtered.data.rows[0]; // 示例；多个候选逐行核对
   const idx = row.index !== undefined && row.index !== null && row.index !== "" ? Number(row.index) : NaN;
   if (!Number.isInteger(idx) || idx < 0) {
     // 缺有效 index 的行不伪造 index=0：标待核实或按行特征做只读定位，不把别条广告当成该行。
     throw new Error("该行缺少有效 index，无法精确调 getTraceMtDetail");
   }
   const mt = await callApi({
     url: renderApi.mtDetailUrl({
       taskId: reportId, remote: row.remote, traceId: row.traceId,
       protocolType: row.protocolType || "common", isFcTask,
     }),
     mode: "trace-mt",
     args: {index: idx, expected: {ideaId: String(targetIdeaId), placeId: String(targetPlaceId), mts: "16518"}},
   });
   ```

   - `index` 是页面默认非原始请求视图下的广告序号（`ads[index]` 或 `src_list[*].ad_list` 展平后的第 `index` 条），不是随意的 `ads[0]`。
   - `mt.data.match` 使用与 `check-ad.js` 相同的同广告/同素材规则：`match` 才是指定字段在同一位置命中；`mismatch` 排除；`unknown`（字段缺失）或 `ambiguous`（多处匹配）结合其他指定条件进一步核实，不能默认第一条或跨条拼接。
   - `mt.ok === false` 是接口错误/权限/结构问题，不当“这条未命中”跳过就宣称全查完；如实报告未核实数量。

4. **默认不调 `/api/postRender/`**：前端弹窗里的渲染后 `res` 是前端再发 `POST /api/postRender/` 回放原始请求得到的，有额外计算/请求开销。只有用户明确需要渲染后响应字段、且 `traceResult` 和原始请求都不足以回答时，才向用户说明并回放一次，在页内只投影所需字段返回，绝不整包回传 `req/res`。
5. **结果表聚合视图**：页面“聚合维度”下拉只改变前端展示分组；以接口逐行核验结果为准时，说明“按逐条原始请求/广告核验”，不要把某种聚合行数当作精确命中数。

## 5. 链接交付

Trace 页面的 URL 参数由前端 `setStorage("trace", ...)` 同时写入 `history.pushState` 和 `sessionStorage`。用 `renderApi` 可直接生成：

- **报告链接**：`renderApi.reportUrl({reportId})`
  -> `https://render.baidu-int.com/trace?reportId=<reportId>&reportModalVisible=is_1&mtModalVisible=is_0`
- **指定行的物料详情链接**：行上同时有非空 `traceId`、`remote`、`index`（`0` 有效）时：
  `renderApi.rowUrl({reportId, traceId: row.traceId, remote: row.remote, index: Number(row.index)})`
  -> `https://render.baidu-int.com/trace?mtModalVisible=is_1&reportId=<reportId>&reportModalVisible=is_1&traceId=<traceId>&remote=<remote>&index=<index>`

交付规则：

- 已通过接口核实 `reportId`、目标行字段及链接必需参数时，**直接交付对应链接**，并如实注明“链接由已核验的报告/行参数按页面 URL 规则生成，未重新打开页面弹窗”；只有实际打开核对过弹窗时才说“已打开验证”。
- 不要用 Trace 的数字样式 `mtId`、`reportId` 或 `ideaId` 去拼 NativeAds 详情链接；两处数据源分开标明。
- `remote` 是 Render Tool 服务端地址参数，行详情页恢复依赖它，可以保留在链接中；不要往链接或回复里添加 `cuid`、`baiduid`、`userId`、二维码或实况链接。
- 只有以下情况才打开页面或用 UI 定位：用户明确要求打开页面/保留弹窗/看实况预览或交互效果；行缺少 `traceId/remote/index` 无法生成可靠行链接；或实际打开后发现直达链接未恢复到目标（此时给报告链接 + 脱敏行定位特征，并参考 [render-tool-trace-ui.md](render-tool-trace-ui.md)）。打开核验时保留用户原有标签页，不要为了“修复”链接重复创建任务。
