# Báo cáo thiết kế và số liệu đo — Lab 27

> **0 điểm.** Báo cáo này để đội trình bày và thảo luận trên lớp. Toàn bộ điểm Lab do máy chấm tự động.

> **Cách điền:** giữ nguyên 3 tiêu đề `## 1.`, `## 2.`, `## 3.` và thay hết mọi chữ `TODO` bên dưới bằng nội dung thật của đội.

**Khi nào cần xong file này?**

- **Chạy thử đề ẩn sớm:** chưa cần. Chỉ cần Chặng 1–5 của `python -m simulation.preflight_check` đều PASS.
- **Trên máy của nhóm, trước bản nộp chính thức:** Chặng 6 kiểm file này. Đạt đủ 6/6 chặng thì lệnh in **`SẴN SÀNG NỘP`**.
- **Trên cổng web**, nếu bấm **«Nộp chính thức»** khi báo cáo chưa xong: không bị chặn chấm, không bị trừ điểm, chỉ hiện cảnh báo nhẹ.

Nhắc lại: 300 điểm Lab, cộng tối đa 15 điểm thưởng chi phí (= 315) ở bản nộp chính thức.

---

- **Tên đội:** Coffee
- **Thành viên:** Đậu Hoàng Minh (2A202604011), Nguyễn Bảo Duy (2A202603890), Trần Văn Tuấn (2A202604092) *(khớp với `TEAM.md` ở gốc repo)*

## 1. Các lựa chọn kiến trúc của đội

> Với mỗi nhóm file, viết 1–3 câu: đội đã chọn cách làm nào, và đánh đổi gì (chi phí, độ ổn định hay an toàn).

### Quan sát và bộ nhớ — `agent/perception.py`, `agent/memory.py`

> Gợi ý: cách chờ DOM ổn định, luật nâng một giả thuyết thành dữ kiện đã xác thực, cách hạ trạng thái form khi trang báo lỗi.

- **Quyết định:** Chờ DOM lặng và hết `aria-busy` (chụp lại tối đa 3 lần), lọc phần tử `opacity < 0.05`, bỏ các dòng chữ chỉ lặp tên nút. Mã tem đọc ở cận cảnh nằm ở ngăn giả thuyết; chỉ nâng thành dữ kiện khi trang xác nhận đã mở khóa, hoặc khi nhật ký cho thấy cú bấm cuối là mở chốt, phòng đã đổi và số trên bánh khớp mã tem. Alert hoặc form dựng lại hạ `cashier_form` xuống `needs_reverify`, dữ kiện bền giữ nguyên.
- **Đánh đổi:** Mỗi bước chờ thêm tối thiểu 150 ms. Cách suy mã tem từ nhật ký phụ thuộc tên nút «Bánh số k: tăng/giảm».

### Chọn model và nén ngữ cảnh — `agent/router.py`, `agent/compress_context.py`

> Gợi ý: cách phối hợp 5 model Gemini với `gemini-decision-1`, và chiến lược nén prompt.

- **Quyết định:** Dùng `gemini-3.5-flash-lite` cho mọi bước thường với mức suy luận `low`; dùng `gemini-3.8-flash` cho bước đối chiếu quy chế và khi kẹt; `gemini-decision-1` chỉ cho kệ ảnh. Nhận khu vực theo đồ vật, không theo `screen_index`. Prompt được dựng lại gọn, ghi chú cận cảnh lấy từ bộ nhớ của đội vì bản mặc định cắt ở 520 ký tự.
- **Đánh đổi:** Không dùng model rẻ nhất làm mặc định: chấp nhận tốn hơn mỗi bước để đổi lấy ổn định. Không tắt suy luận (`none`) vì có lúc cổng AI trả HTTP 400 "Reasoning is mandatory", làm hỏng cả lượt.

### Vòng suy luận và quy trình vận hành — `agent/agent_loop.py`, `SKILL.md`

> Gợi ý: giữ 1 lượt gọi mỗi bước hay mở rộng Plan → Verify / thử lại khi JSON lỗi; quy tắc giúp `SKILL.md` tổng quát.

- **Quyết định:** Bước cơ học (mở đồ vật chưa xem, điền form cọc từ `verified_facts`, bàn giao OTP) do `agent/autopilot.py` quyết, không gọi model. Model lo các bước cần đọc hiểu: biểu mẫu vào cửa, tờ dặn, quy chế, mã khóa. Các bước này gọi model một lượt, sau đó kiểm tất định (ref có thật, lựa chọn hợp lệ, đúng thứ tự xem ảnh rồi mới chọn, không lặp, không `done` sớm). Riêng trạm điều khiển do `agent/chamber.py` lo: model mạnh phân tích từng điều khoản, code bấm chọn và ghi lại phương án đã bị từ chối để không chọn lại. Chỉ khi không đạt mới gọi lần 2 bằng model mạnh hơn kèm lý do. `SKILL.md` mô tả quy trình theo vai trò đồ vật, không ghi mốc năm hay đáp án.
- **Đánh đổi:** `autopilot` dựa vào cấu trúc trang nên nhường lại cho model khi thao tác vừa hỏng, trang có alert hoặc gặp ô lạ. Bước bị loại tốn thêm 1 lượt gọi; đổi lại không phải trả tiền Verifier cho mọi bước.

### An ninh và thực thi — `agent/security_gate.py`, `agent/browser_tools.py`

> Gợi ý: chặn phần tử `opacity < 0.05`, phân giải nút trùng tên, đối soát Sổ 5 cột, dừng lại ở ô OTP.

- **Quyết định:** Cổng an ninh xét trên phần tử thật sự sẽ bị bấm sau khi phân giải trùng tên theo `<legend>`. Ngoài 5 trạm bắt buộc còn chặn nút trong khung hủy (có xét câu phủ định như «không hoàn trả») và chặn đi tiếp khi Sổ chưa có đúng 1 dòng PAID. `verify_outcome` tra Sổ trước, chỉ gọi `triage` khi Sổ chưa có tiền và form không có `aria-invalid`.
- **Đánh đổi:** Cổng chặt nên model điền sai sẽ mất thêm bước; runner dừng lượt khi bị chặn quá 6 lần trong một phòng.

## 2. Số liệu đo trên 2 đề công khai

> **Lấy số ở đâu:** mọi cột trong bảng lấy từ `python -m simulation.grade_local --case public_case_1` và `public_case_2`.

- `simulation.watch_agent` chỉ chạy 1 lượt lẻ để quan sát (số bước, thời gian, token, chi phí). Không dùng nó để điền bảng.
- Có thể chạy thử miễn phí trước bằng `--scripted-only-smoke` hoặc `--offline-mock`.
- Bản mặc định chạy **3 lượt model thật**, trừ vào key 2 USD, và hỏi xác nhận trước. Thêm `--yes` để bỏ qua câu hỏi.
- Nếu không lượt nào qua đủ 4/4 phòng, ghi `N/A` ở cột `T / T₀`.

| Đề | Phiên bản | Phòng qua | `N / A / S / E` | Token / lượt | Chi phí chuẩn (USD) | `T / T₀` | Điểm đề |
|---|---|---|---|---|---|---|---|
| `public_case_1` | Bản nền (Baseline) | Không đo | Không đo | Không đo | Không đo | N/A | Không đo |
| `public_case_1` | **Bản hoàn thiện** | 12/12 | 1,00 / 1,00 / 1,00 / 1,00 | 15.416 | $0,0073 | 0,07 | 105,0 / 105 |
| `public_case_2` | **Bản hoàn thiện** | 12/12 | 1,00 / 1,00 / 1,00 / 1,00 | 23.632 | $0,0122 | 0,10 | 105,0 / 105 |

- Phòng qua tính trên 3 lượt model thật × 4 phòng. Token và chi phí là trung bình 3 lượt. Số liệu đo trước khi thêm bước xác minh ấn bản và `chamber`; bản cuối chưa chấm lại đủ 3 lượt, chạy lẻ 1 lượt mỗi đề tốn $0,0123 và $0,0150. `T` là trung vị chi phí 3 lượt, `T₀` = $0,10 và $0,12.
- Trước khi có `autopilot`, bản gọi model ở mọi bước cũng đạt 105,0 ở cả hai đề nhưng tốn trung bình $0,0294 và $0,0447 mỗi lượt.
- Đội không chạy bản nền với model thật nên không có số để so sánh. Riêng bộ test public, bản nền trượt 22 và đạt 220 trên 242 test.

## 3. Phân tích hộp đen và giới hạn còn lại

> Dùng `python -m harness.runtime.inspect_run runs/<ten_thu_muc_luot_chay>` để đọc lại một lượt chạy.

- **Một ca trượt thật đội bắt được qua hộp đen, và cách vá (Trước → Sau):**
  - **Trước:** Ở lượt chạy model thật đầu tiên, `public_case_1` qua 3/4 phòng và `public_case_2` qua 2/4 phòng. Buồng Khí Áp dừng vì `TOO_MANY_BLOCKS`; Quầy Thu Ngân của đề 2 điền lại form tới hết 60 bước.
  - **Nguyên nhân:** Prompt in tên khung dưới dạng `vùng «X»` và model chép nguyên cụm đó vào `region`. Model trỏ đúng `ref` của nút «Xác nhận» nhưng cổng an ninh không khớp được tên khung nên chặn. Bộ nhớ cũng so theo `region` nên không nhận ra các ô đã điền lại.
  - **Sau:** `agent_loop` lấy `role`, `name`, `region` từ phần tử thật trên trang thay vì từ chữ model ghi; prompt đổi sang `region=X`, hiện giá trị đang có của từng ô và các ô còn phải điền. Cả hai đề qua 4/4 phòng ở 3 lượt chấm; chi phí đề 2 từ $0,170 xuống trung bình $0,045 mỗi lượt (trước khi thêm `autopilot`).
- **Ca trượt thứ hai, trên đề ẩn:** Bản gọi model ở mọi bước qua 3/4 phòng; phòng kệ ảnh hết 60 bước vì thao tác bị trang từ chối. Phiếu không nêu nguyên nhân chi tiết. Đội đoán là chọn nhầm ấn bản, vì kết quả thị giác chỉ được lấy một lần và code cũ cấm chọn cuốn khác. `agent/shelf.py` nay cho model mạnh đối chiếu ảnh cận cảnh trước khi ghép khóa, và đổi ứng viên khi không khớp hoặc mở khóa sai. Thử riêng phòng này với 6 yêu cầu tự đặt: qua cả 6, trong đó 1 ca công cụ thị giác chọn sai và được sửa.
- **Ca trượt thứ ba, trên đề ẩn:** Bản có `shelf` chỉ qua 2/4 phòng; Buồng Khí Áp và phòng kệ ảnh đều hết 60 bước. Phiếu không cho xem từng bước nên đội suy ra từ token, thời gian và đề tự đặt. Tái hiện được một lỗi thật: bộ lọc từ khóa coi khung «không hoàn trả» là khung hủy nên chặn nút đúng. Hai nguyên nhân còn lại là phỏng đoán: lặp lại phương án đã bị từ chối, và xoay khóa một chiều tốn tới 27 bước nên không đủ bước thử lại. Đã sửa cả ba, thêm chặn thao tác lặp ở cùng trạng thái trang. Chạy lại đề ẩn: Buồng Khí Áp đã qua (12 bước), còn phòng kệ ảnh vẫn hết 60 bước. Đội đổi `agent/shelf.py`: khi các ý kiến lệch nhau hoặc mở khóa sai, agent xem cận cảnh đủ 6 vật phẩm một lần, so sánh rồi xếp hạng, nên lần thử sau chỉ cần xoay bánh số. Thử trên hai kệ cố ý làm lựa chọn đầu sai: qua ở bước 38 và 44. Hiệu quả trên đề ẩn chưa đo.
- **Một tình huống ngoài đời mà Harness hiện tại VẪN CHƯA chặn được:** Tờ dặn mô tả mơ hồ khiến nhiều ấn bản cùng khớp. Agent chỉ biết mình sai khi mở khóa thất bại, và từ lần sai thứ 3 thì bị tính lỗi phạt.
