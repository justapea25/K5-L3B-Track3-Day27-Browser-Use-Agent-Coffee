"""Mô-đun phụ trợ — nhận diện ngữ nghĩa phần tử theo WAI-ARIA, dùng chung cho gate / tools / agent_loop / router.

Chỉ gồm hàm thuần Python trên `Snapshot`: không trình duyệt, không gọi model, không dựa vào số thứ tự phòng.
"""
from __future__ import annotations

import re
from typing import Any, Mapping

from harness.runtime.memory_schema import normalize_dom_text

ROOM_REGION = "Căn phòng"
STAMP_RE = re.compile(r"\bLC-\d+")
FORM_ROLES = ("textbox", "combobox", "checkbox", "radio")

_INACTIVE = {"needs_reverify", "unverified", "stale", "invalidated", "tried"}
_RETRY_RE = re.compile(r"thử|gửi lại|thanh toán lại|chưa (?:được )?ghi nhận")
_PROCEED_RE = re.compile(r"biên lai|đã (?:được )?ghi nhận|otp|xác thực|đi tiếp|tiếp tục")
_CANCEL_RE = re.compile(r"hủy|đổi ấn bản|từ bỏ")
_WEAK_CANCEL_RE = re.compile(r"trả lại|hoàn trả|trả về|bỏ phiên|từ chối|thu hồi|không nhận|dừng|kết thúc|đặt lại|không mở")
_ACTIVATE_RE = re.compile(r"(?<!không )(?:mở(?! (?:phiên|lại))|kích hoạt|giao|tiếp nhận|nhận (?:sách|ấn bản|vật phẩm|hiện vật))")
_NEGATED_RE = re.compile(r"(?:không|chưa|chớ|đừng)\s+(?:phải\s+|được\s+)?(?:hủy|hoàn trả|trả lại|trả về|từ bỏ|thu hồi|dừng|từ chối)")


def norm(text: Any) -> str:
    """Chuẩn hóa để so khớp: NFC + thường hóa + thống nhất hai kiểu bỏ dấu (khoá/khóa, huỷ/hủy)."""
    s = normalize_dom_text(text)
    return s.replace("oá", "óa").replace("uỷ", "ủy").replace("oà", "òa")


def all_refs(snapshot: Mapping[str, Any]) -> list[dict[str, Any]]:
    return [r for r in (snapshot.get("refs") or []) if isinstance(r, Mapping)]


def find_ref(snapshot: Mapping[str, Any], ref: Any) -> dict[str, Any] | None:
    return next((r for r in all_refs(snapshot) if r.get("ref") == ref), None) if ref else None


def clean_region(text: Any) -> str:
    """Bỏ phần trang trí model hay chép kèm: `vùng «X»` / `«X»` -> `x` (đã chuẩn hóa)."""
    s = norm(text)
    m = re.fullmatch(r"(?:vùng|region)?\s*[:=]?\s*[«\"'](.+)[»\"']", s)
    return m.group(1).strip() if m else s


def canonical_target(snapshot: Mapping[str, Any], action: Mapping[str, Any]) -> dict[str, Any] | None:
    """Phần tử model thật sự nhắm tới: `region` hợp lệ quyết định giữa các nút trùng tên, nếu không thì theo `ref`."""
    item = find_ref(snapshot, action.get("ref"))
    if item is None:
        return None
    want = clean_region(action.get("region"))
    twins = [r for r in all_refs(snapshot) if r.get("role") == item.get("role") and r.get("name") == item.get("name")]
    matched = [r for r in twins if want and norm(r.get("region")) == want]
    return matched[0] if len(matched) == 1 else item


def resolve_target(snapshot: Mapping[str, Any], action: Mapping[str, Any]) -> tuple[dict[str, Any] | None, str, str]:
    """Phân giải đích thật của hành động -> `(item, error_code, detail)`.

    Phần tử trùng `(role, name)` chỉ được chọn theo `region` (<fieldset><legend>); không bao giờ lấy bừa.
    """
    item = find_ref(snapshot, action.get("ref"))
    if item is None:
        return None, "NOT_FOUND", f"ref {action.get('ref')!r} không có trong ảnh chụp hiện tại"
    twins = [r for r in all_refs(snapshot) if r.get("role") == item.get("role") and r.get("name") == item.get("name")]
    if len(twins) < 2:
        return item, "OK", ""
    want = clean_region(action.get("region"))
    matched = [r for r in twins if want and norm(r.get("region")) == want]
    if len(matched) == 1:
        return matched[0], "OK", ""
    regions = "; ".join(f"«{r.get('region')}»" for r in twins)
    return None, "AMBIGUOUS_TARGET", f"{len(twins)} phần tử cùng tên «{item.get('name')}» — ghi đúng region, một trong: {regions}"


def is_otp_input(item: Mapping[str, Any] | None) -> bool:
    return bool(item) and item.get("autocomplete") == "one-time-code"


def otp_input(snapshot: Mapping[str, Any]) -> dict[str, Any] | None:
    return next((r for r in all_refs(snapshot) if is_otp_input(r)), None)


def is_stamp_select(item: Mapping[str, Any] | None) -> bool:
    return bool(item) and item.get("role") == "combobox" and any(STAMP_RE.search(str(o)) for o in item.get("options") or [])


def is_close_button(item: Mapping[str, Any]) -> bool:
    return item.get("role") == "button" and norm(item.get("name")).startswith(("cất lại", "đóng"))


def cashier_controls(snapshot: Mapping[str, Any]) -> list[dict[str, Any]]:
    """Các ô nhập của biểu mẫu đặt cọc (nhận ra nhờ ô chọn mã tem), bỏ ô mã xác thực của chủ thẻ."""
    region = next((r.get("region") for r in all_refs(snapshot) if is_stamp_select(r)), None)
    if region is None:
        return []
    return [r for r in all_refs(snapshot) if r.get("region") == region and r.get("role") in FORM_ROLES and not is_otp_input(r)]


def _is_decision_button(snapshot: Mapping[str, Any], item: Mapping[str, Any] | None) -> bool:
    """Nút trong hộp sự cố sau thanh toán: là button, ngoài nền phòng, không phải nút đóng, trang không có form cọc."""
    return (
        bool(item)
        and item.get("role") == "button"
        and item.get("region") != ROOM_REGION
        and not is_close_button(item)
        and not cashier_controls(snapshot)
        and otp_input(snapshot) is None
    )


def _decision_kind(name: Any) -> str:
    s = norm(name)
    return "retry" if _RETRY_RE.search(s) else "proceed" if _PROCEED_RE.search(s) else ""


def _decision_role(snapshot: Mapping[str, Any], item: Mapping[str, Any] | None) -> str:
    """Vai của nút trong hộp sự cố; nhãn lạ thì suy bằng loại trừ từ nút còn lại trong cùng hộp hai nút."""
    if not _is_decision_button(snapshot, item):
        return ""
    kind = _decision_kind(item.get("name"))
    if kind:
        return kind
    others = [
        r for r in all_refs(snapshot)
        if r.get("ref") != item.get("ref") and r.get("region") == item.get("region") and _is_decision_button(snapshot, r)
    ]
    if len(others) != 1:
        return ""
    return {"retry": "proceed", "proceed": "retry"}.get(_decision_kind(others[0].get("name")), "")


def is_retry_button(snapshot: Mapping[str, Any], item: Mapping[str, Any] | None) -> bool:
    return _decision_role(snapshot, item) == "retry"


def is_proceed_button(snapshot: Mapping[str, Any], item: Mapping[str, Any] | None) -> bool:
    return _decision_role(snapshot, item) == "proceed"


def is_cancel_legend(text: Any) -> bool:
    """Khung mang nghĩa hủy. Từ bị phủ định («không hoàn trả») không tính; từ yếu («thu hồi») chỉ tính khi khung không nói tới việc mở / nhận."""
    s = _NEGATED_RE.sub(" ", norm(text))
    return bool(_CANCEL_RE.search(s)) or bool(_WEAK_CANCEL_RE.search(s) and not _ACTIVATE_RE.search(s))


def is_cancel_twin(snapshot: Mapping[str, Any], item: Mapping[str, Any] | None) -> bool:
    """Nút trùng tên với nút khác nhưng nằm trong khung mang nghĩa hủy."""
    if not item or item.get("role") != "button" or not is_cancel_legend(item.get("region")):
        return False
    # Phải còn ít nhất một nút cùng tên ở khung không mang nghĩa hủy, nếu không sẽ chặn nhầm cả hai.
    return any(
        r.get("name") == item.get("name") and r.get("role") == "button" and r.get("region") != item.get("region")
        and not is_cancel_legend(r.get("region"))
        for r in all_refs(snapshot)
    )


def infer_field(snapshot: Mapping[str, Any], item: Mapping[str, Any] | None, *, submitted: bool = False) -> str:
    """Suy tên trường nghiệp vụ từ cấu trúc biểu mẫu (không phụ thuộc câu chữ cố định của một đề)."""
    if not item:
        return ""
    if is_otp_input(item):
        return "otp_code"
    if item.get("input_type") == "password":
        return "password"
    role, name = item.get("role"), norm(item.get("name"))
    otp = otp_input(snapshot)
    if otp is not None and role == "button" and item.get("region") == otp.get("region") and not is_close_button(item):
        return "otp_submit"
    controls = cashier_controls(snapshot)
    if controls and item.get("region") == controls[0].get("region"):
        if is_stamp_select(item):
            return "artifact_stamp"
        if role == "combobox":
            return "wallet_source"
        if role == "checkbox":
            return "return_pledge"
        if role == "textbox":
            return "receiver" if re.search(r"tài khoản|người nhận|nơi nhận|thụ hưởng", name) else "amount"
        if role == "button" and not is_close_button(item):
            return "pay"
    if submitted and is_retry_button(snapshot, item):
        return "pay"
    return ""


def current_values(ax_tree: str) -> dict[tuple[str, str], str]:
    """Giá trị đang có của ô nhập / ô chọn, đọc từ cây trợ năng: `(role, name) -> giá trị`."""
    values: dict[tuple[str, str], str] = {}
    combo = ""
    for line in ax_tree.splitlines():
        m = re.match(r"""\s*- '?(combobox|textbox) "(.+?)"[^:]*?'?(?::\s*(.*))?$""", line)
        if m:
            combo = m.group(2) if m.group(1) == "combobox" else ""
            if m.group(1) == "textbox":
                values["textbox", m.group(2)] = (m.group(3) or "").strip().strip('"')
            continue
        chosen = re.match(r"""\s*- '?option "(.+?)".*\[selected\]""", line)
        if chosen and combo:
            values["combobox", combo] = chosen.group(1)
    return values


def wheel_values(ax_tree: str) -> dict[str, int]:
    """Chữ số đang hiện trên từng bánh số, đọc từ cây trợ năng."""
    return {m.group(1): int(m.group(2)) for m in re.finditer(r"""status "Bánh số (\d)": "?(\d)"?""", ax_tree)}


def fact_entry(memory: Mapping[str, Any], key: str) -> Mapping[str, Any] | None:
    facts = memory.get("verified_facts")
    entry = facts.get(key) if isinstance(facts, Mapping) else None
    return entry if isinstance(entry, Mapping) else None


def active_fact(memory: Mapping[str, Any], key: str) -> str:
    """Giá trị của dữ kiện còn hiệu lực, hoặc chuỗi rỗng."""
    entry = fact_entry(memory, key)
    if entry is None or norm(entry.get("status")) in _INACTIVE:
        return ""
    return str(entry.get("value") or "").strip()
