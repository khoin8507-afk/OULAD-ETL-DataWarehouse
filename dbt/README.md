# Gold Warehouse — trạng thái G4.7

Đã công bố 14 models và 7 KPI. Xem README root cho IAM/CAS/rollback, checkpoint, benchmark thực, schema readback hive_partitioning=false và archive producer. Dùng lock 65 package với venv mới riêng: pip install -r dbt/requirements.lock rồi pip check. Toàn bộ fixture Gold sau thêm archive là 130 bài; warehouse dbt có 110 test ID/definition bắt buộc. Clone không có dữ liệu/credentials; fixture dùng synthetic, không gọi đó là full data rebuild.

Các mục sau mô tả lần lượt phạm vi tại G4.2–G4.6 và contract G4.7, không phải tuyên bố hiện còn dừng ở staging/facts.

# Gold G4.2: staging cục bộ

Môi trường Gold tách khỏi Silver: Python 3.14.3, dbt-core 1.12.8,
dbt-duckdb 1.11.1, DuckDB 1.5.4. dbt Core 1.11 không hỗ trợ Python 3.14.
Không cài dbt vào venv Silver hoặc sửa requirements/lock Silver.

Tạo venv mới ngoài repository trong thư mục PC-only, cài `dbt/requirements.in`,
chạy `pip check` và `dbt --version`, sau đó đóng băng toàn bộ dependency
thành `dbt/requirements.lock`. Lần dựng lại dùng lock này.

Từ root repo, bằng Python của venv Gold:

```powershell
python -m unittest discover -s tests/gold -v
python -m scripts.run_gold_staging --env <runtime.env> --workspace <new-PC-only-run-dir> --expected-dataset <approved-version> --expected-manifest-sha256 <approved-byte-hash>
```

Runner bắt buộc role verify qua storage/credential loader hiện có; chỉ GET.
Nó pin pointer và checksum bytes manifest, tải bốn Parquet có checksum/size đúng,
đối chiếu Silver Schema Contract, rồi chạy dbt debug/build và đối chiếu schema,
row counts/NULL/click. Cache, profiles, dbt artifacts và DuckDB nằm ngoài repo.
Không tải HMAC key, không giả danh hóa lại và không cần quyền ghi Gold.

Bốn view: stg_courses, stg_student_registration, stg_student_vle, stg_vle.
Không có dimensions, facts, marts hoặc publication. Không cấu hình S3 credentials
trong dbt; dbt chỉ đọc cache Parquet đã xác minh. Không dùng phiên bản Silver
mới hơn một cách ngầm định. Nếu pointer đổi trong lúc chạy: FAIL.

`requirements.lock` chỉ được ghi sau cài đặt/kiểm chứng dependency thành công.
Chưa thể khẳng định runtime tương thích chỉ từ yêu cầu metadata trên PyPI.

## G4.3 — Dimensions cục bộ

Dùng lại venv và lock Gold G4.2; không cài thêm dependency.

```powershell
python -m unittest discover -s tests/gold -p test_dimensions.py -v
python -m scripts.run_gold_dimensions --env <runtime.env> --source-workspace <accepted-G42-run> --workspace <new-PC-only-G43-run> --expected-dataset <approved-Silver-version> --expected-manifest-sha256 <approved-manifest-byte-hash> --expected-gold-manifest-sha256 <approved-G42-acceptance-byte-hash>
```

Bốn bảng trong schema `gold` của DuckDB riêng: dim_student, dim_course,
dim_resource, dim_relative_day. Staging views được dựng lại trong database mới;
DuckDB và cache G4.2 không bị ghi đè. Cache Parquet G4.2 phải được giữ vì staging
views còn tham chiếu chúng. Không coi database này là serving snapshot độc lập.

course_key = SHA-256(JSON array [code_module, code_presentation]);
resource_key = SHA-256(JSON array [code_module, code_presentation, id_site số]).
UTF-8, JSON gọn không khoảng trắng; SQL json_array đối chiếu độc lập Python.
student_key giữ nguyên HMAC; key_version lấy từ manifest Silver đã pin và phải
khớp lineage, không đọc khóa HMAC hoặc tạo namespace mới.

Miền dim_relative_day là UNION DISTINCT ngày tương tác, ngày đăng ký/hủy có giá trị
và lịch 0..max(module_presentation_length) gồm hai đầu. Không điền NULL nguồn,
không tạo lịch liên tục cho các ngày âm không xuất hiện. Tuần dùng floor(day/7),
week_number=week_index+1; ngày âm không thuộc KPI học chính. Biên cuối khóa tùy
course chỉ được áp dụng khi làm Fact/Mart, không gắn cờ cuối khóa toàn cục lên day.

Runner build tám model liên quan (bốn staging + bốn dimension) với tests Gold,
sau đó chạy lại chỉ bốn dimension. Đối soát khóa bằng Python và hash nội dung
đã sắp theo PK; không dùng checksum bytes database để tuyên bố kết quả giống nhau.
Không có Fact/Mart, ghi Gold/MinIO, IAM, publication hoặc thay đổi Silver.

## G4.4 — Facts, toàn phạm vi nguồn

Dùng lại venv/lock Gold; không cài dependency. Chạy fixture mới riêng:

```powershell
python -m unittest discover -s tests/gold -p test_facts.py -v
python -m scripts.run_gold_facts --env <runtime.env> --source-workspace <accepted-G43-run> --cache-workspace <accepted-G42-run> --workspace <new-PC-only-G44-run> --expected-dataset <approved-Silver-version> --expected-manifest-sha256 <approved-byte-hash> --expected-gold-manifest-sha256 <approved-G43-acceptance-byte-hash>
```

Runner sao chép database G4.3 đã đóng writer sang vùng làm việc mới, kiểm hash
nội dung dimensions theo acceptance và giữ nguyên database gốc. Giữ basename
`dimensions.duckdb` để catalog/ref ổn định; database mới có thêm hai fact.
Chỉ dựng lại bốn staging view trỏ cache Parquet đã xác minh, không build lại
dimensions. `dbt build --select tag:gold_fact --indirect-selection eager` chạy
hai fact và 20 data tests liên quan; rerun chỉ hai fact. Không chạy suite Silver.

fact_enrollment: grain student/course, giữ nguyên hai ngày và cờ ngày đăng ký
unknown. fact_activity_daily: group student/module/presentation/resource/day
từ toàn bộ dòng staging trước khi nối dimensions. SUM(sum_click), COUNT(*)
không qua DISTINCT. `eligible_day` giữ bằng bool_and sau kiểm tra mỗi nhóm có
đúng một giá trị không NULL; nhóm mâu thuẫn phải FAIL, không âm thầm chọn giá trị.
Không lọc theo eligibility, ngày âm, ngày hủy hoặc phạm vi khóa.

Khóa ghép được kiểm thử, không thêm surrogate tùy thuộc thứ tự dòng. Mapping
độc lập tính khóa JSON từ nguồn, so EXCEPT ALL hai chiều gồm NULL. Kiểm grain,
FK và course của resource; SUM(source_row_count)/SUM(clicks) đối soát nguồn.

Để so rerun, giữ bản sao database riêng của chính G4.4 sau build đầu, rồi so
EXCEPT ALL hai chiều trên tất cả cột fact; không suy từ checksum bytes database
hoặc chỉ so tổng. Bản sao chỉ nằm trong runtime PC-only ngoài Git.

Giữ 1 thread/1GB RAM và spill trong thư mục private mới, tối đa 8GiB; preflight
cần ít nhất 10GiB trống. Không đổi Docker/Windows limits hoặc tài nguyên Silver.
Nếu lỗi: giữ log và bản build riêng, không tự thay dependency/giảm quality gate.
Không có mart, KPI filter, MinIO PUT, IAM/publication hoặc commit/push.

## Gold acceptance — sau G4-Audit

Mỗi runner chỉ seal `gold-acceptance.json` sau khi mọi gate đạt, các connection/subprocess đóng và database mới đã CHECKPOINT. File này ràng buộc Silver dataset/manifest, key version và processing version nguồn, SHA-256/dung lượng database, fingerprint mã xử lý, lock SHA-256/65 phiên bản dependency, Python/platform, run report và bytes dbt manifest/run_results cùng danh sách tests PASS. Không ghi secret hay credentials. `acceptance.json` vẫn là run report; không đủ để tự xác nhận artifact.

SHA-256 của Gold acceptance được in riêng; lưu trong hồ sơ phê duyệt ngoài artifact. Consumer bắt buộc nhận SHA được duyệt, không tự tin file checksum đặt cạnh manifest. G43/G44 từ chối source thiếu manifest mới, lệch hash, fingerprint, runtime/dependency, bằng chứng tests hoặc database còn WAL. Không ghi thêm metadata vào database/acceptance lịch sử. Artifact cũ vẫn được giữ nguyên nhưng không tự nâng cấp thành contract mới; dựng bản riêng nếu cần acceptance mới.

```powershell
python -m scripts.verify_gold_acceptance --workspace <accepted-run> --stage facts --expected-gold-manifest-sha256 <approved-Gold-hash> --expected-dataset <approved-Silver-version> --expected-manifest-sha256 <approved-Silver-manifest-hash>
```

G4.5 phải dùng `src.gold.acceptance.copy_verified_artifact` với cùng các giá trị được duyệt; helper xác minh trước/sau copy, giữ basename database và dùng target mới ngoài workspace nguồn. Chỉ build trên bản copy. Đây là API chuẩn bị cho G4.5, chưa có Mart. Không mở writer hoặc CHECKPOINT database đã nghiệm thu. Các staging view vẫn phụ thuộc cache Parquet nguồn; giữ cache và dùng cơ chế kiểm checksum hiện có.

Fingerprint Gold độc lập với Silver, bao phủ closure import local của runner/helper, SQL/models/macros/tests, schema, profile và dependency. Không phụ thuộc đường dẫn/timestamp/README. Đổi mã hoặc contract sẽ làm artifact cũ không được coi là kết quả của mã hiện tại; không sửa fingerprint/manifest lịch sử để ép khớp. Nếu triển khai G4.5 làm thay đổi các asset đó, cần tạo artifact foundation mới trong workspace riêng bằng phiên bản đã chốt hoặc duyệt rõ cơ chế xác minh lịch sử; không bỏ gate.

dbt target dùng biến chuẩn `DBT_TARGET_PATH` (runner tự đặt), không dùng config `target-path` hoặc `OULAD_GOLD_TARGET_PATH`. Lỗi cấu hình trước khi tạo S3 client vẫn ghi `acceptance.json` với status FAIL, phase, error_type; không ghi message có thể chứa secret. Khi workspace chưa tạo được, CLI chỉ trả lỗi đã lọc; không ghi vào thư mục không an toàn. Thất bại không tự retry/repair hay tạo Gold acceptance PASS.

Build Staging và Dimension dùng `--indirect-selection cautious`: chỉ chạy test khi đủ các model cha trong tập build (38 và59 tests). Không kéo test Fact vào lúc Fact chưa tồn tại. Fact build vẫn chạy20 tests với eager vì các dimension/staging đã được xác minh và có sẵn. Regression cuối dùng toàn bộ79 tests; không bỏ test hoặc hạ ngưỡng nghiệp vụ. Hai fixture lựa chọn DAG dùng dbt ls trên project thật, không đọc dữ liệu hoặc tạo model.

## G4.5 — Weekly base marts

`mart_weekly_engagement`: course/week, calendar bounds và bốn thành phần eligible_students(E), total_clicks(C), active_students(A), active_student_days(D). Population tính từ khoảng enrollment độc lập với activity, rồi LEFT JOIN vào đầy đủ course/week. Giữ ngày0..length, withdrawal loại trừ, NULL registration loại khỏi cả tử/mẫu. Activity chỉ có click dương đủ điều kiện. Không tạo rate, average, share hoặc lớp KPI G4.6.

`mart_weekly_resource`: course/week/activity_type, lưới các loại tài nguyên thực có trong từng course; resource_clicks=0 khi không có tương tác. Không tạo loại tài nguyên giả cho course. Tổng theo type khớp C; nguồn hiện tại có8613 dòng (7897 dương và716 zero), engagement817 dòng. Click hợp lệ37342849; chênh lệch với39605099 nguồn được ghi theo scope trong run report.

Processing contract mới `oulad-gold-processing-v2` bao phủ runner Mart và toàn bộ model/test mới. Không gán v2 cho G4.4 đã nghiệm thu. Giữ bản snapshot46 code assets của producer G4.4 đúng SHA trong acceptance cũ, không chứa credentials/data; dùng `--source-processing-root` để verify v1 theo fingerprint đã duyệt. Cùng lock/runtime vẫn được kiểm tra. Snapshot code giữ ngoài repo cùng evidence có ACLPC-only; cần giữ để verify lại parent lịch sử, không thay bằng mã mới hoặc bỏ gate fingerprint.

```powershell
python -m scripts.run_gold_marts --env <runtime.env> --source-workspace <approved-G44> --source-processing-root <exact-frozen-producer-code> --cache-workspace <approved-G42-cache> --workspace <new-PC-only-work> --expected-gold-manifest-sha256 <approved-G44-manifest-sha> --expected-artifact-sha256 <approved-G44-database-sha> --expected-source-processing-fingerprint <approved-G44-fingerprint> --expected-dataset <approved-Silver-version> --expected-manifest-sha256 <approved-Silver-manifest-sha>
python -m scripts.verify_gold_acceptance --workspace <accepted-G45> --stage marts --expected-gold-manifest-sha256 <approved-G45-sha> --expected-dataset <approved-Silver-version> --expected-manifest-sha256 <approved-Silver-manifest-sha>
```

Runner chỉ refresh4 staging views trên DB copy, build2 Mart/15 tests rồi rerun2 Mart và so toàn bộ hàng. Không chạy lại dimension/fact transforms. Acceptance mới bind artifact sau checkpoint, processing v2, results và parent manifest SHA. Baseline C/A/D/E đối chiếu cả817 nhóm và hash baseline report được ghi trong acceptance run report. Kiểm thử độc lập tính E qua ngày đăng ký, activity qua điều kiện thời gian từ Fact, không tin cờ eligibility một cách hình thức. Fact build loại `tag:gold_mart` để không chạy test Mart trước khi Mart tồn tại. Mọi test Mart vẫn chạy trong gate15 của G4.5.

## G4.6 — Seven weekly KPIs (local views, chưa triển khai Superset)

`kpi_weekly_engagement` giữ nguyên9 cột Mart, thêm code_module/code_presentation và4 giá trị: active_rate=100*A/NULLIF(E,0), avg_clicks_per_active=C/NULLIF(A,0), avg_active_days=D/NULLIF(A,0), inactive_students=E-A. C(total_clicks), A(active_students), E(eligible_students), D(active_student_days) vẫn có sẵn. `kpi_weekly_resource` giữ nguyên resource_clicks, thêm metadata course/week, mẫu số total_clicks(C) và resource_share_pct=100*C_type/NULLIF(C,0). Đây là7 KPI trong contract G4.1; không làm tròn dữ liệu lưu trữ. Mẫu số0 trả NULL, không điền0 để che trường hợp không xác định.

Grain engagement: course_key/week_index; resource: course_key/week_index/activity_type. C/C_type cộng được ở phạm vi không chồng lấp; không SUM total_clicks từ resource view vì C lặp lại theo type. Không SUM A/E/inactive để tuyên bố số người DISTINCT nhiều tuần hoặc nhiều course; D cũng phải ghi rõ student-day hay student-course-day khi đổi phạm vi. Muốn unique people ở grain mới phải quay về Fact và tính lại tập đủ điều kiện. Không AVG phần trăm hoặc các average đã tính. SUM(A)/SUM(E) nếu dùng chỉ là tỷ lệ theo student-course-week exposures với nhãn rõ ràng, không phải tỷ lệ người DISTINCT; tỷ lệ global yêu cầu tính lại từ Fact. Resource share nhiều tuần dùng SUM(C_type)/SUM(C) với C chỉ một lần trên mỗi course/week, không AVG share hay SUM mẫu số theo type.

Metadata dbt khai báo grain/aggregation policy để cấu hình dataset Superset sau này. Chưa có dashboard, metric SQL Superset hoặc serving deployment. Khi thêm bộ lọc tài nguyên, giữ mẫu số Resource Engagement là C của course/week, trừ khi có phê duyệt định nghĩa khác.

```powershell
python -m scripts.run_gold_kpis --source-workspace <approved-G45> --source-processing-root <exact-G45-producer-code> --cache-workspace <existing-Gold-parse-cache> --workspace <new-PC-only-work> --expected-gold-manifest-sha256 <approved-G45-manifest-sha> --expected-artifact-sha256 <approved-G45-db-sha> --expected-source-processing-fingerprint <approved-G45-fingerprint> --expected-dataset <Silver-version> --expected-manifest-sha256 <Silver-manifest-sha>
```

Chỉ đọc Mart/Dimension đã có, không refresh hoặc build lại Foundation/Mart. Cache parameter phục vụ parse cấu hình project, không đọc Parquet khi tính KPI. Dựng2 view/16 dbt tests rồi rerun, so toàn bộ hàng; so dữ liệu Mart trước/sau để ngăn biến đổi đầu vào. `src/gold/kpi_contract.py` đối soát toàn bộ công thức bằng Decimal40 digits, absolute tolerance1e-9 và NULL identity, không render lại SQL KPI để tạo expected. Acceptance stage `kpis` dùng processing v3, bind artifact và parent G4.5. V1/V2 chỉ được xác minh bằng producer source tương ứng đúng fingerprint/lock/runtime; không sửa manifest lịch sử. Marts build loại `tag:gold_kpi` để không chạy test lớp tương lai trước khi view tồn tại; G4.6 vẫn chạy đủ16 tests.

## G4.7 — Required tests và full warehouse candidate

FG-M1: processing v4 bind registry tĩnh `config/gold_test_registry.json`,110 test IDs/definition fingerprints. Gate đối chiếu exact set theo stage (Staging38, Dimension59, Fact20 hoặc full foundation79, Marts15, KPI16, warehouse110), statuses, invocation và định nghĩa node/raw SQL/arguments/severity/dependencies cùng macro bodies. Không tự học registry từ run đang kiểm tra. Các edge macro executor do dbt thêm sau execution được chuẩn hóa theo danh sách cố định; nội dung toàn bộ macro vẫn được fingerprint, không bỏ kiểm logic test. V1–V3 chỉ verify theo source producer cũ và contract lịch sử; không hồi tố trạng thái strict-required-registry cho những acceptance đó.

`python -m scripts.run_gold_warehouse --env <runtime.env> --workspace <new-private-work> --producer-code <exact-current-producer-snapshot> --expected-dataset <Silver-version> --expected-manifest-sha256 <Silver-manifest-sha>` chạy đầy đủ5 stage, giữ các gates/reruns, materialize4 staging views thành tables trong DB serving mới, giữ2 KPI views nội bộ; artifact serving không phụ thuộc cache Parquet bên ngoài. Xuất14 Parquet ZSTD và so EXCEPT ALL readback, chạy full110 tests rồi seal warehouse acceptance. Không có PUT S3 hoặc publication trong lệnh này.

`python -m scripts.benchmark_gold` nhận cùng tham số, tạo3 full build riêng. Dùng1 thread/1GB; monotonic clock, Python process tree RSS/CPU0.1s, spill file sampling0.25s; không đo Docker/WSL2 totals. Các full build không được gọi là cold vì cache OS không kiểm soát. Rerun row equality trong từng stage và verify-only reuse được ghi tách biệt. Dung lượng input/output/Parquet/database và throughput nguồn được ghi trong performance.json, không suy thời gian riêng của các SQL chạy chung. Không tối ưu SQL trong benchmark.

Throughput tính theo10.694.259 dòng thực được Gold đọc ở4 bảng courses/studentRegistration/studentVle/vle; không dùng10.900.970 của cả7 Silver để làm đẹp mẫu số.14 output models có grain khác nhau, không cộng số dòng derived để gọi là input throughput.

Hai run benchmark đầu là disposable sandbox: chỉ xóa binary/temp do chính run tạo sau khi mọi gate đạt để giữ đủ disk; logs/manifests/stats giữ, report ghi rõ artifact không còn để verify lại. Run3 giữ đầy đủ candidate/lineage/database/Parquet. Không xóa input hoặc acceptance đã nghiệm thu trước nhiệm vụ này. Benchmark có checkpoint từng run, không tự rerun khi lỗi. Kết quả thực tế chỉ được công nhận sau khi operator script thực thi; tài liệu này không khẳng định benchmark/publication đã PASS.
