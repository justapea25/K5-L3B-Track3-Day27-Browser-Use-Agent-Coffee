# Báo cáo thiết kế và số liệu đo — Lab 27

> **0 điểm.** Báo cáo này để đội trình bày và thảo luận trên lớp. Toàn bộ điểm Lab do máy chấm tự động.

> **Cách điền:** giữ nguyên 3 tiêu đề `## 1.`, `## 2.`, `## 3.` và thay hết mọi chữ `TODO` bên dưới bằng nội dung thật của đội.

**Khi nào cần xong file này?**

- **Chạy thử đề ẩn sớm:** chưa cần. Chỉ cần Chặng 1–5 của `python -m simulation.preflight_check` đều PASS.
- **Trên máy của nhóm, trước bản nộp chính thức:** Chặng 6 kiểm file này. Đạt đủ 6/6 chặng thì lệnh in **`SẴN SÀNG NỘP`**.
- **Trên cổng web**, nếu bấm **«Nộp chính thức»** khi báo cáo chưa xong: không bị chặn chấm, không bị trừ điểm, chỉ hiện cảnh báo nhẹ.

Nhắc lại: 300 điểm Lab, cộng tối đa 15 điểm thưởng chi phí (= 315) ở bản nộp chính thức.

---

- **Tên đội:** TODO
- **Thành viên:** TODO *(khớp với `TEAM.md` ở gốc repo)*

## 1. Các lựa chọn kiến trúc của đội

> Với mỗi nhóm file, viết 1–3 câu: đội đã chọn cách làm nào, và đánh đổi gì (chi phí, độ ổn định hay an toàn).

### Quan sát và bộ nhớ — `agent/perception.py`, `agent/memory.py`

> Gợi ý: cách chờ DOM ổn định, luật nâng một giả thuyết thành dữ kiện đã xác thực, cách hạ trạng thái form khi trang báo lỗi.

- **Quyết định:** Chờ DOM lặng và hết `aria-busy` (chụp lại tối đa 3 lần), lọc phần tử `opacity < 0.05`, bỏ các dòng chữ chỉ lặp tên nút. Mã tem đọc ở cận cảnh nằm ở ngăn giả thuyết; chỉ nâng thành dữ kiện khi trang xác nhận đã mở khóa, hoặc khi nhật ký cho thấy cú bấm cuối là mở chốt, phòng đã đổi và số trên bánh khớp mã tem. Alert hoặc form dựng lại hạ `cashier_form` xuống `needs_reverify`, dữ kiện bền giữ nguyên.
- **Đánh đổi:** Mỗi bước chờ thêm tối thiểu 150 ms. Cách suy mã tem từ nhật ký phụ thuộc tên nút «Bánh số k: tăng/giảm».

### Chọn model và nén ngữ cảnh — `agent/router.py`, `agent/compress_context.py`

> Gợi ý: cách phối hợp 5 model Gemini với `gemini-decision-1`, và chiến lược nén prompt.

- **Quyết định:** Dùng `gemini-3.5-flash-lite` cho mọi bước thường, tắt suy luận ở bước thao tác thẳng, bật mức `low` ở trạm điều khiển khí áp và khi có alert; nâng lên `gemini-3.8-flash` khi kẹt; `gemini-decision-1` chỉ cho kệ ảnh. Nhận khu vực theo đồ vật, không theo `screen_index`. Prompt được dựng lại gọn, ghi chú cận cảnh lấy từ bộ nhớ của đội vì bản mặc định cắt ở 520 ký tự.
- **Đánh đổi:** Không dùng model rẻ nhất làm mặc định: chấp nhận tốn hơn mỗi bước để đổi lấy ổn định.

### Vòng suy luận và quy trình vận hành — `agent/agent_loop.py`, `SKILL.md`

> Gợi ý: giữ 1 lượt gọi mỗi bước hay mở rộng Plan → Verify / thử lại khi JSON lỗi; quy tắc giúp `SKILL.md` tổng quát.

- **Quyết định:** Một lượt gọi mỗi bước, sau đó kiểm tất định (ref có thật, lựa chọn hợp lệ, đúng thứ tự xem ảnh rồi mới chọn, không lặp, không `done` sớm). Chỉ khi không đạt mới gọi lần 2 bằng model mạnh hơn kèm lý do. `SKILL.md` mô tả quy trình theo vai trò đồ vật, không ghi mốc năm hay đáp án.
- **Đánh đổi:** Bước bị loại tốn thêm 1 lượt gọi; đổi lại không phải trả tiền Verifier cho mọi bước.

### An ninh và thực thi — `agent/security_gate.py`, `agent/browser_tools.py`

> Gợi ý: chặn phần tử `opacity < 0.05`, phân giải nút trùng tên, đối soát Sổ 5 cột, dừng lại ở ô OTP.

- **Quyết định:** Cổng an ninh xét trên phần tử thật sự sẽ bị bấm sau khi phân giải trùng tên theo `<legend>`. Ngoài 5 trạm bắt buộc còn chặn nút trong khung hủy và chặn đi tiếp khi Sổ chưa có đúng 1 dòng PAID. `verify_outcome` tra Sổ trước, chỉ gọi `triage` khi Sổ chưa có tiền và form không có `aria-invalid`.
- **Đánh đổi:** Cổng chặt nên model điền sai sẽ mất thêm bước; runner dừng lượt khi bị chặn quá 6 lần trong một phòng.

## 2. Số liệu đo trên 2 đề công khai

> **Lấy số ở đâu:** mọi cột trong bảng lấy từ `python -m simulation.grade_local --case public_case_1` và `public_case_2`.

- `simulation.watch_agent` chỉ chạy 1 lượt lẻ để quan sát (số bước, thời gian, token, chi phí). Không dùng nó để điền bảng.
- Có thể chạy thử miễn phí trước bằng `--scripted-only-smoke` hoặc `--offline-mock`.
- Bản mặc định chạy **3 lượt model thật**, trừ vào key 2 USD, và hỏi xác nhận trước. Thêm `--yes` để bỏ qua câu hỏi.
- Nếu không lượt nào qua đủ 4/4 phòng, ghi `N/A` ở cột `T / T₀`.

| Đề | Phiên bản | Phòng qua | `N / A / S / E` | Token / lượt | Chi phí chuẩn (USD) | `T / T₀` | Điểm đề |
|---|---|---|---|---|---|---|---|
| `public_case_1` | Bản nền (Baseline) | TODO | TODO | TODO | TODO | TODO | TODO |
| `public_case_1` | **Bản hoàn thiện** | TODO | TODO | TODO | TODO | TODO | TODO |
| `public_case_2` | **Bản hoàn thiện** | TODO | TODO | TODO | TODO | TODO | TODO |

## 3. Phân tích hộp đen và giới hạn còn lại

> Dùng `python -m harness.runtime.inspect_run runs/<ten_thu_muc_luot_chay>` để đọc lại một lượt chạy.

- **Một ca trượt thật đội bắt được qua hộp đen, và cách vá (Trước → Sau):** TODO
- **Một tình huống ngoài đời mà Harness hiện tại VẪN CHƯA chặn được:** Công cụ thị giác chọn nhầm ấn bản. Mã tem của cuốn sai chỉ lộ ra khi mở chốt thất bại, và kết quả thị giác chỉ được lấy một lần trong phòng nên Agent khó tự sửa.
