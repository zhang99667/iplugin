# Render Tool Workbox 物料与测试桩

核实日期：2026-12-28。覆盖 `/workbox?id=<workboxId>` 的渲染物料读取、渲染返回查询，以及把某条渲染返回连接为设备测试桩。`/workbox` 和 `/metimaterial`、`/nadMetimaterial`、`/nadMaterialPreview` 不是同一个工具。

## 什么时候用

- 用户给出 `/workbox?id=...` 链接，或要求查看某个工作台的输入物料、渲染返回、碎片或连接状态。
- 用户要求把某条渲染返回连接到已绑定设备，切换设备当前使用的物料，或断开测试桩。
- 只是查已收录的原生物料元数据时用 `/nativeadsMetimaterial`；查最近 48 小时样本时用 `/trace`。

连接、切换和断开桩会改变设备当前状态，只在用户明确要求时执行。读取接口是只读 GET，`connect-stub` 和 `disconnect-stub` 是带副作用的 POST。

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

页面 WebSocket 路径是 `/api/websocket`。连接设备时关注 `updateStubMap` 事件：它是 `{ "<渲染返回 _id>": ["<设备标识>"] }`；设备列表变化来自 `getCuid<userName>` 和 `getBaiduid<userName>`。验证某台设备当前连着哪条桩时以这个映射为准，不要只看接口返回成功。

接口需要 Render Tool 登录态。遵循本 Skill 的凭据边界：复用已登录的 Edge 会话，不读取、复制或把 Cookie/token 交给外部客户端。执行环境能在已登录页面上下文发同源请求时可直接调 API；不能发同源 POST 时使用页面上的连接/断开操作，不要改走抓 Cookie 的脚本。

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

1. 读取 `workbox-render-response`，选中目标渲染返回，确认它的 `_id`。
2. 如果该设备已有旧桩，先断开：

```text
POST /api/disconnect-stub
```

请求体用设备在 `deviceMap` 中的标识，`cuid` 和 `baiduid` 按实际存在的值传一个或两个：

```json
{"cuid": "<cuid>"}
```

`disconnect-stub` 会断开该设备的全部桩，不是只断开某一条渲染返回。

3. 构造连接请求：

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

`res.sourceId` 必须填渲染返回的 `_id`，不是该返回里的 `sourceId` 字段。页面连接成功后提示“设备已连接桩，时间持续 2 小时，需要手动断开连接”；以 `errno === 0` 和 `updateStubMap` 中 `<渲染返回 _id> -> <设备标识>` 两项同时核对。

4. 切换物料时重复“断开旧桩 -> 连接新渲染返回”。不要在同一设备上同时保留多条不明确的桩。

## 什么时候要应用 fragmentMap

2026-12-28 核实的样本里，输入物料带 `fragmentNameList`，但对应渲染返回行的 `fragmentNameList` 为空，`sourceJSON` 已经包含最终字段；这种直接使用 `sourceJSON` 即可。以后连接时看渲染返回行的字段，不要直接拿输入物料的碎片列表再套一次。

只有渲染返回行的 `fragmentNameList` 非空，才按页面逻辑读取项目的 `fragmentMap` 并应用。前端逻辑会：

- 按 `fragmentNameList` 找到 `fragmentMap` 的 `path` 和 `value`；有 `activeForkKey` 时取对应 `forkMap` 分支的值；
- 把路径和字符串值里的 `${mainMtId}` 替换为当前 `mainMtId`；
- 对 `ads.0.adm.0.ad_base_info.mt_newstyle` 做字符串与 JSON 的转换，对 `ads.0.adm.0.ext.triggered_query` 去掉 `\u0001`；
- 调整动态 ID 字段：`ads[0].winfoid`、`ads[0].adid`、`ads[0].adm[0].ext.title_sign_str`、`ads[0].adm[0].ad_base_info.winfo_id`、`ads[0].adm[0].ext.adid`，分别加 1、2、3、4、5。

字段可能缺失或为 null，直接用 API 时不要只照抄这一步；优先在页面点一次连接，拿实际发出的 `/api/connect-stub` 请求对照，或严格按当前前端实现处理。不要在 skill 之外凭经验改这些动态字段。

## 生效和验证

- `connect-stub` 只影响之后新的广告请求。已经加载的响应、已经打开的页面或已经缓存的广告不会自动替换成新物料。
- 连接成功后让客户端重新发起命中该 `placeId` / `osType` 的广告请求，再检查页面；不要默认强杀客户端或冷启。
- 改客户端全局配置和换 RenderTool 桩是两件事；前者是否需要冷启按具体业务规则处理。
- 没有出现新物料时，依次核对：设备标识是否正确、`updateStubMap` 是否还在、当前响应 `placeId`/`osType` 是否和目标设备匹配、客户端是否真的发出了新的广告请求。不要先反复重连或反复冷启。

## 收尾与隐私

- 验证完成后按用户要求断开测试桩，避免设备继续命中测试物料。
- 不要把完整 `req`、`sourceJSON`、`fragmentMap`、Cookie、token、设备 `cuid`/`baiduid` 或设备链接写进仓库和回复；需要排障时只投影完成目标所需的字段。
- 工作台页面的表格和设备列表结构可能变化，页面操作时按可见标签和当前行内容定位，不依赖固定行号。
