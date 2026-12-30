---
name: render-tool-material-finder
version: 0.4.0
tags: [render-tool, workbox, stub, trace, nativeads, material, browser, edge, chrome, api]
description: 在 Render Tool（rendertool）查物料、查样式、查看报告或管理 Workbox 设备测试桩。适用于“按 ideaId 找物料”“查 placeId 对应的 mtid”“16518 是什么样式”“原生物料查询”“实时物料直达”“在 trace 页面按 cuid 查最近 48 小时”“实况预览”“Workbox 换物料、连接桩或断开桩”，以及 render.baidu-int.com 的 /nativeadsMetimaterial、/trace、/workbox 链接。单纯写 SQL、跑 DataPilot、查代码样式或分析程序 trace 时不触发。
---

# Render Tool 物料查询与测试桩

先确定用户要查的对象、时间、数据源和操作。区分**指定记录**和**页面示例**，不要把示例 URL 中的 `mts`、`placeId` 或弹窗状态当作目标条件。只读相关参考。

## 选择入口

| 用户目标 | 处理方式 |
| --- | --- |
| 解释样式、产品线、特征、`pid` 或 `cmatch` | 查[编码与字段速查](references/render-tool-mappings.md)相应章节。可直接回答静态对照，注明快照。`pid` 含义不清时先确认 |
| 打开已有报告或物料详情 | 按原页面核对 `reportId` 或 NativeAds 记录 `mtId`。已有 [Trace 报告](references/render-tool-trace-ui.md)冷启动为空时从任务列表定位，禁止重提 |
| 查看工作台、连接、切换或断开设备桩 | 读 [Workbox](references/render-tool-workbox.md)。查看输入物料、渲染返回和连接状态默认只读 |
| 查已收录的元数据、模板、配置 | 走 [NativeAds 只读 API](references/render-tool-nativeads-api.md)。要看 `PlaceId` 联动样式、清空旧筛选或接口不可用时读[界面操作](references/render-tool-nativeads-ui.md) |
| 查最近请求、指定时段是否命中或核对最新变化 | 直接走 [Trace](references/render-tool-trace-ui.md)，复核请求时间。NativeAds 记录无法证明近期命中 |
| 找样本、给可查看的物料链接 | 按下节优先查 NativeAds，必要时查 Trace |

明确的限制优先。“只查已入库”仅查 NativeAds。“不建任务”可看指定的已有结果，不得创建 Trace 任务，包括自动回退。按下节处理后仍缺必要条件时，只问缺项。只讨论操作、解释字段、写 SQL 或查看已有结果时不提交任务、不连接设备。`/metimaterial`、`/nadMaterialPreview` 的表单不能套用到上述入口。

## 按条件找物料

1. 已知中文样式、数字 `mts`、产品线、`feature` 或广告位时先查[映射](references/render-tool-mappings.md)。`placeId` 可用 `getPlaceMap` 辅助确定产品线和 `src`，再核对当前页面候选。保留同名不同 ID 和组合样式，不随意选一个 `mts` 或 `feature` 补齐表单。
2. 具备 `product + src` 且有 `mts` 或 `feature` 时，优先在 `/nativeadsMetimaterial` 做同步查询。`ideaId` 放在关键字 `ideaId$:<单个值>`，已知 `placeId` 同时传入。核对详情时使用同一列表行的 `_id + product`。
3. 用户明确要找物料或拿链接，已知 `ideaId` 且允许建任务时，若仍缺 NativeAds 必填项，或同范围查库后未命中，可直接用 [Trace 抽样片段](references/render-tool-trace-ui.md)。沿用同一 ID 和已知 `placeId`，每个候选至多新建一次，无需重复确认。区分“条件不足，未查库”和“已查库未命中”。权限、接口或解析错误按错误处理。
4. 最近 48 小时内回放指定 `cuid` 用“全量 cuid 查询”。“抽样 / 片段信息”需要时间范围和至少一个精确条件，如 `ideaId`、`placeId` 或样式 `mtId`。禁用“抽样 / 根据物料特征查询”，不创建、轮询或重试此模式。缺少可用条件时说明缺项。

## 何时算命中

- 查询、核验和交付始终保留用户指定的广告位集合、时间、端、版本、分组、实验和其他限制。能传的条件全部传入，不能直接筛选的逐条核对，未经同意不得扩大范围。无法验证的标为待核实，不用范围外样本补位。
- 关键字命中只产生候选。精确找创意时，在同一条广告中核对 `ideaId` 和 `placeId`。`cmatch` 需在目标详情或实况预览中验证，不能由 `mts`、视频特征或广告位映射推断。多广告响应不可跨条拼条件。
- **找样本**逐个查，达到要求的有效样本数就停，默认一个。**逐项核对**按输入分别给结果，首个命中不结束整批。“最多建 N 个任务”是整次请求的新建上限，含回退任务。提交前查重，不并发试探或超时重提。

## 操作与交付

- 复用已登录的 Edge 工作会话。只在已确认的 `https://render.baidu-int.com` 页面内执行同源操作。登录失效时走正常登录，缺少浏览器能力或权限就说明阻塞。不索取、读取、复制 Cookie、token 或鉴权头，不用外部客户端重放。
- 连接、换桩、断开、删除均需用户明确要求。`disconnect-stub` 会断开设备全部桩，先核对现状和新物料，影响其他未授权连接时先确认。删除 Trace 任务前唯一定位目标。
- 在页内按需提取字段，避免整页快照或复制完整请求响应。仓库、日志和回复不包含设备标识、用户信息、IP、鉴权信息、二维码或实况链接。工具页面链接仅在核验且不含敏感参数后交付。
- 说明来源、实际查询条件和覆盖范围、候选总数、有效命中及未核实项。异步任务注明状态、报告标识和实际时间窗。0 条仅说明该范围内未命中。已收录记录和抽样都不能证明业务全量、无投放或无曝光。
- 要链接时，NativeAds 交付实测能打开的详情页，URL 的 `mtId` 用记录 `_id`。Trace 按[报告交付规则](references/render-tool-trace-ui.md)说明能否直达详情。保留用户要继续操作的结果弹窗。Workbox 分别说明当前连接和客户端实际命中情况。
