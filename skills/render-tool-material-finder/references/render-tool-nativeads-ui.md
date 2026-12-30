# Render Tool `/nativeadsMetimaterial` 界面笔记

**本文件是 UI 兜底笔记，不是默认入口。** 已收录元数据默认走 [NativeAds API](render-tool-nativeads-api.md) 和[同源接口公共通道](render-tool-api.md)，只有接口确实无法完成当前单步或用户要求页面交互时才操作下面的界面。

核实日期：2026-12-16，补充核实 2026-12-17。以下内容是当前页面、交互和返回字段的观察结果，不是对后端能力或数据时效的承诺。选项和样本数会变化，页面改版时应重新读取当前界面。

## 入口和定位

- 页面地址：`https://render.baidu-int.com/nativeadsMetimaterial?collectionName=nativeads`
- 左侧导航名称是“原生物料查询”。它与以下入口不同：
  - `/metimaterial` 的“物料查询”是另一个字段更多的旧页面；
  - `/nadMaterialPreview` 的“原生生成物料预览”偏向设备/场景预览，不提供这里的元数据检索表；
  - `/trace` 的“实时物料直达”用查询任务做实时抽样或最近 48 小时 cuid 查询。
- 这一页是只读的检索和查看界面，没有任务创建、删除、批量导出或下载入口，也没有日期范围筛选。
- 页面可能从 URL 和浏览器本地存储恢复上次筛选及弹窗状态；进入后先读表单实际值，再决定要不要改。在已加载页内点“查询”最稳妥，不建议把 URL 参数当成稳定的自动查询协议。

## 筛选表单

按页面从上到下的顺序：

| 页面标签 | 字段 | 形式与已核实的行为 |
| --- | --- | --- |
| 产品线 | `product` | 可搜索、可清空的单选下拉。已观察到“百度大字版”对应 `product=shoubaibigfont`、“百度极速版”对应 `product=shoubailite`（其 `productId` 样本值为 29） |
| `src` | `src` | 可搜索、可清空的单选下拉；选项依赖产品线，示例值有 `1306` |
| `PlaceId` | `placeId` | 单选下拉；选项标签形态是“数字 ID / 广告位名称”，如 `1627282485687 / …主feed短小视频_短小融合形态` |
| `mts` | `mts` | 单选下拉；值是样式 ID 字符串，既可以是 `16518`，也可以是叠加样式的组合串 `16518_16545` |
| 端类型 | `osType` | 单选下拉；页面显示 `IOS`、`Android`，对应内部值 1、2；其他内部值可能显示为“其它” |
| 版本号 | `mainAppver` | 单选下拉，形如 `13.17`、`13.44`、`13.73`；样本文档中它是归一化版本，请求内 `appver` 可能是更长的四段版本 |
| 特征 | `feature` | 可搜索的单选下拉，选项带英文特征名和中文说明；选项数量随前序条件变化 |
| 关键字 | `text` | 自由文本；支持正则和 KV 模式，见下节 |
| Deeplink物料 | `isDeeplink` | 单选下拉；页面显示“否/是”，内部值 0/1。该选项依赖上下文，某产品线可能只出现“否” |

下拉框都是单选且带搜索；选项不是全局静态清单。已核实的级联顺序是：

```text
product → src → placeId → mts → osType → mainAppver → feature → isDeeplink
```

源码状态里还有一个 `enames` 字段，但当前表单没有给它渲染可见控件，不应作为普通用户入口。更改上游字段后，页面会清空它后面的所有已选字段；因此选完 `产品线`/`src` 后要等下一级选项加载，再继续选 `PlaceId`、`mts` 或 `feature`。页面首次进入遇到空列表时可能按已恢复的筛选条件自动查询，不要把自动出现的结果当作新查询任务的提交。

页面恢复旧筛选时，如果 `product`、`src`、`mts` 恰好与新查询相同，重新选择上游不会产生值变化事件，也就不会清空残留的 `placeId`、`osType`、`mainAppver`、`feature`、`text` 或 `isDeeplink`。因此每次新查询前都要逐项核对这些字段，并显式清掉全部不属于本次请求的旧值；不能只改前三个字段后直接点“查询”，否则结果会因为旧条件叠加而偏少甚至为空。

界面实测的级联例子：在 `百度大字版 / src=1306` 下，未选 `PlaceId` 时 `mts` 有 `16518`、`16518_16545`、`16525`、`16532`、`16532_16545`、`16538`；选中 `PlaceId=1627282485687` 后，前面的 `mts` 被清空，`mts` 下拉只剩 `16518_16545`、`16532`，同时 `feature` 候选也缩小。因此，只知道 `PlaceId` 时可以先借 `mts` 下拉看当前可选样式，再选一个样式或特征查询；不要把某个上下文里的候选清单当成全局静态映射。

### 样式 ID 与目标字段核验

- NativeAds 页面的 `mts` 下拉主要显示数字/组合串，不直接显示中文样式名。按“大图视频”“大图下载”等名称找样式时，先看 [render-tool-mappings.md](render-tool-mappings.md) 的完整样式名和分组表，再根据当前上下文选择 `mts`；不能从用户给的样例 URL 反推目标样式。同名但不同数字的样式要保留 ID 区分，例如 `16513` 和 `16525` 当前都叫“大图下载”。这些是工具内映射，使用前仍应以当前页面选项为准。
- `isVideoMts`、`isHorizontalVideoMt` 等“特征”描述的是能力/形态，不能单独区分“大图视频”和“大图下载”。需要精确样式时同时核对 `mts`/样式标签、`featureArr` 和详情里的资源类型、尺寸等字段。
- 业务条件“719”在实测样本中对应 `cmatch`：`req.ads[0].adm[0].ext.cmatch`、`res` 内的 `ad_info.cmatch`，以及“实况预览”直接显示的 `cmatch`。当前表单没有 `cmatch` 筛选项；按 `mts`/feature 查出的结果可能混有其他 `cmatch`，必须对目标记录逐一核对。`cmatch` 是广告位/场景映射（接口字段 `mingtouCmatch`），一个值可以对应很多 `placeId`；需要解释某个值或某个 `placeId` 时，按 [render-tool-mappings.md](render-tool-mappings.md) 查询 `/api/getPlaceMap`，不能把它当作样式 ID。

### 必填逻辑

- 没有选 `feature`：`product`、`src`、`mts` 必填。
- 选了 `feature`：只需 `product`、`src`，`mts` 可不填。
- 不满足条件时页面提示 `查询还需填写: …`，不会发出查询。
- 界面实测：在 `PlaceId=1627282485687`、`mts` 为空时选择 `feature=isAndroid` 后点“查询”，没有必填提示并正常返回结果（返回行中可见 `mts=16532`）。这验证了“选特征即可省略 `mts`”，而不是所有查询都必须先知道样式 ID。
- 当前样本产品线（百度大字版、`src=1306`）的“特征”中能看到 `isAndroid`、`isBigFont`、`isDownloadMts`、`isVideoMts`、`isVideoDownloadMts`、`isHorizontalVideoMt`、`isSingleMt`、`isPrerenderSchema`、`isUseNewCommand`、`isHN` 等；说明例如 `isVideoMts=是否视频样式`、`isSingleMt=非叠加样式`。选项会随产品和前序条件变化，不要把这份清单当成全量目录。

## 关键字语法

“关键字”旁边的提示原文是 `kv匹配模式:k$:v 多条匹配连接符:#`。该字段对应查询参数 `text`，检索对象是列表项里的 `text`（请求序列化后的文本），不是对页面上显示的中文标签做匹配。

- **普通关键字**：按正则处理。实测在筛选 `百度大字版 + src=1306 + feature=isVideoMts` 时，`1649593733140` 命中 1 条，`1649593733140|ZZZ_NO_MATCH_987654` 也命中同一条，说明 `|` 可按正则候选值使用；查询含 `.`、`+`、`(`、`|` 等字符的普通文本时先转义，避免把普通文本当成正则。页面节选高亮使用忽略大小写的正则，接口是否也同样忽略大小写没有单独确认。
- **KV 模式**：`key$:value` 针对序列化文本里的 `key`/`value` 查找。已实测 `ideaId$:1649593733140`、`mt_id$:16518`、`placeId$:1672833592018` 都能命中相应字段。键名来自请求 JSON；同一键可能存在于不同层级，所以 KV 比写普通长文本更不容易被标题或 URL 误匹配。
- **多条件**用 `#` 按 AND 收窄。实测 `mt_id$:16518#mt_id$:16532`、`mt_id$:16518#mt_id$:999999` 都为 0 条，`mt_id$:16518#placeId$:1672833592018` 与倒序写法都得到 1 条同时满足两者的记录。
- 多个创意 ID 逐个使用 `ideaId$:<单个值>` 检索，限制了 `placeId` 时同时选中对应广告位。仅在同一普通文本字段查候选时考虑正则并集，不把 `#`、正则或多个关键词共现当作精确的创意关联证明。

以上计数只用于说明 2026-12-16 的查询语义，后端数据更新后数量会变。`k$:v` 中值是否支持更复杂的正则没有完整确认。序列化文本可能包含多个广告，必须在同一 `ads[i]`、同一 `adm[j]` 下核对各自所属的条件。参见[精确核验](render-tool-nativeads-api.md#精确核验)。

## 结果表

查询返回的列表当前展示这些列：

| 页面列 | 实际内容和已核实来源 |
| --- | --- |
| 产品线 | 显示列表项顶层 `product` 的内部值，例如 `shoubaibigfont`，不是表单里的中文名称 |
| 广告位 | 显示 `src`，若有 `channelPage` 一起展示；不要把这个页面列标题误认为一定是 `placeId` |
| 端类型 | 列表项 `osType`，页面本地化显示（样本中 `2` 显示为 Android） |
| 样式 | 显示 `mts`，可能附带 `tpl` |
| 标签 | 由请求中的 `deeplink`/`ulink`、版本和更新时间信息组合生成；例如“13.44版本”“4天前更新” |
| 节选 | 对 `text` 的匹配片段，用于看关键字命中了哪些序列化内容 |
| 操作 | “查看”和“拷贝” |

行内操作：

- **查看**：打开“物料详情”弹窗；URL 会增加 `mtModalVisible=is_1&mtId=<列表项 _id>`。这里的 `mtId` 查询参数是记录 `_id`（Mongo 风格字符串），不是数字样式 ID。
- **拷贝**：页面复制的是 `JSON.stringify(item.req)`，即整段请求对象，并提示“拷贝成功”。它含设备、用户和链接上下文；除非用户明确要求取用，不要点击或把剪贴板内容贴到仓库/回复里。

结果表由服务端分页，界面每页显示 10 条（实测第 1、2 页各返回 10 条，摘要总数保持不变），翻页会重新请求并更新页码。不要把单页 10 条误认为命中总数；报告数量时读页面/响应的总数，而不是数当前屏幕行数。没有观察到批量导出按钮。

## 可打开的详情链接与样例 URL 的边界

- `mtModalVisible` 和 `mtId` 是页面恢复弹窗的 UI 状态，不是查询条件。`mtModalVisible=is_0` 显示列表，`is_1` 直接尝试打开“物料详情”；此时 `mtId` 的值是列表行的 `_id`。
- 已实测在已登录的 Edge 中直接打开完整参数地址，可以恢复筛选并打开详情：

  ```text
  https://render.baidu-int.com/nativeadsMetimaterial?collectionName=nativeads&product=<product>&src=<src>&mts=<mts>&placeId=<placeId>&mtModalVisible=is_1&mtId=<_id>
  ```

- 这个 URL 指向当前页面，未出现在 URL 中的状态可能来自页面本地存储。返回可测试样本时，至少带上已核验的产品线、来源和样式，已知广告位时同时带上。重开后核对记录 ID、实际筛选和目标字段，确认弹窗和 `实况预览` 可用。仅列表时用 `is_0`，不要残留旧的 `mtId`。
- 用户给出的可打开链接可能只是在展示“页面形式”或某个功能（例如“这个页面有链接设备”），并不代表其中的 `mts`、`placeId` 都是目标条件。收到这种样例时应先区分用途；若是形态示例，重新依据目标样式映射和 `cmatch` 等字段筛选，不要把样例筛选值直接当作结论。

## 详情弹窗和实况预览

弹窗标题是“物料详情”，有四个标签：

1. `req`：请求 JSON。可核对 `req.ads[0].placeId`、`ideaId`、`productId`、`osType`、`appver` 以及物料扩展对象；它是设备与用户运行上下文，不能整段复制。
2. `mt_newstyle`：把 `req.ads[0].adm[0].ad_base_info.mt_newstyle` 这个 JSON 字符串解析后展示。样例会看到 `idea<样式ID>` 键、`mts`、`rule<样式ID>`、`version`；在 `idea<样式ID>` 内能看到 `mt`（数字样式 ID）、`template_styleid`，以及 `context_ext`/`gr_ctx` 等仍需再解析的字符串。不要假设所有样式的键名相同。
3. `res`：响应 JSON 查看器。样例会包含 `res.ads[0].mainMtId`、`cpid`、`content[0].data` 等；字段随广告类型变化，只摘取用户需要的值。
4. **实况预览**：显示二维码和 `http://in.render.baidu.com/api/showcase?...` 形态的实况链接，并提示用对应 Android 设备打开对应产品线查看。这里还会直接展示 `srcId`、`cmatch` 和广告位名称，可用来复核目标物料。页面的开关可在“原装信息”和“实时信息”之间切换；实时信息会在 URL 中加入 `isRealtime=1`，并说明会替换 `eids`、`expParam`、`cuid`、`appver`、`osVersion`、`ua`、`iad`、`ad_rank`、`mod` 等字段。提示还说预览不会替换 AFD ext，若广告不对先查 `placeId`，其中 719/1501 尤其需要注意；这是预览提示，不是查询筛选逻辑。

   “链接设备”通常没有同名文字按钮：底部 `.device-select-bar` 里有一个带圆圈的加号（连接桩），点击会弹出“点击圆圈连接桩到对应设备”和“常见问题”。可以先确认这个入口存在并把它留给用户；除非用户要求，不要实际选择或连接设备，也不要声称已经绑定成功。

没有发现“下载素材”“导出 Excel/CSV”或“批量保存详情”按钮。需要原始请求时“拷贝”是整段复制，不是导出文件；不要把实况链接当成可公开传播的页面链接。

自动化读取详情时，不要在 `req` 或 `res` 标签页直接导出整页无障碍树或整个 JSON，因为这些页面会一次性输出大量设备、用户和链接字段。优先在页面内按白名单投影少量目标字段；只需检查预览信息时先切到“实况预览”，再读取必要文本。

## 字段映射与 ID 口径

以下样例来自“百度大字版 / `src=1306` / `mts=16518`”的列表和详情；字段存在与否会随产品和样式变化。

| 用户问题里的概念 | 顶层列表字段 | 详情中的位置 | 注意 |
| --- | --- | --- | --- |
| 产品线 | `product`（如 `shoubaibigfont`） | `req.ads[0].productId`（样例 52） | 页面表单显示中文名，结果顶层可能是英文内部码；两者在同一记录中并列出现 |
| `src` | `src`（如 `1306`） | 请求字段及 `srcId` 等衍生字段 | 广告位列可能借 `src`+`channelPage` 展示，不能只看列名就把 `src` 当 `placeId` |
| `PlaceId` | `placeId`（如 `1672833592018`） | `req.ads[0].placeId` | 结果是该广告位下保存的物料配置，不是曝光事实 |
| 样式 ID / `mts` | `mts` | `req.ads[0].adm[0].ext.mts`、`ori_mt_id`、解析后的 `idea<id>.mt`、`res.ads[0].mainMtId` | 纯样式如 `16518`，组合样式是带下划线的字符串如 `16518_16545` |
| 模板 ID | 视行内 `tpl` 等字段 | `mt_newstyle` 内的 `template_styleid` | 和样式 ID `mts` 不是同一个东西 |
| 端类型 | `osType` | `req.ads[0].osType` | 页面显示 Android/IOS；接口样本文档值为 2/1 |
| 版本 | `mainAppver` | `req.ads[0].appver` | 列表里可能是归一化的两段版本，请求是完整版本号 |
| 特征 | `feature` / `featureArr` | 请求中的对应 feature 字段 | 选 `feature` 会放宽 `mts` 必填，但仍是该特征列表中的记录 |
| Deeplink 标记 | `isDeeplink`（0/1） | 请求和渲染字段中的相关标记 | 标签里的 `deeplink`/`ulink` 是从请求读取并展示的关联链接，不等于筛选值本身 |
| 记录 ID | `_id` | URL 的 `mtId=<_id>` | 是 MongoDB 风格字符串，绝不能当成数字 `mtid` |

### `pid` 到底在哪里

- 当前 NativeAds 列表列、详情标签和样本响应里没有直接名为物料 `pid` 的字段。页面筛选里也没有 `pid` 输入框。
- 样本请求里有 `req.ads[0].productId=52`、`req.ads[0].cpid=1001`；嵌套的 `user_info.pid=15` 位于用户信息，不能当作物料 ID。前端代码中另有把数值产品线 ID 52 映射为“手机百度大字版”的常量，但仅凭这一点仍不宜擅自宣布用户口中的 `pid` 等于某个字段。
- 当用户说“找 pid”时，先按上下文确认：若指的是数值产品线 ID，应读取 `req.ads[0].productId`；若指的是广告位 ID，应使用 `placeId`；若是投放产品/渠道的 `pid`，当前页没有已确认的同名字段。报告时写清字段路径，不要把 `productId`、`cpid`、`user_info.pid` 或记录 `_id` 混成一个值。

## 界面背后的请求（排障参考）

- 查询选项：`GET /api/nativeads-getMetiMtCat?target=nativeads&t=<timestamp>`，带上目标字段之前已选中的字段；返回当前级联下拉的候选项。
- 提交查询：`GET /api/getMtDetail`，带非空的表单字段，以及 `mode=all`、`collectionName=nativeads`、`pn=<页码>`、`t=<timestamp>`。列表响应包含 `data.items`、`data.total`、`data.number` 和 `info.current`/`info.total`。
- 查看一条详情：`GET /api/getMtDetail`，`mode=oneWithExtInfo`、`collectionName=nativeads`、`_id=<行记录 ID>`、`product=<行 product>`、`t=<timestamp>`。这解释了为什么 URL 上的 `mtId` 是 `_id` 而不是样式 ID。
- 页面实际走 `mode=all`。前端包里还定义了带 `projection` 的 `getMtListV2`/`mode=allWithProjection`，但当前页面没有暴露这个入口；不要把开发者接口当成页面功能。
- 列表项顶层常见键：`_id`、`product`、`src`、`placeId`、`mts`、`osType`、`mainAppver`、`feature`、`featureArr`、`isDeeplink`、`text`、`req`；详情还会返回 `res` 等扩展内容。任何完整对象都可能包含敏感设备/用户信息，只保留需要的字段。

## 使用上的限制和未确认项

- 页面只提供已收录元数据的筛选；不能据此给出某日期范围的曝光量、覆盖率、在线状态或完整物料清单。
- 没有日期控件；不能把“最近更新”标签当作历史区间筛选。
- 不同产品线、前序筛选值下的下拉选项不同；没有在当前上下文出现的选项，不应直接写一个接口值冒充页面可选。
- `k$:v` 的复杂值匹配、完整字符转义规则、跨层级同名字段的命中规则还没有逐项穷举；优先用简单键值并读结果字段验证。
- 详情中 `mt_newstyle` 的结构随样式变化，当前只核对了样例的字段路径，没有假定所有样式都有同一套 `idea<id>` 键。
