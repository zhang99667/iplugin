# HTML 报告组件装配

本文件只定义从语义 HTML 到离线单文件报告的装配流程。组件结构和依赖见
`references/component-contracts.md`，真实 CSS/JS 资产由
`assets/components/registry.json` 统一登记；不要手工复制资产或在文档里维护第二份 runtime。

## 1. 生成顺序

1. 自行设计页面，写语义 HTML 和本页的 `<style>`。页面样式放在 `report-page` 层，见下方示例。组件内部 CSS 和 JS 由装配器提供。
2. 代码、日志和 Diff 先用 `scripts/highlight_code.py` 生成。Diff 按每个 `@@` 提供一条 `--explain`，示例见 `component-contracts.md` 第 5 节。
3. 多版本完整源码审阅先用 `scripts/build_review_workspace.py` 生成片段。
4. 运行统一装配器，让它根据稳定 class/attribute 自动识别组件、展开依赖并内联资产：

   ```bash
   python3 skills/html-report/scripts/assemble_report.py report_source.html \
     -o report.html
   ```

5. 只有页面结构无法触发自动检测、但确实需要某个组件时才显式声明：

   ```bash
   python3 skills/html-report/scripts/assemble_report.py report_source.html \
     --component diagram \
     -o report.html
   ```

6. 完成后运行：

   ```bash
   python3 skills/html-report/scripts/check_html_report.py report.html
   ```

装配器默认加入 `base` 和 `interactions`，其余组件按内容加载。重复运行会替换自己管理的
CSS/JS 块并保持结果幂等。最终 HTML 仍只有内联 `<style>` / `<script>`，不依赖 CDN 或外部文件。

## 2. 语义骨架

正式报告首屏要有标题和必要上下文，自定其排版。以下只演示层叠顺序和装配入口。
`report-base` 提供默认排版，`report-page` 决定页面设计，固定组件保留在层外。页面使用自己的类名，
不要定义全局 `table`、`pre`、`code`、`button` 或组件内部选择器，也不要用 `!important` 改写组件。
深色页面在 `<html>` 上加 `data-theme="dark"`。可在页面层设置 `--accent` 等主题颜色，确保对比度。

```html
<!doctype html>
<html lang="zh-CN">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>报告标题</title>
  <style>
    @layer report-base, report-page;
    @layer report-page {
      /* 自行设计正文、标题、图表和响应式布局。 */
    }
  </style>
</head>
<body>
<main>
  <h1>文档标题</h1>
  <!-- 根据材料组织正文，按需插入组件或生成器输出。 -->
</main>
</body>
</html>
```

只展示有依据的元信息。抬头、摘要和章节没有固定的类名或布局。

## 3. 自动检测与显式组件

装配器只根据注册表中的稳定 class/attribute 检测，不扫描正文关键词。例如：

- `.table-wrap` 触发 `table`。
- `.tag`、`.callout`、`ol.steps`、`.before-after` 分别加入胶囊、提示、步骤和前后对比。
- `.file-location` 触发 `file-location`。
- `.code-wrap` 触发 `code-block`。
- `.diff-viewer` 触发 `diff-viewer`，并自动带入 `code-block` 和 `tag`。
- `.media-evidence` 触发 `media`；`.image-lightbox-trigger[data-image-lightbox]` 触发 `image-lightbox`。
- `.layout-with-toc` 触发 `toc`。
- `.report-tabs[data-tabs]` 触发 `tabs`。
- `table.sortable` 触发 `sortable-table`，并自动带入 `table`。
- `.review-workspace` 触发 `review-workspace`。

查看当前注册表：

```bash
python3 skills/html-report/scripts/assemble_report.py --list-components
```

`data-html-report-components` 和 `data-html-report-runtime` 是装配产物，不要手写。需要新增或
修改组件时按 `references/component-contracts.md` 的维护门禁同时更新注册表、资产和测试。

## 4. 复合模块顺序

Review Workspace 由自己的构建脚本输出正文结构、数据和唯一 runtime；统一装配器只补它的
依赖样式。多个 Workspace 时，第一个保留 runtime，后续使用 `--no-runtime`。

批注模式是报告完成后的后处理模块。先装配并通过基础校验，再运行
`scripts/inject_annotation_mode.py`；不要把批注模式拆成普通内容组件，也不要把它的资产登记到
页面组件注册表。

## 5. 完成前检查

- 普通表格使用 `.table-wrap > table`，所有 `th` / `td` 都有完整 1px 网格线。
- IDE 跳转使用 `.file-location.file-link`，短标签只显示文件名和行范围。
- 媒体证据图片包在原图链接中并启用 `data-image-lightbox`。
- 代码和真实 Diff 由 `highlight_code.py` 生成。每段说明紧邻对应代码，收起代码仍能看懂行为变化。
- Tabs、TOC、排序、灯箱在无 JS 时仍保留可读内容或原生链接回退。
- 最终运行 `check_html_report.py`；失败后修正并重跑。
