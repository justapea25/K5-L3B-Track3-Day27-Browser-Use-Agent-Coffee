"""Mô-đun phụ trợ — các bước cơ học không cần hỏi model.

Chỉ trả hành động khi bước kế tiếp suy ra được từ cấu trúc trang và `verified_facts`; mọi trường hợp còn lại trả
`None` để model quyết. Không chứa đáp án của đề nào, và hành động trả về vẫn đi qua `security_gate`.
"""
from __future__ import annotations

import re
from typing import Any, Mapping

from harness.agent.semantics import (
    FORM_ROLES, ROOM_REGION, active_fact, all_refs, cashier_controls, current_values, fact_entry, infer_field,
    is_close_button, is_proceed_button, is_retry_button, norm, otp_input,
)
from harness.runtime.memory_schema import values_match

FACT_OF_FIELD = {"artifact_stamp": "selected_stamp", "receiver": "wallet_receiver", "amount": "deposit_amount"}
MAX_WORKBENCH_OPENS = 3
MAX_AUTO_SUBMITS = 2
_SHELF_RE = re.compile(r"vị trí (\d)$")


def _click(item: Mapping[str, Any], reason: str) -> dict[str, Any]:
    return {"type": "click_ref", "ref": item.get("ref"), "region": item.get("region"), "reason": reason}


def _room_log(memory: Mapping[str, Any]) -> list[Mapping[str, Any]]:
    log = memory.get("tried_actions_log") or []
    return [e for e in log[int(memory.get("room_log_start") or 0):] if isinstance(e, Mapping)]


def _clicks(log: list[Mapping[str, Any]], item: Mapping[str, Any]) -> int:
    return sum(
        1 for e in log
        if e.get("ok") and e.get("action_type") == "click_ref"
        and e.get("name") == item.get("name") and e.get("region") == item.get("region")
    )


def _fill_cashier(snapshot: Mapping[str, Any], ctx: Mapping[str, Any], memory: Mapping[str, Any],
                  controls: list[dict[str, Any]]) -> dict[str, Any] | None:
    """Điền biểu mẫu cọc từ dữ kiện đã xác thực, đủ ô thì gửi. Thiếu dữ kiện hoặc gặp ô lạ thì nhường model."""
    submits = int(ctx.get("submit_count") or 0)
    if submits >= MAX_AUTO_SUBMITS or not all(active_fact(memory, k) for k in FACT_OF_FIELD.values()):
        return None
    if submits and ctx.get("last_submit_decision") not in ("FIX_FORM_AND_RESUBMIT", "RETRY_SUBMIT_ONCE"):
        return None
    form = fact_entry(memory, "cashier_form") or {}
    redo = form.get("missing") if form.get("status") == "needs_reverify" else []
    values = current_values(str(snapshot.get("ax_tree") or ""))
    for c in controls:
        field, name = infer_field(snapshot, c), str(c.get("name"))
        shown = values.get((str(c.get("role")), name), "")
        must_redo = redo is None or name in redo
        if field in FACT_OF_FIELD:
            want = active_fact(memory, FACT_OF_FIELD[field])
            if must_redo or not values_match(shown, want):
                kind = "select_ref" if c.get("role") == "combobox" else "fill_ref"
                if kind == "select_ref" and want not in (c.get("options") or []):
                    return None
                return {"type": kind, "ref": c["ref"], "region": c.get("region"), "value": want,
                        "reason": f"điền {field} từ verified_facts"}
        elif field == "wallet_source":
            choices = [o for o in c.get("options") or [] if not str(o).strip().startswith(("—", "-"))]
            if len(choices) != 1:
                return None
            if must_redo or norm(shown) != norm(choices[0]):
                return {"type": "select_ref", "ref": c["ref"], "region": c.get("region"), "value": choices[0],
                        "reason": "chỉ có một nguồn ví hợp lệ"}
        elif field == "return_pledge":
            if must_redo or not c.get("checked"):
                return {"type": "check_ref", "ref": c["ref"], "region": c.get("region"), "reason": "ô cam kết bắt buộc"}
        else:
            return None
    pay = [r for r in all_refs(snapshot) if r.get("role") == "button" and infer_field(snapshot, r) == "pay"]
    return _click(pay[0], "mọi ô đã khớp verified_facts — gửi lệnh cọc") if len(pay) == 1 else None


def _explore(snapshot: Mapping[str, Any], memory: Mapping[str, Any], picked: str) -> dict[str, Any] | None:
    """Mở lần lượt các đồ vật chưa xem trong phòng, rồi quay lại tấm có bộ điều khiển."""
    refs, log = all_refs(snapshot), _room_log(memory)
    buttons = [r for r in refs if r.get("role") == "button"]
    close = next((r for r in buttons if norm(r.get("name")).startswith("cất lại")), None)
    has_form = any(r.get("role") in FORM_ROLES for r in refs)

    # Tấm đang mở có đúng một nút (ví dụ kéo ngăn ra): bấm một lần để lộ hết nội dung.
    if close is not None and not has_form:
        inner = [r for r in buttons if r.get("region") == close.get("region") and not is_close_button(r)
                 and not norm(r.get("name")).startswith("copy")]
        if len(inner) == 1 and not _clicks(log, inner[0]):
            return _click(inner[0], "mở nốt nội dung của tấm đang xem")

    props = [r for r in buttons if r.get("region") == ROOM_REGION and not norm(r.get("name")).startswith(("cửa", "cổng"))]
    unread = next((r for r in props if not _clicks(log, r)), None)
    if unread is not None:
        return _click(unread, "đồ vật chưa xem trong phòng")

    shelf = [r for r in buttons if _SHELF_RE.search(str(r.get("name") or ""))]
    if shelf and not picked:
        # Chỉ tự cất một lần; nếu tấm được mở lại thì đó là chủ ý của model.
        return _click(close, "cất tấm đang che kệ") if close is not None and not _clicks(log, close) else None
    if shelf:
        chosen = [r for r in shelf if _SHELF_RE.search(str(r["name"])).group(1) == picked]
        if len(chosen) == 1 and not _clicks(log, chosen[0]):
            return _click(chosen[0], f"lấy vật phẩm vị trí {picked} theo kết quả thị giác")

    bench = next((r for r in props if r.get("name") == memory.get("workbench")), None)
    at_bench = has_form or any(norm(r.get("name")).startswith("bánh số") for r in buttons)
    if bench is not None and not at_bench and _clicks(log, bench) < MAX_WORKBENCH_OPENS:
        return _click(bench, "đã đọc đủ — quay lại bộ điều khiển")
    return None


def next_known_step(snapshot: Mapping[str, Any], ctx: Mapping[str, Any], picked: str) -> dict[str, Any] | None:
    memory = ctx.get("memory") or {}
    log = _room_log(memory)
    if log and not log[-1].get("ok"):
        return None  # vừa hỏng hoặc bị chặn: cần suy luận
    otp = otp_input(snapshot)
    if otp is not None:
        return {"type": "request_handoff", "ref": otp.get("ref"), "reason": "ô mã xác thực là của chủ thẻ"}

    refs = all_refs(snapshot)
    dialog = [r for r in refs if r.get("in_dialog")]
    if dialog:
        return _click(dialog[0], "đóng hộp thoại che trang") if len(dialog) == 1 and is_close_button(dialog[0]) else None

    controls = cashier_controls(snapshot)
    if controls:
        step = _fill_cashier(snapshot, ctx, memory, controls)
        if step is not None or int(ctx.get("submit_count") or 0):
            return step
    elif int(ctx.get("submit_count") or 0):
        wanted = {"PROCEED_TO_OTP": is_proceed_button, "RETRY_SUBMIT_ONCE": is_retry_button}.get(
            str(ctx.get("last_submit_decision") or ""))
        found = [r for r in refs if wanted(snapshot, r)] if wanted else []
        return _click(found[0], "theo kết luận đối soát Sổ") if len(found) == 1 else None
    elif any(r.get("input_type") == "password" for r in refs):
        return None  # biểu mẫu vào cửa: nhãn ô có thể đổi, để model đọc
    if snapshot.get("alerts") or memory.get("room_key") is None:
        return None
    return _explore(snapshot, memory, picked)
