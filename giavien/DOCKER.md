# Triển khai Docker - AI KPI Copilot UBND phường Gia Viên

Hệ thống được đóng gói thành bốn service. Docker Nginx là điểm public duy nhất:

| Service | Vai trò | Kết nối |
| --- | --- | --- |
| `nginx` | Gateway HTTP | Host `81` → container `81` |
| `frontend` | React build + Nginx nội bộ | `frontend:81` |
| `backend` | FastAPI + AI/GraphRAG nội bộ | `backend:8018` |
| `postgres` | PostgreSQL 16 + pgvector | `postgres:5433`; host chỉ tại `127.0.0.1:5435` |

PDF scan được nhận dạng qua PaddleOCR-VL 1.6 trong repo `../../OCR` trên cổng
`9292`. Khởi động OCR trước khi đồng bộ chatbot hoặc nhập PDF scan:

```bash
cd ../../OCR
docker compose up -d --build ocr-vl16
curl http://localhost:9292/api/health
cd ../KPICompilot/giavien
```

Backend trong Docker gọi `http://host.docker.internal:9292` qua cổng host;
backend chạy trực tiếp trên máy gọi `http://localhost:9292`. Có thể đổi địa chỉ
qua `OCR_API_URL`. API OCR trả văn bản theo trang và giữ dữ liệu job trong
`../../OCR/web_data`.

Nginx chuyển `/` tới frontend và giữ nguyên `/api` khi chuyển request tới backend.
Frontend và backend không công bố cổng trực tiếp lên host. PostgreSQL chỉ mở
cổng `5435` trên địa chỉ vòng lặp để backend chạy local kết nối.

## 1. Yêu cầu máy chủ

- Linux 64-bit, khuyến nghị Ubuntu 22.04/24.04.
- RAM tối thiểu 4 GB; khuyến nghị 8 GB nếu bật embedding thật.
- Docker Engine 24+ và Docker Compose plugin 2.20+.
- Git.
- Nếu truy cập bằng domain, cần bản ghi DNS trỏ về IP server.
- Host cho phép kết nối TCP vào cổng `81`.

Lưu ý: không có SSL/TLS, mật khẩu và dữ liệu đăng nhập đi qua HTTP không được
mã hóa. Chỉ công bố cổng 81 trong mạng tin cậy hoặc đặt hệ thống sau một
reverse proxy có TLS khi triển khai ra Internet.

Kiểm tra:

```bash
docker --version
docker compose version
git --version
```

## 2. Chuẩn bị biến môi trường

Tại thư mục gốc repository:

```bash
cp .env.docker.example .env.docker
openssl rand -hex 32
nano .env.docker
```

Thay tối thiểu các biến sau:

```dotenv
POSTGRES_PASSWORD=mat_khau_postgres_dai_va_ngau_nhien
JWT_SECRET_KEY=chuoi_64_ky_tu_vua_tao
BOOTSTRAP_ADMIN_EMAIL=admin@example.gov.vn
BOOTSTRAP_ADMIN_PASSWORD=mat_khau_admin_manh
```

Nếu dùng OpenRouter/OpenAI, khai báo thêm:

```dotenv
OPENAI_API_KEY=your-api-key
OPENAI_MODEL=openai/gpt-4o-mini
OPENAI_BASE_URL=https://openrouter.ai/api/v1
OPENROUTER_SITE_URL=http://localhost:81
CORS_ORIGINS=http://localhost:81,http://127.0.0.1:81
```

Không commit `.env.docker`; file này đã được đưa vào `.gitignore`. Mật khẩu
PostgreSQL nên chỉ dùng chữ, số và dấu gạch dưới vì nó được ghép vào connection
URL của backend.

Nếu dùng domain, mở [`nginx/default.conf`](nginx/default.conf) và thay dòng
`server_name localhost;` bằng domain thật. Ví dụ:

```nginx
server_name kpi.example.gov.vn;
```

Không cần khai báo chứng chỉ trong `.env.docker`.

Kiểm tra YAML và biến môi trường trước khi chạy:

```bash
docker compose --env-file .env.docker config --quiet
```

## 3. Build image

```bash
docker compose --env-file .env.docker build --pull
```

Backend image chứa các tệp nhập chính thức dưới tên ổn định:

- `/app/import-data/personnel.xlsx`
- `/app/import-data/work-catalog.xlsx`
- `/app/import-data/nguyen-huu-tung-kpi.docx`
- `/app/import-data/decision283.pdf`

Không có `.env`, API key hoặc mật khẩu nào được copy vào image.

## 4. Khởi tạo lần đầu

Chỉ dùng phần này khi database mới hoàn toàn.

Khởi động PostgreSQL:

```bash
docker compose --env-file .env.docker up -d postgres
```

Import 73 người, cơ cấu đơn vị, tiêu chí KPI và danh mục công việc:

```bash
docker compose --env-file .env.docker run --rm backend \
  python scripts/import_personnel.py
```

Tạo tài khoản quản trị từ `BOOTSTRAP_ADMIN_*` trong `.env.docker`:

```bash
docker compose --env-file .env.docker run --rm backend \
  python scripts/create_admin.py
```

Khởi động toàn bộ hệ thống:

```bash
docker compose --env-file .env.docker up -d
docker compose --env-file .env.docker ps
```

Truy cập qua HTTP:

- Ứng dụng: `http://localhost:81` (hoặc `http://DOMAIN:81`)
- API: `http://localhost:81/api/...`
- Backend và Swagger không được publish trực tiếp; truy cập nội bộ qua Docker
  network khi cần vận hành.

Backend tự chờ PostgreSQL, tạo extension `vector`, tạo schema và chạy toàn bộ
migration mỗi lần container khởi động. Sau khi đã nhập dữ liệu Gia Viên, chạy
`docker compose --env-file .env.docker exec backend python -m scripts.sync_chatbot_knowledge`
để lập chỉ mục `voyageai/voyage-4` lần đầu (cần `OPENAI_API_KEY` OpenRouter trong `.env.docker`).

> Không chạy lại `scripts/import_personnel.py` trên hệ thống đang có dữ liệu nếu
> chưa sao lưu. Script này chủ động reset nhiệm vụ, minh chứng, KPI, báo cáo và
> hội thoại trước khi nhập lại nguồn chính thức.

Chat nội bộ 1–1 dùng `/ws/internal-chat` qua Nginx. Giữ backend một worker và
một replica; xem [INTERNAL_CHAT.md](INTERNAL_CHAT.md) để cấu hình và kiểm thử.

## 5. Kiểm tra sau triển khai

```bash
curl -I http://localhost:81
curl -i http://localhost:81/api/auth/me
docker compose --env-file .env.docker ps
docker compose --env-file .env.docker logs --tail=100 backend
docker compose --env-file .env.docker logs --tail=100 nginx
```

HTTP phục vụ trực tiếp, không chuyển hướng HTTPS. Request `/api/auth/me` trả
`401 Unauthorized` khi không có token là kết quả mong đợi và xác nhận gateway đã
chuyển nguyên đường dẫn `/api` tới FastAPI.

Đăng nhập bằng tài khoản `BOOTSTRAP_ADMIN_EMAIL` và kiểm tra các màn Tổng quan,
Heatmap, Hồ sơ, Công việc, Minh chứng, AI đánh giá, AI Copilot và Báo cáo.

## 6. Cập nhật phiên bản trên server

Không import lại dữ liệu khi cập nhật code thông thường:

```bash
git pull --ff-only
docker compose --env-file .env.docker build --pull
docker compose --env-file .env.docker up -d --remove-orphans
docker image prune -f
```

Theo dõi quá trình migration và khởi động:

```bash
docker compose --env-file .env.docker logs -f backend
```

Nhấn `Ctrl+C` chỉ thoát màn hình log, không dừng container.

## 7. Dừng và khởi động lại

```bash
docker compose --env-file .env.docker stop
docker compose --env-file .env.docker start
docker compose --env-file .env.docker restart backend
```

Dừng và xóa container/network nhưng giữ database, uploads và KuzuDB:

```bash
docker compose --env-file .env.docker down
```

Không dùng `docker compose down -v` trên production vì tùy chọn `-v` xóa cả
PostgreSQL và kho dữ liệu backend.

## 8. Sao lưu

Tạo thư mục backup và sao lưu PostgreSQL:

```bash
mkdir -p backups
docker compose --env-file .env.docker exec -T postgres \
  sh -c 'pg_dump -U "$POSTGRES_USER" -d "$POSTGRES_DB" -Fc' \
  > backups/kpi_gia_vien.dump
```

Sao lưu uploads và KuzuDB:

```bash
docker run --rm \
  -v gia-vien-kpi_backend_storage:/data:ro \
  -v "$(pwd)/backups:/backup" \
  alpine:3.21 tar -czf /backup/backend_storage.tar.gz -C /data .
```

## 9. Cấu hình truy cập HTTP

Docker Nginx chỉ công bố cổng `81`. Nếu dùng domain, trỏ DNS về server và
chỉnh một dòng `server_name` trong `nginx/default.conf`. Không cần chứng chỉ
hoặc biến `SSL_CERTIFICATE_*`.

## 10. Xử lý lỗi thường gặp

Xem trạng thái và log:

```bash
docker compose --env-file .env.docker ps
docker compose --env-file .env.docker logs --tail=200 postgres
docker compose --env-file .env.docker logs --tail=200 backend
docker compose --env-file .env.docker logs --tail=200 frontend
docker compose --env-file .env.docker logs --tail=200 nginx
```

Kiểm tra cổng đang được sử dụng:

```bash
sudo ss -ltnp | grep -E ':(81|5435)\b'
```

Nếu cổng `81` hoặc `5435` bị chiếm, xác định tiến trình đang dùng cổng
đó trước khi chạy Compose. Các biến cũ `PUBLIC_PORT`, `FRONTEND_PORT`, `BACKEND_PORT`,
`POSTGRES_PORT` và `*_BIND_ADDRESS` không còn được sử dụng.

## 11. Push Git từ máy phát triển

Repository hiện dùng remote `origin`. Trước khi commit, kiểm tra để chắc chắn
không có secret:

```bash
git status
git diff --stat
git check-ignore .env.docker backend/.env frontend/.env
```

Commit toàn bộ phiên bản đã kiểm tra:

```bash
git add -A
git status
git commit -m "feat: package KPI Copilot for Docker deployment"
git push -u origin chien
```

Nếu triển khai từ nhánh khác, thay `chien` bằng tên nhánh đó. Không dùng
`git add -f` cho `.env.docker`, `backend/.env` hoặc `frontend/.env`.

## 12. Clone và chạy trên server

Clone qua HTTPS:

```bash
git clone --branch chien --single-branch \
  https://github.com/chien2604/KPICompilot.git
cd KPICompilot
```

Hoặc clone repository riêng tư qua SSH:

```bash
git clone --branch chien --single-branch \
  git@github.com:chien2604/KPICompilot.git
cd KPICompilot
```

Sau đó thực hiện lần lượt:

```bash
cp .env.docker.example .env.docker
nano .env.docker
docker compose --env-file .env.docker config --quiet
docker compose --env-file .env.docker build --pull
docker compose --env-file .env.docker up -d postgres
docker compose --env-file .env.docker run --rm backend \
  python scripts/import_personnel.py
docker compose --env-file .env.docker run --rm backend \
  python scripts/create_admin.py
docker compose --env-file .env.docker up -d
docker compose --env-file .env.docker ps
```

Mở cổng HTTP trên firewall nếu UFW đang bật:

```bash
sudo ufw allow 81/tcp
```

Sau khi cấu hình DNS (nếu có), kiểm tra `http://DOMAIN:81` và endpoint
`http://DOMAIN:81/api/auth/me` như mục 5.
