# Project Knowledge

Tài liệu này phản ánh source sau đợt chuẩn hóa dữ liệu nhân sự
phường Gia Viên.

## 1. Luồng hệ thống

```text
React + Ant Design
  -> FastAPI routes
  -> services / repositories
  -> PostgreSQL + pgvector
  -> local uploads + KùzuDB
  -> LLM cho phân tích, giải thích, hội thoại và báo cáo
```

PostgreSQL là nguồn dữ liệu chuẩn. KùzuDB là graph index phục vụ truy hồi quan hệ, không thay thế dữ liệu nghiệp vụ PostgreSQL.

## 2. Backend

### Entry và core

| File | Vai trò |
| --- | --- |
| `backend/main.py` | Tạo FastAPI app, CORS, đăng ký router và chạy Uvicorn. |
| `core/config.py` | Nơi duy nhất cấu hình DB, AI, JWT, storage, đường dẫn XLS và tổ chức. |
| `core/deps.py` | Thành phần lấy người dùng hiện tại và kiểm tra JWT. |
| `core/security.py` | Hash/verify mật khẩu và tạo access token. |
| `core/organization.py` | Các mẫu chức vụ, gồm mẫu KPI cá nhân chỉ dành cho Nguyễn Hữu Tùng. |
| `core/permissions.py` | Quyền xem, giao việc và chấm điểm theo cấp và đơn vị. |
| `core/logging.py` | Cấu hình log ứng dụng. |

### Routes

| File | Vai trò |
| --- | --- |
| `api/routes/auth.py` | Đăng nhập, lấy danh tính, đổi mật khẩu và danh sách người có thể giao việc. |
| `api/routes/users.py` | Hồ sơ cán bộ, cấu hình tài khoản, vai trò, kích hoạt và reset mật khẩu. |
| `api/routes/departments.py` | Tổ chức gốc, danh sách đơn vị và nhân sự theo phạm vi quyền. |
| `api/routes/tasks.py` | Tạo, đọc, cập nhật nhiệm vụ, phân công, tiến độ, trạng thái và chấm kết quả. |
| `api/routes/evidences.py` | Tải lên, truy vấn và phân tích minh chứng trong phạm vi quyền. |
| `api/routes/kpi.py` | Bảng tổng hợp, sơ đồ nhiệt, hồ sơ, xếp hạng, tiêu chí và tính lại KPI. |
| `api/routes/chatbot.py` | Nhận câu hỏi Copilot của người dùng đã xác thực. |
| `api/routes/conversations.py` | Tạo, đọc và đánh dấu xóa hội thoại thuộc người dùng hiện tại. |
| `api/routes/reports.py` | Sinh, đọc và cập nhật báo cáo theo phạm vi tổ chức/đơn vị. |

### Services và repository

| File | Vai trò |
| --- | --- |
| `services/task_service.py` | Nghiệp vụ tạo/cập nhật nhiệm vụ và phân công. |
| `services/evidence_service.py` | Điều phối lưu tệp, trích xuất, lập chỉ mục RAG và phân tích AI. |
| `services/file_storage.py` | Lưu tệp tải lên an toàn vào kho cục bộ. |
| `services/extractor.py` | Bộ trích xuất độc lập được giữ lại vì chưa xác nhận hợp nhất. |
| `services/kpi_engine.py` | Tính KPI bằng quy tắc; không gọi LLM để quyết định điểm. |
| `services/kpi_template_service.py` | Đồng bộ mẫu chức vụ chung và mẫu riêng của Nguyễn Hữu Tùng. |
| `services/chatbot_service.py` | Xác định ý định, dữ liệu đúng phạm vi, GraphRAG, câu lệnh và bộ nhớ hội thoại. |
| `services/report_service.py` | Tổng hợp số liệu PostgreSQL và điều phối sinh báo cáo. |
| `services/personnel_import_service.py` | Đọc XLSX/DOCX, thay dữ liệu cũ, tạo 6 đơn vị/73 cán bộ và đồng bộ KùzuDB. |
| `repositories/conversation_repository.py` | Tạo, đọc, cập nhật, xóa hội thoại, tin nhắn và bản tóm tắt. |

### Database

| File | Vai trò |
| --- | --- |
| `db/database.py` | SQLAlchemy engine/session và pgvector extension. |
| `db/init_db.py` | Tạo extension và các bảng còn thiếu, không drop dữ liệu. |
| `db/models/departments.py` | Tổ chức gốc và các đơn vị thuộc UBND phường. |
| `db/models/users.py` | Hồ sơ nhân sự, tài khoản, chức vụ và cấp quyền. |
| `db/models/tasks.py` | Nhiệm vụ và phân công. |
| `db/models/evidences.py` | Tệp minh chứng và kết quả AI. |
| `db/models/kpi.py` | Mẫu KPI, tiêu chí, loại văn bản và điểm số. |
| `db/models/rag.py` | Đoạn văn và vectơ nhúng pgvector. |
| `db/models/chat.py` | Nhật ký trò chuyện, hội thoại, tin nhắn và bản tóm tắt. |
| `db/models/reports.py` | Báo cáo được lưu. |
| `migrations/001_create_conversations.py` | Thêm bảng hội thoại. |
| `migrations/002_add_reports_updated_at.py` | Thêm thời điểm cập nhật report. |
| `migrations/003_add_village_personnel_fields.py` | Thêm unit type và trường hồ sơ XLS. |

### AI và RAG

| File | Vai trò |
| --- | --- |
| `ai_layer/llm_client.py` | Trình kết nối tương thích OpenAI và phương án dự phòng không bịa dữ liệu khi thiếu khóa. |
| `ai_layer/evidence_analyzer.py` | Phân tích nội dung minh chứng bằng câu lệnh AI. |
| `ai_layer/kpi_explainer.py` | Chỉ giải thích kết quả của bộ quy tắc. |
| `ai_layer/report_generator.py` | Sinh nội dung báo cáo. |
| `ai_layer/report_docx_renderer.py` | Kết xuất báo cáo sang DOCX. |
| `ai_layer/rag/document_loader.py` | Trích xuất PDF, DOCX, TXT, XLS và XLSX. |
| `ai_layer/rag/chunker.py` | Chia văn bản thành các đoạn. |
| `ai_layer/rag/embedding_client.py` | Tạo vectơ nhúng 1024 chiều hoặc dùng bge-m3. |
| `ai_layer/rag/pgvector_store.py` | Ghi và tìm cosine similarity trong PostgreSQL. |
| `ai_layer/rag/kuzu_graph_store.py` | Schema, node, relation và graph query KùzuDB. |
| `ai_layer/rag/graph_rag_service.py` | Lập chỉ mục minh chứng và ghép ngữ cảnh vectơ/đồ thị. |
| `ai_layer/prompts/*.txt` | Câu lệnh hệ thống/người dùng tách khỏi mã nguồn Python. |

### Scripts

| File | Vai trò |
| --- | --- |
| `scripts/import_personnel.py` | Thay và nhập dữ liệu nhân sự từ các tệp đã cấu hình. |
| `scripts/create_admin.py` | Tạo/cập nhật quản trị viên từ biến môi trường. |
| `scripts/sync_kpi_templates.py` | Đồng bộ các mẫu KPI chức vụ. |
| `scripts/migrate_reports_to_blocks.py` | Chuyển báo cáo cũ sang cấu trúc khối khi cần. |
| `scripts/smoke_test_api.py` | Kiểm tra nhanh API thủ công. |

## 3. Frontend

| Nhóm file | Vai trò |
| --- | --- |
| `main.jsx`, `App.jsx` | Bootstrap React, router và provider. |
| `contexts/AuthContext.jsx` | Token, identity, login và logout. |
| `layouts/AppLayout.jsx` | Header, sidebar, menu theo quyền và outlet. |
| `api/client.js` | Axios base URL, bearer token và xử lý 401. |
| `api/*Api.js` | Client theo từng domain: auth, user, task, evidence, KPI, chatbot, conversation, report, admin. |
| `pages/LoginPage.jsx` | Đăng nhập email/mật khẩu thật; không còn user demo. |
| `pages/DashboardPage.jsx` | Bảng tổng hợp theo phạm vi tổ chức, đơn vị hoặc cá nhân. |
| `pages/HeatmapPage.jsx` | Cây tổ chức và KPI các đơn vị. |
| `pages/EmployeeProfilePage.jsx` | Toàn bộ hồ sơ XLS, task và KPI cán bộ. |
| `pages/TasksPage.jsx` | Nhiệm vụ nhận/giao và chấm assignment. |
| `pages/EvidencesPage.jsx`, `EvidenceAnalysisPage.jsx` | Upload, danh sách và kết quả phân tích minh chứng. |
| `pages/KpiEvaluationPage.jsx`, `KpiScoringPage.jsx` | Xem kết quả rule engine và chấm người thuộc quyền. |
| `pages/CopilotChatPage.jsx` | Hội thoại nhiều phiên thuộc user đăng nhập. |
| `pages/ReportsPage.jsx` | Sinh, xem và chỉnh báo cáo. |
| `pages/AdminPage.jsx` | Gán email/mật khẩu và kích hoạt hồ sơ đã import. |
| `components/Conversation*.jsx`, `ChatBox.jsx` | Sidebar và vùng chat. |
| `components/TaskTable.jsx`, `EvidenceTable.jsx` | Bảng nghiệp vụ dùng lại. |
| `components/OrgHeatmap.jsx` | Cây tổ chức tương tác. |
| `components/Kpi*.jsx`, `StatCard.jsx` | Biểu đồ và chỉ số; không dùng số liệu demo. |
| `components/Report*.jsx` | Preview và editor báo cáo. |
| `components/ProtectedRoute.jsx` | Chặn route chưa đăng nhập hoặc thiếu quyền. |
| `components/FloatingCopilot.jsx` | Truy cập Copilot nhanh. |
| `styles/theme.css` | Theme và responsive layout toàn ứng dụng. |
| `utils/formatters.js` | Nhãn tiếng Việt và format trạng thái/KPI. |

## 4. Dữ liệu import

Import hiện tạo 1 tổ chức, 6 đơn vị và 73 hồ sơ từ
`chuẩn DS chấm công P.GV.xlsx`. Email, mật khẩu và các trường hồ sơ không có
trong nguồn không được suy luận; quản trị viên cấu hình sau khi import.

## 5. File đã loại bỏ

- JSON debug và `backend/package-lock.json`: không được runtime sử dụng.
- Seed demo, seed password và importer tổ chức Sở cũ: tạo dữ liệu giả hoặc dùng schema cũ.
- Ba Excel KPI cũ và Excel tổ chức Sở cũ: không còn là nguồn dữ liệu được phê duyệt.
- Ba script tạo DOCX một lần: công cụ tạo tài liệu ngoài runtime.
- Docker `pdf-service`: trỏ tới thư mục không tồn tại và không thuộc kiến trúc hiện tại.

`services/extractor.py` chưa bị xóa vì có phần chức năng trùng `document_loader.py` nhưng chưa được xác nhận hợp nhất.
