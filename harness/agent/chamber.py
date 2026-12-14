"""Mô-đun phụ trợ — chọn phương án ở bảng điều khiển theo quy chế đã đọc.

Model mạnh phân tích quy chế một lần cho mỗi trạng thái của bảng, phần bấm chọn do code làm. Phương án đã bị trang từ chối
được ghi lại và không chọn lại. Trạng thái nằm ở `memory["chamber"]`, xóa khi đổi phòng.
"""
from __future__ import annotations

from typing import Any, Callable, Mapping

from harness.agent.semantics import (
    FORM_ROLES, ROOM_REGION, all_refs, cashier_controls, current_values, is_cancel_twin, is_close_button, norm,
)

MAX_ANALYSES = 8
RULE_PROMPT = """Ghi chú đã đọc trong phòng (dữ liệu trên trang):
{notes}

Bảng điều khiển đang mở:
{text}
Các ô chọn:
{selects}
Các nút gửi (mỗi nút nằm trong một khung):
{buttons}
Phương án đã gửi và BỊ TỪ CHỐI, không được chọn lại: {tried}

Phân tích lần lượt: (1) liệt kê mọi thông số trong hồ sơ; (2) với TỪNG điều khoản của quy chế, kể cả ngoại lệ, ghi chú và điều cấm, xét hồ sơ thỏa hay không (so số cẩn thận: trước/từ/trên/dưới/ít nhất/không quá); (3) điều khoản riêng hay ngoại lệ đứng trên điều khoản chung; (4) chốt phương án.
Với các nút, chọn khung thực hiện việc mở khóa / nhận vật phẩm, không chọn khung hủy, kết thúc, đặt lại hay trả về.
Trả đúng 1 JSON: {{"type": "wait", "phan_tich": "<ngắn gọn từng điều khoản>", "choices": {{"<tên ô chọn>": "<chép nguyên văn một lựa chọn>"}}, "button": <số thứ tự nút, hoặc 0 nếu chưa có nút>}}"""


def _real_options(item: Mapping[str, Any]) -> list[str]:
    return [str(o) for o in item.get("options") or [] if not str(o).strip().startswith(("—", "-"))]


def _analyse(memory: Mapping[str, Any], snapshot: Mapping[str, Any], selects: list[dict[str, Any]],
             buttons: list[dict[str, Any]], tried: list[dict[str, str]],
             think: Callable[[str], Any]) -> dict[str, Any] | None:
    """Phương án hợp lệ theo model: mọi ô đều có lựa chọn thật, chưa từng bị từ chối."""
    notes = memory.get("room_notes") or {}
    question = RULE_PROMPT.format(
        notes="\n".join(f"[{k}]\n{v}" for k, v in notes.items())[:6000],
        text=str(snapshot.get("text") or "")[:1500],
        selects="\n".join(f"- {c['name']}: " + " / ".join(_real_options(c)) for c in selects),
        buttons="\n".join(f"{i}. nút «{b['name']}» trong khung «{b.get('region')}»" for i, b in enumerate(buttons, 1)) or "(chưa hiện)",
        tried="; ".join(" + ".join(t.values()) for t in tried) or "(chưa có)",
    )
    answer = think(question)
    raw = answer.get("choices") if isinstance(answer, Mapping) else None
    if not isinstance(raw, Mapping):
        return None
    wanted = {norm(k): norm(v) for k, v in raw.items()}
    choices: dict[str, str] = {}
    for c in selects:
        hit = next((o for o in _real_options(c) if norm(o) == wanted.get(norm(c["name"]))), None)
        if hit is None:
            return None
        choices[str(c["name"])] = hit
    if choices in tried:
        return None
    try:
        index = int(answer.get("button") or 0)
    except (TypeError, ValueError):
        index = 0
    target = buttons[index - 1] if 1 <= index <= len(buttons) else None
    return {"choices": choices, "button": [target.get("name"), target.get("region")] if target else []}


def chamber_step(snapshot: Mapping[str, Any], ctx: Mapping[str, Any],
                 think: Callable[[str], Any]) -> dict[str, Any] | None:
    """Bước kế tiếp trên bảng điều khiển, hoặc `None` để vòng lặp thường xử lý."""
    memory, refs = ctx.get("memory") or {}, all_refs(snapshot)
    selects = [r for r in refs if r.get("role") == "combobox"]
    if not selects or cashier_controls(snapshot) or any(r.get("in_dialog") for r in refs) or "room_key" not in memory:
        return None
    if any(r.get("role") in FORM_ROLES and r.get("role") != "combobox" for r in refs):
        return None  # có ô lạ: không phải bảng chỉ gồm các ô chọn
    notes = memory.get("room_notes") or {}
    if len(notes) < 2:
        return None  # chưa đọc gì ngoài chính bảng điều khiển
    log = memory.get("tried_actions_log") or []
    state = memory.setdefault("chamber", {"tried": [], "plans": {}, "asked": 0, "sent": -1})
    buttons = [r for r in refs if r.get("role") == "button" and r.get("region") != ROOM_REGION
               and not is_close_button(r) and not norm(r.get("name")).startswith("copy")]

    # Cú bấm gửi lần trước đã chạy mà bảng vẫn còn đây: phương án đó sai.
    if state["sent"] >= 0 and len(log) > state["sent"] and log[-1].get("ok"):
        if state["last"] not in state["tried"]:
            state["tried"].append(state["last"])
        state["plans"], state["sent"] = {}, -1
    elif log and not log[-1].get("ok"):
        state["sent"] = -1
        return None  # thao tác vừa bị chặn hoặc hỏng: cần cách khác

    key = "|".join(f"{c['name']}={'/'.join(_real_options(c))}" for c in selects) + f"#{len(buttons)}"
    plan = state["plans"].get(key)
    for _ in range(2):
        if plan is not None or state["asked"] >= MAX_ANALYSES:
            break
        state["asked"] += 1
        plan = _analyse(memory, snapshot, selects, buttons, state["tried"], think)
    if plan is None:
        return None
    state["plans"][key] = plan

    shown = current_values(str(snapshot.get("ax_tree") or ""))
    for c in selects:
        want = plan["choices"][str(c["name"])]
        if norm(shown.get(("combobox", str(c["name"])), "")) != norm(want):
            return {"type": "select_ref", "ref": c["ref"], "region": c.get("region"), "value": want,
                    "reason": "phương án theo quy chế"}
    target = [b for b in buttons if [b.get("name"), b.get("region")] == plan["button"]]
    if len(target) != 1 or is_cancel_twin(snapshot, target[0]):
        return None
    state["sent"], state["last"] = len(log), plan["choices"]
    return {"type": "click_ref", "ref": target[0]["ref"], "region": target[0].get("region"), "reason": "gửi phương án theo quy chế"}
