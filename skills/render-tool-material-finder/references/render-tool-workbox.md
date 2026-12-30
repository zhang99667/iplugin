# Render Tool Workbox 物料与测试桩

2026-12-28 的页面观察覆盖 `/workbox?id=<workboxId>` 的渲染物料、渲染返回和设备测试桩。`/workbox` 与 `/metimaterial`、`/nativeadsMetimaterial`、`/nadMaterialPreview` 各有独立入口。

## 什么时候用

- 用户给出 `/workbox?id=...` 链接，或要求查看某个工作台的输入物料、渲染返回、碎片或连接状态。
- 用户要求把某条渲染返回连接到已绑定设备，切换设备当前使用的物料，或断开测试桩。
- 只是查已收录的原生物料元数据时用 `/nativeadsMetimaterial`；查最近 48 小时样本时用 `/trace`。

连接、切换和断开桩会改变设备当前状态，只在用户明确要求时执行。读取接口是只读 GET，`connect-stub` 和 `disconnect-stub` 是带副作用的 POST；接口可执行不代表放宽这些授权条件。

## 页面和接口

工作台入口：

```text
https://render.baidu-int.com/workbox?id=<workboxId>
```

页面底层接口：

```text
GET  /api/workbox-render-material?fields[parentId]=<workboxId>&t=<ms>
GET  /api/workbox-render-response?fields[parentId]=<workboxId>&t=<ms>
GET  /api/work-project?fields[_id]=<workboxId>&t=<ms>
GET  /api/user-info?t=<ms>
POST /api/connect-stub
POST /api/disconnect-stub
```

`t` 使用当前毫秒时间戳防缓存。`work-project` 在已核实样本中返回项目级 `fragmentMap`，只有需要处理碎片时才读取。`user-info` 的 `deviceMap` 保存当前用户的设备列表，页面最多保留 20 台设备。

页面 WebSocket 路径是 `/api/websocket`。观察到的 `updateStubMap` 为 `{ "<渲染返回 _id>": ["<设备标识>"] }`，设备列表变化来自 `getCuid<userName>` 和 `getBaiduid<userName>`。在页内用同一绑定设备的 `cuid` / `baiduid` 精确反查所有匹配键。仅凭接口成功、设备已绑定或没收到事件，均不能断言当前连接状态。

接口需要 Render Tool 登录态。调用方式统一按[同源接口公共通道](render-tool-api.md)：默认在已登录 `https://render.baidu-int.com` 页面主世界（CDP `Runtime.evaluate`）用同源 `fetch` 调上述 GET 和 POST，浏览器自动带 Cookie，不读取或复制 Cookie。注意 `playwright.evaluate` 只读沙箱没有 `fetch`，不要在它里面直接调接口。

CDP 未开启时的回退顺序：只读 GET（渲染物料、渲染返回、项目碎片、`user-info`）走路径 B 的同源辅助标签页导航读 JSON；写操作 POST（`connect-stub`/`disconnect-stub`）在 CDP 未开启且用户不开启 Full CDP 时，**只对那一次必要写操作**用页面上的连接/断开控件完成（路径 C），前后核对仍走接口。绝不改走抓 Cookie 的脚本，也不在 POST 超时后换 UI 再点一次。

构造 `connect-stub` 请求体需要大段 `req`/`sourceJSON` 时，在路径 A 的同一段 `Runtime.evaluate` 表达式内先 `fetch` 读取目标渲染返回、在页内内存中组装 `req`/`res` 再发 POST，最后只返回 `errno`、简短 `errmsg` 和目标 `_id` 等白名单结果，避免把 `sourceJSON` 整包传出再传回。

## 分清输入物料和渲染返回

- `workbox-render-material` 是输入物料，里面是 `mt.req` / `mt.res`，不是连接桩要提交的那份结果。
- `workbox-render-response` 是生成后的渲染返回，也是连接设备时选择的那一行。常用字段：

| 字段 | 用途 |
| --- | --- |
| `_id` | 渲染返回 ID，也是 `updateStubMap` 里的键，以及 `connect-stub` 的 `res.sourceId` |
| `sourceId` | 对应输入物料的 `_id` |
| `req` | 传给 `connect-stub.req` |
| `sourceJSON` | 连接桩时使用的响应主体 |
| `placeId` | 传给 `connect-stub.placeId` |
| `osType` | 当前返回所属端类型，先按当前 Workbox 的返回分组核对 |
| `fragmentNameList` | 这条渲染返回仍需应用的碎片列表；空数组时不要再套输入物料的碎片列表 |
| `channelPage` | 有值时原样传给 `connect-stub.channelPage` |

同一工作台可能同时有多个端或多个广告位的渲染返回。先按当前工作台返回的 `osType`、`placeId` 和 `sourceId` 分组，再按目标设备确认。Workbox 的 `osType` 与 NativeAds 前端 `OSNAME_MAP` 不一定是同一套编码，2026-12-28 的样本中已经出现不一致；不要直接套用 [render-tool-mappings.md](render-tool-mappings.md) 里的 `osType` 表。

## 连接、切换和断开测试桩

### 先只读核对

1. 核对工作台 ID、`deviceMap` 中唯一目标设备和当前连接映射。映射尚未加载、过期、只看到局部更新或不能区分设备时，从当前页面重新确认。未确认前不改连接。仅查看时到此为止。
2. 连接或切换前确认渲染返回 `_id`、输入物料 `sourceId`、端和广告位与用户目标一致。多条返回仍无法区分时，给出脱敏候选让用户指定。只断开时无需选新物料。
3. 先准备并核对 `req`、`sourceJSON`、碎片、`placeId` 和可选 `channelPage`。无法确认新物料可用时保留旧桩。实际操作前再核对一次连接，若发生变化，重新判断影响范围。

| 当前情况 | 处理 |
| --- | --- |
| 目标返回已连且内容未变，用户只要求连上 | 保留现状，不重复断连。若用户要求更新同 ID 的内容，仅凭 ID 无法证明已更新 |
| 确认设备无桩 | 要连接时直接连，要断开时报告已断开，不发多余 POST |
| 仅有用户明确要替换的旧桩 | 新物料就绪后断开，确认旧桩已清除再连接 |
| 其他桩也会被清除、只要求连接却要覆盖旧桩、只要求断其中一条 | 说明设备级影响。未明确授权清除全部受影响连接时先确认，禁止自行断开 |
| 明确要求断开该设备全部桩 | 核对设备和现有连接后断开一次，再确认该设备已从相关映射中移除 |

如能确认最新完整映射且已选定目标返回，可在页面函数内使用 [stub-state.js](../scripts/stub-state.js) 的 `stubState(snapshot, device, targetId)`。传入 `updateStubMap` 的映射、同一绑定设备和目标渲染返回 `_id`。只返回状态、该设备关联的返回数量和目标是否已连。`unknown` 时按上文重新确认。脚本不判断授权、不发请求。

### 请求与验证

`disconnect-stub` 会断开该设备的**全部桩**，没有在此流程中核实过按返回 ID 单独断开的能力。

```text
POST /api/disconnect-stub
```

请求体用设备在 `deviceMap` 中的标识，`cuid` 和 `baiduid` 按实际存在的值传一个或两个：

```json
{"cuid": "<cuid>"}
```

连接使用 `POST /api/connect-stub`。以下占位符表示字段来源，`req` 和 `res` 使用当前页面要求的实际类型，不要把对象或提示文字当作 JSON 字符串提交。设备标识按当前绑定值提供。

```json
{
  "req": "<渲染返回的 req>",
  "res": "<sourceJSON 应用碎片后的结果，加上 isStraightResponse=1 和 sourceId=渲染返回 _id>",
  "placeId": "<渲染返回的 placeId>",
  "cuid": "<设备 cuid>",
  "baiduid": "<设备 baiduid，没有就省略>",
  "channelPage": "<渲染返回有值时传>"
}
```

`res.sourceId` 必须填渲染返回的 `_id`。页面曾提示“设备已连接桩，时间持续 2 小时，需要手动断开连接”，以当前提示和映射为准。

- 连接确认要区分“接口受理”和“映射已生效”：POST 返回 `errno === 0` 后，服务端会通过页面已有 WebSocket 广播 `updateStubMap` 来刷新映射。用接口 POST 时**不要再去点连接按钮验证**，保持目标 Render Tool 页面开着，等 WebSocket 推送后用只读方式核对页面目标行的连接角标/映射（或拿到完整映射快照时用 `stub-state.js`）；若 `updateStubMap` 角标尚未刷新或拿不到完整映射，如实报告“接口返回成功，但当前连接映射尚未核实/刷新”。仅凭 `errno === 0` 或设备在 `deviceMap` 中不能断言当前已连。纯 UI 操作时分别核对页面反馈和实际连接映射。
- 如果 POST 超时、业务结果与映射不一致或断开后连接失败，先用接口/只读页面状态重查现状（不依赖单次响应猜测）。明确说明旧桩是否已断、新桩是否已连、哪些仍未知。**不重复 POST，也不改用 UI 再点一次连接/断开**；确认未生效且用户授权恢复、或能准确还原时才执行下一步有界操作，再核对映射。

## 什么时候要应用 fragmentMap

2026-12-28 核实的样本里，输入物料带 `fragmentNameList`，但对应渲染返回行的 `fragmentNameList` 为空，`sourceJSON` 已经包含最终字段；这种直接使用 `sourceJSON` 即可。以后连接时看渲染返回行的字段，不要直接拿输入物料的碎片列表再套一次。

只有渲染返回行的 `fragmentNameList` 非空，才按页面逻辑读取项目的 `fragmentMap` 并应用。前端逻辑会：

- 按 `fragmentNameList` 找到 `fragmentMap` 的 `path` 和 `value`；有 `activeForkKey` 时取对应 `forkMap` 分支的值；
- 把路径和字符串值里的 `${mainMtId}` 替换为当前 `mainMtId`；
- 对 `ads.0.adm.0.ad_base_info.mt_newstyle` 做字符串与 JSON 的转换，对 `ads.0.adm.0.ext.triggered_query` 去掉 `\u0001`；
- 调整动态 ID 字段：`ads[0].winfoid`、`ads[0].adid`、`ads[0].adm[0].ext.title_sign_str`、`ads[0].adm[0].ad_base_info.winfo_id`、`ads[0].adm[0].ext.adid`，分别加 1、2、3、4、5。

这些转换来自当时的前端逻辑。字段缺失、为 null、分支不明确或无法确认当前转换规则时，让页面完成用户授权的那一次连接属于允许的“迫不得已单步 UI”（路径 C），只做这一次连接且其余核对仍用接口；也可以在接口字段核实无误后直接在页内按上述纯函数规则转换再 POST。不能为观察请求额外连接一次，也不要在页面已处理后再次应用碎片或调整动态 ID。

## 生效和验证

- `connect-stub` 只影响之后新的广告请求。已经加载的响应、已经打开的页面或已经缓存的广告不会自动替换成新物料。
- 连接成功后让客户端重新发起命中该 `placeId` / `osType` 的广告请求，再检查页面；不要默认强杀客户端或冷启。
- 改客户端全局配置和换 RenderTool 桩是两件事；前者是否需要冷启按具体业务规则处理。
- 没有出现新物料时，依次核对：设备标识是否正确、`updateStubMap` 是否还在、当前响应 `placeId`/`osType` 是否和目标设备匹配、客户端是否真的发出了新的广告请求。不要先反复重连或反复冷启。

## 收尾与隐私

- 验证完成后按用户要求断开测试桩，避免设备继续命中测试物料。
- 不要把完整 `req`、`sourceJSON`、`fragmentMap`、Cookie、token、设备 `cuid`/`baiduid` 或设备链接写进仓库和回复；需要排障时只投影完成目标所需的字段。
- 工作台页面的表格和设备列表结构可能变化，页面操作时按可见标签和当前行内容定位，不依赖固定行号。
