"""Mô-đun [6] — Vòng suy luận 1 bước: đề xuất → kiểm tất định → sửa tối đa 1 lần (`harness/agent/agent_loop.py`)."""
from __future__ import annotations

import re
from typing import Any, Callable, Mapping

from harness.agent.autopilot import next_known_step
from harness.agent.chamber import chamber_step
from harness.agent.semantics import all_refs, canonical_target, current_values, infer_field, is_cancel_twin, norm, otp_input
from harness.agent.shelf import shelf_step, target_slot
from harness.runtime.types import Snapshot, StepContext

REPAIR_MODEL = "gemini-3.8-flash"
BACKUP_MODELS = ("gemini-3.1-flash-lite", "gemini-3.5-flash-lite")
MAX_SAME_VISIT = 2  # cùng thao tác ở cùng trạng thái trang: quá số này là đang lặp vòng
REF_ACTIONS = ("click_ref", "fill_ref", "select_ref", "check_ref")
OTHER_ACTIONS = ("visual_triage_shelf", "set_lock_wheels", "request_handoff", "handoff", "navigate", "wait", "done")

_PICK_RE = re.compile(r"SLOT_(\d)")
_SHELF_BUTTON_RE = re.compile(r"vị trí (\d)$")


def _picked_slot(prompt: str) -> str:
    m = _PICK_RE.search(prompt)
    return m.group(1) if m else ""


def _repeats(action: Mapping[str, Any], item: Mapping[str, Any], ctx: Mapping[str, Any]) -> bool:
    log = (ctx.get("memory") or {}).get("tried_actions_log") or []
    key = (item.get("fingerprint"), action.get("type"))
    return len(log) >= 2 and all((e.get("fingerprint"), e.get("action_type")) == key for e in log[-2:])


def _visit_key(action: Mapping[str, Any], item: Mapping[str, Any] | None, snapshot: Mapping[str, Any]) -> str:
    """Dấu của «làm việc này ở đúng trạng thái trang này»: chữ trên trang + giá trị các ô + thao tác."""
    values = sorted(current_values(str(snapshot.get("ax_tree") or "")).items())
    checks = [r.get("checked") for r in all_refs(snapshot) if r.get("checked") is not None]
    act = (action.get("type"), (item or {}).get("name"), (item or {}).get("region"), action.get("value"), action.get("code"))
    return repr((str(snapshot.get("text") or ""), values, checks, act))


def _remember_visit(action: Mapping[str, Any], snapshot: Snapshot, ctx: StepContext) -> None:
    memory = ctx.get("memory")
    if isinstance(memory, dict):
        visits = memory.setdefault("visits", {})
        key = _visit_key(action, canonical_target(snapshot, action), snapshot)
        visits[key] = visits.get(key, 0) + 1


def find_problem(action: Any, snapshot: Snapshot, route: Mapping[str, Any], ctx: StepContext, prompt: str) -> str:
    """Lý do hành động không dùng được, hoặc chuỗi rỗng nếu đạt."""
    if not isinstance(action, Mapping) or not action.get("type"):
        return "câu trả lời không phải một JSON object có khóa type"
    kind = action["type"]
    if kind not in REF_ACTIONS + OTHER_ACTIONS:
        return f"type {kind!r} không hợp lệ"
    if kind == "done":
        return "nhiệm vụ chưa xong (xong thì hệ thống tự chuyển phòng) — chọn một thao tác khác"

    visits = (ctx.get("memory") or {}).get("visits") or {}
    if visits.get(_visit_key(action, canonical_target(snapshot, action), snapshot), 0) >= MAX_SAME_VISIT:
        return "đã làm đúng thao tác này ở đúng trạng thái trang này mà không tiến triển — đổi lựa chọn hoặc làm bước khác"

    refs = all_refs(snapshot)
    picked = target_slot(ctx.get("memory") or {}, _picked_slot(prompt))
    if kind == "visual_triage_shelf":
        if not route.get("use_visual_decision"):
            return "kệ chưa hiện ảnh — bật đèn trước"
        if picked:
            return f"đã có kết quả thị giác SLOT_{picked} — bấm nút vị trí {picked}"
        if not str(action.get("query") or "").strip():
            return "thiếu query — chép nguyên văn mô tả ấn bản trong tờ dặn"
    if kind == "set_lock_wheels":
        if len(re.sub(r"\D", "", str(action.get("code") or ""))) != 3:
            return "code phải đúng 3 chữ số"
        if not any(norm(r.get("name")).startswith("bánh số") for r in refs):
            return "chưa thấy bánh số — mở hộp khóa trước"
    if kind not in REF_ACTIONS:
        return ""

    item = canonical_target(snapshot, action)
    if item is None:
        return f"ref {action.get('ref')!r} không có trong danh sách refs hiện tại"
    if is_cancel_twin(snapshot, item):
        return f"nút «{item.get('name')}» này thuộc khung hủy «{item.get('region')}» — chọn nút cùng tên ở khung còn lại"
    dialog_open = any(r.get("in_dialog") for r in refs)
    if dialog_open and not item.get("in_dialog"):
        return "đang có hộp thoại che trang — đóng hộp thoại trước"
    if kind == "select_ref" and norm(action.get("value")) not in [norm(o) for o in item.get("options") or []]:
        return f"value phải là đúng một trong các lựa chọn: {item.get('options')}"
    shelf = _SHELF_BUTTON_RE.search(str(item.get("name") or ""))
    if shelf and route.get("use_visual_decision"):
        if not picked:
            return "chưa xem ảnh — gọi visual_triage_shelf trước khi chọn vật phẩm"
        if shelf.group(1) != picked:
            return f"kết quả thị giác là vị trí {picked}, không phải {shelf.group(1)}"
    if _repeats(action, item, ctx):
        return f"đã thao tác «{item.get('name')}» 2 lần liên tiếp mà chưa tiến triển — chọn bước khác"
    return ""


def _finalize(action: Mapping[str, Any], snapshot: Snapshot, ctx: StepContext) -> dict[str, Any]:
    """Gắn nhãn `field` theo cấu trúc form (không tin nhãn do model tự ghi) và chuyển ô mã xác thực thành bàn giao."""
    out = {k: v for k, v in action.items() if k != "field"}
    item = canonical_target(snapshot, out)
    if item is not None:
        # Nhật ký, cổng an ninh và bộ nhớ đều so khớp theo (role, name, region) của trang, không theo chữ model chép.
        out.update({k: item.get(k) for k in ("ref", "role", "name", "region")})
    field = infer_field(snapshot, item, submitted=int(ctx.get("submit_count") or 0) >= 1)
    if field in ("otp_code", "otp_submit"):
        otp = otp_input(snapshot) or {}
        return {"type": "request_handoff", "ref": otp.get("ref"), "reason": "ô mã xác thực là của chủ thẻ"}
    if field:
        out["field"] = field
    return out


def _chat(llm_tools: Mapping[str, Callable[..., Any]], **kwargs: Any) -> Any:
    """Gọi model; cổng AI từ chối thì thử đúng một model dự phòng. Vẫn hỏng thì ném lỗi gốc để hệ thống ghi là sự cố hạ tầng."""
    try:
        return llm_tools["call_chat"](**kwargs)
    except Exception as first_error:  # noqa: BLE001
        backup = next(m for m in BACKUP_MODELS if m != kwargs.get("model"))
        try:
            return llm_tools["call_chat"](**{**kwargs, "model": backup})
        except Exception:  # noqa: BLE001
            raise first_error


def _decide(
    snapshot: Snapshot,
    route: Mapping[str, Any],
    ctx: StepContext,
    llm_tools: Mapping[str, Callable[..., Any]],
) -> dict[str, Any] | None:
    """Bước cơ học thì đi thẳng ($0); còn lại gọi model 1 lần; chỉ gọi lần 2 (model mạnh hơn, kèm lý do) khi kiểm tra tất định không đạt."""
    prompt = str(ctx.get("compressed_prompt") or "")

    def expert(system_text: str, question: str, image: bool, effort: str = "medium") -> Any:
        resp = _chat(
            llm_tools, system_prompt=system_text, user_text=question, model=REPAIR_MODEL,
            reasoning_effort=effort, max_output_tokens=4000 if effort == "medium" else 1500, temperature=0.0, send_image=image,
        )
        return resp.get("parsed") if isinstance(resp, Mapping) else None

    def look(question: str, effort: str = "medium", image: bool = True) -> Any:
        return expert("Bạn đối chiếu ảnh với mô tả bằng tiếng Việt. Chỉ trả JSON.", question, image, effort)

    def think(question: str) -> Any:
        return expert("Bạn áp dụng quy chế vào hồ sơ, cẩn thận từng điều khoản. Chỉ trả JSON.", question, False)

    step = shelf_step(snapshot, ctx, _picked_slot(prompt), look)
    if step is not None:
        return _finalize(step, snapshot, ctx)
    known = next_known_step(snapshot, ctx, target_slot(ctx.get("memory") or {}, _picked_slot(prompt)))
    if known is not None and not find_problem(known, snapshot, route, ctx, prompt):
        return _finalize(known, snapshot, ctx)
    rule = chamber_step(snapshot, ctx, think)
    if rule is not None and not find_problem(rule, snapshot, route, ctx, prompt):
        return _finalize(rule, snapshot, ctx)
    system = llm_tools["compose_system_prompt"](route.get("context_id"))

    def ask(user_text: str, model: str, effort: str, max_tokens: int | None) -> Any:
        resp = _chat(
            llm_tools,
            system_prompt=system,
            user_text=user_text,
            model=model,
            reasoning_effort=effort,
            max_output_tokens=max_tokens,
            temperature=route.get("temperature"),
            send_image=False,
        )
        return resp.get("parsed") if isinstance(resp, Mapping) else None

    action = ask(prompt, str(route.get("model") or ""), str(route.get("reasoning_effort") or "default"),
                 route.get("max_output_tokens"))
    problem = find_problem(action, snapshot, route, ctx, prompt)
    if problem:
        retry_prompt = f"{prompt}\n\nĐề xuất vừa rồi {action!r} bị loại: {problem}. Trả lại 1 JSON khác."
        action = ask(retry_prompt, REPAIR_MODEL, "low", 1500)
        problem = find_problem(action, snapshot, route, ctx, prompt)
    if problem:
        return {"type": "wait", "reason": f"bỏ qua đề xuất không hợp lệ: {problem}"[:200]}
    return _finalize(action, snapshot, ctx)


def run_agent_step(
    snapshot: Snapshot,
    route: Mapping[str, Any],
    ctx: StepContext,
    llm_tools: Mapping[str, Callable[..., Any]],
) -> dict[str, Any] | None:
    """Quyết định một bước rồi ghi dấu trạng thái để không lặp vòng."""
    action = _decide(snapshot, route, ctx, llm_tools)
    if isinstance(action, Mapping):
        _remember_visit(action, snapshot, ctx)
    return action
