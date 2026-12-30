#!/usr/bin/env python3
"""mit_proxy.py 纯函数与边界约束单元测试（不触碰真实代理端口、launchd 或设备）。"""

from __future__ import annotations

import re
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

SCRIPT_DIR = Path(__file__).resolve().parents[1]
SKILL_DIR = SCRIPT_DIR.parent
sys.path.insert(0, str(SCRIPT_DIR))

import mit_proxy as mp  # noqa: E402


class MapLocalParsingTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.dir = Path(self.tmp.name)

    def test_query_equals_and_space_in_path(self) -> None:
        target = self.dir / "中文 目录" / "a=b 配置.json"
        target.parent.mkdir(parents=True)
        target.write_text('{"ok": true}', encoding="utf-8")
        spec = f"https://example\\.com/api\\?cmd=100(&|$)$::{target}"
        pattern, path = mp.parse_map_local_spec(spec)
        self.assertEqual(pattern, r"https://example\.com/api\?cmd=100(&|$)$")
        self.assertEqual(path, target.resolve())

    def test_missing_arrow_rejected(self) -> None:
        with self.assertRaises(mp.MitProxyError):
            mp.parse_map_local_spec("https://example.com/api=/tmp/x.json")

    def test_invalid_regex_rejected(self) -> None:
        target = self.dir / "x.json"
        target.write_text("{}", encoding="utf-8")
        with self.assertRaises(mp.MitProxyError):
            mp.parse_map_local_spec(f"[unclosed::{target}")

    def test_missing_file_rejected(self) -> None:
        with self.assertRaises(mp.MitProxyError):
            mp.parse_map_local_spec(f"https://example\\.com::{self.dir / 'missing.json'}")

    def test_separator_fallback_and_format(self) -> None:
        p = self.dir / "normal.json"
        p.write_text("{}", encoding="utf-8")
        self.assertEqual(mp.build_map_local_arg("https://a\\.com/x", p), f"|https://a\\.com/x|{p}")
        self.assertEqual(mp.build_map_local_arg("a|b", p), f"#a|b#{p}")
        p2 = self.dir / "has#hash.json"
        p2.write_text("{}", encoding="utf-8")
        self.assertEqual(mp.build_map_local_arg("a|b", p2), f"~a|b~{p2}")


class ProxyStateLogicTests(unittest.TestCase):
    def test_ensure_ports_refuses_foreign_process(self) -> None:
        with mock.patch.object(mp, "listener_pids", return_value=[43210]), \
             mock.patch.object(mp, "pid_command", return_value="/opt/mitmweb --listen-port 8889"), \
             mock.patch.object(mp, "stop_launchd_and_processes") as stop_mock:
            with self.assertRaises(mp.MitProxyError):
                mp.ensure_ports_free_or_ours([8889], {})
            stop_mock.assert_not_called()

    def test_stop_never_removes_foreign_launchd_label(self) -> None:
        with mock.patch.object(mp, "run_cmd") as run_mock, \
             mock.patch.object(mp, "listener_pids", return_value=[]):
            mp.stop_launchd_and_processes({"label": "com.someone.else"}, ports=[18888])
            run_mock.assert_not_called()

    def test_threshold_and_port_validation(self) -> None:
        self.assertEqual(mp.validate_threshold("64k"), "64k")
        self.assertEqual(mp.validate_threshold("1M"), "1M")
        with self.assertRaises(mp.MitProxyError):
            mp.validate_threshold("abc")
        self.assertEqual(mp.parse_port("8889"), 8889)
        with self.assertRaises(mp.MitProxyError):
            mp.parse_port("0")
        with self.assertRaises(mp.MitProxyError):
            mp.parse_port("70000")

    def test_parse_launchctl_list(self) -> None:
        sample = "1234\t0\tlocal.mit-proxy.p8889\n-\t0\tlocal.mit-proxy.p8890\n999\t0\tcom.user.other\n"
        jobs = mp.parse_launchctl_list_port(sample)
        self.assertEqual(jobs["local.mit-proxy.p8889"], 1234)
        self.assertEqual(jobs["local.mit-proxy.p8890"], -1)
        self.assertNotIn("com.user.other", jobs)

    def test_http_proxy_normalization(self) -> None:
        self.assertEqual(mp.normalize_http_proxy("null\n"), ":0")
        self.assertEqual(mp.normalize_http_proxy(""), ":0")
        self.assertFalse(mp.is_proxy_set(":0"))
        self.assertTrue(mp.is_proxy_set("172.16.0.1:8889\n"))
        self.assertEqual(mp.normalize_http_proxy("172.16.0.1:8889\r\n"), "172.16.0.1:8889")

    def test_restore_only_when_current_still_ours(self) -> None:
        applied = ["172.16.0.10:8889", "127.0.0.1:8889"]
        self.assertTrue(mp.should_restore_phone("127.0.0.1:8889", applied))
        self.assertFalse(mp.should_restore_phone(":0", applied))
        self.assertFalse(mp.should_restore_phone("10.0.0.2:9999", applied))
        self.assertTrue(mp.should_restore_phone("10.0.0.2:9999", applied, force=True))
        self.assertFalse(mp.should_restore_phone("127.0.0.1:8889", []))

    def test_reverse_removal_never_strands_localhost_proxy(self) -> None:
        self.assertFalse(mp.should_remove_reverse("127.0.0.1:8889", 8889, True, False))
        self.assertTrue(mp.should_remove_reverse(":0", 8889, True, True))
        self.assertTrue(mp.should_remove_reverse("172.16.0.10:8889", 8889, True, False))
        self.assertFalse(mp.should_remove_reverse("172.16.0.10:8889", 8889, False, True))


class CommandBuildingTests(unittest.TestCase):
    def test_extract_web_url_ignores_ansi_and_waits_for_content(self) -> None:
        with tempfile.TemporaryDirectory() as d:
            log = Path(d) / "console.log"
            log.write_text("")
            self.assertIsNone(mp.extract_web_url(log))
            log.write_text(
                "\x1b[36m[17:20:25.255] Web server listening at http://127.0.0.1:18082/?token=abc123\x1b[0m\n",
                encoding="utf-8",
            )
            self.assertEqual(mp.extract_web_url(log), "http://127.0.0.1:18082/?token=abc123")

    def test_build_mitmdump_and_mitmweb_args(self) -> None:
        work = Path("/tmp/mit-proxy-test")
        conf = work / "conf"
        rules = [("https://example\\.com/a", Path("/tmp/a.json"))]
        argv = mp.build_mitm_argv(
            binary="/usr/local/bin/mitmdump",
            engine="mitmdump",
            port=18889,
            web_port=18081,
            conf_dir=conf,
            work_dir=work,
            map_rules=rules,
            ignore_patterns=[r"connectivitycheck\.gstatic\.(com|cn)"],
            stream_threshold="64k",
            addon_config_path=work / "addon-config.json",
        )
        self.assertIn(f"confdir={conf}", argv)
        self.assertIn("connection_strategy=lazy", argv)
        self.assertIn("stream_large_bodies=64k", argv)
        self.assertIn("|https://example\\.com/a|/tmp/a.json", argv)
        self.assertIn("-w", argv)
        self.assertNotIn("--web-port", argv)

        argv_web = mp.build_mitm_argv(
            binary="/usr/local/bin/mitmweb",
            engine="mitmweb",
            port=18889,
            web_port=18081,
            conf_dir=conf,
            work_dir=work,
            map_rules=[],
            ignore_patterns=[],
            stream_threshold="64k",
            addon_config_path=work / "addon-config.json",
        )
        self.assertIn("--no-web-open-browser", argv_web)
        self.assertIn("--web-port", argv_web)

    def test_default_os_ignore_patterns_are_compilable(self) -> None:
        for pat in mp.DEFAULT_OS_IGNORE_PATTERNS:
            re.compile(pat)
        self.assertTrue(any(re.search(p, "connectivity.samsung.com.cn:443") for p in mp.DEFAULT_OS_IGNORE_PATTERNS))
        self.assertTrue(any(re.search(p, "connectivitycheck.gstatic.cn") for p in mp.DEFAULT_OS_IGNORE_PATTERNS))


class ZeroBusinessLogicBoundaryTests(unittest.TestCase):
    def test_skill_contains_no_business_markers(self) -> None:
        # 用户硬性约束：mit-proxy 是纯代理 skill，不得混入任何 App/广告业务接口、参数或域名
        forbidden = (
            "afdconf",
            "baidu",
            "cmd=306",
            "cmd\\=306",
            "flow_ad_",
            "flowAd",
            "16584",
            "da_type",
            "da_page",
            "baidu.php",
            "clue_live",
        )
        for path in SKILL_DIR.rglob("*"):
            if not path.is_file() or "__pycache__" in path.parts:
                continue
            if path.name == Path(__file__).name:
                continue
            if path.suffix not in (".py", ".md", ".yaml", ".yml", ".json"):
                continue
            text = path.read_text(encoding="utf-8").lower()
            for marker in forbidden:
                self.assertNotIn(marker.lower(), text, f"{path} 包含业务字符串 {marker!r}")


if __name__ == "__main__":
    unittest.main()
