# Tiến độ nghiên cứu và kế hoạch hoàn thành mốc tháng 12

Ngày xác lập trạng thái là 29/11/2026, múi giờ Asia/Bangkok. Nhiệm vụ 1 đã hoàn tất kiểm tra hiện trạng. Các nhiệm vụ 2–9 dưới đây đang ở mức kế hoạch. Tài liệu này sẽ được cập nhật sau từng nhiệm vụ.

## Căn cứ và phạm vi

Đã đọc nội dung toàn bộ thuyết minh đề cương do nhóm cung cấp, gồm các mục 10–15 và bảng tiến độ 13.2. Bản tham chiếu là tệp Word trong thư mục Downloads, tên bắt đầu bằng “Thuyết Minh Đề Cương_Nhóm 4”. Việc kiểm tra tập trung vào nội dung, bảng và mã nguồn, chưa đánh giá bố cục trang Word.

Bốn bảng cốt lõi là courses, studentRegistration, studentVle và vle. Ba bảng bổ sung phục vụ khảo sát và kiểm định. Phạm vi là xử lý theo lô, phân tích theo tuần, kiểm soát chất lượng, giả danh hóa và đánh giá tính tái lập, hiệu năng. Stack theo đề cương gồm Python, DuckDB, dbt, Great Expectations, HMAC-SHA-256, Parquet, MinIO, Prefect Cloud, Docker Compose và Apache Superset.

## Biên bản kiểm tra hiện trạng

| Hạng mục | Kết quả thực thi ngày 29/11/2026 |
|---|---|
| Repo cục bộ | C:/NCKH/OULAD-ETL-DataWarehouse |
| Nhánh | main, cấu hình theo dõi origin/main |
| Remote | https://github.com/khoin8507-afk/OULAD-ETL-DataWarehouse.git |
| Commit mới nhất cục bộ | 751292b08d1bf002f90779cb7cb57fa1820db732 |
| Thông điệp commit | chore: initialize OULAD ETL research project |
| Working tree trước nhiệm vụ | README có hai dòng bổ sung liên kết hướng dẫn profiling; bảy tệp profiling, tài liệu và kiểm thử chưa được Git theo dõi |
| Staging area | Rỗng |
| Cây thư mục | Đủ 13 thư mục theo bộ khung ban đầu |
| Python và môi trường | 3.14.3 trong .venv, include-system-site-packages=false |
| DuckDB | 1.5.4, khớp requirements.txt |
| Dependency | pip check thành công |
| Unit tests | 5/5 đạt, thực thi lại bằng unittest discover |
| SHA-256 | Get-FileHash đối soát 7/7 CSV với manifest đã lưu |
| Git ignore | 7 CSV, .env, .venv và .cache đều bị bỏ qua; git ls-files trả về rỗng cho các đường dẫn này |
| Git diff | diff --check đạt; Git cảnh báo chuẩn hóa LF thành CRLF đối với README |
| Nguồn | Đọc CSV ở chế độ chỉ đọc; checksum trước và sau lần chạy lại trùng nhau |
| Profiling chạy lại | Hoàn tất trên bảy CSV, 49,42 giây; 768 MB giới hạn bộ đệm, hai luồng |
| Đối chiếu báo cáo | JSON, CSV và manifest giống từng byte; Markdown giống phần trước metadata thời gian |
| Đối soát độc lập | csv.reader đếm khớp 7/7 bảng, 10.900.970 bản ghi; CSV báo cáo có 43 dòng mô tả cột |
| Trạng thái GitHub hiện thời | Chưa truy vấn mạng trong nhiệm vụ này; trạng thái origin/main ở đây là ref lưu cục bộ |

Kết quả chạy lại nằm trong .cache/recheck-2026-11-29. Mốc chạy UTC từ 10:26:26 đến 10:27:15 ngày 29/11/2026, tương ứng 17:26–17:27 giờ Bangkok. Bộ báo cáo gốc vẫn giữ metadata lần chạy 16/11/2026 để bảo toàn đối chứng.

Lệnh đã thực thi gồm git status, git log, git diff, git diff --cached, git ls-files, git check-ignore, pip check, unittest discover, Get-FileHash và scripts/profile_oulad.py với output đối chứng. Hai lệnh liệt kê thêm AGENTS.md trả mã 1 do các đường dẫn tùy chọn này không tồn tại; các kiểm tra chức năng được chạy riêng và kết quả ghi trong bảng.

## Số liệu nguồn xác nhận lại

| Bảng | Số dòng | Số cột |
|---|---:|---:|
| assessments | 206 | 6 |
| courses | 22 | 3 |
| studentAssessment | 173.912 | 5 |
| studentInfo | 32.593 | 12 |
| studentRegistration | 32.593 | 5 |
| studentVle | 10.655.280 | 6 |
| vle | 6.364 | 6 |

Cả 12 kiểm tra tham chiếu đạt. Ngoài tham chiếu, báo cáo ghi 121 PASS, 3 FAIL, 9 REVIEW và 3 INFO. Trạng thái này là kết quả của bộ quy tắc hiện tại, cần được diễn giải khi xây đặc tả chất lượng.

studentVle có 787.170 dòng dư trùng toàn bộ và 2.195.960 dòng dư theo khóa ứng viên gồm code_module, code_presentation, id_student, id_site, date. Có 1.179.074 nhóm khóa có nhiều giá trị sum_click. Các con số có quan hệ bao hàm và chưa xác định được nguyên nhân nghiệp vụ chỉ từ thống kê này.

Các trường hợp cần xem xét gồm 45 ngày đăng ký thiếu, 173 điểm thiếu, 1.111 IMD thiếu, 93 kết quả Withdrawn thiếu ngày hủy và 9 kết quả khác Withdrawn có ngày hủy. Tổng click và ảnh hưởng KPI giữa các phương án xử lý trùng chưa được phân tích.

## Giới hạn và vấn đề cần giải quyết

- Trường type trong báo cáo là kiểu kỳ vọng được kiểm tra bằng cú pháp và ép kiểu. CSV bản chất là văn bản. Data Dictionary cần phân biệt biểu diễn nguồn, kiểu kiểm định và kiểu đích.
- Bộ quy tắc phân loại cặp week_from/week_to cùng trống là expected dựa trên diễn giải lịch dự kiến chưa ghi. Cần xác minh ngữ nghĩa từ tài liệu gốc trước khi chốt mức nghiêm trọng.
- Candidate key của studentVle thất bại. Nhãn FAIL ghi nhận vi phạm điều kiện duy nhất đang thử, chưa chứng minh mọi dòng lặp đều là lỗi thu thập.
- Kiểm tra FK dùng điều kiện tồn tại. Kiểm tra tính duy nhất bảng cha được thực hiện riêng. ERD cần thể hiện cả hai và phân biệt ràng buộc xác nhận trên bộ tệp hiện tại với ràng buộc thiết kế.
- Năm bài kiểm thử hiện tại bao phủ trùng khóa, tham chiếu theo đợt mở, click, ngày thi thiếu và chống nhân bản do join. Chưa có kiểm thử riêng cho xuất báo cáo bị gián đoạn, tất cả lỗi header và toàn bộ quy tắc nghiệp vụ.
- write_reports ghi lần lượt bốn tệp. Cơ chế công bố cả bộ báo cáo theo giao dịch chưa có. Thiết kế pipeline cần xử lý rủi ro đầu ra dở dang.
- Giới hạn 768 MB áp dụng cho bộ đệm DuckDB. Bộ nhớ tiến trình có thể lớn hơn, và spill cần dung lượng đĩa.
- Chưa xác minh lại Docker Engine, tương thích adapter dbt/Great Expectations/Superset, kết nối S3 hay worker Prefect trong nhiệm vụ này.
- SHA-256 xác nhận bộ tệp cục bộ ổn định. Việc xác thực xuất xứ và điều kiện sử dụng nguồn cần được ghi nhận trong nghiên cứu tài liệu.

## Tiến độ so với đề cương

| Mốc | Sản phẩm trong đề cương | Minh chứng hiện có | Phần cần hoàn thành |
|---|---|---|---|
| 12/2026 | Tổng quan, khảo sát OULAD, sơ đồ kiến trúc, đặc tả dữ liệu | Bộ khung repo, bảy CSV, script profiling, tests và bốn báo cáo | Tổng quan kiểm chứng nguồn, Data Dictionary, ERD, quy tắc, KPI, kiến trúc và kế hoạch thực nghiệm |
| 01/2027 | Docker Compose, MinIO, ETL ban đầu | Python–DuckDB đã chạy khảo sát | Môi trường container, object storage, trích xuất và chuẩn hóa có kiểm thử |
| 02/2027 | Bronze–Silver–Gold, Star Schema, dbt, kiểm tra và giả danh hóa | Quy tắc kiểm định nguồn ban đầu | Triển khai mô hình, các lớp dữ liệu, GX và HMAC |
| 03/2027 | Prefect Cloud, báo cáo mỗi lần chạy, kiểm thử lỗi và tái lập | Profiling xuất báo cáo khi gọi lệnh; đã kiểm chứng chạy lại | Điều phối, retry, publish gate và bộ thực nghiệm pipeline |
| 04/2027 | Dashboard, KPI, hiệu năng và vận hành | Chưa có sản phẩm tương ứng trong repo | Superset, đối soát KPI và đo hiệu năng |
| 05/2027 | Hoàn thiện, tổng kết và bảo vệ | Chưa có sản phẩm tương ứng trong repo | Báo cáo nghiên cứu, hướng dẫn vận hành và slide |

## Kế hoạch tuần tự cho các nhiệm vụ tiếp theo

| Nhiệm vụ | Tệp dự kiến tạo hoặc cập nhật | Nội dung thực hiện và điều kiện kiểm tra |
|---|---|---|
| 2. Tổng quan nghiên cứu | docs/literature_review.md | Kiểm chứng bảy tham khảo trong đề cương, DOI, nhà xuất bản và nội dung; ghi trạng thái nguồn chưa truy cập. Viết nền tảng, khoảng trống và câu hỏi nghiên cứu liên hệ trực tiếp phép đánh giá |
| 3. Đặc tả dữ liệu | docs/data_dictionary.md | Mô tả 43 trường, grain, schema, NULL, miền giá trị, khóa và chuyển đổi dự kiến; truy vấn miền phân loại thực tế và đối chiếu từng bảng với profiling |
| 4. ERD nguồn | docs/diagrams/source_erd.md | Mermaid cho bảy bảng; ánh xạ đủ 12 phép tham chiếu, bao gồm đối soát hai chiều và quan hệ qua assessments; chứng minh cardinality bằng kiểm tra tính duy nhất và mức phủ |
| 5. Quy tắc và phân tích trùng | docs/data_quality_rules.md; scripts/analyze_student_vle.py và tests tương ứng nếu cần; reports/student_vle_analysis/ | Thống kê nhóm, tổng click, số dòng và chênh lệch từng phương án trên toàn bộ nguồn. Đối soát nguyên trạng, DISTINCT toàn dòng và SUM theo khóa; đánh giá theo học phần và tuần. Trình bày phương án đề xuất và chờ người dùng xác nhận trước khi chốt |
| 6. KPI | docs/kpi_definitions.md | Thiết kế bảy KPI trên bốn bảng cốt lõi, SQL kiểm chứng, tuần tương đối, mẫu số đăng ký theo ngày, ngoại lệ thiếu ngày và ảnh hưởng trùng. Mọi KPI giữ trạng thái đề xuất đến khi được xác nhận |
| 7. Kiến trúc | docs/architecture.md; docs/diagrams/pipeline_architecture.md | Logic, triển khai, luồng dữ liệu, HMAC, quản lý khóa, quarantine, idempotency, đối soát và publish gate. Ghi rõ worker cục bộ–Prefect Cloud và adapter Superset–DuckDB cần kiểm chứng |
| 8. Thực nghiệm | docs/evaluation_plan.md | Thiết kế trước ground truth, lỗi có kiểm soát, precision/recall, đối soát, HMAC, tái lập, KPI, CSV–warehouse và vận hành. Chốt điều kiện đo, số lần chạy, cache và phần cứng |
| 9. Tổng hợp | README.md; docs/research_progress.md | Liên kết tài liệu, cập nhật trạng thái theo minh chứng, quyết định được duyệt, rủi ro còn lại, file đề xuất commit và điều kiện chuyển tháng 01 |

Sau mỗi nhiệm vụ sẽ ghi tệp thay đổi, kiểm tra đã thực thi, phát hiện, lựa chọn kỹ thuật và phần tiếp theo vào tài liệu tiến độ. Các tài liệu dự kiến trong bảng chưa được tạo trong Nhiệm vụ 1.

## Nội dung cần xác nhận

- Phương án xử lý lặp studentVle sau khi có bảng so sánh số dòng, tổng click và KPI.
- Quy tắc tuần học và cửa sổ sinh viên còn đăng ký, gồm ngày hủy giữa tuần và 45 ngày đăng ký thiếu.
- Bảy KPI, mức nghiêm trọng và ngưỡng chấp nhận của các quy tắc.
- Câu hỏi nghiên cứu, tiêu chí thành công và cấu hình thực nghiệm với giảng viên hướng dẫn.
- Commit và push chỉ thực hiện khi người dùng xác nhận.

Hiện chưa có quyết định mới về xử lý dữ liệu được người dùng xác nhận. Các công nghệ và bốn bảng cốt lõi được xác định theo đề cương; việc dùng output đối chứng dưới .cache là lựa chọn kiểm tra có thể tái lập.

## Danh sách phiên bản đề xuất

Các thay đổi profiling có sẵn trước Nhiệm vụ 1 gồm README.md, docs/data_profiling.md, scripts/profile_oulad.py, tests/test_profile_oulad.py và bốn tệp trong reports/data_profiling. Tệp mới của Nhiệm vụ 1 là docs/research_progress.md. Các báo cáo chỉ chứa số liệu tổng hợp.

Sau khi được người dùng xác nhận, có thể lưu riêng phần profiling đã kiểm chứng và biên bản hiện trạng bằng thông điệp commit sau.

```text
feat: add reproducible OULAD source profiling and validation
```

```powershell
git add -- README.md docs/data_profiling.md docs/research_progress.md scripts/profile_oulad.py tests/test_profile_oulad.py reports/data_profiling/data_profile.json reports/data_profiling/data_profile.csv reports/data_profiling/data_quality_report.md reports/data_profiling/source_checksums.sha256
git diff --cached --check
git diff --cached --stat
git diff --cached
git commit -m "feat: add reproducible OULAD source profiling and validation"
```

Phần thiết kế tháng 12 sau khi hoàn thiện và được xem xét có thể lưu bằng thông điệp docs: specify OULAD ETL research design. Mọi lệnh trong mục này mới là đề xuất.

## Điều kiện chuyển sang tháng 01/2027

Hoàn thiện bộ tài liệu tháng 12 và kiểm tra các liên kết, Mermaid, công thức KPI, SQL và số liệu dẫn chứng. Những quyết định ảnh hưởng số liệu phải có trạng thái được duyệt hoặc chỉ rõ ràng buộc chặn triển khai. Giữ checksum nguồn và các kiểm thử làm đường cơ sở.

Tháng 01 sẽ bắt đầu bằng kiểm tra Docker Engine và lập ma trận phiên bản. Sau đó xây Compose tối thiểu cho MinIO và môi trường thực thi Python, kiểm tra lưu/đọc Parquet qua S3, rồi phát triển Extract có manifest và ghi dữ liệu theo phiên bản. Tiếp tục chuẩn hóa kiểu dữ liệu, báo cáo lỗi và đối soát số dòng/tổng click theo đặc tả đã duyệt. Các lớp kho, dbt, giả danh hóa và điều phối tiếp tục theo mốc của đề cương.
