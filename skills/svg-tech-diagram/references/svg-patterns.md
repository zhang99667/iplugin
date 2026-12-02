# SVG 技术图模式库

## 画布骨架

先查看[完整流程图示例](../assets/report-review-flow.svg)的主路径、分支和节点层级，再按图型选择下面的组件。使用骨架时先为根 `id`、`aria-labelledby`、marker 等 ID 加同一个图实例前缀；内联 `<style>` 的每个选择器都限定在该根 ID 下。新图可从下面的骨架开始，按内容调整 `viewBox` 和标题。`1200 675` 只是通用横图初稿示例，不是固定尺寸；最终交付前必须用内容包围盒加外边距反推实际 `viewBox`。如果只有一行节点或单行生命周期，先把高度收紧到内容高度加上下外边距；如果内容横向没有占满 `1200px`，宽度也要同步收紧。

```svg
<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1200 675" role="img" aria-labelledby="title desc">
  <title id="title">技术图标题</title>
  <desc id="desc">一句话说明图表达的结构。</desc>
  <defs>
    <marker id="arrowNeutral" viewBox="0 0 10 10" refX="8" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse">
      <path d="M 0 0 L 10 5 L 0 10 z" fill="#475569"/>
    </marker>
    <marker id="arrowPrimary" viewBox="0 0 10 10" refX="8" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse">
      <path d="M 0 0 L 10 5 L 0 10 z" fill="#2563EB"/>
    </marker>
    <style>
      .text-main { fill: #0F172A; font-family: -apple-system, BlinkMacSystemFont, "PingFang SC", "Noto Sans CJK SC", "Segoe UI", sans-serif; }
      .text-body { fill: #334155; font-family: -apple-system, BlinkMacSystemFont, "PingFang SC", "Noto Sans CJK SC", "Segoe UI", sans-serif; }
      .text-muted { fill: #64748B; font-family: -apple-system, BlinkMacSystemFont, "PingFang SC", "Noto Sans CJK SC", "Segoe UI", sans-serif; }
      .node { fill: #FFFFFF; stroke: #CBD5E1; stroke-width: 1.2; }
      .group { fill: #F8FAFC; stroke: #CBD5E1; stroke-width: 1.2; stroke-dasharray: 6 5; }
      .arrow { fill: none; stroke-width: 2.2; stroke-linecap: round; stroke-linejoin: round; }
    </style>
  </defs>
  <rect width="1200" height="675" fill="#FFFFFF"/>
</svg>
```

调整 `viewBox` 时，同步调整背景 `<rect>` 的 `width` / `height`。例如单行流程可用 `viewBox="0 0 1080 390"` 和 `<rect width="1080" height="390" .../>`，不要保留 1200 宽或 675 高导致周围空白。若主体节点集中在上半屏，先整体下移主体或裁短画布；不要只把说明区往下放来消耗空白。

自适应画布示例：

```text
content bbox: min=(64, 42) max=(1016, 334)
margin: left/right=48 top=42 bottom=48
final viewBox: 0 0 1048 382
平移内容: dx=-16 dy=0，使最左内容从 x=48 开始
background: <rect width="1048" height="382" fill="#FFFFFF"/>
```

如果采用非零起点，也必须让背景覆盖同一范围：

```svg
<svg xmlns="http://www.w3.org/2000/svg" viewBox="16 0 1048 382" role="img" aria-labelledby="title desc">
  <rect x="16" y="0" width="1048" height="382" fill="#FFFFFF"/>
</svg>
```

## 节点组件

普通节点写法：

```svg
<g transform="translate(80 180)">
  <rect class="node" width="300" height="150" rx="8"/>
  <rect x="0" y="0" width="4" height="150" rx="2" fill="#2563EB"/>
  <text class="text-main" x="22" y="42" font-size="16" font-weight="700">节点标题</text>
  <text class="text-body" x="22" y="74" font-size="14">
    <tspan x="22" dy="0">第一行短句</tspan>
    <tspan x="22" dy="21">第二行短句</tspan>
  </text>
</g>
```

无强调色节点：

```svg
<g transform="translate(80 180)">
  <rect class="node" width="300" height="130" rx="8"/>
  <text class="text-main" x="20" y="40" font-size="16" font-weight="700">节点标题</text>
  <text class="text-body" x="20" y="72" font-size="14">一句核心说明</text>
</g>
```

编号徽章：

```svg
<g transform="translate(24 28)">
  <circle r="12" fill="#E2E8F0"/>
  <text class="text-main" text-anchor="middle" y="4" font-size="11" font-weight="700">1</text>
</g>
```

## 箭头规则

- 箭头端点停在节点边缘外 `2px` 到 `6px`，不要进入节点内部。
- 优先让箭头走节点之间的 gutter。路径不要穿过文字区域。
- 同层并列节点使用折线或二次贝塞尔曲线，避免斜线扫过内容。
- 主流程箭头可以用 `#2563EB`；其他关系默认用 `#475569` 或 `#64748B`。
- marker 颜色要和箭头 stroke 一致。需要新增语义色时，同步新增对应 marker。

横向箭头：

```svg
<path class="arrow" d="M 380 255 C 420 255, 440 255, 480 255" stroke="#2563EB" marker-end="url(#arrowPrimary)"/>
```

垂直箭头：

```svg
<path class="arrow" d="M 600 320 L 600 382" stroke="#475569" marker-end="url(#arrowNeutral)"/>
```

Fork 分叉：

```svg
<path class="arrow" d="M 600 250 L 600 300" stroke="#2563EB"/>
<path class="arrow" d="M 280 300 L 920 300" stroke="#2563EB"/>
<path class="arrow" d="M 280 300 L 280 350" stroke="#2563EB" marker-end="url(#arrowPrimary)"/>
<path class="arrow" d="M 600 300 L 600 350" stroke="#2563EB" marker-end="url(#arrowPrimary)"/>
<path class="arrow" d="M 920 300 L 920 350" stroke="#2563EB" marker-end="url(#arrowPrimary)"/>
```

## 布局选择

### Fork + 并列节点

适合表达一个入口拆成多个策略、模块、风险或结果。

- 根节点居中，2 到 4 个节点并列。
- 根节点到分叉横线的距离不小于 `36px`。
- 并列节点尺寸一致；颜色只用于区分必要语义。
- 分叉线放在节点上方 gutter，不贴节点标题。

### 多来源汇聚

适合表达多个变量、条件或证据共同导致一个现象、结论或策略。

不要把 3 条以上连线直接打到同一个目标节点。更稳的结构是：

```text
多个变量节点 -> 变量池 / 归因混杂 / 汇聚层 -> 失败现象 -> 收敛策略
```

布局规则：

- 多个输入节点先连到中间汇聚节点，汇聚节点再用一条主箭头指向目标。
- 输入连线的终点要落在汇聚节点不同边或不同 y/x 通道上，不要聚集到同一个 `20px` 到 `40px` 小区域。
- 汇聚节点和目标节点之间保留至少 `52px` gutter；空间不足时缩短文案、缩小节点宽度或改成上下分层。
- 右侧输入节点到目标节点之间距离不够时，不要画斜线穿过节点；改为先向外走水平/垂直通道，再进入汇聚节点。
- 如果目标是“失败现象”，把多条边的语义写在汇聚节点中，例如“归因混杂”“证据不足”“变量池”，目标节点只承接结论。

反例：

```svg
<!-- 反例：4 条曲线终点都挤到 x=690, y=210..234，视觉上会变成一束乱线 -->
<path d="M 290 168 C 420 168, 560 200, 690 212"/>
<path d="M 290 268 C 420 268, 560 240, 690 232"/>
<path d="M 570 168 C 620 174, 660 198, 690 210"/>
<path d="M 570 268 C 620 262, 660 242, 690 234"/>
```

正例：

```svg
<!-- 正例：多输入先进入汇聚层，后面只保留单箭头 -->
<path d="M 300 160 C 390 160, 430 205, 520 205"/>
<path d="M 300 260 C 390 260, 430 235, 520 235"/>
<path d="M 520 220 L 650 220"/>
```

### 垂直工作流

适合表达写作、构建、审核、降级兜底、上线流程。

- 左侧放编号和主线，右侧放步骤节点。
- 每步节点高度尽量一致；长步骤拆成两行正文。
- 降级或兜底节点可以用 Amber 或 Red 小标签，但不要用大片警告色。

### 分层架构

适合表达客户端、服务端、数据层、平台能力。

- 每层使用浅灰分组容器，内部放节点。
- 层与层之间用水平箭头或垂直箭头连接。
- 大容器标签放左上角，避免和内部节点标题抢层级。

### 泳道

适合表达多角色协作，如用户、前端、服务端、数据平台。

- 每条泳道一个横向 band，左侧固定角色名。
- 同一时间线从左到右推进。
- 跨泳道箭头只能在节点之间走，不穿过角色标签。

### 对比矩阵

适合表达方案 A/B/C、旧方案/新方案、风险/收益对照。

- 使用列标题 + 对比项结构。
- 每个单元格最多两行短句。
- 推荐项用 Green 小标签或细边框，风险项用 Red 小标签；不做大片彩色背景。

### 状态机

适合表达生命周期、状态跳转、异常回退。

- 状态节点统一尺寸，终态使用 Green 小标签，异常态使用 Red 小标签。
- 自环和回退箭头必须走节点外侧。
- 转换条件写在箭头旁边，标签和箭头至少 `8px` 间距。

## 文本换行

SVG 不会自动换行。写节点正文前先按节点宽度估算：

```text
可用宽度 = 节点宽度 - 左右 padding
中文每行最大字数 ≈ 可用宽度 / 字号
英文每行最大字符数 ≈ 可用宽度 / (字号 * 0.58)
```

不确定时宁可多一行，也不要压到边框。节点正文超过 3 行时，删减文字或拆分节点。

## 文本和说明区占位

写完整 SVG 前，先用一小段草稿列出关键包围盒和垂直 band：

```text
viewBox: 1200x430
title-band: y=40..86
route-label-band: y=102..134
main-band: top=162 bottom=332
footer-note: baselineY=382 lines=1 lineHeight=20 bottom≈388
topWhitespace≈76 bottomWhitespace≈42
content-bbox: x=80..1120 y=40..388
final-canvas: 1200x430，四边外边距≈40..80
```

检查口径：

- 主体区不要贴着标题或顶部标签；标题区、标签区、主体区之间至少保留 `24px`。
- 横向单行图的 `bottomWhitespace` 不应比 `topWhitespace` 多 `80px` 以上，也不应超过 `topWhitespace * 2`。
- `footer-note baselineY` 必须大于所有节点、箭头和分组容器底部至少 `24px`。
- 任意自由文字的 `bottom` 不能进入节点、箭头标签或图例的包围盒。
- 如果说明文字会贴近某个节点底边，不要降低字号或压行距；优先把说明区整体下移，并同步增加 `viewBox` 和背景 `<rect>` 高度。
- 如果主体内容已经占满画布，删减说明文字或把说明移到图下正文，不要让它漂在图内边缘。

底部说明模板：

```svg
<!-- 主体内容最低点约为 548；说明区从 580 开始，底部留 40px 外边距 -->
<text class="text-muted" x="80" y="580" font-size="14">
  <tspan x="80" dy="0">Server 背后可以继续调用 HTTP API、数据库、本地命令、文件系统或 SaaS。</tspan>
</text>
```

如果主体最低点是 `640`，上面的 `y="580"` 就是错误布局；应该把说明移到 `y >= 664`，或扩大画布高度。

## 图层顺序

推荐顺序：

1. 背景。
2. 分组容器和泳道背景。
3. 连接线、箭头主干、分叉线。
4. 节点。
5. 节点内文字、编号、标签。
6. 需要覆盖在最上层的短标签或强调圈。

如果跨容器箭头被节点遮住，先调整路径走 gutter；仍无法解决时，把该箭头移到节点层之后，但端点必须停在边缘，且不能覆盖文字。
