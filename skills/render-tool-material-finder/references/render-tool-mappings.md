# Render Tool 编码与字段速查

核实日期：2026-12-17。用于在查找原生物料或实时物料前，把中文名称、数字 ID 和业务字段先对上号，避免每次重新翻页面或猜值。

## 来源与边界

本页混合了两类信息：

1. **前端固定映射**：来自 Render Tool 当前前端包中的 `PRODUCT_MAP`、`easyModeOptions`、`styleOptions`、`MT_GROUP_LIST`、`OSNAME_MAP`、`DEEPLINK_MAP` 等常量。它们比样本推断稳定，但页面改版后仍可能变化。
2. **实时接口快照**：2026-12-17 在已登录 Edge 中读取的 `/api/feature` 和 `/api/getPlaceMap?...`。这两类目录会持续新增或调整，不能把某天的数量或候选集当成永久全量。

优先用本页完成“名称 → 编码”的初步判断，再用选项接口或接口结果核验当前上下文是否可选（接口无法确认时才用页面下拉）。不要把中文产品名直接猜成 `product` 值，也不要把同名的不同 `mts` 合并。

## 产品线：`product` 与数值 `productId`

### NativeAds / `/trace` 使用的产品线编码

前端 `PRODUCT_MAP` 当前包含：

| 中文名称 | `product` |
| --- | --- |
| 百度App | `shoubaiapp` |
| 百度极速版 | `shoubailite` |
| 百度大字版 | `shoubaibigfont` |
| 荣耀白牌 | `honor` |
| 好看视频 | `niceapp` |
| 好看极速版 | `niceapplite` |
| 贴吧App | `tiebaapp` |
| 疾风模块(wind) | `wind` |
| SDK模块(thor) | `thor` |
| 多条物料 | `multi` |

`product` 是原生物料和 `/trace` 常用的英文产品线编码；NativeAds 的 `product` 值必须来自当前页面/接口选项，不能凭中文名自行拼接。

### 请求里的数值 `productId`

`/api/getPlaceMap` 的 `productName` 是另一套展示名。2026-12-17 快照中，非空名称与数值 `productId` 的对应关系如下（名称沿用接口原值，如“手百极速app”对应页面里的“百度极速版”）：

| `productId` | `productName` 快照 |
| --- | --- |
| `2` | 贴吧app / 贴吧pc / 贴吧wise |
| `7` | 新闻wise |
| `8` | 手百app / 手百wise |
| `9` | 手机百度浏览器 |
| `17` | 贴吧框结合版 |
| `18` | 大搜 |
| `19` | 百度糯米 |
| `22` | 汇川 |
| `24` | bes |
| `25` | 好看视频 |
| `26` | 百度阅读app |
| `27` | 文库wise |
| `29` | 手百极速app |
| `30` | 全民app |
| `52` | 手百大字版 |
| `55` | 小米白牌 |
| `65` | 好看极速版 |
| `70` | 荣耀白牌 |

接口中还有大量 `productName` 为 `-` 的记录；上表只列有名称的已观察项。只有当用户明确指的是数值 `productId`（产品线 ID）时，才使用这里的对照并以详情中的 `req.ads[0].productId` 为准。用户只说 `pid` 时先确认其含义，不要直接把它映射成 `productId`；`productId`、`cpid`、`user_info.pid` 和记录 `_id` 也不是同一字段。

## 样式：`mts` / `mt` / `mainMtId`

### 样式名称总表

Render Tool 的 `/trace` 简单模式用 `idea<数字>` 作为选项键，名称显示为“中文名 + 数字”。NativeAds 的筛选值不带 `idea` 前缀，直接使用同一数字，例如 `idea16518` 对应 `mts=16518`。

| `mts` | 当前简单模式名称 | 其他已见叫法 / 说明 |
| --- | --- | --- |
| `3177` | 单图 3177 | 旧 `styleOptions` 里叫“小图样式” |
| `3176` | 三图 3176 | 旧 `styleOptions` 里叫“三图样式” |
| `16515` | 大图 16515 | 旧 `styleOptions` 里叫“大图样式” |
| `16511` | 三图下载 16511 | 下载类 |
| `16512` | 单图下载 16512 | 下载类 |
| `16513` | 大图下载 16513 | 下载类 |
| `16510` | 小图视频 16510 | 视频类 |
| `16518` | 大图视频 16518 | 视频类；不是 `cmatch` |
| `16525` | 大图下载 16525 | 与 `16513` 同为“大图下载”标签，但 ID 不同，不可互换 |
| `16532` | 竖版大图视频 16532 | 竖版视频类 |
| `16538` | 竖版大图视频下载 16538 | 竖版视频下载类 |
| `16545` | 表单叠加样式 16545 | `subIdea` 叠加样式，常出现在组合串里，如 `16518_16545` |

使用规则：

- 用户说“大图视频”时先查 `16518`；说“竖版大图视频”时查 `16532`；不要因用户给的样例 URL 里恰好选了别的 `mts`，就把它当目标样式。
- `16513` 和 `16525` 当前都显示“大图下载”，要保留完整数字 ID，不要只写“大图下载”。
- `3177` 在两个历史表中分别叫“单图”与“小图样式”；引用时同时给数字 ID，避免歧义。
- NativeAds 的 `mts` 可以是 `16518`，也可以是 `16518_16545` 这样的组合串。先按单个 ID 查表，再看当前上下文有没有该组合。

### 样式分组（`MT_GROUP_LIST`）

以下常量用于按形态/用途归类，**一个样式可以属于多个组**。这些是组归属，不替代上表的正式样式名称，也不表示当前 NativeAds 上下文一定提供该组合。

| 分组 key | 展示名 | 包含的样式 ID |
| --- | --- | --- |
| `tuwen` | 图文样式 | `3176`, `3177`, `16515` |
| `link` | 链接 | `3176`, `3177`, `16515`, `16510`, `16518`, `16532`, `16523`, `16546`, `16556`, `16557`, `16564`, `16565`, `16566`, `16567`, `16568`, `16572`, `16589` |
| `download` | 下载 | `16511`, `16513`, `16525`, `16538`, `16574`, `16575`, `16576`, `16889004`, `16889005`, `16889006`, `16889007`, `16889008`, `16891001`, `16893001`, `16893003`, `16895001` |
| `video` | 视频 | `16510`, `16518`, `16525`, `16532`, `16538`, `16892002`, `16893003`, `16894001`, `16895001`, `16579`, `16891001`, `16584`, `16585` |
| `vertical_video` | 竖版视频 | `16532`, `16538` |
| `video_download` | 视频下载 | `16525`, `16538`, `16891001`, `16893003`, `16895001` |
| `interact_video` | 轻互动视频 | `16561`, `16893001` |
| `interact_video_download` | 轻互动视频下载 | `16893001` |
| `video_link` | 视频链接 | `16510`, `16518`, `16532`, `16579`, `16892002`, `16894001` |
| `act` | 随心互动 | `16546`, `16556`, `16557`, `16564`, `16565`, `16566`, `16567`, `16568` |
| `act_download` | 随心互动下载 | `16574`, `16575`, `16576`, `16889004`, `16889005`, `16889006`, `16889007`, `16889008` |
| `live` | 直播 | `16562`, `16584`, `16585` |

注意：`MT_GROUP_LIST` 是前端按形态/用途维护的分组快照，不保证与上方样式名称表中的“下载”全集一致。例如 `16512` 的正式名称是“单图下载”，但当前 `download` 分组没有列出它。因此不要用 `download` 分组反推出全部下载样式；用户要找下载类物料时，优先按上方名称/数字 ID 精确选择，或在 NativeAds 使用 `feature=isDownloadMts` 后再核对具体 `mts`。

## 特征：`feature`

NativeAds 页面的“特征”选项会随产品线和前序条件动态变化；`/api/feature` 当前返回 520 条目录。以下列出已核实、与物料形态最相关的常用项：

| `feature` | 中文说明 |
| --- | --- |
| `isAndroid` | 是否是Android |
| `isBigFont` | 是否是大字版 |
| `isDownloadMts` | 是否下载样式 |
| `isVideoMts` | 是否视频样式 |
| `isVideoDownloadMts` | 是否视频下载样式 |
| `isHorizontalVideoMt` | 是否横版视频样式 |
| `isSingleMt` | 非叠加样式 |
| `isPrerenderSchema` | 是否预渲染schema方案 |
| `isUseNewCommand` | 是否走新CMD |
| `isHN` | 是否是hn频道 |
| `isSupportNewIncentiveImageStyle` | 激励视频新图文样式(719尾帧) |
| `isHarmonyOS` | 是否是鸿蒙 |
| `isAppLink` | 是否是鸿蒙App Linking |
| `isHarmonyOSDownloadUseDeeplink` | 鸿蒙下载类物料是否使用deeplink调起 |
| `isIdea16562` | 是否是图片直播 |

需要确认其他 `feature` 的准确中文说明时，不要更新整份静态表再查找，用[同源接口公共通道](render-tool-api.md)的同源接口读取（推荐 `mode: "feature"`，`args: {keyword: "<名称或说明关键字>"}`，页内/本地只回传匹配项）：

```text
GET https://render.baidu-int.com/api/feature
```

响应 `data` 是数组，每项至少包含 `name`、`desc`、`type`、`optional`、`template`。按 `name` 或 `desc` 关键字筛选后只返回少量结果（`renderApi` 的 `feature` 模式只回传 `name`/`desc` 白名单并给出 `totalMatched`）；不要把数百条目录整段写进回复或仓库。

## `cmatch`：广告位场景映射，不是样式 ID

### 它是什么、在哪里看

- `cmatch` 是广告位/场景一侧的编码。在 `/api/getPlaceMap` 中它叫 `mingtouCmatch`；在 NativeAds 详情样本里可见于 `req.ads[0].adm[0].ext.cmatch`、`res` 内的 `ad_info.cmatch`，并在“实况预览”中显示。
- 它不是 NativeAds 的筛选项，也不是 `mts` 的同义词。同一个 `mts` 可以有多条不同 `cmatch` 的记录；同一个 `cmatch` 也会对应很多 `placeId`、产品线和端类型。
- 当前前端未见 `cmatchName` 或静态“数字 → 中文名”字典。准确含义应通过 `getPlaceMap` 中该 `cmatch` 绑定的 `shortPlaceName`/`srcId`/`productName`/`osType`，以及具体物料的详情来理解，不要臆造统一中文名。

2026-12-17 的接口快照中：

- `cmatch=719` 被 468 个广告位条目使用，其中 451 个的 `srcId=1306`；这些条目的 `shortPlaceName` 大量包含“短小融合”“主feed”“插楼”等场景描述。
- 用户的真实示例 `placeId=1627282640731` 对应：`srcId=1306`、`productName=手百极速app`、`productId=29`、`osType=2`、`mingtouCmatch=719`，名称是“Android手百极速版APP主feed短小视频短小融合形态”。这只说明该广告位的配置，不能推出“所有 719 都是大图视频”，也不能推出“`mts=16518` 的所有记录都是 719”。
- 旧页面 `optionList:["545","719"]` 只是某一页面的下拉候选，不是完整 cmatch 字典；前端另有默认值 `DEFAULT_CMATCH_SRC_PID={cmatch:"545",srcId:"1092",productId:"8",placeId:[]}`，只是某个报表的初始配置，也不代表业务定义。

### 实时查法：`/api/getPlaceMap`

需要把 `placeId`、`srcId`、`cmatch`、产品线对应起来时，优先用[同源接口公共通道](render-tool-api.md)的同源接口读取这个只读接口（推荐 `mode: "place-map"`，`args` 传 `placeId`/`cmatch`/`srcId`/`productId` 至少一个过滤条件）：

```text
GET https://render.baidu-int.com/api/getPlaceMap?from=placeId&to=shortPlaceName_srcId_mingtouCmatch_productName_osType_placeName_platformType_renderType_productId_placeId_renderIdeaType
```

返回结构：

```json
{
  "errno": 0,
  "data": {
    "<placeId>": {
      "placeId": "...",
      "shortPlaceName": "...",
      "placeName": "...",
      "srcId": "...",
      "mingtouCmatch": "...",
      "productName": "...",
      "productId": "...",
      "osType": 2,
      "platformType": "...",
      "renderType": "...",
      "renderIdeaType": "..."
    }
  }
}
```

使用方式：

- 已知 `placeId`：在页面内解析 JSON 后取 `data[placeId]`，即可一次读到 `mingtouCmatch`、`srcId`、产品线和端类型；同时检查 `placeId` 是否确实存在。
- 已知 `cmatch`：在页面内对 `Object.values(data)` 过滤 `mingtouCmatch === "<目标值>"`，再按 `srcId`、`productName`、`shortPlaceName` 汇总。不要把它展开成上千行回复。
- 已知 NativeAds 记录：仍以该行详情/实况预览里的 `cmatch` 为准；`getPlaceMap` 只用于解释该广告位在整体站点里的映射。
- 该接口的 `data` 很大（2026-12-17 快照 3883 个 placeId），必须先用 `place-map` 模式的过滤参数在接口投影层筛选，或走辅助页时在 REPL 内解析后先过滤再输出，只返回少量结果；不要把整张地图拉回工具输出。
- `getPlaceMap` 需要登录态，复用当前浏览器会话，不能复制 Cookie 到外部命令行；这条边界不妨碍页面主世界的同源 `fetch`。

## 公共枚举与渲染类型

| 字段 | 编码 |
| --- | --- |
| `osType`（前端 `OSTYPE` / `OSNAME_MAP`） | `1=IOS`，`2=Android`，`3=HarmonyOS`，`4=其它` |
| `isDeeplink` | `0=否`，`1=是` |
| `renderType`（前端展示切换） | `3=通用路由`，`9=不请求render`，其余显示“默认” |

- Workbox 的 `workbox-render-response.osType` 与上面的 NativeAds `OSNAME_MAP` 不一定是同一套取值：2026-12-28 已核实存在不一致样本。选目标渲染返回时以当前 Workbox 的返回分组和实际设备命中的 `placeId` 为准，不要直接套用本表的 `osType` 编码。

## 容易混淆的字段

| 名称 | 归属/含义 | 不要混淆 |
| --- | --- | --- |
| `product` | NativeAds/`/trace` 的英文产品线编码，如 `shoubailite` | 不是 `productId` |
| `productId` | 请求里的数值产品线 ID，如极速版样本 `29`、大字版样本 `52` | 不是 `cpid`、`pid` 或 NativeAds 的 `product` |
| `src` / `srcId` | 来源/广告位系列 ID，如 `1306` | 不是 `placeId` 或 `cmatch` |
| `placeId` | 广告位 ID，通常为长数字或短字符串 | 不是 `cmatch` |
| NativeAds `mts` | 完整样式值，如 `16518` 或 `16518_16545` | 不可只用主样式证明叠加组合命中 |
| 详情 `mt` / `mainMtId` | 样式或主样式 ID，如 `16518` | 核对具体记录时同时看完整 `mts` |
| Trace 结果列 `mtId` | 样式 ID | 不可当作 NativeAds 记录 `_id` 拼详情链接 |
| `_id` | NativeAds 元数据记录 ID（Mongo 风格字符串） | URL 中 `mtId=<_id>` 的 `mtId` 指的是它，不是样式数字 |
| `template_styleid` | 样式模板编号 | 不是 `mts` |
| `ideaId` | 创意 ID | 不是 `mts` |
| `cpid` | 渠道编码（样例 `1001`） | 不是 `productId`；`user_info.pid` 是用户字段，也不是物料 `pid` |
| `cmatch` / `mingtouCmatch` | 广告位/场景匹配编码，如 `719` | 不是样式 `mts`，不是筛选表单字段，也不是产品线 |

## 快速查询顺序

1. 中文样式名 → 先查本页“样式名称总表”，得到 `mts`；同名的 `16513`/`16525` 必须问清或靠上下文确认。
2. 中文产品线 → 先查 `PRODUCT_MAP`；数值 `productId` 则查本节。当前上下文是否提供该组合，仍以 NativeAds 页面或接口为准。
3. 代码/字段名（`isVideoMts` 等）→ 先查“特征”表；不在表内就读取 `/api/feature` 精确匹配。
4. `placeId` / `cmatch` / `srcId` → 读取 `/api/getPlaceMap`，再回到 NativeAds 详情或实况预览核验。
5. 任何查询结果都只把完成目标所需的字段写进回复；`cmatch` 不是 NativeAds 筛选项，不能用一条静态表替代对具体记录的核验。
