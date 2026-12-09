# Current milestone — Final System Acceptance & Technical Handover (G7)

G0–G6 PASS/user accepted. G6_COMPLETE: commit `671feb0360910ee181e03f53b9971613b789792b`, annotated tag `v0.4.0-superset-dashboard`, clean tree/remote/ACL verified. G7 completes the requirement matrix, classified data/benchmark/test ledger, safe Local/Azure/post-boot/demo runbooks and Word report material without editing Word or rerunning ETL. G7 read-only capture confirms both Prefect deployments paused, runner stopped, all four existing containers running and published pointers unchanged. Final tag target `v1.0.0-research-complete` only marks research-scope completion after native release gates, not production-readiness. See [Final System Acceptance](../FINAL_SYSTEM_ACCEPTANCE.md) and [handover](technical_handover.md). Older entries are historical evidence, not current authorization to rerun stages.

# Historical G6 pre-release checkpoint (superseded)

G5_COMPLETE was accepted at commit `001525b53d82c531ceae3a3be08850fad57b1819`, annotated tag `v0.3.0-prefect-orchestration`. G6.1–G6.4 passed: existing Superset/Gold read-only integration, seven KPI Dashboard, bounded operational acceptance, isolated import/bootstrap/export and Superset-only restart persistence. The current release target is `v0.4.0-superset-dashboard`, conditional on executed staging/secret/clone/remote gates. G7 is not started. See [G6 acceptance](g6_acceptance.md). Older checkpoints below are historical, not current authorization or pending work.

# Historical G5 release-preparation checkpoint (superseded)

G5.1–G5.4 dedicated Prefect Hobby/runtime/Linux locks, isolated Azure MinIO, CSV
checksum and approved HMAC backup recovery passed. G5.5 executed real CSV Bronze,
Silver and Gold on Azure, verified Linux acceptance, 110 dbt tests and independent
KPI reconciliation, then published all three layers with CAS and readback. The exact
Bronze IAM exception was revoked; existing identities/policies were preserved.

G5.6 verified two actual Azure reuse runs (13.103905s / 9.177345s Cloud duration),
three Completed tasks each, same 3 receipt hashes, offline stopped-runner queue and
Cloud request idempotency. Published objects, pointer bytes/ETags and full-build
receipts stayed unchanged. Deployment paused and runner stopped; Local preserved.

Release preparation integrates CSV/platform/lock/provenance changes and fixes private
config creation, immutable auxiliary quality telemetry and pinned historical metadata
reads. G5.7 commit/clone/reproduction/secret/index/remote gates remain required; do not
infer a release from this document. No G6/G7 action is authorized by this entry.

Limitations: segmented warm-cache full build, sampled cgroup memory (not RSS), no
continuous whole-pipeline disk peak/comparable full E2E wall time; Azure cost query
HTTP429 means actual cost unavailable, not zero. Detailed evidence and counts:
[g5_acceptance.md](g5_acceptance.md). Older entries below retain decision history.

---

# Cập nhật hiện hành — G4.7 (08/12/2026)

Gold đã công bố và verify bằng CAS, 14 models/14 Parquet/portable DuckDB; 4 dimensions, 2 facts, 2 marts, 2 KPI views, 7 KPI. Fact bảo toàn 39.605.099 click; Mart/KPI 37.342.849, 817 engagement và 8.613 resource. Snapshot/manifest/fingerprint và benchmark thực nằm trong README; không thay CSV/Bronze/Silver, key v1, registry hoặc credentials cũ.

FG-M1 và 3 full benchmark, IAM riêng và publication/read-back/reuse đã PASS theo log vận hành. 234 tests trước sửa reader, sau đó 27 targeted (3 mới) cho 237 bài riêng biệt. Lỗi readback do Hive inference table=... đã sửa, không đổi dữ liệu. Bổ sung 3 kiểm thử archive Gold; clone release cần chạy 130 fixtures trên venv mới và kiểm cả fingerprint hiện hành/lịch sử trước push/tag. Chưa coi Git release hoàn tất chỉ từ tài liệu này. G5 chưa triển khai, không tự chuyển bước.

Các mục bên dưới là lịch sử tại thời điểm ghi nhận; giới hạn ACL/số tests/version cũ đã được thay thế theo các mốc hardening và release sau đó, không phải trạng thái hiện hành.

# Tiến độ kỹ thuật và quyết định thiết kế

Trạng thái mới nhất ngày 02/12/2026: triển khai Silver có kiểu, kiểm định và HMAC; xem biên bản cuối tài liệu. Các mục Giai đoạn 2 và các bước trước giữ nguyên bối cảnh lịch sử.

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

## Bước 3.2 — cấu hình Docker Compose và MinIO

Khi bắt đầu bước này, Git đã sạch trên main với commit dd649f3 (docs: specify OULAD ETL architecture and validate source duplicate policies). Đây là trạng thái mới thay cho lần thử lưu phiên bản bị chặn ở trên.

Đã xác minh nguồn chính thức MinIO Community hiện source-only, repository archive. Chọn release RELEASE.2025-10-15T17-29-55Z, commit đầy đủ 9e49d5e7a648f00e26f2246f4dc28e6b07f8c84a, có bản sửa security được nêu trong release. Mã nguồn được build bằng Golang 1.24.8, runtime Alpine 3.22.2, cả hai base image cố định digest từ registry chính thức. Source tarball đã đọc và băm thực tế 24.232.282 byte, SHA-256 45521908307306e925c98d629e1c17d78c8b72b6ee242b1bfb1409f7d8ee5841.

Tệp mới gồm compose.yaml, docker/minio/Dockerfile, scripts/minio_check.py và tests/test_minio_check.py. Đã cập nhật .env.example, .gitignore và README. Credentials được tạo ngẫu nhiên vào .env cục bộ và không in ra log. Build context chỉ gồm docker/minio, không đưa .env hoặc CSV nguồn vào image build.

| Phép kiểm tra | Kết quả thực tế |
|---|---|
| Docker CLI và Compose | Client 29.7.2; Compose v5.5.1 |
| Docker Server từ phiên Codex | Bị permission denied khi truy cập npipe dockerDesktopLinuxEngine; không kết luận server đang tắt |
| Compose config --quiet | Đạt với .env cục bộ |
| Cấu trúc Compose | Một service, localhost ports 9000/9001, named volume, network riêng, healthcheck và restart policy đạt kiểm tra cấu hình |
| Secret/Git ignore | .env bị bỏ qua, .env.example không có mật khẩu |
| Unit tests | 10/10 đạt; hai bài mới kiểm tra init không ghi đè credentials và cấu trúc request S3 ký có payload hash |
| Build và Compose up | Ban đầu Codex bị Docker pipe permission denied; ngày 01/12/2026 người dùng build thành công trong 993,8 giây và Compose up healthy |
| Container, health, S3 thật và restart persistence | Log người dùng xác nhận healthy, S3 authenticated/PUT-GET/restart persistence PASS; Codex kiểm tra S3 có ký và readiness độc lập thành công |
| Console HTTP/login | HTTP 200 được script người dùng và Codex xác nhận tại 127.0.0.1:9001; chưa kiểm tra đăng nhập UI thủ công |

Không thể cấp quyền named pipe bằng công cụ filesystem hiện tại vì đường dẫn không biểu diễn được trong permission API. Docker CLI đã thử lại và vẫn bị từ chối. Không thay đổi quyền Docker Desktop hay chuyển sang engine/dịch vụ khác. Cấu hình đã sẵn sàng để chạy từ PowerShell người dùng có quyền Docker; lệnh và script kiểm tra có trong README.

Bước 3.2 đã hoàn tất triển khai và kiểm chứng theo kết quả ngày 01/12/2026 dưới đây. Hạ tầng CE archive chỉ giới hạn môi trường phát triển localhost ở bước này. Chưa có thao tác Git staging, commit hoặc push.

### Minh chứng hoàn tất ngày 01/12/2026

- Log PowerShell người dùng cung cấp xác nhận image oulad-etl-minio:release-2025-10-15-9e49d5e đã build; manifest list SHA-256 e326aef16902a197e76378cfec0301c1fdd2b98bbfdf90185bfa4969de5693be. Digest lấy từ log build, chưa truy vấn Docker inspect độc lập từ Codex.
- Compose đã tạo named volume oulad-etl-datawarehouse_minio_data, network oulad-etl-datawarehouse_storage và container oulad-etl-datawarehouse-minio-1 healthy. Cổng hiển thị chỉ bind 127.0.0.1:9000–9001.
- Container ID trong kết quả script là f1ff88f9c22a93e45a7d69c5f98eefa10093d47ddaaf599c8566700eaefede00.
- minio_check.py trả s3_authenticated=PASS, put_get=PASS, restart_persistence=PASS và console_http=PASS. Bucket smoke riêng oulad-smoke-840e6476ec34eda0 đã được script dọn sau kiểm tra.
- Codex kiểm tra độc lập qua HTTP/S3 tại localhost: readiness 200, Console 200, GET danh sách bucket ký AWS Signature V4 thành công. Không xuất thông tin đăng nhập hoặc nội dung danh sách bucket vào log.
- Lần build trước thất bại khi ổ C còn 0 byte; log Docker có I/O error và journal abort. Sau khi người dùng giải phóng dung lượng và mở lại Docker Desktop, build và phép thử runtime đã thành công.

Chưa triển khai Extract, Silver, Gold, dbt, Prefect hoặc Superset trong bước này. Các phép thử trên chứng minh S3 và dữ liệu còn qua restart container, chưa phải thử nghiệm khôi phục sau mất điện hoặc hỏng đĩa.

## Bước 3.4 — Bucket và module Object Storage

Hoàn tất ngày 01/12/2026. Thiết kế hiện tại dùng một bucket oulad và các prefix bronze/, silver/, gold/, nên giữ nguyên thiết kế thay cho ba bucket vật lý. Prefix được cấu hình và chưa tạo marker hoặc dữ liệu ETL.

Tệp tạo mới gồm src/load/storage.py, scripts/init_storage.py và tests/test_storage.py. Đã cập nhật requirements.txt, .env.example, .env cục bộ, docs/architecture.md, README.md và tài liệu này. Các thay đổi Compose/MinIO của bước 3.2 còn nguyên trong working tree.

- SDK boto3 1.44.16 và python-dotenv 1.2.4 được cài trong .venv Python 3.14.3. pip check đạt. Các dependency trực tiếp được ghim phiên bản trong requirements.
- Module đọc endpoint, region, bucket, ba prefix và credentials từ .env/môi trường; môi trường tiến trình có ưu tiên. Access key và secret không xuất qua repr của cấu hình.
- Tạo mới oulad trả created=true; các lần gọi tiếp theo trả created=false, không ghi marker, không sửa policy hoặc xóa bucket.
- Bucket không có access policy và ACL không cấp quyền Group. Phép thử anonymous LIST và GET object đều bị HTTP 403 trước và sau restart.
- Đã ghi object probe ngẫu nhiên, download khớp byte và checksum. Phiên Codex bị Docker pipe permission denied khi restart, nên người dùng thực thi docker compose restart minio và xác nhận “đã restart”.
- Sau xác nhận, Codex dùng SDK đọc lại nội dung khớp SHA-256, xác minh metadata sở hữu, kiểm tra ẩn danh lần nữa, xóa đúng probe rồi xác nhận HEAD object trả 404.
- State .cache/storage-probe.json đã được dọn. Kiểm tra cuối bằng SDK trả bucket list gồm oulad và KeyCount=0. Bucket và named volume vẫn được giữ.
- Unit tests tổng cộng 19/19 đạt. Chín bài mới kiểm tra precedence/credentials, bootstrap lặp lại, race tạo bucket, lỗi 403, policy/ACL cần review và giới hạn cleanup probe.

Các tệp bí mật và cache tiếp tục được Git bỏ qua. Các prefix/lớp dữ liệu chỉ được cấu hình; chưa có Extract hoặc dữ liệu Bronze/Silver/Gold được nạp. Bước 3.4 không có vấn đề chặn còn lại; giới hạn thao tác Docker từ Codex vẫn tồn tại nhưng phép thử persistence đã được hoàn tất với restart do người dùng thực hiện. Chưa staging, commit hoặc push.

## Bước 3.5–3.6 — Extract và Bronze trên dữ liệu thực

Hoàn tất ngày 01/12/2026. Chỉ triển khai Extract/Bronze; không triển khai Silver, Gold, dbt, Prefect hoặc Superset. Không sửa CSV, không loại trùng hoặc giả danh hóa. Bucket riêng tư oulad và các prefix đã thiết kế được giữ nguyên.

Tạo src/extract/oulad.py, src/extract/bronze.py, scripts/run_bronze.py, tests/test_bronze.py và reports/bronze_extraction/*.json. Bổ sung session token ẩn khỏi repr trong src/load/storage.py; cập nhật .env.example, README và biên bản này. Các thay đổi hạ tầng từ bước trước được giữ nguyên, không staging/commit/push.

### Minh chứng nghiệm thu

| Phép kiểm tra | Kết quả thực tế |
|---|---|
| Đọc và kiểm tra schema nguồn | Đủ bảy CSV, đúng tên/thứ tự 43 cột nguồn; thêm hai cột lineage mỗi bảng |
| Chuyển đổi và upload | Bảy Parquet ZSTD, tổng 33.909.135 byte từ 464.367.129 byte CSV |
| Tổng số dòng | 10.900.970; studentVle 10.655.280 |
| Tổng sum_click | 39.605.099, không làm mất multiplicity |
| SHA-256 CSV | Khớp baseline 7/7 trước xử lý và sau đọc lại, trước công bố |
| Đối soát từ MinIO | Download đủ bảy Parquet, checksum khớp; so từng trường theo ordinal, mismatched_rows=0 cả bảy bảng |
| NULL | Khớp baseline: assessments.date 11; score 173; imd_band 1.111; registration date 45/unregistration 22.521; mỗi week_from/week_to 5.243 |
| Công bố | Một manifest complete và published/bronze.json; chỉ ghi sau đối soát toàn bộ |
| Chạy lại | reused, pointer_updated=false; giữ đúng bảy Parquet/một manifest/một con trỏ, chỉ thêm log lần chạy |
| Thời gian | Công bố hợp lệ 22,513 giây; chạy lại và đối soát 14,896 giây |
| Quyền runtime | STS GetObject/PutObject giới hạn namespace Bronze/manifest/quality/pointer; thử ListBuckets và đọc Gold bị HTTP 403 |
| Unit tests | 25/25 đã chạy đạt, gồm 19 bài kế thừa và sáu bài mới |

Source version `3bfc3679cf12764b2c20131e8b1077a3ed67f749c94e5ca77ee1087ff1be3852`; dataset version `e8912934af6a5b6586d1cce1c0c21763c6a3101dc99866c7c745671a26a0acab`. Run công bố `594cb76621f04446ab42431d18aaa8b2`, run đối chứng `496d84c466ee445cac405bebec846d35`; báo cáo JSON tại reports/bronze_extraction và quality/run_id tương ứng. Manifest hiện tại chứa schema, checksum, bytes, rows, NULL và thời gian từng bảng; hash version không phụ thuộc thời gian/run ID.

Đối soát từng ô cùng ordinal bảo toàn bản ghi trùng, ngày âm và biểu diễn chuỗi. Bronze giữ các cột nguồn VARCHAR nullable; trường trống kể cả có dấu nháy biểu diễn NULL theo baseline. Không suy diễn kiểu nghiệp vụ tại đây. SQL tính tổng click chỉ là phép đo, không cập nhật dữ liệu.

### Lỗi đã phát hiện và khắc phục

Lần thử đầu dùng allow_quoted_nulls=false khiến ô `""` thành chuỗi rỗng, dù số dòng và click vẫn khớp. Đã nhận diện bằng đối soát NULL độc lập với profiling, sửa thành true, thêm guard NULL baseline trước công bố và bài kiểm thử hồi quy. Dataset thử `1ce470ce…` đã được thu hồi đúng chín object do lần thử tạo (bảy Parquet, một manifest, một con trỏ), xác minh namespace/checksum trước thao tác; không xóa bucket, volume hoặc dữ liệu có sẵn. Giữ hai log lịch sử 68051c…/ecb825… để truy vết; các log đó không phải snapshot nghiệm thu. Sau sửa đã chạy lại từ CSV thực và tái kiểm chứng lần chạy lặp.

Giới hạn: single PUT tối đa 5 GiB/object, STS session một giờ chưa tự gia hạn, chưa kiểm thử nhiều máy ghi đồng thời hoặc mất điện. Đổi nội dung Parquet trên cùng source version bị khóa bất biến chặn, cần thiết kế migration trước thay đổi hợp đồng. Các giới hạn này không chặn bộ OULAD hiện tại. Lệnh chạy, cấu trúc object, cơ chế retry/publish và hướng dẫn bảo mật nằm trong README. Không tự chuyển sang bước tiếp theo.

## Silver — triển khai và đối soát ngày 02/12/2026

Phạm vi thực hiện: chỉ Bronze → kiểm định/chuẩn hóa → HMAC → Silver. Không sửa CSV hoặc Bronze, không bỏ dòng, không triển khai Gold/dbt/Prefect/Superset, không commit hoặc push. Quyết định IMD đã được hỏi riêng và người dùng phê duyệt: giữ nhãn gốc, thêm imd_band_normalized với mapping 10-20 → 10-20%, giữ NULL.

Tạo src/transform/pseudonymize.py, src/transform/normalize.py, src/transform/silver.py, src/quality/silver.py, scripts/run_silver.py, tests/test_silver.py và reports/silver_validation/*.json. Cập nhật requirements.txt (GX 1.25.0, pandas 3.1.2), .env.example, README, Data Dictionary và tiến độ. .env cục bộ chỉ bổ sung HMAC_KEY_FILE/HMAC_KEY_VERSION, không chứa khóa HMAC. Không sửa các module Bronze/Object Storage; các thay đổi từ bước trước được giữ nguyên trong working tree.

| Bảng | Dòng Bronze | Dòng Silver | Parquet Silver (byte) |
|---|---:|---:|---:|
| assessments | 206 | 206 | 3.296 |
| courses | 22 | 22 | 1.452 |
| studentAssessment | 173.912 | 173.912 | 1.689.929 |
| studentInfo | 32.593 | 32.593 | 1.219.510 |
| studentRegistration | 32.593 | 32.593 | 1.182.980 |
| studentVle | 10.655.280 | 10.655.280 | 36.913.705 |
| vle | 6.364 | 6.364 | 31.207 |
| Tổng | 10.900.970 | 10.900.970 | 41.042.079 |

### Minh chứng của hợp đồng cuối cùng

- Dataset version: 7a64b7faedecae8e433ff635dc7ed58aca43cdfe3322cccdfe0c4aadfe87a758. Source version kế thừa Bronze: 3bfc3679cf12764b2c20131e8b1077a3ed67f749c94e5ca77ee1087ff1be3852.
- Run công bố 81571790c6644dcab40d8434a6374df3: published, 69,510 giây. Run đối chứng 8f12d17a65134540bc69eafffc4e3fa7: reused, 39,813 giây, pointer_updated=false. Báo cáo có bản cục bộ trong reports/silver_validation và bản MinIO quality/run_id tương ứng.
- Manifest complete tại manifests/dataset_version=<version>/silver.json; con trỏ published/silver.json có checksum manifest. Bảy object silver/dataset_version=<version>/table=<table>/part-00000.parquet đã upload/download kiểm tra SHA-256, schema, số dòng và giá trị từng ô so với phép biến đổi đã kiểm định. Mọi bảng mismatched_rows=0; ordinal một–một với đầu vào.
- 12 quan hệ FK trước HMAC và 12 quan hệ sau HMAC đều không có dòng mồ côi; PK các bảng cha không NULL/trùng. Không áp đặt uniqueness khóa nghiệp vụ studentVle. Exact excess 787.170 và business-key excess 2.195.960 vẫn giữ nguyên.
- 28.785 ID sinh viên distinct → 28.785 student_key distinct, cùng HMAC domain/key_version v1 trên cả bốn bảng liên quan; không va chạm canonical hoặc HMAC, khóa hex 64 ký tự; không có cột id_student trong Silver. Loader chặn khóa trong repository, khóa ngắn và đổi khóa mà giữ key_version hiện hành.
- 232 metric quy tắc; GX aggregate gate đạt, error_count=0. Không quarantine hoặc loại dòng; mỗi bảng input=output. NULL giữ nguyên: assessments.date 11; score 173; imd_band/imd_band_normalized mỗi trường 1.111; date_registration 45; date_unregistration 22.521; week_from/week_to mỗi trường 5.243.
- Warning giữ và có cờ/thống kê: 45 ngày đăng ký chưa biết; 173 score, 1.111 IMD thiếu; 93 Withdrawn thiếu ngày hủy/chín trường hợp ngược lại; một ngày hủy sau length; 1.909 ngày nộp âm banked, 148 âm không banked, 85 sau length; hai metric trùng studentVle. Không cộng các metric cảnh báo để suy số bản ghi lỗi vì có thể chồng lấp.
- Giữ 688.988 dòng tương tác trước khóa. Ledger click: pre_course 2.147.947, registration_unknown trong khóa 1.738, from_unregistration 112.565, eligible 37.342.849; tổng 39.605.099. Chênh lệch đủ điều kiện là phân loại phạm vi, không mất click do chuẩn hóa. Tuần âm dùng floor; tuần đầu ngày 0–6, length bao gồm, ngày hủy loại trừ.
- 33/33 unit tests đã thực thi đạt, gồm tám bài Silver. Fixture dùng dữ liệu tổng hợp được ghi rõ; số liệu bảng trên lấy từ chạy thật. Phép thử upload 503 trong fake S3 xác nhận không công bố thiếu, ghi log lỗi có stage và retry hoàn tất; không gây lỗi lên MinIO thật.
- Chín object Bronze/manifest/con trỏ có ETag/dung lượng không đổi; checksum CSV 7/7 khớp trạng thái đầu nhiệm vụ. Quyền STS Silver không có DELETE/ghi Bronze/Gold; ListBuckets và đọc Gold bị 403. pip check đạt.

Lần triển khai đầu có version 553c72fb… (run 3e69fa… và cf2f62…); sau rà soát đã bổ sung mức cảnh báo tường minh cho các cờ ngày/kết quả và so sánh quality khi rerun. Đây là thay đổi hợp đồng mã, tạo version cuối mới; snapshot đầu và log đều được giữ, không xóa hoặc ghi đè. Mỗi version có bảy bảng; rerun cùng version không tạo thêm Parquet hoặc snapshot công bố.

### Giới hạn và vận hành khóa

Khóa ngẫu nhiên 32 byte nằm ngoài repo tại C:/Users/PC/Documents/Codex/secrets/oulad-hmac-v1.key. Nội dung không xuất vào log, cấu hình mẫu hoặc manifest. Không tạo lại khóa khi chạy lại. Cần sao lưu bí mật an toàn để tái lập. Set-Acl bị từ chối trong phiên Codex nên tệp còn kế thừa ACL thư mục người dùng; cần siết quyền bằng phiên PowerShell có quyền phù hợp trước triển khai ngoài môi trường nghiên cứu. Thư mục đích đề xuất ban đầu C:/NCKH/secrets không tạo được do quyền, đã chuyển sang vị trí ngoài repo có quyền ghi; không thay đổi thuật toán hay domain HMAC.

Cài GX vào .venv gặp lỗi thư mục TEMP do ACL Python 3.14 trong sandbox; đã cài thành công với thư mục tạm kế thừa ACL. GX dùng context in-memory không Data Docs và tắt analytics, chỉ nhận metric tổng hợp từ DuckDB. Không sửa Python hoặc package hệ thống. Các giới hạn một PUT 5 GiB, session STS một giờ, mất điện và nhiều writer còn như README; chưa có bài thử gián đoạn MinIO thật. Đã dừng tại Silver.


## L1 — Stale ETag & Concurrent Publication (2026-12-05)

Triển khai helper CAS dùng chung Bronze/Silver, Fake S3 nguyên tử và client công bố single-attempt. Bổ sung kiểm thử stale ETag, first-create/update race, retry có observation mới, lỗi transport trước/sau ghi, server/SDK không hỗ trợ, integrity và GX chặn công bố. Không thay đổi metric/schema/ngưỡng nghiệp vụ hoặc key version.

Kiểm chứng MinIO thật trong namespace L1 bằng STS hạn chế quyền: stale If-Match và If-None-Match trên key đã tồn tại trả HTTP 412; cả hai phép đua hai subprocess chỉ một winner. Upload/GET/dọn đúng object thử; inventory trở lại baseline. Fault injection mạng kiểm tra readback, không phải ngắt mạng vật lý. Báo cáo chạy và checksum/ACL/preservation lưu ngoài repository trong outputs/l1_publication của phiên Codex.

Mã được kiểm thử ở payload tách biệt trước khi cài do H1 ACL; chỉ công nhận repository đã cập nhật sau khi installer Administrator kiểm tra checksum file, giữ ACL PC-only, chạy lại hồi quy và xác minh read-only. Không commit/push, không thực hiện L2/Gold và không tạo snapshot Silver thật.


## L2 — Performance benchmark & resource monitoring (2026-12-05)

Bổ sung đo phase thực tế bằng monotonic clock và tài nguyên Windows process tree; giữ SQL, nghiệp vụ và mặc định DuckDB 1 thread. Đo các lần GX thực thi thật, Schema Contract, I/O Parquet, readback và publication/reuse; ghi rõ các bước normalize/HMAC join bị thực thi lồng trong DuckDB.

Kế hoạch thực nghiệm: đủ 7 bảng/10.900.970 dòng, 39.605.099 click; ba cặp full/rerun 1-thread, một cặp 2-thread, ba verify production chỉ đọc. Full build chạy trong UUID MinIO L2, STS không cho ghi production. Cache phải ở workspace PC-only ngoài repo; chưa được phép coi fixture tests là số liệu benchmark OULAD. Do phiên Codex bị giới hạn quyền Windows và thư mục outputs có ACL rộng, benchmark dữ liệu thật phải do bộ cài Administrator chạy trong workspace riêng tư. Kết quả nghiệm thu và số đo lưu outputs/l2_performance sau khi thực thi; chỉ công nhận hoàn tất khi installed verification và preservation đều PASS. Không commit/push, không triển khai Gold.


## G6 — Superset Learning Analytics (09/12/2026)

G6.1–G6.4 PASS: Superset 6.1.0/PostgreSQL 16.16 trên VM Azure hiện có, DuckDB snapshot read-only, 2 Dataset/11 Chart/4 bộ lọc/7 KPI. Tái sử dụng 45 kiểm tra G6.3; G6.4 thêm 21 operational assertions, 33 measured chart queries và tải nhẹ 12 request concurrency ≤2. Import hai lần và bootstrap hai lần trên metadata SQLite cách ly giữ nguyên inventory và ID; restart riêng Superset bảo toàn cấu hình. Local, snapshot, pointer và ETL locks giữ nguyên. Không chạy lại G0–G5.

Median/p95 API 0,283/0,354 giây; tải nhẹ p95 0,416 giây. Đây là wall time qua SSH, không phải cold-cache/render p95/E2E ETL. Release target `v0.4.0-superset-dashboard` chỉ hoàn tất khi exact staging, secret scan, clone và remote verification PASS. Xem [G6 acceptance](g6_acceptance.md), [Superset operations](superset_operations.md) và reports/superset. G7 chưa triển khai.
