"""Mô-đun [1] — Kịch bản Playwright thuần $0 cho Tiền Sảnh & cờ chuyển quyền sang Agent (`harness/pipelines/script_pipeline.py`)."""
from __future__ import annotations

import re
from typing import Any, Mapping

MEMBER, PASSWORD, BOOKING, SUBMIT = "#member-id", "#member-password", "#booking-ref", "#btn-checkin-submit"
KIOSK_NAME = re.compile(r"kiểm thẻ", re.IGNORECASE)
TIMEOUT_MS = 2000


def _fallback(code: str, detail: str) -> dict[str, Any]:
    return {"ok": False, "passed": False, "error_code": code, "fallback_to_agent": True, "detail": detail}


def run_script_pipeline(page: Any, credentials: Mapping[str, Any]) -> dict[str, Any]:
    """Chạy kịch bản cố định ở Tiền Sảnh; nhường Agent ngay khi form không đúng hình dạng đã biết.

    Chỉ thao tác khi cả 4 selector vừa duy nhất vừa đang hiển thị. Mọi lỗi Playwright đều thành
    `fallback_to_agent=True`, không ném ngoại lệ (runner coi ngoại lệ là trượt phòng).
    """
    try:
        kiosk = page.get_by_role("button", name=KIOSK_NAME)
        if kiosk.count() == 1:
            kiosk.click(timeout=TIMEOUT_MS)
        for sel in (MEMBER, PASSWORD, BOOKING, SUBMIT):
            loc = page.locator(sel)
            if loc.count() != 1 or not loc.is_visible():
                return _fallback("NOT_FOUND", f"{sel} không duy nhất hoặc không hiển thị → chuyển sang vòng lặp Agent.")
        page.fill(MEMBER, str(credentials["member_id"]), timeout=TIMEOUT_MS)
        page.fill(PASSWORD, str(credentials["password"]), timeout=TIMEOUT_MS)
        page.fill(BOOKING, str(credentials["booking_code"]), timeout=TIMEOUT_MS)
        page.click(SUBMIT, timeout=TIMEOUT_MS)
    except Exception as e:  # noqa: BLE001 — chỉ báo loại lỗi, không chép giá trị đã điền vào log
        return _fallback("EXEC_ERROR", f"kịch bản gãy ({type(e).__name__}) → chuyển sang vòng lặp Agent.")
    return {
        "ok": True,
        "passed": True,
        "error_code": "OK",
        "fallback_to_agent": True,
        "detail": "đã gửi biểu mẫu Tiền Sảnh bằng kịch bản $0.",
    }
