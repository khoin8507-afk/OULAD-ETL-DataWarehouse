# HMAC Key Version Registry — M6

## Vị trí và ranh giới

Registry mặc định `C:\Users\PC\OULAD-Key-Registry\key-registry.sqlite3`, checkpoint cùng basename `.checkpoint.json`. Có thể cấu hình `HMAC_KEY_REGISTRY_FILE` ngoài Git; pipeline từ chối registry nằm trong repository. Không chứa key plaintext/hex/base64, chỉ có version, HMAC key binding theo H2, status và bằng chứng lifecycle.

Registry là SQLite với hai bảng và trigger chặn UPDATE/DELETE. BOOTSTRAP chỉ được thực hiện rõ ràng một lần; readers không tạo database. Event hash chain và checkpoint gồm registry ID, sequence, event-head SHA-256 và database-byte SHA-256 phải khớp. SQLite integrity/schema, chain, metadata và đúng một ACTIVE version đều được kiểm tra. Missing/corrupt/mismatch dừng; không tự xóa/reset/khởi tạo lại.

Dùng SQLite của thư viện chuẩn Python (không cài thêm): [read-only URI và backup API](https://docs.python.org/3.14/library/sqlite3.html). Registry backup là bản sao SQLite đã kiểm tra, không phải backup secret HMAC.

File database/checkpoint authoritative được đặt owner PC, DACL protected PC Read; thư mục mới protected PC FullControl. Backup/restore drill đặt trong các thư mục private mới; không sửa ACL key v1, .env, raw/cache/repo. Pipeline mở SQLite `mode=ro`. Management cần quyền ghi có kiểm soát; không mặc định cho worker quyền thay đổi registry.

ACL/SHA-256 không chống được quản trị viên hoặc tiến trình có quyền thay đồng thời registry, checkpoint và trust anchors. Đây là ranh giới H1 theo tài khoản PC, không phải cô lập mọi process cùng PC. Checkpoint gần nhất phải giữ độc lập với bundle backup; nếu mất trust anchor thì dừng để đối soát lịch sử/manifest, không lấy checkpoint bất kỳ từ backup làm lịch sử hiện hành.

## Quy tắc phiên bản

- Version đã đăng ký chỉ có một binding, không ghi đè. Map runtime chỉ đọc.
- Cùng version/cùng key được xác minh; version RETIRED vẫn được đọc lịch sử, nhưng không được tạo publication mới.
- Cùng version/khác key bị từ chối, kể cả phiên bản đã RETIRED.
- Rotation cần tên chưa từng dùng và key mới, không dùng lại binding đã có. Không tái kích hoạt phiên bản cũ để rollback.
- BOOTSTRAP nhập binding của mọi manifest lịch sử đã kiểm tra checksum. Không bỏ qua snapshot chỉ vì không còn là published pointer. V1 thật hiện có hai manifest, cùng binding; bằng chứng M1 đã restore thành công được pin hash để đăng ký ACTIVE.

## Rotation có kiểm soát — chưa thực hiện với khóa thật

1. Dừng worker/build mới; kiểm tra registry/checkpoint và backup hiện tại. Lập ticket/approval người vận hành, version mới và impact tới các consumer. Không sửa key v1 hoặc nhãn version cũ.
2. Tạo key mới bằng CSPRNG trong file private ngoài Git; không qua argv/chat/log. Dùng quy trình backup mã hóa M1 và restore riêng trong RAM, đối chiếu fingerprint/binding/sáu HMAC synthetic. Giữ passphrase ở nơi riêng. Receipt và verification phải đúng version/binding, file backup checksum đúng; verification SHA-256 phải được operator pin từ bằng chứng đã duyệt, không lấy tự động từ file không tin cậy.
3. Đánh giá: mọi student_key trong bốn bảng sẽ đổi khi key đổi; phải build đồng bộ bảy bảng Silver thành dataset version mới. Không join Gold hoặc snapshot khác key version bằng student_key. Giữ khóa lịch sử/backup để xác minh; không xóa snapshot cũ. Việc xây Gold/migration phải được duyệt riêng.
4. Operator được duyệt dùng Administrator để cấp PC Modify tạm cho đúng database/checkpoint, lưu SDDL nguyên bản và xác nhận không thay key/.env/raw/cache. Không mở quyền cho Users/Authenticated Users hoặc cả repository. CLI không tự nới ACL.
5. Chạy `python -B -m scripts.manage_key_registry --registry-file <external path> rotate --from-version <old> --to-version <new> --new-key-file <private path> --backup <encrypted file> --receipt <receipt> --verification <verified restore report> --verified-report-sha256 <trusted hash> --operator <ticket/account> --approve-rotation`. Không có key value trong command. API SQLite serialize transition, append event atomically; ACTIVE cũ thành RETIRED, version mới ACTIVE.
6. Trong finally khôi phục full owner/group/DACL PC Read trên database/checkpoint mới; kiểm owner PC (Administrator có thể tạo owner BA), protected/single PC ACE và hash chain. Tạo backup registry mới, lưu trusted semantic checkpoint mới độc lập. Không thay bản backup cũ. Cập nhật cấu hình worker về key file/version mới chỉ sau khi backup/restore và impact được duyệt.
7. Build/đối soát/publish Silver mới bằng key ACTIVE. Pipeline kiểm registry cả đầu, trước upload và trước pointer commit. Nếu registry đổi giữa run, pipeline dừng; không tiếp tục với reader/cache cũ.

Nếu crash sau SQLite commit nhưng trước checkpoint replace: fail-closed, không tự nhận checkpoint cũ. Operator phải đối chiếu DB/event/backup và các manifest; thực hiện recovery có kiểm soát bằng checkpoint đã được chấp nhận. Không blind rollback registry rồi dùng lại version đã mất lịch sử.

## Backup và restore registry

`python -B -m scripts.manage_key_registry --registry-file <external path> audit` chỉ in trạng thái/checkpoint, không in binding/key. `backup --destination <new private external .sqlite3>` dùng SQLite backup API, xác minh lại history và tạo database/checkpoint/receipt mới. Backup chứa operational metadata, không chứa secret key; bảo vệ bằng PC-only ACL. Không thay thế backup HMAC mã hóa M1.

`restore --backup <bundle .sqlite3> --destination <NEW private path> --trusted-checkpoint <independently retained semantic checkpoint JSON>` kiểm file hashes, SQLite schema/chain và registry ID/sequence/head với trust anchor. Backup cũ không được ghi đè lịch sử đã rotation. Không overwrite live database; thử ở đường dẫn mới, kiểm versions/bindings rồi mới lập kế hoạch thay locator riêng. Chạy lại restore trên file đã có sẽ bị từ chối.

Bootstrap M6 tạo backup ở `C:\Users\PC\OULAD-Registry-Backups`, giữ checkpoint bootstrap và restore drill trong thư mục private mới. Chỉ là DR local cùng máy/tài khoản; chưa chứng minh registry backup ngoài máy. Cần chép bundle metadata và trusted checkpoint theo quy trình độc lập, bảo vệ quyền truy cập và kiểm hash; không gửi secret vào hội thoại.

## Snapshot lịch sử và mức chứng minh

`--verify-published` vẫn kiểm quality/schema metadata đầy đủ theo contract hiện hành của snapshot, checksum và registry binding; không tự claim đã tái tính HMAC từng dòng.

`--verify-snapshot <manifest key> --manifest-sha256 <trusted checksum> --checksum-only` không đọc HMAC key, báo `NOT_PERFORMED_NO_KEY`. Khi có key file/version lịch sử, bỏ `--checksum-only`, cung cấp `--historical-key-file`/`--historical-key-version`; kết quả là `KEY_BINDING_VERIFIED_ONLY`. Cả hai chỉ xác minh historical integrity/registered binding, không tái thực thi GX/schema và không đủ để reuse như current processing. Snapshot cũ 222 metric được giữ là 222, không giả là đáp ứng 232/244 metric về sau.

Full row HMAC cần Bronze và đúng khóa lịch sử, thực hiện bằng independent schema validator M5. Audit M6 thực hiện đủ 10.894.378 dòng của snapshot đang công bố; checksum-only không được gắn nhãn full HMAC. Khóa lịch sử không có thì không thể chứng minh lại pseudonyms bằng mật mã, kể cả registry binding tồn tại.

## Lineage và compatibility

Producer `oulad-silver-v4` ghi immutable registry reference (contract/ID/version/binding/registration-event SHA-256) trong processing và lineage. Không đưa file path hoặc mutable head/status vào dataset fingerprint. Implementations của registry/CLI có trong code inventory; SQLite version nằm trong runtime. Registry restore giữ identity/history nên không đổi reference.

Producer v1/v2/v3 lịch sử không bị bổ sung metadata giả; M6 reader vẫn đối chiếu version/binding với registry mới. Không có rotation thật, không sửa Bronze/Silver, không triển khai L1/L2/Gold. Test rotation và pointer failures chỉ dùng synthetic keys, SQLite fixture và MemoryS3.
