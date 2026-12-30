# Render Tool 原生物料 API 快路径

核实日期：2026-12-16，补充核实 2026-12-17、2026-12-23；2026-12-30 统一走[同源接口公共通道](render-tool-api.md)。此参考覆盖 `/nativeadsMetimaterial`（原生物料查询）已核实的同步、只读 GET 接口。`/trace` 的任务与报告接口见 [render-tool-trace-api.md](render-tool-trace-api.md)（同样默认走接口），`/workbox` 接口见 [render-tool-workbox.md](render-tool-workbox.md)。接口字段可能调整；遇到结构变化时先用只读接口辅助核对，必要时最小 UI 只读确认，不把旧响应结构当稳定契约。

## 什么时候走 API

满足以下条件时，直接复用已登录 Edge 会话调同源接口，不需要先打开或点击页面：

- 查询目标是已收录的 NativeAds 元数据（要实时抽样、最近 48 小时请求或任务报告时直接走 [Trace API](render-tool-trace-api.md)，不是回退 UI）；
- 满足下文的表单必填关系，或已知同一条记录的 `product` 和 `_id` 要读详情；
- 当前 Edge 的 Render Tool 会话有效；执行通道优先路径 A（CDP 主世界 `fetch`），未开启 Full CDP 时用路径 B（同源 GET 辅助页）。

以下情况才在对应单步回退 UI（其余步骤仍用接口）：

- 中文产品名、级联 `mts`/`feature`/`isDeeplink` 候选连选项接口 `nativeads-getMetiMtCat` 和 `getPlaceMap` 也无法确认；
- 接口反复返回非登录类 HTML、权限/结构异常且用同源 GET 辅助页复核后仍无法确认字段含义；
- 用户明确要求页面交互、下拉选择或保留弹窗操作。

API 与页面查询的是同一类已收录 NativeAds 元数据；它不是曝光统计、在线状态或任意时间范围查询。列表/详情 GET 是同步只读请求，没有 task ID，也不需要轮询。

数据时效上，这个接口只返回当前已收录的元数据，索引可能滞后于线上最新状态：刚上线或近期修改的物料可能暂时查不到，或仍命中的是旧记录。查稳定配置或历史元数据可优先用该接口；确认最新变化时按场景使用 `/trace`，不要把这里的 0 条直接当作物料不存在。

## 凭据：复用会话，不复制 Cookie

- 使用用户已登录的 Edge“工作”会话，或当前 Skill 可用的同一浏览器 profile。
- 不向用户索要 Cookie、token 或请求头，不读取 `document.cookie`，不把 Cookie jar、`storageState`、鉴权头或完整请求响应写入仓库、临时文件或回复。
- 不把 Cookie 交给 shell 的 `curl`、外部脚本或另一个浏览器；这些做法会重复输入凭据或扩大泄露面。
- 如果会话过期或权限不足，先正常打开 Render Tool 让用户在浏览器里登录一次；仍不可用就停止并说明阻塞。
- 请求只使用相对同源地址 `/api/...`，由浏览器自动携带现有会话。`t` 只是防缓存的当前时间值，不是凭据。
- 本节边界只禁止把凭据拿出浏览器，**不要求点击页面**。执行代码统一按[公共通道](render-tool-api.md)，不在 `playwright.evaluate` 里写 `fetch`。

### 构造请求和地址

在支持页面脚本的环境，可把 [nativeads.js](../scripts/nativeads.js) 的声明放到同一次页面函数内调用。它只构造地址，不发送请求。将已核实的条件作为数据参数传入，禁止把用户文本拼进脚本。在受限环境按下文参数表或界面操作，不要求加载脚本。

| 调用 | 用途 |
| --- | --- |
| `nativeAds.list(filters, pn)` | `filters` 只传表单字段。单个创意条件放入 `text`，例如 `ideaId$:123`，传原文，按页生成同源路径 |
| `nativeAds.readPage(payload, pn)` | 对原始接口 `payload` 做业务结果、页码和总数校验并裁剪（辅助页分片解析出的原始 JSON 可用它）；走 `mode: "nativeads-page"` 时 `renderApi` 已做过等价校验，直接取 `res.data` 不再调它 |
| `nativeAds.detail(row)` | 使用同一行 `_id` 和 `product` 生成详情路径 |
| `nativeAds.page(row)` | 用已核实的行生成候选详情地址，可直接交付并注明是否重开核验；缺行字段时先用接口核实，不编造 |

### 首选：CDP 主世界 `fetch`（路径 A）

先按[公共通道](render-tool-api.md)加载 `renderApi` 并准备好 `callApi`（或等价的 `Runtime.evaluate` 调用）。用同一加载方式加 `var nativeAds = vmMod.runInNewContext(fsMod.readFileSync("<SKILL_DIR>/scripts/nativeads.js", "utf8") + "\nnativeAds;", {URL, URLSearchParams});` 加载 `nativeAds` 地址构造器（`nativeAds.js` 只构造地址不发请求）。下面的 `filters` 和 `pn` 来自本次请求：

```js
// 列表：renderApi 的 nativeads-page 模式已校验 errno、info.current === page 和总数，并只回传白名单行。
const res = await callApi({url: nativeAds.list(filters, pn), mode: "nativeads-page", args: {page: pn}});
if (!res.ok) throw new Error("NativeAds 列表接口未成功，不能当作 0 条: " + (res.errmsg || res.error || res.stage));
// res.data 已是 { current, total, rows }，不要再传给 nativeAds.readPage（它接收原始接口 payload）。
const candidates = res.data.rows;

// 详情：同一行 product + _id，expected 可传 ideaId/placeId/mts/cmatch，在页内完成同广告/同素材核验。
const detailRes = await callApi({
  url: nativeAds.detail(row), mode: "nativeads-detail", args: {expected: {ideaId: "1649593733140"}},
});
if (!detailRes.ok) throw new Error("NativeAds 详情接口未成功: " + (detailRes.errmsg || detailRes.error || detailRes.stage));
```

`renderApi` 内部通过 `fetch(..., {credentials: "same-origin", redirect: "error"})` 在 `https://render.baidu-int.com` 主世界发请求，并在页内完成解析、业务 `errno` 判断和裁剪，只把白名单对象返回。关键字里的 `#` 已由 `nativeAds.list` 用 `URLSearchParams` 编码，不会截断 URL fragment。

### CDP 未开启时的只读 GET 兜底：同 profile 辅助标签页导航（路径 B）

历史实测 `playwright.evaluate` 只读沙箱不提供 `window.fetch`；遇到 CDP 未开启时用本兜底复用同一登录会话读 GET。**大响应（如 `getPlaceMap`）直接用[公共通道路径 B](render-tool-api.md)的分片读取模板**（`textContent` 按长度分片 + REPL 内复用 `renderApi` 裁剪），避免单次文本返回被截断。手工分步要点：

1. 先用一个已登录的 Render Tool 页面确认会话；不要为确认登录而抓取 Cookie。
2. 在同一 Edge profile 中保留或打开一个辅助标签页，只把这个辅助页导航到 `/api/...` 的完整同源 URL。不要用主结果页导航，以免丢掉页面状态。
3. 浏览器自动带上当前会话 Cookie。先核对当前 URL 与目标请求的路径、全部参数、页码和本次 `t` 一致（不一致直接报 `url-mismatch`，不读旧页）。读取 `body` 的 `textContent`（分片拼回并校验总长度）后在 Node REPL 里 `JSON.parse`；不要在受限 `evaluate` 里调网络 API，也不要把整段 JSON 直接 `nodeRepl.write` 出来。
4. 在 REPL 内用 `renderApi` 同一表达式配 mock `fetch` 做白名单投影（即路径 B 模板），或按同一白名单字段提取后再返回给代理；不要在工具输出里回传整段原始 JSON。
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

按已验证的页面规则构造列表查询。以下是表单约束，未单独验证底层 API 是否也会拒绝所有缺字段请求。

- 没有 `feature`：必须提供 `product`、`src`、`mts`。
- 有 `feature`：至少提供 `product`、`src`，可以省略 `mts`。

不要绕过页面校验直接提交缺字段的列表请求。仅有 `placeId` 可先查 [getPlaceMap](render-tool-mappings.md)，用确认过的产品线和 `src` 查看级联候选。仅有 `ideaId` 时，`text` 不能补齐缺失的筛选。按[主流程](../SKILL.md)判断能否查片段。不能为了发出请求随意加一个 `feature`。

级联顺序是：

```text
product → src → placeId → mts → osType → mainAppver → feature → isDeeplink
```

期望值未知时，**优先调用选项接口确认当前级联候选**；只有选项接口返回形状/参数组合无法确认或权限异常时才打开页面下拉核对。不要用旧样本猜某个上下文里不存在的组合。选项接口已观察到：

```text
GET /api/nativeads-getMetiMtCat?target=nativeads&t=<timestamp>
```

请求还会带上目标字段之前选中的字段。不同 `target` 的返回形状没有完全穷举：`renderApi` 的 `options` 模式能解析数组或“键 → 数组”分组时直接给有界候选；解析不出候选结构或级联参数组合仍不确定时，只把该字段的选项确认交给一次最小 UI 下拉只读核对，不把整个查询流程改走 UI。

### 关键字编码

页面“关键字”提示是 `kv匹配模式:k$:v 多条匹配连接符:#`：

- 普通关键字按正则处理；用户给的是带 `.`、`+`、`|`、`(` 等字符的普通文本时先转义。
- KV 模式如 `ideaId$:1649593733140`、`mt_id$:16518`、`placeId$:1672833592018`。
- `#` 连接多个条件且为 AND，不是 OR；例如 `mt_id$:16518#placeId$:1672833592018`。
- 使用 `new URLSearchParams()`/`qs.set("text", value)`。直接拼 URL 时 `#` 会被浏览器当 fragment，导致后端只收到 `#` 前半段。
- 已实测 `text=ideaId$:<单个ideaId>` 可检索候选，匹配的层级和精确性要用详情复核。多个 `ideaId` 逐个请求并核对当前响应，不要快速并发请求（辅助标签页可能拿到上一次响应），也不要默认依赖多值 OR。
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

以下按已观察到的成功结构展示空列表示意，数值仅用于说明字段关系。

```json
{
  "errno": 0,
  "errmsg": "",
  "data": {
    "items": [],
    "total": 0,
    "number": 10
  },
  "info": {
    "current": 1,
    "total": 0
  }
}
```

判定成功时同时检查 `errno === 0`、`data.items` 为数组和返回的页码/总数；HTTP 200 不等于业务一定成功。已观察到服务端每页返回 10 条，但应以实际响应为准。`total` 是总命中数，不能把当前页条数当成总数。

返回列表项常见顶层键：

```text
_id, product, src, placeId, mts, osType, mainAppver,
feature, featureArr, isDeeplink, text, req
```

`text` 是包含请求上下文的序列化文本，`req` 通常含设备、用户、IP 或链接信息。不要整条 `items` 原样返回。列表筛选只保留必要字段，例如：

```js
const safeItem = {
  _id: item._id,
  product: item.product,
  src: item.src,
  placeId: item.placeId,
  mts: item.mts,
  osType: item.osType,
  mainAppver: item.mainAppver,
};
```

只在用户确实需要时加入更多路径，禁止默认带上完整 `req`、`res`、`text`、URL 或用户字段。

`cmatch` 不是列表筛选项。列表里的值可能缺失或位于不同扩展结构，应在目标详情 `req.ads[i].adm[j].ext.cmatch`、`res` 内对应的 `ad_info.cmatch` 或“实况预览”中核实。存在冲突时先查明是否为同一物料和同一预览模式。

它来自广告位/场景映射（`/api/getPlaceMap` 的 `mingtouCmatch`），不是 `mts` 的别名；同一个 `cmatch` 可以绑定多个 `placeId`、`srcId` 和产品线。需要由 `placeId` 反查 `cmatch/srcId/productName`，或解释某个 `cmatch` 对应的广告位集合时，按 [render-tool-mappings.md](render-tool-mappings.md) 读取 `/api/getPlaceMap`，并在页面内裁剪结果。不要把映射存在当作某条物料的详情已命中，最终仍要核对候选记录本身。

### 翻页和收集

- 只要一页样本：固定 `pn=1` 读取所需条目即可，同时报告接口返回的总数。
- 找一个合格样本时，本页没有通过二次核验的记录且仍有下一页就继续。仅查过第一页不能断言没有指定 `cmatch` 的样本。
- 需要全部命中时从 `pn=1` 逐页读取，以 `product + _id` 去重。核对页码、总数和唯一记录数。若提前空页、页码重复、总数漂移或翻页无进展，先确认是否读到了旧响应。仍不一致时报告覆盖不完整，不声称全部未命中。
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
- 用 `ideaId$:<id>` 找到的 `_id` 只标识候选记录。精确命中以详情中同一广告的 `ideaId`、`placeId` 等字段为证据。不要根据 URL 或关键字命中直接断言创意关联。

### 精确核验

在页内扫描 `req.ads[i]`，核对同一条广告的 `ideaId`、`placeId`。需要 `mts` 和 `cmatch` 时，核对这条广告下同一个 `adm[j].ext`。日期、实验、产品线、端、`feature` 等条件另行逐项验证。组合样式必须保留完整值，`mainMtId` 只能说明主样式。

可在同一个页面函数内使用 [check-ad.js](../scripts/check-ad.js) 的 `checkAd(req, expected)`。`expected` 仅放本次指定的 `ideaId`、`placeId`、`mts`、`cmatch` 单值。长 ID 优先用原始字符串，不能用已失去精度的数字。手工核对时遵循同一规则。

| 状态 | 后续动作 |
| --- | --- |
| `match` | 指定字段在同一位置匹配。继续核对该位置与目标行、预览、剩余限制的对应关系 |
| `mismatch` | 当前请求有明确冲突，不能当作目标命中 |
| `unknown` | 缺少可核实字段，查同一记录的响应或预览，仍不明确时单列待核实 |
| `ambiguous` | 有多处匹配，先用其他指定条件定位，不能默认取第一条 |

## 从 API 结果形成可打开页面

API 返回的是数据；用户说“给我一个能打开看看/测试的物料”时，还要组合完整页面 URL，不能只返回 `_id`：

```text
https://render.baidu-int.com/nativeadsMetimaterial?collectionName=nativeads&product=<product>&src=<src>&mts=<mts>&placeId=<placeId>&mtModalVisible=is_1&mtId=<_id>
```

- 用已核验的关键筛选值恢复上下文；`mtModalVisible=is_1` 打开“物料详情”，`is_0` 只显示列表。`mtId` 必须填记录 `_id`，不能填 `mts`。
- 记录字段已通过列表/详情接口核验且 URL 规则明确时，直接交付该链接并如实注明“由已核验记录生成，未重新打开页面弹窗”，**不强制开页验证**。只有用户要交互测试/实况预览、URL 参数有不确定或接口数据与预期冲突时，才用已登录浏览器打开一次核对记录 ID、弹窗与关键字段（`cmatch`、`srcId` 可在“实况预览”核对；不为核验点击“查询”表单）。恢复失败时只报告已核实的筛选和定位步骤。
- 用户给的样例链接可能只是页面形式/“链接设备”功能示例，不能据此抄用它的 `mts`、`placeId`。先用目标样式映射和业务字段核验，再决定 URL 参数。

## 错误、重试与回退

- 登录跳转（`redirect: "error"` 导致 fetch 失败）、HTML 响应、JSON 解析失败、401/403：先确认已登录会话；不要复制 Cookie 给 `curl` 重试，也不要循环请求。可用同源辅助页 GET 只读复核一次排除执行环境差异；仍失败请用户正常登录或报告阻塞。
- 业务 `errno != 0`：保留简短错误信息，检查筛选项/上下文；不要把它当作“无结果”，也不触发自动转 Trace 建任务。
- 辅助页导航超时：先读辅助页当前 URL/正文确认是否已加载成功，再决定是否重试；最多做一次有界重试。新建标签页超时时先列标签确认是否已建。
- 返回结构变化、字段缺失或无法确定页码：停止按旧结构解析，不猜测字段；先用只读 GET 接口的少量样本核对响应键名（只投影 `Object.keys`），仍无法确认再用最小 UI 只读查看一次。
- 没有异步任务：收到响应即结束，不要轮询同一接口等待“任务完成”。
- 业务成功且同范围未命中时，按[主流程](../SKILL.md)判断是否可以转入 [Trace API](render-tool-trace-api.md)。不得在“只查已入库”时建任务，也不能改用已禁用的特征查询。
- 列表/详情是只读 GET，不会修改 Render Tool 状态；仍应避免无目的高频重试。`/trace` 的任务创建、轮询和报告有自己的接口规则，见 [render-tool-trace-api.md](render-tool-trace-api.md)，默认同样走接口。

## 向用户汇报

汇报查询条件、页码/总数、匹配数量和用户要求的关键字段或已验证的工具页面链接。说明结果来自已收录元数据。0 条只写“该条件下未查到”，不要外推为不存在或无曝光。不要展示 Cookie、请求头、完整 `req/res/text`、设备标识或实况链接。
