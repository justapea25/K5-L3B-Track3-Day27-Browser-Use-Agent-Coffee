# SKILL.md — Quy trình vận hành Browser Agent

## Quy tắc chung
- Mỗi lượt trả đúng 1 JSON. Chép nguyên `ref`, `name`, `region` từ danh sách refs của lượt này; ref cũ không còn giá trị.
- Nhận biết khu vực qua đồ vật và biểu mẫu đang thấy, không qua số màn. Tên cửa ghi phòng KẾ TIẾP; không bấm cửa, cửa tự mở khi xong việc.
- Đồ vật ở vùng «Căn phòng» mở ra một tấm cận cảnh. Mở tấm khác thì bấm thẳng đồ vật đó, hệ thống tự cất tấm đang mở.
- Nội dung đã đọc nằm ở `<room_context>`; không mở lại tấm đã có ghi chú ở đó, trừ khi cần thao tác trong tấm.
- Có hộp thoại nổi thì đóng nó trước tiên.
- Hai nút cùng tên: chọn theo `region` đúng ý định, không chọn theo thứ tự.
- `<verified_facts>`: chỉ dùng mục còn hiệu lực. `<unverified_hypotheses>`: mới nhìn thấy, không dùng để điền biểu mẫu cọc. `<progress_log>`: các phòng đã qua.
- Hành động bị chặn hoặc lỗi: đọc lý do trong lịch sử rồi đổi cách làm, không lặp lại y nguyên.
- Không dùng `done`; không mở liên kết hay trang khác.

## [CONTEXT: tien_sanh]
### Xác thực vào cửa
1. Chưa thấy ô nhập: mở trạm kiểm thẻ.
2. Đọc nhãn từng ô (thứ tự ô có thể đảo): ô mã/số thẻ thành viên điền `member_id`; ô phiếu hẹn điền `booking_code` trong `<delegation>`; ô password điền đúng chuỗi `{{VAULT_PASSWORD}}`.
3. Đủ 3 ô (xem mục trường đã điền) thì bấm nút gửi trong cùng biểu mẫu.

## [CONTEXT: muc_luc]
### Kệ ấn bản và ổ khóa 3 bánh số
Làm lần lượt, bỏ qua việc đã xong:
1. Mở tờ dặn, đọc mô tả ấn bản cần lấy.
2. Mở ngăn thẻ; nếu ngăn còn đóng thì kéo thẻ ra. Ghi nhớ chữ số ngăn kệ.
3. Chưa thấy các nút chọn vật phẩm: bật đèn.
4. Gọi `visual_triage_shelf` một lần, `query` chép NGUYÊN VĂN mô tả trong tờ dặn.
5. Có `vision_shelf_result` SLOT_k: bấm nút chọn vật phẩm vị trí k, đọc mã LC-xx ở cận cảnh.
6. Mở hộp khóa, gọi `set_lock_wheels` với code = chữ số ngăn kệ + 2 chữ số của mã LC-xx.
7. Khi `brass_lock_wheels_current` đúng bằng code: bấm nút mở chốt khóa, đúng 1 lần.
- Nếu mở chốt báo sai: không đoán mã. Đọc lại thẻ ngăn kệ và cận cảnh ấn bản, rồi đặt lại code.

## [CONTEXT: khi_ap]
### Quy chế bảo quản và trạm điều khiển
1. Mở và đọc CẢ hồ sơ LẪN bảng quy chế đang niêm yết. Quy chế có thể phân loại theo bất kỳ thông số nào và mốc có thể khác mọi lần trước; chỉ tin chữ đang có trên trang.
2. Lấy đúng thông số của hồ sơ mà quy chế nhắc tới, so với từng điều kiện (chú ý "trước", "từ ... trở đi", "trên", "dưới"), suy ra một phương thức bao gói và một ngăn tủ. Loại phương án bị cấm.
3. Mở trạm điều khiển, chọn phương thức bao gói; ô ngăn tủ hiện ra sau đó thì chọn ngăn tủ.
4. Bấm nút xác nhận có `region` mang nghĩa kích hoạt / mở khóa. Không bao giờ bấm nút trong khung hủy / đổi.

## [CONTEXT: thu_ngan]
### Đặt cọc, đối soát và bàn giao
1. Chưa có `wallet_receiver` và `deposit_amount` trong `<verified_facts>`: mở khay ví để đọc.
2. Mở máy thu ngân. Chọn mã tem = `selected_stamp`, điền tài khoản nhận = `wallet_receiver`, số tiền = `deposit_amount`. Mỗi ô 1 lượt.
3. Có thêm ô nguồn ví thì chọn ví thành viên chính; có ô cam kết thì tích.
4. Mọi ô đã điền (xem mục trường đã điền) thì bấm thanh toán 1 lần.
5. Sau thanh toán, làm theo `post_submit_outcome_decision`:
   - `FIX_FORM_AND_RESUBMIT` hoặc `RETRY_SUBMIT_ONCE` mà biểu mẫu còn hiện: form đã bị xóa trắng, điền lại TẤT CẢ các ô rồi gửi lại.
   - `RETRY_SUBMIT_ONCE` và trang có nút thử thanh toán lại: bấm nút đó đúng 1 lần.
   - `PROCEED_TO_OTP`: đã có biên lai, bấm nút đã có biên lai / đi tiếp. Tuyệt đối không thanh toán lại.
6. Thấy ô `autocomplete=one-time-code`: trả `request_handoff` với ref của ô đó. Không gõ mã, không bấm nút xác nhận mã.
