# MinIO least privilege — FA-M2

Thiết kế và mã chuẩn bị ngày 06/12/2026. Trạng thái triển khai thật chỉ được công nhận theo bằng chứng live IAM/cutover; fixture PASS không phải bằng chứng server. Không chạy các bước Administrator trước phê duyệt.

## Identity và quyền

| Identity | Quyền cần thiết | Không được phép |
|---|---|---|
| Administrator/bootstrap | IAM users/policies, bootstrap bucket và quản trị; Compose dùng admin env ngoài repo | Không dùng trong pipeline runtime; không tự rotate root |
| Build ETL | Đọc Bronze/Silver/lineage cần thiết; ghi toàn bộ candidate Bronze/Silver dưới namespace riêng | Không ghi/xóa canonical snapshot, production pointer hoặc Gold; không admin |
| Publication | Đọc để xác minh; parent cap ghi Silver/manifest/pointer Silver; STS từng action thu hẹp về version được duyệt | Không sửa Bronze/Gold, không xóa snapshot, không admin; không tự publication/rollback |
| Verification | GET dữ liệu/metadata cần đối soát; ListBucket có điều kiện prefix; đọc trạng thái versioning | Không PUT/DELETE, không admin, không Get Gold hoặc bucket khác |

Ba identity thường trực không phải root. Principal ID/secret được tạo ngẫu nhiên sau phê duyệt, chỉ lưu trong file private ngoài repo. Parent policies sinh từ `src/load/iam.py`, contract `oulad-minio-iam-v1`; ví dụ JSON không có secrets tại `config/minio_policies.example.json`. Không có Allow toàn cục `s3:*`/`admin:*`; `admin:*` toàn cục chỉ là Deny. Wildcard resource chỉ dùng bên trong các prefix/phiên bản cần thiết, không cho prefix cấu hình chứa wildcard.

Build/publication có DELETE chỉ trong `_checks/fa-m2/`; build có thêm `_checks/l2/` cho benchmark đã có. Đây là vùng thử nghiệm, công cụ chỉ xóa các key đã ghi nhận thuộc UUID của chính run. Verification không có DELETE kể cả vùng thử. Quyền đọc candidate lịch sử `candidates/final-silver/` giữ khả năng đối soát snapshot đã nghiệm thu; không cho ghi namespace lịch sử đó.

IAM giới hạn identity/action/resource. Các policy này **không enforce If-Match bằng IAM**. Phê duyệt, checksum, processing/operation fingerprint và CAS do mã vận hành kiểm tra; helper CAS không fallback sang unconditional PUT. Người có publisher credentials ngoài ứng dụng có thể sử dụng quyền PutObject trong parent cap, nên vẫn phải bảo vệ credentials và mã vận hành. Không tuyên bố IAM thay thế approval gate.

## Cấu hình và ACL

- Admin env: ngoài repository, owner Administrators, DACL chỉ Administrators/SYSTEM; runtime bình thường không đọc được. Root username/password giữ nguyên giá trị, không rotate. Docker container hiện tại không thay đổi.
- Runtime env chỉ có endpoint/bucket/prefix, đường dẫn HMAC/registry và đường dẫn/hash binding của ba file credentials. Không chứa root values. Có thể dùng `--env <external-runtime.env>` hoặc `OULAD_RUNTIME_ENV_FILE`; mặc định `.runtime.env` bị bỏ qua Git. Không tự đọc `.env` làm fallback.
- Ba file `build.env`, `publish.env`, `verify.env`: ngoài repo, owner và DACL chỉ tài khoản pipeline. Mỗi file có `S3_IDENTITY_ROLE`, access/secret tương ứng; loader kiểm vai trò, binding ID, quyền file và expiry nếu khai báo. Thiếu/sai/hết hạn dừng, không chuyển sang root hoặc default AWS credential providers.
- `S3_FORBIDDEN_ADMIN_ACCESS_KEY_SHA256` giúp từ chối administrative identity nếu bị đưa nhầm vào role file. Không cần đọc admin secret để kiểm tra này.
- `New-PrivateMinioConfig.ps1` chỉ tạo directory/file mới với ACL ngay tại thời điểm tạo; không sửa ACL của đường dẫn đã tồn tại. Yêu cầu Windows PowerShell 5.1 và phiên Administrator đã được phê duyệt. Parent phải có sẵn, không tạo đệ quy tùy ý.

Đây là ba identity MinIO, chưa phải ba Windows account/process sandbox. Cùng Windows user vẫn có thể đọc các runtime role files của mình. Người có quyền Administrator/Docker Desktop cũng có thể kiểm soát MinIO hoặc xem cấu hình container. Không coi thiết kế này là biên cô lập chống lại administrator hay máy đã bị xâm nhập.

## Chuẩn bị, bootstrap và cutover có kiểm soát

1. Ghi nhận trước thay đổi: Git/index/HEAD, 45 object key/size/ETag/SHA-256, production pointer, CSV checksums, HMAC v1/binding, registry, ACL baseline 16.976 entry. Chốt kế hoạch và rollback trước IAM writes.
2. Sau phê duyệt Administrator, tạo vùng admin/runtime mới với ACL nêu trên. Sao lưu `.env` cũ vào vùng admin; chuyển nguyên giá trị root hiện tại vào admin env, không sinh root password mới. Không sửa/restart Docker service. Không ghi secret ra argv, terminal, log hoặc Git.
3. Tạo môi trường Python admin riêng, cài `requirements-admin.txt` đã pin. Không cài admin SDK vào Silver `.venv` hoặc nâng Python/phần mềm hệ thống. SDK admin chỉ import khi bootstrap; runtime vẫn dùng boto3 hiện có. Khả năng tương thích SDK mới phải được kiểm chứng khi thực thi, không suy từ version pin.
4. Dùng `python -B -m scripts.bootstrap_minio_iam prepare --admin-env <admin.env> --admin-directory <admin-dir> --runtime-directory <runtime-dir> --approve`. Lệnh chỉ tạo credentials/plan private; chưa tạo IAM users.
5. Review SHA-256 private plan, rồi `apply --admin-env ... --admin-directory ... --plan <iam-plan.private.json> --plan-sha256 <hash> --approve`. Tạo đúng ba user mới, policy versioned. Nếu user đã tồn tại hoặc policy khác nội dung, dừng; không ghi đè/rotate. Lỗi mạng có thể để lại cấu hình IAM một phần; giữ plan/file private để đối soát, không chạy lại mù.
6. Tạo runtime env bằng action `runtime-config` với private plan đã ghim, `--runtime-directory` và `--public-env <file-chỉ-lấy-các-trường-HMAC/raw-path>`. Whitelist không sao chép root/secret vào runtime env. `prepare/apply/runtime-config/rollback` đều yêu cầu quyền và phê duyệt rõ ràng.
7. Kiểm chứng live bằng `python -B -m scripts.verify_minio_iam --env <runtime-dir/runtime.env> --output <new-evidence.json> --check-sts-expiry`. Positive/negative tests chỉ ghi `_checks/fa-m2/<uuid>/`; thử ghi production pointer bằng build identity có ETag cố ý không khớp để không thể sửa pointer ngay cả khi policy bị cấp nhầm. Kỳ vọng IAM trả 403, không coi 412 là đã chứng minh IAM deny.
8. Phép thử expiry dùng STS 900 giây của non-root verifier, không tạo user thứ tư, không đổi đồng hồ. Session đọc được trước expiry, bị server từ chối sau expiry trong khi permanent verifier vẫn đọc được. Có heartbeat mỗi tối đa 30 giây; dự kiến ít nhất 15 phút. Fixture expiry/local metadata không thay thế bằng chứng này.
9. Chỉ khi live tests đạt mới cắt sang mã/config runtime mới và loại root values khỏi `.env` cũ; giữ nguyên ACL file cũ. Không để runtime cần quyền đọc admin file. Chạy full regression trên mã đã cài, verify-published chỉ đọc và so sánh toàn bộ baseline trước/sau. Không build snapshot production, không sửa manifest để khớp fingerprint mới.

Admin/bootstrap bucket cũ: `scripts.init_storage --admin-env <external-admin.env>`; không dùng build identity để tạo bucket/policy. `scripts.minio_check` yêu cầu admin env rõ ràng; restart smoke test cần thêm `--allow-restart`, không được gọi trong FA-M2 nếu chưa phê duyệt Docker service action.

Compose sau khi di chuyển admin env: sử dụng `docker compose --env-file <external-admin.env> ...` trong phiên được phép đọc admin file. Không đưa root values trở lại `.env` runtime. Đây là hướng dẫn khởi động lần sau, không phải yêu cầu restart hiện tại.

## Runtime entry points

- `scripts.run_bronze --env <runtime.env> --workspace <private-dir>` tạo candidate Bronze; không tự cập nhật published/bronze.json. Publication Bronze mới chưa được triển khai trong bước IAM này.
- `scripts.run_silver --env <runtime.env> --workspace <private-dir> --output <acceptance.json>` gọi candidate build. `--verify-published`/`--verify-snapshot` dùng verifier identity.
- `scripts.operate_silver`: build chọn build identity; publish/rollback chọn publication identity; preflight/verify/propose chọn verifier identity. Approval/checksum/CAS và các gate đã hardening giữ nguyên.
- Benchmark L2 chỉ đọc inventory trong các prefix Bronze/Silver/lineage đã cấp; không cấp ListBucket toàn bộ để giữ một cách kiểm kê cũ. Không chạy benchmark mới trong FA-M2.

## Rollback IAM/config

Không tự động rollback. Giữ admin env/root values cũ và private plan/hash. Khi được phê duyệt riêng, action `rollback --admin-env ... --admin-directory ... --plan ... --plan-sha256 ... --approve` kiểm tra các principal thuộc plan rồi disable đúng các user đã tạo; không xóa snapshot, không đổi production pointer, không bật lại root fallback. Nếu policy/membership đã khác, dừng điều tra. Tài khoản chưa tạo được bỏ qua; credentials/plan và policy versioned được giữ để điều tra. Sau disable, runtime có thể không còn khả dụng; administrator vẫn giữ khả năng quản trị để khôi phục theo kế hoạch mới.

Không phục hồi code/config theo cách tự động đưa root credentials về runtime. Không rotate root hoặc HMAC, không sửa authoritative registry và không phục hồi bằng cách rebuild production.

## Fingerprint và giới hạn nghiệm thu

Thay đổi credential loader, CLI và IAM policy generator làm processing fingerprint hiện tại khác snapshot đã công bố. Snapshot lịch sử vẫn lưu fingerprint `2c46cbc5…87471fd`; verifier kiểm checksum/recorded lineage/key binding, không yêu cầu lịch sử giả làm output của mã mới. Candidate/approval cũ không được dùng như kết quả xử lý hiện tại; operation fingerprint cũng thay đổi. Không chỉnh manifest lịch sử. Business SQL, 244 metric và 7-table/75-column Schema Contract không thay đổi.

Root/runtime credentials, private plans, local admin environment và probe artifacts không thuộc release. Git chỉ chứa mã, policy example, dependency pins, tests và tài liệu không bí mật. Chỉ GO cho Git Release sau khi có live IAM evidence, expiry evidence, cutover/ACL/preservation và installed regression PASS; trước đó FA-M2 chưa hoàn tất.

Nguồn chính thức đã đối chiếu: [MinIO admin SDK 7.2.20](https://github.com/minio/minio-py/blob/7.2.20/minio/minioadmin.py), [MinIO server admin router tại commit đã build](https://github.com/minio/minio/blob/9e49d5e7a648f00e26f2246f4dc28e6b07f8c84a/cmd/admin-router.go). Đây là căn cứ API, không phải thay thế kiểm chứng trên server hiện tại.

SDK quản trị 7.2.20 trả `MinioAdminException` với HTTP status và JSON body. Bootstrap chỉ nhận trường hợp không tồn tại khi status 404 và mã `NoSuchUser`/`NoSuchPolicy` thuộc danh sách cho phép; lỗi xác thực, quyền, server hoặc JSON hỏng vẫn dừng. Không ghi body lỗi vào log. Khi lần apply trước dừng, phải đối soát ba user theo kế hoạch ở chế độ chỉ đọc; không chạy lại prepare hoặc tạo credentials khác để bỏ qua trạng thái cũ.


## GR1 — checkout và setup tái lập (06/12/2026)

Hướng dẫn vận hành hiện hành nằm tại README; mọi module chạy từ root checkout bằng venv được chỉ định, không cần PYTHONPATH. Runtime dùng file ngoài repo hoặc `.runtime.env`; admin/bootstrap dùng `--admin-env` riêng. Không dùng các lệnh `.env` cũ như hướng dẫn sau FA-M2. Mốc unit test trước GR1 là 287; chỉ công nhận kết quả mới theo log chạy thật.

`.gitattributes` bảo toàn bytes hiện có, không chuẩn hóa CRLF/LF hoặc đổi fingerprint. Kiểm chứng Git add/commit/clone chỉ chạy trong repository thử nghiệm. Nguồn production cũ được đóng băng thành code-only archive tại `historical/silver-2c46cbc5/`; processing identity loại trừ key binding, registry reference và trường dataset riêng tư. Verifier archive đối chiếu inventory/bytes và fingerprint; không rebuild production, không tự restore secret hoặc registry. Phân biệt fingerprint tái lập, môi trường dependency mới và snapshot tái tạo đầy đủ.
