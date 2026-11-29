# Báo cáo kiểm định dữ liệu nguồn OULAD

Nguồn quy tắc: [Kuzilek và cộng sự, mục Data Records và Hình 4](https://pmc.ncbi.nlm.nih.gov/articles/PMC5704676/#Sec5).

## Kết quả theo bảng

| Bảng | Dòng | Cột | Byte | Khóa ứng viên (theo mức chi tiết) | Thiếu/sai khóa | Dòng dư trùng khóa | Dòng dư trùng toàn dòng |
|---|---:|---:|---:|---|---:|---:|---:|
| assessments | 206 | 6 | 8200 | id_assessment | 0 | 0 | 0 |
| courses | 22 | 3 | 526 | code_module, code_presentation | 0 | 0 | 0 |
| studentAssessment | 173912 | 5 | 5690310 | id_assessment, id_student | 0 | 0 | 0 |
| studentInfo | 32593 | 12 | 3461652 | code_module, code_presentation, id_student | 0 | 0 | 0 |
| studentRegistration | 32593 | 5 | 1109984 | code_module, code_presentation, id_student | 0 | 0 | 0 |
| studentVle | 10655280 | 6 | 453836331 | code_module, code_presentation, id_student, id_site, date | 0 | 2195960 | 787170 |
| vle | 6364 | 6 | 260126 | code_module, code_presentation, id_site | 0 | 0 | 0 |

Số dòng dư là tổng (kích thước nhóm − 1). Trùng toàn dòng so sánh giá trị CSV đã đọc, trùng khóa so sánh giá trị có kiểu trên khóa đủ thành phần.
Khóa ứng viên thất bại không được dùng làm khóa chính trong ETL.

## Giá trị thiếu

| Bảng.cột | NULL | Theo ngữ nghĩa | Cần xem xét | Không mong đợi |
|---|---:|---:|---:|---:|
| assessments.date | 11 | 11 | 0 | 0 |
| studentAssessment.score | 173 | 0 | 173 | 0 |
| studentInfo.imd_band | 1111 | 0 | 1111 | 0 |
| studentRegistration.date_registration | 45 | 0 | 0 | 45 |
| studentRegistration.date_unregistration | 22521 | 22428 | 93 | 0 |
| vle.week_from | 5243 | 5243 | 0 | 0 |
| vle.week_to | 5243 | 5243 | 0 | 0 |

Ngày thi thiếu ở loại Exam được tài liệu giải thích. Ngày hủy trống với kết quả Pass, Fail hoặc Distinction phù hợp ngữ nghĩa. Cặp tuần cùng trống được giữ như lịch dự kiến chưa được ghi. IMD và điểm thiếu cần được giữ riêng để đánh giá ảnh hưởng. Điểm trống trên dòng đã tồn tại khác với việc không có dòng nộp bài. Ô CSV rỗng được đọc là NULL.

## Kiểm tra tham chiếu

| Bảng con → bảng cha | Khóa | Không có cha | Thiếu/không xác định khóa con | Trạng thái |
|---|---|---:|---:|---|
| assessments → courses | code_module, code_presentation | 0 | 0 | PASS |
| studentInfo → courses | code_module, code_presentation | 0 | 0 | PASS |
| studentRegistration → courses | code_module, code_presentation | 0 | 0 | PASS |
| studentVle → courses | code_module, code_presentation | 0 | 0 | PASS |
| vle → courses | code_module, code_presentation | 0 | 0 | PASS |
| studentRegistration → studentInfo | code_module, code_presentation, id_student | 0 | 0 | PASS |
| studentInfo → studentRegistration | code_module, code_presentation, id_student | 0 | 0 | PASS |
| studentVle → studentInfo | code_module, code_presentation, id_student | 0 | 0 | PASS |
| studentVle → studentRegistration | code_module, code_presentation, id_student | 0 | 0 | PASS |
| studentVle → vle | code_module, code_presentation, id_site | 0 | 0 | PASS |
| studentAssessment → assessments | id_assessment | 0 | 0 | PASS |
| studentAssessment → studentInfo qua assessments.id_assessment | code_module, code_presentation, id_student | 0 | 0 | PASS |

Đối soát người học theo học phần và đợt mở. Với bài nộp, suy ra đợt mở từ mã bài đánh giá chỉ khi mã đó xác định duy nhất một dòng. Dùng kiểm tra tồn tại để mỗi dòng con được đếm một lần.

## Quy tắc có phát hiện

| Quy tắc | Số dòng hoặc nhóm | Trạng thái |
|---|---:|---|
| studentAssessment.score.missing_to_review | 173 | REVIEW |
| studentAssessment.negative_submission_banked | 1909 | INFO |
| studentAssessment.negative_submission_not_banked | 148 | REVIEW |
| studentInfo.imd_band.missing_to_review | 1111 | REVIEW |
| studentRegistration.date_registration.unexpected_missing | 45 | FAIL |
| studentRegistration.date_unregistration.missing_to_review | 93 | REVIEW |
| studentRegistration.registration_before_start | 32312 | INFO |
| studentVle.candidate_key_duplicate_excess | 2195960 | FAIL |
| studentVle.exact_duplicate_excess | 787170 | FAIL |
| studentVle.activity_before_start | 688988 | INFO |
| studentVle.click_counts_disagree_within_key | 1179074 | REVIEW |
| studentRegistration.date_unregistration_after_course_length | 1 | REVIEW |
| studentAssessment.submitted_after_course_length | 85 | REVIEW |
| withdrawn_without_unregistration | 93 | REVIEW |
| nonwithdrawn_with_unregistration | 9 | REVIEW |

Kết quả các quy tắc ngoài tham chiếu: PASS 121, FAIL 3, REVIEW 9, INFO 3. Danh sách đầy đủ và số 0 nằm trong JSON.
PASS là truy vấn hoàn tất và không ghi nhận vi phạm; FAIL là truy vấn hoàn tất và phát hiện vi phạm; REVIEW cần diễn giải; INFO ghi nhận bối cảnh.

## Diễn giải trước khi làm sạch

- Ngày là số ngày tương đối. Đăng ký hoặc tương tác trước ngày bắt đầu, và bài chuyển điểm có ngày nộp âm, được thống kê riêng. Mốc cuối đợt mở dùng để rà soát thay vì loại dữ liệu.
- Click phải là số nguyên dương trên dòng ghi nhận tương tác. Không đặt trần tùy ý. Nhóm cùng khóa có số click khác nhau được đếm riêng (đơn vị là nhóm). Không tự gộp, cộng hoặc bỏ dòng trước khi xác minh mức chi tiết nguồn.
- Dải min/max được ghi cho chỉ số định lượng, không xuất giá trị định danh người học. Tệp CSV báo cáo có một dòng cho mỗi cột; các chỉ số cấp bảng được lặp lại theo cột.
- Kiểm tra số nguyên theo cú pháp, tránh việc ép kiểu làm tròn. Weight dùng DECIMAL với tối đa sáu chữ số thập phân. Phân tích dựa trên quy tắc và không bao phủ mọi kiểu ngoại lệ.
- SHA-256 xác định bộ tệp cục bộ và kiểm tra trước/sau, không xác thực nguồn phát hành.

## Metadata lần chạy (không dùng để so sánh thống kê)

- Bắt đầu (UTC): 2026-11-16T06:09:48.932502+00:00
- Kết thúc (UTC): 2026-11-16T06:10:36.455467+00:00
- Thời lượng (giây): 47.52
- Python: 3.14.3
- DuckDB: 1.5.4
- Hệ điều hành: Windows-10-10.0.19045-SP0
- Cấu hình DuckDB: 768 MB giới hạn bộ đệm, 2 luồng, cho phép ghi tạm ra đĩa
