# Chat nội bộ 1–1

Mở tính năng bằng biểu tượng bong bóng chat trên header. Danh sách bật xuống
hiển thị tất cả đồng nghiệp cùng ban, tìm theo tên và lọc các cuộc trò chuyện chưa
đọc. Chọn đồng nghiệp mở khung chat bên phải, không chuyển khỏi trang đang làm
việc; nút mở rộng đưa tới `/internal-chat?conversation=ID`. Mục chat đã được bỏ
khỏi menu bên trái. Biểu tượng header và từng đồng nghiệp có badge đỏ cho cuộc
trò chuyện chưa đọc; chỉ đánh dấu đọc khi tin nhắn hiện trong khung đang mở.

Tính năng dành cho tài khoản nhân sự đã kích hoạt, có phòng ban.
Hai người chỉ trò chuyện khi còn thuộc cùng phòng ban của hội thoại. Admin kỹ
thuật không có quyền chat. Phân quyền này độc lập với quyền KPI và giao việc.

## Chạy local

Database dùng PostgreSQL hiện có, không nhập lại nhân sự. Áp dụng migration một lần
từ thư mục `backend`, trong environment `kpi`:

```powershell
python migrations/009_create_internal_chat.py
python migrations/010_create_chat_attachments.py
python main.py
```

Terminal khác, tại `frontend`:

```powershell
npm run dev
```

Mở `http://localhost:5192/internal-chat`. Trong trang Quản trị, cấu hình email/mật
khẩu và kích hoạt hai hồ sơ nhân sự **cùng phòng ban**. Dùng hai trình duyệt hoặc
một cửa sổ thường và một cửa sổ ẩn danh để đăng nhập hai tài khoản. Hai tab thường
cùng origin chia sẻ localStorage, nên không dùng chúng để đăng nhập hai người khác
nhau. Nhiều tab của cùng một người được hỗ trợ, tối đa 5 kết nối.

Vite proxy `/api` và `/ws` về backend 8018. Nếu frontend và backend chạy khác
origin, đặt `VITE_INTERNAL_CHAT_WS_URL=ws://HOST:8018/ws/internal-chat` (dùng `wss://`
trên HTTPS), cùng `VITE_API_BASE_URL` và `CORS_ORIGINS` tương ứng.

## Chạy Docker

```powershell
docker compose --env-file .env.docker up -d --build
```

Entrypoint tự áp dụng migration 009 và 010. Mở `http://localhost:81/internal-chat`.
Nginx đã proxy WebSocket `/ws/` tới backend 8018. Backend phải chạy **1 worker,
1 replica**; cần broker/pub-sub trước khi mở rộng. Cấu hình thực tế dùng cổng 81
và 8018, khác ví dụ 80/8017 trong tài liệu đề xuất ban đầu.

## Dữ liệu và hợp đồng

- `chat_conversations`: `department_id`, cặp `user_low_id < user_high_id`, unique
  theo phòng ban và cặp người dùng. Hai khóa ngoại thay cho bảng participant để
  DB bảo đảm mỗi DIRECT có đúng hai người. MVP chưa tạo phòng nhóm.
- `chat_messages`: nội dung text thuần tối đa 2.000 ký tự, UTC, unique
  `(sender_id, client_message_id)`. Retry cùng mã nhưng khác nội dung bị từ chối.
- `chat_user_states`: watermark đọc tăng dần. Không hiển thị trạng thái “đã đọc”.
- Chuyển phòng hoặc khóa tài khoản thu hồi quyền các kết nối đang mở. Không xóa
  tin cũ; API xóa vĩnh viễn tài khoản có hội thoại trả 409, hướng dẫn vô hiệu hóa.
- Script `import_personnel.py` vốn reset dữ liệu bằng TRUNCATE CASCADE sẽ xóa cả
  chat nếu chạy lại; không dùng script đó để khởi động ứng dụng hằng ngày.

Trong khung chat, nút **Tài liệu** mở kho tài liệu đã chia sẻ của hai người:
tìm theo tên, lọc PDF/DOCX/XLSX/PPTX/TXT/CSV, xem người gửi/ngày gửi, xem trước và
tải xuống. API phân trang độc lập với lịch sử tin nhắn, nên tìm được cả tệp cũ
chưa tải trong khung chat. Tệp bị dọn do vượt hạn mức không còn trong kho này.

REST dưới `/api/internal-chat`: GET `colleagues`, GET `conversations`, POST
`direct` (`target_user_id`), GET `conversations/{id}/messages`
(`before_id` **hoặc** `after_id`, `limit` 1–100, mặc định 30), POST
`conversations/{id}/read` (`last_read_message_id`). Danh bạ chỉ trả tên, avatar,
chức danh và ID của đồng nghiệp hợp lệ.

GET `conversations/{id}/attachments` trả `{files, has_more, next_before_id}`;
tham số `q` (tên tệp, tối đa 160 ký tự), `file_type` (pdf/docx/xlsx/pptx/txt/csv),
`before_id`, `limit` 1–100 (mặc định 30). Tệp mới nhất đứng trước, bỏ qua tệp đã
xóa, dùng cùng kiểm tra quyền thành viên/phòng ban như lịch sử và tải tệp. Mỗi
tệp có thêm `sender_id`, `sender_name`, `created_at`; không trả khóa lưu trữ.

WebSocket `/ws/internal-chat`: gửi `{ "type": "auth", "token": "JWT" }` trong
5 giây đầu. Không gửi token trong URL. Server kiểm tra Origin, JWT và tài khoản
trước khi trả `auth.ok`. Các event tiếp theo được validate độc lập:

```json
{"type":"subscribe","conversation_id":1}
{"type":"message.send","conversation_id":1,"client_message_id":"UUID","body":"Chào bạn"}
{"type":"typing.start","conversation_id":1}
{"type":"typing.stop","conversation_id":1}
{"type":"unsubscribe","conversation_id":1}
{"type":"heartbeat"}
```

Server trả `message.ack` sau commit và phát `message.new` tới mọi kết nối của hai
người còn quyền. Typing chỉ tới người đã subscribe, hết hạn sau 5 giây, không lưu
nội dung bản nháp. Kiểm tra quyền mỗi hành động và trước broadcast; kiểm tra lại
socket nhàn rỗi mỗi 5 giây. Thay đổi tài khoản qua API Quản trị kích hoạt kiểm tra
ngay. Giới hạn frame 16 KiB, 20 lần gửi/10 giây và 100 sự kiện/10 giây mỗi user.

Frontend reconnect với backoff và jitter, lấy các trang `after_id` để bù tin đã
lỡ, retry cùng UUID và gộp ACK/broadcast để tránh trùng. Bản nháp và tin chưa ACK
giữ trong RAM khi reconnect; tải lại trang sẽ mất bản nháp/tin chưa lưu. Giao diện
chỉ tự cuộn khi ở gần cuối; đọc tin cũ có nút “Có tin nhắn mới”.

## Gửi tài liệu văn phòng

- Nút **Đính kèm tài liệu** cho chọn tối đa 20 tệp PDF, DOCX, XLSX, PPTX, TXT,
  CSV. Không nhận ảnh, Office dạng cũ DOC/XLS, tệp có macro hoặc đối tượng OLE
  nhúng. Hình nằm trong tài liệu Office/PDF được phép. TXT/CSV dùng UTF-8 hoặc
  UTF-16 có BOM. Tổng nội dung tệp mỗi lần gửi tối đa **100.000.000 byte**.
- Hạn mức chung hai người trong một hội thoại là **1.000.000.000 byte**. Chỉ khi
  tổng vượt mức này, backend xóa từng tệp cũ nhất đến khi tổng còn tối đa
  **200.000.000 byte**; ưu tiên giữ tệp mới. Việc xóa áp dụng toàn bộ tệp, không
  cắt nội dung, nên dung lượng còn lại có thể nhỏ hơn 200 MB. Không có banner
  cố định về quy tắc dọn dung lượng. Tin nhắn cũ vẫn giữ tên/dung lượng tệp và
  trạng thái đã xóa, không còn nút xem/tải.
- Mỗi lần gửi có UUID; thử lại khi lỗi mạng giữ nguyên UUID và so sánh SHA-256,
  tên, dung lượng, nội dung chú thích để không tạo bản sao. Frontend giữ các tệp
  đang chọn trong bộ nhớ của trang; chuyển hội thoại hoặc F5 sẽ bỏ lựa chọn.
- File được stream từ multipart ra kho riêng tại `STORAGE_DIR/internal-chat`,
  không đưa nội dung file vào PostgreSQL. Bảng `chat_attachments` lưu metadata,
  hash và dấu xóa; không trả đường dẫn hoặc khóa lưu nội bộ cho client.
  Docker dùng volume `backend_storage` hiện có để giữ file qua lần tạo lại container.
- API mới:
  - `POST /api/internal-chat/conversations/{id}/attachments`: multipart `files`
    (lặp được), `client_message_id` (UUID), `body` (tùy chọn).
  - `GET /api/internal-chat/attachments/{id}/download`: file gốc dưới dạng
    attachment, yêu cầu Bearer JWT.
  - `GET /api/internal-chat/attachments/{id}/preview`: PDF inline cho PDF/Office,
    JSON văn bản/bảng cho TXT/CSV; yêu cầu Bearer JWT. Mỗi request kiểm tra lại
    quyền phòng ban, kể cả khi bản PDF đã nằm trong cache.
- WebSocket phát `message.new` kèm `attachments` sau khi commit. Khi dọn file,
  phát `attachments.pruned` với `conversation_id`, `through_id`. API danh sách
  hội thoại trả `attachments_pruned_through_id` để đồng bộ dấu xóa sau reconnect;
  ACK hoặc lịch sử đến chậm không thể khôi phục nút tải của file đã xóa.
- Nút con mắt hiển thị PDF bằng PDF.js, có chuyển trang, thu phóng và tự vừa chiều
  rộng. PDF dùng **đúng byte của file gốc**, hiển thị cả ảnh/bản scan và tất cả
  trang. DOCX/XLSX/PPTX được xuất sang PDF bằng bộ dựng trang Office, giữ trang,
  bảng, màu, hình ảnh và phông chữ; Excel theo thiết lập vùng in/lề/tỷ lệ trong
  workbook. TXT/CSV vẫn xem dưới dạng chữ/bảng vì không có bố cục trang Office.
  Preview không sửa file gốc.
- Windows tự chọn Microsoft Office nếu đã cài; xuất bằng Word/Excel/PowerPoint
  chạy ẩn, chỉ sử dụng tiến trình mới riêng cho tác vụ. Phiên Office người dùng
  đang mở không bị sửa/đóng. Tài liệu được mở read-only, macro bị tắt. Tài liệu
  có dữ liệu nhúng liên kết từ bên ngoài cần nhúng đầy đủ vào file để preview.
  Docker/Linux
  dùng LibreOffice headless với profile riêng. Để chọn rõ engine, cấu hình
  `CHAT_OFFICE_ENGINE=auto|msoffice|libreoffice`; đường dẫn tùy chọn
  `CHAT_LIBREOFFICE_PATH`. Nếu máy local không có Office, cài LibreOffice
  (Linux cần fontconfig); Dockerfile đã bổ sung LibreOffice và fontconfig.
- Kiểm tra phông đang dùng trước khi chuyển đổi, báo tên phông thiếu thay vì tự
  thay phông. Windows dùng phông đã cài trong hệ điều hành. Với Docker, đặt các
  file font TTF/OTF/TTC tương ứng vào `backend/fonts/` trước khi build; gồm đủ bản
  thường/đậm/nghiêng. Caudex được đóng gói sẵn đủ bốn kiểu trong
  `backend/fonts/caudex/` cùng giấy phép SIL OFL. Windows cài cho tài khoản hiện tại
  bằng `powershell -NoProfile -ExecutionPolicy Bypass -File backend/scripts/install_chat_fonts.ps1`;
  Docker cần build lại backend để nhận phông. File font local đặt trực tiếp trong
  `backend/fonts/` được bỏ qua trong Git. Phông PDF được nhúng
  khi xuất (Word/PowerPoint dùng PDF/A); PDF.js đóng gói font chuẩn, CMap và bộ
  giải mã ảnh vào ứng dụng, không phụ thuộc dịch vụ xem tài liệu bên ngoài.
  Frontend cần Node 22.13+; Docker frontend đã chuyển sang Node 22.
- Mục tiêu của Office preview là bản **Print/Export PDF**. Khớp đầy đủ phông là
  điều kiện cần; LibreOffice có thể xử lý một số tính năng đặc thù Microsoft
  Office khác với Office gốc. Khi cần độ khớp cao nhất cho tài liệu Microsoft,
  dùng engine Microsoft Office trên Windows và kiểm tra bộ tài liệu thực tế.
- Cache PDF trong `STORAGE_DIR/internal-chat/previews`, tối đa khoảng 200 MB toàn
  backend, dọn bản ít dùng trước. Cache là dữ liệu tái tạo, tách khỏi hạn mức file
  gốc của hội thoại và bị xóa cùng tệp gốc. Bản xuất riêng tối đa 100 MB. Các lần
  xem tiếp theo dùng lại PDF đã tạo để ổn định bố cục và giảm thời gian chờ.
- Parser TXT/CSV và kiểm tra PDF chạy ở tiến trình riêng: tối đa 15 giây thực tế,
  10 giây CPU, 512 MiB bộ nhớ. Xuất Office giới hạn 90 giây thực tế mặc định
  (`CHAT_PREVIEW_TIMEOUT_SECONDS`, 15–180), 60 giây CPU và 2 GiB mỗi tiến trình.
  Job Object trên Windows/nhóm tiến trình trên Linux dừng các tiến trình chuyển
  đổi khi quá hạn. Tối đa hai request preview, các lần xuất Office được xếp tuần
  tự; upload vẫn tối đa hai lượt đồng thời. Preview lỗi vẫn tải được bản gốc.
- Backend giới hạn cả request multipart và tổng byte file; kiểm tra nội dung
  PDF/ZIP Office/văn bản thay vì chỉ tin đuôi hoặc MIME. ZIP Office giới hạn
  20.000 thành phần, 512 MiB sau giải nén; phần XML quá lớn có thể không preview được.
  Nginx chấp nhận multipart tới 101 MiB để có chỗ cho header, backend vẫn áp
  dụng giới hạn file 100 MB chính xác.
- Khóa hàng hội thoại khi ghi và tính hạn mức để hai người gửi đồng thời không
  làm sai tổng. Upload/transaction thất bại giữ file cũ. Commit dấu xóa trước,
  sau đó dọn file vật lý bằng background task; lặp lại mỗi 60 giây nếu file đang
  được tải trên Windows. Backend cũng dọn UUID không có metadata, cũ hơn một
  ngày, để xử lý file thừa khi tiến trình bị dừng đột ngột. Sao lưu/khôi phục
  database cần đi cùng kho file.

## Kiểm thử

Backend integration dùng PostgreSQL thật trong schema tạm UUID; tự dọn schema
sau kiểm thử, không thay đổi bảng hay tài khoản ứng dụng:

```powershell
cd backend
$env:INTERNAL_CHAT_TEST_POSTGRES='1'
python -m unittest tests.test_internal_chat tests.test_permissions tests.test_chatbot_scope -v
```

Tài khoản database cần quyền tạo/xóa schema trong database dev. Không bật biến
trên khi chạy test ở database production.

```powershell
cd frontend
npm test
npm run build
```

Có thể chạy kiểm tra tự động hai phiên Chrome sau khi build (trong `backend`):

```powershell
python scripts/smoke_test_internal_chat_browser.py
```

Script dùng schema tạm, chạy Chrome ẩn, kiểm tra realtime/typing, reconnect, F5,
hiển thị text an toàn và độ rộng mobile. Nếu Chrome ở đường dẫn khác, đặt biến
`CHAT_TEST_CHROME` tới file executable của Chrome hoặc Edge.

Kiểm tra hai trình duyệt: nhắn tin, nhập/dừng nhập, F5, offline/reconnect, mở nhiều
tab, cuộn đọc tin cũ. Thử tài khoản khác phòng, admin, user bị khóa và chuyển phòng.
Mục tiêu độ trễ/load trong `chat.docx` vẫn cần đo trên môi trường triển khai thực.
