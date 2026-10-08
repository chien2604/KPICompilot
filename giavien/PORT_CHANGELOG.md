# Nhật ký thay đổi cổng và cơ sở dữ liệu Gia Viên

Nghĩa Lâm giữ nguyên cấu hình. Gia Viên dùng các cổng riêng; cổng PostgreSQL
phía host là `5435` để tránh các cổng `5432`–`5434` đang được sử dụng.

| Thành phần | Nghĩa Lâm | Gia Viên |
| --- | ---: | ---: |
| Frontend chạy local | 5191 | 5192 |
| Frontend xem bản build | 4173 | 4174 |
| Backend | 8017 | 8018 |
| PostgreSQL nội bộ Docker | 5432 | 5433 |
| PostgreSQL cho backend local | 5433 | 5435 |
| Nginx/frontend HTTP trong Docker | 80 | 81 |
| Nginx HTTPS công khai | 443 | Không dùng SSL |
| Tên cơ sở dữ liệu | `kpi_government` | `kpi_gia_vien` |

## Tệp mã và cấu hình đã thay đổi

- `compose.yaml`: cổng của bốn dịch vụ, địa chỉ kết nối và tên PostgreSQL,
  ánh xạ cổng DB chỉ trên `127.0.0.1`, kiểm tra sức khỏe.
- `backend/Dockerfile`: cổng backend và kiểm tra sức khỏe.
- `backend/main.py`: cổng backend khi chạy bằng Python.
- `backend/core/config.py`: mặc định DB, địa chỉ frontend, CORS và kiểm tra API.
- `backend/.env.example`: địa chỉ DB, frontend, CORS và kiểm tra API cho local.
- `.env.docker.example`: tên DB, địa chỉ ứng dụng HTTP và CORS.
- `frontend/vite.config.js`: cổng FE local, cổng xem bản build và đích API.
- `frontend/Dockerfile`: cổng Nginx frontend và kiểm tra sức khỏe.
- `frontend/nginx.conf`: cổng frontend nội bộ và đích API.
- `nginx/default.conf`: cổng gateway HTTP `:81` và upstream, không chuyển hướng HTTPS.

## Tài liệu đã thay đổi

- `README.md`: lệnh chạy DB, backend, frontend trên máy và địa chỉ truy cập.
- `DOCKER.md`: sơ đồ cổng, đường dẫn sao lưu, URL và hướng dẫn vận hành Docker.
