# Dữ liệu nhiệm vụ mẫu

Đợt `MOCK_TASKS_100_202610_V1` đã được tạo trong database local `kpi_gia_vien` cho kỳ 10/2026.

| Đơn vị | Nhiệm vụ |
| --- | ---: |
| Văn phòng HĐND - UBND | 20 |
| Phòng Văn hóa - Xã hội | 20 |
| Phòng Xây dựng và Môi trường | 20 |
| Phòng Kinh tế | 20 |
| Trung tâm Phục vụ hành chính công | 20 |

100 nhiệm vụ phủ đủ 70 hồ sơ thuộc phạm vi KPI, gồm 60 đã xác minh, 10 quá hạn,
10 đang thực hiện, 10 chờ xác minh và 10 chưa bắt đầu. Mỗi nhiệm vụ gắn với mã
công việc trong danh mục của đúng đơn vị, người phụ trách, hạn, hệ số quy đổi,
sản phẩm cần bàn giao và một tệp DOCX có bảng tiêu chí nghiệm thu.

Minh chứng của nhiệm vụ chưa hoàn thành là hồ sơ chuẩn bị/báo cáo tiến độ;
chỉ sản phẩm và phân công đã xác minh mới được KPIEngine tính hoàn thành.
Điểm tiêu chí do người chấm nhập và xác nhận được mô phỏng để kiểm thử.
KPIEngine tính điểm cuối theo cấu hình hiện hành, gồm mẫu riêng Nguyễn Hữu Tùng.
Các trường kết quả phân tích AI để trống; script không gọi dịch vụ AI.

28 liên kết quản lý còn trống đã được bổ sung để thử đầy đủ luồng giao việc,
duyệt và xác nhận KPI. Giá trị trước/sau có trong nhật ký và `manager_links_before.json`.

Các tệp nằm trong `backend/storage/uploads/mock_tasks_100_202610_v1/`:

- `MOCK-202610-001.docx` đến `MOCK-202610-100.docx`: minh chứng từng nhiệm vụ.
- `tong_hop_nhiem_vu_kpi_minh_chung.xlsx`: nhiệm vụ, KPI, điểm từng tiêu chí và tuyến quản lý bổ sung.
- `manifest.json`: mã nhiệm vụ, phiếu đánh giá, điểm và thông tin đợt mẫu.
- `manager_links_before.json`: bản sao giá trị quản lý trước khi bổ sung.

Mở **Công việc**, **Minh chứng**, **Đánh giá** hoặc **Tổng quan** để kiểm tra;
chọn kỳ **10/2026** ở những màn hình có bộ lọc kỳ.

## Chạy script

Trong thư mục `backend`, với môi trường Python của dự án:

```powershell
python -m scripts.seed_mock_tasks
python -m scripts.seed_mock_tasks --apply
```

Lệnh đầu xem kế hoạch; lệnh sau ghi dữ liệu. Kỳ được lấy từ tháng UTC hiện tại.
Mỗi tháng có mã đợt riêng. Chạy lại cùng đợt trả về `already_exists`.
Nếu đã có phiếu hoặc điểm KPI trong kỳ của những người được chọn, script dừng
để giữ dữ liệu hiện có. Toàn bộ cập nhật database dùng chung một transaction;
nếu lỗi trước khi commit, script rollback và xoá các tệp vừa tạo.

Đã kiểm tra 31 ca kiểm thử nghiệp vụ; API nhiệm vụ, minh chứng và dashboard của
70 hồ sơ; mỗi đơn vị có 20 nhiệm vụ; checksum DOCX; quyền giao việc/xác minh;
tính lại đủ 70 điểm KPI và chạy lại cùng đợt không tạo trùng.
