# AI KPI Copilot - UBND phường Gia Viên

Hệ thống quản lý cán bộ, nhiệm vụ, minh chứng và đánh giá KPI cho
UBND phường Gia Viên.

## Dữ liệu chính thức

- Danh sách 73 người: `chuẩn DS chấm công P.GV.xlsx`.
- `DS phường Gia Viên.xlsx` chỉ là tệp tham chiếu, không được dùng để thêm
  người ngoài phạm vi 73 hồ sơ đã xác nhận.
- Tiêu chí và 371 mã công việc: `DM công việc gửi kèm QĐ 15.6.xlsx`.
- `Bản đánh giá cá nhân -  Đ.c Tùng Trp KT.docx` là nguồn mẫu KPI
  100 điểm chỉ dành cho Nguyễn Hữu Tùng, Trưởng phòng Kinh tế.
- Tiêu đề Trung tâm Phục vụ HCC trong bảng chấm công là nhóm/địa điểm;
  đơn vị chính của từng người được xác định theo chức vụ ghi tại từng dòng.
- PostgreSQL lưu dữ liệu nghiệp vụ và vector; KùzuDB lưu quan hệ GraphRAG.
- KPI do `KPIEngine` tính theo quy tắc, LLM chỉ phân tích và giải thích.

## Phân quyền giao việc

| Nhóm | Được giao việc cho |
| --- | --- |
| Quản trị viên | Không giao việc nghiệp vụ; chỉ quản trị tài khoản |
| Lãnh đạo UBND phường | Tuyến trực tiếp đã cấu hình; với đơn vị chưa có trưởng thì gồm cả phó và chuyên viên |
| Trưởng đơn vị | Phó trưởng đơn vị và chuyên viên trong đơn vị mình |
| Phó trưởng đơn vị | Chuyên viên trong đơn vị mình |
| Chuyên viên | Không có quyền giao việc |

## Chạy PostgreSQL riêng cho Gia Viên

Từ thư mục `giavien`, tạo `.env.docker` từ mẫu và đặt mật khẩu PostgreSQL.
Docker chỉ mở PostgreSQL trên `127.0.0.1:5435`; tên cơ sở dữ liệu là
`kpi_gia_vien`. Cơ sở dữ liệu Nghĩa Lâm giữ nguyên cấu hình cũ.

```bash
cp .env.docker.example .env.docker
# Sửa POSTGRES_PASSWORD trong .env.docker trước khi chạy.
docker compose --env-file .env.docker up -d postgres
```

## Cài backend

```bash
conda create -n kpi python=3.10 -y
conda activate kpi
cd backend
pip install -r requirements.txt
cp .env.example .env
# Sửa mật khẩu trong DATABASE_URL cho giống POSTGRES_PASSWORD của .env.docker.
```

Khi chạy backend trên máy, `DATABASE_URL` trỏ tới
`localhost:5435/kpi_gia_vien`. Để triển khai toàn bộ bằng container, xem
[DOCKER.md](DOCKER.md).

Khởi tạo schema, migration và nhập dữ liệu:

```bash
python -m db.init_db
python migrations/001_create_conversations.py
python migrations/002_add_reports_updated_at.py
python migrations/003_add_village_personnel_fields.py
python migrations/004_add_commune_kpi_structure.py
python migrations/005_add_monthly_kpi_workflow.py
python migrations/006_add_chatbot_knowledge.py
python migrations/007_expand_kpi_criterion_name.py
python migrations/008_expand_knowledge_title.py
python scripts/import_personnel.py
python scripts/create_admin.py
python -m scripts.sync_chatbot_knowledge
```

Import là thao tác thay dữ liệu tổ chức có chủ đích. Script kiểm tra đủ 73
người, 371 mã công việc, 30 điểm tiêu chí chung và 23 tiêu chí riêng
của Nguyễn Hữu Tùng trước khi xóa dữ liệu cũ.

## Tạo tài khoản

Khai báo tài khoản quản trị trong `backend/.env`:

```dotenv
BOOTSTRAP_ADMIN_NAME=Quản trị viên hệ thống
BOOTSTRAP_ADMIN_EMAIL=admin@example.gov.vn
BOOTSTRAP_ADMIN_PASSWORD=mat-khau-toi-thieu-8-ky-tu
```

Chạy `python scripts/create_admin.py`. Để cấp tài khoản cho cán bộ, đăng nhập
bằng quản trị viên, mở màn `Quản trị`, chọn đúng hồ sơ đã import, bổ sung email
và mật khẩu rồi kích hoạt. Không tạo lại hồ sơ cán bộ.

## Chạy ứng dụng

Backend tại cổng `8018`:

```bash
conda activate kpi
cd backend
python main.py
```

Frontend tại cổng `5192`:

```bash
cd frontend
npm ci
npm run dev
```

- API docs: <http://localhost:8018/docs>
- Frontend: <http://localhost:5192>

## Chạy bằng Docker Compose

```bash
cp .env.docker.example .env.docker
# Cập nhật mật khẩu, JWT secret và API key trong .env.docker.
docker compose --env-file .env.docker build --pull
docker compose --env-file .env.docker up -d
```

Với database mới, cần import dữ liệu chính thức và tạo admin một lần theo
[hướng dẫn triển khai Docker](DOCKER.md#4-khởi-tạo-lần-đầu).
Truy cập Docker trực tiếp qua `http://localhost:81`; cấu hình này không dùng SSL.

## Cấu hình AI

```dotenv
OPENAI_API_KEY=your-openrouter-key
OPENAI_MODEL=openai/gpt-4o-mini
OPENAI_BASE_URL=https://openrouter.ai/api/v1
```

Không có API key, hệ thống dùng client fallback và không tạo số liệu nghiệp vụ
giả. Chatbot Gia Viên yêu cầu `USE_REAL_EMBEDDINGS=true` và dùng `OPENAI_API_KEY`
OpenRouter hiện có; `voyageai/voyage-4` nhúng corpus, `voyageai/voyage-4-lite` nhúng câu hỏi. Sau khi nhập dữ liệu và áp dụng migration 006, chạy
`python -m scripts.sync_chatbot_knowledge` để lập chỉ mục lần đầu; đọc
[CHATBOT.md](CHATBOT.md) trước khi vận hành hoặc đồng bộ lại dữ liệu.

## Chat nội bộ 1–1

Chat cùng phòng ban tại `/internal-chat`, có WebSocket, typing, unread, reconnect
và gửi tài liệu văn phòng với nút xem trước/tải xuống. Tổng tệp tối đa 100 MB/lần;
vượt 1 GB/hội thoại sẽ dọn tệp cũ đến khi còn tối đa 200 MB.
Hướng dẫn migration, cấu hình, hợp đồng API và kiểm thử: [INTERNAL_CHAT.md](INTERNAL_CHAT.md).

## Kiểm tra PostgreSQL

```bash
psql "$DATABASE_URL"
```

```sql
SELECT unit_type, COUNT(*) FROM departments GROUP BY unit_type;
SELECT organization_role, is_kpi_eligible, COUNT(*) FROM users
GROUP BY 1, 2 ORDER BY 1;
SELECT COUNT(*) FROM work_catalog_items;
SELECT COUNT(*) FROM user_work_areas;
SELECT COUNT(*) FROM tasks;
```
