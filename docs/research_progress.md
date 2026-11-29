# Tiến độ kỹ thuật và quyết định thiết kế

Cập nhật ngày 29/11/2026, Asia/Bangkok. Giai đoạn 2 hoàn tất phần thiết kế sản phẩm kỹ thuật. Người dùng đã xác nhận chính sách nguồn/KPI; sau kiểm tra ngày length, chốt biên cuối bao gồm. Các phép tích hợp hạ tầng thuộc kiểm chứng triển khai Giai đoạn 3.

## Phạm vi đã áp dụng

Bám các mục 10, 12–14 và tiến độ 13.2 của thuyết minh đề cương. Bốn bảng cốt lõi là courses, studentRegistration, studentVle, vle. Ba bảng bổ sung được đặc tả và dùng để đối soát. Stack giữ Python, DuckDB, dbt, MinIO, Parquet, Great Expectations, HMAC-SHA-256, Prefect Cloud, Docker Compose và Superset.

Phạm vi Giai đoạn 2 theo yêu cầu mới tập trung vào thiết kế sản phẩm kỹ thuật. Các kế hoạch tổng quan học thuật và kiểm chứng tham khảo trong phiên bản tiến độ trước đã được thay bằng bộ sản phẩm kỹ thuật bên dưới.

## Đường cơ sở được kế thừa

- Repo hiện có trên main, commit cục bộ gần nhất khi bắt đầu thiết kế là 679e5a0a944c539ad3d0d31d96661a6c92fff60b, thông điệp feat: add reproducible OULAD source profiling and validation. Working tree sạch trước khi tạo sản phẩm Giai đoạn 2.
- Trước đó, ngày 29/11, kiểm tra Nhiệm vụ 1 đã chạy 5/5 tests, pip check, checksum 7/7, đếm độc lập 10.900.970 dòng, đối chiếu profiling JSON/CSV/manifest giống từng byte và Markdown khớp ngoài metadata. Lần profiling đối chứng mất 49,42 giây.
- Nguồn gồm assessments 206 dòng, courses 22, studentAssessment 173.912, studentInfo 32.593, studentRegistration 32.593, studentVle 10.655.280 và vle 6.364.
- Báo cáo gốc ở reports/data_profiling giữ metadata lần chạy 16/11 để làm đối chứng. Giai đoạn 2 tái sử dụng báo cáo này, bổ sung phép đo mới về trùng và KPI.
- Bộ nguồn và bộ profiling hiện có được giữ nguyên. Mọi phân tích bổ sung dùng bảng tạm cục bộ; nguồn được mở để đọc.

## Sản phẩm đã tạo hoặc cập nhật

| Tệp | Trạng thái và minh chứng |
|---|---|
| docs/data_dictionary.md | Đã viết 43 trường của bảy bảng, kiểu nguồn/đích, khóa, grain, NULL, miền giá trị, chuyển đổi và ERD Mermaid |
| docs/data_quality_rules.md | Đã viết quy tắc theo ID, severity, threshold, cách xử lý, số đo hiện tại và điểm tích hợp GX |
| docs/architecture.md | Đã viết luồng logic/triển khai, MinIO layout, HMAC, publish gate, lỗi, idempotency, Star Schema, bảy KPI, SQL tham chiếu, module/config, kế hoạch tích hợp và thực nghiệm |
| scripts/analyze_student_vle.py | Đã thực thi phân tích read-only cả nguồn, các biến thể trùng, các nhóm tuần và resource, domain và cửa sổ đăng ký |
| reports/student_vle_analysis/analysis.json | Đã tạo kết quả tổng hợp, checksum nguồn, môi trường, các phương án và thành phần KPI |
| tests/test_student_vle_analysis.py | Đã thực thi ba bài bổ sung cho trùng/click/tuần âm, SQL đăng ký/click dương và biên cuối khóa–hủy |
| README.md | Đã cập nhật trạng thái, liên kết tài liệu và lệnh chạy lại |
| docs/research_progress.md | Biên bản hiện tại, các quyết định được xác nhận và điều kiện triển khai |

Các sơ đồ Mermaid gồm ERD nguồn, pipeline logic, deployment và Star Schema. Đã kiểm tra cấu trúc khai báo bằng đọc nội dung; chưa có trình render Mermaid trong runtime để kiểm tra hình ảnh. Cần xem hiển thị trên GitHub khi người dùng duyệt phiên bản.

## Kết quả phân tích mới đã thực thi

| Phương án | Số dòng | Tổng click toàn nguồn | Click cửa sổ KPI đã chốt |
|---|---:|---:|---:|
| Giữ nguyên | 10.655.280 | 39.605.099 | 37.342.849 |
| DISTINCT toàn dòng | 9.868.110 | 38.343.063 | 36.139.737 |
| SUM theo khóa nghiệp vụ từ toàn nguồn | 8.459.320 | 39.605.099 | 37.342.849 |

Có 1.614.505 nhóm khóa nhiều dòng, 1.179.074 nhóm có nhiều giá trị click. 642.613 nhóm exact duplicate chứa 1.429.783 dòng, tương ứng 787.170 dòng dư. Tổng 2.195.960 dòng dư theo K bao gồm phần dư exact; không cộng hai số lại.

DISTINCT làm mất 1.262.036 click toàn nguồn, giảm 3,18655%. Có 876 trong 879 nhóm module–presentation–week nguồn bị thay đổi click, gồm tuần âm. Mức giảm tương đối lớn nhất là 13,0769%. SUM theo K giữ tổng click và các thành phần membership. Các KPI đếm người học hoặc ngày hoạt động giữ nguyên giữa các phương án khi cùng tập đủ điều kiện.

Kết quả KPI đủ điều kiện có 817 nhóm đợt mở–tuần. Kiểm tra SQL Resource Engagement trả 7.897 nhóm; tổng theo tài nguyên khớp 37.342.849 click đủ điều kiện. Các con số đủ điều kiện áp dụng ngày 0..length bao gồm hai đầu, từ ngày đăng ký đến trước ngày hủy, giữ NULL ngày đăng ký và ghi riêng coverage. Đã kiểm tra ngày length trước khi chốt, có 9.551 click đủ điều kiện tại biên cuối.

Kiểm tra bổ sung cho thấy vle.id_site duy nhất đơn lẻ trên bộ nguồn hiện tại; studentInfo.id_student không duy nhất đơn lẻ. Khóa ghép có ngữ cảnh đợt mở vẫn được dùng trong hợp đồng join.

## Kiểm chứng Giai đoạn 2

| Kiểm tra | Kết quả thực tế |
|---|---|
| Script phân tích bổ sung | Chạy thành công, assert row/sum đối soát query nguồn độc lập |
| Dữ liệu nguồn | Checksum trước/sau script và đối chiếu manifest profiling đều khớp 7/7 |
| Các phương án | Count, click, active students và student-days đối soát giữa ba biến thể theo tuần |
| Unit tests | 8/8 đạt ở lần cuối, gồm 5 bài cũ và 3 bài mới |
| SQL trong architecture.md | Đã thực thi cả hai block trên nguồn; C/A/D/E, tỷ lệ và trung bình khớp JSON, resource totals khớp |
| Boundary fixture của SQL | Đã kiểm tra đăng ký ngày 2, hủy ngày 4, NULL đăng ký, tuần population bằng 0, click bằng 0 và ngày length trùng ngày hủy |
| Tài liệu | Đã đối chiếu đủ tên 43 trường trong profiling và kiểm tra link nội bộ, fence Markdown |
| Chức năng hạ tầng | Mới thiết kế, chưa chạy integration test MinIO/GX/dbt/Prefect/Superset |

Lần kiểm tra SQL đầu với các view lồng nhau bị hết hạn mức spill 6 GiB khi truy vấn Resource Engagement. Đã đổi các tập trung gian sang bảng tạm, tổng hợp trước khi nối với bảng KPI, rồi thực thi lại thành công. Điều này bổ sung căn cứ thực tế để giới hạn việc inline các truy vấn lớn và đo RAM/đĩa khi triển khai. Cơ sở dữ liệu kết nối tạm đóng khi kiểm tra kết thúc; các thư mục cache trống có thể còn.

Bộ phân tích được thiết kế để số liệu ổn định, metadata không chứa thời gian. Chưa thực hiện thêm một lần toàn bộ phép phân tích mới chỉ để chứng minh bitwise reproducibility; tính tái lập thống kê đã được hỗ trợ bởi nhóm/query độc lập, assertions và đường cơ sở profiling. Khi sửa logic phân tích cần chạy lại và so sánh kết quả.

## Quyết định kỹ thuật đã xác nhận và thiết kế triển khai

| ID | Đề xuất | Hệ quả và trạng thái |
|---|---|---|
| D-01 | Bronze/Silver giữ multiplicity, Gold SUM theo K | Người dùng đã duyệt; bảo toàn và đối soát 39.605.099 click nguồn, tách chênh lệch theo lý do |
| D-02 | Tuần floor(day/7), ngày 0..6 là tuần 1 hiển thị | Người dùng duyệt tuần/ngày âm; biên cuối bao gồm đã chốt sau đo 9.551 click đủ điều kiện tại length |
| D-03 | Cửa sổ [registration, unregistration), NULL hủy là cửa sổ mở | Người dùng đã duyệt; chỉ đếm hoạt động khi tổng click hợp lệ dương |
| D-04 | Thiếu ngày đăng ký giữ unknown và báo coverage | Người dùng duyệt giữ NULL và cảnh báo cho 45 dòng; không suy ngày đăng ký. 93 Withdrawn thiếu ngày hủy tiếp tục gắn cờ |
| D-05 | week_from/week_to giữ NULL và lịch unknown | Người dùng đã duyệt cho phép cặp NULL khi lịch unknown; không điền 0 hoặc dùng lịch dự kiến lọc click thực |
| D-06 | HMAC cùng key_version xuyên bảng | Khóa ngoài Git, rotate bằng rebuild cả version; mới thiết kế |
| D-07 | Versioned build và snapshot serving chỉ đọc | Chặn ERROR trước publish, giữ bản trước, một writer; mới thiết kế |
| D-08 | Gold có fact_activity_daily và fact_enrollment | Mẫu số lấy độc lập từ registration, tránh join hai fact làm tăng dòng; mới thiết kế |

Các quyết định đã được xác định bởi đề cương gồm công nghệ, bốn bảng cốt lõi và phân tích theo tuần. Người dùng đã cho phép thực hiện thiết kế và phân tích bổ sung. D-01 đến D-05 đã được xác nhận theo nội dung trên. D-06 đến D-08 là thiết kế kỹ thuật giữ nguyên, cần integration test khi triển khai. Điều kiện hoạt động dương và sổ đối soát phạm vi KPI được đưa vào SQL và kiểm thử.

## Đối chiếu tiến độ

| Mốc | Trạng thái |
|---|---|
| 12/2026 — khảo sát và thiết kế hệ thống | Hoàn tất thiết kế kỹ thuật, đã cập nhật policy được duyệt và kiểm tra biên cuối; hình render Mermaid là kiểm tra trình bày còn lại |
| 01/2027 — Docker Compose, MinIO, ETL ban đầu | Đã có module/config/storage contract và thứ tự triển khai; chưa xây runtime pipeline |
| 02/2027 — các lớp dữ liệu, Star Schema, dbt, giả danh hóa | Đã có thiết kế, cần triển khai và integration test |
| 03/2027 — điều phối và thực nghiệm tái lập | Đã mô tả worker, retry/publish và kịch bản; chưa chạy |
| 04/2027 — dashboard và hiệu năng | Đã có KPI/công thức, chưa xây dashboard hoặc đo hiệu năng kho |
| 05/2027 — hoàn thiện và bảo vệ | Chưa thực hiện |

Mức đáp ứng mốc tháng 12 ở đây đánh giá phần sản phẩm kỹ thuật. Báo cáo tổng quan nghiên cứu trong đề cương chưa được tạo trong yêu cầu mới giới hạn phạm vi kỹ thuật.

## Những vấn đề còn tồn tại

- Chưa chứng minh nguyên nhân nghiệp vụ của trùng studentVle. Policy giữ multiplicity/SUM đã được người dùng phê duyệt, vẫn lưu phân tích độ nhạy DISTINCT.
- Phân loại score/IMD/ngày đăng ký/tuần kế hoạch và các bất nhất hủy học cần được giảng viên xem xét.
- Bảy KPI đã được rà soát nhất quán với các quyết định người dùng. Chỉ tính hoạt động có tổng click dương; triển khai phải khớp SQL tham chiếu và sổ đối soát.
- Chưa chốt ma trận dependency/image và quyền runtime. Phải kiểm tra GX–DuckDB, dbt-duckdb, duckdb-engine–Superset, đường đọc Parquet S3, MinIO distribution và Prefect worker.
- Giới hạn bộ đệm không bảo đảm RAM toàn tiến trình bằng giới hạn đó. Các query đối soát cần đủ đĩa spill, không mở writer cùng tệp với reader Superset.
- Atomicity của manifest và chuyển snapshot serving cần kiểm thử riêng. Đầu ra profiler hiện tại ghi tuần tự bốn tệp, chưa có giao dịch publish.
- HMAC, quarantine và quality gate mới ở mức thiết kế, chưa có kết quả kiểm thử hạ tầng tương ứng.

## Điều kiện và thứ tự Giai đoạn 3

1. Ghi D-01 đến D-05, quy tắc click dương và biên length bao gồm vào cấu hình policy_version; dùng số liệu hiện có làm đường cơ sở kiểm thử.
2. Chốt runtime có thể tái lập và image versions; xác nhận Docker Linux engine, quyền mount, S3 và dung lượng đĩa.
3. Xây Compose tối thiểu MinIO + Python runtime, thử put/get Parquet và restart.
4. Lập trình Extract batch và manifest Bronze, đối soát count/checksum và chạy lại.
5. Phát triển Normalize/Validation/flags, HMAC và Silver theo mốc đề cương; thử lỗi dữ liệu và recovery trước công bố.
6. Triển khai dbt/Gold, điều phối, serving và Superset theo các mốc tiếp theo.

Nhóm có thể bắt đầu lập kế hoạch kỹ thuật và thử nghiệm tương thích sau khi được cho phép sang Giai đoạn 3. Các policy nguồn/KPI đã được xác nhận; mọi thay đổi ngữ nghĩa mới cần được xem xét theo phiên bản.

## Đề xuất lưu phiên bản

Danh sách thay đổi Giai đoạn 2 gồm README.md, ba tài liệu thiết kế, docs/research_progress.md, script phân tích, tests bổ sung và analysis.json. Báo cáo JSON khoảng 1,36 MB chứa số liệu tổng hợp theo học phần, tuần và tài nguyên cùng ba phương án; không xuất định danh sinh viên từng bản ghi.

```powershell
git add -- README.md docs/data_dictionary.md docs/data_quality_rules.md docs/architecture.md docs/research_progress.md scripts/analyze_student_vle.py tests/test_student_vle_analysis.py reports/student_vle_analysis/analysis.json
git diff --cached --check
git diff --cached --stat
git diff --cached
git commit -m "docs: specify OULAD ETL architecture and validate source duplicate policies"
```

Đây là lệnh đề xuất để người dùng kiểm tra. Người dùng đã cho phép staging, commit theo message trên và push main không force khi remote không xung đột; kết quả thao tác được báo trong chat và Git log.

## Kết quả chốt Giai đoạn 2

Đã bổ sung kiểm tra nguồn tại ngày length trên cả 22 đợt mở, có 9.552 click tại biên, trong đó 9.551 đủ điều kiện. Cửa sổ khóa chốt bao gồm ngày length, cửa sổ hủy vẫn loại ngày hủy. Đây là quyết định sản phẩm dựa trên kiểm tra dữ liệu theo yêu cầu người dùng.

Sổ đối soát gồm 37.342.849 click KPI + 2.147.947 trước khóa + 112.565 từ ngày hủy + 1.738 chưa biết ngày đăng ký = 39.605.099 click. Các bucket loại trừ lẫn nhau; 0 click sau khóa và 0 click lỗi trên nguồn hiện tại. 45 hồ sơ thiếu ngày đăng ký vẫn giữ NULL; 516 dòng tương tác trong khóa liên quan đóng góp 1.738 click ngoài phạm vi đủ điều kiện.

Không còn vấn đề chặn việc lưu phiên bản thiết kế Giai đoạn 2. Kiểm chứng adapter, Docker Engine, MinIO, HMAC runtime, publish và Superset là điều kiện của triển khai Giai đoạn 3, chưa được thực hiện ở đây.

Kết quả thao tác lưu phiên bản trong phiên Codex: kiểm tra đúng tám tệp, UTF-8, kích thước, mẫu khóa bí mật và Git ignore đều đạt. Remote main khớp commit nền 679e5a0. Tuy nhiên git add bị hệ thống từ chối tạo .git/index.lock dù quyền ghi đã được cấp; staging vẫn rỗng nên chưa tạo commit hoặc push mới. Đây là trở ngại quyền ghi metadata Git, tách biệt với mức sẵn sàng của thiết kế.
