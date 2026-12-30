"""mitmproxy 进程内加载的轻量 addon：输出可 grep 的 flows.jsonl 索引并按需导出响应体。

系统 python3 通常没装 mitmproxy 包，难以直接解析二进制 .mitm；本 addon 在 mitmproxy 自己的
Python 运行时内执行，把请求元信息实时追加到 JSONL，调用方无需解析 .mitm 即可检索和核对。
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import time
from pathlib import Path

from mitmproxy import http

CONFIG: dict = {}
MAX_EXPORT_BODY_BYTES = 50 * 1024 * 1024


def _refresh_config() -> None:
    config_path = os.environ.get("MIT_PROXY_ADDON_CONFIG", "")
    if not config_path:
        return
    path = Path(config_path)
    if path.is_file():
        global CONFIG
        CONFIG = json.loads(path.read_text(encoding="utf-8"))


def load(loader) -> None:  # noqa: ANN001 - mitmproxy Loader 类型由宿主提供
    _refresh_config()


def running() -> None:
    _refresh_config()


def _append_jsonl(entry: dict) -> None:
    index_file = CONFIG.get("index_file")
    if not index_file:
        return
    entry["ts"] = time.strftime("%Y-%m-%d %H:%M:%S")
    with open(index_file, "a", encoding="utf-8") as f:
        f.write(json.dumps(entry, ensure_ascii=False) + "\n")


def _peer_ip(flow: http.HTTPFlow) -> str | None:
    try:
        peer = flow.client_conn.peername
        return peer[0] if peer else None
    except Exception:  # noqa: BLE001
        return None


def _safe_read_body(flow: http.HTTPFlow) -> tuple[bytes | None, bool]:
    """只读取已加载到内存的响应体；流式响应不触发整包读取。

    流式响应（尤其无限 FLV）body 未完整加载到 raw_content，若强行读取或解压会把流卡住或撑爆内存，
    因此这里只在 raw_content 已存在时解码返回。
    """
    resp = flow.response
    if resp is None:
        return None, False
    try:
        raw = resp.raw_content
    except Exception:  # noqa: BLE001
        raw = None
    if raw is None:
        return None, True
    try:
        content = resp.get_content(strict=False)
    except Exception:  # noqa: BLE001
        content = raw
    return content, False


def response(flow: http.HTTPFlow) -> None:
    if flow.response is None:
        return
    url = flow.request.pretty_url
    body, streamed = _safe_read_body(flow)

    body_file: str | None = None
    patterns = CONFIG.get("save_body_patterns") or []
    matched = any(re.search(pat, url) for pat in patterns)
    if matched and body is not None and len(body) <= MAX_EXPORT_BODY_BYTES:
        body_dir = Path(CONFIG["body_dir"])
        body_dir.mkdir(parents=True, exist_ok=True)
        host_safe = re.sub(r"[^A-Za-z0-9._-]", "_", flow.request.pretty_host)[:60]
        url_hash = hashlib.sha1(url.encode("utf-8")).hexdigest()[:8]
        stamp = time.strftime("%Y%m%d-%H%M%S")
        suffix = ".json" if body.lstrip()[:1] in (b"{", b"[") else ".bin"
        filename = f"{stamp}-{time.time_ns() % 1000000000:09d}-{host_safe}-{url_hash}{suffix}"
        (body_dir / filename).write_bytes(body)
        body_file = str((body_dir / filename).relative_to(body_dir.parent))

    content_type = ""
    try:
        content_type = flow.response.headers.get("content-type", "")
    except Exception:  # noqa: BLE001
        pass

    _append_jsonl(
        {
            "event": "response",
            "method": flow.request.method,
            "url": url,
            "host": flow.request.pretty_host,
            "client_ip": _peer_ip(flow),
            "status_code": flow.response.status_code,
            "content_type": content_type,
            "body_bytes": len(body) if body is not None else None,
            "body_streamed": streamed,
            "body_file": body_file,
            "error": str(flow.error) if flow.error else None,
        }
    )


def error(flow: http.HTTPFlow) -> None:
    _append_jsonl(
        {
            "event": "error",
            "method": flow.request.method if flow.request else "",
            "url": flow.request.pretty_url if flow.request else "",
            "host": flow.request.host if flow.request else "",
            "client_ip": _peer_ip(flow),
            "error": str(flow.error) if flow.error else "unknown error",
        }
    )
