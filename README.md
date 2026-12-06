# OULAD ETL và kho dữ liệu phân tích hoạt động học tập

Đề tài NCKH: **Xây dựng pipeline ETL và kho dữ liệu phân tích hoạt động học tập từ bộ dữ liệu OULAD**.

Bronze và Silver đã triển khai trên MinIO: 7 bảng, 10.900.970 dòng, 39.605.099 click nguồn. Silver giữ NULL, ngày âm và multiplicity, giả danh hóa sinh viên bằng HMAC-SHA-256. Gold/dbt/Prefect/Superset và Star Schema vẫn là thiết kế; chưa triển khai.

Baseline đã nghiệm thu trước khắc phục GR1 là 287/287 kiểm thử. Các kiểm thử mới và kiểm chứng checkout được nghiệm thu theo log thực thi; không coi tài liệu là bằng chứng PASS. Chưa commit/push release.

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

Pipeline: Bronze → normalize/validation → HMAC → Parquet Silver → upload/read-back → manifest → **candidate acceptance**. Build không công bố production. Giữ 45 ngày đăng ký NULL, ngày âm, ngày hủy loại trừ, tuần đầu 0–6, ngày cuối khóa theo contract đã duyệt. Giữ multiplicity studentVle; Gold tương lai SUM theo grain nghiệp vụ.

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

- [Architecture](docs/architecture.md): pipeline hiện tại, thiết kế Star Schema/KPI tương lai.
- [Versioning](docs/silver_versioning.md): processing identity, lineage, historical compatibility, benchmark scope.
- [Key registry](docs/key_registry.md): quản lý version, backup/restore/rotation có kiểm soát; không tự rotation.
- [MinIO IAM](docs/minio_iam.md): policy, bootstrap, role credentials và giới hạn.
- [Tiến độ](docs/research_progress.md): các mốc triển khai lịch sử.

Các báo cáo profiling và phân tích trùng được lưu ở reports/ dưới dạng aggregate. Raw/Parquet, .env, .runtime.env, venv, cache, private registry, trust file và backup thật không thuộc Git release. Kiểm thử dùng synthetic fixtures. Restore DR đã thử cùng Windows machine/account; cross-machine chưa được kiểm chứng. Không chứng nhận release clone chính thức cho đến khi được commit riêng và kiểm chứng sau đó.
