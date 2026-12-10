# OULAD ETL và kho dữ liệu phân tích hoạt động học tập

## R1 — CI và tài liệu sau bản nộp 1

Bản nộp 1 được bảo toàn bởi `ban-nop-1`, cùng commit `26b5bba368a5bb2594894cc9d2bd667a83536372` với release `v1.0.0-research-complete`. R1 được thực hiện qua branch/PR riêng; không sửa lịch sử hoặc chứng nhận lại dữ liệu G7 chỉ bằng CI.

- [CI tổng hợp](docs/ci.md): chạy 14 model và `dbt test` đúng 110 test trên fixture nhỏ; không cần raw OULAD, Azure, MinIO hoặc production secrets.
- [Khai báo sử dụng AI](AI_USE.md); [kiểm kê ZIP và đề xuất lưu trữ](docs/historical_archive_review.md).
- [Thiết lập/vận hành](docs/technical_handover.md), [dbt](dbt/README.md), [Dashboard](docs/superset_operations.md).

### Yêu cầu và cài đặt để chạy CI tại máy mới

| Thành phần | Phiên bản/phạm vi |
|---|---|
| Python Gold/CI | CPython 3.14.3; venv riêng |
| dbt-core / dbt-duckdb / DuckDB | 1.12.8 / 1.11.1 / 1.5.4, từ `dbt/requirements.lock` |
| GitHub Actions | Ubuntu 24.04, Python và Actions ghim phiên bản/commit |
| Pipeline/Superset | Runtime riêng đã nghiệm thu; không cần khởi động để chạy CI |

Từ root checkout, PowerShell:

```powershell
py -3.14 -m venv .venv-ci
$ciPython = '.\.venv-ci\Scripts\python.exe'
& $ciPython -c "import platform; assert platform.python_version() == '3.14.3'"
& $ciPython -m pip install -r dbt/requirements.lock
& $ciPython -m pip check
& $ciPython -B -m unittest discover -s tests/gold -v
$ciWork = Join-Path $env:TEMP ('oulad-ci-' + [guid]::NewGuid().ToString('N'))
& $ciPython -B -m scripts.ci_dbt --work $ciWork
```

Không chạy CI bằng venv Silver hoặc Superset. Cần Internet để tải các package đã khóa; không cài đè lên runtime production. CI dùng profile/database tạm, không nạp `.env`/`.runtime.env` và không yêu cầu GitHub secrets.

### Biến môi trường

Các mẫu `.env.example`, `config/minio-admin.env.example` và `dbt/.env.example` để trống toàn bộ giá trị. Xem [hướng dẫn cấu hình và default công khai](docs/env_configuration.md) để sao chép vào file private mới, điền biến theo môi trường và chọn runtime bằng `--env`/`OULAD_RUNTIME_ENV_FILE`. Không ghi đè `.env` hoặc credential hiện có; CI không cần file env thật.

| Nhóm | Dùng khi nào | Cấu hình |
|---|---|---|
| `OULAD_GOLD_DUCKDB_PATH`, `OULAD_GOLD_SILVER_DIR` | dbt CI | Helper tự đặt về thư mục fixture mới; không dùng đường dẫn production |
| `OULAD_RAW_DIR`, `S3_ENDPOINT`, `S3_BUCKET`, các prefix | Pipeline thật được phê duyệt riêng | Xem `.env.example`; dữ liệu/endpoint private ngoài Git |
| `S3_*_CREDENTIALS_FILE`, HMAC key/registry paths | Runtime thật | File private ngoài repo; không đưa giá trị secret vào `.env.example` hoặc CI |
| Prefect/Superset credentials | Vận hành dịch vụ đã nghiệm thu | Theo runbook private; không dùng trong CI |

### Cấu trúc thư mục chính

```text
.github/workflows/   CI pull request và push main
config/             schema, metric/test registry và dependency locks
src/                logic Bronze/Silver/Gold và publication
scripts/            CLI vận hành và ci_dbt.py tổng hợp
dbt/               14 models, SQL tests, profile mẫu và Gold lock
orchestration/      Prefect flows/runners
superset/           bootstrap, cấu hình và export Dashboard
tests/             fixture/unit/contract tests
historical/         producer archives bất biến
reports/            số liệu aggregate và bằng chứng đã loại secrets
docs/              kiến trúc, nghiệm thu, vận hành, kiểm kê
```

<a id="thanh-vien-va-phan-cong-nhom-04"></a>
### Thành viên và phân công — Nhóm 04

| Thành viên | MSSV / GitHub | Đóng góp | Phần việc đã thống nhất trong báo cáo |
|---|---|---:|---|
| Nguyễn Nguyên Khôi | 2324802010262 / `khoin8507-afk` | 65% | Khảo sát OULAD, thiết kế kiến trúc; xây ETL Bronze/Silver/Gold, Star Schema dbt/DuckDB; chất lượng, bảo mật, giả danh hóa; Prefect Cloud/Azure; kiểm thử, xử lý lỗi, hiệu năng, tổng hợp thực nghiệm; báo cáo và thuyết trình. |
| Nguyễn Duy Phúc | 2324802010323 / `bishadow27` | 35% | Cơ sở lý thuyết/công nghệ; hỗ trợ phân tích dữ liệu và kiểm thử; phối hợp KPI/Dashboard Superset; thu thập ảnh minh chứng, đánh giá thực nghiệm; báo cáo và chuẩn bị thuyết trình. |

Tỷ lệ là phân công nhóm, không tính từ commit count. Đợt R1: Khôi triển khai CI và tài liệu trên `khoi/ci-and-docs`; Phúc review bằng tài khoản riêng và thực hiện phần việc GitHub qua PR riêng. Không tạo commit hộ Phúc hoặc viết lại lịch sử cũ. Phạm vi AI của Phúc **chờ chính Phúc xác nhận**; các việc R1 khác tiếp tục bình thường.

**Bàn giao sản phẩm kỹ thuật nghiên cứu:** G0–G6 đã nghiệm thu; G7 final acceptance/handover được đóng bằng annotated tag `v1.0.0-research-complete` sau release gates. Không tuyên bố production-ready. Bắt đầu tại [Final System Acceptance](FINAL_SYSTEM_ACCEPTANCE.md), [HANDOVER](HANDOVER.md), [ma trận mục tiêu](docs/final_requirements_matrix.md), [số liệu/benchmark](docs/research_evidence.md), [runbook](docs/technical_handover.md), [demo](docs/demo_and_dashboard_guide.md) và [bộ cập nhật báo cáo Word](docs/word_report_handover.md). Không chạy lại pipeline để mở Dashboard hoặc kiểm release.

Đề tài NCKH: **Xây dựng pipeline ETL và kho dữ liệu phân tích hoạt động học tập từ bộ dữ liệu OULAD**.

Bronze/Silver và Gold đã triển khai, kiểm định và công bố trên MinIO riêng tư. Gold có 14 dbt models: 4 staging, 4 dimension, 2 fact, 2 mart và 2 KPI views phục vụ 7 KPI tuần. Prefect Cloud Hobby đã chạy trên Windows/Azure Linux qua `flow.serve()`; G5.5 full CSV và G5.6 verification-only đã PASS. Superset 6.1.0 đã triển khai cách ly trên Azure: Gold DuckDB chỉ đọc, 2 Dataset, 11 Chart, 4 bộ lọc và đủ 7 KPI; G6_COMPLETE đã PASS tại v0.4.0-superset-dashboard. Xem [nghiệm thu G6](docs/g6_acceptance.md) và [truy cập/khôi phục Dashboard](docs/superset_operations.md). Release G6 chỉ được xác nhận sau khi commit, clone và annotated tag được verify trên remote.

G4.7 đã có bằng chứng 237 kiểm thử riêng biệt (127 fixture Gold + 110 dbt; gồm 234 đã chạy trước sửa read-back và 27 targeted có 24 bài chạy lại). Bản release bổ sung 3 kiểm thử archive; clone/venv mới phải chạy đủ 130 fixture. Không cộng các lượt trùng thành số bài độc lập. Git release chỉ được xác nhận khi commit, clone và remote verification thực thi thành công.

## Môi trường và nguyên tắc cấu hình

Môi trường đã đo: Windows 10, CPython **3.14.3**, DuckDB **1.5.4**, Docker Engine 29.7.2 và Compose 5.5.1. Fingerprint ghi runtime/dependency; Python khác phiên bản tạo danh tính xử lý khác và cần kiểm chứng riêng. Không tự nâng Python hoặc thay đổi môi trường production.

Tất cả lệnh module dưới đây chạy **từ gốc repository**, bằng Python của venv được chỉ định. Không cần PYTHONPATH có sẵn. Khi gọi từ thư mục khác, chuyển vào root checkout trước; không phụ thuộc đường dẫn Codex hoặc tên tài khoản Windows.

```powershell
Set-Location '<repository-checkout>'
py -3.14 -m venv .venv
.\.venv\Scripts\python.exe -c "import platform; assert platform.python_version() == '3.14.3'"
.\.venv\Scripts\python.exe -m pip install -r requirements.txt -r config/silver_dependencies.lock
.\.venv\Scripts\python.exe -m pip check
.\.venv\Scripts\python.exe -B -m unittest discover -s tests -v
```

`py -3.14` chỉ chọn interpreter đã cài; kiểm tra sau đó phải đạt đúng phiên bản trước khi cài dependency. Các package được pin trực tiếp và closure 43 package được khóa trong `config/silver_dependencies.lock`. Lock chưa có wheel hashes/offline wheelhouse; khả năng tải lại package cần kiểm chứng trên môi trường mới. Không tuyên bố đã dựng venv mới chỉ vì pip check trên venv hiện hành đạt.

- `.env.example`: mẫu runtime công khai; **không** chứa secret.
- Runtime thực tế: file ngoài repo, hoặc `.runtime.env` bị Git ignore; chọn bằng `--env <runtime.env>` hoặc `OULAD_RUNTIME_ENV_FILE`. Không dùng `.env` cũ làm runtime.
- Admin env và root credentials: ngoài repo, owner Administrators, ACL Administrators/SYSTEM.
- Build/publish/verify: ba identity MinIO riêng; credentials ngoài repo, owner/ACL chỉ tài khoản pipeline. Runtime không có root fallback hoặc AWS default-provider fallback.
- HMAC key v1 và authoritative Key Version Registry/checkpoint: ngoài repo. Cung cấp/khôi phục từ bundle DR đã nghiệm thu theo recovery guide và trust anchor độc lập. Không reset registry khi mất lịch sử; không tự sinh lại v1.
- Workspace/cache chứa dữ liệu có thể liên kết ID phải nằm ngoài repo và có ACL PC-only. Không dùng thư mục chia sẻ cho cache thực tế.

MinIO dùng một bucket riêng tư `oulad` và các prefix `bronze/`, `silver/`, `gold/`. Các biến endpoint/bucket/prefix và đường dẫn secret được cấu hình qua runtime env, không gắn với máy hiện tại.

## MinIO và bootstrap quản trị

Compose chỉ chạy MinIO: API `127.0.0.1:9000`, Console `127.0.0.1:9001`, persistent named volume, healthcheck, network riêng, restart policy và UID 10001. Không dùng `down -v`. Image build từ MinIO commit `9e49d5e7a648f00e26f2246f4dc28e6b07f8c84a`, release `RELEASE.2025-10-15T17-29-55Z`; base images và source archive checksum cố định trong Dockerfile. CE này cần đánh giá bảo trì trước dùng ngoài nghiên cứu localhost.

Ví dụ **cài mới**, cần phê duyệt Administrator và đường dẫn private mới. Không chạy init-env để migrate/rotate root của MinIO đang có:

```powershell
$adminEnv = '<external-private-admin-directory>\admin.env'
.\.venv\Scripts\python.exe -B -m scripts.minio_check --init-env --admin-env $adminEnv
# Chỉ khởi động hạ tầng sau phê duyệt; không chạy trong một nhiệm vụ audit chỉ đọc.
docker compose --env-file $adminEnv config --quiet
docker compose --env-file $adminEnv up -d --build --wait --wait-timeout 180 minio
.\.venv\Scripts\python.exe -B -m scripts.init_storage --admin-env $adminEnv
```

Dùng **module**, không gọi trực tiếp `python scripts/minio_check.py`. Smoke test restart chỉ khi được phê duyệt riêng: `python -B -m scripts.minio_check --admin-env <admin.env> --allow-restart`. Bucket/probe cũng dùng `scripts.init_storage --admin-env <admin.env>`; `--prepare-probe`/`--verify-probe` chỉ tác động object thử của chính run, restart ở giữa cần phê duyệt riêng. Không chạy smoke write/restart như bước kiểm chứng release mặc định.

Môi trường admin SDK riêng được tạo trong vùng Administrators/SYSTEM đã bảo vệ, cài `requirements-admin.txt`; không cài SDK admin vào venv Silver. Ví dụ sau chỉ dành cho vùng admin private mới/đã được kiểm chứng, trong PowerShell Administrator; không áp dụng lên venv production:

```powershell
$adminDir = '<external-private-admin-directory>'
& .\scripts\New-PrivateMinioConfig.ps1 -Kind Admin -Directory $adminDir
.\.venv\Scripts\python.exe -m venv "$adminDir\venv"
$adminPython = "$adminDir\venv\Scripts\python.exe"
& $adminPython -m pip install -r requirements-admin.txt
& $adminPython -m pip check
# Các action IAM có --approve dùng interpreter $adminPython, không phải venv Silver.
```
 Trình tự prepare → review private plan/hash → apply → runtime-config → verify thật được mô tả tại [MinIO IAM](docs/minio_iam.md). `New-PrivateMinioConfig.ps1` tạo mới thư mục/file với ACL; không nới quyền đường dẫn đã có. Thay thế placeholders bằng đường dẫn ngoài repo, không đưa secret vào argv/chat/log.

FA-M2 đã được nghiệm thu theo log Administrator: ba identity được tạo, live permissions/CAS/STS expiry đạt, root giữ nguyên giá trị và chuyển sang cấu hình quản trị riêng, Docker không restart. Cùng Windows account vẫn đọc được các role file của mình; Administrator/Docker control là đặc quyền cao, không phải biên cô lập nhiều người dùng.

## Dữ liệu nguồn và Bronze

Đặt đúng bảy CSV OULAD trong `data/raw/` (hoặc đường dẫn cấu hình). Không commit CSV. Profiling/so sánh trùng và chính sách SUM đã duyệt nằm trong [profiling](docs/data_profiling.md), [dictionary](docs/data_dictionary.md), [quality rules](docs/data_quality_rules.md).

```powershell
.\.venv\Scripts\python.exe -B -m scripts.profile_oulad --help
.\.venv\Scripts\python.exe -B -m scripts.run_bronze --help
# Chỉ chạy khi được phép tạo candidate, có dữ liệu thật và private workspace sẵn:
.\.venv\Scripts\python.exe -B -m scripts.run_bronze --env '<runtime.env>' --workspace '<existing-private-workspace>'
```

Sau FA-M2, run_bronze chỉ tạo candidate trong namespace riêng; không tự cập nhật production Bronze pointer. Publication Bronze mới chưa có CLI vận hành riêng trong release này. Bronze đã nghiệm thu tồn tại tại `bronze/source_version=<source_version>/table=<table>/part-00000.parquet`; consumer đọc pointer/manifest, không chọn snapshot bằng cách liệt kê prefix.

Bronze giữ giá trị lexical, NULL theo contract profiling, multiplicity và source row metadata. DuckDB chuyển CSV sang Parquet, đối soát số dòng/schema/NULL/checksum và read-back. Nguồn 464.367.129 byte, Bronze 33.909.135 byte; bảy CSV giữ checksum gốc. Không coi số liệu lịch sử này là benchmark mới.

## Silver và công bố có kiểm soát

Pipeline: Bronze → normalize/validation → HMAC → Parquet Silver → upload/read-back → manifest → **candidate acceptance**. Build không công bố production. Giữ 45 ngày đăng ký NULL, ngày âm, ngày hủy loại trừ, tuần đầu 0–6, ngày cuối khóa theo contract đã duyệt. Giữ multiplicity studentVle; Gold SUM theo grain student–course–resource–day, giữ COUNT(*) source_row_count.

Metric Registry `oulad-quality-v2-m2`: 244 metric. Schema Contract `oulad-silver-schema-v2`: 7 bảng/75 cột. GX chạy expectation ERROR tổng hợp sau registry validation; không gọi đó là 244 native GX expectations. ERROR chặn publication; WARNING/INFO giữ chính sách đã duyệt. HMAC cùng namespace trên bốn bảng, không xuất id_student hoặc mapping thô.

```powershell
$runtime = '<external-runtime.env>'
$work = '<existing-private-workspace-outside-repository>'
$py = '.\.venv\Scripts\python.exe'
& $py -B -m scripts.run_silver --env $runtime --verify-published
& $py -B -m scripts.operate_silver preflight --env $runtime --workspace $work --output "$work\preflight.json"
# Chỉ sau phê duyệt build candidate:
& $py -B -m scripts.operate_silver build --env $runtime --workspace $work --output "$work\acceptance.json" --threads 1
$a = (Get-FileHash "$work\acceptance.json" -Algorithm SHA256).Hash.ToLowerInvariant()
& $py -B -m scripts.operate_silver verify --env $runtime --workspace $work --output "$work\verification.json" --acceptance "$work\acceptance.json" --acceptance-sha256 $a
& $py -B -m scripts.operate_silver propose-publication --env $runtime --workspace $work --output "$work\publication-proposal.json" --acceptance "$work\acceptance.json" --acceptance-sha256 $a
```

Giữ namespace trong acceptance khi rerun và dùng output filename mới. `verify-published` chỉ kiểm checksum/recorded lineage/key binding; không tái tính toàn bộ row HMAC. Candidate verify kiểm schema, giá trị và HMAC bằng private cache. `propose-publication` chưa phải phê duyệt.

Sau **phê duyệt publication riêng**, dùng action `publish` với acceptance và approval cùng SHA-256, `--env`, workspace/output mới và `--approve`. Công cụ promote bytes bất biến, read-back rồi CAS `If-Match` ETag đã duyệt (lần đầu `If-None-Match`). Không fallback PUT vô điều kiện hoặc tự refresh ETag. Receipt ghi intent trước CAS và xác nhận sau. Không chạy publication khi chỉ được giao build/audit/release preparation.

Rollback: `propose-rollback` nhận receipt + SHA-256; người vận hành duyệt riêng rồi action `rollback` nhận receipt/approval + hai SHA-256, `--env`, workspace/output mới và `--approve`. Không tự rollback hoặc xóa snapshot. Nếu rollback dùng key version khác, cần đúng khóa lịch sử; không giả vờ đã kiểm chứng bằng v1 hiện tại. Xem `python -B -m scripts.operate_silver <action> --help` và implementation trong `src/load/silver_operations.py`.

Publication identity có parent cap ghi Silver; IAM không tự cưỡng chế approval/If-Match. Ứng dụng kiểm integrity/approval/CAS, và credentials vẫn cần được bảo vệ. STS giới hạn từng action nhưng chưa tự gia hạn; mỗi PUT tối đa 5 GiB.

## Phiên bản, Git bytes và nguồn lịch sử

`.gitattributes` chặn text normalization, clean/smudge filters, ident expansion và working-tree encoding cho tập source đóng băng; giữ đúng CRLF/LF hiện có. Không chạy renormalize để ép fingerprint khớp. `.git/info/attributes` hoặc config cục bộ vẫn có thể can thiệp; kiểm `git check-attr --all -- <path>` và checksum sau checkout. Thay đổi bytes có chủ đích phải được version/review riêng.

Mã sau FA-M2 có fingerprint `3b3cd207dcbe4156191a606f0a3340d683f104ab70601f1beb5330f3070ada2f`; production giữ `2c46cbc58e6239ac410ece374ca49a5ca21a435ed352b4ebe25b7310687471fd`. Git commit/dirty là lineage riêng. Không rebuild production hoặc sửa manifest để ép hai phiên bản giống nhau.

Nguồn lịch sử tách khỏi runtime tại `historical/silver-2c46cbc5/`. ZIP giữ nguyên 20 asset và processing **identity specification** đầy đủ các trường tính code fingerprint. Không chứa dataset-specific key binding/registry reference/secret; đây không phải bản sao toàn bộ manifest production. Dependency/runtime metadata nằm trong identity specification. Manifest archive có SHA-256, kích thước và thống kê CRLF/LF từng asset.

```powershell
.\.venv\Scripts\python.exe -B -m scripts.verify_historical_source --archive historical/silver-2c46cbc5/source.zip --manifest historical/silver-2c46cbc5/source-manifest.json --expected-code-version 2c46cbc58e6239ac410ece374ca49a5ca21a435ed352b4ebe25b7310687471fd
```

Verifier mặc định không extract/execute archive. Kiểm thử riêng giải nén code đã xác minh vào thư mục tách biệt và dùng chính versioning code lịch sử tính lại fingerprint. **Đạt fingerprint không đồng nghĩa đã dựng venv dependency mới hoặc đã tái tạo snapshot đầy đủ**. Không dùng credential fallback của code lịch sử làm runtime hiện hành.

## Tài liệu và phạm vi

- [Architecture](docs/architecture.md): pipeline hiện tại, Star Schema/KPI đã triển khai, kế hoạch Prefect/Superset.
- [Versioning](docs/silver_versioning.md): processing identity, lineage, historical compatibility, benchmark scope.
- [Key registry](docs/key_registry.md): quản lý version, backup/restore/rotation có kiểm soát; không tự rotation.
- [MinIO IAM](docs/minio_iam.md): policy, bootstrap, role credentials và giới hạn.
- [Tiến độ](docs/research_progress.md): các mốc triển khai lịch sử.

Các báo cáo profiling và phân tích trùng được lưu ở reports/ dưới dạng aggregate. Raw/Parquet, .env, .runtime.env, venv, cache, private registry, trust file và backup thật không thuộc Git release. Kiểm thử dùng synthetic fixtures. Restore DR đã thử cùng Windows machine/account; cross-machine chưa được kiểm chứng. Mỗi release cần bằng chứng commit/clone/venv mới và remote riêng; tài liệu không thay thế log thực thi.

## Gold Warehouse và vận hành

Gold dùng venv riêng, Python 3.14.3 / dbt-core 1.12.8 / dbt-duckdb 1.11.1 / DuckDB 1.5.4; khóa 65 package trong `dbt/requirements.lock`. Không cài dbt vào venv Silver. Tạo venv ngoài repo trong vùng ACL chỉ tài khoản pipeline, cài bằng `python -m pip install -r dbt/requirements.lock`, chạy `pip check`, rồi `python -B -m unittest discover -s tests/gold -v`.

| Quan hệ | Số dòng |
|---|---:|
| dim_student / dim_course | 28.785 / 22 |
| dim_resource / dim_relative_day | 6.364 / 569 |
| fact_enrollment / fact_activity_daily | 32.593 / 8.459.320 |
| mart_weekly_engagement / mart_weekly_resource | 817 / 8.613 |
| kpi_weekly_engagement / kpi_weekly_resource | 817 / 8.613 |

Fact bảo toàn 10.655.280 source rows và 39.605.099 click; KPI nhận 37.342.849 click hợp lệ. Giữ 45 NULL đăng ký ở Fact, loại khỏi tử/mẫu KPI. Tuần đầu 0–6; ngày cuối khóa bao gồm, ngày hủy loại trừ; hoạt động cần tổng click dương. C/A/D/E giữ nguyên, tỷ lệ dùng NULLIF; không SUM distinct count hoặc AVG tỷ lệ qua grain. Công thức và aggregation contract xem [dbt](dbt/README.md).

Consumer đọc `published/gold.json`, kiểm SHA manifest rồi từng object; không chọn snapshot bằng listing. Prefix bất biến `gold/dataset_version=<v>/`, manifest `manifests/gold/dataset_version=<v>/gold.json`, 14 Parquet ZSTD và artifact `serving/dimensions.duckdb` (giữ tên file). Đọc file riêng bằng `read_parquet(..., hive_partitioning=false)` vì `table=...` là cấu trúc lưu trữ, không phải cột nghiệp vụ.

Gold có ba identity mới build/publish/verify, tách khỏi Bronze/Silver; file credentials/config sinh ngoài repo, ACL chỉ tài khoản pipeline. Bootstrap `python -m scripts.bootstrap_gold_iam --help` chỉ dùng admin venv và admin env ngoài repo, có `--approve`. Nó tạo người dùng mới, không dùng để retry/rotate/reconcile trạng thái dở dang. Không root runtime, không IAM rollback tự động.

`python -m scripts.run_gold_warehouse --help` build local candidate với mọi gate, không PUT hay publish; input Silver pin bằng dataset/manifest SHA. Producer-code phải đúng source snapshot. `python -m scripts.operate_gold {candidate,publish,verify,rollback} --help` dùng Gold runtime config riêng. Cung cấp workspace private sẵn và output mới. `candidate` cần namespace UUID `candidates/gold/<uuid>/`; `publish` cần `--approve` và approval JSON có contract `oulad-gold-publication-v1`, action, desired pointer, previous pointer, expected_etag, acceptance_sha256, operation_version. Các giá trị lấy từ nghiệm thu/observation đã duyệt, không tự thay ETag khi conflict.

Ví dụ chỉ đọc, từ root checkout và Python Gold:

```powershell
python -B -m scripts.operate_gold verify --runtime-config '<external-gold-runtime.private.json>' --workspace '<existing-private-workspace>' --output '<new-verification.json>'
```

Publication: immutable upload → checksum/read-back/EXCEPT ALL/strict test registry → CAS If-Match hoặc If-None-Match lần đầu → verify-published. Reuse cùng candidate xác minh lại và không PUT/pointer update. Mất kết nối phải reconcile bằng read-back, không retry mù hoặc unconditional PUT. Rollback cần approval riêng action rollback với desired historical pointer, previous, expected_etag và operation_version; target phải verify trước CAS. Lần công bố đầu không có pointer trước đó; không tự xóa pointer để giả lập rollback. Live CAS rollback đã thử trong namespace cách ly; chưa rollback production Gold.

Gold đã công bố dataset `50a86aaf5504ff2c9ac3693fd9a323dc1a6615ec6aacd2d4e26676019cff25b2`, manifest SHA-256 `1a40bb83ba12b65fce02dea22e0d2cec6c046130cfc5cdba7bf4fb7bf768699a`. Producer fingerprint `671b060fe3eeb10974e110313d94a4fdc9f8971f0ee9899043e539be7f3ca7c2`; operation version riêng `549bd8050809bf7616d8ef5c35c80799429f258da5fc5384f45c159c3df048c4`. Mã hiện hành sau sửa verifier/test có fingerprint khác; không sửa manifest lịch sử để ép khớp.

Nguồn producer Gold cũ được đóng băng tại `historical/gold-671b060f/` (71 asset), không chứa dữ liệu hay secret. `python -m scripts.verify_historical_gold_source --help` xác minh archive, inventory và fingerprint bằng dependency/runtime đúng; chỉ đọc AST/hash, không chạy code archive. Clone mới không tự có credentials, HMAC/registry, dữ liệu hoặc quyền production; khôi phục/thiết lập chúng theo quy trình riêng đã phê duyệt.

Benchmark 3 full build thực: min/median/max 1023,106 / 1112,193 / 1126,518 giây, 1 thread/1GB. Qua nguồn 10.694.259 dòng của 4 bảng, throughput khoảng 9.493–10.453 dòng/s. Peak RSS khoảng 1,36–1,37 GiB; spill sampled peak khoảng 5,60–5,66 GiB. Parquet 142.689.905 byte, DB 460.599.296–462.172.160 byte. Không gọi cache warm run là cold; OS cache không kiểm soát, không đo tổng RAM Docker/WSL2; verify-only reuse khoảng 0,45–0,52 giây không phải full build. HMAC/registry DR chỉ thử trên cùng máy/account, chưa chứng minh cross-machine.


## G5 — Prefect orchestration (2026-12-09)

Dedicated runtime environments invoke the existing Bronze/Silver/Gold runners. Full
build begins with all seven real CSV files; verification-only is a separate mode.
Cloud holds status and aggregate identifiers; secrets/data remain in private local
or Azure storage. Hobby uses `flow.serve()` without a pool, Serverless or schedule.

Azure full CSV lineage, quality/110 dbt tests, isolated CAS publication and subsequent
reuse/idempotent rerun passed. Accepted pointers and original receipts were unchanged
by reuse. The temporary exact-key Bronze publishing identity was disabled and left
with a deny-only policy; never enable it for ordinary runs. Publication is a separate
explicit approval-controlled operation, absent from the default flow.

- [G5 acceptance and measurement limits](docs/g5_acceptance.md)
- [Orchestration setup and operation](orchestration/README.md)
- [Azure runtime and recovery runbook](docs/prefect_operations.md)

A code release does not re-certify an old dataset with a new processing fingerprint.
Historical frozen producers/manifests remain immutable. Release identity and remote
commit/tag must be verified by the release controller; evidence of G5 runtime PASS
alone is not evidence of a completed Git release. That G5 runtime batch did not deploy Superset; G6 subsequently completed at v0.4.0-superset-dashboard.
