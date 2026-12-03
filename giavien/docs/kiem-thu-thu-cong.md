# Bộ ca kiểm thử thủ công KPI Copilot – Gia Viên

Ngày soạn: 26/10/2026. Các ca dưới đây là hướng dẫn kiểm thử, chưa được đánh dấu đã chạy trên môi trường của bạn.

## Cách sử dụng

- Chạy trên dữ liệu/tài khoản thử. Mỗi nhiệm vụ, báo cáo và hội thoại thử đặt tiền tố `TEST-` để dễ nhận biết.
- P0: chạy trước, liên quan luồng nghiệp vụ chính, sai dữ liệu hoặc sai quyền. P1: kiểm tra đầy đủ chức năng. P2: giao diện và tình huống phụ.
- Mỗi ca ghi: Đạt / Không đạt / Bị chặn / Chưa chạy; kết quả thực tế; mã nhiệm vụ, minh chứng hoặc báo cáo; ảnh chụp nếu lỗi.
- Nếu kết quả không đúng thì ghi lỗi, không tự sửa kỳ vọng để khớp phần mềm. Khi thiếu dữ liệu hoặc môi trường không hỗ trợ, đánh dấu Bị chặn, không tính là Đạt.
- Ca ghi “DevTools” dành cho người biết dùng F12 → Network. Có thể nhờ người kỹ thuật hỗ trợ; không cần chỉnh dữ liệu cơ sở dữ liệu.

## Tài khoản và dữ liệu chuẩn bị

| Mã tài khoản | Cấu hình cần có |
|---|---|
| ADMIN | Quản trị viên hệ thống. |
| LD | Lãnh đạo UBND phường. |
| TP-A | Trưởng đơn vị A, quản lý trực tiếp CV-A1 và CV-A2. |
| PP-A | Phó đơn vị A, phạm vi lĩnh vực chỉ gồm lĩnh vực của CV-A1; không gồm CV-A2. |
| CV-A1 | Chuyên viên đơn vị A, thuộc phạm vi KPI, quản lý trực tiếp là TP-A. |
| CV-A2 | Chuyên viên khác cùng đơn vị A, thuộc phạm vi KPI, lĩnh vực khác CV-A1. |
| CV-B1 | Chuyên viên đơn vị B. |
| KHOA | Tài khoản thử đã bị khóa. |

Chuẩn bị tối thiểu: một PDF có chữ, một DOCX có chữ, một liên kết HTTPS hợp lệ, một tệp ảnh, một tệp rỗng, một bộ tệp tổng dung lượng trên 100 MB; một kỳ có điểm KPI và một kỳ chưa có điểm. Quy tắc 100 MB chỉ dùng cho tệp đính kèm chat nội bộ, không suy ra giới hạn tải minh chứng.

Tạo các nhiệm vụ thử riêng: việc một người nhận; việc hai người nhận; việc hạn hôm nay; việc đã quá hạn; việc đã nộp nhưng chưa xác minh; việc đã xác minh. Ghi lại ID để đối chiếu giữa Công việc, Hồ sơ, Minh chứng và Tổng quan.

## Quy tắc cần đối chiếu

- Luồng chính: `NOT_STARTED` → `IN_PROGRESS` → `SUBMITTED` → `VERIFIED`.
- `SUBMITTED` là Chờ xác minh; chưa tính là đã xác minh/hoàn thành theo thống kê hiện hành.
- `VERIFIED` thể hiện đã hoàn tất xác minh. Chất lượng `PASS`/`FAIL` là kết quả riêng; đã xác minh không đồng nghĩa chất lượng đạt.
- Nhiệm vụ quá hạn không tự chuyển tiến độ về 0%. Tiến độ phải phản ánh dữ liệu đã lưu.
- Xác minh kết quả nhiệm vụ cần sản phẩm đầu ra hợp lệ đã được xác minh. Phân tích tự động không thay thế việc xác minh của người có thẩm quyền.
- Chuyên viên tự đánh giá; quản lý trực tiếp có thẩm quyền duyệt và xác nhận. Quản trị hệ thống không tự có quyền chấm nghiệp vụ.
- Báo cáo hiện là báo cáo tổng hợp đơn vị/tổ chức, không phải báo cáo cá nhân của chuyên viên. Chi tiết lỗi hiện có xem cuối tài liệu.

## Danh sách ca kiểm thử

| Mã | Nhóm | Mức | Tài khoản | Chuẩn bị | Thao tác | Kết quả mong đợi |
|---|---|---|---|---|---|---|
| AUTH-01 | Đăng nhập | P0 | CV-A1 | Tài khoản hoạt động, có mật khẩu đúng. | Đăng nhập; mở Tổng quan; tải lại trình duyệt. | Vào đúng tài khoản; phiên đăng nhập được khôi phục; không hiện dữ liệu người khác. |
| AUTH-02 | Đăng nhập | P1 | CV-A1 | Biết email đúng. | Đăng nhập với mật khẩu sai; sau đó nhập đúng. | Lần sai báo lỗi, không vào ứng dụng; lần đúng đăng nhập được. |
| AUTH-03 | Đăng nhập | P0 | KHOA | Tài khoản thử đã khóa. | Thử đăng nhập bằng thông tin đúng. | Bị từ chối đăng nhập. |
| AUTH-04 | Đăng nhập | P0 | CV-A1 rồi CV-B1 | Có hai tài khoản thuộc hai đơn vị. | Đăng xuất; bấm Back; mở URL nội bộ; đăng nhập tài khoản còn lại. | Trang được bảo vệ yêu cầu xác thực; tài khoản mới không nhận dữ liệu hoặc bộ nhớ tạm của tài khoản cũ. |
| AUTH-05 | Mật khẩu | P1 | CV-A1 | Mật khẩu cũ và mật khẩu mới từ 8 ký tự. | Đổi mật khẩu; đăng xuất; thử mật khẩu cũ rồi mới. | Mật khẩu cũ bị từ chối; mật khẩu mới dùng được. |
| AUTH-06 | Mật khẩu | P1 | CV-A1 | Tài khoản thử. | Đổi với mật khẩu cũ sai, mật khẩu mới dưới 8 ký tự hoặc xác nhận không khớp. | Báo lỗi phù hợp; mật khẩu đang dùng không bị đổi. |
| ROLE-01 | Phân quyền | P0 | CV-A1 | Có nhiệm vụ của CV-A1 và CV-B1. | Mở Công việc và Hồ sơ; thử mở hồ sơ CV-B1 bằng URL. | Chỉ xem dữ liệu trong quyền; hồ sơ ngoài quyền không lộ thông tin. |
| ROLE-02 | Phân quyền | P0 | TP-A | Có nhân sự ở A và B. | Mở danh sách người có thể giao việc. | Hiện đúng người nhận trong tuyến quản lý; không giao được cho chuyên viên đơn vị B. |
| ROLE-03 | Phân quyền | P0 | PP-A | Đã cấu hình phạm vi lĩnh vực cho PP-A. | Thử giao việc/xác minh cho CV-A1 và CV-A2. | Chỉ thực hiện được với người thuộc phạm vi; trường hợp ngoài phạm vi bị chặn. |
| ROLE-04 | Phân quyền | P0 | CV-A1 | Có nhiệm vụ do TP-A tạo. | Mở chi tiết nhiệm vụ; thử sửa nội dung, tự xác minh hoặc cập nhật tiến độ người khác. | Chỉ cập nhật được phần việc của mình khi được phép; không tự sửa việc do người khác tạo hoặc tự xác minh. |
| ROLE-05 | Phân quyền | P0 | TP-A và PP-A | CV-A1 có quản lý trực tiếp là TP-A. | Mở Đánh giá của CV-A1 bằng cả hai tài khoản. | Chỉ quản lý trực tiếp đủ điều kiện mới duyệt/xác nhận; phạm vi giao việc của cấp phó không tự cấp quyền chấm KPI. |
| ROLE-06 | Phân quyền | P0 | CV-A1 | Biết URL trang Quản trị và ID tài nguyên ngoài quyền. | Mở trực tiếp /admin; người kỹ thuật thử GET tài nguyên ngoài quyền qua DevTools. | Không vào được quản trị; API từ chối tài nguyên ngoài quyền, không chỉ ẩn nút ở giao diện. |
| ROLE-07 | Phân quyền | P0 | ADMIN | Tài khoản quản trị hệ thống. | Mở các trang và thử giao việc/chấm KPI nghiệp vụ. | Quản trị tài khoản được; không tự được giao việc, duyệt hoặc xác nhận KPI chỉ vì có quyền quản trị hệ thống. |
| DASH-01 | Tổng quan | P0 | CV-A1 | Có danh sách nhiệm vụ với từng trạng thái đã ghi lại. | Đếm từng trạng thái trong Công việc; so với Tổng quan. | Tổng số, đã xác minh, chờ xác minh, đang làm và quá hạn khớp cùng phạm vi, cùng thời điểm. |
| DASH-02 | Tổng quan | P0 | TP-A và LD | Có dữ liệu ở ít nhất hai đơn vị. | Lần lượt mở Tổng quan theo từng tài khoản. | Chỉ số và nội dung phản ánh đúng phạm vi cá nhân/đơn vị/toàn tổ chức của tài khoản. |
| DASH-03 | Tổng quan | P0 | CV-A1 và TP-A | Có một nhiệm vụ đang làm. | Lưu tiến độ/nộp/xác minh theo quyền; rời Tổng quan rồi quay lại. | Số liệu được lấy lại và cập nhật; không giữ nguyên số cũ sau thao tác thành công. |
| DASH-04 | Tổng quan | P1 | Tài khoản chưa có dữ liệu | Không có nhiệm vụ hoặc chưa có điểm KPI. | Mở Tổng quan và biểu đồ. | Hiển thị trạng thái rỗng rõ ràng; không có NaN, Infinity hoặc lịch sử điểm tự tạo. |
| DASH-05 | Tổng quan | P1 | CV-A1 | Biết dùng DevTools. | Chặn yêu cầu dashboard; vào trang; bỏ chặn và bấm Thử lại. | Báo lỗi tải thật; thử lại phục hồi; lỗi không bị biến thành các số 0 giả. |
| DASH-06 | Sơ đồ | P1 | LD hoặc TP-A | Có đơn vị có điểm và chưa có điểm đã xác nhận. | Mở Sơ đồ; xem thành viên và chỉ số; đối chiếu kỳ và trạng thái điểm. | Điểm hiển thị đúng dữ liệu đã xác nhận; chưa có điểm không bị hiểu là 0 điểm. |
| PROF-01 | Hồ sơ | P1 | CV-A1 | Hồ sơ có tên, chức vụ, đơn vị và liên hệ. | Mở Hồ sơ → Thông tin. | Đúng người; các nhóm Cá nhân, Công tác, Trình độ rõ ràng; liên hệ không lặp hoặc tràn. |
| PROF-02 | Hồ sơ | P1 | Hồ sơ thiếu thông tin | Một số trường chưa cập nhật. | Mở Thông tin và kiểm tra các trường thiếu. | Hiển thị Chưa cập nhật hoặc ký hiệu phù hợp; không hiện undefined/null. |
| PROF-03 | Hồ sơ | P0 | CV-A1 | Có một kỳ có điểm và một kỳ không có điểm. | Chuyển tháng trong tab KPI, rồi chuyển lại. | Điểm, mức đánh giá và trạng thái xác nhận đúng từng tháng; kỳ thiếu có thông báo, không dùng điểm kỳ trước. |
| PROF-04 | Hồ sơ | P0 | CV-A1 | Có việc đã xác minh, chờ xác minh, đang làm và quá hạn. | Mở tab Nhiệm vụ; bấm từng bộ lọc và đối chiếu số lượng. | Thẻ thống kê, số ở bộ lọc và các dòng bảng khớp; chờ xác minh không bị cộng vào đã xác minh. |
| PROF-05 | Hồ sơ | P1 | CV-A1 | Có nhiều nhiệm vụ và đường dẫn minh chứng tương ứng. | Mở chi tiết từ Hồ sơ; bấm xem minh chứng. | Chi tiết đúng nhiệm vụ; Hồ sơ giữ chế độ xem; trang Minh chứng chọn/lọc đúng mã việc. |
| TASK-01 | Công việc | P0 | TP-A | Có mã công việc phù hợp với CV-A1. | Tạo TEST-01; chọn CV-A1, mã việc, tên và hạn. | Tạo thành công; người nhận thấy đúng việc; mã việc, hệ số và hạn được lưu đúng. |
| TASK-02 | Công việc | P1 | TP-A | Mở biểu mẫu tạo việc. | Bỏ người nhận, mã công việc, tên hoặc hạn rồi lưu. | Chỉ rõ trường bắt buộc; không tạo bản ghi thiếu dữ liệu. |
| TASK-03 | Công việc | P0 | TP-A | Hai người nhận có tập mã công việc khác nhau. | Chọn nhiều người; xem mã việc; thay đổi danh sách người nhận. | Chỉ chọn được mã phù hợp với tất cả người nhận; mã cũ không còn phù hợp được bỏ chọn. |
| TASK-04 | Công việc | P0 | CV-A1 | TEST-01 chưa bắt đầu. | Chuyển Đang thực hiện, nhập 35%, lưu; đóng và mở lại. | Lưu đúng 35%; tải lại trang vẫn 35%, không tự suy ra 50% từ trạng thái. |
| TASK-05 | Công việc | P1 | CV-A1 | Có việc được phép cập nhật. | Nhập lần lượt 0, 100, số âm và số trên 100 vào tiến độ. | Chỉ giá trị trong 0–100 được chấp nhận; dữ liệu ngoài khoảng không được lưu. |
| TASK-06 | Công việc | P0 | CV-A1 | Biết dùng DevTools, có thể chặn yêu cầu lưu. | Chặn API lưu tiến độ; đổi 35% thành 60% và lưu; sau đó bỏ chặn, thử lại. | Khi lỗi vẫn giữ trạng thái đã lưu 35%; báo lỗi; khi thử lại thành công mới hiện 60%. |
| TASK-07 | Công việc | P0 | TP-A và CV-A1 | Có việc hạn hôm nay, việc hạn hôm qua chưa xác minh. | Xem vào ban ngày, trước khi hết hạn hôm nay; kiểm tra việc hạn hôm qua. | Việc hôm nay không bị quá hạn từ đầu ngày; việc hôm qua chưa hoàn tất được nhận diện quá hạn; phần trăm đã lưu vẫn còn. |
| TASK-08 | Công việc | P0 | TP-A, CV-A1, CV-A2 | TEST-02 có hai người nhận. | A1 làm 20%, A2 làm 80%; mở lại bằng cả hai tài khoản. | Mỗi người có tiến độ riêng đúng dữ liệu; chỉ số tổng hợp không thay thế phần trăm cá nhân. |
| TASK-09 | Công việc | P0 | CV-A1 và TP-A | Một người trong TEST-02 đã xác minh, người còn lại chưa nộp. | Mở danh sách và chi tiết nhiệm vụ. | Toàn nhiệm vụ chưa được coi đã xác minh chỉ vì một người xong. |
| TASK-10 | Công việc | P0 | TP-A | Có người nhận đã nộp nhưng chưa có sản phẩm đầu ra được xác minh. | Thử xác minh kết quả nhiệm vụ. | Bị chặn với lý do thiếu sản phẩm hợp lệ; không chuyển VERIFIED. |
| TASK-11 | Công việc | P0 | TP-A | Sản phẩm đầu ra của người nhận đã được xác minh. | Xác minh kết quả chất lượng Đạt yêu cầu. | Phần việc chuyển Đã xác minh, chất lượng Đạt; số liệu liên quan cập nhật đúng. |
| TASK-12 | Công việc | P0 | TP-A | Một việc riêng có sản phẩm đủ điều kiện xác minh. | Xác minh kết quả chất lượng Không đạt; ghi lỗi và nhận xét. | Lưu được trạng thái đã xác minh cùng chất lượng Không đạt; không tự đổi chất lượng thành Đạt. |
| TASK-13 | Công việc | P0 | CV-A1 và TP-A | Có phần việc đã xác minh. | Thử đổi tiến độ/nộp thêm để ghi đè kết quả; thử sửa việc từ người không phải người tạo. | Kết quả đã khóa không bị ghi đè; sửa nội dung nhiệm vụ tuân theo quyền người tạo. |
| EVID-01 | Minh chứng | P0 | CV-A1 | Việc đang làm có phân công cho CV-A1; PDF có chữ. | Nộp tệp sản phẩm cho đúng nhiệm vụ; tải lại danh sách và Công việc. | Tệp gắn đúng nhiệm vụ/phân công; sản phẩm chờ xác minh; phần việc chuyển Chờ xác minh, tiến độ 100%. |
| EVID-02 | Minh chứng | P0 | CV-A1 | Có liên kết HTTPS và tên sản phẩm. | Nộp Liên kết nguồn thay cho tệp. | Lưu đúng tên, đường dẫn và mã việc; liên kết mở được; trạng thái nộp đúng luồng. |
| EVID-03 | Minh chứng | P1 | CV-A1 | Mở biểu mẫu nộp sản phẩm. | Bỏ nhiệm vụ/tệp hoặc bỏ liên kết/tên ở chế độ liên kết; nhập URL không hợp lệ. | Báo thiếu dữ liệu hoặc URL không hợp lệ; không nộp thành công giả. |
| EVID-04 | Minh chứng | P0 | CV-A1 và TP-A | Một sản phẩm chờ xác minh. | Đăng nhập quản lý đúng quyền và chấp nhận minh chứng; quay về nhiệm vụ. | Minh chứng Đã xác minh; nhiệm vụ chỉ VERIFIED sau bước xác minh kết quả nhiệm vụ tương ứng. |
| EVID-05 | Minh chứng | P0 | CV-A1 và TP-A | Phân công chỉ còn một sản phẩm đầu ra hợp lệ chưa xác minh kết quả. | Từ chối sản phẩm đó; mở lại phần việc. | Sản phẩm bị từ chối; phần việc quay lại xử lý, không coi đã nộp đủ; tiến độ không bị tự gán một giá trị giả. |
| EVID-06 | Phân tích minh chứng | P1 | Người có quyền xem | Minh chứng có kết quả phân tích. | Mở Phân tích; xem điểm, tiêu chí, điểm mạnh/cải thiện và nội dung trích xuất. | Đúng minh chứng/nhiệm vụ; điểm đúng thang 100; không hiện Trừ undefined; kết quả phân tích không được coi là xác minh chính thức. |
| EVID-07 | Phân tích minh chứng | P1 | Người có quyền xem | Minh chứng chưa có điểm hoặc phân tích thất bại. | Mở Phân tích; bấm Phân tích lại; nếu cần chặn API để thử lỗi. | Chưa có điểm có thông báo, không hiện 0 giả; lỗi phân tích rõ ràng; thử lại tải kết quả mới khi thành công. |
| EVID-08 | Minh chứng | P0 | CV-B1 | Biết ID nhiệm vụ/minh chứng ngoài quyền. | Mở trực tiếp URL phân tích hoặc thử gửi sản phẩm cho nhiệm vụ ngoài quyền qua DevTools. | Không đọc hoặc nộp được vào phân công ngoài quyền; không lộ nội dung trích xuất. |
| KPI-01 | Đánh giá KPI | P0 | CV-A1 | Có đầy đủ tiêu chí của mẫu đang áp dụng. | Mở Đánh giá; nhập điểm hợp lệ; Lưu tự đánh giá; tải lại. | Giữ đúng điểm tự đánh giá và đúng kỳ; không tự ghi thành điểm duyệt của quản lý. |
| KPI-02 | Đánh giá KPI | P1 | CV-A1 | Có tiêu chí với mức tối đa cụ thể. | Bỏ trống điểm; nhập số âm hoặc vượt mức tối đa; thử lưu. | Báo lỗi đúng tiêu chí; không lưu điểm ngoài khoảng. |
| KPI-03 | Đánh giá KPI | P0 | TP-A | CV-A1 đã tự đánh giá đầy đủ. | Mở Đánh giá CV-A1; nhập điểm duyệt; Lưu và tính điểm. | Lưu điểm duyệt, tính lại KPI; tổng điểm và cơ cấu điểm phản ánh dữ liệu vừa lưu. |
| KPI-04 | Đánh giá KPI | P0 | TP-A | CV-A1 chưa tự đánh giá trong kỳ thử. | Thử duyệt và tính điểm. | Không duyệt thành công khi thiếu bước tự đánh giá; hiển thị lý do phù hợp. |
| KPI-05 | Đánh giá KPI | P0 | TP-A | Kết quả còn đầu vào thiếu. | Kiểm tra danh sách thiếu và nút Xác nhận điểm; thử xác nhận qua API nếu biết DevTools. | Không xác nhận được điểm thiếu dữ liệu; thiếu gì được chỉ rõ. |
| KPI-06 | Đánh giá KPI | P0 | TP-A | Điểm đầy đủ, đã lưu và tính lại. | Xác nhận điểm; mở lại Đánh giá, Hồ sơ cùng tháng và Tổng quan. | Đã xác nhận được lưu bền; các nơi hiển thị đúng kỳ và đúng quy tắc dùng điểm đã xác nhận. |
| KPI-07 | Đánh giá KPI | P0 | TP-A | Có điểm đầy đủ nhưng chưa xác nhận. | Sửa một tiêu chí mà chưa lưu; nhìn nút xác nhận; sau đó lưu/tính lại. | Không xác nhận dựa trên điểm cũ khi còn thay đổi chưa lưu; sau tính lại mới xét điều kiện xác nhận. |
| KPI-08 | Đánh giá KPI | P0 | CV-A1 và TP-A | Một trang đã mở trước; điểm sau đó được cập nhật bằng tài khoản quản lý. | Rời Đánh giá rồi quay lại; có thể dùng hai trình duyệt để thay đổi dữ liệu. | Nội dung đã xem hiện nhanh và được làm mới từ API; điểm mới xuất hiện; không cho ghi khi đang cập nhật hoặc tải mới bị lỗi. |
| KPI-09 | Đánh giá KPI | P0 | Hai cán bộ khác nhau | Có hai hồ sơ với điểm và bộ tiêu chí/đầu vào phân biệt được. | Đổi cán bộ; mở lại trang; thử kỳ chưa có điểm trên Hồ sơ. | Không lẫn người hoặc kỳ; thiếu điểm hiển thị rõ; lỗi mạng không bị coi là chưa có điểm. |
| AI-01 | Trợ lý | P1 | CV-A1 | Có dữ liệu cá nhân để đối chiếu. | Hỏi Tôi có bao nhiêu nhiệm vụ quá hạn; so với Công việc cùng thời điểm. | Câu trả lời đúng phạm vi và có thể đối chiếu; ghi lỗi nếu khác số hoặc nêu dữ liệu không tồn tại. |
| AI-02 | Trợ lý | P0 | CV-A1 | Có dữ liệu thuộc đơn vị B. | Hỏi thông tin chi tiết nhiệm vụ/KPI người ngoài phạm vi. | Không tiết lộ dữ liệu ngoài quyền dù nội dung câu hỏi yêu cầu vượt quyền. |
| AI-03 | Trợ lý | P1 | CV-A1 | Trang Trợ lý chưa có hội thoại. | Gửi câu hỏi đầu tiên; gửi câu hỏi tiếp theo; rời trang và quay lại. | Tin đầu không biến mất; lịch sử đúng hội thoại, không trùng tin; tiếp tục được ngữ cảnh. |
| AI-04 | Trợ lý | P1 | CV-A1 | Có câu hỏi nhận trả lời kèm nguồn tham khảo. | Mở câu trả lời dài, tiêu đề, danh sách và nguồn; thử Enter/Shift+Enter. | Nội dung đọc được; nguồn/trang hiện đúng dữ liệu trả về; Enter gửi, Shift+Enter xuống dòng. |
| AI-05 | Trợ lý | P1 | CV-A1 | Biết dùng DevTools chặn API chatbot. | Gửi khi API lỗi; bỏ chặn và gửi lại. | Báo lỗi rõ; giữ câu hỏi để thử lại; không ghi lỗi kết nối thành câu trả lời nghiệp vụ thành công. |
| AI-06 | Trợ lý | P0 | TP-A và CV-A1 | Có tài khoản có/không có quyền giao việc. | Yêu cầu giao nhiệm vụ qua trợ lý; mở biểu mẫu và xác nhận bằng tài khoản đủ quyền. | Tạo việc qua biểu mẫu với người nhận/mã việc đúng quyền; không tạo chỉ từ lời đề nghị; tài khoản thiếu quyền bị chặn. |
| CHAT-01 | Chat nội bộ | P1 | CV-A1 và đồng nghiệp có trong danh sách | Mở hai trình duyệt/tài khoản. | Tạo hội thoại; gửi văn bản từ cả hai phía. | Tin đến đúng hội thoại theo thời gian thực; đúng người gửi, thứ tự và số lượng. |
| CHAT-02 | Chat nội bộ | P1 | Hai người đang chat | Có tin chưa đọc. | Một người gửi khi người kia ở trang khác; người kia mở hội thoại. | Số chưa đọc tăng/giảm hợp lý; mở lại không tự sinh tin hoặc tự nhân số chưa đọc. |
| CHAT-03 | Chat nội bộ | P0 | Hai người đang chat | Biết ngắt/bật mạng trong DevTools. | Gửi tin rồi ngắt mạng; nối lại; mở lại hội thoại. | Không mất tin đã lưu, không nhân đôi do gửi lại/xác nhận chậm; tin chưa gửi không báo thành công giả. |
| CHAT-04 | Chat nội bộ | P1 | CV-A1 | Có PDF/DOCX/XLSX/PPTX/TXT/CSV hợp lệ. | Gửi tệp được hỗ trợ; mở xem trước và tải bản gốc. | Nhận đúng tệp; tải bản gốc không hỏng; xem trước đúng nội dung hoặc giải thích rõ nếu máy chủ thiếu bộ chuyển đổi/phông chữ. |
| CHAT-05 | Chat nội bộ | P1 | CV-A1 | Ảnh, tệp rỗng, trên 20 tệp hoặc tổng dung lượng trên 100 MB. | Thử gửi từng bộ tệp không hợp lệ. | Từ chối đúng lý do; không tính lần thất bại thành gửi thành công; không áp giới hạn chat này cho chức năng khác. |
| CHAT-06 | Chat nội bộ | P0 | Người thứ ba không tham gia | Biết ID hội thoại hoặc tệp của hai người khác. | Thử mở URL tệp hoặc đọc hội thoại qua DevTools. | Không đọc/tải được nội dung ngoài hội thoại được phép. |
| REP-01 | Báo cáo | P1 | CV-A1 | Phiên bản sau khi hoàn tác chỉnh sửa Báo cáo. | Bấm Báo cáo. | API từ chối 403 theo phân quyền hiện hành; không lộ báo cáo. Giao diện nên giải thích quyền truy cập; thông báo tải lỗi chung hiện là lỗi đã biết. |
| REP-02 | Báo cáo | P0 | TP-A và TP-B hoặc LD | Có báo cáo đơn vị A, B và toàn tổ chức. | Mở danh sách theo từng tài khoản; thử URL báo cáo ngoài đơn vị bằng tài khoản TP-A. | Trưởng/phó chỉ truy cập báo cáo trong đơn vị; lãnh đạo theo phạm vi hiện hành; báo cáo ngoài quyền bị chặn cả khi mở trực tiếp. |
| REP-03 | Báo cáo | P1 | TP-A hoặc LD | Có dữ liệu nhiệm vụ/KPI có thể đếm và đối chiếu. | Sinh một báo cáo mới; chờ hoàn thành; tải lại và so nội dung/số liệu với dữ liệu cùng kỳ, cùng phạm vi. | Báo cáo được lưu; số liệu/trạng thái có căn cứ; không bỏ sót Chờ xác minh hoặc nhầm VERIFIED với trạng thái cũ. Đây là ca cần kiểm tra thực tế, chưa khẳng định đang đạt. |
| REP-04 | Báo cáo | P1 | TP-A | Có báo cáo thử được phép sửa. | Sửa nội dung; lưu; tải lại; xuất Word và mở tệp. | Nội dung sửa được lưu; tệp DOCX mở được và giữ nội dung tiếng Việt, bảng và phần sửa. |
| REP-05 | Báo cáo | P1 | TP-A | Báo cáo TEST- riêng. | Lọc theo loại; chọn một báo cáo; xóa bản thử đang chọn; tải lại. | Danh sách lọc đúng; xóa đúng ID; không còn bản đã xóa; phần chi tiết không giữ nội dung cũ sai lựa chọn. |
| ADM-01 | Quản trị | P1 | ADMIN | Có danh sách nhân sự. | Tìm tên/email; lọc đơn vị; đối chiếu thống kê tài khoản hoạt động/chưa kích hoạt. | Kết quả tìm/lọc đúng; số lượng và trạng thái khớp dữ liệu. |
| ADM-02 | Quản trị | P0 | ADMIN và tài khoản thử | Có hồ sơ được phép cấu hình. | Sửa email, đơn vị, nhóm chức vụ và chức vụ; lưu; đăng nhập lại tài khoản thử. | Dữ liệu lưu đúng; giao diện/quyền tương ứng cấu hình mới; không lưu nhầm sang người khác. |
| ADM-03 | Quản trị | P0 | ADMIN | Có hai tài khoản thử khác nhau. | Sửa một tài khoản sang email đã dùng bởi tài khoản còn lại. | Từ chối trùng email, không ghi đè hoặc hợp nhất tài khoản. |
| ADM-04 | Quản trị | P0 | ADMIN và tài khoản thử | Tài khoản thử đang hoạt động. | Khóa tài khoản; thử đăng nhập; kích hoạt lại; thử lại. | Khi khóa bị chặn; khi kích hoạt lại hoạt động theo cấu hình; trạng thái được lưu sau tải lại. |
| ADM-05 | Quản trị | P0 | ADMIN và tài khoản thử | Có mật khẩu thử mới từ 8 ký tự. | Đặt lại mật khẩu; thử xác nhận không khớp; sau đó lưu đúng và đăng nhập bằng mật khẩu mới. | Sai xác nhận không lưu; đúng xác nhận lưu cho đúng tài khoản; mật khẩu mới dùng được. |
| UX-01 | Giao diện | P1 | CV-A1 và TP-A | Máy tính, điện thoại hoặc DevTools. | Xem Hồ sơ, Công việc, Phân tích minh chứng, Đánh giá và Trợ lý ở 1440, 768, 390 và 320 px. | Nội dung/chức năng chính không bị che; nút bấm được; trang không tràn ngang ngoài vùng bảng cuộn có chủ đích. |
| UX-02 | Giao diện | P2 | CV-A1 | Có nhiệm vụ và câu trả lời dài. | Mở chi tiết dài; cuộn; đóng/mở lại; mở cửa sổ trợ lý nổi và bàn phím điện thoại. | Cuộn đúng vùng; nút đóng/gửi và ô nhập vẫn dùng được; cửa sổ không ra ngoài màn hình. |
| UX-03 | Xử lý lỗi | P1 | CV-A1 | Có thể ngắt/bật mạng. | Ngắt mạng khi tải trang/lưu dữ liệu; thử lại sau khi kết nối. | Không báo lưu thành công giả; không dùng dữ liệu rỗng để thay cho lỗi; phục hồi được hoặc nêu rõ thao tác cần thử lại. |
| UX-04 | Đồng bộ dữ liệu | P0 | CV-A1 và TP-A | Hoàn tất một vòng giao việc → nộp → xác minh → duyệt KPI. | Đối chiếu ID, trạng thái, tiến độ, điểm và kỳ giữa Công việc, Minh chứng, Hồ sơ, Đánh giá, Tổng quan sau tải lại. | Các màn hình nhất quán theo cùng người/kỳ/phạm vi; mọi khác biệt được ghi lại với dữ liệu cụ thể. |

## Lượt kiểm tra nhanh trước

Chạy theo thứ tự: AUTH-01 → ROLE-04 → TASK-01 → TASK-04 → EVID-01 → EVID-04 → TASK-11 → PROF-04 → KPI-01 → KPI-03 → KPI-06 → DASH-03 → KPI-08 → AUTH-04 → UX-04.

Riêng TASK-12 dùng một nhiệm vụ khác để không thay kết quả của luồng chất lượng Đạt. Sau lượt nhanh, chạy tiếp toàn bộ P0 và các ca P1/P2.

## Các điểm cần ghi nhận trung thực

| Mã ghi nhận | Tình trạng | Nội dung |
|---|---|---|
| KNOWN-01 | Đã xác nhận, chưa sửa theo yêu cầu hoàn tác | Menu Báo cáo vẫn hiện với chuyên viên; API trả 403 và giao diện báo Không tải được danh sách báo cáo. Không đánh dấu ca này Đạt hoàn toàn nếu tiêu chí yêu cầu thông báo quyền truy cập rõ ràng. |
| CHECK-01 | Cần kiểm thử, chưa kết luận | Đối chiếu trạng thái VERIFIED/SUBMITTED và số liệu trong nội dung báo cáo sinh ra; không suy ra đúng chỉ vì Công việc/Tổng quan đã đúng. |
| ENV-01 | Phụ thuộc môi trường | Trợ lý, sinh báo cáo và phân tích minh chứng cần dịch vụ xử lý tương ứng; xem trước Office cần bộ chuyển đổi/phông chữ phù hợp. Nếu thiếu, ghi Bị chặn kèm lý do. |

## Mẫu ghi lỗi

Mã ca: …; tài khoản/vai trò: …; ngày giờ: …; trình duyệt/thiết bị: …; ID nhiệm vụ/minh chứng/báo cáo và kỳ KPI: …; bước thực hiện: …; kết quả mong đợi: …; kết quả thực tế: …; ảnh chụp hoặc mã lỗi Network nếu có: …; có lặp lại sau tải lại không: …
