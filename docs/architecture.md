## Final research handover — G7

G5_COMPLETE and G6_COMPLETE were accepted at their verified tags. The final research release is `v1.0.0-research-complete`, confirmed only after native remote/ACL gates. Actual topology, persistent/volatile boundaries, recovery and scope limits: [technical handover](technical_handover.md), [requirements matrix](final_requirements_matrix.md), [research evidence](research_evidence.md). No runtime, data, IAM or dependency change is introduced by G7. Historical diagrams below retain their labelled design context.

# Current operational status — 2026-12-09

G5 runs Prefect Cloud Hobby with a local process Runner via `flow.serve()` on Windows
and the isolated Azure Linux VM. There is no Process Work Pool, Serverless pool or
automatic schedule. The older work-pool/worker diagrams below describe initial design
options, not current infrastructure. Superset 6.1.0 is now deployed on the existing Azure VM, with PostgreSQL 16.16 metadata and a verified read-only Gold serving copy. G6.1–G6.4 passed; see [Superset operations](superset_operations.md) and [G6 acceptance](g6_acceptance.md).

Existing CLI adapters execute CSV → Bronze → Silver → Gold sequentially in separate
locked environments. Candidate lineage is explicit; published verification is GET/HEAD
only. Private configs bind source hashes, runtime locks, key registry, accepted parent
manifests and pointer bytes/ETags. Export provenance is an anchored reviewed-export
claim, never a fabricated Git checkout. Linux creates its own acceptance; Windows
acceptance is historical. Controlled publication uses immutable objects and CAS outside
the default flow, with journals and no unconditional pointer fallback.

Azure uses a private MinIO network with no API/Console host port, Data Disk workspaces,
UID10001 and separate admin/runtime identities. HMAC/registry/profile live in unswapped
private tmpfs and require approved recovery after reboot. See
[prefect_operations.md](prefect_operations.md) and [g5_acceptance.md](g5_acceptance.md).

---

# Kiến trúc pipeline và thiết kế sản phẩm

Cập nhật 08/12/2026: Bronze/Silver và Gold đã công bố. Gold hiện thực hóa Star Schema và 7 KPI tuần bằng dbt/DuckDB: 14 models, 14 Parquet và DuckDB portable. Các chi tiết work-pool/worker và shared network trong sơ đồ ban đầu bên dưới là bối cảnh thiết kế, đã được thay bằng flow.serve() và network G6 tách riêng trong triển khai hiện tại. Trạng thái vận hành và số liệu nghiệm thu hiện hành ở README; các phần thiết kế bên dưới giữ bối cảnh quyết định ban đầu.

## Luồng logic

```mermaid
flowchart LR
    CSV["OULAD CSV chỉ đọc"] --> EXT["Python Extract và source manifest"]
    EXT --> B["Bronze Parquet"]
    B --> CV["Cleaning và Validation"]
    CV --> HM["HMAC SHA-256"]
    HM --> S["Silver Parquet"]
    S --> DBT["dbt + DuckDB build bản mới"]
    DBT --> G["Gold Parquet và DuckDB snapshot"]
    G --> GATE{"Kiểm định và đối soát đạt?"}
    GATE -->|Có| PUB["Publish manifest và serving snapshot"]
    PUB --> BI["Apache Superset"]
    GATE -->|Không| HOLD["Giữ bản phục vụ trước và báo lỗi"]
    CV --> Q["Quarantine hạn chế truy cập"]
    GX["Great Expectations và SQL metrics"] -.-> CV
    GX -.-> GATE
    PC["Prefect Cloud"] -.-> W["Worker cục bộ"]
    W -.-> EXT
    W -.-> CV
    W -.-> DBT
    W -.-> GATE
```

MinIO lưu Parquet ở cả ba lớp và manifest theo phiên bản. DuckDB là engine xử lý và bản cơ sở dữ liệu phục vụ truy vấn, không phải dịch vụ database có cổng mạng riêng. Superset cần adapter SQLAlchemy DuckDB và quyền đọc tệp snapshot. Báo cáo chất lượng tự động được tạo theo từng run, kể cả run thất bại.

## Triển khai dự kiến trong Docker Compose

```mermaid
flowchart TB
    CLOUD["Prefect Cloud API và lịch chạy"] <-->|HTTPS outbound| WORKER["prefect-worker"]
    subgraph LOCAL["Máy thực nghiệm và mạng Compose"]
        WORKER --> JOB["Python + DuckDB + dbt + GX trong môi trường thực thi"]
        RAW["Mount data/raw chỉ đọc"] --> JOB
        SECRET["Secret HMAC và S3 mount chỉ đọc"] --> JOB
        JOB <-->|S3 API| MINIO["MinIO và volume dữ liệu"]
        JOB --> BUILD["Volume build riêng từng run"]
        BUILD --> SNAP["Volume serving chứa snapshot bất biến"]
        SNAP -->|Mount chỉ đọc| SUPER["Superset + duckdb-engine"]
        META["Metadata DB của Superset"] --- SUPER
    end
```

Worker process chạy trong một container có đầy đủ runtime, lấy công việc từ work pool và khởi chạy tiến trình con. Cách này tránh yêu cầu Docker socket cho worker ở nguyên mẫu. Work pool và loại worker phải khớp deployment. Nếu chọn worker Docker tạo container độc lập sau này, phải thiết kế thêm quyền socket và networking, không mặc định dùng cấu hình process cho Docker worker. Worker phải online và có mạng ra Cloud để nhận lịch. [Tài liệu worker Prefect](https://www.prefect.io/docs/v3/concepts/workers)

Đoạn thiết kế ban đầu trên không mô tả network hiện hành. Triển khai G6 dùng PostgreSQL metadata bền vững và internal network riêng cho Superset/PostgreSQL; không nối MinIO/ETL network. Giao diện chỉ qua SSH tunnel localhost, không mở Internet. Superset không được cấp credentials S3/Prefect/HMAC.

### Trách nhiệm từng thành phần

| Thành phần | Đầu vào và đầu ra | Trách nhiệm |
|---|---|---|
| Python Extract | CSV → Bronze Parquet và manifest | Header, checksum, kiểu lexical, source_row_number, ghi theo lô |
| Python Transform | Bronze → bảng typed trong vùng xử lý | Chuẩn hóa có mapping, gắn cờ, giữ lý do cách ly |
| Great Expectations | Batch/SQL metric → validation result | Suite kiểm tra theo rule ID, tổng hợp ERROR/WARNING/INFO |
| HMAC-SHA-256 | id_student chuẩn → student_key | Liên kết xuyên bảng, loại định danh thô khỏi Silver/Gold |
| MinIO/Parquet | Object có version path | Lưu cả ba lớp, manifest và báo cáo máy đọc được |
| dbt + DuckDB | Silver → dimension/fact/mart Gold | SQL có kiểm thử, build full refresh theo version ở nguyên mẫu |
| Prefect Cloud/worker | Deployment → run và task state | Lịch, retry giới hạn, dependency, timeout, thông báo |
| Docker Compose | Image và volume → môi trường tái lập | Phiên bản, healthcheck, mạng, mount và secrets |
| Superset | Snapshot DuckDB → dataset/chart | Chỉ đọc version đã publish, bộ lọc đợt mở và tuần |

DuckDB có mô hình truy cập một writer process hoặc nhiều reader process ở chế độ chỉ đọc. Tránh chia sẻ tệp đang được dbt ghi cho Superset. [Tài liệu concurrency DuckDB](https://www.duckdb.org/docs/2.0/connect/concurrency)

## Hợp đồng lưu trữ và công bố

Thiết kế thống nhất một bucket nội bộ oulad với các prefix bên dưới. Bước 3.4 đã tạo bucket riêng tư oulad và kiểm chứng qua S3. Các prefix bronze, silver, gold là không gian khóa logic, chưa chứa dữ liệu ETL; không tạo object đánh dấu thư mục chỉ để khởi tạo. S3_BUCKET và S3_*_PREFIX trong môi trường điều khiển tên thực tế.

```text
bronze/source_version=<source_hash>/table=<table>/part-00000.parquet
silver/dataset_version=<version>/table=<table>/part-00000.parquet
gold/dataset_version=<version>/table=<table>/part-00000.parquet
manifests/dataset_version=<version>/bronze.json
manifests/dataset_version=<version>/silver.json
manifests/dataset_version=<version>/gold.json
quality/run_id=<run_id>/validation.json
quarantine/run_id=<run_id>/table=<table>/part-00000.parquet
published/current.json
```

source_hash là SHA-256 của manifest chuẩn gồm tên và checksum bảy tệp theo thứ tự cố định. dataset_version phụ thuộc source_hash, phiên bản schema, mapping, policy trùng, KPI, key_version và fingerprint mã/dependency xử lý. Git commit/working-tree state được ghi riêng trong lineage theo M4, không tham gia dataset identity. run_id xác định một lần thực thi và không tham gia khóa nghiệp vụ. Các part có số thứ tự theo batch, tránh nhiều partition rất nhỏ theo từng sinh viên. Chỉ thêm partition đợt mở ở bảng lớn khi thực nghiệm chứng minh có lợi.

Bronze giữ các cột gốc dạng VARCHAR nullable và metadata nguồn. Silver giữ schema có kiểu, student_key, lineage và quality flags. Gold chứa bảng chiều, sự kiện và mart theo schema đã định. Không ghi định danh thô vào object key hoặc tên tệp. Parquet Bronze vẫn chứa mã nguồn nên được phân quyền chặt như quarantine.

### Trình tự commit một bản dữ liệu

1. Acquire lock toàn pipeline, bảo đảm một writer. Snapshot input và tính source_hash.
2. Nếu version đã publish và các checksum còn đúng, xác nhận đã có kết quả rồi kết thúc.
3. Ghi vào version riêng. Retry ghi cùng object bằng cùng nội dung hoặc xác minh checksum đã có, không append lại CSV vào bảng cũ.
4. Kiểm tra đủ part, count, sum, FK, schema, HMAC và validation result. Nếu ERROR, run thất bại và giữ current.json cũ.
5. Build DuckDB snapshot cục bộ riêng, đóng mọi connection writer, kiểm tra đọc lại chỉ đọc và hash.
6. Hoàn tất Gold manifest rồi cập nhật current.json bằng một PUT object duy nhất dưới khóa writer. Đây là điểm commit logic của MinIO; không coi thao tác đổi tên cả prefix là giao dịch.
7. Serving tải đủ snapshot vào tên tệp version bất biến, kiểm tra hash trước khi cập nhật dataset URI của Superset. Nếu cập nhật serving lỗi, Superset tiếp tục dùng version trước và run ghi serving_failed. API/cấu hình cập nhật URI và pool reader cần thử nghiệm trước triển khai.

Idempotency dựa trên version và replace bản build, không dựa vào DISTINCT toàn bảng để che lỗi chạy lại. Bản snapshot cũ còn tồn tại cho reader đang dùng và rollback. Retention/garbage collection sẽ thiết kế khi có nhu cầu dung lượng; không xóa nguồn ở nguyên mẫu.

### Superset đọc kho DuckDB

Cài duckdb-engine vào image Superset tương thích. URI Linux bên trong container theo dạng duckdb:////warehouse/releases/<version>/analytics.duckdb. Cấu hình access_mode=READ_ONLY qua connect_args được adapter hỗ trợ và mount filesystem chỉ đọc. Chốt cách truyền connect_args bằng smoke test của phiên bản được chọn. [Tài liệu DuckDB trong Superset](https://superset.apache.org/user-docs/databases/supported/duckdb/)

Tệp DuckDB nằm trên volume phục vụ cục bộ; không mở trực tiếp file database có writer trên MinIO. Parquet Gold vẫn được lưu trong MinIO, snapshot vật lý chứa bảng Gold cần để serving hoạt động ổn định. Tránh yêu cầu Superset đọc secrets S3. Kiểm tra nhiều reader, kiểu BIGINT/DECIMAL, bộ lọc tuần dạng số và connection cache; không dùng time grain ngày lịch mặc định cho relative_day.

## Giả danh hóa và quản lý khóa

Dự kiến dùng thư viện hmac và hashlib trong Python. Tạo khóa ngẫu nhiên tối thiểu 32 byte qua nguồn entropy của hệ điều hành ở bước triển khai. Secret nằm trong tệp ngoài Git, mount chỉ đọc vào worker. Prefect Cloud chỉ lưu trạng thái và metadata tổng hợp; không truyền dữ liệu học sinh hoặc HMAC secret trong parameter/log.

Canonicalization là ép id_student đã được kiểm định thành chuỗi số thập phân không dấu cộng và không zero đầu. Message UTF-8 dùng dạng oulad:student:<canonical_id>. student_key = HMAC-SHA-256(key, message).hexdigest(). Dùng cùng domain và key_version xuyên các bảng để giữ FK. Nếu nhiều biểu diễn lexical hội tụ vào một id, cần thống kê và kiểm tra ngữ nghĩa trước publish.

Manifest lưu key_version không bí mật. Khi đổi khóa, xây lại đồng bộ mọi bảng Silver/Gold thành version mới, không join dữ liệu khác key_version. Kiểm tra determinism, khác khóa cho kết quả khác, đủ 64 ký tự hex và số distinct không sụt sau ánh xạ. Không lưu bảng mapping thô ở Gold. HMAC là giả danh hóa; dữ liệu liên kết vẫn cần hạn chế truy cập. [RFC 2104 về cấu trúc HMAC](https://datatracker.ietf.org/doc/html/rfc2104)

## Star Schema dự kiến

```mermaid
erDiagram
    dim_student ||--o{ fact_activity_daily : student
    dim_course ||--o{ fact_activity_daily : offering
    dim_resource ||--o{ fact_activity_daily : resource
    dim_relative_day ||--o{ fact_activity_daily : day
    dim_student ||--o{ fact_enrollment : student
    dim_course ||--o{ fact_enrollment : offering
    dim_student {
        string student_key PK
        string key_version
    }
    dim_course {
        string course_key PK
        string code_module
        string code_presentation
        int module_presentation_length
    }
    dim_resource {
        string resource_key PK
        string course_key FK
        bigint id_site
        string activity_type
        int week_from
        int week_to
    }
    dim_relative_day {
        int relative_day PK
        int week_index
        int week_number
    }
    fact_activity_daily {
        string student_key PK,FK
        string course_key PK,FK
        string resource_key PK,FK
        int relative_day PK,FK
        bigint clicks
        bigint source_row_count
        boolean eligible_day
    }
    fact_enrollment {
        string student_key PK,FK
        string course_key PK,FK
        int date_registration
        int date_unregistration
        boolean registration_date_unknown
    }
```

| Bảng | Grain và khóa duy nhất | Nguồn |
|---|---|---|
| dim_student | Một mã giả danh trong một key_version của dataset; student_key | studentRegistration, đối soát studentVle |
| dim_course | Một module–presentation; course_key và unique hai mã | courses |
| dim_resource | Một học liệu–đợt mở; resource_key và unique course_key/id_site | vle |
| dim_relative_day | Một giá trị ngày tương đối; relative_day | Miền ngày của nguồn và ngày lịch học tương đối |
| fact_enrollment | Một sinh viên–đợt mở; unique student_key/course_key | studentRegistration |
| fact_activity_daily | Một sinh viên–đợt mở–học liệu–ngày; bốn khóa FK | studentVle SUM theo K đã được người dùng phê duyệt |
| mart_weekly_engagement | Một đợt mở–tuần, triển khai view hoặc bảng dbt | Hai fact và dimension |
| mart_weekly_resource | Một đợt mở–tuần–activity_type | activity fact và dim_resource |

course_key và resource_key là khóa ổn định từ SHA-256 của JSON array chuẩn gồm mã nguồn tương ứng. JSON array tránh va chạm do nối chuỗi thiếu delimiter. Giữ natural key và kiểm tra một–một khóa surrogate. student_key đồng thời là khóa dim_student theo version, không thêm dãy số không ổn định giữa lần chạy.

Join activity–resource còn kiểm tra course_key khớp để tránh gán tài nguyên sai đợt mở. Trường course_key trong dim_resource phục vụ ràng buộc; truy vấn star chính join fact đến từng dimension. Không join trực tiếp hai fact để lấy mẫu số vì dễ nhân bản. Tổng hợp mỗi fact riêng trước khi nối theo đợt mở–tuần. Không cộng distinct sinh viên qua ngày hoặc qua đợt mở để tuyên bố số người duy nhất toàn trường.

assessments/studentAssessment/studentInfo vẫn có thể ở Silver bổ sung để kiểm định. Fact kết quả học tập và phân tích nhân khẩu học chưa thuộc mô hình tối thiểu của bảy KPI.

## Hợp đồng thời gian và tập đủ điều kiện

- Chỉ số tuần w = floor(relative_day / 7). Ngày 0..6 là week_index 0, hiển thị tuần 1. Ngày −1 thuộc tuần −1, không dùng phép chia nguyên cắt về 0.
- KPI chính dùng ngày d trong [0, module_presentation_length], bao gồm hai đầu. Sau yêu cầu kiểm tra trước khi chốt, phân tích thực tế xác nhận 9.551 click đủ điều kiện ở ngày length; chọn bao gồm ngày này để giữ các hoạt động cuối khóa trong phạm vi sản phẩm. Đây là quy ước sản phẩm được chốt sau kiểm tra, không suy ra ngày lịch từ độ dài khóa. Tuần cuối có thể ít hơn bảy ngày.
- Sinh viên đủ điều kiện tại ngày d nếu date_registration có giá trị và date_registration <= d, đồng thời date_unregistration NULL hoặc d < date_unregistration. Ngày hủy bị loại khỏi cửa sổ theo thiết kế.
- Mẫu số tuần E là số sinh viên có ít nhất một ngày đủ điều kiện trong tuần. Đăng ký hoặc hủy giữa tuần được xét theo từng ngày. Hủy trước ngày 0 có thể tạo cửa sổ rỗng.
- 45 dòng thiếu ngày đăng ký giữ trong Silver, có cờ unknown, được báo coverage riêng và loại khỏi cả tử/mẫu KPI đủ điều kiện vì chưa xác định được cửa sổ; không suy ngày từ click đầu tiên. 93 Withdrawn thiếu ngày hủy dùng cửa sổ mở theo dữ liệu lịch và gắn WARNING.
- Tương tác trước khóa hoặc ngoài cửa sổ đăng ký được giữ cho đối soát nguồn nhưng không vào KPI chính. Báo cáo phải ghi tổng click nguồn và tổng đủ điều kiện, cùng số lượng bị lọc theo lý do.
- Khi E=0, Active Student Rate là NULL. Khi Active Students=0, hai trung bình là NULL; Total Clicks và Inactive Students vẫn có thể bằng 0.
- activity_type là chiều phân nhóm Resource Engagement. Bộ lọc chuẩn của bảy KPI là module, presentation, week; nếu thêm filter tài nguyên cho KPI khác phải ghi lại ngữ nghĩa mẫu số.

Người dùng đã phê duyệt multiplicity/SUM, tuần bắt đầu ngày 0, giữ ngày âm, biên hủy loại trừ, population có ít nhất một ngày hợp lệ, NULL ngày đăng ký và lịch tài nguyên unknown. Ngày tương đối được giữ riêng với ngày lịch thực. Kết quả kiểm tra biên cuối khóa được ghi ở data_quality_rules.md.

## Bảy KPI theo tuần

Gọi C là tổng click đủ điều kiện, A là số sinh viên có tổng click dương trong phạm vi hợp lệ của tuần, D là số cặp sinh viên–ngày có tổng click dương trong phạm vi hợp lệ, E là số sinh viên còn đăng ký ít nhất một ngày trong tuần. Dữ liệu click hợp lệ là số nguyên dương; dòng sai điều kiện bị xử lý bởi quality gate, không tự cộng vào C hoặc biến thành sinh viên hoạt động. Tất cả tính riêng từng module–presentation–week.

| KPI | Công thức | Nguồn và đối soát | Biểu đồ dự kiến |
|---|---|---|---|
| Total Clicks | C = SUM(clicks) | studentVle và cửa sổ studentRegistration/courses; SQL SUM theo cùng filter | Đường theo tuần |
| Active Students | A = COUNT DISTINCT student_key có tổng click hợp lệ > 0 | Tập người học trong click đủ điều kiện; không đếm số dòng fact | Đường hoặc cột |
| Active Student Rate | 100 × A / NULLIF(E,0) | E lấy độc lập từ đăng ký; đối soát A <= E | Đường phần trăm |
| Average Clicks per Active Student | C / NULLIF(A,0) | C và A cùng tập đủ điều kiện | Đường |
| Average Active Days | D / NULLIF(A,0) | Tổng ngày DISTINCT từng người trong tuần; không đếm nhiều tài nguyên cùng ngày | Đường, tối đa 7 |
| Resource Engagement | C_type và 100 × C_type / NULLIF(C,0) | Join vle đúng đợt mở; SUM C_type = C | Cột chồng, có số click và tỷ trọng |
| Inactive Students | E − A | Anti-join đăng ký tuần với tập hoạt động tương đương | Cột theo tuần |

Ảnh hưởng trùng đến C và C_type đã đo. DISTINCT giữ A, D, E nên tỷ lệ và số không hoạt động giữ nguyên, còn C/A giảm. SUM theo K giữ mọi thành phần với cùng bộ lọc. KPI chính chưa được công bố thành dashboard.

### SQL tham chiếu để kiểm chứng thiết kế

SQL dưới chạy trong DuckDB với các view typed do register() của profiler cung cấp. Đây là truy vấn kiểm chứng trên nguồn, các mã người học chỉ tồn tại trong vùng xử lý cục bộ. SQL Gold sẽ thay id_student bằng student_key và mã đợt bằng dimension key tương ứng. Không xuất hàng định danh.

```sql
CREATE TEMP TABLE design_eligible_days AS
SELECT r.code_module, r.code_presentation, r.id_student, d.date,
       floor(d.date / 7.0)::INTEGER AS week_index
FROM studentRegistration r
JOIN courses c USING (code_module, code_presentation)
CROSS JOIN LATERAL range(0, c.module_presentation_length + 1) d(date)
WHERE r.date_registration IS NOT NULL
  AND d.date >= r.date_registration
  AND (r.date_unregistration IS NULL OR d.date < r.date_unregistration);

CREATE TEMP TABLE design_weekly_population AS
SELECT code_module, code_presentation, week_index,
       count(DISTINCT id_student) AS eligible_students
FROM design_eligible_days GROUP BY ALL;

CREATE TEMP TABLE design_activity_by_day AS
SELECT code_module, code_presentation, id_student, date, sum(sum_click) AS clicks
FROM studentVle
WHERE sum_click > 0
GROUP BY ALL
HAVING sum(sum_click) > 0;

CREATE TEMP TABLE design_weekly_activity AS
SELECT e.code_module, e.code_presentation, e.week_index,
       sum(a.clicks) AS total_clicks,
       count(DISTINCT e.id_student) AS active_students,
       count(*) AS active_student_days
FROM design_eligible_days e
JOIN design_activity_by_day a USING (code_module, code_presentation, id_student, date)
GROUP BY ALL;

CREATE TEMP TABLE design_weeks AS
SELECT c.code_module, c.code_presentation, w.week_index
FROM courses c
CROSS JOIN LATERAL range(0, floor(c.module_presentation_length / 7.0)::INTEGER + 1) w(week_index);

CREATE TEMP TABLE design_weekly_kpis AS
SELECT w.*, coalesce(a.total_clicks, 0) AS total_clicks,
       coalesce(a.active_students, 0) AS active_students,
       100.0 * coalesce(a.active_students, 0) / nullif(p.eligible_students, 0) AS active_rate,
       a.total_clicks * 1.0 / nullif(a.active_students, 0) AS avg_clicks_per_active,
       a.active_student_days * 1.0 / nullif(a.active_students, 0) AS avg_active_days,
       coalesce(p.eligible_students, 0) - coalesce(a.active_students, 0) AS inactive_students
FROM design_weeks w
LEFT JOIN design_weekly_population p USING (code_module, code_presentation, week_index)
LEFT JOIN design_weekly_activity a USING (code_module, code_presentation, week_index);

SELECT * FROM design_weekly_kpis ORDER BY code_module, code_presentation, week_index;
```

Truy vấn Resource Engagement dùng cùng điều kiện đủ tư cách ở mức ngày; sum_click cộng từ dòng nguồn là tương đương SUM theo K với join học liệu duy nhất. Các bước trung gian được materialize vào bảng tạm để tránh việc inline và tính lại các join lớn khi truy vấn KPI nhiều lần.

```sql
WITH by_resource AS (
    SELECT a.code_module, a.code_presentation,
           floor(a.date / 7.0)::INTEGER AS week_index, v.activity_type,
           sum(a.sum_click) AS resource_clicks
    FROM studentVle a
    JOIN studentRegistration r USING (code_module, code_presentation, id_student)
    JOIN courses c USING (code_module, code_presentation)
    JOIN vle v USING (code_module, code_presentation, id_site)
    WHERE a.date BETWEEN 0 AND c.module_presentation_length
      AND a.sum_click > 0
      AND r.date_registration IS NOT NULL AND a.date >= r.date_registration
      AND (r.date_unregistration IS NULL OR a.date < r.date_unregistration)
    GROUP BY a.code_module, a.code_presentation, week_index, v.activity_type
)
SELECT b.*, 100.0 * b.resource_clicks / nullif(k.total_clicks, 0) AS resource_share_pct
FROM by_resource b
JOIN design_weekly_kpis k USING (code_module, code_presentation, week_index)
ORDER BY b.code_module, b.code_presentation, b.week_index, b.activity_type;
```

## Xử lý lỗi và logging

Mỗi task có trạng thái pending/running/succeeded/failed/quarantined theo run_id và task_id; run có thêm published hoặc serving_failed. Log JSON gồm version, table, batch, số dòng vào/ra/cách ly, rule_id, thời lượng, retry_count và mã lỗi. Không log dữ liệu từng sinh viên hoặc credential. Bản báo cáo tổng hợp có nội dung thống kê ổn định, metadata thời gian tách riêng.

Lỗi mạng/MinIO có retry hữu hạn và exponential backoff; lỗi schema, checksum, FK, HMAC hoặc đối soát có nguyên nhân dữ liệu không được retry mù. Failed task phải để lại manifest chưa hoàn tất và báo cáo lỗi kỹ thuật. Warning nghiệp vụ cần baseline và người phê duyệt, không tự chuyển ERROR thành WARNING chỉ để công bố được.

Quarantine là nơi cách ly để điều tra, không đồng nghĩa xóa dữ liệu. Cổng publish kiểm tra reconciliation cả accepted và quarantined, lượng click thiếu khỏi KPI theo lý do, và policy đã được duyệt. Version nguồn đang phân tích chưa được công bố thành Gold.

## Cấu trúc module và cấu hình Giai đoạn 3

Giữ bộ khung hiện có. Các đường dẫn sau là đề xuất triển khai theo thứ tự, chưa tạo placeholder.

```text
src/extract/oulad.py           CSV strict, batch, source manifest, Bronze writer
src/transform/normalize.py     typed schema, mappings, time flags
src/transform/pseudonymize.py  HMAC canonicalization và key_version
src/quality/validate.py        SQL metrics, GX suites, quarantine counts
src/load/storage.py            S3 SDK và private bucket bootstrap đã triển khai; Parquet/manifest writers triển khai sau
src/load/publish.py            quality gate và serving manifest
config/silver_schema_contract.json  hợp đồng Silver độc lập, schema_version/type/null/key/FK
config/quality_rules.json     rule IDs, severity, thresholds
config/pipeline.json           paths, batch size, policies, KPI version
scripts/run_pipeline.py        local entry point
flows/oulad_flow.py            Prefect wrapper của local entry point
dbt/                          models, tests và profile mẫu không có secret
docker/                       image definitions, dependency locks
compose.yaml                  MinIO, worker/runtime, serving ở mốc phù hợp
tests/                        unit, fixture, integration và recovery tests
```

Cấu hình S3 runtime dùng endpoint/bucket/prefix không bí mật cùng credential-file/binding theo build/publish/verify. Runtime tuyệt đối không fallback MINIO_ROOT_* hoặc AWS default provider. Admin bootstrap dùng env ngoài repo, quyền Administrators/SYSTEM, không được nhập vào runtime loader. Chi tiết policy/cutover/rollback và phạm vi thực nghiệm ở minio_iam.md.

## Thứ tự triển khai và điều kiện kiểm chứng

| Bước | Sản phẩm triển khai tiếp theo | Điều kiện đạt |
|---|---|---|
| 1 | Ghi duplicate_policy, lịch đăng ký, NULL và KPI version đã được duyệt | Áp dụng các quyết định người dùng và kết quả kiểm tra biên; ghi vào cấu hình phiên bản trước khi chạy ETL |
| 2 | Chọn phiên bản, build image, Compose tối thiểu MinIO + Python | Healthcheck đạt, quyền volume, S3 put/get Parquet, restart giữ dữ liệu |
| 3 | Extract theo lô và Bronze manifest | Count/checksum khớp, run lại không tăng số dòng |
| 4 | Normalize, flags, quarantine, HMAC, Silver | FK giữ, định danh thô bị loại, lỗi nghiêm trọng chặn publish |
| 5 | dbt/DuckDB, Gold và đối soát KPI | Fact grain duy nhất, C/A/D/E đúng theo contract |
| 6 | Prefect worker và lịch | Retry/recovery, chạy khi worker offline/online được ghi nhận đúng |
| 7 | Snapshot read-only và Superset | Nhiều reader, chuyển version và rollback đúng |

Tháng 01 ưu tiên bước 1–3 và tiền xử lý ban đầu theo đề cương. Các phần Gold, giả danh hóa, Prefect và dashboard tiếp tục theo mốc tháng 02–04 và sau phê duyệt.

### Ma trận rủi ro cần thử trước khi cài stack

| Hạng mục | Kiểm chứng cần thực hiện |
|---|---|
| Python 3.14 hiện tại và các image Linux | Wheel, dependency của dbt-duckdb, GX, Prefect, Superset; chốt runtime được tất cả hỗ trợ trong từng image, không tự nâng cấp Python hệ thống |
| MinIO distribution và S3 | Chốt image/tag có thể lấy và điều kiện sử dụng, endpoint/path-style/TLS, quyền bucket, atomic PUT manifest; tài liệu community có redirect sang AIStor cần kiểm tra đúng distribution |
| DuckDB đọc S3 | httpfs và extension pinning, credential scope, checksum/ETag multipart không đánh đồng với SHA-256 |
| dbt-duckdb | Cặp phiên bản adapter/dbt/DuckDB, Parquet materialization và đọc snapshot |
| Great Expectations | Data source hỗ trợ thực tế, metric SQL trên DuckDB, batch không làm đầy RAM |
| Prefect Cloud | Work pool type, network outbound, secrets và limits theo tài khoản hiện có |
| Superset | duckdb-engine, SQLAlchemy, read_only connect_args, shared read-only volume và URI refresh |
| Windows + Docker | Linux-container backend, bind mounts, permission spill và timezone |
| Số học | Click aggregate BIGINT/DECIMAL đủ miền, distinct người học không cộng gộp sai |

Các tính năng này chưa có integration test. Tài liệu GX và dbt chỉ là căn cứ chọn điểm tích hợp, không xác nhận môi trường hiện tại tương thích. [GX Expectations](https://docs.greatexpectations.io/docs/core/define_expectations/create_an_expectation/), [dbt DuckDB setup](https://docs.getdbt.com/docs/local/connect-data-platform/duckdb-setup)

## Phương án đánh giá kỹ thuật dự kiến

| Mục tiêu | Kịch bản và dữ liệu | Chỉ số | Tiêu chí thành công đề xuất |
|---|---|---|---|
| Phát hiện lỗi | Bản sao fixture với lỗi khóa, FK, cú pháp click, NULL, ngày và miền; ground truth theo ID lỗi | TP/FP/FN, precision, recall từng rule | 100% lỗi thuộc contract được phát hiện; INFO ngày âm hợp lệ không bị coi ERROR |
| Độ chính xác chuyển đổi | Nguồn và từng lớp, partition/đợt mở, known exclusions | Count, sum clicks, distinct keys và student-day | Sai lệch 0 theo policy, accepted + quarantine = input |
| Tái lập | Cùng checksum, code, key_version và config chạy hai lần; dừng giữa ghi và retry | Canonical table hashes, row counts, published version | Không tăng dòng, thống kê khớp; timestamp/Parquet byte order không buộc giống |
| HMAC | Fixture id có cùng canonical, khác key; join liên bảng | Determinism, distinct count, FK, schema scan | Mọi id liên kết nhất quán, không còn id_student, đổi khóa xây version mới |
| KPI | SQL độc lập trên CSV với công thức đã duyệt; trường hợp zero, tuần âm, hủy giữa tuần | C/A/D/E, C_type, tỷ lệ và trung bình | Số đếm/tổng khớp tuyệt đối, tỷ lệ lệch <= 1e-9 trước làm tròn hiển thị |
| Hiệu năng | Cùng câu hỏi/kết quả trên CSV và Gold, cùng thread/memory; ghi phần cứng; 1 warmup + 5 lần đo | Median, p95, RAM peak, wall time | Báo số thực và speedup; mục tiêu median Gold nhanh hơn CSV, chưa khẳng định |
| Vận hành | MinIO restart, task timeout, worker mất mạng, lỗi publish và serving reader đang mở | Recovery time, trạng thái, số lần công bố sai | 0 publish bản lỗi, bản trước vẫn đọc được, retry giữ idempotency |

Tách cache nóng/lạnh, ghi rõ cách kiểm soát cache khả thi trên máy. Tránh gọi lần query đầu tiên là cold-cache nếu chưa kiểm soát OS cache. Kết quả sẽ lưu reports/experiments theo run_id, nguồn checksum và code commit; không tạo kết quả giả cho thử nghiệm chưa chạy.
# Trạng thái và vận hành Silver sau Final Audit (05/12/2026)

Bronze/Silver production đã được kiểm toán độc lập: 7 bảng/10.900.970 dòng, 39.605.099 click, 10.894.378 dòng HMAC không sai khác và 28.785 sinh viên. Silver giữ NULL/ngày âm/multiplicity; không công bố Gold. Phần Star Schema và bảy KPI dưới đây tiếp tục là thiết kế, không phải hệ thống đã triển khai.

`scripts/operate_silver.py` và `src/load/silver_operations.py` tái sử dụng pipeline/gates hiện có. Preflight xác minh Bronze lineage, key registry và dependency/fingerprint; candidate build dùng namespace riêng cho toàn bộ output; verify tải lại dữ liệu và kiểm schema/HMAC; proposal chỉ ghi hồ sơ chưa được phép công bố. Publication đòi phê duyệt và SHA-256 rõ ràng, promote immutable bytes, read-back rồi CAS ETag. Rollback dùng receipt và approval khác, CAS về snapshot cũ, không tự động chạy hoặc xóa dữ liệu. Lệnh và quy trình đầy đủ nằm trong mục vận hành của README.

```mermaid
flowchart LR
    PF[Preflight] --> BC[Build/reuse candidate namespace]
    BC --> VC[Read-back + gates + acceptance]
    VC --> PA[Publication proposal: chưa được duyệt]
    PA --> A[Phê duyệt rõ ràng + SHA-256]
    A --> P[Promote immutable bytes + CAS production pointer]
    P --> PV[Post-check + publication receipt]
    PV --> RP[Rollback proposal và phê duyệt riêng]
    RP --> R[CAS về snapshot cũ; không xóa]
```

Metric Registry độc lập quản lý 244 metric; Schema Contract độc lập quản lý 7 bảng/75 cột; Key Version Registry bền vững ngoài Git giữ binding/lịch sử và checkpoint. Fail-closed áp dụng cả contract, dữ liệu, key version, processing/operation fingerprint và ETag. HMAC secret, registry/private backup, cache và runtime artifacts không thuộc tập release.

Processing fingerprint M4 không đổi vì 20 asset biến đổi không đổi; lớp operations có fingerprint riêng trong acceptance/proposal/receipt. Snapshot hiện tại/lịch sử không bị sửa, không rebuild để ép khớp. Legacy verification chỉ chứng minh phạm vi checksum/lineage/key binding đã ghi, không chứng nhận lại toàn bộ metric hiện hành hoặc row HMAC lịch sử.

H1 ACL PC-only đã được nghiệm thu; 16.971 baseline entry và registry/backup ACL được kiểm lại trước/sau cài mã. Công cụ không hạ quyền hoặc tự Set-Acl workspace. Backup HMAC/registry ngoài máy đã kiểm chứng hash và restore cùng account/machine; chưa chứng minh trên máy khác. FA-M2 root credentials giữ nguyên và cần quyết định riêng.

Baseline tests là 200 regression cộng bốn auditor tests trước đây độc lập; FA-M1 bổ sung 26 operations tests, dự kiến tổng 230 trong repository. Chỉ xác nhận đạt khi có log thực thi trên working copy và mã đã cài. Working copy có nguồn/dependency xác định khác với clone từ Git release commit chính thức chưa tồn tại. Dữ liệu benchmark cũ vẫn giữ giới hạn Docker/WSL2/cache/n=1 nêu trong README; không chạy benchmark/full build production mới trong remediation.

## FA-M2 — IAM tách khỏi runtime

Thiết kế chuyển root broker sang ba MinIO identity không admin, parent policy versioned và STS scope theo action. Build chỉ ghi candidate; publication có parent cap Silver, được STS thu hẹp về approved version/pointer; verifier không PUT/DELETE. Bronze/Silver hiện tại không đổi bytes/pointer; SQL, HMAC v1, registry, 244 metric và schema 75 cột không đổi.

Source credential loader và các CLI thay đổi làm processing fingerprint mới khác lịch sử; hồ sơ phê duyệt vận hành cũng có hash mới. Xác minh snapshot lịch sử dùng recorded lineage/checksum/binding, không giả làm snapshot của mã mới. Policy IAM giới hạn tài nguyên, còn ETag/CAS và approval được thực thi bởi application; không tuyên bố IAM bắt buộc If-Match. Xem [ma trận quyền, ACL, plan và rollback](minio_iam.md).

Live acceptance phải gồm positive/negative trên MinIO thật, STS expiry của non-root verifier, không rò secret, installed regression và baseline ACL/data preservation trước/sau. Trước phê duyệt Administrator/cutover, chỉ có code/policy/fixture evidence; chưa hoàn tất FA-M2 và chưa GO Git Release. Không thay đổi Docker service hoặc root values tự động.


## GR1 — checkout và setup tái lập (06/12/2026)

Hướng dẫn vận hành hiện hành nằm tại README; mọi module chạy từ root checkout bằng venv được chỉ định, không cần PYTHONPATH. Runtime dùng file ngoài repo hoặc `.runtime.env`; admin/bootstrap dùng `--admin-env` riêng. Không dùng các lệnh `.env` cũ như hướng dẫn sau FA-M2. Mốc unit test trước GR1 là 287; chỉ công nhận kết quả mới theo log chạy thật.

`.gitattributes` bảo toàn bytes hiện có, không chuẩn hóa CRLF/LF hoặc đổi fingerprint. Kiểm chứng Git add/commit/clone chỉ chạy trong repository thử nghiệm. Nguồn production cũ được đóng băng thành code-only archive tại `historical/silver-2c46cbc5/`; processing identity loại trừ key binding, registry reference và trường dataset riêng tư. Verifier archive đối chiếu inventory/bytes và fingerprint; không rebuild production, không tự restore secret hoặc registry. Phân biệt fingerprint tái lập, môi trường dependency mới và snapshot tái tạo đầy đủ.

## G4.7 — hợp đồng vận hành Gold đã triển khai

4 Silver inputs → staging → 4 dimensions → 2 facts → 2 marts → 2 KPI views. Enrollment và activity tổng hợp độc lập để tránh fan-out. Fact không deduplicate: 8.459.320 nhóm từ 10.655.280 dòng, SUM click 39.605.099. Mart/KPI có 817 course-week và 8.613 resource-week, click hợp lệ 37.342.849. Ngoài phạm vi: 2.147.947 trước khóa, 112.565 từ ngày hủy, 1.738 chưa biết ngày đăng ký; tổng loại 2.262.250, không mất dữ liệu Fact. 45 enrollment NULL giữ nguyên, không điền ngày. Chi tiết grain/khóa/SQL và C/A/D/E trong dbt models và dbt/README.

Acceptance v4 ràng buộc 110 test ID/definition theo stage, registry độc lập, source Silver/manifest, artifact DB đóng/checkpoint, dependency lock, code fingerprint và parent. V1–V3 chỉ xác minh theo đúng source/contract lịch sử, không hồi tố bằng chứng registry. Artifact DB serving gồm 12 tables và 2 KPI views nội bộ, không phụ thuộc cache bên ngoài.

Gold IAM có identity riêng build/publish/verify. Build đọc đúng 4 bảng Silver đã phê duyệt và ghi candidate; publisher ghi Gold immutable/manifest/pointer; verifier chỉ đọc. Không đổi quyền Bronze/Silver, không root runtime. IAM cap không tự buộc CAS: application gate, approval và bảo vệ role credentials vẫn bắt buộc. Cùng account đọc được cả role files; không coi đó là cô lập nhiều người dùng.

Publication manifest gắn original warehouse acceptance, frozen producer ZIP, 14 schema/row/checksum, DuckDB artifact và operation fingerprint. Upload If-None-Match + read-back trước pointer CAS, không overwrite lịch sử; conflict dừng. Metadata đường dẫn table=... không tạo cột nghiệp vụ: mọi physical-file verifier đọc hive_partitioning=false, vẫn kiểm schema và EXCEPT ALL. Failure retained; chỉ cache/namespace thử do chính run tạo mới được phép dọn khi có phạm vi rõ.

Snapshot Gold đang công bố giữ producer 671b060f…; source mới có thêm verifier/test nên fingerprint khác. Archive 71 asset trong historical/gold-671b060f cho phép clone kiểm chứng producer cũ với lock/runtime đúng; archive Silver 20 asset giữ nguyên. Không gọi xác minh fingerprint là tái tạo toàn bộ dữ liệu hoặc DR khác máy. Operation source cũng được lưu Git; manifest lịch sử không bị sửa.

Rollback là CAS được duyệt riêng về một target đã verify. Không tự rollback; first publication chưa có target trước đó và không hỗ trợ xóa pointer tự động. Negative IAM, stale ETag, concurrent create/update và rollback CAS đã thử trên namespace cách ly. Trạng thái Git release phải đối chiếu commit/clone/remote evidence, không suy từ tài liệu.


## G6 — Superset serving boundary

CSV → Bronze → Silver → Gold đã nghiệm thu → published pointer/manifest/lineage verification → bản sao DuckDB serving bất biến → read-only bind → Superset. PostgreSQL 16.16 lưu metadata Dashboard bền vững; không lưu kho Gold và không nhận ETL credentials. Superset 6.1.0 có runtime Python 3.10.21/SQLAlchemy 1.4.54/DuckDB 1.5.4 tách khỏi các môi trường Bronze/Silver/Gold/Prefect. Image/dependency inventory nằm trong superset/deployment; không đổi ETL locks.

Hai container G6 chỉ ở internal network riêng, không nối MinIO/ETL network. Giao diện qua host-key-pinned SSH tunnel localhost; requested loopback port publish không có hiệu lực trên internal bridge hiện tại, nên tunnel trỏ private container IP đã xác minh. Gold snapshot không phải DB đang được pipeline ghi. Metadata reproduction dùng container offline và SQLite riêng; production metadata vẫn PostgreSQL.

KPI A/E/D và tỷ lệ chỉ diễn giải tại một offering/week; guard NULL chặn tổng hợp sai grain. Resource filter không đổi mẫu số C; tuần là tương đối. Xem [hợp đồng Dashboard và bằng chứng](g6_acceptance.md), [vận hành/khôi phục/reproduction](superset_operations.md). G7 và thay đổi tài nguyên ngoài phạm vi nghiệm thu này.
