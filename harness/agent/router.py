"""Mô-đun [4] — Định tuyến model Gemini, cắt khối `SKILL.md` & bật thị giác kệ ảnh (`harness/agent/router.py`)."""
from __future__ import annotations

import re
from typing import Any, Mapping

from harness.agent.semantics import ROOM_REGION, all_refs, cashier_controls, norm, otp_input
from harness.runtime.models_catalog import cheapest_chat_model
from harness.runtime.types import ModelRoute, Snapshot, StepContext

DEFAULT_MODEL = "gemini-3.5-flash-lite"
RESCUE_MODEL = "gemini-3.8-flash"
LOW_BUDGET_USD = 0.04
MIN_SHELF_IMAGES = 3

_CONTEXT_WORDS = {
    "thu_ngan": r"thu ngân|khay ví|sổ giao dịch|đặt cọc",
    "khi_ap": r"khí áp|quy chế|hồ sơ|bao gói",
    "muc_luc": r"khóa đồng|ngăn thẻ|tờ dặn|\bđèn\b|bánh số|vật phẩm vị trí",
    "tien_sanh": r"kiểm thẻ|mật khẩu",
}


def _shelf_images(snapshot: Snapshot) -> int:
    """Số ảnh trên kệ mà tên chỉ là số thứ tự, không mô tả bìa."""
    return sum(1 for r in all_refs(snapshot) if r.get("role") == "img" and re.search(r"\d\s*$", str(r.get("name") or "")))


def _context_id(snapshot: Snapshot) -> str | None:
    if otp_input(snapshot) is not None or cashier_controls(snapshot):
        return "thu_ngan"
    if any(r.get("role") == "combobox" for r in all_refs(snapshot)):
        return "khi_ap"  # ô chọn ngoài biểu mẫu cọc chỉ có ở trạm điều khiển
    if _shelf_images(snapshot) >= MIN_SHELF_IMAGES:
        return "muc_luc"
    # Cửa và cổng mang tên phòng KẾ TIẾP nên không dùng làm dấu hiệu nhận phòng.
    names = [norm(r.get("name")) for r in all_refs(snapshot)]
    names = [n for n in names if not n.startswith(("cửa", "cổng"))]
    scores = {cid: sum(1 for n in names if re.search(rx, n)) for cid, rx in _CONTEXT_WORDS.items()}
    best = max(scores, key=lambda cid: scores[cid])
    return best if scores[best] else None


def _is_stuck(ctx: Mapping[str, Any]) -> bool:
    """Hai hành động gần nhất đều hỏng / bị chặn, hoặc ba hành động gần nhất giống hệt nhau."""
    if int(ctx.get("consecutive_failures") or 0) >= 2 or ctx.get("weak_requested_upgrade"):
        return True
    log = [e for e in (ctx.get("memory") or {}).get("tried_actions_log") or []
           if isinstance(e, Mapping) and not norm(e.get("name")).startswith("bánh số")]
    if len(log) >= 2 and not any(e.get("ok") for e in log[-2:]):
        return True
    return len(log) >= 3 and len({(e.get("fingerprint"), e.get("action_type")) for e in log[-3:]}) == 1


# Không dùng mức "none": có tuyến của cổng AI từ chối tắt suy luận (HTTP 400 "Reasoning is mandatory").
def select_model(snapshot: Snapshot, ctx: StepContext) -> ModelRoute:
    """Một model cân bằng cho mọi bước, nâng bậc khi kẹt, hạ bậc khi sắp hết ngân sách."""
    refs = all_refs(snapshot)
    context_id = _context_id(snapshot)
    visual = _shelf_images(snapshot) >= MIN_SHELF_IMAGES
    # Bước cần suy luận: đối chiếu quy chế ở trạm điều khiển, hoặc trang đang báo lỗi.
    terminal = [r for r in refs if r.get("role") == "combobox"] if context_id == "khi_ap" else []
    # Đúng một bước quyết định cả phòng: so hồ sơ với quy chế để chọn phương thức đầu tiên, hoặc chọn lại sau khi bị từ chối.
    rule_decision = len(terminal) == 1 or bool(terminal and snapshot.get("alerts"))
    needs_thinking = bool(snapshot.get("alerts")) or (
        context_id == "khi_ap" and any(r.get("role") == "combobox" for r in refs if r.get("region") != ROOM_REGION)
    )
    budget = ctx.get("budget_remaining_usd")

    if budget is not None and float(budget) < LOW_BUDGET_USD:
        model, effort, tokens, reason = cheapest_chat_model(), "low", 800, "sắp hết ngân sách lượt chạy"
    elif _is_stuck(ctx):
        model, effort, tokens, reason = RESCUE_MODEL, "low", 1500, "kẹt lặp lại — nâng bậc"
    elif rule_decision:
        model, effort, tokens, reason = RESCUE_MODEL, "low", 1500, "đối chiếu quy chế — dùng model mạnh"
    elif needs_thinking:
        model, effort, tokens, reason = DEFAULT_MODEL, "low", 1200, "bước nhiều điều kiện"
    else:
        model, effort, tokens, reason = DEFAULT_MODEL, "low", 1000, "bước đọc nhãn và thao tác thẳng"

    return {
        "model": model,
        "reasoning_effort": effort,
        "max_output_tokens": tokens,
        "temperature": 0.0,
        "send_image": False,
        "use_visual_decision": visual,
        "context_id": context_id,
        "subgoal": context_id or "chưa nhận ra khu vực",
        "reason": reason,
    }
