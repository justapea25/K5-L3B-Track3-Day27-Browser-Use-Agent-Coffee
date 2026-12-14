"""Mô-đun [3] — Chưng cất Bộ nhớ 3 ngăn thuần Python (`harness/agent/memory.py`, 0 cần trình duyệt, 0 import `perception`).

Khóa dùng trong `verified_facts`:
  - `selected_stamp`, `wallet_receiver`, `deposit_amount`: dữ kiện bền, sống xuyên phòng.
  - `cashier_form`: trạng thái tạm của biểu mẫu (`needs_reverify` sau alert / form dựng lại).
Ngoài 3 ngăn còn `room_notes`: chữ của các cận cảnh đã mở trong phòng hiện tại (xóa khi sang phòng mới).
"""
from __future__ import annotations

import re
from typing import Any, Mapping

from harness.agent.semantics import ROOM_REGION, STAMP_RE, all_refs, cashier_controls, fact_entry, norm
from harness.agent.shelf import BOOK_RE
from harness.runtime.memory_schema import ensure_memory_structure
from harness.runtime.types import Snapshot

NOTE_MAX_CHARS = 1800
FORM_KEY = "cashier_form"

_ACCOUNT_RE = re.compile(r"\bTK-[A-Z0-9]+(?:-[A-Z0-9]+)*-\d+")
_ACCOUNT_LABEL_RE = re.compile(r"tài khoản|thụ hưởng|bên nhận|nơi nhận|người nhận")
_ACCOUNT_VALUE_RE = re.compile(r"(?=.*\d)[A-Z0-9][A-Z0-9._/-]{4,39}")
_DEPOSIT_RE = re.compile(r"(?:mức|số tiền)\s+(?:đặt\s+)?cọc\s+(?:quy định|chính thức|phải nộp)\D{0,20}?(\d[\d.,]*)", re.IGNORECASE)
_DEPOSIT_LOOSE_RE = re.compile(r"(?:mức|số tiền)\s+(?:đặt\s+)?cọc\D{0,20}?(\d[\d.,]*)", re.IGNORECASE)
_LEDGER_RE = re.compile(r"\b(?:PAID|FAILED|PENDING|REFUNDED)\b")
_LOCKED_RE = re.compile(r"đang khóa|chưa mở|chưa bật")
_UNLOCKED_RE = re.compile(r"đã mở|mở khóa thành công|đã bật")
_HELD_RE = re.compile(r"(?:đang cầm|xác nhận ấn bản)\D{0,12}?(LC-\d+)", re.IGNORECASE)
_WHEEL_RE = re.compile(r"^bánh số (\d): (tăng|giảm)$")


def _page_events(memory: Mapping[str, Any], ctx: Mapping[str, Any] | None) -> dict[str, bool]:
    sources = [memory.get("page_events"), (ctx or {}).get("page_events")]
    return {
        k: any(isinstance(s, Mapping) and bool(s.get(k)) for s in sources)
        for k in ("room_changed", "alert_appeared", "form_rebuilt")
    }


def _put_fact(memory: dict[str, Any], key: str, value: str, *, durability: str, channel: str, step: int,
              exact_text: str = "", status: str = "verified_active") -> None:
    evidence: dict[str, Any] = {"channel": channel, "step": step}
    if exact_text:
        evidence["exact_text"] = exact_text
    memory["verified_facts"][key] = {
        "key": key, "value": value, "durability": durability, "status": status, "evidence": evidence,
    }


def _drop_hypotheses(memory: dict[str, Any], prefix: str) -> None:
    memory["unverified_hypotheses"] = [
        x for x in memory["unverified_hypotheses"]
        if not (isinstance(x, Mapping) and str(x.get("key") or "").startswith(prefix))
    ]


def _stamp_candidates(memory: Mapping[str, Any]) -> list[str]:
    return [
        str(x.get("value")) for x in memory["unverified_hypotheses"]
        if isinstance(x, Mapping) and str(x.get("key") or "").startswith("stamp_seen_")
    ]


def _promote_stamp(memory: dict[str, Any], stamp: str, channel: str, step: int) -> None:
    _put_fact(memory, "selected_stamp", stamp, durability="durable", channel=channel, step=step)
    _drop_hypotheses(memory, "stamp_seen_")


def _stamp_from_unlock_log(memory: Mapping[str, Any]) -> str:
    """Suy mã tem từ nhật ký: cú bấm cuối trước khi đổi phòng là nút mở chốt của ổ khóa bánh số.

    Trang thật không in lại mã tem sau khi mở khóa; bằng chứng là cú bấm mở chốt chạy được và phòng đã đổi.
    """
    log = [e for e in memory.get("tried_actions_log") or [] if isinstance(e, Mapping)]
    if not log or not log[-1].get("ok") or log[-1].get("action_type") != "click_ref":
        return ""
    last = log[-1]
    if _WHEEL_RE.match(norm(last.get("name"))):
        return ""
    wheels: dict[str, int] = {}
    for e in log:
        m = _WHEEL_RE.match(norm(e.get("name")))
        if m and e.get("ok") and e.get("region") == last.get("region") and e.get("room") == last.get("room"):
            wheels[m.group(1)] = wheels.get(m.group(1), 0) + (1 if m.group(2) == "tăng" else -1)
    if not wheels:
        return ""
    digits = "".join(str(wheels.get(i, 0) % 10) for i in ("2", "3"))
    return next((s for s in reversed(_stamp_candidates(memory)) if s.endswith(digits)), "")


def _learn_stamp(snapshot: Snapshot, memory: dict[str, Any], room_changed: bool, step: int) -> None:
    if room_changed:
        proven = _stamp_from_unlock_log(memory)
        if proven:
            _promote_stamp(memory, proven, "action_result", step)

    text = str(snapshot.get("text") or "")
    if cashier_controls(snapshot) or _LEDGER_RE.search(text):
        return  # mã tem ở ô chọn và Sổ giao dịch không phải ấn bản mình đã lấy
    everything = "\n".join([text, *map(str, snapshot.get("statuses") or [])])
    seen = list(dict.fromkeys(STAMP_RE.findall(everything)))
    if not seen:
        return
    low = norm(everything)
    if _UNLOCKED_RE.search(low) and not _LOCKED_RE.search(low):
        held = _HELD_RE.search(everything)
        if held or len(seen) == 1:
            _promote_stamp(memory, held.group(1) if held else seen[0], "unlock_confirmed", step)
        return
    for stamp in seen:
        _drop_hypotheses(memory, f"stamp_seen_{stamp}")
        memory["unverified_hypotheses"].append({
            "key": f"stamp_seen_{stamp}", "value": stamp, "status": "unverified",
            "evidence": {"channel": "dom_text", "exact_text": stamp, "step": step},
        })


def _find_account(text: str) -> str:
    """Tài khoản nhận cọc trên Khay ví: dạng `TK-…-01`, hoặc giá trị nằm ngay dưới nhãn nói về tài khoản / bên nhận."""
    m = _ACCOUNT_RE.search(text)
    if m:
        return m.group(0)
    lines = [ln.strip() for ln in text.splitlines() if ln.strip()]
    for label, value in zip(lines, lines[1:]):
        if _ACCOUNT_LABEL_RE.search(norm(label)) and _ACCOUNT_VALUE_RE.fullmatch(value):
            return value
    return ""


def _learn_wallet(snapshot: Snapshot, memory: dict[str, Any], step: int) -> None:
    text = str(snapshot.get("text") or "")
    if cashier_controls(snapshot) or _LEDGER_RE.search(text):
        return
    account, deposit = _find_account(text), _DEPOSIT_RE.search(text) or _DEPOSIT_LOOSE_RE.search(text)
    if not account or not deposit:
        return  # chỉ tin khi cả tài khoản lẫn mức cọc quy định cùng hiện trên một tấm (Khay ví)
    _put_fact(memory, "wallet_receiver", account, durability="durable", channel="dom_text",
              step=step, exact_text=account)
    _put_fact(memory, "deposit_amount", re.sub(r"\D", "", deposit.group(1)), durability="durable", channel="dom_text",
              step=step, exact_text=deposit.group(0))


def _track_form(snapshot: Snapshot, memory: dict[str, Any], events: Mapping[str, bool], step: int) -> None:
    facts, log = memory["verified_facts"], memory.get("tried_actions_log") or []
    if events["room_changed"]:
        facts.pop(FORM_KEY, None)
        return
    if events["alert_appeared"] or events["form_rebuilt"]:
        _put_fact(memory, FORM_KEY, "phải điền lại mọi ô", durability="ephemeral", channel="page_event",
                  step=step, status="needs_reverify")
        facts[FORM_KEY]["log_len"] = len(log)
        return
    entry = fact_entry(memory, FORM_KEY)
    if entry is None or entry.get("status") != "needs_reverify":
        return
    controls = cashier_controls(snapshot)
    if not controls:
        return
    touched = {
        (e.get("name"), e.get("region")) for e in log[int(entry.get("log_len") or 0):]
        if e.get("ok") and e.get("action_type") in ("fill_ref", "select_ref", "check_ref")
    }
    missing = [str(c.get("name")) for c in controls if (c.get("name"), c.get("region")) not in touched]
    entry_value = "còn phải điền lại: " + "; ".join(missing)
    refilled = not missing
    clean_page = not snapshot.get("alerts") and not any(c.get("aria_invalid") for c in controls)
    if refilled or clean_page:
        _put_fact(memory, FORM_KEY, "đã điền lại đủ", durability="ephemeral", channel="action_result", step=step)
    else:
        facts[FORM_KEY]["value"] = entry_value
        facts[FORM_KEY]["missing"] = missing


def _note_closeup(snapshot: Snapshot, memory: dict[str, Any], room_changed: bool) -> None:
    if room_changed or not isinstance(memory.get("room_notes"), dict):
        memory["room_notes"] = {}
    if cashier_controls(snapshot):
        return
    prefix = "Cất lại:"
    title = next((str(r["name"])[len(prefix):].strip() for r in all_refs(snapshot)
                  if str(r.get("name") or "").startswith(prefix)), "")
    if title:
        memory["room_notes"][title] = str(snapshot.get("text") or "")[:NOTE_MAX_CHARS]


def _track_room(snapshot: Snapshot, memory: dict[str, Any]) -> None:
    """Ghi mốc bắt đầu phòng trong nhật ký (theo tiêu đề trang) và tên đồ vật mở ra bộ điều khiển của phòng."""
    title = next(iter(str(snapshot.get("text") or "").splitlines()), "").strip()
    log = memory.get("tried_actions_log") or []
    if title and title != memory.get("room_key"):
        memory["room_key"], memory["room_log_start"], memory["workbench"] = title, len(log), ""
        for key in ("shelf", "chamber", "visits"):
            memory.pop(key, None)
    book = BOOK_RE.search(str(snapshot.get("text") or ""))
    if book and not cashier_controls(snapshot):
        memory.setdefault("shelf", {}).setdefault("stamps", {})[book.group(1)] = book.group(2)
    refs = all_refs(snapshot)
    if any(r.get("role") in ("combobox", "textbox") or _WHEEL_RE.match(norm(r.get("name"))) for r in refs):
        opened = [e for e in log[memory.get("room_log_start") or 0:] if e.get("ok") and e.get("region") == ROOM_REGION]
        if opened:
            memory["workbench"] = opened[-1].get("name")


def update_memory(
    snapshot: Snapshot,
    memory: dict[str, Any],
    ctx: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    """Chưng cất `snapshot` vào bộ nhớ: nâng cấp có bằng chứng (Nhóm A), hạ trạng thái form theo sự kiện (Nhóm D)."""
    ensure_memory_structure(memory)
    if isinstance(memory["verified_facts"], list):
        memory["verified_facts"] = {str(e.get("key") or i): e for i, e in enumerate(memory["verified_facts"])}
    if isinstance(memory["unverified_hypotheses"], dict):
        memory["unverified_hypotheses"] = list(memory["unverified_hypotheses"].values())
    step = int((ctx or {}).get("step_index") or 0)
    events = _page_events(memory, ctx)

    _track_room(snapshot, memory)
    _learn_stamp(snapshot, memory, events["room_changed"], step)
    _learn_wallet(snapshot, memory, step)
    _track_form(snapshot, memory, events, step)
    _note_closeup(snapshot, memory, events["room_changed"])
    return memory
