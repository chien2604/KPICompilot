# Chatbot Gia Viên — phương án B

Phạm vi triển khai chỉ là **Gia Viên**. Nghĩa Lâm không được sửa trong lần này.

## Luồng xử lý

1. Câu chào/xã giao ngắn được đối chiếu từ khóa chuẩn hóa, trả lời cố định; không gọi embedding hoặc LLM.
2. Yêu cầu giao việc trực tiếp mở biểu mẫu. Chatbot không tự tạo nhiệm vụ từ văn bản tự do. Người dùng chọn người nhận, mã công việc, tên, mô tả, hạn, mức ưu tiên rồi xác nhận. API dùng cùng kiểm tra quyền với màn hình nhiệm vụ và ghi nhật ký giao việc.
3. Câu hỏi nghiệp vụ ngắn được nhúng bằng `voyageai/voyage-4-lite`; corpus được nhúng bằng `voyageai/voyage-4` qua OpenRouter trong cùng không gian vectơ 1024 chiều. Tìm theo vectơ và từ khóa PostgreSQL, hợp nhất thứ hạng kiểu RRF. Phạm vi nhiệm vụ được lọc từ SQL trước khi tìm: chuyên viên chỉ thấy nhiệm vụ được giao cho mình; cấp quản lý chỉ thấy nhiệm vụ **chính họ giao**. Kết quả hợp lệ được mở rộng qua Kùzu để nối nhiệm vụ–minh chứng; SQL hiện thời được ưu tiên cho trạng thái và số liệu.
4. LLM trình bày câu trả lời tiếng Việt bằng Markdown, có căn cứ nguồn; FE hiển thị nhãn nguồn. Không có dữ liệu phù hợp thì phải nói rõ, không tự suy đoán.

## Nguồn knowledge

- Nghị định 335/2025/NĐ-CP: PDF từ cổng Chính phủ, giữ trang và đoạn.
- Quyết định **283/QĐ-UBND của xã Nghĩa Lâm**: áp dụng cho Gia Viên **theo xác nhận của người dùng**, không diễn đạt thành quyết định ban hành bởi Gia Viên. Tệp PDF nằm trong thư mục Gia Viên và được đóng gói vào container.
- Các mẫu/tiêu chí/quy tắc đánh giá và **371 mã công việc** đang có trong DB Gia Viên; không xóa hay thay thế danh mục cũ. Bộ tiêu chí riêng Nguyễn Hữu Tùng vẫn nằm trong dữ liệu DB hiện có.
- Danh sách cán bộ Gia Viên từ DB; nhiệm vụ và minh chứng từ DB. Nội dung minh chứng được chia đoạn, không cắt bỏ phần còn lại sau 12.000 ký tự. Liên kết minh chứng chỉ lưu URI nếu là nguồn ngoài; không phát đường dẫn tệp nội bộ cho chatbot.

Knowledge được lưu trong `knowledge_chunks` với mã nguồn, loại, tiêu đề, trang/quan hệ, nội dung và vectơ 1024 chiều; PostgreSQL có GIN cho từ khóa và HNSW cho vectơ. Minh chứng tải lên còn có chỉ mục `document_chunks`; bản tải lên mới có nhãn mô hình `voyageai/voyage-4` để có thể tra cứu ngay trong khi chờ đồng bộ đầy đủ. Vectơ BGE-M3 cũ không được trộn vào tìm kiếm vectơ Voyage. Quan hệ đồ thị của nhiệm vụ được cập nhật sau khi giao/sửa việc. Bảng nghiệp vụ SQL vẫn là nguồn chuẩn. Chỉ mục có thể cũ sau khi chỉnh sửa/xóa dữ liệu; hãy chạy lại lệnh đồng bộ sau những thay đổi như vậy. Dữ liệu nhiệm vụ được kiểm quyền theo SQL ở mỗi lượt hỏi, kể cả khi chỉ mục chưa được cập nhật.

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

Lệnh dùng `OPENAI_API_KEY` OpenRouter hiện có và kết nối Internet để gọi OpenRouter Embeddings API; đồng bộ toàn bộ còn tải Nghị định 335. OCR của PDF scan gọi PaddleOCR-VL 1.6 qua `OCR_API_URL` (mặc định Docker: `http://host.docker.internal:9292`); cần khởi động service OCR trước. Bản Nghị định 335 hiện là PDF scan 29 trang nên lần đồng bộ đầu có thể mất nhiều phút. Cache OCR được lưu trong `/app/storage/imports/ocr_cache` theo hash PDF và phiên bản model. Nếu một trang vẫn không đọc được, lệnh báo lỗi thay vì ghi knowledge rỗng. Không dùng embedding giả cho chatbot Gia Viên. Không chạy đồng bộ trong mỗi lần khởi động container để tránh chặn healthcheck.

Nhúng lại các chunk **đã có trong DB** (không OCR/tải PDF/đồng bộ đồ thị):

```bash
cd backend
python -m scripts.reembed_corpus --dry-run
python -m scripts.reembed_corpus
python -m scripts.reembed_corpus --dry-run
python -m scripts.test_embedding_search "Tiêu chí chấm KPI là gì?"
```

Lệnh chạy theo lô 16 và commit từng lô; nếu gián đoạn có thể chạy lại, các chunk đã mang nhãn `voyageai/voyage-4` sẽ được bỏ qua. Lệnh test chỉ đọc DB và in tiêu đề gần nhất, không kiểm tra toàn bộ luồng phân quyền/LLM của chatbot. Chỉ dùng `python -m scripts.sync_chatbot_knowledge` khi cần tạo/cập nhật nguồn tri thức, không cần cho việc nhúng lại corpus cũ.

## Nhật ký file thay đổi

| File | Logic |
| --- | --- |
| `backend/db/models/rag.py`, `backend/db/models/__init__.py`, `backend/migrations/006_add_chatbot_knowledge.py`, `backend/migrations/008_expand_knowledge_title.py` | Bảng tri thức, chỉ mục và cột tiêu đề TEXT để giữ tên tiêu chí dài. |
| `backend/services/chatbot_knowledge_service.py` | Đọc nguồn, OCR PDF scan có cache theo hash, chia đoạn, nhúng theo lô, đồng bộ đồ thị, tìm kiếm lai có ACL. |
| `backend/scripts/sync_chatbot_knowledge.py` | Lệnh đồng bộ kiến thức toàn bộ. |
| `backend/ai_layer/rag/embedding_client.py`, `backend/ai_layer/rag/pgvector_store.py`, `backend/ai_layer/rag/kuzu_graph_store.py` | OpenRouter Voyage-4 để index, Voyage-4-lite để query, đánh dấu mô hình minh chứng, thêm quan hệ người giao việc. |
| `backend/services/chatbot_service.py`, `backend/ai_layer/prompts/chatbot_copilot_prompt.txt` | Luồng chào nhanh, biểu mẫu, truy xuất và câu trả lời giới hạn quyền. |
| `backend/services/task_service.py`, `backend/api/routes/tasks.py`, `backend/api/routes/chatbot.py` | Dùng chung kiểm tra quyền giao việc; API tạo nhiệm vụ sau xác nhận hội thoại. |
| `backend/core/config.py`, `backend/Dockerfile`, `.dockerignore`, `compose.yaml` | Đường dẫn và đóng gói Quyết định 283, cache mô hình trong Docker. |
| `backend/.env`, `backend/.env.example`, `.env.docker`, `.env.docker.example` | Bật embedding thực và dùng `OPENAI_API_KEY` OpenRouter cho môi trường Gia Viên. |
| `frontend/src/api/chatbotApi.js`, `frontend/src/pages/CopilotChatPage.jsx`, `frontend/src/components/ChatBox.jsx` | Giao diện form giao việc, thông báo lỗi và nhãn nguồn. |
| `README.md`, `CHATBOT.md` | Hướng dẫn vận hành và nhật ký thay đổi. |
| `backend/tests/test_chatbot_scope.py` | Kiểm tra ACL người giao/người nhận, câu chào nhanh và quyền biểu mẫu. |
| `backend/db/models/kpi.py`, `backend/migrations/007_expand_kpi_criterion_name.py` | Giữ nguyên tên tiêu chí riêng dài 530 ký tự của Nguyễn Hữu Tùng; không cắt dữ liệu nguồn. |

## Kiểm tra đã thực hiện

- `python -m compileall -q giavien/backend`: đạt.
- `npm run build` trong `giavien/frontend`: đạt, Vite chỉ cảnh báo kích thước bundle.
- `docker compose --env-file .env.docker config --quiet` trong `giavien`: đạt.
- Ghi chú kiểm thử lịch sử: trong conda `kpi` đã từng kết nối DB thật, chạy migration 006 và xác nhận bảng cùng ba chỉ mục; 38 bài kiểm thử BE đạt tại thời điểm đó. OCR đã trích được trang đầu PDF Nghị định 335 scan thật (giữ số trang). Trạng thái DB hiện tại cần kiểm tra lại trước khi vận hành.
- Cấu hình Docker/Nginx Gia Viên đã chuyển sang HTTP cổng 81, bỏ SSL/cổng 444; `nginx -t` và `docker compose config --quiet` đều đạt.
