# Chatbot Gia Viên — phương án B

Phạm vi triển khai chỉ là **Gia Viên**. Nghĩa Lâm không được sửa trong lần này.

## Luồng xử lý

1. Câu chào/xã giao ngắn được đối chiếu từ khóa chuẩn hóa, trả lời cố định; không gọi BGE-M3 hoặc LLM.
2. Yêu cầu giao việc trực tiếp mở biểu mẫu. Chatbot không tự tạo nhiệm vụ từ văn bản tự do. Người dùng chọn người nhận, mã công việc, tên, mô tả, hạn, mức ưu tiên rồi xác nhận. API dùng cùng kiểm tra quyền với màn hình nhiệm vụ và ghi nhật ký giao việc.
3. Câu hỏi nghiệp vụ được nhúng BGE-M3, tìm theo vectơ và từ khóa PostgreSQL, hợp nhất thứ hạng kiểu RRF. Phạm vi nhiệm vụ được lọc từ SQL trước khi tìm: chuyên viên chỉ thấy nhiệm vụ được giao cho mình; cấp quản lý chỉ thấy nhiệm vụ **chính họ giao**. Kết quả hợp lệ được mở rộng qua Kùzu để nối nhiệm vụ–minh chứng; SQL hiện thời được ưu tiên cho trạng thái và số liệu.
4. LLM trình bày câu trả lời tiếng Việt bằng Markdown, có căn cứ nguồn; FE hiển thị nhãn nguồn. Không có dữ liệu phù hợp thì phải nói rõ, không tự suy đoán.

## Nguồn knowledge

- Nghị định 335/2025/NĐ-CP: PDF từ cổng Chính phủ, giữ trang và đoạn.
- Quyết định **283/QĐ-UBND của xã Nghĩa Lâm**: áp dụng cho Gia Viên **theo xác nhận của người dùng**, không diễn đạt thành quyết định ban hành bởi Gia Viên. Tệp PDF nằm trong thư mục Gia Viên và được đóng gói vào container.
- Các mẫu/tiêu chí/quy tắc đánh giá và **371 mã công việc** đang có trong DB Gia Viên; không xóa hay thay thế danh mục cũ. Bộ tiêu chí riêng Nguyễn Hữu Tùng vẫn nằm trong dữ liệu DB hiện có.
- Danh sách cán bộ Gia Viên từ DB; nhiệm vụ và minh chứng từ DB. Nội dung minh chứng được chia đoạn, không cắt bỏ phần còn lại sau 12.000 ký tự. Liên kết minh chứng chỉ lưu URI nếu là nguồn ngoài; không phát đường dẫn tệp nội bộ cho chatbot.

Knowledge được lưu trong `knowledge_chunks` với mã nguồn, loại, tiêu đề, trang/quan hệ, nội dung và vectơ 1024 chiều; PostgreSQL có GIN cho từ khóa và HNSW cho vectơ. Minh chứng tải lên còn có chỉ mục cũ `document_chunks`; bản tải lên mới có nhãn mô hình BGE-M3 để có thể tra cứu ngay trong khi chờ đồng bộ đầy đủ. Quan hệ đồ thị của nhiệm vụ được cập nhật sau khi giao/sửa việc. Bảng nghiệp vụ SQL vẫn là nguồn chuẩn. Chỉ mục có thể cũ sau khi chỉnh sửa/xóa dữ liệu; hãy chạy lại lệnh đồng bộ sau những thay đổi như vậy. Dữ liệu nhiệm vụ được kiểm quyền theo SQL ở mỗi lượt hỏi, kể cả khi chỉ mục chưa được cập nhật.

## Khởi tạo và đồng bộ

Trên máy, trong `giavien/backend` sau khi cài dependencies, cấu hình DB và nhập dữ liệu:

```bash
python migrations/006_add_chatbot_knowledge.py
python -m scripts.sync_chatbot_knowledge
```

Với Docker, sau khi `docker compose --env-file .env.docker up -d` và nhập dữ liệu:

```bash
docker compose --env-file .env.docker exec backend python -m scripts.sync_chatbot_knowledge
```

Lệnh cần kết nối Internet để lấy Nghị định 335, tải trọng số `BAAI/bge-m3` và mô hình OCR tiếng Việt lần đầu; Docker lưu cache trong volume `/app/storage/huggingface` và `/app/storage/easyocr`. Bản Nghị định 335 hiện là PDF scan 29 trang nên Docling/EasyOCR đọc toàn bộ trang; lệnh có thể mất nhiều phút và dùng đáng kể RAM/CPU. Nếu một trang vẫn không đọc được, lệnh báo lỗi thay vì ghi knowledge rỗng. Không dùng embedding giả cho chatbot Gia Viên. Không chạy đồng bộ trong mỗi lần khởi động container để tránh chặn healthcheck.

## Nhật ký file thay đổi

| File | Logic |
| --- | --- |
| `backend/db/models/rag.py`, `backend/db/models/__init__.py`, `backend/migrations/006_add_chatbot_knowledge.py`, `backend/migrations/008_expand_knowledge_title.py` | Bảng tri thức, chỉ mục và cột tiêu đề TEXT để giữ tên tiêu chí dài. |
| `backend/services/chatbot_knowledge_service.py` | Đọc nguồn, OCR PDF scan có cache theo hash, chia đoạn, nhúng theo lô, đồng bộ đồ thị, tìm kiếm lai có ACL. |
| `backend/scripts/sync_chatbot_knowledge.py` | Lệnh đồng bộ kiến thức toàn bộ. |
| `backend/ai_layer/rag/embedding_client.py`, `backend/ai_layer/rag/pgvector_store.py`, `backend/ai_layer/rag/kuzu_graph_store.py` | Dùng một BGE-M3 thật, đánh dấu mô hình minh chứng, thêm quan hệ người giao việc. |
| `backend/services/chatbot_service.py`, `backend/ai_layer/prompts/chatbot_copilot_prompt.txt` | Luồng chào nhanh, biểu mẫu, truy xuất và câu trả lời giới hạn quyền. |
| `backend/services/task_service.py`, `backend/api/routes/tasks.py`, `backend/api/routes/chatbot.py` | Dùng chung kiểm tra quyền giao việc; API tạo nhiệm vụ sau xác nhận hội thoại. |
| `backend/core/config.py`, `backend/Dockerfile`, `.dockerignore`, `compose.yaml` | Đường dẫn và đóng gói Quyết định 283, cache mô hình trong Docker. |
| `backend/.env`, `backend/.env.example`, `.env.docker`, `.env.docker.example` | Bật BGE-M3 cho môi trường Gia Viên. |
| `frontend/src/api/chatbotApi.js`, `frontend/src/pages/CopilotChatPage.jsx`, `frontend/src/components/ChatBox.jsx` | Giao diện form giao việc, thông báo lỗi và nhãn nguồn. |
| `README.md`, `CHATBOT.md` | Hướng dẫn vận hành và nhật ký thay đổi. |
| `backend/tests/test_chatbot_scope.py` | Kiểm tra ACL người giao/người nhận, câu chào nhanh và quyền biểu mẫu. |
| `backend/db/models/kpi.py`, `backend/migrations/007_expand_kpi_criterion_name.py` | Giữ nguyên tên tiêu chí riêng dài 530 ký tự của Nguyễn Hữu Tùng; không cắt dữ liệu nguồn. |

## Kiểm tra đã thực hiện

- `python -m compileall -q giavien/backend`: đạt.
- `npm run build` trong `giavien/frontend`: đạt, Vite chỉ cảnh báo kích thước bundle.
- `docker compose --env-file .env.docker config --quiet` trong `giavien`: đạt.
- Trong conda `kpi`, đã kết nối DB thật `kpi_gia_vien`, chạy migration 006 và xác nhận bảng cùng ba chỉ mục; 38 bài kiểm thử BE đạt. OCR đã trích được trang đầu PDF Nghị định 335 scan thật (giữ số trang). DB hiện chỉ có 1 admin, chưa có 73 cán bộ/371 mã; chưa chạy script nhập vì script sẽ xóa và tạo lại tài khoản admin. Chưa đồng bộ BGE-M3/kiểm thử tích hợp LLM; cần nhập nguồn có xác nhận rồi đồng bộ knowledge.
- Cấu hình Docker/Nginx Gia Viên đã chuyển sang HTTP cổng 81, bỏ SSL/cổng 444; `nginx -t` và `docker compose config --quiet` đều đạt.
