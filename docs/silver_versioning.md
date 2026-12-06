# Phiên bản xử lý và lineage Silver (M4)

## Hai danh tính riêng

`processing.code_version` là SHA-256 của JSON canonical gồm checksum dependency mã/cấu hình, schema producer, domain nghiệp vụ, quality contract, dependency đã lock, runtime và các chính sách IMD/multiplicity hiện có. Không đưa đường dẫn tuyệt đối, timestamp, Git commit, trạng thái dirty, tài liệu, cache, `.env` hoặc khóa HMAC vào code version.

`dataset_version = SHA256(canonical({source_version, processing}))` còn phân biệt Bronze manifest/dataset đầu vào, prefix Silver, HMAC key version và binding hiện có. Binding là metadata kiểm tra khóa đã được H2 phê duyệt; không phải secret hoặc checksum thô của khóa.

Git nằm trong `manifest.lineage.git`, tách khỏi fingerprint. Ghi HEAD đầy đủ và clean/dirty trên toàn repository, gồm tệp chưa theo dõi; không lưu tên tệp từ Git status. Dirty vẫn được ghi trung thực. Checkout HEAD của working tree dirty không đủ để tái dựng; phải lưu phiên bản toàn bộ file thuộc processing inventory sau khi người dùng duyệt commit.

## Phạm vi phiên bản

`processing_files()` duyệt các import Python tĩnh xuất phát từ `scripts/run_silver.py`, kể cả import bên trong hàm và `__init__.py` nếu có. Bao phủ normalize, HMAC, quality, registry, versioning, profile schema/helper, Bronze helper, canonical/checksum helper và Object Storage. Thêm `requirements.txt`, registry JSON và dependency lock. Inventory ghi tên tương đối và SHA-256 bytes tệp; thay line ending cũng đổi fingerprint.

Domain dùng chính `source_domains` trong registry đã nghiệm thu M3, không còn phụ thuộc toàn bộ báo cáo khảo sát. IMD, NULL, tuần, temporal scope và multiplicity giữ nguyên. `schema_version=oulad-silver-schema-v1` nhận diện schema của producer; SHA-256 ghi cấu trúc SCHEMA/TYPES/NULLABLE/RELATIONS hiện có. Đây chưa phải contract consumer độc lập của M5.

`config/silver_dependencies.lock` khóa chính xác closure dependency bắt buộc, kể cả `packaging` mà versioning dùng. Lần xây dựng M4 ghi 43 package của Windows/CPython 3.14.3. Builder đối chiếu lock, direct requirements và môi trường thực tế; sai khác dừng, không tự cài/nâng cấp. Python implementation/version, OS và architecture cũng được fingerprint. Lock không chứa mật khẩu, URL riêng hoặc đường dẫn máy.

## Manifest và reuse

Producer mới dùng `oulad-silver-v2`, fingerprint contract `oulad-processing-v1` và lineage contract `oulad-silver-lineage-v1`. Manifest ghi Bronze source/dataset version, manifest key/checksum, processing code version, Git, quality/schema version, HMAC version/binding và dependency versions. Các trường lineage phải khớp processing/input; thiếu hoặc mâu thuẫn bị từ chối. Bronze manifest được đọc lại từ object đã ghi nhận và kiểm tra SHA-256 cùng source/dataset identity.

Dataset version chỉ khớp khi processing spec và đầu vào khớp. Snapshot khác fingerprint không được báo là kết quả của phiên bản hiện tại. Giữa đầu/cuối build, nếu dependency mã/cấu hình thay đổi thì chặn trước upload và công bố. Khi reuse hợp lệ, giữ Git provenance của lần tạo snapshot; Git của lần chạy hiện tại được ghi riêng trong run report.

Snapshot `oulad-silver-v1` được kiểm tra theo metadata và quality contract lịch sử, không thêm lineage giả. `--verify-published` chỉ xác minh snapshot đã công bố, không khẳng định snapshot đó được tạo bằng mã hiện đang checkout. Không thể truy hồi checksum những helper mà manifest lịch sử chưa từng ghi; M4 không phục hồi được provenance đã thiếu.

## Tái dựng sau khi mã được duyệt lưu Git

1. Checkout commit đã lưu đủ inventory; đối chiếu SHA-256 từng tệp với manifest thay vì chỉ dựa vào HEAD. Không dùng commit hiện tại nếu các module còn untracked/dirty.
2. Dùng runtime được ghi trong manifest. Trong venv mới, cài `python -m pip install -r requirements.txt -r config/silver_dependencies.lock`, rồi `python -m pip check`. M4 không tự thực thi cài dependency. Lock hiện dùng exact versions, chưa có hash wheel/sdist; cần repository package còn khả dụng. Đây chưa phải artifact wheel offline.
3. Cung cấp MinIO configuration và HMAC key v1 đã kiểm chứng qua cơ chế secret hiện có, ngoài Git, đúng ACL H1. Không lấy secret từ manifest và không đổi khóa để tái dựng.
4. Xác minh snapshot hiện hành bằng `python -B -m scripts.run_silver --verify-published`. Chỉ chạy build thật khi được cho phép tạo dataset version mới.
5. Chạy `python -B -m unittest discover -s tests -v`. Lưu manifest, code inventory và log aggregate; không lưu ID thô hay secret vào Git.

Giới hạn M4: import closure hiện tại là tĩnh, không có loader local động. Nếu bổ sung dynamic import, plugin, tài nguyên ngoài registry hoặc dependency extras mới thì phải mở rộng inventory/lock và kiểm thử trước khi sử dụng. Không sửa code trong lúc chạy pipeline; kiểm tra hai đầu phát hiện thay đổi cuối cùng, không phải cơ chế chống sửa rồi hoàn nguyên giữa chừng của tiến trình cùng tài khoản PC. M4 không triển khai M5/M6 hoặc Gold.

## Bổ sung M5 — consumer schema contract

Producer mới là `oulad-silver-v3`, tiếp tục canonical fingerprint algorithm `oulad-processing-v1`. `schema_definition` chứa contract độc lập `oulad-silver-schema-v2` thay cho producer schema identity M4. `schema_sha256` là canonical hash của contract; `schema_contract_sha256` là checksum bytes của tệp JSON và phải khớp code inventory/lineage. Inventory hiện gồm 16 tệp, thêm validator và JSON contract; phiên bản dependency không thay đổi. Không lấy schema kỳ vọng từ TYPES/SQL đang được kiểm tra.

`quality.schema_validation` phải đủ 7 bảng, 165 phép kiểm tra hợp đồng ở chế độ full HMAC, đúng version/hash, rows/nulls nhất quán với manifest và không có ERROR khác 0. Thiếu report hoặc chỉ kiểm tra format HMAC thì không được công bố. GX/Metric Registry 244 metric vẫn giữ riêng, không coi 165 phép schema là GX expectations.

Đọc lịch sử `oulad-silver-v1` và `oulad-silver-v2` giữ metadata cũ và producer schema version cũ; không bắt chúng khai báo M5 khi chưa từng làm vậy. Kiểm toán dữ liệu lịch sử bằng contract M5 là phép kiểm tra tương thích bổ sung ở ngoài manifest. Contract mới bị khóa bằng canonical fingerprint cho version hiện tại: đổi semantics phải có version, validation support và migration được duyệt; không sửa JSON chỉ để PASS.

DuckDB 1.5.4 đã đọc các kiểu INTEGER/BIGINT/BOOLEAN/VARCHAR/DECIMAL đúng contract. Dùng các kiểu native này làm đầu vào dbt/Gold dự kiến; Parquet không tự cưỡng chế PK/FK/not-null. Chưa cài/chạy dbt, không chứng nhận integration adapter. Chạy full suite và read-only audit trước khi đổi contract.

## M6 — key version registry

Producer mới `oulad-silver-v4` yêu cầu registry ngoài Git. Processing/lineage ghi immutable reference: registry contract/ID, key version/binding, registration event SHA-256. Không ghi đường dẫn registry hoặc mutable current head vào dataset identity. Registry status được kiểm tra lại trước upload và publish. SQLite library version bổ sung trong runtime; các Python dependency packages giữ nguyên.

Reader M6 luôn kiểm tra version/binding với registry, cả khi đọc producer lịch sử v1/v2/v3. Pipeline không tự tạo/reset registry. Xem [runbook lifecycle](key_registry.md). Registry data/backup/checkpoint không đưa vào code inventory; implementation và management CLI có trong fingerprint.

`--verify-published` vẫn chạy gate metadata đầy đủ, kiểm checksum và key binding, không tự tái tính HMAC mỗi dòng. `--verify-snapshot <manifest key> --manifest-sha256 <trusted sha> --checksum-only` không đọc HMAC key và báo `NOT_PERFORMED_NO_KEY`. Khi cung cấp khóa lịch sử, chỉ báo `KEY_BINDING_VERIFIED_ONLY`. Cả hai chế độ historical chỉ xác minh integrity/registered lineage, không tái chứng nhận GX/schema, không được reuse như current processing. Điều này giữ nguyên snapshot cũ 222 metric mà không giả vờ nó đáp ứng contract 232/244 về sau. Full row HMAC được kiểm riêng bằng independent schema validator trên snapshot hiện hành.


## L2 — Instrumentation và thực nghiệm hiệu năng

- `src/transform/performance.py` nằm trong closure AST/fingerprint M4; chỉ dùng thư viện chuẩn. Không thêm dependency hệ thống, không đổi SQL, nghiệp vụ, HMAC hoặc quality/schema contract. Runner benchmark có checksum riêng trong kết quả để tái lập kế hoạch đo; runner không tác động dataset identity của ETL.
- Dùng `time.perf_counter` cho elapsed time, `time.process_time` cho CPU root. Tổng `performance.elapsed_seconds` bắt đầu sau preflight secret/registry và kết thúc sau đóng DuckDB; không gồm tuần tự hóa/report telemetry upload. `benchmark.worker_wall_seconds` bao phủ lời gọi pipeline tới khi trả về (gồm report/telemetry), không gồm khởi động interpreter/import. Hai giá trị có phạm vi khác nhau.
- Phase có `seconds` inclusive, `exclusive_seconds` loại bỏ phase con, `calls`; không cộng các thời gian inclusive lồng nhau. GX decorator đo mọi lần GX thực sự chạy, gồm tái kiểm định manifest trong integrity/publication. Phần chưa gắn phase được báo `unattributed_seconds`.
- `normalize_view_definition`/`silver_view_definition` đo DDL tạo view, không đại diện toàn bộ CPU chuẩn hóa. DuckDB thực thi lazy: normalize/cast, join HMAC, flag, sort và nén Parquet cùng chạy trong COPY và các query kiểm định. Báo `parquet_materialization_combined_transform`, `quality_typed_normalize_execution`, `output_validation_combined_transform`; không suy diễn riêng chi phí chuẩn hóa mỗi dòng.
- `pseudonymization_identity_materialization` đo xây identity map và HMAC distinct ID; join map trên từng dòng nằm trong COPY/validation. `download_checksum_readback` gồm truyền dữ liệu và SHA-256/size check. `upload_readback_validation` còn chứa query đối soát sau download; dùng thời gian con để phân biệt.
- RSS/PrivateUsage lấy Windows API cho Python và các tiến trình con quan sát được, mặc định sample 0,1 giây. DuckDB chạy threads trong Python. `root_lifetime_peak_rss_bytes` là peak working set toàn đời tiến trình Windows, không reset ở đầu ETL; benchmark dùng interpreter mới cho mỗi lượt. Peak tổng tree là max của tổng RSS quan sát cùng thời điểm, không cộng peak riêng lẻ. RSS sampling có thể bỏ lỡ đỉnh ngắn; child sống ngắn có thể không được quan sát. Root CPU tổng đo trực tiếp, child CPU là phần quan sát được.
- CPU % one-core có thể vượt 100 khi nhiều threads; machine % chia số logical CPU Windows. Docker stats được lấy từ coordinator riêng, chỉ cho container MinIO dự án, nhịp stream khoảng một giây; báo AVAILABLE/UNAVAILABLE rõ ràng. Không cộng RAM MinIO với Python để gọi là RAM toàn máy, không tuyên bố đo tổng WSL2. Không thay Docker limits.
- Input/output bytes là dung lượng Parquet logic trong manifest; throughput là tổng dòng / elapsed toàn pipeline, không phải tốc độ mạng thuần. Verify-published throughput là tốc độ kiểm chứng checksum, không phải tốc độ xây Silver; không tái tính HMAC từng dòng ở verify-only.
- Mỗi trial full dùng prefix Silver, metadata/pointer và cache mới trong namespace L2; rerun dùng cùng prefix/cache/snapshot, vẫn download lại input, thực thi quality/schema và kiểm định reuse. Snapshot keys/ETag phải giữ nguyên, chỉ per-run quality report được thêm. OS cache không xóa, không gắn nhãn cold. Ba full/rerun 1-thread báo min/median/max; 2-thread chỉ một cặp thăm dò, không đủ suy luận thống kê hoặc tự chọn cấu hình tối ưu.
- Source CSV/Bronze/Silver production, hai published pointers, key v1 và registry được đối soát trước/sau. PC-only workspace ngoài repo giữ cache có khả năng liên kết ID; installer chỉ dọn cache mới do L2 tạo sau nghiệm thu, giữ report/log riêng tư. S3 chỉ dọn tập key đã ghi nhận trong UUID L2; nếu lỗi dừng và giữ bằng chứng, không quét/xóa prefix production.

Mọi số liệu benchmark phải kèm checksum runner, processing code version, dependency/runtime versions, loại run, threads, sample interval và môi trường. Snapshot production lịch sử tiếp tục được xác minh như đã ghi; L2 không ghi lại manifest hoặc tạo production snapshot mới.


## GR1 — checkout và setup tái lập (06/12/2026)

Hướng dẫn vận hành hiện hành nằm tại README; mọi module chạy từ root checkout bằng venv được chỉ định, không cần PYTHONPATH. Runtime dùng file ngoài repo hoặc `.runtime.env`; admin/bootstrap dùng `--admin-env` riêng. Không dùng các lệnh `.env` cũ như hướng dẫn sau FA-M2. Mốc unit test trước GR1 là 287; chỉ công nhận kết quả mới theo log chạy thật.

`.gitattributes` bảo toàn bytes hiện có, không chuẩn hóa CRLF/LF hoặc đổi fingerprint. Kiểm chứng Git add/commit/clone chỉ chạy trong repository thử nghiệm. Nguồn production cũ được đóng băng thành code-only archive tại `historical/silver-2c46cbc5/`; processing identity loại trừ key binding, registry reference và trường dataset riêng tư. Verifier archive đối chiếu inventory/bytes và fingerprint; không rebuild production, không tự restore secret hoặc registry. Phân biệt fingerprint tái lập, môi trường dependency mới và snapshot tái tạo đầy đủ.
