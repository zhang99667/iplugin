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
        └── <domain>.md
```

`business/` 在有独立业务主题需要维护时再创建，不保留空目录或占位文件。

## 分层职责

| 层 | 放什么 | 维护位置 |
| --- | --- | --- |
| 入口与公共流程 | 触发范围、排障/验收/对照模式、通用步骤、跨平台约束和引用导航 | `SKILL.md` |
| 通用排障方法 | 断点布置、操作时间线、网络与界面证据的关联、链路判断 | `references/debugger-and-evidence.md` |
| 平台操作 | 设备发现、启动、交互、调试器、系统日志、截图和录屏命令 | `references/platform-android.md`、`references/platform-harmonyos.md`、`references/platform-ios.md` |
| 代理工具 | mitmproxy、Charles 的启动、回放和抓包操作 | `references/proxy-config.md` |
| 业务知识 | 业务接口、字段含义、实验口径、场景规则和已验证观察 | 有主题后放入 `references/business/<domain>.md` |

## 当前业务内容的处理

现有 `proxy-config.md` 同时包含代理工具规则和手百广告实验、打点、计费的业务说明。这些内容按用户决定先保留原位，本次不搬迁、不复制。

后续增加其他业务主题时，放入对应的 `references/business/<domain>.md`，并在 `SKILL.md` 或相关参考文档的使用场景中添加链接。之后统一整理业务内容时，再把 `proxy-config.md` 中的手百专属章节迁入相应业务文档，并从代理文档保留导航链接。

## 后续更新规则

1. 先按上表判断内容归属。公共方法不能依赖某一个 App 的接口名或业务字段。
2. 一份规则只维护一个来源。其他文件通过链接引用，不复制整段内容。
3. `SKILL.md` 保持为入口和流程路由。平台命令、长示例、具体业务口径写在对应参考文件。
4. 新增参考文件时，只有在对应任务需要时才从入口导航过去，不要求每次加载全部参考。
5. 平台命令按实际设备和工具帮助核对。工具不支持的操作要写明可用路径或边界，不补造命令。
6. 业务记录注明适用产品、场景和验证时间。单次抓包观察写成观察结果，不扩展成未验证的通用规则。
7. 每次变更后检查本地 Markdown 链接、Skill frontmatter 和插件仓库校验。插件版本变化同时补 CHANGELOG 与版本记录。
