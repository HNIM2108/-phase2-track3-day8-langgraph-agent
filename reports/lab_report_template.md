# Day 08 Lab Report - Customer Support Agent with LangGraph

## 1. Team / student

- Name: Hồ Trọng Nhật Minh - 2A202600768
- Repo/commit: main / production-ready-toplogy
- Date: 2026-06-29

## 2. Architecture

Hệ thống Customer Support Agent áp dụng kiến trúc **Router Tập Trung (Centralized Intent Classifier)** để tối ưu hóa chi phí Token và kiểm soát độ trễ Latency chặt chẽ.

- **Nodes:**
  - `intake`: Chuẩn hóa dữ liệu văn bản thô đầu vào của người dùng.
  - `classify`: Sử dụng cấu trúc Structured Output của Gemini 2.5 Flash Lite để ép kiểu phân loại ý định chính xác thành 5 luồng nghiệp vụ.
  - `tool`: Thực hiện gọi Mock SQL Database tra cứu cước và thông tin SIM mạng.
  - `evaluate`: Bộ thẩm định kết quả đầu ra của công cụ.
  - `answer`: Tổng hợp ngữ cảnh nền (Grounded Context) sinh câu trả lời lịch sự cuối cùng cho khách hàng.
  - `clarify`: Tạo câu hỏi làm rõ khi dữ liệu đầu vào quá mơ hồ.
  - `risky_action`: Đóng gói hành vi thay đổi cấu trúc nhạy cảm.
  - `approval`: Kích hoạt cổng duyệt ngắt đồ thị (Human-in-the-loop).
  - `retry`: Tăng biến đếm và ghi nhận lỗi tạm thời.
  - `dead_letter`: Xử lý ngoại lệ kết thúc an toàn khi vượt quá số lượt thử tối đa.
  - `finalize`: Kết xuất sự kiện kiểm toán toàn cục.

- **Edges:** Các đường cố định liên kết tuần tự các Agent con về bàn điều phối `finalize` trước khi đi tới điểm ngắt `END`. Bộ điều hướng có điều kiện (`conditional_edges`) bẻ hướng chạy linh hoạt dựa vào thuộc tính trạng thái chung.

## 3. State schema

Cấu trúc bộ nhớ `AgentState` được thiết kế tối giản, phân tầng rõ ràng giữa các trường ghi đè liên tục (Keep lean) và các trường tích lũy lịch sử (Append-only) phục vụ kiểm toán độc lập.

| Field | Reducer | Why |
|---|---|---|
| `thread_id` | Overwrite | Định danh phiên làm việc độc lập của khách hàng. |
| `scenario_id` | Overwrite | Định danh kịch bản kiểm thử tĩnh. |
| `query` | Overwrite | Câu hỏi chuẩn hóa hiện tại từ người dùng. |
| `route` | Overwrite | Ý định nghiệp vụ được mô hình phân loại qua từng lượt. |
| `risk_level` | Overwrite | Cờ cảnh báo an toàn hệ thống (low/high). |
| `attempt` | Overwrite | Biến đếm số lượt thử lại để khống chế vòng lặp vô hạn. |
| `final_answer` | Overwrite | Văn bản Grounded phản hồi cuối cùng trả về client. |
| `evaluation_result` | Overwrite | Kết quả thẩm định vòng lặp (success/needs_retry). |
| `messages` | `operator.add` (Append) | Tích lũy toàn bộ lịch sử hội thoại của đa phiên chat. |
| `tool_results` | `operator.add` (Append) | Lưu giữ vết kết quả trả về từ cơ sở dữ liệu cước. |
| `errors` | `operator.add` (Append) | Nhật ký lỗi phục vụ gỡ lỗi (Debugging). |
| `events` | `operator.add` (Append) | Lưu vết audit định dạng LabEvent phục vụ chấm điểm. |

## 4. Scenario results

Hệ thống ghi nhớ và thực thi trơn tru đa phiên hội thoại. Dưới đây là bảng trích xuất kết quả thực nghiệm kịch bản:

| Scenario | Expected route | Actual route | Success | Retries | Interrupts |
|---|---|---|---:|---:|---:|
| `billing_query` | tool | tool | YES | 0 | 0 |
| `vague_input` | missing_info | missing_info | YES | 0 | 0 |
| `sim_activation_error`| error | error | YES | 2 | 0 |
| `plan_change_risky` | risky | risky | YES | 0 | 1 |

## 5. Failure analysis

Hệ thống tích hợp hai tầng phòng ngự lỗi chủ động cực kỳ nghiêm ngặt:

1. **Retry or tool failure:** Khi kết nối cơ sở dữ liệu gặp lỗi tạm thời (`route == "error"`), nút `evaluate` phát hiện chuỗi `ERROR` lập tức bẻ luồng sang `retry` để tăng biến đếm `attempt`. Nếu lỗi kéo dài vượt ngưỡng `max_attempts = 3`, luồng điều hướng `route_after_retry` tự động ngắt kết nối và chuyển vùng dữ liệu sang `dead_letter_node` để đưa ra câu trả lời xin lỗi an toàn, ngăn chặn hoàn toàn hiện tượng tràn bộ nhớ hoặc lặp vô hạn gây tốn chi phí API.
2. **Risky action without approval:** Đối với các tác vụ can thiệp sâu vào thông tin tài khoản, đồ thị bắt buộc phải đi qua nút `approval`. Nếu quản lý từ chối (`approved == False`), hệ thống kích hoạt hàm `route_after_approval` bẻ luồng ngay lập tức sang nút `clarify` để yêu cầu khách hàng cung cấp phương án thay thế, tuyệt đối không cho phép can thiệp vào tầng thực thi công cụ SQL nếu chưa có chữ ký số xác thực.

## 6. Persistence / recovery evidence

Tính năng lưu trữ trạng thái đa phiên được hiện thực hóa bằng cách tích hợp bộ checkpointer mã nguồn mở `MemorySaver()` của LangGraph. Hệ thống bóc tách toàn bộ trạng thái bộ nhớ lưu cục bộ tương ứng với từng định danh `thread_id` duy nhất. Khi người dùng gặp sự cố ngắt kết nối đột ngột hoặc hệ thống máy chủ bị crash giữa chừng, ở lượt gọi tiếp theo có cùng cấu hình `thread_id`, LangGraph tự động nạp lại (resume) trọn vẹn ngữ cảnh hội thoại cũ từ điểm dừng trước đó mà không yêu cầu LLM phải chạy phân loại hay gọi lại các công cụ SQL từ đầu.

## 7. Extension work

Hệ thống đã triển khai mở rộng cơ chế bẻ khóa VRAM và tối ưu hóa token bằng cách nhúng trực tiếp tính năng **Structured Outputs** chuyên sâu thông qua hàm `.with_structured_output(IntentSchema)` kết nối với thư viện Pydantic. Giải pháp này giúp đảm bảo mô hình Gemini luôn kết xuất đúng 100% định dạng JSON định tuyến, loại bỏ hoàn toàn các lỗi cú pháp văn bản thô (Parsing error) thường gặp ở các chuỗi xâu công nghệ LCEL truyền thống.

## 8. Improvement plan

Nếu có thêm thời gian để đưa dự án này lên môi trường Production thực tế, hai hạng mục sẽ được ưu tiên tối ưu hóa đầu tiên:
1. Thay thế bộ nhớ đệm tạm thời `MemorySaver` bằng cấu trúc dữ liệu lưu trữ bền vững như **PostgreSQL Checkpointer (`SgShapBack`)** đi kèm tính năng phân tách bảng theo phân mục thời gian.
2. Thiết lập tính năng **Time Travel (Quay ngược thời gian)** của LangGraph để cho phép các tổng đài viên con người có thể chủ động fork lại trạng thái đồ thị ở một bước chạy lỗi trong quá khứ để can thiệp sửa đổi dữ liệu cho khách hàng một cách trực quan.