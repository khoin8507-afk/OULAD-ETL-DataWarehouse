# Env templates và cấu hình máy mới

Ba mẫu `.env.example`, `config/minio-admin.env.example`, `dbt/.env.example` chỉ chứa tên biến với giá trị trống. Mẫu **chưa phải runtime dùng được**. Không ghi đè `.env`, `.runtime.env`, admin env hoặc credential hiện có. CI tổng hợp không cần các file env thật.

## Sao chép và chọn runtime

Chỉ khi được phép cấu hình máy mới, dùng thư mục private ngoài Git đã bảo vệ theo [runbook](technical_handover.md):

```powershell
$runtimeEnv = '<existing-private-directory>\runtime.env'
if (Test-Path -LiteralPath $runtimeEnv) { throw 'Runtime file exists; do not overwrite' }
Copy-Item -LiteralPath .env.example -Destination $runtimeEnv
# Điền default công khai theo môi trường và đường dẫn/binding IAM đã được cấp.
```

Chọn file này bằng `--env <runtime.env>` tại CLI hỗ trợ hoặc `OULAD_RUNTIME_ENV_FILE`. Nếu đặt tên `.env` theo ví dụ chung của giảng viên thì vẫn phải chỉ định `--env` rõ ràng; dự án không tự nạp `.env` bootstrap cũ vào runtime, ưu tiên file ngoài repo. Không đưa password/key/token vào argv hoặc Git, không tự sinh HMAC v1 mới. Không dùng Copy-Item -Force lên cấu hình hiện hành.

## Default công khai đã chuyển khỏi mẫu runtime

Các giá trị dưới đây là **ví dụ Local**, không được tự ghi vào runtime. Endpoint Azure phải dùng cấu hình private/tunnel đã xác minh, không đổi theo bảng này.

| Biến | Ví dụ công khai | Ý nghĩa |
|---|---|---|
| `OULAD_RAW_DIR` | `data/raw` | 7 CSV thật khi được phép chạy ETL, không cần cho CI |
| `S3_ENDPOINT` | `http://127.0.0.1:9000` | MinIO Local loopback |
| `S3_REGION` | `us-east-1` | Nhãn region S3 của MinIO, không phải vùng Azure VM |
| `S3_BUCKET` | `oulad` | Bucket private hiện có |
| `S3_BRONZE_PREFIX` | `bronze` | Prefix Bronze |
| `S3_SILVER_PREFIX` | `silver` | Prefix Silver |
| `S3_GOLD_PREFIX` | `gold` | Prefix Gold; các prefix không trùng/lồng nhau |
| `HMAC_KEY_VERSION` | `v1` | Chỉ dùng cùng key/registry v1 hiện có đã xác minh binding |

Điền role credential paths và các binding/hash `S3_*_ACCESS_KEY_SHA256`, `S3_FORBIDDEN_ADMIN_ACCESS_KEY_SHA256`, `HMAC_KEY_FILE`, `HMAC_KEY_REGISTRY_FILE` theo cấu hình được cấp/khôi phục, không dùng giá trị giả. Loader giữ nguyên kiểm endpoint, bucket, prefix, role binding và cấm root/default-provider fallback. Mẫu runtime để trống bị từ chối ngay ở endpoint; không tự trở thành cấu hình hợp lệ.

## Admin và Gold

`config/minio-admin.env.example` dùng cùng ví dụ endpoint/region/bucket/prefix ở bảng trên. `MINIO_ROOT_USER` và `MINIO_ROOT_PASSWORD` luôn trống trong Git. File admin thật ở ngoài repo, ACL Administrators/SYSTEM theo quy trình đã nghiệm thu; mở lại hệ thống phải tái sử dụng root hiện có, không bootstrap/rotate vì mẫu giờ trống.

`dbt/.env.example` là ghi chú biến operator, không tự nạp vào dbt/runner. Placeholder cũ được chuyển vào bảng sau:

| Biến | Giá trị cần cung cấp |
|---|---|
| `OULAD_RUNTIME_ENV_FILE` | File runtime ngoài repo; `<repository>/.runtime.env` trước đây chỉ là ví dụ |
| `OULAD_GOLD_WORK_DIR` | Thư mục mới ngoài repo với parent private/owner-only |
| `OULAD_GOLD_EXPECTED_SILVER_DATASET` | Dataset version Silver đã pin từ checkpoint |
| `OULAD_GOLD_EXPECTED_MANIFEST_SHA256` | SHA-256 byte manifest đã nghiệm thu |
| `OULAD_GOLD_RUNTIME_CONFIG` | Gold role-bound config ngoài repo được cấp |

Ánh xạ sang đúng `--workspace`, `--expected-dataset`, `--expected-manifest-sha256`, `--runtime-config` của CLI tương ứng trong [dbt README](../dbt/README.md). Không giả định export các tên biến trên là đủ cho runner. `dbt/profiles.yml.example` vẫn dùng `OULAD_GOLD_DUCKDB_PATH` và `OULAD_GOLD_SILVER_DIR`, do helper CI/operator đặt rõ ràng. Không thay tên biến, profile hoặc hợp đồng loader.

## Kiểm tra không cần dịch vụ

Với venv Gold đã khóa, từ root:

```powershell
python -B -m unittest discover -s tests -p test_env_templates.py -v
python -B -m unittest discover -s tests -p test_storage.py -v
```

Test mẫu kiểm tập tên biến không đổi, không trùng, tất cả value trống và loader fail-closed trước credentials/network. Storage tests dùng mock, không gọi MinIO. Workflow chạy các test này cùng Gold/Superset/dbt synthetic hiện có; không chạy OULAD thật hoặc xử lý các góp ý coverage P3.
