# Đặc tả dữ liệu OULAD và quan hệ nguồn

Tài liệu thiết kế ngày 29/11/2026. Số liệu lấy từ [profiling đã xác minh](../reports/data_profiling/data_profile.json) và [phân tích bổ sung](../reports/student_vle_analysis/analysis.json). Bốn bảng courses, studentRegistration, studentVle và vle là nguồn chính của bảy KPI. studentInfo, assessments và studentAssessment dùng để đối soát và khảo sát bổ sung.

## Quy ước kiểu dữ liệu và mức chi tiết

CSV biểu diễn mọi giá trị bằng văn bản. Bảng dưới ghi kiểu kiểm định nguồn và kiểu Silver, đã triển khai theo yêu cầu ngày 02/12/2026. NULL là ô trống do bộ đọc CSV nhận diện, khác với chuỗi chỉ có khoảng trắng. Cột số phải qua kiểm tra cú pháp trước ép kiểu. Các bảng định danh dùng BIGINT trong vùng xử lý hạn chế truy cập. Từ Silver, mọi id_student đổi thành student_key VARCHAR 64 ký tự hex HMAC và loại cột id_student. Kiểu BOOLEAN chỉ dùng sau khi đã kiểm tra miền 0/1 hoặc Y/N. Silver giữ source_row_number/source_sha256 và thêm cờ chất lượng; schema đầy đủ nằm trong manifest của từng bảng, cách chạy và các trường dẫn xuất được mô tả ở README.

Mã module và presentation dùng VARCHAR. Mọi ngày OULAD là số ngày tương đối so với ngày bắt đầu từng đợt mở, được giữ bằng INTEGER có dấu. Không suy ra ngày lịch từ mã presentation. Cột tuần dự kiến của vle có hệ quy chiếu riêng, không dùng để suy diễn ngày tương tác bị thiếu.

“NULL hiện tại” là kết quả trên bộ tệp đang có. Số 0 không thay thế cho chính sách nullable. Quy tắc nullable và xử lý chi tiết nằm trong [đặc tả chất lượng](data_quality_rules.md).

## courses — cốt lõi

Có 22 dòng. Mỗi dòng là một đợt mở của một học phần. Khóa ghép (code_module, code_presentation) duy nhất và đầy đủ. Dùng làm dim_course và tạo trục ngày/tuần tương đối cho từng đợt mở.

| Trường | Ý nghĩa và miền | Kiểu kiểm định → Silver | NULL hiện tại |
|---|---|---|---:|
| code_module | Mã học phần; tập hiện tại AAA–GGG | VARCHAR → VARCHAR | 0 |
| code_presentation | Mã đợt mở; 2013B, 2013J, 2014B, 2014J; chỉ dùng tổ hợp thực có | VARCHAR → VARCHAR | 0 |
| module_presentation_length | Độ dài đợt mở theo ngày; hiện tại 234–269; phải dương | BIGINT → INTEGER | 0 |

Không sinh tích Descartes toàn bộ module và presentation. Chuẩn hóa mã bằng cách kiểm tra khoảng trắng và chữ hoa; thay đổi giá trị phải có log đối chiếu. Độ dài phục vụ cửa sổ KPI theo quy ước ở architecture.md.

## studentRegistration — cốt lõi

Có 32.593 dòng. Grain là một người học trong một đợt mở. Khóa (code_module, code_presentation, id_student) đầy đủ và duy nhất. FK đợt mở đến courses; đối soát cùng khóa với studentInfo. Đây là nguồn mẫu số người học còn đăng ký, gồm cả người chưa tương tác.

| Trường | Ý nghĩa và miền | Kiểu kiểm định → Silver | NULL hiện tại |
|---|---|---|---:|
| code_module | Thành phần khóa học phần | VARCHAR → VARCHAR | 0 |
| code_presentation | Thành phần khóa đợt mở | VARCHAR → VARCHAR | 0 |
| id_student | Mã người học; lặp được qua các đợt mở | BIGINT → student_key VARCHAR | 0 |
| date_registration | Ngày đăng ký tương đối; hiện tại −322..167 | BIGINT → INTEGER nullable | 45 |
| date_unregistration | Ngày hủy; hiện tại −365..444; NULL có thể biểu thị chưa hủy | BIGINT → INTEGER nullable | 22.521 |

Giữ ngày âm và các giá trị NULL. Đề xuất gắn registration_date_unknown khi thiếu ngày bắt đầu. Không lấy ngày tương tác đầu tiên để điền ngày đăng ký. Dữ liệu lịch hủy mâu thuẫn kết quả học tập cần cờ và rà soát. Dùng xây fact_enrollment và bảng tổng hợp mẫu số theo tuần.

## studentVle — cốt lõi

Có 10.655.280 dòng. Grain vật lý là một dòng nguồn ghi nhận tương tác của người học–đợt mở–học liệu–ngày. Năm trường này là khóa nghiệp vụ để tổng hợp, nhưng chưa tạo thành khóa chính nguồn. Có 2.195.960 dòng dư theo khóa đó và 787.170 dòng dư trùng toàn bộ.

| Trường | Ý nghĩa và miền | Kiểu kiểm định → Silver | NULL hiện tại |
|---|---|---|---:|
| code_module | Học phần có tương tác | VARCHAR → VARCHAR | 0 |
| code_presentation | Đợt mở có tương tác | VARCHAR → VARCHAR | 0 |
| id_student | Mã người học có tương tác | BIGINT → student_key VARCHAR | 0 |
| id_site | Mã học liệu | BIGINT → BIGINT | 0 |
| date | Ngày tương tác tương đối; hiện tại −25..269 | BIGINT → INTEGER | 0 |
| sum_click | Số lần tương tác ghi trên dòng; nguyên dương, hiện tại 1..6.977 | BIGINT → BIGINT | 0 |

FK người học kiểm tra theo cả ba thành phần đến studentRegistration và studentInfo; FK học liệu kiểm tra theo (code_module, code_presentation, id_site) đến vle. Không nối chỉ bằng id_student.

Chính sách đã được người dùng duyệt là Bronze/Silver giữ nguyên multiplicity; Gold SUM(sum_click) theo khóa nghiệp vụ. Bronze thêm source_sha256 và source_row_number. Khóa truy vết (source_sha256, source_row_number) phải dựa trên thứ tự bản ghi CSV thực, không dùng ROW_NUMBER không ORDER trong truy vấn song song. Giữ source_row_count và exact_duplicate_excess phục vụ đối soát. Tổng nguồn 39.605.099 click phải được bảo toàn; chênh lệch ở tập đủ điều kiện phải có sổ đối soát theo lý do. Hướng xử lý và bảng so sánh nằm trong data_quality_rules.md.

## vle — cốt lõi

Có 6.364 dòng, mỗi dòng mô tả một học liệu trong một đợt mở. Khóa ghép (code_module, code_presentation, id_site) đã kiểm tra duy nhất. Kiểm tra bổ sung xác nhận id_site tự nó cũng duy nhất trên bộ tệp này. Thiết kế giữ khóa ghép để kiểm tra học liệu đúng đợt mở và hỗ trợ tích hợp tương lai.

| Trường | Ý nghĩa và miền | Kiểu kiểm định → Silver | NULL hiện tại |
|---|---|---|---:|
| id_site | Mã học liệu | BIGINT → BIGINT | 0 |
| code_module | Học phần sở hữu học liệu | VARCHAR → VARCHAR | 0 |
| code_presentation | Đợt mở sở hữu học liệu | VARCHAR → VARCHAR | 0 |
| activity_type | Loại học liệu; 20 giá trị thực tế bên dưới | VARCHAR → VARCHAR | 0 |
| week_from | Tuần bắt đầu dự kiến sử dụng; hiện tại 0..29 | BIGINT → INTEGER nullable | 5.243 |
| week_to | Tuần kết thúc dự kiến sử dụng; hiện tại 0..29 | BIGINT → INTEGER nullable | 5.243 |

Miền activity_type gồm dataplus, dualpane, externalquiz, folder, forumng, glossary, homepage, htmlactivity, oucollaborate, oucontent, ouelluminate, ouwiki, page, questionnaire, quiz, repeatactivity, resource, sharedsubpage, subpage và url. Lưu nguyên nhãn nguồn và tập miền có phiên bản. Học liệu ngoài các tuần dự kiến vẫn có thể được tương tác.

Cả hai mốc tuần cùng trống được phép khi lịch sử dụng chưa xác định, giữ NULL và gắn planned_window_unknown theo quyết định người dùng. Không điền tuần bằng 0. Dùng xây dim_resource; thiếu một mốc cần WARNING, from > to cần ERROR.

## studentInfo — bổ sung

Có 32.593 dòng, grain người học–đợt mở. Khóa ba thành phần duy nhất. id_student đơn lẻ không duy nhất. Dùng đối soát đăng ký và kết quả, không đưa nhân khẩu học vào dim_student tối thiểu phục vụ bốn bảng cốt lõi.

| Trường | Ý nghĩa và miền | Kiểu kiểm định → Silver | NULL hiện tại |
|---|---|---|---:|
| code_module | Học phần đăng ký | VARCHAR → VARCHAR | 0 |
| code_presentation | Đợt mở đăng ký | VARCHAR → VARCHAR | 0 |
| id_student | Mã người học | BIGINT → student_key VARCHAR | 0 |
| gender | Nhãn giới tính nguồn F hoặc M | VARCHAR → VARCHAR | 0 |
| region | Khu vực cư trú; 13 nhãn, danh sách trong analysis.json | VARCHAR → VARCHAR | 0 |
| highest_education | Trình độ khi nhập học; năm nhãn bên dưới | VARCHAR → VARCHAR | 0 |
| imd_band | Nhóm chỉ số thiếu thốn khu vực; NULL là chưa có thông tin | VARCHAR → VARCHAR nullable | 1.111 |
| age_band | Nhóm tuổi 0-35, 35-55 hoặc 55<= | VARCHAR → VARCHAR | 0 |
| num_of_prev_attempts | Số lần học trước; nguyên không âm; hiện tại 0..6 | BIGINT → INTEGER | 0 |
| studied_credits | Tổng tín chỉ các học phần đang theo học; hiện tại 30..655 | BIGINT → INTEGER | 0 |
| disability | Khai báo khuyết tật Y hoặc N | VARCHAR → BOOLEAN | 0 |
| final_result | Distinction, Pass, Fail hoặc Withdrawn | VARCHAR → VARCHAR | 0 |

highest_education gồm A Level or Equivalent, HE Qualification, Lower Than A Level, No Formal quals và Post Graduate Qualification. imd_band có nhãn 10-20 thiếu ký tự % so với các nhãn còn lại. Ngày 02/12/2026 người dùng phê duyệt giữ imd_band gốc và thêm imd_band_normalized VARCHAR nullable: chỉ ánh xạ 10-20 thành 10-20%, giữ các nhãn khác và NULL. Phép ánh xạ đã có kiểm thử. Không lấy trung bình IMD hoặc tuổi để điền NULL.

## assessments — bổ sung

Có 206 dòng, grain một bài đánh giá trong đợt mở. id_assessment duy nhất và đầy đủ; FK hai mã đến courses. Chưa xây fact đánh giá trong phạm vi KPI cốt lõi.

| Trường | Ý nghĩa và miền | Kiểu kiểm định → Silver | NULL hiện tại |
|---|---|---|---:|
| code_module | Học phần sở hữu bài | VARCHAR → VARCHAR | 0 |
| code_presentation | Đợt mở sở hữu bài | VARCHAR → VARCHAR | 0 |
| id_assessment | Mã bài đánh giá | BIGINT → BIGINT | 0 |
| assessment_type | TMA, CMA hoặc Exam | VARCHAR → VARCHAR | 0 |
| date | Ngày hạn nộp tương đối; hiện tại 12..261 ở phần có giá trị | BIGINT → INTEGER nullable | 11 |
| weight | Trọng số phần trăm, 0..100 | DECIMAL(18,6) → DECIMAL(9,4) sau kiểm tra không mất độ chính xác | 0 |

11 ngày thiếu đều thuộc Exam. Giữ NULL, có thể bổ sung cờ deadline_unknown; không coi ngày cuối khóa là ngày thi chính xác. Kiểm tra tổng trọng số phải tách Exam khỏi TMA/CMA và dùng làm rà soát, không ép tổng tất cả thành 100.

## studentAssessment — bổ sung

Có 173.912 dòng, grain một kết quả của người học cho một bài đánh giá. Khóa (id_assessment, id_student) đầy đủ và duy nhất. FK bài đánh giá đến assessments; từ bài suy ra đợt mở rồi đối soát người học với studentInfo.

| Trường | Ý nghĩa và miền | Kiểu kiểm định → Silver | NULL hiện tại |
|---|---|---|---:|
| id_assessment | Mã bài có kết quả | BIGINT → BIGINT | 0 |
| id_student | Mã người học có kết quả | BIGINT → student_key VARCHAR | 0 |
| date_submitted | Ngày nộp tương đối; hiện tại −11..608 | BIGINT → INTEGER | 0 |
| is_banked | Cờ chuyển kết quả từ đợt trước; 0 hoặc 1 | BIGINT → BOOLEAN | 0 |
| score | Điểm 0..100; dữ liệu hiện tại nguyên | BIGINT → DECIMAL(5,2) nullable | 173 |

173 điểm thiếu được giữ NULL, không đổi thành 0. Không có dòng nộp bài và có dòng nhưng thiếu điểm là hai trạng thái khác nhau. Ngày âm và sau cuối khóa gắn cờ để rà soát theo is_banked và đợt mở; chưa có quy tắc tự loại.

## ERD nguồn

Các PK dưới đây là tính duy nhất được xác nhận trên bộ tệp đã có. FK chỉ ra quan hệ kiểm định logic, CSV không áp đặt constraint vật lý. studentVle không có PK nghiệp vụ đã được xác nhận. Mũi tên một–nhiều dùng phía con 0..n để cho phép học liệu, người học hoặc bài chưa có tương tác/kết quả.

```mermaid
erDiagram
    courses {
        string code_module PK
        string code_presentation PK
        int module_presentation_length
    }
    studentRegistration {
        string code_module PK,FK
        string code_presentation PK,FK
        bigint id_student PK
        int date_registration
        int date_unregistration
    }
    studentVle {
        string code_module FK
        string code_presentation FK
        bigint id_student FK
        bigint id_site FK
        int date
        bigint sum_click
    }
    vle {
        string code_module PK,FK
        string code_presentation PK,FK
        bigint id_site PK
        string activity_type
    }
    studentInfo {
        string code_module PK,FK
        string code_presentation PK,FK
        bigint id_student PK
        string final_result
    }
    assessments {
        bigint id_assessment PK
        string code_module FK
        string code_presentation FK
        string assessment_type
    }
    studentAssessment {
        bigint id_assessment PK,FK
        bigint id_student PK
        int date_submitted
        int score
    }
    courses ||--o{ studentRegistration : offering
    courses ||--o{ studentInfo : offering
    courses ||--o{ studentVle : offering
    courses ||--o{ vle : offering
    courses ||--o{ assessments : offering
    studentRegistration ||--|| studentInfo : enrollment_reconciliation
    studentRegistration ||--o{ studentVle : enrollment
    studentInfo ||--o{ studentVle : enrollment_check
    vle ||--o{ studentVle : resource
    assessments ||--o{ studentAssessment : assessment
    studentInfo ||--o{ studentAssessment : via_assessment_offering
```

Quan hệ cuối ERD là quan hệ dẫn xuất, phải nối qua assessments. Dấu PK trên từng cột của khóa ghép biểu thị cùng một khóa ghép, không có nghĩa mỗi cột riêng lẻ duy nhất.

| Phép kiểm tra đã chạy | Khóa con → cha | Số dòng mồ côi |
|---|---|---:|
| 1–5 | assessments, studentInfo, studentRegistration, studentVle, vle → courses qua hai mã | 0 cho từng phép |
| 6 | studentRegistration → studentInfo qua ba thành phần enrollment | 0 |
| 7 | studentInfo → studentRegistration qua ba thành phần enrollment | 0 |
| 8 | studentVle → studentInfo qua ba thành phần enrollment | 0 |
| 9 | studentVle → studentRegistration qua ba thành phần enrollment | 0 |
| 10 | studentVle → vle qua hai mã và id_site | 0 |
| 11 | studentAssessment → assessments qua id_assessment | 0 |
| 12 | studentAssessment → studentInfo qua đợt mở trong assessments và id_student | 0 |

Hai chiều 6–7 và khóa duy nhất chứng minh quan hệ 1–1 trên bộ hiện tại. Quan hệ nhiều phía con không khẳng định mọi cha phải có con. Cardinality tổng thể cần được kiểm tra lại khi đổi bộ nguồn.

## Hợp đồng Silver độc lập — M5

`config/silver_schema_contract.json` là hợp đồng `oulad-silver-schema-v2`: 7 bảng, 75 cột có tên/thứ tự/kiểu và nullable nghiệp vụ được viết tĩnh từ đặc tả đã duyệt. Xem [contract](../config/silver_schema_contract.json). Không tạo kỳ vọng từ SQL `expected_*` hoặc TYPES của normalizer. Validator độc lập ở `src/quality/schema_contract.py`; `output_stats` dùng contract cho schema, vẫn giữ đối soát giá trị nguồn bổ sung.

67 cột bắt buộc không NULL; 8 cột cho phép NULL: assessments.date; studentAssessment.score; studentInfo.imd_band/imd_band_normalized; studentRegistration.date_registration/date_unregistration; vle.week_from/week_to. Metadata nullable của Parquet/DuckDB được ghi nhận riêng, không dùng thay phép đếm NULL thực. Toàn bộ 75 leaf của snapshot hiện hành là OPTIONAL; điều này không bãi bỏ 67 ràng buộc nghiệp vụ. Tài liệu DuckDB cũng phân biệt mô tả bảng với mô tả query: [DESCRIBE](https://duckdb.org/docs/current/guides/meta/describe).

PK Silver thay id_student bằng student_key theo các khóa nguồn đã duyệt. studentVle dùng PK truy vết (source_sha256, source_row_number); khóa nghiệp vụ năm cột KHÔNG unique. Candidacy id_site đơn lẻ của vle chỉ được đo INFO, không áp làm khóa bắt buộc. Kiểm tra 11 FK trực tiếp và FK studentAssessment→studentInfo qua assessments bằng dữ liệu. Ngày âm, ngày sau khóa, 45 đăng ký thiếu ngày, score/IMD thiếu và lịch tài nguyên chưa xác định giữ nguyên. WARNING không đổi thành ERROR.

Contract đặc tả lineage, miền, cờ dẫn xuất, IMD normalized và định dạng HMAC. Full verification khi build còn đối chiếu từng dòng với Bronze bằng HMAC chuẩn trong RAM theo cửa sổ 100.000 dòng; chạy không có secret chỉ kiểm tra format/quan hệ và không đủ điều kiện publication. Không lưu bảng raw-ID/student_key mapping. M5 giữ Metric Registry/GX hiện tại, bổ sung gate độc lập riêng trước upload và công bố.

Producer mới `oulad-silver-v3` ghi schema version, canonical hash, raw-file SHA-256 và kết quả schema validation trong processing/lineage/quality. Producer v1/v2 lịch sử được xác minh bằng contract tương ứng, không bổ sung metadata giả. Chưa triển khai dbt/Gold hoặc M6.
