# Skill 内容架构

本文约定 `device-test` 的内容分层和后续扩展方式。新增或调整 Skill 内容时，先判断它属于公共流程、平台操作还是业务知识，再按本页归位。

## 目录结构

```text
skills/device-test/
├── SKILL.md
└── references/
    ├── architecture.md
    ├── debugger-and-evidence.md
    ├── platform-android.md
    ├── platform-harmonyos.md
    ├── platform-ios.md
    ├── proxy-config.md
    └── business/
        └── baidu-ads.md
```

`business/` 在有独立业务主题需要维护时创建，不保留空目录或占位文件。

## 分层职责

| 层 | 放什么 | 维护位置 |
| --- | --- | --- |
| 入口与公共流程 | 触发范围、排障/验收/对照模式、通用步骤、跨平台约束和引用导航 | `SKILL.md` |
| 通用排障方法 | 断点布置、操作时间线、网络与界面证据的关联、链路判断 | `references/debugger-and-evidence.md` |
| 平台操作 | 设备发现、启动、交互、调试器、系统日志、截图和录屏命令 | `references/platform-android.md`、`references/platform-harmonyos.md`、`references/platform-ios.md` |
| 代理工具（mitmproxy） | mitmproxy 生命周期、map_local、流式转发、抓包导出、设备代理链路与安全恢复 | 独立 skill `mit-proxy`（不在本 Skill 内维护副本） |
| 代理联调衔接 | 业务侧 mock 输入与 `mit-proxy` 的交接契约、证据回读、Charles CLI 非 mitmproxy 备选 | `references/proxy-config.md` |
| 业务知识 | 业务接口、字段含义、实验口径、冷启生效顺序、打点计费场景规则和已验证观察 | `references/business/<domain>.md`（当前为 `baidu-ads.md`） |

## 与 mit-proxy 的协作边界

mitmproxy 代理能力由独立 `mit-proxy` skill 维护，`device-test` 调用它时只传递已经准备好的本地 mock 文件、URL 正则和验证目标。`mit-proxy` 不解释也不修改任何业务字段。

手百广告的配置结构、版本字段规则、冷启生效顺序和打点计费口径统一放在 `references/business/baidu-ads.md`；公共 `proxy-config.md` 只保留跨业务的交接流程与 Charles 备选说明，不内嵌某个 App 的接口名或业务字段。

## 后续更新规则

1. 先按上表判断内容归属。公共方法不能依赖某一个 App 的接口名或业务字段。
2. 一份规则只维护一个来源。其他文件通过链接引用，不复制整段内容。
3. `SKILL.md` 保持为入口和流程路由。平台命令、长示例、具体业务口径写在对应参考文件。
4. 新增参考文件时，只有在对应任务需要时才从入口导航过去，不要求每次加载全部参考。
5. 平台命令按实际设备和工具帮助核对。工具不支持的操作要写明可用路径或边界，不补造命令。
6. 业务记录注明适用产品、场景和验证时间。单次抓包观察写成观察结果，不扩展成未验证的通用规则。
7. 每次变更后检查本地 Markdown 链接、Skill frontmatter 和插件仓库校验。插件版本变化同时补 CHANGELOG 与版本记录。
