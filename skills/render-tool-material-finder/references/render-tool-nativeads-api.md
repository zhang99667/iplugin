# Render Tool 原生物料 API 快路径

核实日期：2026-12-16，补充核实 2026-12-17、2026-12-23。此参考只覆盖 `/nativeadsMetimaterial`（原生物料查询）已核实的同步、只读 GET 接口，不适用于 `/trace` 的任务创建、轮询或报告接口，也不适用于 `/workbox` 的渲染物料、连接桩或换物料操作（见 [render-tool-workbox.md](render-tool-workbox.md)）。接口字段可能调整；遇到结构变化时回退到页面，不要把旧响应结构当成稳定契约。

## 什么时候走 API

满足以下条件时，优先直接复用浏览器已登录会话查接口：

- 目标页面是 `/nativeadsMetimaterial`，不是 `/trace`；
- 已有可用查询条件，例如 `product`、`src`、`mts`、`placeId`、`feature`、`text`；
- 当前 Edge 的 Render Tool 会话有效，且执行工具能在该浏览器上下文里发同源请求或打开同源标签页。

以下情况回退到 UI：

- 只知道“百度大字版”等中文产品名，尚未解析出稳定的 `product` 值；
- 需要看某一 `PlaceId` 下有哪些可选 `mts` 或 `feature`，而当前上下文未知；
- 接口返回登录页、HTML、权限/结构异常，或无法确认状态码与字段含义；
- 用户要的是实时抽样、最近 48 小时 cuid 查询、任务报告等 `/trace` 能力。

API 与页面查询的是同一类已收录 NativeAds 元数据；它不是曝光统计、在线状态或任意时间范围查询。列表/详情 GET 是同步只读请求，没有 task ID，也不需要轮询。

数据时效上，这个接口只返回当前已收录的元数据，索引可能滞后于线上最新状态：刚上线或近期修改的物料可能暂时查不到，或仍命中的是旧记录。查稳定配置或历史元数据可优先用该接口；确认最新变化时按场景使用 `/trace`，不要把这里的 0 条直接当作物料不存在。

## 凭据：复用会话，不复制 Cookie

- 使用用户已登录的 Edge“工作”会话，或当前 Skill 可用的同一浏览器 profile。
- 不向用户索要 Cookie、token 或请求头，不读取 `document.cookie`，不把 Cookie jar、`storageState`、鉴权头或完整请求响应写入仓库、临时文件或回复。
- 不把 Cookie 交给 shell 的 `curl`、外部脚本或另一个浏览器；这些做法会重复输入凭据或扩大泄露面。
- 如果会话过期或权限不足，先正常打开 Render Tool 让用户在浏览器里登录一次；仍不可用就停止并说明阻塞。
- 请求只使用相对同源地址 `/api/...`，由浏览器自动携带现有会话。`t` 只是防缓存的当前时间值，不是凭据。

### 首选：能执行同源 `fetch` 的浏览器上下文

只有在浏览器驱动的页面上下文确实提供 `fetch` 时，才使用这种形式。不要假设所有自动化环境都支持；当前 CUA 扩展的受限 `playwright.evaluate` 就不可用。

```js
const qs = new URLSearchParams({
  mode: "all",
  collectionName: "nativeads",
  product: "shoubaibigfont",
  src: "1306",
  mts: "16518",
  pn: "1",
  t: String(Date.now()),
});

const response = await fetch(`/api/getMtDetail?${qs}`, {
  credentials: "include",
  headers: { Accept: "application/json" },
});
```

请求必须在页面上下文内完成解析和裁剪，不要把完整响应对象直接跨工具边界返回。也可以使用真实页面里的 `URLSearchParams` 构造查询串；不要手工拼未编码的 `#`，它会截断 URL fragment。

### 已验证的 CUA 兜底：同 profile 辅助标签页导航

当前 CUA 扩展的 `playwright.evaluate` 不提供 `window.fetch`。已核实可用的替代流程：

1. 先用一个已登录的 Render Tool 页面确认会话；不要为确认登录而抓取 Cookie。
2. 在同一 Edge profile 中保留或打开一个辅助标签页，只把这个辅助页导航到 `/api/...` 的完整同源 URL。不要用主结果页导航，以免丢掉页面状态。
3. 浏览器自动带上当前会话 Cookie。页面加载后，在页面内执行 `JSON.parse(document.body.innerText)`。
4. 在页面内按白名单投影出需要的少量字段，再把裁剪后的对象返回给代理；不要在工具输出里回传整段 JSON。
5. 读完后可复用该辅助页处理下一页。若需要关闭，只关闭本次明确创建的辅助页。

当前浏览器驱动有两个已见限制：

- 一次调用里连续多次跳转可能报 `Timed out after ... waiting for CDP command Page.navigate`。每个响应先核对当前 URL 和页面正文，确认是否已经加载，再决定是否重试；不要立刻重复跳转。
- 新建标签页调用超时不一定表示失败。先重新列出标签页，确认是否已经创建，避免重复开页。

响应 JSON 可能很大且含设备/用户信息。务必在页面里解析并裁剪，避免原始正文在工具返回时被截断或泄露。

## 筛选项和请求参数

列表接口只传入非空字段。字段名与页面一致：

| 字段 | 页面 | 取值/约束 |
| --- | --- | --- |
| `product` | 产品线 | 需使用接口/页面返回的内部值；例如核实时“百度大字版”样本为 `shoubaibigfont`。不要猜其他中文产品名对应的值。 |
| `src` | `src` | 如 `1306`；选项依赖产品线。 |
| `placeId` | PlaceId | 广告位 ID，如 `1627282485687`；选项依赖前面条件。 |
| `mts` | `mts` | 样式 ID 字符串，如 `16518` 或组合串 `16518_16545`。 |
| `osType` | 端类型 | 接口样本值 `1`=IOS、`2`=Android；页面显示为标签，请求用内部值。 |
| `mainAppver` | 版本号 | 归一化版本，如 `13.44`；详情里的 `appver` 可能是四段完整版本。 |
| `feature` | 特征 | 如 `isVideoMts`、`isAndroid`；选项随上下文变化。 |
| `text` | 关键字 | 普通正则或 KV 模式 `key$:value`；多个条件用 `#`，表示 AND。必须用 `URLSearchParams` 编码。 |
| `isDeeplink` | Deeplink物料 | `0`=否、`1`=是；选项随上下文变化，不是每个上下文都同时有“是”。 |

与页面一致，查询前先检查必填关系：

- 没有 `feature`：必须提供 `product`、`src`、`mts`。
- 有 `feature`：至少提供 `product`、`src`，可以省略 `mts`。

不要绕过页面校验直接提交缺字段的列表请求。用户只给 `PlaceId` 而不知道 `mts` 时，先在页面选好上游字段并查看 `mts` 下拉候选，或选择一个已知 `feature` 再查询。

级联顺序是：

```text
product → src → placeId → mts → osType → mainAppver → feature → isDeeplink
```

期望值未知时，优先用页面下拉确认；不要用旧样本猜某个上下文里不存在的组合。选项接口已观察到：

```text
GET /api/nativeads-getMetiMtCat?target=nativeads&t=<timestamp>
```

请求还会带上目标字段之前选中的字段。由于不同 `target` 的返回形状和参数组合没有穷举，这个接口只作选项发现辅助；不确定时回退 UI。

### 关键字编码

页面“关键字”提示是 `kv匹配模式:k$:v 多条匹配连接符:#`：

- 普通关键字按正则处理；用户给的是带 `.`、`+`、`|`、`(` 等字符的普通文本时先转义。
- KV 模式如 `ideaId$:1649593733140`、`mt_id$:16518`、`placeId$:1672833592018`。
- `#` 连接多个条件且为 AND，不是 OR；例如 `mt_id$:16518#placeId$:1672833592018`。
- 使用 `new URLSearchParams()`/`qs.set("text", value)`。直接拼 URL 时 `#` 会被浏览器当 fragment，导致后端只收到 `#` 前半段。
- 已实测单个 `ideaId` 的精确写法 `text=ideaId$:<单个ideaId>` 可以命中；多个 `ideaId` 建议逐个请求并核对当前响应，不要快速并发请求（辅助标签页可能拿到上一次响应），也不要默认依赖多值 OR。
- 若上层已限定 `placeId` / 广告位范围，列表请求必须带同样的 `placeId` 并核对返回项的 `placeId`；省略该条件的 `ideaId` 命中可能来自其他广告位，不能当作目标范围结果，也不能据此生成范围外物料链接。

## 列表查询

```text
GET /api/getMtDetail
  ?mode=all
  &collectionName=nativeads
  &product=<内部产品线值>
  &src=<src>
  &mts=<样式 ID>
  &pn=<页码，从 1 开始>
  &t=<当前毫秒时间戳>
```

可再追加任意已填写的筛选项。只有 `feature` 时可以省略 `mts`。不要把 `mode=allWithProjection` 当成当前页面功能；它是前端包里未被此页面使用的另一条调用。

成功响应中已观察到的结构：

```json
{
  "errno": 0,
  "errmsg": "",
  "data": {
    "items": [],
    "total": 33,
    "number": 10
  },
  "info": {
    "current": 1,
    "total": 33
  }
}
```

判定成功时同时检查 `errno === 0`、`data.items` 为数组和返回的页码/总数；HTTP 200 不等于业务一定成功。已观察到服务端每页返回 10 条，但应以实际响应为准。`total` 是总命中数，不能把当前页条数当成总数。

返回列表项常见顶层键：

```text
_id, product, src, placeId, mts, osType, mainAppver,
feature, featureArr, isDeeplink, text, req
```

`text` 是包含请求上下文的序列化文本，`req` 通常含设备、用户、IP 或链接信息。不要整条 `items` 原样返回。建议在页面内先投影成所需字段，例如：

```js
const safeItem = {
  _id: item._id,
  product: item.product,
  src: item.src,
  placeId: item.placeId,
  mts: item.mts,
  osType: item.osType,
  mainAppver: item.mainAppver,
  featureArr: item.featureArr,
  ideaId: item.req?.ads?.[0]?.ideaId,
  productId: item.req?.ads?.[0]?.productId,
  cpid: item.req?.ads?.[0]?.cpid,
  cmatch: item.req?.ads?.[0]?.adm?.[0]?.ext?.cmatch,
};
```

只在用户确实需要时加入更多路径，禁止默认带上完整 `req`、`res`、`text`、URL 或用户字段。

`cmatch` 不是列表筛选项；它只用于在已找出的候选里核对业务条件。列表返回的 `cmatch` 可能缺失或位于不同扩展结构，应以候选详情中的 `req.ads[0].adm[0].ext.cmatch`、`res` 内 `ad_info.cmatch` 和页面的“实况预览”为准。不要把 `mts` 命中的全部记录都说成同一个 `cmatch`。

它来自广告位/场景映射（`/api/getPlaceMap` 的 `mingtouCmatch`），不是 `mts` 的别名；同一个 `cmatch` 可以绑定多个 `placeId`、`srcId` 和产品线。需要由 `placeId` 反查 `cmatch/srcId/productName`，或解释某个 `cmatch` 对应的广告位集合时，按 [render-tool-mappings.md](render-tool-mappings.md) 读取 `/api/getPlaceMap`，并在页面内裁剪结果。不要把映射存在当作某条物料的详情已命中，最终仍要核对候选记录本身。

### 翻页和收集

- 只要一页样本：固定 `pn=1` 读取所需条目即可，同时报告接口返回的总数。
- 需要全部命中：从 `pn=1` 开始逐页请求，直到页内 `items` 为空或已经覆盖 `total`；不要把当前页 10 条说成全部命中。
- 每页请求都在页面内裁剪后再返回；若收集多页，可在浏览器上下文或安全的临时内存数组中先按所需字段聚合。
- 连续请求要节流并避免无上限翻页；没有已核实的批量导出接口，不要声称存在导出能力。

## 详情查询

列表行的 `_id` 是记录 ID，不是数字样式 ID。详情请求要同时带列表行的 `product` 和 `_id`：

```text
GET /api/getMtDetail
  ?mode=oneWithExtInfo
  &collectionName=nativeads
  &_id=<列表项 _id>
  &product=<列表项 product>
  &t=<当前毫秒时间戳>
```

当前页面前端调用 `getMtDetail({_id, product})`，两者都会进入详情请求。实测只带 `_id`、省略 `product` 会返回业务 `errno=1001`，因此不能把这种响应当成“记录不存在”；直接复用列表项里的 `product` 再读详情。

详情对象中会出现 `res` 等扩展字段，并且 `mt_newstyle` 常是一个需要再解析的 JSON 字符串。只提取用户要看的路径；例如需要模板 ID 时，可在页面内解析相应字符串后读取 `template_styleid`，不要把整个对象传出。

ID 口径：

- 数字样式 ID：`mts`，详情中的 `mt`、`res.ads[0].mainMtId` 等；组合样式仍是字符串。
- 记录 ID：`_id`；URL 中的 `mtId=<值>` 实际也是 `_id`。
- 当前页没有已核实的物料级 `pid`。`productId`、`cpid` 和嵌套 `user_info.pid` 都不能擅自当成同一个字段。
- 按 `ideaId$:<id>` 搜索时，页面 URL 本身不包含 `ideaId`；它关联到物料的方式是查询返回的 `_id` 被用作 `mtId`。向用户解释 association 时应说明这一筛选链路，并优先在详情 `req.ads[0].ideaId` 做二次核对。

## 从 API 结果形成可打开页面

API 返回的是数据；用户说“给我一个能打开看看/测试的物料”时，还要组合完整页面 URL，不能只返回 `_id`：

```text
https://render.baidu-int.com/nativeadsMetimaterial?collectionName=nativeads&product=<product>&src=<src>&mts=<mts>&placeId=<placeId>&mtModalVisible=is_1&mtId=<_id>
```

- 用已核验的关键筛选值恢复上下文；`mtModalVisible=is_1` 打开“物料详情”，`is_0` 只显示列表。`mtId` 必须填记录 `_id`，不能填 `mts`。
- 返回前用已登录浏览器打开一次，确认弹窗和目标标签（如“实况预览”）可加载。`cmatch`、`srcId` 等字段可在实况预览中直观看到。
- 用户给的样例链接可能只是页面形式/“链接设备”功能示例，不能据此抄用它的 `mts`、`placeId`。先用目标样式映射和业务字段核验，再决定 URL 参数。

## 错误、重试与回退

- 登录跳转、HTML 响应、JSON 解析失败、401/403：先确认已登录会话；不要复制 Cookie，也不要循环请求。仍失败就回退 UI 或报告阻塞。
- 业务 `errno != 0`：保留简短错误信息，检查筛选项/上下文；不要把它当作“无结果”。
- 导航超时：先读辅助页当前 URL/正文确认是否已成功加载，再决定是否重试；最多做一次有界重试。
- 返回结构变化、字段缺失或无法确定页码：停止解析，回退 UI；不要猜测字段。
- 没有异步任务：收到响应即结束，不要轮询同一接口等待“任务完成”。
- 列表为空且目标可能刚刚上线或发生变更：这可能是元数据收录延迟，不等于物料不存在；若业务需要最新性，改用 `/trace` 对应的时间窗口或实时模式核实，并说明来源与时效限制。
- 列表/详情是只读 GET，不会修改 Render Tool 状态；仍应避免无目的高频重试。`/trace` 创建任务和查报告不纳入此快路径，必须继续遵守其 UI 任务规则。

## 向用户汇报

只汇报查询条件、页码/总数、匹配数量和用户要求的关键字段。说明结果来自已收录元数据，并非曝光明细或在线状态；0 条只写“该条件下未查到 / 未收录”，不要外推为不存在或无曝光。不要展示 Cookie、请求头、完整 `req/res/text`、设备标识或实况链接。
