#!/usr/bin/env python3
"""mit-proxy 代理生命周期与设备代理链路管理脚本（仅标准库，零业务逻辑）。

负责 macOS 上 mitmdump / mitmweb 的启动、重启、停止、状态查询、手机代理接入与安全恢复，
以及通过代理验证 map_local、普通请求和流式大响应。所有业务 mock 文件和 URL 规则由调用方提供。
"""

from __future__ import annotations

import argparse
import hashlib
import http.client
import json
import os
import re
import shlex
import shutil
import signal
import socket
import ssl
import subprocess
import sys
import time
from datetime import datetime
from pathlib import Path
from typing import Any

SCRIPT_DIR = Path(__file__).resolve().parent
ADDON_PATH = SCRIPT_DIR / "flow_export.py"

# Android 系统 captive portal（联网探测）域名。系统探测进程不信任用户安装的 mitmproxy CA，
# 若被解密会把 Wi-Fi 判为 PARTIAL_CONNECTIVITY / 无互联网；默认直接透传，不做 TLS 拦截。
DEFAULT_OS_IGNORE_PATTERNS = [
    r"connectivitycheck\.gstatic\.(com|cn)",
    r"connectivity\.samsung\.com(\.cn)?",
    r"connectivitycheck(-backup)?\.(platform\.)?(hicloud|honor)\.com",
    r"connectivitycheck(-backup)?(\.platform)?\.hihonorcloud\.com",
]

LABEL_PREFIX = "local.mit-proxy.p"
STATE_FILE_NAME = "mit-proxy.json"
PHONE_STATE_FILE_NAME = "phone-state.json"
CA_FILES_TO_COPY = (
    "mitmproxy-ca-cert.pem",
    "mitmproxy-ca-cert.cer",
    "mitmproxy-ca.pem",
    "mitmproxy-ca.p12",
    "mitmproxy-ca-cert.p12",
    "mitmproxy-dhparam.pem",
)


class MitProxyError(RuntimeError):
    """可直接反馈给调用方的预期内错误。"""


def now_text() -> str:
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def read_json(path: Path, default: Any = None) -> Any:
    if not path.is_file():
        return default
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise MitProxyError(f"读取状态文件失败 {path}: {exc}") from exc


def write_json(path: Path, data: Any) -> None:
    """原子写状态文件，避免中断时留下半截 JSON 导致后续 stop 找不到手机原代理。"""
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + f".tmp.{os.getpid()}")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    os.replace(tmp, path)


def run_cmd(
    args: list[str],
    timeout: float = 20.0,
    check: bool = False,
) -> subprocess.CompletedProcess[str]:
    try:
        proc = subprocess.run(
            args,
            capture_output=True,
            text=True,
            timeout=timeout,
            check=False,
        )
    except FileNotFoundError as exc:
        raise MitProxyError(f"找不到命令：{args[0]}") from exc
    except subprocess.TimeoutExpired as exc:
        raise MitProxyError(f"命令执行超时（{timeout:.0f}s）：{args[0]}") from exc
    if check and proc.returncode != 0:
        detail = (proc.stderr or proc.stdout or "").strip()
        raise MitProxyError(f"命令失败（{proc.returncode}）：{' '.join(args)}\n{detail}")
    return proc


# ---------------------------------------------------------------------------
# 纯函数：参数解析、命令拼装、代理地址与恢复判断（供单元测试直接覆盖）
# ---------------------------------------------------------------------------

def parse_map_local_spec(spec: str) -> tuple[str, Path]:
    """把 URL正则::本地文件 拆成 mitmproxy 规则并做静态校验。

    使用 `::` 作为分隔符：不使用 `=`（query 中大量出现）或 `>`/`->`（zsh 双引号内
    `$>`、`$-` 会被当变量展开吃掉）。`::` 对 shell 完全安全，路径可含空格、中文、=` 和 `$`。
    """
    if "::" not in spec:
        raise MitProxyError(
            f"map_local 规则缺少 '::' 分隔符：{spec!r}（正确格式：URL正则::本地文件路径）"
        )
    pattern, raw_path = spec.rsplit("::", 1)
    pattern = pattern.strip()
    raw_path = raw_path.strip()
    if not pattern or not raw_path:
        raise MitProxyError(f"map_local 的 URL 正则或文件路径为空：{spec!r}")
    try:
        re.compile(pattern)
    except re.error as exc:
        raise MitProxyError(f"map_local URL 正则无法编译：{pattern!r}（{exc}）") from exc

    file_path = Path(raw_path).expanduser().resolve()
    if not file_path.is_file():
        raise MitProxyError(f"map_local 本地文件不存在或不是普通文件：{file_path}")
    if not os.access(file_path, os.R_OK):
        raise MitProxyError(f"map_local 本地文件不可读：{file_path}")
    return pattern, file_path


def build_map_local_arg(pattern: str, file_path: Path) -> str:
    """生成 mitmproxy 的 `--map-local` 参数（前导分隔符，末尾不加分隔符）。

    mitmproxy 约定第一个字符是分隔符；优先用 `|`，若正则或路径含 `|` 则依次换用其他字符。
    """
    raw_path = str(file_path)
    for sep in ("|", "#", "~", "!", "%", "@"):
        if sep not in pattern and sep not in raw_path:
            return f"{sep}{pattern}{sep}{raw_path}"
    raise MitProxyError(f"URL 正则和文件路径包含所有候选分隔符，无法构造 map_local：{pattern} -> {raw_path}")


def validate_threshold(value: str) -> str:
    if not re.fullmatch(r"\d+[kKmMgG]?", value.strip()):
        raise MitProxyError(f"stream_large_bodies 阈值格式不正确：{value!r}（示例：64k、1m、512）")
    return value.strip()


def parse_port(value: str) -> int:
    try:
        port = int(value)
    except ValueError as exc:
        raise MitProxyError(f"端口必须是整数：{value!r}") from exc
    if not 1 <= port <= 65535:
        raise MitProxyError(f"端口超出范围 1-65535：{port}")
    return port


def label_for_port(port: int) -> str:
    return f"{LABEL_PREFIX}{port}"


def parse_launchctl_list_port(output: str) -> dict[str, int]:
    """解析 `launchctl list`（无参数）的 `PID\tSTATUS\tLABEL` 输出。"""
    jobs: dict[str, int] = {}
    for line in output.splitlines():
        parts = line.rstrip("\r").split("\t")
        if len(parts) >= 3 and parts[2].startswith(LABEL_PREFIX):
            try:
                jobs[parts[2]] = int(parts[0])
            except ValueError:
                # launchctl 未运行时 PID 列显示 `-`
                jobs[parts[2]] = -1
    return jobs


def normalize_http_proxy(raw: str | None) -> str:
    """把 Android `settings get global http_proxy` 的输出归一化为可比较值。"""
    value = (raw or "").strip()
    if value.lower() in ("", "null"):
        return ":0"
    return value


def is_proxy_set(http_proxy: str) -> bool:
    return normalize_http_proxy(http_proxy) != ":0"


def should_restore_phone(
    current_http_proxy: str,
    applied_http_proxies: list[str],
    force: bool = False,
) -> bool:
    """判断停止代理时是否自动恢复手机原代理。

    只有当前手机代理仍是本实例最后写入的值（或显式 force）才恢复；
    若用户中途手动改过代理（如切到别的工具端口），不擅自覆盖用户设置。
    """
    if not applied_http_proxies:
        return False
    if force:
        return True
    return normalize_http_proxy(current_http_proxy) in {
        normalize_http_proxy(v) for v in applied_http_proxies
    }


def should_remove_reverse(
    current_http_proxy: str,
    reverse_port: int | None,
    added_reverse: bool,
    restored_phone: bool,
) -> bool:
    """只有本实例加的 reverse 且手机已不再指向该 127.0.0.1 端口时才移除。

    若 reverse 没了而手机仍指向 `127.0.0.1:<port>`，手机请求会打到本机自身导致断网，
    所以顺序上必须先把手机代理改离 `127.0.0.1`，再移除 reverse。
    """
    if not added_reverse or not reverse_port:
        return False
    if restored_phone:
        return True
    return normalize_http_proxy(current_http_proxy) != f"127.0.0.1:{reverse_port}"


def build_mitm_argv(
    binary: str,
    engine: str,
    port: int,
    web_port: int,
    conf_dir: Path,
    work_dir: Path,
    map_rules: list[tuple[str, Path]],
    ignore_patterns: list[str],
    stream_threshold: str,
    addon_config_path: Path,
) -> list[str]:
    """按 mitmproxy 12.x CLI 约定拼装启动参数。"""
    flow_file = work_dir / "flows.mitm"
    argv = [
        binary,
        "--listen-host",
        "0.0.0.0",
        "--listen-port",
        str(port),
        "--set",
        f"confdir={conf_dir}",
        # lazy 模式先执行 map_local 等本地拦截，命中后不向上游建连；
        # 默认 eager 会在收到 CONNECT 时先连上游，离线或上游不可达时连 map_local 也会超时
        "--set",
        "connection_strategy=lazy",
    ]
    if stream_threshold:
        argv.extend(["--set", f"stream_large_bodies={stream_threshold}"])
    for pattern in ignore_patterns:
        argv.extend(["--ignore-hosts", pattern])
    for pattern, file_path in map_rules:
        argv.extend(["--map-local", build_map_local_arg(pattern, file_path)])
    argv.extend(["-w", str(flow_file)])
    argv.extend(["-s", str(ADDON_PATH)])
    if engine == "mitmweb":
        argv.extend([
            "--no-web-open-browser",
            "--web-host",
            "127.0.0.1",
            "--web-port",
            str(web_port),
        ])
    return argv


# ---------------------------------------------------------------------------
# 本机进程、端口与 launchd 托管
# ---------------------------------------------------------------------------

def listener_pids(port: int) -> list[int]:
    proc = run_cmd(["lsof", "-nP", f"-iTCP:{port}", "-sTCP:LISTEN", "-t"], timeout=5)
    pids: list[int] = []
    for line in proc.stdout.splitlines():
        line = line.strip()
        if line.isdigit():
            pids.append(int(line))
    return sorted(set(pids))


def port_is_free(port: int) -> bool:
    if listener_pids(port):
        return False
    # 双保险：lsof 不存在或无输出时，用 bind 实测端口是否可绑定
    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    try:
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 0)
        sock.bind(("127.0.0.1", port))
        return True
    except OSError:
        return False
    finally:
        sock.close()


def pid_command(pid: int) -> str:
    proc = run_cmd(["ps", "-p", str(pid), "-o", "command="], timeout=5)
    return proc.stdout.strip()


def ensure_ports_free_or_ours(ports: list[int], state: dict[str, Any] | None) -> None:
    """检查端口未被外来进程占用；本实例旧端口上的自有 mitmproxy 残留先清理掉。"""
    old_port = int(state.get("port") or 0) if state else 0
    old_web_port = int(state.get("web_port") or 0) if state else 0
    for port in ports:
        pids = listener_pids(port)
        if not pids:
            continue
        # 仅当端口就是本实例上次监听的端口（或 mitmweb 面板端口）时才允许按自有残留处理
        if port in (old_port, old_web_port) and old_port:
            allowed_pids = {state.get("pid"), state.get("wrapper_pid")}
            foreign = []
            for pid in pids:
                cmd = pid_command(pid)
                if not (pid in allowed_pids and ("mitmdump" in cmd or "mitmweb" in cmd)):
                    foreign.append(f"{pid} ({cmd[:160]})")
            if not foreign:
                stop_launchd_and_processes(state, ports=[port])
                continue
        else:
            foreign = [f"{pid} ({pid_command(pid)[:160]})" for pid in pids]
        raise MitProxyError(
            f"端口 {port} 被非本实例进程占用，拒绝自动结束它：{'; '.join(foreign)}。"
            f"请换 --port，或由你确认后手动处理。"
        )


def stop_launchd_and_processes(state: dict[str, Any], ports: list[int]) -> None:
    label = str(state.get("label") or "")
    # 硬性标签白名单：只允许移除本脚本管理的 local.mit-proxy.* 任务
    if label.startswith(LABEL_PREFIX):
        run_cmd(["launchctl", "remove", label], timeout=10)
    deadline = time.monotonic() + 5
    while time.monotonic() < deadline:
        if not any(listener_pids(p) for p in ports):
            return
        time.sleep(0.2)

    # launchctl remove 已发出但进程仍驻留时，仅对确认为 mitmproxy 的残留 PID 发 SIGTERM
    for port in ports:
        for pid in listener_pids(port):
            cmd = pid_command(pid)
            if "mitmdump" in cmd or "mitmweb" in cmd:
                try:
                    os.kill(pid, signal.SIGTERM)
                except ProcessLookupError:
                    pass
    deadline = time.monotonic() + 5
    while time.monotonic() < deadline:
        if not any(listener_pids(p) for p in ports):
            return
        time.sleep(0.2)


def prepare_conf_dir(work_dir: Path, reuse_ca_from: Path) -> Path:
    """准备隔离的 confdir，同时复用已有受信任 CA，避免手机重新安装证书。

    - 不写 `~/.mitmproxy/config.yaml`；
    - 若 confdir 已有 CA 文件则保持不动，保证多次重启证书不变；
    - 首次启动优先复制 `--reuse-ca-from`（默认 ~/.mitmproxy）里的 CA，而不是生成新 CA。
    """
    conf_dir = work_dir / "conf"
    conf_dir.mkdir(parents=True, exist_ok=True)
    target_ca = conf_dir / "mitmproxy-ca-cert.pem"
    source_ca = reuse_ca_from.expanduser().resolve() / "mitmproxy-ca-cert.pem"
    if not target_ca.exists() and source_ca.is_file():
        src_dir = source_ca.parent
        for name in CA_FILES_TO_COPY:
            src = src_dir / name
            dst = conf_dir / name
            if src.is_file() and not dst.exists():
                shutil.copy2(src, dst)
    return conf_dir


def write_addon_config(work_dir: Path, save_body_patterns: list[str]) -> Path:
    for pat in save_body_patterns:
        try:
            re.compile(pat)
        except re.error as exc:
            raise MitProxyError(f"--save-body 正则无效：{pat!r}（{exc}）") from exc
    body_dir = work_dir / "bodies"
    body_dir.mkdir(parents=True, exist_ok=True)
    config_path = work_dir / "addon-config.json"
    write_json(
        config_path,
        {
            "index_file": str(work_dir / "flows.jsonl"),
            "body_dir": str(body_dir),
            "save_body_patterns": save_body_patterns,
        },
    )
    return config_path


def extract_web_url(console_log: Path) -> str | None:
    pattern = re.compile(r"https?://127\.0\.0\.1:\d+/\?token=[0-9a-f]+")
    if not console_log.is_file():
        return None
    text = re.sub(r"\x1b\[[0-9;]*m", "", console_log.read_text(encoding="utf-8", errors="replace"))
    match = pattern.search(text)
    if match:
        return match.group(0)
    return None


def tail_text(path: Path, lines: int = 25) -> str:
    if not path.is_file():
        return ""
    content = path.read_text(encoding="utf-8", errors="replace").splitlines()
    return "\n".join(content[-lines:])


# ---------------------------------------------------------------------------
# Android 设备与代理链路
# ---------------------------------------------------------------------------

def adb_bin() -> str:
    path = shutil.which("adb")
    if not path:
        raise MitProxyError("未找到 adb，无法配置 Android 设备代理；请安装 platform-tools 或用 --phone-mode none")
    return path


def resolve_device(serial: str | None) -> str:
    adb = adb_bin()
    if serial:
        proc = run_cmd([adb, "-s", serial, "get-state"], timeout=10)
        if proc.returncode != 0 or "device" not in proc.stdout:
            raise MitProxyError(f"设备 {serial} 不在线或未授权：{(proc.stderr or proc.stdout).strip()}")
        return serial
    proc = run_cmd([adb, "devices"], timeout=10, check=True)
    online = []
    for line in proc.stdout.splitlines()[1:]:
        parts = line.strip().split()
        if len(parts) >= 2 and parts[1] == "device":
            online.append(parts[0])
    if len(online) != 1:
        raise MitProxyError(
            f"当前在线 Android 设备数为 {len(online)}（{', '.join(online) or '无'}），请用 --device 明确指定 serial"
        )
    return online[0]


def adb_shell(
    serial: str,
    command: str,
    timeout: float = 15.0,
    check: bool = False,
) -> subprocess.CompletedProcess[str]:
    return run_cmd([adb_bin(), "-s", serial, "shell", command], timeout=timeout, check=check)


def get_phone_http_proxy(serial: str) -> str:
    proc = adb_shell(serial, "settings get global http_proxy")
    return normalize_http_proxy(proc.stdout)


def set_phone_http_proxy(serial: str, value: str) -> None:
    adb_shell(serial, f"settings put global http_proxy {value}", check=True)
    # settings put 立即写入，但少数设备有极短异步延迟，轮询确认读回一致再返回
    deadline = time.monotonic() + 5
    while time.monotonic() < deadline:
        if get_phone_http_proxy(serial) == normalize_http_proxy(value):
            return
        time.sleep(0.2)
    raise MitProxyError(f"设置手机代理为 {value} 后读回不一致（当前 {get_phone_http_proxy(serial)}）")


def list_phone_reverses(serial: str) -> list[str]:
    proc = adb_shell(serial, "reverse --list")
    return [line.strip() for line in proc.stdout.splitlines() if line.strip()]


def has_phone_reverse(serial: str, port: int) -> bool:
    target = f"tcp:{port}"
    for line in list_phone_reverses(serial):
        parts = line.split()
        if len(parts) >= 2 and parts[0] == target and parts[1] == target:
            return True
    return False


def mac_lan_ipv4(explicit_ip: str | None) -> str:
    if explicit_ip:
        return explicit_ip
    for iface in ("en0", "en1"):
        proc = run_cmd(["ipconfig", "getifaddr", iface], timeout=5)
        ip = proc.stdout.strip()
        if proc.returncode == 0 and ip and ":" not in ip:
            return ip
    # 兜底：UDP connect 不发数据包，只让内核选出默认路由出口网卡 IP
    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        sock.connect(("192.0.2.1", 80))
        return sock.getsockname()[0]
    except OSError as exc:
        raise MitProxyError("无法获取 Mac 局域网 IPv4，请用 --host-ip 指定") from exc
    finally:
        sock.close()


def phone_can_reach_proxy(serial: str, host: str, port: int, timeout: float = 8.0) -> tuple[bool, str]:
    """从手机侧真实探测到代理端口的连通性，避免把手机指向不可达地址导致全网断网。"""
    proxy_url = f"http://{host}:{port}"
    probe_url = "http://connectivitycheck.gstatic.com/generate_204"
    curl_cmd = (
        f"curl --noproxy '' -sS -o /dev/null -w '%{{http_code}}' --max-time {int(timeout)} "
        f"-x {proxy_url} {probe_url} 2>&1"
    )
    proc = adb_shell(serial, curl_cmd, timeout=timeout + 5)
    code = proc.stdout.strip().splitlines()[-1] if proc.stdout.strip() else ""
    if proc.returncode == 0 and code.isdigit() and 100 <= int(code) < 600:
        return True, f"手机 curl 经 {proxy_url} 返回 HTTP {code}"

    # 部分精简 ROM 没有 curl，退回 nc 端口检查
    nc_proc = adb_shell(serial, f"toybox nc -z -w 3 {host} {port} ; echo EXIT:$?", timeout=10)
    match = re.search(r"EXIT:(\d+)", nc_proc.stdout)
    if match and match.group(1) == "0":
        return True, f"手机 nc 检查 {host}:{port} 端口可达"
    detail = (proc.stdout or proc.stderr or "").strip()[-200:]
    return False, f"手机无法经 {proxy_url} 访问探测地址（curl 输出 {detail or code or '空'}）"


def load_phone_state(work_dir: Path) -> dict[str, Any]:
    return read_json(work_dir / PHONE_STATE_FILE_NAME, {}) or {}


def save_phone_state(work_dir: Path, phone_state: dict[str, Any]) -> None:
    write_json(work_dir / PHONE_STATE_FILE_NAME, phone_state)


def record_applied_proxy(phone_state: dict[str, Any], applied: str) -> None:
    applied_list = phone_state.setdefault("applied_http_proxies", [])
    norm = normalize_http_proxy(applied)
    if norm not in [normalize_http_proxy(v) for v in applied_list]:
        applied_list.append(norm)
    phone_state["last_applied_http_proxy"] = norm


def apply_phone_mode(
    work_dir: Path,
    port: int,
    mode: str,
    serial: str | None,
    host_ip: str | None,
) -> dict[str, Any]:
    serial = resolve_device(serial)
    phone_state = load_phone_state(work_dir)
    if not phone_state.get("device_serial"):
        # 只在第一次接管手机代理时记录原值；后续 restart / 重新接入不覆盖最初原值
        phone_state["original_http_proxy"] = get_phone_http_proxy(serial)
    phone_state["device_serial"] = serial
    phone_state["managed"] = True

    chosen_mode = mode
    if mode in ("wifi", "auto"):
        mac_ip = mac_lan_ipv4(host_ip)
        ok, detail = phone_can_reach_proxy(serial, mac_ip, port)
        if ok:
            # 先确保手机代理从旧地址切到可用的新地址，再清理旧 reverse，避免中间黑窗
            target = f"{mac_ip}:{port}"
            set_phone_http_proxy(serial, target)
            record_applied_proxy(phone_state, target)
            old_reverse_port = phone_state.get("reverse_port")
            if phone_state.get("added_reverse") and should_remove_reverse(
                get_phone_http_proxy(serial), old_reverse_port, True, False
            ):
                adb_shell(serial, f"reverse --remove tcp:{old_reverse_port}")
                phone_state["added_reverse"] = False
            phone_state["last_mode"] = "wifi"
            phone_state["updated_at"] = now_text()
            save_phone_state(work_dir, phone_state)
            return {
                "serial": serial,
                "mode": "wifi",
                "phone_http_proxy": target,
                "detail": detail,
            }
        if mode == "wifi":
            raise MitProxyError(
                f"手机经 Wi-Fi 无法连通 Mac {mac_ip}:{port}，未修改手机代理设置。{detail}。"
                f"可检查跨网段路由后重试，或改用 --mode reverse（USB 转发）"
            )
        print(f"[mit-proxy] Wi-Fi 直连不可用，auto 模式回退到 USB reverse：{detail}", file=sys.stderr)
        chosen_mode = "reverse"

    if chosen_mode == "reverse":
        adb_shell(serial, f"reverse tcp:{port} tcp:{port}")
        if not has_phone_reverse(serial, port):
            raise MitProxyError(f"执行 adb reverse tcp:{port} 后 reverse --list 未出现对应条目")
        target = f"127.0.0.1:{port}"
        set_phone_http_proxy(serial, target)
        phone_state["added_reverse"] = True
        phone_state["reverse_port"] = port
        phone_state["last_mode"] = "reverse"
        record_applied_proxy(phone_state, target)
        phone_state["updated_at"] = now_text()
        save_phone_state(work_dir, phone_state)
        return {
            "serial": serial,
            "mode": "reverse",
            "phone_http_proxy": target,
            "detail": "已建立 adb reverse（依赖 USB/adb 连接，USB 重连后需重新接入）",
        }

    raise MitProxyError(f"不支持的 phone 模式：{mode}")


def restore_phone_if_managed(work_dir: Path, force: bool = False) -> dict[str, Any]:
    phone_state = load_phone_state(work_dir)
    serial = phone_state.get("device_serial")
    applied = phone_state.get("applied_http_proxies") or []
    if not phone_state.get("managed") or not serial or not applied:
        return {"restored": False, "reason": "本实例未接管过手机代理"}

    check = run_cmd([adb_bin(), "-s", serial, "get-state"], timeout=8)
    if check.returncode != 0 or "device" not in check.stdout:
        return {
            "restored": False,
            "warning": (
                f"手机 {serial} 当前未通过 adb 连接，无法自动恢复代理！若手机代理仍指向代理端口会无网；"
                f"请在手机 WLAN 设置中关闭手动代理，或重连 USB 后执行："
                f"adb -s {serial} shell settings put global http_proxy "
                f"{phone_state.get('original_http_proxy') or ':0'}"
            ),
        }

    current = get_phone_http_proxy(serial)
    restored = False
    if should_restore_phone(current, applied, force=force):
        original = normalize_http_proxy(phone_state.get("original_http_proxy"))
        # 若 original 也是我们自己写过的值（例如连续两次 start 没 stop），退回无代理 :0，避免自指死循环
        if original in {normalize_http_proxy(v) for v in applied}:
            original = ":0"
        set_phone_http_proxy(serial, original)
        current = get_phone_http_proxy(serial)
        restored = True

    reverse_port = phone_state.get("reverse_port")
    if should_remove_reverse(current, reverse_port, bool(phone_state.get("added_reverse")), restored):
        adb_shell(serial, f"reverse --remove tcp:{reverse_port}")
        phone_state["added_reverse"] = False

    phone_state["managed"] = False
    phone_state["last_restored_at"] = now_text()
    save_phone_state(work_dir, phone_state)
    result: dict[str, Any] = {
        "restored": restored,
        "phone_http_proxy_now": current,
    }
    if not restored:
        result["note"] = (
            f"手机当前代理 {current} 不是本实例写入值，已保持不动（如需彻底恢复原始无代理可手动设为 :0）"
        )
    return result


# ---------------------------------------------------------------------------
# 子命令实现
# ---------------------------------------------------------------------------

def resolve_work_dir(raw: str | None) -> Path:
    path = Path(raw or "./.mit-proxy").expanduser().resolve()
    path.mkdir(parents=True, exist_ok=True)
    return path


def load_state(work_dir: Path, required: bool = True) -> dict[str, Any]:
    state = read_json(work_dir / STATE_FILE_NAME)
    if state is None and required:
        raise MitProxyError(f"{work_dir} 下没有找到 {STATE_FILE_NAME}，请确认 --work-dir 或先 start")
    return state or {}


def save_state(work_dir: Path, state: dict[str, Any]) -> None:
    write_json(work_dir / STATE_FILE_NAME, state)


def collect_map_rules(specs: list[str]) -> list[tuple[str, Path]]:
    rules = [parse_map_local_spec(spec) for spec in specs]
    return rules


def start_proxy(args: argparse.Namespace, restarting: bool = False) -> dict[str, Any]:
    work_dir = resolve_work_dir(args.work_dir)
    old_state = load_state(work_dir, required=False) if restarting else read_json(
        work_dir / STATE_FILE_NAME, {}
    )

    port = parse_port(str(args.port)) if args.port is not None else int(old_state.get("port") or 8889)
    engine = args.engine or old_state.get("engine") or "mitmdump"
    if engine not in ("mitmdump", "mitmweb"):
        raise MitProxyError(f"--engine 只能是 mitmdump 或 mitmweb：{engine}")
    web_port = (
        parse_port(str(args.web_port))
        if args.web_port is not None
        else int(old_state.get("web_port") or 8081)
    )
    binary = shutil.which(engine)
    if not binary:
        raise MitProxyError(f"未找到 {engine} 可执行文件；请自行安装 mitmproxy，本脚本不自动修改系统环境")

    # map_local 与流式配置：restart 时未显式传参则沿用上次配置
    if args.map_local is not None:
        map_rules = collect_map_rules(args.map_local)
    elif old_state.get("map_local"):
        map_rules = [(m["pattern"], Path(m["file"])) for m in old_state["map_local"]]
    else:
        map_rules = []

    if args.save_body is not None:
        save_body_patterns = list(args.save_body)
    else:
        save_body_patterns = list(old_state.get("save_body_patterns") or [])

    stream_threshold = (
        validate_threshold(args.stream_threshold)
        if args.stream_threshold is not None
        else validate_threshold(old_state.get("stream_threshold") or "64k")
    )

    custom_ignores = (
        list(args.ignore_host)
        if args.ignore_host is not None
        else list(old_state.get("custom_ignore_hosts") or [])
    )
    for pat in custom_ignores:
        try:
            re.compile(pat)
        except re.error as exc:
            raise MitProxyError(f"--ignore-host 正则无效：{pat!r}（{exc}）") from exc
    ignore_patterns = custom_ignores + ([] if args.no_default_ignore_hosts else DEFAULT_OS_IGNORE_PATTERNS)

    ports_to_check = [port]
    if engine == "mitmweb":
        if web_port == port:
            raise MitProxyError("mitmweb 的 --port 与 --web-port 不能相同")
        ports_to_check.append(web_port)

    # 若已有本实例在跑，先校验端口归属并清理本实例进程（不触碰非本实例占用者，也不改手机代理）
    ensure_ports_free_or_ours(ports_to_check, old_state)
    if old_state.get("label"):
        old_ports = [int(old_state.get("port") or port)]
        if old_state.get("web_port"):
            old_ports.append(int(old_state["web_port"]))
        stop_launchd_and_processes(old_state, old_ports)

    conf_dir = prepare_conf_dir(work_dir, Path(args.reuse_ca_from or str(Path.home() / ".mitmproxy")))
    addon_config = write_addon_config(work_dir, save_body_patterns)
    console_log = work_dir / f"mitm-console-{datetime.now().strftime('%Y%m%d-%H%M%S')}.log"
    label = label_for_port(port)

    mitm_argv = build_mitm_argv(
        binary=binary,
        engine=engine,
        port=port,
        web_port=web_port,
        conf_dir=conf_dir,
        work_dir=work_dir,
        map_rules=map_rules,
        ignore_patterns=ignore_patterns,
        stream_threshold=stream_threshold,
        addon_config_path=addon_config,
    )
    # 用 launchctl 托管而不是 shell 后台 &，保证父终端或自动化 exec 会话退出后代理继续存活。
    # 外面套 /usr/bin/script -qF 的原因：launchctl 直接 -o/-e 到文件时内部管道块缓冲，运行中读不到日志；
    # PTY + script -F 让 mitmproxy 行缓冲输出并每次写入立即落盘，启动横幅里的 token URL 才能实时读到。
    submit_argv = [
        "launchctl",
        "submit",
        "-l",
        label,
        "-o",
        "/dev/null",
        "-e",
        "/dev/null",
        "--",
        "/usr/bin/script",
        "-qF",
        str(console_log),
        "/usr/bin/env",
        "PYTHONUNBUFFERED=1",
        f"MIT_PROXY_ADDON_CONFIG={addon_config}",
    ] + mitm_argv

    run_cmd(submit_argv, timeout=15, check=True)

    deadline = time.monotonic() + 15
    actual_pids: list[int] = []
    while time.monotonic() < deadline:
        actual_pids = listener_pids(port)
        if actual_pids and (engine != "mitmweb" or listener_pids(web_port)):
            break
        time.sleep(0.2)

    if not actual_pids:
        # 启动失败时清理 launchd 残留，不留半个托管任务
        stop_launchd_and_processes({"label": label}, ports_to_check)
        raise MitProxyError(
            f"{engine} 启动后 15 秒内未监听端口 {port}。\n"
            f"--- 控制台日志末尾 ---\n{tail_text(console_log)}"
        )

    jobs = parse_launchctl_list_port(run_cmd(["launchctl", "list"], timeout=5).stdout)
    listener_pid = actual_pids[0]
    web_url = None
    if engine == "mitmweb":
        # Web 端口开始监听比打印 token URL 早几毫秒，短暂轮询确保拿到可点开的带 token 地址
        web_deadline = time.monotonic() + 3
        while time.monotonic() < web_deadline:
            web_url = extract_web_url(console_log)
            if web_url:
                break
            time.sleep(0.1)
    state = {
        "schema": 1,
        "work_dir": str(work_dir),
        "engine": engine,
        "binary": binary,
        "port": port,
        "web_port": web_port if engine == "mitmweb" else None,
        "web_url": web_url,
        "label": label,
        "wrapper_pid": jobs.get(label, -1),
        "pid": listener_pid,
        "conf_dir": str(conf_dir),
        "flow_file": str(work_dir / "flows.mitm"),
        "flows_index": str(work_dir / "flows.jsonl"),
        "log_file": str(console_log),
        "stream_threshold": stream_threshold,
        "map_local": [{"pattern": p, "file": str(f)} for p, f in map_rules],
        "custom_ignore_hosts": custom_ignores,
        "default_ignore_hosts": ([] if args.no_default_ignore_hosts else DEFAULT_OS_IGNORE_PATTERNS),
        "ignore_hosts": ignore_patterns,
        "save_body_patterns": save_body_patterns,
        "started_at": now_text(),
        "stopped_at": None,
    }
    save_state(work_dir, state)

    phone_result = None
    if args.phone_mode and args.phone_mode != "none":
        phone_result = apply_phone_mode(
            work_dir=work_dir,
            port=port,
            mode=args.phone_mode,
            serial=args.device,
            host_ip=args.host_ip,
        )

    summary: dict[str, Any] = {
        "ok": True,
        "pid": listener_pid,
        "engine": engine,
        "listen": f"0.0.0.0:{port}",
        "web_url": state["web_url"],
        "work_dir": str(work_dir),
        "map_local": state["map_local"],
        "stream_large_bodies": stream_threshold,
        "ca_file": str(conf_dir / "mitmproxy-ca-cert.pem"),
        "flows_index": state["flows_index"],
        "flow_file": state["flow_file"],
        "phone": phone_result,
    }
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    return state


def stop_proxy(args: argparse.Namespace) -> dict[str, Any]:
    work_dir = resolve_work_dir(args.work_dir)
    state = load_state(work_dir, required=False)
    port = parse_port(str(args.port)) if args.port is not None else int(state.get("port") or 8889)
    web_port = int(state.get("web_port") or 0)

    # 安全顺序铁律：先恢复手机代理，再停 Mac 上的代理进程
    phone_result: dict[str, Any]
    if args.no_restore_phone:
        phone_result = {"restored": False, "reason": "指定了 --no-restore-phone"}
    else:
        phone_result = restore_phone_if_managed(work_dir, force=args.force_restore_phone)

    label = state.get("label") or label_for_port(port)
    stop_state = dict(state)
    stop_state["label"] = label
    ports = [port]
    if web_port and web_port != port:
        ports.append(web_port)
    stop_launchd_and_processes(stop_state, ports)

    remaining = {p: listener_pids(p) for p in ports if listener_pids(p)}
    if state:
        state["stopped_at"] = now_text()
        save_state(work_dir, state)

    result = {
        "ok": not remaining,
        "ports_closed": not remaining,
        "remaining_listeners": remaining,
        "phone": phone_result,
        "artifacts_kept_in": str(work_dir),
    }
    print(json.dumps(result, ensure_ascii=False, indent=2))
    if remaining:
        raise MitProxyError(f"以下端口仍有监听进程未退出：{remaining}，请检查是否被其他进程占用")
    return result


def status_proxy(args: argparse.Namespace) -> dict[str, Any]:
    work_dir = resolve_work_dir(args.work_dir)
    state = load_state(work_dir, required=False)
    port = parse_port(str(args.port)) if args.port is not None else int(state.get("port") or 8889)
    pids = listener_pids(port)
    phone_state = load_phone_state(work_dir)
    phone_info: dict[str, Any] = {
        "tracked_device": phone_state.get("device_serial"),
        "original_http_proxy": phone_state.get("original_http_proxy"),
        "last_applied_http_proxy": phone_state.get("last_applied_http_proxy"),
    }
    serial = phone_state.get("device_serial")
    if serial:
        probe = run_cmd([adb_bin(), "-s", serial, "get-state"], timeout=6)
        phone_info["connected"] = probe.returncode == 0 and "device" in probe.stdout
        if phone_info["connected"]:
            phone_info["http_proxy_now"] = get_phone_http_proxy(serial)
            phone_info["reverse"] = list_phone_reverses(serial)

    result = {
        "work_dir": str(work_dir),
        "port": port,
        "listening_pids": pids,
        "process_commands": {str(pid): pid_command(pid) for pid in pids},
        "state": state or None,
        "phone": phone_info,
    }
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return result


def connect_phone(args: argparse.Namespace) -> dict[str, Any]:
    work_dir = resolve_work_dir(args.work_dir)
    state = load_state(work_dir, required=False)
    port = parse_port(str(args.port)) if args.port is not None else int(state.get("port") or 8889)
    result = apply_phone_mode(
        work_dir=work_dir,
        port=port,
        mode=args.mode,
        serial=args.device,
        host_ip=args.host_ip,
    )
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return result


# ---------------------------------------------------------------------------
# 验证：map_local 命中一致性、普通请求、流式传输首字节
# ---------------------------------------------------------------------------

def find_map_file_for_url(state: dict[str, Any], url: str) -> Path | None:
    for rule in state.get("map_local") or []:
        if re.search(rule["pattern"], url):
            return Path(rule["file"])
    return None


def mac_fetch_via_proxy(
    port: int,
    conf_dir: Path,
    url: str,
    timeout: float,
    read_limit: int,
) -> tuple[int, bytes]:
    """通过本机代理读取响应，强制不触发系统 NO_PROXY / proxy_bypass。

    urllib 和 curl 默认都会绕过 `127.0.0.1`、`localhost`、`.local` 等地址；若被绕过，
    请求会直连目标，造成“响应看起来正常但代理 flow 为 0、map_local 未命中”的假结果。
    """
    from urllib.parse import urlsplit

    parsed = urlsplit(url)
    scheme = parsed.scheme.lower()
    if scheme not in ("http", "https") or not parsed.hostname:
        raise MitProxyError(f"仅支持 http/https URL 验证：{url!r}")

    target_host = parsed.hostname
    target_port = parsed.port or (443 if scheme == "https" else 80)
    path_query = parsed.path or "/"
    if parsed.query:
        path_query += "?" + parsed.query

    ca_pem = conf_dir / "mitmproxy-ca-cert.pem"
    ssl_ctx = ssl.create_default_context(cafile=str(ca_pem) if ca_pem.is_file() else None)
    if scheme == "http":
        conn = http.client.HTTPConnection("127.0.0.1", port, timeout=timeout)
        request_target = url
        headers = {"Host": f"{target_host}:{target_port}", "User-Agent": "mit-proxy-verify/1.0", "Connection": "close"}
    else:
        conn = http.client.HTTPSConnection("127.0.0.1", port, timeout=timeout, context=ssl_ctx)
        conn.set_tunnel(target_host, target_port)
        request_target = path_query
        headers = {"Host": target_host, "User-Agent": "mit-proxy-verify/1.0", "Connection": "close"}

    try:
        conn.request("GET", request_target, headers=headers)
        resp = conn.getresponse()
        status = int(resp.status)
        chunks: list[bytes] = []
        total = 0
        while total < read_limit:
            part = resp.read(min(16384, read_limit - total))
            if not part:
                break
            chunks.append(part)
            total += len(part)
            # 普通探测/流式探测只需首批字节，拿到即关闭连接，避免长流一直读取
            if read_limit <= 65536:
                break
        return status, b"".join(chunks)
    finally:
        conn.close()


def phone_curl_download_hash(
    serial: str,
    phone_proxy: str,
    url: str,
    timeout: float,
) -> str:
    # 从手机真实 curl 下载完整响应体并计算 sha256（toybox sha256sum 或 sha256sum），不留临时文件
    proxy_args = f"-x {shlex.quote('http://' + phone_proxy)} " if is_proxy_set(phone_proxy) else ""
    quoted_url = shlex.quote(url)
    cmd = f"curl --noproxy '' -sS -k --max-time {int(timeout)} {proxy_args}{quoted_url} | (toybox sha256sum 2>/dev/null || sha256sum)"
    proc = adb_shell(serial, cmd, timeout=timeout + 10)
    digest = (proc.stdout or "").strip().split()[0] if proc.stdout.strip() else ""
    if not re.fullmatch(r"[0-9a-fA-F]{64}", digest):
        raise MitProxyError(f"手机下载 {url} 未得到合法 SHA-256：{proc.stdout!r} {proc.stderr!r}")
    return digest.lower()


def verify_proxy(args: argparse.Namespace) -> dict[str, Any]:
    work_dir = resolve_work_dir(args.work_dir)
    state = load_state(work_dir, required=False)
    port = parse_port(str(args.port)) if args.port is not None else int(state.get("port") or 8889)
    conf_dir = Path(state.get("conf_dir") or (work_dir / "conf"))
    timeout = float(args.timeout)

    from_phone = bool(args.from_phone)
    serial = resolve_device(args.device) if from_phone or args.device else None
    phone_proxy = get_phone_http_proxy(serial) if from_phone and serial else ":0"
    if from_phone and not is_proxy_set(phone_proxy):
        print(f"[mit-proxy] 警告：手机 {serial} 当前全局 http_proxy 为关闭状态（{phone_proxy}），将从手机直连目标地址", file=sys.stderr)

    checks: list[dict[str, Any]] = []
    failures: list[str] = []

    # 1. map_local 严格校验：响应字节哈希必须与本地文件一致
    for url in args.expect_map or []:
        mapped_file = find_map_file_for_url(state, url)
        if mapped_file is None:
            failures.append(f"URL 未匹配任何已记录的 map_local 规则：{url}")
            continue
        expected_sha = hashlib.sha256(mapped_file.read_bytes()).hexdigest()
        start = time.monotonic()
        try:
            if from_phone:
                actual_sha = phone_curl_download_hash(serial, phone_proxy, url, timeout)
                status = 200 if actual_sha == expected_sha else -1
            else:
                status, body = mac_fetch_via_proxy(port, conf_dir, url, timeout, read_limit=32 * 1024 * 1024)
                actual_sha = hashlib.sha256(body).hexdigest()
            ok = status == 200 and actual_sha == expected_sha
            elapsed = round(time.monotonic() - start, 3)
            item = {
                "type": "expect-map",
                "url": url,
                "ok": ok,
                "status": status,
                "expected_sha256": expected_sha,
                "actual_sha256": actual_sha,
                "mapped_file": str(mapped_file),
                "from": f"phone({serial})" if from_phone else "mac",
                "seconds": elapsed,
            }
        except Exception as exc:  # noqa: BLE001 - 统一转成检查结果，不中断其他探测项
            ok = False
            item = {"type": "expect-map", "url": url, "ok": False, "error": str(exc)}
        checks.append(item)
        if not ok:
            failures.append(f"map_local 未按预期命中：{url}")

    # 2. 普通 URL 可达性检查
    for url in args.url or []:
        start = time.monotonic()
        try:
            if from_phone and serial:
                proxy_args = f"-x {shlex.quote('http://' + phone_proxy)} " if is_proxy_set(phone_proxy) else ""
                cmd = f"curl --noproxy '' -sS -k -o /dev/null --max-time {int(timeout)} {proxy_args}-w '%{{http_code}}' {shlex.quote(url)}"
                proc = adb_shell(serial, cmd, timeout=timeout + 5)
                status = int(proc.stdout.strip().splitlines()[-1] or 0) if proc.stdout.strip() else 0
            else:
                status, _ = mac_fetch_via_proxy(port, conf_dir, url, timeout, read_limit=65536)
            ok = status > 0
            item = {
                "type": "url",
                "url": url,
                "ok": ok,
                "status": status,
                "seconds": round(time.monotonic() - start, 3),
                "from": f"phone({serial})" if from_phone else "mac",
            }
        except Exception as exc:  # noqa: BLE001
            ok = False
            item = {"type": "url", "url": url, "ok": False, "error": str(exc)}
        checks.append(item)
        if not ok:
            failures.append(f"URL 经代理访问失败：{url}")

    # 3. 流式大响应检查：要求超时时间内首块字节到达客户端（防 FLV 被整包缓冲卡死）
    for url in args.stream_check or []:
        start = time.monotonic()
        try:
            if from_phone and serial:
                proxy_args = f"-x {shlex.quote('http://' + phone_proxy)} " if is_proxy_set(phone_proxy) else ""
                # head -c 拿到首批字节即关闭管道，curl 随后被 SIGPIPE 结束，不会一直下载长流
                cmd = f"curl --noproxy '' -sS -k {proxy_args}{shlex.quote(url)} 2>/dev/null | head -c 16384 | wc -c"
                proc = subprocess.run(
                    [adb_bin(), "-s", serial, "shell", cmd],
                    capture_output=True,
                    text=True,
                    timeout=timeout + 5,
                    check=False,
                )
                got_bytes = int(proc.stdout.strip() or 0)
            else:
                _, chunk = mac_fetch_via_proxy(port, conf_dir, url, timeout, read_limit=16384)
                got_bytes = len(chunk)
            elapsed = round(time.monotonic() - start, 3)
            ok = got_bytes > 0 and elapsed <= timeout + 1.0
            item = {
                "type": "stream-check",
                "url": url,
                "ok": ok,
                "bytes_received": got_bytes,
                "seconds": elapsed,
                "from": f"phone({serial})" if from_phone else "mac",
            }
        except Exception as exc:  # noqa: BLE001
            ok = False
            item = {
                "type": "stream-check",
                "url": url,
                "ok": False,
                "seconds": round(time.monotonic() - start, 3),
                "error": str(exc),
            }
        checks.append(item)
        if not ok:
            failures.append(f"流式响应未在超时时间内返回数据（疑似整包缓冲）：{url}")

    result = {
        "ok": not failures and bool(checks),
        "port": port,
        "from_phone": from_phone,
        "phone_proxy_used": phone_proxy if from_phone else None,
        "checks": checks,
        "failures": failures,
    }
    if not checks:
        result["hint"] = "至少传一个检查项：--expect-map URL、--url URL 或 --stream-check URL"
    print(json.dumps(result, ensure_ascii=False, indent=2))
    if not result["ok"]:
        raise MitProxyError("部分验证项未通过，详见上方 JSON")
    return result


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="mit_proxy.py",
        description="纯 mitmproxy 代理与设备代理链路管理（不含业务 mock 逻辑）",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    def add_common(p: argparse.ArgumentParser) -> None:
        p.add_argument("--work-dir", help="本实例工作目录（放配置、flow、导出响应和状态；默认 ./.mit-proxy）")
        p.add_argument("--port", type=int, help="代理监听端口（默认 8889，restart/status/stop 可沿用记录值）")

    p_start = sub.add_parser("start", help="启动 mitmdump / mitmweb 并常驻托管")
    add_common(p_start)
    p_start.add_argument("--engine", choices=["mitmdump", "mitmweb"], help="默认 mitmdump；mitmweb 不开浏览器窗口")
    p_start.add_argument("--web-port", type=int, help="mitmweb 面板端口，默认 8081")
    p_start.add_argument(
        "--map-local",
        action="append",
        default=None,
        help="map_local 规则，格式 'URL正则::本地文件路径'（用 :: 分隔避免 shell 展开；可多次；文件须存在）",
    )
    p_start.add_argument(
        "--save-body",
        action="append",
        default=None,
        help="额外把匹配 URL 的响应体导出到 work-dir/bodies/（正则，可多次；所有请求的元信息总会写 flows.jsonl）",
    )
    p_start.add_argument(
        "--stream-threshold",
        default="64k",
        help="stream_large_bodies 阈值，默认 64k，防止 FLV 等无限流被整包缓冲",
    )
    p_start.add_argument("--ignore-host", action="append", default=None, help="额外不做 MITM 解密的 host 正则（可多次）")
    p_start.add_argument(
        "--no-default-ignore-hosts",
        action="store_true",
        help="不加系统联网探测域名默认透传（一般不需要关闭）",
    )
    p_start.add_argument("--reuse-ca-from", help="复用哪个目录的 mitmproxy CA（默认 ~/.mitmproxy）")
    p_start.add_argument("--phone-mode", choices=["none", "auto", "wifi", "reverse"], default="none", help="是否顺便配置手机代理（默认 none 不动手机）")
    p_start.add_argument("--device", help="Android 设备 serial（多台在线时必填）")
    p_start.add_argument("--host-ip", help="Wi-Fi 模式下手机连接的 Mac IPv4（默认自动探测）")

    p_restart = sub.add_parser("restart", help="重启本 work-dir 代理；未显式传参的规则沿用上次配置")
    add_common(p_restart)
    p_restart.add_argument("--engine", choices=["mitmdump", "mitmweb"], default=None)
    p_restart.add_argument("--web-port", type=int, default=None)
    p_restart.add_argument("--map-local", action="append", default=None)
    p_restart.add_argument("--save-body", action="append", default=None)
    p_restart.add_argument("--stream-threshold", default=None)
    p_restart.add_argument("--ignore-host", action="append", default=None)
    p_restart.add_argument("--no-default-ignore-hosts", action="store_true")
    p_restart.add_argument("--reuse-ca-from", default=None)
    p_restart.add_argument("--phone-mode", choices=["none", "auto", "wifi", "reverse"], default=None)
    p_restart.add_argument("--device", default=None)
    p_restart.add_argument("--host-ip", default=None)

    p_stop = sub.add_parser("stop", help="先恢复手机原代理（默认），再停止本实例代理进程")
    add_common(p_stop)
    p_stop.add_argument("--no-restore-phone", action="store_true", help="仅停止 Mac 代理，不改手机代理（谨慎，手机可能断网）")
    p_stop.add_argument("--force-restore-phone", action="store_true", help="即使手机当前代理已被改过也强制恢复原值")

    p_status = sub.add_parser("status", help="查看端口、进程、launchd 和手机代理状态")
    add_common(p_status)

    p_conn = sub.add_parser("connect-phone", help="把已运行的代理接入 Android 手机（Wi-Fi / USB reverse / auto）")
    add_common(p_conn)
    p_conn.add_argument("--mode", choices=["auto", "wifi", "reverse"], default="auto")
    p_conn.add_argument("--device", help="Android 设备 serial（多台在线时必填）")
    p_conn.add_argument("--host-ip", help="Wi-Fi 模式指定 Mac IPv4")

    p_verify = sub.add_parser("verify", help="验证 map_local 内容一致、普通 URL 可达、流式响应有字节返回")
    add_common(p_verify)
    p_verify.add_argument("--expect-map", action="append", help="断言 URL 经代理返回内容与对应 map_local 文件 SHA-256 一致")
    p_verify.add_argument("--url", action="append", help="断言 URL 经代理有 HTTP 响应（状态码 > 0）")
    p_verify.add_argument("--stream-check", action="append", help="断言 URL 在超时内能拉到流式响应的首批字节（如 FLV）")
    p_verify.add_argument("--from-phone", action="store_true", help="从 Android 手机经手机当前 http_proxy 发起验证")
    p_verify.add_argument("--device", help="Android 设备 serial（--from-phone 或单独指定时用于读取手机代理）")
    p_verify.add_argument("--timeout", type=float, default=10.0, help="单项超时秒数，默认 10")

    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        if args.command == "start":
            start_proxy(args, restarting=False)
        elif args.command == "restart":
            # restart 未传 phone-mode 时不改变手机接入方式（沿用已有手机连接）
            if args.phone_mode is None:
                args.phone_mode = "none"
            start_proxy(args, restarting=True)
        elif args.command == "stop":
            stop_proxy(args)
        elif args.command == "status":
            status_proxy(args)
        elif args.command == "connect-phone":
            connect_phone(args)
        elif args.command == "verify":
            verify_proxy(args)
        else:  # pragma: no cover
            parser.error(f"未知子命令：{args.command}")
        return 0
    except MitProxyError as exc:
        print(f"[mit-proxy] 错误：{exc}", file=sys.stderr)
        return 2
    except KeyboardInterrupt:
        return 130


if __name__ == "__main__":
    sys.exit(main())
