#!/usr/bin/env python3
"""回归 html-report 的组件装配、表格、Diff、导航和媒体交互契约。"""

from __future__ import annotations

import importlib.util
import json
import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[4]
SKILL_DIR = ROOT / "skills" / "html-report"
REVIEW_NOTES = ["空数据先写入错误态，随后仍执行成功分支。", "网络错误分支新增回调，原有回调仍会执行。"]
CHECK_NOTES = ["识别原始补丁的文件头。", "发现普通代码块混入补丁时给出校验错误。"]


def load_module(name: str, path: Path):
    """按文件路径加载脚本，测试无需修改仓库的 Python 包结构。"""

    spec = importlib.util.spec_from_file_location(name, path)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"无法加载测试模块: {path}")
    module = importlib.util.module_from_spec(spec)
    # Python 3.14 的 dataclass 会从 sys.modules 回查类型注解所在模块，执行前必须先注册。
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


highlight_code = load_module("html_report_highlight_code_test", SKILL_DIR / "scripts" / "highlight_code.py")
check_html_report = load_module("html_report_check_test", SKILL_DIR / "scripts" / "check_html_report.py")
assemble_report = load_module("html_report_assemble_test", SKILL_DIR / "scripts" / "assemble_report.py")
inject_annotation_mode = load_module(
    "html_report_annotation_test",
    SKILL_DIR / "scripts" / "inject_annotation_mode.py",
)
sys.modules["highlight_code"] = highlight_code
sys.modules["assemble_report"] = assemble_report
build_review_workspace = load_module(
    "html_report_workspace_test",
    SKILL_DIR / "scripts" / "build_review_workspace.py",
)


class ReportComponentTest(unittest.TestCase):
    def test_default_interactions_add_accessible_back_to_top(self) -> None:
        """默认交互组件应提供可访问、可降级的回到顶部按钮"""

        source = self.report_html("", "<p>报告正文</p>")
        assembled, components = assemble_report.assemble_html(source)
        repeated, repeated_components = assemble_report.assemble_html(assembled)
        css = self.component_css("interactions")
        annotation_css = (
            SKILL_DIR / "assets" / "annotation-mode" / "annotation.css"
        ).read_text(encoding="utf-8")

        self.assertEqual(["base", "interactions"], components)
        self.assertEqual(components, repeated_components)
        self.assertEqual(assembled, repeated)
        self.assertEqual(1, assembled.count('data-html-report-runtime="interactions"'))
        self.assertIn("HTML_REPORT_INTERACTIONS_RUNTIME_START", assembled)
        self.assertIn("HTML_REPORT_INTERACTIONS_RUNTIME_END", assembled)
        self.assertIn("button.className = 'back-to-top'", assembled)
        self.assertIn("button.tabIndex = visible ? 0 : -1", assembled)
        self.assertIn("button.setAttribute('aria-label', '回到顶部')", assembled)
        self.assertIn("button.setAttribute('aria-hidden', String(!visible))", assembled)
        self.assertIn("const visible = window.scrollY > 360", assembled)
        self.assertIn("window.requestAnimationFrame(syncVisibility)", assembled)
        self.assertIn(
            "window.addEventListener('scroll', scheduleVisibilitySync, { passive: true })",
            assembled,
        )
        self.assertIn("window.matchMedia('(prefers-reduced-motion: reduce)')", assembled)
        self.assertIn("window.scrollTo({ top: 0", assembled)
        self.assertIn("window.__HTML_REPORT_INTERACTIONS_READY__", assembled)
        self.assertIn("document.querySelector('.back-to-top') || document.createElement('button')", assembled)
        self.assertNotIn("htmlReportInteractionsReady", assembled)
        self.assertTrue(
            check_html_report.css_rule_has(
                css,
                (".back-to-top",),
                ("position: fixed", "opacity: 0", "pointer-events: none"),
            )
        )
        self.assertIn("env(safe-area-inset-right, 0px)", css)
        self.assertIn("env(safe-area-inset-bottom, 0px)", css)
        self.assertTrue(
            check_html_report.css_rule_has(
                css,
                (".back-to-top.is-visible",),
                ("opacity: 1", "pointer-events: auto"),
            )
        )
        self.assertTrue(
            check_html_report.css_rule_has(
                css,
                (".back-to-top:focus-visible",),
                ("outline:", "outline-offset: 3px"),
            )
        )
        self.assertTrue(
            check_html_report.css_rule_has(
                annotation_css,
                ("body.qa-panel-open .back-to-top",),
                ("right: 398px",),
            )
        )
        self.assertTrue(
            check_html_report.css_rule_has(
                annotation_css,
                ("body.qa-panel-open .back-to-top",),
                ("display: none",),
            )
        )
        self.assertTrue(
            check_html_report.css_rule_has(
                css,
                (".back-to-top",),
                ("display: none !important",),
            )
        )
        self.assertTrue(
            check_html_report.css_rule_has(
                css,
                (".back-to-top",),
                ("transition: none",),
            )
        )
        self.assertEqual([], self.validate_html(assembled))

    def test_validator_rejects_truncated_interactions_runtime(self) -> None:
        assembled, _ = assemble_report.assemble_html(self.report_html("", "<p>报告正文</p>"))
        broken = assembled.replace(
            "HTML_REPORT_INTERACTIONS_RUNTIME_END",
            "HTML_REPORT_INTERACTIONS_RUNTIME_BROKEN",
            1,
        )

        errors = self.validate_html(broken)

        self.assertTrue(any("缺少完整性标记 HTML_REPORT_INTERACTIONS_RUNTIME_END" in error for error in errors))

    def test_interactions_runtime_rebinds_exported_button(self) -> None:
        completed = subprocess.run(
            ["node", str(SKILL_DIR / "scripts" / "tests" / "test_interactions_runtime.mjs")],
            text=True,
            capture_output=True,
            check=False,
        )

        self.assertEqual(0, completed.returncode, completed.stdout + completed.stderr)
        self.assertIn("PASS interactions runtime", completed.stdout)

    def test_annotation_submit_button_exposes_keyboard_shortcut(self) -> None:
        assembled, _ = assemble_report.assemble_html(self.report_html("", "<p>报告正文</p>"))

        annotated = inject_annotation_mode.inject_annotation_mode(
            assembled,
            Path("/tmp/annotation-shortcut-report.html"),
        )

        self.assertIn('<span class="qa-submit-label">提交</span>', annotated)
        self.assertIn('<kbd class="qa-shortcut-hint" aria-hidden="true">Ctrl/⌘ + Enter</kbd>', annotated)
        self.assertIn('aria-keyshortcuts="Meta+Enter Control+Enter"', annotated)
        self.assertTrue(
            check_html_report.css_rule_has(
                annotated,
                (".qa-kind",),
                ("flex: 0 0 auto", "white-space: nowrap"),
            )
        )
        self.assertTrue(
            check_html_report.css_rule_has(
                annotated,
                (".qa-section",),
                ("min-width: 0", "overflow-wrap: anywhere"),
            )
        )
        popover_start = annotated.index('id="qaSelectionPopover"')
        popover_end = annotated.index("</div>", popover_start)
        popover = annotated[popover_start:popover_end]
        self.assertEqual(2, popover.count("<button"))
        self.assertIn('data-qa-action="question-selection"', popover)
        self.assertIn('id="qaSelectionQuestionLabel">问题</span>', popover)
        self.assertIn('data-qa-action="comment-selection"', popover)
        self.assertIn('id="qaSelectionActionLabel">评论</span>', popover)
        self.assertIn("normalizeAnnotationKind", annotated)
        self.assertIn('<span class="qa-kind">${escapeHtml(kind)}</span>', annotated)
        self.assertIn("}, normalizeAnnotationKind(item.kind), {", annotated)
        self.assertEqual([], self.validate_html(annotated))

    def test_annotation_rebind_contract_is_present(self) -> None:
        """失效批注应能在当前正文选区上重绑，而不是要求删除重建。"""

        assembled, _ = assemble_report.assemble_html(self.report_html("", "<p>报告正文</p>"))
        annotated = inject_annotation_mode.inject_annotation_mode(
            assembled,
            Path("/tmp/annotation-rebind-report.html"),
        )

        self.assertIn('id="qaSelectionAction"', annotated)
        self.assertIn("startAnnotationRebind", annotated)
        self.assertIn("buildReboundAnnotation", annotated)
        self.assertIn("main.contains(target.element)", annotated)
        self.assertIn("selectionQuestionAction.hidden = rebinding", annotated)
        self.assertIn("按 Esc 取消", annotated)
        self.assertNotIn("请删除后在新位置重新添加", annotated)
        self.assertEqual([], self.validate_html(annotated))

    def test_annotation_validator_rejects_missing_rebind_logic(self) -> None:
        assembled, _ = assemble_report.assemble_html(self.report_html("", "<p>报告正文</p>"))
        annotated = inject_annotation_mode.inject_annotation_mode(
            assembled,
            Path("/tmp/annotation-rebind-contract-report.html"),
        )
        broken = annotated.replace("buildReboundAnnotation", "buildAnchorCopy")

        errors = self.validate_html(broken)

        self.assertTrue(any("只更新定位字段" in error for error in errors))

    def test_annotation_launcher_remains_a_stable_sidebar_entry(self) -> None:
        """零批注只隐藏数量，不能把右上角入口变成发布版导出。"""

        assembled, _ = assemble_report.assemble_html(self.report_html("", "<p>报告正文</p>"))
        annotated = inject_annotation_mode.inject_annotation_mode(
            assembled,
            Path("/tmp/annotation-stable-launcher-report.html"),
        )

        launcher_start = annotated.index('id="qaLauncher"')
        launcher_end = annotated.index("</button>", launcher_start)
        launcher = annotated[launcher_start:launcher_end]
        handler_start = annotated.index("launcher?.addEventListener('click'")
        handler_end = annotated.index("closeBtn?.addEventListener", handler_start)
        handler = annotated[handler_start:handler_end]

        self.assertIn('<span class="qa-launcher-label" id="qaLauncherLabel">批注</span>', launcher)
        self.assertIn('id="qaLauncherCount" hidden', launcher)
        self.assertNotIn("导出无批注版", launcher)
        self.assertNotIn("publish-mode", annotated)
        self.assertNotIn('id="qaFilterBar"', annotated)
        self.assertNotIn('data-qa-filter="', annotated)
        self.assertIn('class="qa-quote qa-quote-link"', annotated)
        self.assertIn("setSidebarOpen", handler)
        self.assertNotIn("exportPublicHtml", handler)
        self.assertIn('id="qaCopyForAgent"', annotated)
        self.assertIn('id="qaCopyForAgent" aria-disabled="true"', annotated)
        self.assertIn("copyForAgent.setAttribute('aria-disabled', String(unavailable))", annotated)
        self.assertIn("当前没有可交接的批注，请先添加问题或评论", annotated)
        self.assertIn("getOrCreateToast", annotated)
        self.assertIn("document.querySelector('.toast')", annotated)
        self.assertIn("resolveReportSource", annotated)
        self.assertIn("protocol === 'file:'", annotated)
        self.assertIn("复制批注给 Agent", annotated)
        self.assertIn("保存批注版 HTML（备用）", annotated)
        self.assertIn('id="qaRoundStatus"', annotated)
        self.assertIn('class="qa-secondary-actions"', annotated)
        self.assertIn('aria-label="保存批注版 HTML（备用）"', annotated)
        self.assertIn('id="qaExportPublic">导出发布版</button>', annotated)
        self.assertIn('id="qaClearAll">清空本轮</button>', annotated)
        self.assertNotIn('id="qaCopyMarkdown"', annotated)
        self.assertNotIn('id="qaDownloadMarkdown"', annotated)
        self.assertNotIn('<details class="qa-more">', annotated)
        self.assertIn("copyText(buildSinglePrompt(item), '已复制此条批注')", annotated)
        save_start = annotated.index("async function saveReviewHtml()")
        save_end = annotated.index("// 发布版只保留正文", save_start)
        save_scope = annotated[save_start:save_end]
        self.assertIn("suggestedName: currentName", save_scope)
        self.assertIn("fallbackName: currentName", save_scope)
        self.assertNotIn("reviewFallbackFileName", save_scope)
        self.assertTrue(
            check_html_report.css_rule_has(
                annotated,
                (".qa-card",),
                ("font-size: 12px",),
            )
        )
        self.assertTrue(
            check_html_report.css_rule_has(
                annotated,
                (".qa-question",),
                ("font-size: 12px",),
            )
        )
        self.assertTrue(
            check_html_report.css_rule_has(
                annotated,
                (".qa-quote",),
                ("font-size: 12px", "line-height: 1.55"),
            )
        )
        self.assertTrue(
            check_html_report.css_rule_has(
                annotated,
                (".qa-quote-link",),
                ("font-family: inherit",),
            )
        )
        self.assertNotIn("完成批注", annotated)
        self.assertEqual([], self.validate_html(annotated))

    def test_annotation_validator_rejects_reintroduced_action_clutter(self) -> None:
        """重复 Markdown 入口或拆散文件操作时，校验器应阻止旧布局回归。"""

        assembled, _ = assemble_report.assemble_html(self.report_html("", "<p>报告正文</p>"))
        annotated = inject_annotation_mode.inject_annotation_mode(
            assembled,
            Path("/tmp/annotation-action-layout-report.html"),
        )
        broken = annotated.replace(
            '<button class="qa-secondary-btn" type="button" id="qaExportPublic">导出发布版</button>',
            "</div>"
            '<button class="qa-secondary-btn" type="button" id="qaCopyMarkdown">复制 Markdown</button>'
            '<button class="qa-secondary-btn" type="button" id="qaExportPublic">导出发布版</button>'
            '<div class="qa-secondary-actions">',
            1,
        )

        errors = self.validate_html(broken)

        self.assertTrue(any("重复的复制 Markdown 按钮" in error for error in errors))
        self.assertTrue(any("同一个直接可见的并排操作组" in error for error in errors))

    def test_annotation_validator_rejects_oversized_card_text(self) -> None:
        """批注卡片字号回退到偏大值时，校验器应给出明确错误。"""

        assembled, _ = assemble_report.assemble_html(self.report_html("", "<p>报告正文</p>"))
        annotated = inject_annotation_mode.inject_annotation_mode(
            assembled,
            Path("/tmp/annotation-card-font-report.html"),
        )
        broken = annotated.replace("font-size: 12px;\n    }\n    .qa-card.location-missing", "font-size: 13px;\n    }\n    .qa-card.location-missing", 1)
        broken = broken.replace(
            ".qa-question { margin: 8px 0; color: #111827; font-size: 12px;",
            ".qa-question { margin: 8px 0; color: #111827; font-size: 13px;",
            1,
        )

        errors = self.validate_html(broken)

        self.assertTrue(any("批注卡片基础字号" in error for error in errors))
        self.assertTrue(any("批注正文应使用紧凑字号" in error for error in errors))

    def test_annotation_validator_rejects_launcher_role_switching(self) -> None:
        """校验器必须阻止旧版“零条即导出”的职责切换重新混入资产。"""

        assembled, _ = assemble_report.assemble_html(self.report_html("", "<p>报告正文</p>"))
        annotated = inject_annotation_mode.inject_annotation_mode(
            assembled,
            Path("/tmp/annotation-role-switch-report.html"),
        )
        broken = annotated.replace(
            "// 右上角始终是批注工作区入口，发布动作只从侧栏触发，避免零批注时按钮职责突变。\n        setSidebarOpen(!sidebar.classList.contains('open'));",
            "if (!annotations.length) {\n          exportPublicHtml();\n          return;\n        }\n        setSidebarOpen(!sidebar.classList.contains('open'));",
            1,
        )

        errors = self.validate_html(broken)

        self.assertTrue(any("不能在零条时直接导出发布版" in error for error in errors))

    def test_annotation_validator_rejects_legacy_type_filter(self) -> None:
        """主路径不再要求用户区分提问和注释，旧类型筛选重新混入时应失败。"""

        assembled, _ = assemble_report.assemble_html(self.report_html("", "<p>报告正文</p>"))
        annotated = inject_annotation_mode.inject_annotation_mode(
            assembled,
            Path("/tmp/annotation-filter-contract-report.html"),
        )
        broken = annotated.replace(
            '<div class="qa-list" id="qaList"></div>',
            '<div id="qaFilterBar"><button data-qa-filter="question">提问</button></div>'
            '<div class="qa-list" id="qaList"></div>',
            1,
        )

        errors = self.validate_html(broken)

        self.assertTrue(any("不再保留类型筛选" in error for error in errors))

    def test_annotation_validator_rejects_single_type_popover(self) -> None:
        """选区气泡退回单一添加批注入口时，校验器应阻止回归。"""

        assembled, _ = assemble_report.assemble_html(self.report_html("", "<p>报告正文</p>"))
        annotated = inject_annotation_mode.inject_annotation_mode(
            assembled,
            Path("/tmp/annotation-single-type-popover-report.html"),
        )
        broken = re.sub(
            r'\s*<button class="qa-bubble-btn primary"[^>]*id="qaSelectionQuestionAction"[\s\S]*?</button>',
            "",
            annotated,
            count=1,
        ).replace(
            'data-qa-action="comment-selection" title="添加评论"',
            'data-qa-action="note-selection" title="添加批注"',
            1,
        ).replace(
            'id="qaSelectionActionLabel">评论</span>',
            'id="qaSelectionActionLabel">添加批注</span>',
            1,
        )

        errors = self.validate_html(broken)

        self.assertTrue(any("问题”和“评论”两个按钮" in error for error in errors))
        self.assertTrue(any("单一“添加批注”" in error for error in errors))

    def test_previous_single_type_review_pack_remains_accepted(self) -> None:
        """上一版单入口 HTML 的待处理包仍应能被 Agent 接收。"""

        assembled, _ = assemble_report.assemble_html(
            self.report_html("", '<p data-block-id="root-b001">报告正文</p>')
        )
        annotated = inject_annotation_mode.inject_annotation_mode(
            assembled,
            Path("/tmp/legacy-single-type-review-pack.html"),
        )
        legacy = re.sub(
            r'\s*<button class="qa-bubble-btn primary"[^>]*id="qaSelectionQuestionAction"[\s\S]*?</button>',
            "",
            annotated,
            count=1,
        ).replace(
            'data-qa-action="comment-selection" title="添加评论"',
            'data-qa-action="note-selection" title="添加批注"',
            1,
        ).replace(
            'id="qaSelectionActionLabel">评论</span>',
            'id="qaSelectionActionLabel">添加批注</span>',
            1,
        ).replace(
            "annotationKindForAction",
            "legacyKindRoute",
        ).replace(
            "normalizeAnnotationKind",
            "legacyKindNormalize",
        ).replace(
            "lines.push('- 类型：' + kind);",
            "lines.push('- 旧类型：批注');",
        ).replace(
            ".qa-card.kind-comment",
            ".qa-card.kind-note",
        )
        pack = {
            "type": "AgentQuestionPack",
            "version": "0.3.0",
            "roundId": "round-legacy-single-type",
            "reportTitle": "报告",
            "source": {
                "fileName": "legacy.html",
                "absolutePath": "/tmp/legacy.html",
                "fileUrl": "file:///tmp/legacy.html",
            },
            "delivery": {
                "mode": "embedded-html",
                "status": "ready-for-agent",
                "instruction": (
                    "处理后运行 inject_annotation_mode.py --processed，"
                    "再运行 check_html_report.py --require-review-receipt"
                ),
            },
            "submittedAt": "2026-08-04T00:00:00Z",
            "exportedAt": "2026-08-04T00:00:00Z",
            "annotations": [
                {
                    "id": "q-legacy",
                    "sectionTitle": "正文",
                    "blockId": "root-b001",
                    "selectedText": "报告正文",
                    "blockText": "报告正文",
                    "contextBefore": "",
                    "contextAfter": "",
                    "kind": "批注",
                    "text": "旧版批注",
                    "createdAt": "2026-08-04T00:00:00Z",
                }
            ],
        }
        pack_block = "\n".join(
            (
                "<!-- QA_EMBEDDED_REVIEW_START: Agent 读取并逐条处理以下批注。 -->",
                '<script type="application/json" id="qaEmbeddedReviewData" data-qa-review-data>',
                inject_annotation_mode.serialize_raw_json(pack),
                "</script>",
                "<!-- QA_EMBEDDED_REVIEW_END -->",
            )
        )
        with_pack = legacy.replace("</head>", pack_block + "\n</head>", 1)

        with tempfile.TemporaryDirectory() as temp_dir:
            path = Path(temp_dir) / "legacy.html"
            path.write_text(with_pack, encoding="utf-8")
            errors, _ = check_html_report.validate_with_warnings(path, require_review_pack=True)

        self.assertEqual([], errors)

    def test_annotation_processed_receipt_is_persistent_and_valid(self) -> None:
        """Agent 回写后必须保留可校验回执，不能只让待处理批注无痕消失。"""

        output_path = Path("/tmp/annotation-receipt-report.html")
        assembled, _ = assemble_report.assemble_html(self.report_html("", "<p>报告正文</p>"))
        receipt = inject_annotation_mode.build_standalone_review_receipt(
            "round-test",
            3,
            output_path,
            "yes",
            ["验证范围"],
        )
        annotated = inject_annotation_mode.inject_annotation_mode(assembled, output_path, receipt)

        self.assertIn('id="qaEmbeddedReviewReceipt" data-qa-review-receipt', annotated)
        self.assertIn('"roundId": "round-test"', annotated)
        self.assertIn('"contentChanged": true', annotated)
        self.assertIn("readEmbeddedReviewReceipt", annotated)
        self.assertIn("Agent 已处理 ", annotated)
        with tempfile.TemporaryDirectory() as temp_dir:
            path = Path(temp_dir) / "receipt.html"
            path.write_text(annotated, encoding="utf-8")
            errors, _ = check_html_report.validate_with_warnings(path, require_review_receipt=True)
        self.assertEqual([], errors)

    def test_embedded_pack_can_be_converted_to_processed_receipt(self) -> None:
        """备用 HTML 交接完成后应移除待处理包，并保留同 roundId 的处理回执。"""

        output_path = Path("/tmp/annotation-processed-report.html")
        assembled, _ = assemble_report.assemble_html(self.report_html("", "<p>报告正文</p>"))
        annotated = inject_annotation_mode.inject_annotation_mode(assembled, output_path)
        pack = {
            "type": "AgentQuestionPack",
            "version": "0.3.0",
            "roundId": "round-embedded",
            "reportTitle": "报告",
            "annotations": [{"id": "q-1"}, {"id": "q-2"}],
        }
        pack_block = "\n".join(
            (
                "<!-- QA_EMBEDDED_REVIEW_START: Agent 读取并逐条处理以下批注。 -->",
                '<script type="application/json" id="qaEmbeddedReviewData" data-qa-review-data>',
                inject_annotation_mode.serialize_raw_json(pack),
                "</script>",
                "<!-- QA_EMBEDDED_REVIEW_END -->",
            )
        )
        with_pack = annotated.replace("</head>", pack_block + "\n</head>", 1)

        parsed_pack = inject_annotation_mode.read_embedded_review_pack(with_pack)
        self.assertIsNotNone(parsed_pack)
        receipt = inject_annotation_mode.build_default_review_receipt(
            parsed_pack,
            output_path,
            "yes",
            ["正文"],
        )
        processed = inject_annotation_mode.inject_annotation_mode(
            inject_annotation_mode.strip_embedded_review_pack(with_pack),
            output_path,
            receipt,
        )

        # 批注运行时会保留未来构造备用包所需的 id 字符串；应按真实节点解析，避免把脚本源码误判成待处理包。
        self.assertIsNone(inject_annotation_mode.read_embedded_review_pack(processed))
        self.assertNotIn("QA_EMBEDDED_REVIEW_START: Agent 读取并逐条处理以下批注。", processed)
        self.assertIn('id="qaEmbeddedReviewReceipt"', processed)
        self.assertIn('"roundId": "round-embedded"', processed)
        self.assertIn('"handled": 2', processed)

    def test_receipt_file_completes_only_the_matching_embedded_round(self) -> None:
        """逐条回执必须消费同轮次待处理包，不能把其他轮次误标成已完成。"""

        output_path = Path("/tmp/annotation-receipt-file-report.html")
        assembled, _ = assemble_report.assemble_html(self.report_html("", "<p>报告正文</p>"))
        annotated = inject_annotation_mode.inject_annotation_mode(assembled, output_path)
        pack = {
            "type": "AgentQuestionPack",
            "version": "0.3.0",
            "roundId": "round-receipt-file",
            "annotations": [{"id": "q-1"}],
        }
        pack_block = "\n".join(
            (
                "<!-- QA_EMBEDDED_REVIEW_START: Agent 读取并逐条处理以下批注。 -->",
                '<script type="application/json" id="qaEmbeddedReviewData" data-qa-review-data>',
                inject_annotation_mode.serialize_raw_json(pack),
                "</script>",
                "<!-- QA_EMBEDDED_REVIEW_END -->",
            )
        )
        with_pack = annotated.replace("</head>", pack_block + "\n</head>", 1)
        receipt = {
            "type": "AgentReviewReceipt",
            "version": "0.1.0",
            "roundId": "round-receipt-file",
            "processedAt": "2026-08-03T00:00:00Z",
            "status": "processed",
            "total": 1,
            "handled": 1,
            "skipped": 0,
            "contentChanged": True,
            "changedSections": ["正文"],
            "results": [{"annotationId": "q-1", "status": "applied", "message": "已更新"}],
        }

        with tempfile.TemporaryDirectory() as directory:
            html_path = Path(directory) / "report.html"
            receipt_path = Path(directory) / "receipt.json"
            html_path.write_text(with_pack, encoding="utf-8")
            receipt_path.write_text(json.dumps(receipt, ensure_ascii=False), encoding="utf-8")
            completed = subprocess.run(
                [
                    "python3",
                    str(SKILL_DIR / "scripts" / "inject_annotation_mode.py"),
                    str(html_path),
                    "--receipt-file",
                    str(receipt_path),
                ],
                text=True,
                capture_output=True,
                check=False,
            )
            self.assertEqual(0, completed.returncode, completed.stdout + completed.stderr)
            processed = html_path.read_text(encoding="utf-8")
            self.assertIsNone(inject_annotation_mode.read_embedded_review_pack(processed))
            self.assertIn('id="qaEmbeddedReviewReceipt"', processed)

            receipt["roundId"] = "round-other"
            html_path.write_text(with_pack, encoding="utf-8")
            receipt_path.write_text(json.dumps(receipt, ensure_ascii=False), encoding="utf-8")
            rejected = subprocess.run(
                [
                    "python3",
                    str(SKILL_DIR / "scripts" / "inject_annotation_mode.py"),
                    str(html_path),
                    "--receipt-file",
                    str(receipt_path),
                ],
                text=True,
                capture_output=True,
                check=False,
            )
            self.assertNotEqual(0, rejected.returncode)
            self.assertIn("回执 roundId 与 HTML 内嵌批注包不一致", rejected.stderr)

    def test_code_block_renders_language_label_and_hover_copy_contract(self) -> None:
        """代码块应展示可读语言名，并把复制按钮交给悬停和键盘焦点控制"""

        css = self.component_css("base", "code-block")
        rendered = highlight_code.render_code_wrap('print("hello")', "python")
        html = self.report_html(css, rendered)

        self.assertIn('data-code-lang="python"', rendered)
        self.assertIn('class="code-toolbar"', rendered)
        self.assertIn('class="code-lang" data-code-lang="python"', rendered)
        self.assertIn('aria-label="代码语言：Python">Python</span>', rendered)
        self.assertIn('class="copy-btn"', rendered)
        self.assertLess(rendered.index('class="copy-btn"'), rendered.index('class="code-lang"'))
        self.assertTrue(
            check_html_report.css_rule_has(
                css,
                (
                    'html[data-html-report-code-block-ready="true"] .code-wrap:hover .copy-btn',
                    'html[data-html-report-code-block-ready="true"] .code-wrap:focus-within .copy-btn',
                ),
                ("opacity: 1", "pointer-events: auto", "transform: none"),
            )
        )
        self.assertTrue(
            check_html_report.css_rule_has(
                css,
                (
                    'html[data-html-report-code-block-ready="true"] .code-wrap:not([data-copy="false"]):hover .code-lang',
                    'html[data-html-report-code-block-ready="true"] .code-wrap:not([data-copy="false"]):focus-within .code-lang',
                ),
                ("opacity: 0", "pointer-events: none", "transform: translateY(-2px)"),
            )
        )
        self.assertTrue(
            check_html_report.css_rule_has(
                css,
                (".copy-btn",),
                ("opacity: 0", "pointer-events: none", "transition: opacity .15s, transform .15s"),
            )
        )
        self.assertNotIn("visibility: hidden", css)
        self.assertTrue(
            check_html_report.css_rule_has(
                css,
                (".code-toolbar",),
                ("pointer-events: none", "position: absolute", "right: 8px", "max-width: calc(100% - 16px)"),
            )
        )
        self.assertTrue(
            check_html_report.css_rule_has(
                css,
                (".copy-btn",),
                ("flex: 0 0 auto", "white-space: nowrap"),
            )
        )
        self.assertTrue(
            check_html_report.css_rule_has(
                css,
                (".code-toolbar .copy-btn",),
                ("position: absolute", "top: 0", "right: 0"),
            )
        )
        self.assertTrue(
            check_html_report.css_rule_has(
                css,
                (".code-lang",),
                ("background: #ffffff", "color: #374151", "border-color: #d1d5db"),
            )
        )
        self.assertEqual([], self.validate_html(html))

    def test_code_block_language_aliases_and_no_copy_keep_label(self) -> None:
        """别名统一成规范语言名，关闭复制按钮时仍保留右上角语言标签"""

        expected_labels = {
            "json": ("json", "JSON"),
            "js": ("js", "JavaScript"),
            "ts": ("ts", "TypeScript"),
            "ets": ("ets", "ETS"),
            "arkts": ("ets", "ETS"),
            "kt": ("kotlin", "Kotlin"),
            "objective-c": ("objc", "Objective-C"),
            "yml": ("yaml", "YAML"),
            "sh": ("bash", "Shell"),
        }
        for alias, (normalized, label) in expected_labels.items():
            with self.subTest(alias=alias):
                rendered = highlight_code.render_code_wrap("value = 1", alias)
                self.assertIn(f'aria-label="代码语言：{label}">{label}</span>', rendered)
                self.assertIn(f'class="language-{normalized}"', rendered)
                if alias != normalized:
                    self.assertNotIn(f'class="language-{alias}"', rendered)

        no_copy = highlight_code.render_code_wrap("print(1)", "python", copy_button=False)
        self.assertIn('class="code-lang" data-code-lang="python"', no_copy)
        self.assertIn(">Python</span>", no_copy)
        self.assertIn('data-copy="false"', no_copy)
        self.assertNotIn("copy-btn", no_copy)
        self.assertIn('.code-wrap:not([data-copy="false"])', self.component_css("base", "code-block"))
        self.assertEqual(
            [],
            self.validate_html(self.report_html(self.component_css("base", "code-block"), no_copy)),
        )

    def test_ets_highlights_arkts_tokens_and_diff_paths(self) -> None:
        """ETS 应识别 ArkTS 装饰器、声明式结构、注释和常用 ArkUI 类型"""

        source = """@Component
export struct ForceWatchDemo {
  @State private seconds: number = 3
  @Prop private title: ResourceStr = ''

  build() {
    // 展示提示条
  }
}
"""
        rendered = highlight_code.render_code_wrap(source, "ets")

        self.assertIn('data-code-lang="ets"', rendered)
        self.assertIn('aria-label="代码语言：ETS">ETS</span>', rendered)
        self.assertIn('<span class="tok-key">@Component</span>', rendered)
        self.assertIn('<span class="tok-key">@State</span>', rendered)
        self.assertIn('<span class="tok-key">struct</span>', rendered)
        self.assertIn('<span class="tok-type">ResourceStr</span>', rendered)
        self.assertIn('<span class="tok-fn">build</span>', rendered)
        self.assertIn('<span class="tok-cmt">// 展示提示条</span>', rendered)
        self.assertEqual("ets", highlight_code.infer_lang_from_diff_path("b/packages/demo/ForceWatchDemo.ets"))

        patch = """diff --git a/packages/demo.ets b/packages/demo.ets
index 1111111..2222222 100644
--- a/packages/demo.ets
+++ b/packages/demo.ets
@@ -1 +1,2 @@
 export struct Demo {
+  @State count: number = 0
"""
        diff = highlight_code.render_diff_viewer(patch, ["更改组件状态默认值。"])
        self.assertIn('class="diff-code language-ets"', diff)
        self.assertIn('<span class="tok-key">@State</span>', diff)
        self.assertIn('<span class="tok-key">number</span>', diff)
        self.assertNotIn('class="diff-code language-text"', diff)

    def test_code_block_runtime_keeps_legacy_markup_readable(self) -> None:
        """旧报告没有工具栏时，runtime 仍会补齐语言标签并迁移复制按钮"""

        runtime = (SKILL_DIR / "assets" / "components" / "code-block" / "runtime.js").read_text(
            encoding="utf-8"
        )
        self.assertIn("languageFromCodeWrap", runtime)
        self.assertIn("decorateCodeBlock", runtime)
        self.assertIn("htmlReportCodeBlockReady", runtime)
        self.assertIn("codeWrap.insertBefore(toolbar, codeWrap.firstChild)", runtime)
        self.assertIn("toolbar.insertBefore(copyButton, label)", runtime)
        self.assertIn("languageAliases", runtime)
        self.assertIn("ets: 'ETS'", runtime)
        self.assertIn("arkts: 'ets'", runtime)
        self.assertIn("toolbar.appendChild(label)", runtime)

    def test_validator_rejects_incomplete_new_code_block_chrome(self) -> None:
        """带新标记的代码块缺少语言标签时应被门禁拦截"""

        css = self.component_css("base", "code-block")
        rendered = highlight_code.render_code_wrap("print(1)", "python")
        broken = rendered.replace(
            '    <span class="code-lang" data-code-lang="python" aria-label="代码语言：Python">Python</span>\n',
            "",
            1,
        )

        errors = self.validate_html(self.report_html(css, broken))

        self.assertTrue(any(".code-wrap 缺少 .code-lang 语言标签" in error for error in errors))

    def test_validator_rejects_misordered_or_mismatched_code_block_chrome(self) -> None:
        """新代码块工具栏顺序和语言元数据不一致时应被门禁拦截"""

        css = self.component_css("base", "code-block")
        rendered = highlight_code.render_code_wrap("print(1)", "python")
        misordered = rendered.replace(
            '    <button class="copy-btn" type="button" aria-label="复制代码">复制</button>\n'
            '    <span class="code-lang" data-code-lang="python" aria-label="代码语言：Python">Python</span>',
            '    <span class="code-lang" data-code-lang="python" aria-label="代码语言：Python">Python</span>\n'
            '    <button class="copy-btn" type="button" aria-label="复制代码">复制</button>',
            1,
        )
        mismatched = rendered.replace('data-code-lang="python"', 'data-code-lang="javascript"', 1)

        misordered_errors = self.validate_html(self.report_html(css, misordered))
        mismatched_errors = self.validate_html(self.report_html(css, mismatched))

        self.assertTrue(any("工具栏顺序必须是复制按钮在前" in error for error in misordered_errors))
        self.assertTrue(any("data-code-lang 与 language-xxx 不一致" in error for error in mismatched_errors))

    def test_annotation_kind_badge_without_stable_width_is_rejected(self) -> None:
        assembled, _ = assemble_report.assemble_html(self.report_html("", "<p>报告正文</p>"))
        annotated = inject_annotation_mode.inject_annotation_mode(
            assembled,
            Path("/tmp/annotation-kind-badge-report.html"),
        )
        broken = annotated.replace("      flex: 0 0 auto;\n", "").replace("      white-space: nowrap;\n", "")

        errors = self.validate_html(broken)

        self.assertTrue(any("批注卡片徽标必须禁止 flex 收缩和文字换行" in error for error in errors))

    def test_multi_file_diff_is_split_into_independent_cards(self) -> None:
        source = (SKILL_DIR / "evals" / "fixtures" / "code_review_patch.diff").read_text(encoding="utf-8")

        rendered = highlight_code.render_diff_viewer(source, REVIEW_NOTES)
        cards = check_html_report.DIFF_VIEWER_RE.findall(rendered)

        self.assertEqual(2, len(cards))
        self.assertIn("FeedDetailViewModel.kt", cards[0])
        self.assertIn("FeedBridge.m", cards[1])
        self.assertTrue(all(card.count("diff --git ") == 1 for card in cards))
        for card, explanation in zip(cards, REVIEW_NOTES):
            self.assertIn(explanation, card)
            self.assertEqual(1, card.count('class="diff-explanation"'))

    def test_single_file_diff_keeps_one_card(self) -> None:
        source = (SKILL_DIR / "evals" / "fixtures" / "focused_diff_patch.diff").read_text(encoding="utf-8")

        rendered = highlight_code.render_diff_viewer(source, CHECK_NOTES)

        self.assertEqual(1, len(check_html_report.DIFF_VIEWER_RE.findall(rendered)))
        self.assertIn('<span class="diff-file"', rendered)
        parts = check_html_report.DIFF_PART_RE.findall(rendered)
        self.assertEqual(2, len(parts))
        for part, note in zip(parts, CHECK_NOTES):
            self.assertIn(f'<summary class="diff-explanation">{note}</summary>', part)
            self.assertEqual(1, part.count('class="diff-line diff-hunk"'))

    def test_diff_requires_visible_explanations_for_each_hunk(self) -> None:
        """生成和最终校验都要拦住空说明，折叠原始代码时仍可读到改动。"""
        source = (SKILL_DIR / "evals/fixtures/focused_diff_patch.diff").read_text(encoding="utf-8")
        for notes in ([], ["只有一段"], ["第一段", " "], CHECK_NOTES + ["多余"]):
            with self.subTest(notes=notes), self.assertRaisesRegex(ValueError, "--explain"):
                highlight_code.render_diff_viewer(source, notes)
        body = highlight_code.render_diff_viewer(source, ["识别 <patch> & 头部", CHECK_NOTES[1]])
        self.assertIn("识别 &lt;patch&gt; &amp; 头部", body)
        self.assertNotIn("统一 diff · old/new 行号", body)
        for broken in (
            body.replace(CHECK_NOTES[1], " "),
            body.replace("diff-explanation", "removed", 1),
            body.replace('class="diff-part"', 'class="removed"', 1),
            f"<details><summary>查看代码</summary>{body}</details>",
        ):
            assembled, _ = assemble_report.assemble_html(self.report_html("", broken))
            self.assertTrue(any("说明" in error for error in self.validate_html(assembled)))

    def test_focus_preserves_source_and_multiline_tokens(self) -> None:
        """重点行需要兼顾高亮、复制与原始换行，不能破坏跨行的注释。"""
        source = "/* <标题>\n   注释 */\n\nconst x = 1;\n"
        body = highlight_code.render_code_wrap(source, "js", focus="1-2,4")
        code = body.split('<code class="language-js">')[1].split("</code>")[0]
        self.assertEqual(source, check_html_report.fragment_text(code))
        self.assertEqual(3, body.count("code-line is-focus"))
        for line in code.splitlines():
            self.assertEqual(line.count("<span"), line.count("</span>"))
        for invalid in ("0", "3-1", "5", "x", "1,"):
            with self.subTest(focus=invalid), self.assertRaisesRegex(ValueError, "--focus"):
                highlight_code.render_code_wrap(source, "js", focus=invalid)

    @unittest.skipUnless(highlight_code.can_use_pygments(), "本机未安装可选的 Pygments")
    def test_pygments_keeps_focus_line_numbers_and_trailing_newlines(self) -> None:
        """首行为空时，高亮位置仍按原文计数，复制保留原文末尾换行。"""
        for source in ("\n\nx = 3", "\n\nx = 3\n\n"):
            body = highlight_code.render_code_wrap(source, "python", engine="pygments", focus="3")
            code = body.split('<code class="language-python">')[1].split("</code>")[0]
            self.assertEqual(source, check_html_report.fragment_text(code))
            self.assertIn('class="code-line is-focus" data-line="3"', code)

    def test_non_git_multi_file_diff_is_also_split(self) -> None:
        source = """--- a/One.kt
+++ b/One.kt
@@ -1 +1 @@
-val one = 1
+val one = 2
--- a/Two.kt
+++ b/Two.kt
@@ -1 +1 @@
-val two = 1
+val two = 2
"""

        rendered = highlight_code.render_diff_viewer(source, ["one 改为 2", "two 改为 2"])

        self.assertEqual(2, len(check_html_report.DIFF_VIEWER_RE.findall(rendered)))
        self.assertIn("One.kt", rendered)
        self.assertIn("Two.kt", rendered)

    def test_generated_multi_file_diff_passes_full_validation(self) -> None:
        source = (SKILL_DIR / "evals" / "fixtures" / "code_review_patch.diff").read_text(encoding="utf-8")
        css = self.component_css("base", "tag", "code-block", "diff-viewer")
        html = self.report_html(css, highlight_code.render_diff_viewer(source, REVIEW_NOTES))

        self.assertEqual([], self.validate_html(html))

    def test_diff_line_numbers_are_compact_without_internal_rule(self) -> None:
        """行号列随内容收缩，并且 old/new 之间不重复绘制分隔线。"""

        css = self.component_css("base", "code-block", "diff-viewer")

        self.assertTrue(
            check_html_report.css_rule_has(
                css,
                (".diff-viewer .diff-num",),
                ("width: 1%", "min-width: 0", "white-space: nowrap", "font-variant-numeric: tabular-nums"),
            )
        )
        self.assertTrue(
            check_html_report.css_rule_has(
                css,
                (".diff-viewer .diff-old-num",),
                ("border-right: 0 !important",),
            )
        )
        for selector, declaration in (
            (".diff-viewer .diff-add .diff-gutter", "border-left: 2px solid #16a34a"),
            (".diff-viewer .diff-del .diff-gutter", "border-left: 2px solid #dc2626"),
            (".diff-viewer .diff-context .diff-gutter", "border-left: 2px solid transparent"),
        ):
            self.assertTrue(check_html_report.css_rule_has(css, (selector,), (declaration,)))

    def test_validator_rejects_wide_divided_or_thick_diff_gutter(self) -> None:
        """防止行号区回退为固定宽列、多余竖线或过粗变更轨道。"""

        source = (SKILL_DIR / "evals" / "fixtures" / "focused_diff_patch.diff").read_text(encoding="utf-8")
        css = self.component_css("base", "code-block", "diff-viewer")
        body = highlight_code.render_diff_viewer(source, CHECK_NOTES)
        wide_css = css.replace(
            ".diff-viewer .diff-num {\n  width: 1%;\n  min-width: 0;",
            ".diff-viewer .diff-num {\n  width: 1%;\n  min-width: 40px;",
            1,
        )
        divided_css = css.replace(
            ".diff-viewer .diff-old-num {\n  border-right: 0 !important;\n}\n",
            "",
            1,
        )
        thick_track_css = css.replace("border-left: 2px", "border-left: 5px")

        wide_errors = self.validate_html(self.report_html(wide_css, body))
        divided_errors = self.validate_html(self.report_html(divided_css, body))
        thick_track_errors = self.validate_html(self.report_html(thick_track_css, body))

        self.assertTrue(any("必须按内容收缩" in error for error in wide_errors))
        self.assertTrue(any("不应显示多余竖线" in error for error in divided_errors))
        self.assertTrue(any("必须统一使用 2px 细轨道" in error for error in thick_track_errors))

    def test_validator_rejects_multi_file_diff_in_one_card(self) -> None:
        source = (SKILL_DIR / "evals" / "fixtures" / "code_review_patch.diff").read_text(encoding="utf-8")
        css = self.component_css("base", "code-block", "diff-viewer")
        html = self.report_html(css, highlight_code.render_diff_viewer_block(source, iter(REVIEW_NOTES)))

        errors = self.validate_html(html)

        self.assertTrue(any("必须由 highlight_code.py 自动拆成每文件一个卡片" in error for error in errors))

    def test_base_table_component_passes_validation(self) -> None:
        css = self.component_css("base", "table")
        html = self.report_html(css, '<div class="table-wrap"><table><tr><th>项目</th></tr><tr><td>通过</td></tr></table></div>')

        self.assertEqual([], self.validate_html(html))

    def test_tag_has_default_contrast_and_print_fallback(self) -> None:
        css = self.component_css("base", "tag")
        html = self.report_html(css, '<p><span class="tag">推荐方案</span> 使用已曝光内容</p>')

        self.assertTrue(check_html_report.css_rule_has(css, (".tag",), ("background: var(--subtle)", "color: var(--text)")))
        self.assertTrue(
            check_html_report.css_rule_has(
                css,
                (".tag",),
                ("background: #f3f4f6", "color: #111827", "border: 1px solid #d1d5db"),
            )
        )
        self.assertEqual([], self.validate_html(html))

    def test_tag_without_default_background_is_rejected(self) -> None:
        css = """
        * { box-sizing: border-box; }
        .tag { color: #ffffff; }
        @media (max-width: 720px) { body { margin: 0; } }
        @media print { body { color: #000000; } }
        """
        html = self.report_html(css, '<p><span class="tag">推荐方案</span> 使用已曝光内容</p>')

        errors = self.validate_html(html)

        self.assertTrue(any("默认规则未同时设置 background 和 color" in error for error in errors))

    def test_table_without_wrapper_rounded_frame_or_full_grid_is_rejected(self) -> None:
        css = """
        * { box-sizing: border-box; }
        .table-wrap { overflow-x: auto; }
        .table-wrap table:not(.diff-table) { border-collapse: collapse; }
        .table-wrap table:not(.diff-table) th,
        .table-wrap table:not(.diff-table) td { border-bottom: 1px solid #ddd; }
        @media (max-width: 720px) { body { margin: 0; } }
        @media print { body { color: #000; } }
        """
        html = self.report_html(css, "<table><tr><th>项目</th></tr><tr><td>失败</td></tr></table>")

        errors = self.validate_html(html)

        self.assertTrue(any("未包在 .table-wrap" in error for error in errors))
        self.assertTrue(any("缺少统一圆角外框" in error for error in errors))
        self.assertTrue(any("缺少完整 1px 网格线" in error for error in errors))

    def test_assembler_detects_components_and_is_idempotent(self) -> None:
        body = (
            '<div class="table-wrap"><table><tr><th>项目</th></tr><tr><td>通过</td></tr></table></div>'
            + highlight_code.render_diff_viewer(
                (SKILL_DIR / "evals" / "fixtures" / "focused_diff_patch.diff").read_text(encoding="utf-8"),
                CHECK_NOTES,
            )
        )
        source = self.report_html("", body)

        first, components = assemble_report.assemble_html(source)
        second, second_components = assemble_report.assemble_html(first)

        self.assertEqual(first, second)
        self.assertEqual(components, second_components)
        self.assertEqual(
            ["base", "interactions", "tag", "table", "code-block", "diff-viewer"],
            components,
        )
        self.assertEqual(1, first.count('data-html-report-runtime="code-block"'))
        self.assertEqual([], self.validate_html(first))

    def test_optional_patterns_preserve_page_design(self) -> None:
        """独立页面可以自定义标题和版心，新增组件只在用到时装配。"""
        css = "main { max-width: 50rem; } h2 { color: tomato; }"
        body = """<ol class="steps"><li><aside class="callout callout-tip"><strong>提示</strong>
        <span class="tag tag-success">通过</span></aside></li></ol>
        <div class="before-after"><div>修改前</div><div>修改后</div></div>"""
        page, names = assemble_report.assemble_html(self.report_html(css, body))
        self.assertEqual(["base", "interactions", "tag", "callout", "steps", "before-after"], names)
        self.assertIn(css, page)
        self.assertNotIn(".doc-header", page)
        self.assertEqual([], self.validate_html(page))
        self.assertEqual((page, names), assemble_report.assemble_html(page))
        for name in ("callout", "steps", "tag", "before-after"):
            broken = page.replace(f"/* html-report component: {name} */", "")
            self.assertTrue(any("缺少对应资产" in error for error in self.validate_html(broken)))

    def test_custom_layout_cannot_replace_standard_component_styles(self) -> None:
        """独立的排版类和注释不算覆盖，针对组件内部的页面 CSS 必须被发现。"""
        body = '<span class="tag">已验证</span>'
        css = "/* .tag 由组件提供 */ .tag-list { display: flex; } .post-tag { color: navy; }"
        page, _ = assemble_report.assemble_html(self.report_html(css, body))
        self.assertEqual([], self.validate_html(page))
        for selector in (".post .tag", "main .diff-code", ".table-wrap td", ".code-wrap pre"):
            page, _ = assemble_report.assemble_html(self.report_html(
                f"@media screen {{ {selector} {{ color: red !important; }} }}", body
            ))
            self.assertTrue(any("覆盖了标准组件" in error for error in self.validate_html(page)))

    def test_registry_resolves_every_component_asset(self) -> None:
        registry = assemble_report.load_registry()
        component_names = list(registry["components"])

        resolved = assemble_report.resolve_components(component_names, registry)
        styles, scripts = assemble_report.collect_assets(resolved, registry)

        self.assertEqual(set(component_names), set(resolved))
        self.assertTrue(styles)
        self.assertTrue(scripts)

    def test_validator_rejects_truncated_component_runtime(self) -> None:
        body = '<div class="code-wrap"><button class="copy-btn" type="button">复制</button><pre><code class="language-text">plain</code></pre></div>'
        assembled, _ = assemble_report.assemble_html(self.report_html("", body))
        broken = assembled.replace("HTML_REPORT_CODE_BLOCK_RUNTIME_END", "HTML_REPORT_CODE_BLOCK_RUNTIME_BROKEN", 1)

        errors = self.validate_html(broken)

        self.assertTrue(any("缺少完整性标记 HTML_REPORT_CODE_BLOCK_RUNTIME_END" in error for error in errors))

    def test_media_lightbox_is_auto_assembled_and_passes_validation(self) -> None:
        body = """
<figure class="media-evidence" data-case="case-01" data-conclusion="图片可复核">
  <div class="media-frame">
    <a class="image-lightbox-trigger" data-image-lightbox href="data:image/png;base64,AA==">
      <img src="data:image/png;base64,AA==" alt="case-01 结果截图">
    </a>
  </div>
  <figcaption>case-01 结果截图</figcaption>
</figure>
"""
        assembled, components = assemble_report.assemble_html(self.report_html("", body))

        self.assertIn("media", components)
        self.assertIn("image-lightbox", components)
        self.assertEqual(1, assembled.count('data-html-report-runtime="image-lightbox"'))
        self.assertEqual([], self.validate_html(assembled))

    def test_media_evidence_without_lightbox_is_rejected(self) -> None:
        body = """
<figure class="media-evidence" data-case="case-01" data-conclusion="图片可复核">
  <div class="media-frame"><img src="data:image/png;base64,AA==" alt="case-01 结果截图"></div>
  <figcaption>case-01 结果截图</figcaption>
</figure>
"""
        assembled, _ = assemble_report.assemble_html(self.report_html("", body))

        errors = self.validate_html(assembled)

        self.assertTrue(any("必须包在 a.image-lightbox-trigger" in error for error in errors))

    def test_file_location_keeps_short_label_and_full_target(self) -> None:
        body = """
<a class="file-location file-link"
   href="idea://open?file=/repo/business/flowvideo/FlowVideoHelper.kt&amp;line=1050"
   title="/repo/business/flowvideo/FlowVideoHelper.kt:1050-1070">FlowVideoHelper.kt:1050-1070</a>
"""
        assembled, components = assemble_report.assemble_html(self.report_html("", body))

        self.assertIn("file-location", components)
        self.assertEqual([], self.validate_html(assembled))

    def test_file_location_copies_xcode_command(self) -> None:
        body = """
<button class="file-location file-copy" type="button"
   data-copy-command="xed --line 42 '/repo/ios/My View.swift'"
   title="/repo/ios/My View.swift:42">My View.swift:42</button>
"""
        assembled, components = assemble_report.assemble_html(self.report_html("", body))

        self.assertIn("file-location", components)
        self.assertIn('data-html-report-runtime="file-location"', assembled)
        self.assertNotIn('href="xcode://', assembled)
        self.assertEqual([], self.validate_html(assembled))

    def test_file_location_rejects_dead_xcode_url(self) -> None:
        body = """
<a class="file-location file-link"
   href="xcode://open?file=/repo/ios/FeedView.swift&amp;line=42"
   title="/repo/ios/FeedView.swift:42">FeedView.swift:42</a>
"""
        assembled, _ = assemble_report.assemble_html(self.report_html("", body))

        errors = self.validate_html(assembled)

        self.assertTrue(any("xcode://open" in error for error in errors))
        self.assertTrue(any("缺少 IDEA 文件和起始行参数" in error for error in errors))

    def test_file_location_rejects_unsupported_ide_scheme(self) -> None:
        body = """
<a class="file-location file-link"
   href="vscode://open?file=/repo/ios/FeedView.swift&amp;line=42"
   title="/repo/ios/FeedView.swift:42">FeedView.swift:42</a>
"""
        assembled, _ = assemble_report.assemble_html(self.report_html("", body))

        errors = self.validate_html(assembled)

        self.assertTrue(any("缺少 IDEA 文件和起始行参数" in error for error in errors))

    def test_file_location_rejects_zero_line(self) -> None:
        body = """
<a class="file-location file-link"
   href="xcode://open?file=/repo/ios/FeedView.swift&amp;line=0"
   title="/repo/ios/FeedView.swift:0">FeedView.swift:0</a>
"""
        assembled, _ = assemble_report.assemble_html(self.report_html("", body))

        errors = self.validate_html(assembled)

        self.assertTrue(any("缺少 IDEA 文件和起始行参数" in error for error in errors))

    def test_file_location_rejects_non_ascii_digit_line(self) -> None:
        body = """
<a class="file-location file-link"
   href="xcode://open?file=/repo/ios/FeedView.swift&amp;line=%C2%B2"
   title="/repo/ios/FeedView.swift:2">FeedView.swift:2</a>
"""
        assembled, _ = assemble_report.assemble_html(self.report_html("", body))

        errors = self.validate_html(assembled)

        self.assertTrue(any("缺少 IDEA 文件和起始行参数" in error for error in errors))

    def test_file_location_rejects_visible_full_path(self) -> None:
        body = """
<a class="file-location file-link"
   href="idea://open?file=/repo/business/flowvideo/FlowVideoHelper.kt&amp;line=1050"
   title="/repo/business/flowvideo/FlowVideoHelper.kt:1050-1070">repo/business/flowvideo/FlowVideoHelper.kt:1050-1070</a>
"""
        assembled, _ = assemble_report.assemble_html(self.report_html("", body))

        errors = self.validate_html(assembled)

        self.assertTrue(any("同名时最多增加一级父目录" in error for error in errors))

    def test_file_location_rejects_mismatched_target(self) -> None:
        body = """
<a class="file-location file-link"
   href="idea://open?file=/repo/business/flowvideo/Other.kt&amp;line=1050"
   title="/repo/business/flowvideo/FlowVideoHelper.kt:1050-1070">FlowVideoHelper.kt:1050-1070</a>
"""
        assembled, _ = assemble_report.assemble_html(self.report_html("", body))

        errors = self.validate_html(assembled)

        self.assertTrue(any("href 与 title 的完整路径不一致" in error for error in errors))

    def test_file_location_accepts_encoded_absolute_path_with_spaces(self) -> None:
        body = """
<a class="file-location file-link"
   href="idea://open?file=/repo/My%20File.kt&amp;line=10"
   title="/repo/My File.kt:10">My File.kt:10</a>
"""
        assembled, _ = assemble_report.assemble_html(self.report_html("", body))

        self.assertEqual([], self.validate_html(assembled))

    def test_file_location_rejects_relative_ide_target(self) -> None:
        body = """
<a class="file-location file-link"
   href="idea://open?file=repo/Foo.kt&amp;line=10"
   title="repo/Foo.kt:10">Foo.kt:10</a>
"""
        assembled, _ = assemble_report.assemble_html(self.report_html("", body))

        errors = self.validate_html(assembled)

        self.assertTrue(any("href 必须使用绝对路径" in error for error in errors))
        self.assertTrue(any("title 必须保留完整路径" in error for error in errors))

    def test_review_workspace_rejects_relative_absolute_path(self) -> None:
        spec = {
            "workspace_id": "relative-path-eval",
            "versions": [{"id": "before", "label": "Before"}, {"id": "after", "label": "After"}],
            "files": [
                {
                    "id": "foo",
                    "filename": "Foo.kt",
                    "absolute_path": "repo/Foo.kt",
                    "versions": {
                        "before": {"source": "class Foo", "language": "kotlin"},
                        "after": {"source": "class Foo", "language": "kotlin"},
                    },
                }
            ],
        }

        with self.assertRaisesRegex(build_review_workspace.SpecError, "absolute_path 必须是绝对路径"):
            build_review_workspace.build_config(spec, Path("workspace.json"))

    def test_review_workspace_uses_short_ide_location_label(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            temp_path = Path(temp_dir)
            source_path = temp_path / "FlowVideoHelper.kt"
            source_path.write_text("class FlowVideoHelper\nfun bind() = Unit\n", encoding="utf-8")
            spec_path = temp_path / "workspace.json"
            spec = {
                "workspace_id": "file-location-eval",
                "default_ide": "idea",
                "versions": [
                    {"id": "before", "label": "Before"},
                    {"id": "after", "label": "After"},
                ],
                "files": [
                    {
                        "id": "flow-video-helper",
                        "filename": "FlowVideoHelper.kt",
                        "path": "flowvideo/FlowVideoHelper.kt",
                        "display_path": "FlowVideoHelper.kt:2",
                        "absolute_path": "/repo/business/flowvideo/FlowVideoHelper.kt",
                        "idea_line": 2,
                        "versions": {
                            "before": {"source_path": str(source_path), "language": "kotlin", "marks": {"focus": [2]}},
                            "after": {"source_path": str(source_path), "language": "kotlin", "marks": {"focus": [2]}},
                        },
                    }
                ],
            }

            config = build_review_workspace.build_config(spec, spec_path)
            fragment = build_review_workspace.render_fragment(config)
            assembled, components = assemble_report.assemble_html(self.report_html("", fragment))

        self.assertIn("file-location", components)
        self.assertEqual("idea", config["files"][0]["ideKind"])
        self.assertEqual("IDEA", config["files"][0]["ideLabel"])
        self.assertTrue(config["files"][0]["ideHref"].startswith("idea://open?"))
        self.assertNotIn("ideaHref", config["files"][0])
        self.assertIn(">FlowVideoHelper.kt:2</a>", assembled)
        self.assertIn('title="/repo/business/flowvideo/FlowVideoHelper.kt:2"', assembled)
        self.assertNotIn(">/repo/business/flowvideo/FlowVideoHelper.kt:2</a>", assembled)
        self.assertIn('data-rw-role="ide"', assembled)
        self.assertIn("openInIde()", assembled)
        self.assertEqual([], self.validate_html(assembled))

    def test_review_workspace_uses_xcode_for_ios_solution_regardless_of_language(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            temp_path = Path(temp_dir)
            source_path = temp_path / "SharedPresenter.kt"
            source_path.write_text("class SharedPresenter {\n    val title = \"feed\"\n}\n", encoding="utf-8")
            spec_path = temp_path / "workspace.json"
            spec = {
                "workspace_id": "xcode-location-eval",
                "default_ide": "xcode",
                "versions": [
                    {"id": "before", "label": "Before"},
                    {"id": "after", "label": "After"},
                ],
                "files": [
                    {
                        "id": "shared-presenter",
                        "filename": "SharedPresenter.kt",
                        "absolute_path": "/repo/ios/shared/SharedPresenter.kt",
                        "ide_line": 2,
                        "versions": {
                            "before": {"source_path": str(source_path), "language": "kotlin", "marks": {"focus": [2]}},
                            "after": {"source_path": str(source_path), "language": "kotlin", "marks": {"focus": [2]}},
                        },
                    }
                ],
            }

            config = build_review_workspace.build_config(spec, spec_path)
            fragment = build_review_workspace.render_fragment(config)
            assembled, _ = assemble_report.assemble_html(self.report_html("", fragment))

        file_config = config["files"][0]
        self.assertEqual("xcode", file_config["ideKind"])
        self.assertEqual("Xcode", file_config["ideLabel"])
        self.assertEqual("", file_config["ideHref"])
        self.assertEqual("copy", file_config["ideAction"])
        self.assertEqual(
            "xed --line 2 '/repo/ios/shared/SharedPresenter.kt'",
            file_config["ideCommand"],
        )
        self.assertNotIn('href="xcode://', assembled)
        self.assertIn("复制 xed 命令", assembled)
        self.assertIn("data-copy-command=", assembled)
        self.assertEqual([], self.validate_html(assembled))

    def test_review_workspace_uses_solution_default_and_file_override(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            temp_path = Path(temp_dir)
            kotlin_path = temp_path / "FeedRepository.kt"
            swift_path = temp_path / "FeedView.swift"
            kotlin_path.write_text("class FeedRepository\n", encoding="utf-8")
            swift_path.write_text("struct FeedView {}\n", encoding="utf-8")
            spec = {
                "workspace_id": "product-default-ide",
                "default_ide": "xcode",
                "versions": [
                    {"id": "before", "label": "Before"},
                    {"id": "after", "label": "After"},
                ],
                "files": [
                    {
                        "id": "kotlin-in-ios-solution",
                        "filename": "FeedRepository.kt",
                        "absolute_path": "/repo/ios/FeedRepository.kt",
                        "versions": {
                            "before": {"source_path": str(kotlin_path), "language": "kotlin"},
                            "after": {"source_path": str(kotlin_path), "language": "kotlin"},
                        },
                    },
                    {
                        "id": "idea-override",
                        "filename": "FeedView.swift",
                        "absolute_path": "/repo/android/FeedView.swift",
                        "ide": "idea",
                        "versions": {
                            "before": {"source_path": str(swift_path), "language": "swift"},
                            "after": {"source_path": str(swift_path), "language": "swift"},
                        },
                    },
                ],
            }

            config = build_review_workspace.build_config(spec, temp_path / "workspace.json")

        self.assertEqual("xcode", config["files"][0]["ideKind"])
        self.assertEqual("idea", config["files"][1]["ideKind"])

    def test_review_workspace_uses_android_default_for_swift_file(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            temp_path = Path(temp_dir)
            source_path = temp_path / "GeneratedBridge.swift"
            source_path.write_text("struct GeneratedBridge {}\n", encoding="utf-8")
            spec = {
                "workspace_id": "android-platform-default",
                "default_ide": "idea",
                "versions": [
                    {"id": "before", "label": "Before"},
                    {"id": "after", "label": "After"},
                ],
                "files": [
                    {
                        "id": "generated-bridge",
                        "filename": "GeneratedBridge.swift",
                        "absolute_path": "/repo/android/GeneratedBridge.swift",
                        "versions": {
                            "before": {"source_path": str(source_path), "language": "swift"},
                            "after": {"source_path": str(source_path), "language": "swift"},
                        },
                    }
                ],
            }

            config = build_review_workspace.build_config(spec, temp_path / "workspace.json")

        self.assertEqual("idea", config["files"][0]["ideKind"])

    def test_review_workspace_falls_back_to_idea_without_platform_context(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            temp_path = Path(temp_dir)
            source_path = temp_path / "FallbackView.swift"
            source_path.write_text("struct FallbackView {}\n", encoding="utf-8")
            spec = {
                "workspace_id": "legacy-idea-fallback",
                "versions": [
                    {"id": "before", "label": "Before"},
                    {"id": "after", "label": "After"},
                ],
                "files": [
                    {
                        "id": "fallback-view",
                        "filename": "FallbackView.swift",
                        "absolute_path": "/repo/ios/FallbackView.swift",
                        "versions": {
                            "before": {"source_path": str(source_path), "language": "swift"},
                            "after": {"source_path": str(source_path), "language": "swift"},
                        },
                    }
                ],
            }

            config = build_review_workspace.build_config(spec, temp_path / "workspace.json")

        self.assertEqual("idea", config["files"][0]["ideKind"])

    def test_review_workspace_rejects_boolean_legacy_line_alias(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            temp_path = Path(temp_dir)
            source_path = temp_path / "FeedView.swift"
            source_path.write_text("struct FeedView {}\n", encoding="utf-8")
            spec = {
                "workspace_id": "invalid-line-alias",
                "versions": [
                    {"id": "before", "label": "Before"},
                    {"id": "after", "label": "After"},
                ],
                "files": [
                    {
                        "id": "feed-view",
                        "filename": "FeedView.swift",
                        "ide_line": 1,
                        "idea_line": True,
                        "versions": {
                            "before": {"source_path": str(source_path), "language": "swift"},
                            "after": {"source_path": str(source_path), "language": "swift"},
                        },
                    }
                ],
            }

            with self.assertRaisesRegex(build_review_workspace.SpecError, "idea_line 必须是正整数"):
                build_review_workspace.build_config(spec, temp_path / "workspace.json")

    def test_review_workspace_rejects_mismatched_ide_metadata(self) -> None:
        pack = {
            "workspaceId": "mismatched-ide",
            "storageKey": "html-report-review-workspace:mismatched-ide",
            "versions": [{"id": "before", "label": "Before"}, {"id": "after", "label": "After"}],
            "files": [
                {
                    "id": "feed-view",
                    "filename": "FeedView.swift",
                    "displayPath": "FeedView.swift:2",
                    "locationTitle": "/repo/ios/FeedView.swift:2",
                    "absolutePath": "/repo/ios/FeedView.swift",
                    "ideKind": "xcode",
                    "ideLabel": "Xcode",
                    "ideHref": "idea://open?file=/repo/ios/FeedView.swift&line=2",
                    "versions": {
                        "before": {
                            "lines": ["struct FeedView {}"],
                            "marks": {"primary": [], "secondary": [], "focus": [], "context": [1]},
                        },
                        "after": {
                            "lines": ["struct FeedView {}"],
                            "marks": {"primary": [], "secondary": [], "focus": [], "context": [1]},
                        },
                    },
                }
            ],
        }

        errors = check_html_report.check_review_workspace_pack(pack, 1, "")

        self.assertTrue(any("ideKind 与 ideHref 协议不一致" in error for error in errors))

        pack["files"][0]["ideHref"] = ""
        pack["files"][0]["ideLabel"] = "IDEA"
        errors = check_html_report.check_review_workspace_pack(pack, 1, "")

        self.assertTrue(any("ideLabel 与 ideKind 不一致" in error for error in errors))

    def test_review_workspace_checker_rejects_mismatched_location_metadata(self) -> None:
        marks = {"primary": [], "secondary": [], "focus": [], "context": [1]}
        pack = {
            "workspaceId": "mismatched-location",
            "storageKey": "html-report-review-workspace:mismatched-location",
            "versions": [{"id": "before", "label": "Before"}, {"id": "after", "label": "After"}],
            "files": [
                {
                    "id": "first",
                    "filename": "First.kt",
                    "displayPath": "First.kt:1",
                    "locationTitle": "/repo/First.kt:1",
                    "absolutePath": "/repo/First.kt",
                    "ideKind": "xcode",
                    "ideLabel": "Xcode",
                    "ideHref": "",
                    "ideAction": "copy",
                    "ideCommand": "xed --line 1 '/repo/First.kt'",
                    "versions": {
                        "before": {"lines": ["class First"], "marks": marks},
                        "after": {"lines": ["class First"], "marks": marks},
                    },
                },
                {
                    "id": "second",
                    "filename": "Second.kt",
                    "displayPath": "Second.kt:2",
                    "locationTitle": "/repo/Second.kt:2",
                    "absolutePath": "/repo/Second.kt",
                    "ideKind": "xcode",
                    "ideLabel": "Xcode",
                    "ideCommand": "xed --line 2 '/repo/Other.kt'",
                    "versions": {
                        "before": {"lines": ["class Second"], "marks": marks},
                        "after": {"lines": ["class Second"], "marks": marks},
                    },
                },
            ],
        }

        errors = check_html_report.check_review_workspace_pack(pack, 1, "")

        self.assertTrue(any("ideCommand 与 absolutePath 不一致" in error for error in errors))

        pack["files"][1]["ideCommand"] = "xed --line 99 '/repo/Second.kt'"
        errors = check_html_report.check_review_workspace_pack(pack, 1, "")

        self.assertTrue(any("ideCommand 与 locationTitle 不一致" in error for error in errors))
        self.assertTrue(any("ideCommand 与 displayPath 不一致" in error for error in errors))

    def test_review_workspace_checker_accepts_legacy_idea_href(self) -> None:
        marks = {"primary": [], "secondary": [], "focus": [], "context": [1]}
        pack = {
            "workspaceId": "legacy-idea-href",
            "storageKey": "html-report-review-workspace:legacy-idea-href",
            "versions": [{"id": "before", "label": "Before"}, {"id": "after", "label": "After"}],
            "files": [
                {
                    "id": "legacy-file",
                    "filename": "Legacy.kt",
                    "displayPath": "Legacy.kt:1",
                    "locationTitle": "/repo/Legacy.kt:1",
                    "absolutePath": "/repo/Legacy.kt",
                    "ideaHref": "idea://open?file=/repo/Legacy.kt&line=1",
                    "versions": {
                        "before": {"lines": ["class Legacy"], "marks": marks},
                        "after": {"lines": ["class Legacy"], "marks": marks},
                    },
                }
            ],
        }

        self.assertEqual([], check_html_report.check_review_workspace_pack(pack, 1, ""))

        pack["files"][0]["ideaHref"] = "idea://open?file=/repo/Legacy.kt&line=%C2%B2"
        errors = check_html_report.check_review_workspace_pack(pack, 1, "")
        self.assertTrue(any("ideHref 的 line 必须是正整数" in error for error in errors))

        pack["files"][0]["ideaHref"] = []
        errors = check_html_report.check_review_workspace_pack(pack, 1, "")
        self.assertTrue(any("ideaHref 必须是字符串" in error for error in errors))

    def test_sortable_table_uses_semantic_button_and_runtime(self) -> None:
        body = """
<div class="table-wrap">
  <table class="sortable"><thead><tr><th><button class="sort-button" type="button" data-sort-type="number">数量<span class="sort-arrow" aria-hidden="true"></span></button></th></tr></thead>
  <tbody><tr><td>2</td></tr><tr><td>1</td></tr></tbody></table>
</div>
"""
        assembled, components = assemble_report.assemble_html(self.report_html("", body))

        self.assertIn("sortable-table", components)
        self.assertEqual(1, assembled.count('data-html-report-runtime="sortable-table"'))
        self.assertEqual([], self.validate_html(assembled))

    def test_tabs_keep_accessible_structure_and_runtime(self) -> None:
        body = """
<section class="report-tabs" data-tabs>
  <div class="tabs" role="tablist" aria-label="报告视图">
    <button id="tab-a" class="tab-label" type="button" role="tab" aria-selected="true" aria-controls="panel-a">问题清单</button>
    <button id="tab-b" class="tab-label" type="button" role="tab" aria-selected="false" aria-controls="panel-b">修复方案</button>
  </div>
  <div class="tab-content">
    <section id="panel-a" class="tab-panel" role="tabpanel" aria-labelledby="tab-a">问题</section>
    <section id="panel-b" class="tab-panel" role="tabpanel" aria-labelledby="tab-b">方案</section>
  </div>
</section>
"""
        assembled, components = assemble_report.assemble_html(self.report_html("", body))

        self.assertIn("tabs", components)
        self.assertEqual(1, assembled.count('data-html-report-runtime="tabs"'))
        self.assertNotIn("CSS.escape(", assembled)
        self.assertEqual([], self.validate_html(assembled))

    def test_tabs_scope_toc_to_selected_panel_without_page_script(self) -> None:
        body = """
<div class="layout-with-toc">
  <nav class="toc" aria-label="目录">
    <div class="toc-header"><p class="toc-title">目录</p><button class="toc-toggle" type="button" aria-expanded="true" aria-label="收起目录" title="收起目录"><span class="toc-toggle-icon" aria-hidden="true">‹</span></button></div>
    <p class="toc-group" data-tabs-label="panel-video">视频广告</p>
    <a href="#video-summary" data-tabs-panel="panel-video">方案</a>
    <a href="#live-summary" data-tabs-panel="panel-live">方案</a>
  </nav>
  <main>
    <section class="report-tabs" data-tabs>
      <div class="tabs" role="tablist" aria-label="需求点">
        <button id="tab-video" class="tab-label" type="button" role="tab" aria-selected="true" aria-controls="panel-video">视频广告</button>
        <button id="tab-live" class="tab-label" type="button" role="tab" aria-selected="false" aria-controls="panel-live">实况直播</button>
      </div>
      <div class="tab-content">
        <section id="panel-video" class="tab-panel" role="tabpanel" aria-labelledby="tab-video"><h2 id="video-summary">视频方案</h2></section>
        <section id="panel-live" class="tab-panel" role="tabpanel" aria-labelledby="tab-live"><h2 id="live-summary">直播方案</h2></section>
      </div>
    </section>
  </main>
</div>
"""
        assembled, components = assemble_report.assemble_html(self.report_html("", body))

        self.assertIn("tabs", components)
        self.assertIn("toc", components)
        self.assertIn("data-tabs-panel", assembled)
        self.assertEqual(1, assembled.count('data-html-report-runtime="tabs"'))
        self.assertNotIn("panel-video': '视频广告'", assembled)
        self.assertEqual([], self.validate_html(assembled))

        completed = subprocess.run(
            ["node", str(SKILL_DIR / "scripts" / "tests" / "test_tabs_runtime.mjs")],
            text=True,
            capture_output=True,
            check=False,
        )
        self.assertEqual(0, completed.returncode, completed.stdout + completed.stderr)
        self.assertIn("PASS tabs runtime", completed.stdout)

    def test_tabs_validate_each_instance_and_aria_relationship(self) -> None:
        valid = """
<section class="report-tabs" data-tabs>
  <div role="tablist"><button id="tab-good" role="tab" aria-controls="panel-good">正确</button></div>
  <section id="panel-good" role="tabpanel" aria-labelledby="tab-good">内容</section>
</section>
"""
        broken = """
<section class="report-tabs" data-tabs>
  <div role="tablist"><button id="tab-bad" role="tab" aria-controls="missing-panel">错误</button></div>
  <section id="panel-bad" role="tabpanel" aria-labelledby="missing-tab">内容</section>
</section>
"""
        assembled, _ = assemble_report.assemble_html(self.report_html("", valid + broken))

        errors = self.validate_html(assembled)

        self.assertTrue(any("第 2 个标签页" in error and "aria-controls 未指向" in error for error in errors))
        self.assertTrue(any("第 2 个标签页" in error and "aria-labelledby 未指向" in error for error in errors))

    def test_toc_is_auto_assembled_with_runtime(self) -> None:
        body = """
<div class="layout-with-toc">
  <nav class="toc" aria-label="目录">
    <div class="toc-header"><p class="toc-title">目录</p><button class="toc-toggle" type="button" aria-expanded="true" aria-label="收起目录" title="收起目录"><span class="toc-toggle-icon" aria-hidden="true">‹</span></button></div>
    <a href="#summary">摘要</a>
  </nav>
  <main><section id="summary"><h2>摘要</h2><p>正文</p></section></main>
</div>
"""
        assembled, components = assemble_report.assemble_html(self.report_html("", body))

        self.assertIn("toc", components)
        self.assertEqual(1, assembled.count('data-html-report-runtime="toc"'))
        self.assertEqual([], self.validate_html(assembled))

    @staticmethod
    def component_css(*components: str) -> str:
        """读取组件拆分后的真实 CSS，避免测试维护旧路径或复制样式。"""

        return "\n".join(
            (SKILL_DIR / "assets" / "components" / name / "style.css").read_text(encoding="utf-8")
            for name in components
        )

    @staticmethod
    def report_html(css: str, body: str) -> str:
        """构造满足通用页面门禁的最小单文件报告。"""

        return f"""<!doctype html>
<html lang="zh-CN"><head><meta name="viewport" content="width=device-width, initial-scale=1">
<style>{css}</style></head><body><main>{body}</main></body></html>"""

    @staticmethod
    def validate_html(content: str) -> list[str]:
        """通过真实文件入口运行校验，覆盖解析器和各组件门禁的组合行为。"""

        with tempfile.TemporaryDirectory() as temp_dir:
            path = Path(temp_dir) / "report.html"
            path.write_text(content, encoding="utf-8")
            return check_html_report.validate(path)


if __name__ == "__main__":
    unittest.main()
