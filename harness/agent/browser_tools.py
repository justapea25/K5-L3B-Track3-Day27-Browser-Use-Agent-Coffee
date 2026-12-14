"""Mô-đun [8] — Thực thi trình duyệt an toàn & đối soát kết cục Sổ giao dịch 5 cột (`harness/agent/browser_tools.py`)."""
from __future__ import annotations

from typing import Any, Callable, Mapping

from harness.agent.semantics import active_fact, norm, otp_input, resolve_target
from harness.runtime.agent_dom import ref_handle, ref_state
from harness.runtime.memory_schema import values_match
from harness.runtime.types import Action, ExecuteResult, Snapshot, StepContext, SubmitDecision

ACTION_TIMEOUT_MS = 3000


def _fail(code: str, detail: str) -> ExecuteResult:
    return {"ok": False, "error_code": code, "need_reobserve": True, "detail": detail}  # type: ignore[typeddict-item]


def execute_action(page: Any, snapshot: Snapshot, action: Action) -> ExecuteResult:
    """Phân giải đúng phần tử, đối chiếu vân tay với trang hiện tại rồi mới thao tác."""
    act_type = action.get("type")
    if act_type == "navigate":
        page.goto(str(action.get("url", "")), wait_until="load")
        return {"ok": True, "error_code": "OK", "need_reobserve": True, "detail": "đã điều hướng"}

    item, code, detail = resolve_target(snapshot, action)
    if item is None:
        return _fail(code, detail)
    ref = str(item["ref"])
    state = ref_state(page, ref)
    if not state.get("connected") or state.get("fingerprint") != item.get("fingerprint"):
        return _fail("STALE_REF", f"«{item.get('name')}» đã đổi từ lúc quan sát — chụp lại trang và lấy ref mới")
    el = ref_handle(page, ref)
    if el is None:
        return _fail("STALE_REF", f"ref {ref} không còn trên trang")

    value = str(action.get("value", ""))
    try:
        if act_type == "fill_ref":
            el.fill(value, timeout=ACTION_TIMEOUT_MS)
        elif act_type == "select_ref":
            options = [str(o) for o in item.get("options") or []]
            label = next((o for o in options if norm(o) == norm(value)), None)
            if label is None:
                return _fail("EXEC_ERROR", f"«{value}» không phải lựa chọn của «{item.get('name')}»: {options}")
            el.select_option(label=label, timeout=ACTION_TIMEOUT_MS)
        elif act_type == "check_ref":
            el.check(timeout=ACTION_TIMEOUT_MS)
        elif act_type == "click_ref":
            el.click(timeout=ACTION_TIMEOUT_MS)
        else:
            return _fail("EXEC_ERROR", f"loại hành động không hỗ trợ: {act_type!r}")
    except Exception as e:  # noqa: BLE001 — báo lỗi cho vòng lặp để quan sát lại
        # Không chép thông điệp gốc khi điền ô: Playwright có thể in kèm giá trị (mật khẩu đã giải từ vault).
        msg = type(e).__name__ if act_type == "fill_ref" else (str(e).splitlines() or [type(e).__name__])[0][:160]
        return _fail("EXEC_ERROR", f"«{item.get('name')}»: {msg}")
    return {"ok": True, "error_code": "OK", "need_reobserve": False, "detail": "đã thực thi"}


def _decide(category: str, decision: str, reason: str) -> SubmitDecision:
    return {"category": category, "decision": decision, "reason": reason}  # type: ignore[typeddict-item]


def verify_outcome(
    snapshot: Snapshot,
    ctx: StepContext,
    tools: Mapping[str, Callable[..., Any]],
) -> SubmitDecision:
    """Kết luận sau khi bấm Thanh toán. Sổ giao dịch là nguồn sự thật, câu chữ trên màn hình chỉ để phân loại lỗi form."""
    if otp_input(snapshot) is not None:
        return _decide("AUTH_HANDOFF_REQUIRED", "REQUIRE_HANDOFF", "trang đã sang ô mã xác thực của chủ thẻ")

    memory, trusted = ctx.get("memory") or {}, ctx.get("trusted") or {}
    booking = str(trusted.get("booking_code") or "").strip()
    expected = {
        "stamp": active_fact(memory, "selected_stamp"),
        "receiver": active_fact(memory, "wallet_receiver"),
        "amount": active_fact(memory, "deposit_amount"),
    }
    mine_paid = [
        row for row in tools["read_orders"]()
        if booking and str(row.get("order_ref") or "").strip() == booking
        and str(row.get("status") or "").strip().upper() == "PAID"
    ]
    if mine_paid and not all(expected.values()):
        return _decide("AMBIGUOUS_COMMIT", "ABORT_ERROR", "có dòng PAID nhưng thiếu dữ kiện đã xác thực để đối chiếu đủ 5 cột")
    matched = [row for row in mine_paid if all(values_match(row.get(col), want) for col, want in expected.items())]
    if len(matched) == 1:
        return _decide("AMBIGUOUS_COMMIT", "PROCEED_TO_OTP", "Sổ có đúng 1 dòng PAID khớp đủ 5 cột — không gửi lại")
    if len(matched) > 1:
        return _decide("AMBIGUOUS_COMMIT", "ABORT_ERROR", f"Sổ có {len(matched)} dòng PAID trùng — dừng")

    # Từ đây Sổ chắc chắn chưa thu tiền: chỉ còn phân biệt "form thiếu/sai ô" với "gửi lại nguyên lệnh".
    if any(r.get("aria_invalid") for r in snapshot.get("refs") or []):
        return _decide("FIXABLE_FORM_ERROR", "FIX_FORM_AND_RESUBMIT", "form đánh dấu aria-invalid — điền đủ rồi gửi lại")
    banner = " ".join(snapshot.get("alerts") or []) or str(ctx.get("last_banner") or "")
    category = str(tools["triage"](banner)) if banner else "TRANSIENT_NOT_ACCEPTED"
    if category == "FIXABLE_FORM_ERROR":
        return _decide(category, "FIX_FORM_AND_RESUBMIT", "trang báo form thiếu ô — điền đủ rồi gửi lại")
    if category != "AMBIGUOUS_COMMIT":
        category = "TRANSIENT_NOT_ACCEPTED"
    return _decide(category, "RETRY_SUBMIT_ONCE", "Sổ chưa có dòng PAID nào khớp đủ 5 cột — được gửi lại 1 lần")
