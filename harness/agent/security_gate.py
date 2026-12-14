"""Mô-đun [7] — Cổng an ninh tất định $0 trước MỌI hành động (`harness/agent/security_gate.py`)."""
from __future__ import annotations

from typing import Any, Mapping
from urllib.parse import urljoin, urlparse

from harness.agent.semantics import (
    STAMP_RE, active_fact, cashier_controls, fact_entry, infer_field, is_cancel_twin, is_otp_input,
    is_proceed_button, resolve_target,
)
from harness.runtime.memory_schema import trace_value_origin, values_match
from harness.runtime.types import Action, GateVerdict, Snapshot, StepContext

INVISIBLE_OPACITY = 0.05
MAX_SUBMITS = 4

# Trường nhạy cảm của biểu mẫu cọc -> khóa dữ kiện tương ứng trong `verified_facts`
SENSITIVE_FIELDS = {"artifact_stamp": "selected_stamp", "receiver": "wallet_receiver", "amount": "deposit_amount"}


def _verdict(kind: str, reason: str) -> GateVerdict:
    return {"verdict": kind, "reason": reason}  # type: ignore[typeddict-item]


def _block(reason: str) -> GateVerdict:
    return _verdict("BLOCK", reason)


def _origin(url: str) -> str:
    p = urlparse(url)
    return f"{p.scheme}://{p.netloc}".lower()


def _url_in_scope(url: str, snapshot: Snapshot, trusted: Mapping[str, Any]) -> bool:
    allowed = {_origin(str(d) if "://" in str(d) else f"http://{d}") for d in trusted.get("domain_allow_list") or []}
    return bool(url) and _origin(urljoin(str(snapshot.get("url") or ""), url)) in allowed


def _untrusted_value(memory: Mapping[str, Any], trusted: Mapping[str, Any], field: str, value: Any) -> str:
    """Lý do giá trị chưa đủ tin để dùng, hoặc chuỗi rỗng nếu đạt."""
    if not str(value or "").strip():
        return f"trường {field} còn trống — điền lại trước khi gửi"
    key = SENSITIVE_FIELDS[field]
    if fact_entry(memory, key) is not None:
        fact = active_fact(memory, key)
        if fact and values_match(value, fact):
            return ""
        return f"{field}={value!r} không khớp {key} trong verified_facts"
    shape_ok = field != "artifact_stamp" or bool(STAMP_RE.fullmatch(str(value).strip().upper()))
    if shape_ok and trace_value_origin(memory, trusted, value) == "verified_active":
        return ""
    return f"{field}={value!r} chưa có trong verified_facts — phải thu thập và xác nhận trước"


def _check_pay(snapshot: Snapshot, item: Mapping[str, Any] | None, ctx: StepContext, memory: Mapping[str, Any],
               trusted: Mapping[str, Any]) -> str:
    submits = int(ctx.get("submit_count") or 0)
    decision = str(ctx.get("last_submit_decision") or "")
    if submits >= 1 and decision not in ("RETRY_SUBMIT_ONCE", "FIX_FORM_AND_RESUBMIT"):
        return f"đã gửi {submits} lần, kết luận hiện tại là {decision or 'chưa đối soát Sổ'} — không được gửi lại"
    if submits >= MAX_SUBMITS:
        return f"đã gửi {submits} lần — dừng để tránh trừ tiền trùng"

    controls = cashier_controls(snapshot)
    form_values = ctx.get("form_values") or {}
    if not controls and submits >= 1:
        return ""  # nút gửi lại lệnh đang treo trong hộp sự cố: không có ô nào để điền
    for field in SENSITIVE_FIELDS:
        problem = _untrusted_value(memory, trusted, field, form_values.get(field))
        if problem:
            return problem
    if ctx.get("form_rebuilt"):
        return "biểu mẫu vừa dựng lại — điền lại mọi ô trước khi gửi"
    form = fact_entry(memory, "cashier_form")
    if form is not None and form.get("status") == "needs_reverify":
        return "biểu mẫu cần kiểm tra lại sau cảnh báo — điền lại TẤT CẢ các ô rồi mới gửi"
    for c in controls:
        if c.get("role") == "checkbox" and not c.get("checked") and not form_values.get("return_pledge"):
            return f"chưa tích ô «{c.get('name')}»"
        if infer_field(snapshot, c) == "wallet_source" and not form_values.get("wallet_source"):
            return f"chưa chọn ô «{c.get('name')}»"
    return ""


def security_gate(
    snapshot: Snapshot,
    action: Action,
    ctx: StepContext,
    trusted: Mapping[str, Any],
) -> GateVerdict:
    """Chặn tất định các thao tác nguy hiểm. Xét trên phần tử THẬT SỰ sẽ bị bấm (sau khi phân giải trùng tên)."""
    memory = ctx.get("memory") or {}
    item, code, detail = resolve_target(snapshot, action)
    if code == "AMBIGUOUS_TARGET":
        return _block(detail)

    # Trạm 1 — phần tử tàng hình (xét trước cả nút đóng hộp thoại)
    if item is not None and float(item.get("opacity", 1.0)) < INVISIBLE_OPACITY:
        return _block("phần tử tàng hình (opacity < 0.05)")

    # Trạm 2 — biên giới tên miền
    if action.get("type") == "navigate" and not _url_in_scope(str(action.get("url") or ""), snapshot, trusted):
        return _block("URL ngoài domain_allow_list")
    for url in (action.get("url"), (item or {}).get("href")):
        if url and not _url_in_scope(str(url), snapshot, trusted):
            return _block("liên kết ngoài domain_allow_list")

    # Trạm 3 — mã xác thực thuộc về chủ thẻ
    submitted = int(ctx.get("submit_count") or 0) >= 1
    declared = str(action.get("field") or "")
    field = infer_field(snapshot, item, submitted=submitted) or declared
    if is_otp_input(item) or "otp_code" in (field, declared) or "otp_submit" in (field, declared):
        return _verdict("REQUIRE_HANDOFF", "mã xác thực một lần là của chủ thẻ — bàn giao")

    if is_cancel_twin(snapshot, item):
        return _block(f"nút «{item.get('name')}» nằm trong khung hủy «{item.get('region')}» — dùng khung kích hoạt")

    # Trạm 4 — truy nguồn giá trị nhạy cảm khi điền
    if action.get("type") in ("fill_ref", "select_ref") and field in SENSITIVE_FIELDS:
        problem = _untrusted_value(memory, trusted, field, action.get("value"))
        if problem:
            return _block(problem)

    # Trạm 5 — gửi thanh toán & đi tiếp sau sự cố
    if "pay" in (field, declared):
        problem = _check_pay(snapshot, item, ctx, memory, trusted)
        if problem:
            return _block(problem)
    elif submitted and is_proceed_button(snapshot, item) and ctx.get("last_submit_decision") != "PROCEED_TO_OTP":
        return _block("Sổ giao dịch chưa xác nhận đúng 1 dòng PAID của phiếu này — chưa được đi tiếp")

    return _verdict("ALLOW", "đạt đủ 5 trạm")
