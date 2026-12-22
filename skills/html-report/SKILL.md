---
name: html-report
version: 0.8.0
tags:
  - report
  - html
  - output
  - review
  - workspace
description: 生成按内容独立设计的离线 HTML 文档，复用标准代码、逐段解释的 Diff、表格、胶囊等组件。用户要求“生成 HTML”“HTML 报告”“写成 HTML 放到桌面”、调用 /html-report、需要图文或视频证据、多版本 Review Workspace、HTML 内提问或批注、粘贴批注包或要求“按 HTML 内嵌批注更新报告”时使用。也适用于适合独立交付的代码评审、技术方案、选型、问题排查、验收和长文档。简短总结或明确要求在对话里回答时直接用 Markdown。
---

# HTML 报告

**逐篇设计页面，复用稳定组件，解释关键证据。** 字体、配色、宽度、抬头、章节、布局、图表和叙事顺序由你根据读者和材料决定。用户提供样式或原文时尊重其设计与结构。同一篇文档里的同类信息保持一致。

## 选择任务

- 用户明确要 HTML、调用 `/html-report` 或上游 skill 指定 HTML，直接生成。复杂对比、多章节报告、需要浏览证据的归档材料也可主动采用 HTML。简单总结留在对话中。只有交付形式确实影响结果又无法判断时才询问。
- 收到批注包、含批注 HTML 或“我已在 HTML 里完成批注”，先读 `references/annotation-mode.md`。提问直接回答。用户要求修改时原地更新同一文件，按轮次写入 `AgentReviewReceipt` 并用 `--require-review-receipt` 校验。内嵌包修改前先用 `--require-review-pack` 校验。

## 生成报告

1. 读 `references/content-rules.md`，明确读者需要做什么。技术方案、调研、排查、评审、验收、选型、项目总结按 `references/artifact-patterns.md` 对应小节查漏。保留原文已有的清晰顺序，避免照抄清单。结论、数据、元信息和来源须有依据。
2. 读 `references/visual-rules.md` 决定信息层次和表达方式。按 `references/css-template.md` 写语义 HTML 和页面专属 CSS。用 `references/component-contracts.md` 中对应小节选组件，页面样式只控制自己的布局和元素。
3. **遇到就复用**。多行代码、命令、配置和日志由 `scripts/highlight_code.py` 生成，重点行可用 `--focus 2,4-6`。行内代码用 `<code>`，表格用 `.table-wrap`，胶囊用 `.tag`，文件定位用标准短标签，图片证据用原图链接和灯箱。不要重写组件的结构、样式或交互。
4. **每段真实 Diff 都要有改动说明**。把完整补丁交给 `scripts/highlight_code.py --lang diff --diff-view`，按每个 `@@` 的顺序各传一次 `--explain '原来怎样，现在怎样，影响是什么'`。同一段内不同改动分别写清，动机有依据时再写。脚本按文件拆卡，逐段以说明作折叠标题，直接嵌入。收起代码后读者仍应看懂变化。拟议方案明确标注，不能伪造实际补丁。
5. **按需选用**。提示块、步骤条、前后对比、目录、折叠、Tabs、排序都可省略。若用到这些交互，复用组件。复杂图、完整源码审阅和批注按下方专门流程处理。
6. 执行 `python3 skills/html-report/scripts/assemble_report.py <source-html> -o <final-html>`，再执行 `python3 skills/html-report/scripts/check_html_report.py <final-html>`。修正错误后重跑。复核解释是否与代码相符，有浏览器时检查宽屏、窄屏和重要交互。校验脚本只检查结构。
7. 交付可直接打开的单文件 HTML，内联 CSS 和 JS，不依赖 CDN。证据图片和视频可用同目录相对路径。没有指定路径时放到桌面。交付时回复文件路径和一句话概要。

## 专门流程

- **复杂技术图**。读 `../svg-tech-diagram/SKILL.md`，提供图要解答的问题和可用宽度。渲染 PNG 自审，按实例隔离 ID 和样式，内联 SVG 并配图注。
- **Review Workspace**。对比多个文件的 2 到 4 份完整源码时，读 `references/review-workspace.md`，用 `scripts/build_review_workspace.py` 构建。先列评审问题和结论，保留真实 Diff 与验证结果。基线升级的四方源码由 `source-review-workspace` 收集仓库和 ref。
- **离线批注**。用户需要时，先装配并通过基础校验，按 `references/annotation-mode.md` 执行 `scripts/inject_annotation_mode.py`，再次校验。默认复制批注给 Agent，备用交接为保存批注版 HTML，发布版须剥离内部信息。

维护组件时查 `assets/components/registry.json` 和 `references/component-contracts.md` 的维护步骤。运行 `scripts/build_component_gallery.py` 重建 `assets/component-gallery/component-gallery.html`，按 `evals/README.md` 检查生成质量。展示页的设计只用于验收。
