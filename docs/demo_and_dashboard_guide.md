# Hướng dẫn Dashboard và demo bảo vệ đề tài

## Trước buổi demo

Đọc thời điểm Auto Shutdown 02:00 UTC+7, trạng thái VM/container và [runbook sau shutdown](technical_handover.md). Giữ bản ảnh và export đã nghiệm thu để có thể trình bày khi mạng không ổn định; nói rõ ảnh là bằng chứng đã ghi nhận, không giả thành run mới. Không triển khai hoặc chạy Full Build trước buổi bảo vệ chỉ để tạo hiệu ứng demo.

Mở host-key-pinned SSH tunnel localhost theo [Superset operations](superset_operations.md). Truy cập <http://127.0.0.1:18088/superset/dashboard/oulad-learning-analytics/> bằng login private. Không chiếu file credential, passphrase prompt, raw student ID, terminal environment hoặc API Explorer có token.

## Quy tắc đọc 7 KPI

C là lượt tương tác **đủ điều kiện KPI**, A là số sinh viên hoạt động, E là số sinh viên đủ điều kiện và D là tổng ngày–sinh viên hoạt động. Phạm vi mặc định: AAA / 2013J / tuần tương đối 1.

| KPI | Công thức | Đơn vị / giới hạn |
|---|---|---|
| Total Clicks | C | Lượt; cộng dồn theo bộ lọc hợp lệ |
| Active Students | A | Người tại đúng một offering/week; không cộng distinct qua tuần/học phần |
| Active Student Rate | 100 × A/E | %; E=0 → NULL |
| Average Clicks per Active Student | C/A | Lượt/người; A=0 → NULL |
| Average Active Days | D/A | Ngày/người; A=0 → NULL |
| Resource Engagement | C_type và 100 × C_type/C | Lượt và % tại offering/week/type; C=0 → NULL; mẫu số gồm tất cả type |
| Inactive Students | E−A | Người tại đúng một offering/week |

Các thẻ không cộng dồn kiểm `COUNT(DISTINCT (course_key, week_index))=1`. Nếu chọn nhiều grain hoặc rỗng, kết quả là NULL, giao diện “No data” và bảng scope yêu cầu chọn 1 học phần/đợt mở/tuần. Không diễn giải NULL thành 0. A=0 hợp lệ vẫn là 0. Không AVG trực tiếp các tỷ lệ. D không phải số ngày lịch duy nhất của toàn bộ sinh viên.

Bộ lọc module/presentation áp dụng toàn Dashboard. Bộ lọc tuần không áp dụng hai biểu đồ xu hướng, được ghi ngay tại section, để giữ toàn bộ chuỗi tuần. Tuần là số tương đối, không phải ngày lịch. Activity type chỉ áp dụng nhóm tài nguyên; nó không đổi C của thẻ engagement hoặc mẫu số tỷ trọng resource. Mỗi dòng bảng resource nêu đủ module/presentation/week/type.

Chọn bộ lọc rõ ràng rồi bấm **Apply**, chờ tải xong trước khi đọc. Nút Clear All có trạng thái chuyển tiếp đã ghi nhận: active query masks có thể trống trong khi pills mặc định còn hiện; Apply trả về phạm vi đang hiển thị. Không lấy số liệu trong trạng thái chuyển tiếp làm kết quả nghiệm thu.

## Kịch bản 8–10 phút

1. **Mục tiêu/kiến trúc (1 phút):** 7 CSV → Bronze/Silver/Gold trên MinIO/Parquet, kiểm định, HMAC, Prefect Cloud, Azure, snapshot chỉ đọc và Superset. Nêu rõ runtime tách biệt và không mở cổng Superset Internet.
2. **Quy mô/quality (1 phút):** 10.900.970 dòng, 39.605.099 click Fact; 28.785 pseudonyms; 10.894.378 HMAC rows mismatch 0; 244 registry metrics/Schema Contract/GX và 110 dbt tests. Giải thích 37.342.849 eligible clicks khác tổng Fact theo phạm vi, không phải mất dữ liệu.
3. **Dashboard đúng grain (2 phút):** AAA/2013J/week 1 → C=33.960, A=337, E=374, rate=90,11%, C/A=100,77, D/A=3,60, inactive=37. Chỉ ra xu hướng theo tuần không biến tuần thành ngày lịch.
4. **Chống tổng hợp sai (1 phút):** chọn AAA+BBB, presentation 2013J, tuần 1+10 và Apply. C=151.749; non-additive cards NULL với hướng dẫn scope. Đây là chặn sai nghĩa, không phải lỗi pipeline.
5. **Resource (1 phút):** trở về AAA/2013J/week 1, chọn forumng và Apply. C_type=11.108; tỷ trọng 32,71% trên C=33.960, không thành 100%. Engagement cards không đổi.
6. **Điều phối/khả năng tái lập (1–2 phút):** mở bằng chứng Cloud run Completed sẵn có, phân biệt flow từng stage thất bại giữ lịch sử với chuỗi E2E lineage đã hoàn tất. Hai reuse runs có thời gian 13,103905 s và 9,177345 s; không start runner/flow mới. Cho xem release tags, official export và kết quả isolated import/bootstrap/restart.
7. **Giới hạn/kết luận (1 phút):** dữ liệu nghiên cứu đã nghiệm thu; không gọi là production-ready, không suy SLA từ tải nhẹ, không cộng segment thành E2E, không gọi cgroup là RSS, cost HTTP429 chưa có số liệu thực tế. Kết thúc với deployment paused, runner stopped và Dashboard giữ lại để trình chiếu.

Sau demo khôi phục bộ lọc mặc định. Không shutdown VM, xóa resource, dọn snapshot hoặc thay lịch tự động trong nhiệm vụ bàn giao này. Theo dõi chi phí qua quy trình operator riêng.
