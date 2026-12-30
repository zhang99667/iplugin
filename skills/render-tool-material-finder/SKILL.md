---
name: render-tool-material-finder
version: 0.5.0
tags: [render-tool, workbox, stub, trace, nativeads, material, browser, edge, chrome, api]
description: 在 Render Tool（rendertool）查物料、查样式、查看报告或管理 Workbox 设备测试桩。适用于“按 ideaId 找物料”“查 placeId 对应的 mtid”“16518 是什么样式”“原生物料查询”“实时物料直达”“在 trace 页面按 cuid 查最近 48 小时”“实况预览”“Workbox 换物料、连接桩或断开桩”，以及 render.baidu-int.com 的 /nativeadsMetimaterial、/trace、/workbox 链接。单纯写 SQL、跑 DataPilot、查代码样式或分析程序 trace 时不触发。
---

# Render Tool 物料查询与测试桩

先确定用户要查的对象、时间、数据源和操作。区分**指定记录**和**页面示例**，不要把示例 URL 中的 `mts`、`placeId` 或弹窗状态当作目标条件。只读相关参考。

## 选择入口

| 用户目标 | 处理方式 |
| --- | --- |
| 解释样式、产品线、特征、`pid` 或 `cmatch` | 查[编码与字段速查](references/render-tool-mappings.md)相应章节。可直接回答静态对照，注明快照。`pid` 含义不清时先确认 |
| 打开已有报告或物料详情 | NativeAds 用接口核对 `mtId`（记录 `_id`）；Trace 用 [Trace API](references/render-tool-trace-api.md) 按 `reportId` 直接读报告和目标行，不依赖页面冷启动恢复，禁止重提 |
| 查看工作台、连接、切换或断开设备桩 | 读 [Workbox](references/render-tool-workbox.md)，默认走接口。查看输入物料、渲染返回和连接状态默认只读 |
| 查已收录的元数据、模板、配置 | 走 [NativeAds 只读 API](references/render-tool-nativeads-api.md)。级联候选优先用选项接口；仅接口无法完成时才读[界面兜底](references/render-tool-nativeads-ui.md) |
| 查最近请求、指定时段是否命中或核对最新变化 | 直接走 [Trace API](references/render-tool-trace-api.md)，复核请求时间。NativeAds 记录无法证明近期命中 |
| 找样本、给可查看的物料链接 | 按下节优先查 NativeAds，必要时查 Trace |

明确的限制优先。“只查已入库”仅查 NativeAds。“不建任务”可看指定的已有结果，不得创建 Trace 任务，包括自动回退。按下节处理后仍缺必要条件时，只问缺项。只讨论操作、解释字段、写 SQL 或查看已有结果时不提交任务、不连接设备。`/metimaterial`、`/nadMaterialPreview` 的表单不能套用到上述入口。

所有数据源的接口调用共用[同源接口公共通道](references/render-tool-api.md)（含加载脚本、`renderApi` 用法、CDP 主世界执行方式和 Full CDP 未开启时的 GET 辅助页兜底）。做接口操作前读它一次即可。

## 按条件找物料

1. 已知中文样式、数字 `mts`、产品线、`feature` 或广告位时先查[映射](references/render-tool-mappings.md)。`placeId` 可用 `getPlaceMap` 辅助确定产品线和 `src`，再用选项接口核对当前可选候选。保留同名不同 ID 和组合样式，不随意选一个 `mts` 或 `feature` 补齐表单。
2. 具备 `product + src` 且有 `mts` 或 `feature` 时，优先在 `/nativeadsMetimaterial` 做同步查询。`ideaId` 放在关键字 `ideaId$:<单个值>`，已知 `placeId` 同时传入。核对详情时使用同一列表行的 `_id + product`。
3. 用户明确要找物料或拿链接，已知 `ideaId` 且允许建任务时，若仍缺 NativeAds 必填项，或同范围查库后未命中，可直接用 [Trace 片段信息接口](references/render-tool-trace-api.md)。沿用同一 ID 和已知 `placeId`，每个候选至多新建一次，无需重复确认。区分“条件不足，未查库”和“已查库未命中”。权限、接口或解析错误按错误处理。
4. 最近 48 小时内回放指定 `cuid` 用全量 cuid 查询（API `scenario="newCuid"`，保留用户指定时间窗，不用自动改窗口的旧 `mode=2`）。该接口只接收 `cuid` 和时间窗，指定的 `placeId`/`ideaId` 等范围在结果行里核对，不能假装已传给接口过滤。“片段信息”需要时间范围和至少一个精确条件，如 `ideaId`、`placeId` 或样式 `mtId`。禁用“抽样 / 根据物料特征查询”，不创建、轮询或重试此模式。缺少可用条件时说明缺项。

## 何时算命中

- 查询、核验和交付始终保留用户指定的广告位集合、时间、端、版本、分组、实验和其他限制。能传的条件全部传入，不能直接筛选的逐条核对，未经同意不得扩大范围。无法验证的标为待核实，不用范围外样本补位。
- 关键字命中只产生候选。精确找创意时，在同一条广告中核对 `ideaId` 和 `placeId`。`cmatch` 需在目标详情或实况预览中验证，不能由 `mts`、视频特征或广告位映射推断。多广告响应不可跨条拼条件。
- **找样本**逐个查，达到要求的有效样本数就停，默认一个。**逐项核对**按输入分别给结果，首个命中不结束整批。“最多建 N 个任务”是整次请求的新建上限，含回退任务。提交前查重，不并发试探或超时重提。

## 操作与交付

- **接口优先，UI 仅限迫不得已**：NativeAds、Trace、Workbox 和映射查询默认走同源接口。列表查重、轮询、结果核验和能接口化的创建/换桩都用接口；参数规则查参考文档和选项接口，不先点表单“确认参数”。只有该单步在当前环境确实无法走接口（如 Full CDP 未开启且用户不开启时的单次写 POST、未核实的复杂转换或专属表单、用户明确要求交互页面）才用最小 UI 完成该单步；其余步骤仍用接口，不因一步 UI 把全流程改回点页面。允许建任务时用接口严格串行提交，不为“改用接口”重复征求确认。
- **同源 `fetch` 的执行位置**：在已登录 Edge 的 `https://render.baidu-int.com` 页面主世界（CDP `Runtime.evaluate`）里做 `fetch`，由浏览器自动携带 Cookie。不要直接在 `tab.playwright.evaluate` / `locator.evaluate` 里写 `fetch`（该只读代理沙箱没有 `fetch`、`XMLHttpRequest` 或 `createElement`），也不要因此去点 UI。CDP 未开启时 GET 走同 profile 辅助标签页直开 `/api/...` 并分片解析，POST 才考虑上述单步 UI，不走外部 `curl`。
- **凭据边界（不作为点 UI 的理由）**：不索取 Cookie/token，不读 `document.cookie`，不用 CDP 的 `Network.getCookies` / `Network.getAllCookies` 等抓 Cookie，不把 Cookie、token、鉴权头复制给 `curl`、外部脚本、其他 profile/源或写入文件/回复。“不用外部客户端重放”只禁止把凭据拿出浏览器去重放，**不禁止页内同源 `fetch`**。登录失效时在浏览器正常登录；安全策略明确拒绝时停止说明，不换辅助页或 UI 绕过。
- 连接、换桩、断开、删除均需用户明确要求。`disconnect-stub` 会断开设备全部桩，先核对现状和新物料，影响其他未授权连接时先确认。删除 Trace 任务前唯一定位目标。Trace 新建接口超时或响应不明按“可能已受理”只重查列表，绝不重发或改点 UI 重提。
- 在页内按需提取白名单字段，避免整页快照或复制完整请求响应。仓库、日志和回复不包含设备标识（`cuid`/`baiduid`）、用户标识、客户端 IP、鉴权信息、二维码或实况链接，也不打印内嵌了查询条件的 `expression`/`body` 字符串。Trace 行链接里的 `remote` 是 Render Tool 服务端地址参数，不属于客户端/设备 IP，可保留。
- 说明来源、实际查询条件和覆盖范围、候选总数、有效命中及未核实项。异步任务注明状态、报告标识和实际时间窗。0 条仅说明该范围内未命中。已收录记录和抽样都不能证明业务全量、无投放或无曝光。
- 要链接时，NativeAds 交付带已核实筛选和记录 `_id`（URL 的 `mtId`）的详情页链接；Trace 按 [Trace API 链接交付规则](references/render-tool-trace-api.md#5-链接交付) 交付报告链接或行详情链接。参数已由接口核实且 URL 规则明确时直接生成并如实注明是否重开页面核验，不强制开弹窗验证。保留用户要继续操作的结果弹窗。Workbox 分别说明当前连接和客户端实际命中情况。
