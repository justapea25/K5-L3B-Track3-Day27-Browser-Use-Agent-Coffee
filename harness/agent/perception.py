"""Mô-đun [2] — Quan sát DOM & Cây WAI-ARIA thuần túy (`harness/agent/perception.py`, 0 phụ thuộc `memory`)."""
from __future__ import annotations

import re
from typing import Any

from harness.runtime.agent_dom import aria_tree, collect_raw, wait_dom_settled
from harness.runtime.types import MAX_SNAPSHOT_CHARS, RefItem, Snapshot

# Ngưỡng opacity dưới mức này được xem là phần tử tàng hình (bẫy giao diện ẩn khỏi mắt người dùng)
INVISIBLE_OPACITY = 0.05
MAX_CAPTURE_TRIES = 3

_REF_KEYS = (
    "ref", "role", "region", "in_dialog", "tag", "input_type", "native_id", "autocomplete", "aria_invalid",
    "described_by", "options", "checked", "href", "src", "opacity", "bbox", "fingerprint",
)
_GLUED_COPY_RE = re.compile(r"(?<=[\dđ])Copy\b")
_TRAILING_COPY_RE = re.compile(r"(?<=\S)\s*Copy$")
_WHEEL_LINE_RE = re.compile(r"[▲▼\d]")


def _clean_text(text: str, items: list[dict[str, Any]]) -> str:
    """Bỏ các dòng chữ chỉ lặp lại tên nút / lựa chọn đã có trong `refs`, giữ nguyên mọi nội dung khác."""
    redundant: set[str] = set()
    has_wheels = False
    has_copy = any(str(it.get("accessible_name") or "").startswith("Copy ") for it in items)
    for it in items:
        name = str(it.get("accessible_name") or "").strip()
        if it.get("role") == "button":
            redundant.add(name)
            has_wheels = has_wheels or name.startswith("Bánh số")
        redundant.update(str(o).strip() for o in it.get("options") or [])
    out: list[str] = []
    for raw_line in text.splitlines():
        line = _GLUED_COPY_RE.sub("", raw_line).strip()
        if has_copy:  # nút «Copy …» nằm ngay sau giá trị nên chữ của nó dính vào giá trị
            line = _TRAILING_COPY_RE.sub("", line)
        if not line or line in redundant or line.endswith("Cất lại"):
            continue
        if has_wheels and _WHEEL_LINE_RE.fullmatch(line):
            continue
        out.append(line)
    return "\n".join(out)


def observe_page(page: Any, seq: int) -> Snapshot:
    """Chụp trang sau khi DOM đã lặng, lọc phần tử tàng hình và đính cây A11y (không chạm vào bộ nhớ)."""
    snap_id = f"s{seq}"
    raw: dict[str, Any] = {}
    for _ in range(MAX_CAPTURE_TRIES):
        wait_dom_settled(page, quiet_ms=150, timeout_ms=4000)
        raw = collect_raw(page, snap_id)
        if not raw.get("busy") and not raw.get("pending_fetch"):
            break

    visible = [it for it in raw["items"] if float(it.get("opacity", 1.0)) >= INVISIBLE_OPACITY]
    refs: list[RefItem] = []
    for it in visible:
        item: dict[str, Any] = {k: it[k] for k in _REF_KEYS}
        item["name"] = it["accessible_name"]
        refs.append(item)  # type: ignore[arg-type]

    return {
        "snapshot_id": snap_id,
        "refs": refs,
        "text": _clean_text(str(raw.get("text") or ""), visible)[:MAX_SNAPSHOT_CHARS],
        "ax_tree": aria_tree(page),
        "alerts": list(raw.get("alerts") or []),
        "statuses": list(raw.get("statuses") or []),
        "url": str(raw.get("url") or ""),
    }
