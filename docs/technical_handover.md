# Bàn giao kỹ thuật và vận hành sau shutdown

Tài liệu này dành cho sản phẩm nghiên cứu đã nghiệm thu G0–G6 và bàn giao G7. Không tự chạy lại pipeline để mở Dashboard hoặc xác minh release. Các thao tác làm thay đổi dữ liệu, IAM, khóa hoặc tài nguyên cần phạm vi phê duyệt riêng. Không coi tag `v1.0.0-research-complete` là tuyên bố production-ready.

## 1. Điểm vào và cấu trúc bàn giao

- [README](../README.md): tổng quan và các môi trường Local đã khóa.
- [Kiến trúc thực tế](architecture.md), [ma trận yêu cầu](final_requirements_matrix.md), [số liệu và giới hạn](research_evidence.md).
- [Prefect](prefect_operations.md), [Superset/SSH tunnel](superset_operations.md), [demo và bộ lọc](demo_and_dashboard_guide.md).
- `reports/final_system/`: số liệu tổng hợp không chứa raw ID, manifest metadata, trạng thái dịch vụ, benchmark, test/release ledger và chỉ mục tài liệu.
- `reports/superset/screenshots/`: bốn ảnh thực tế G6 cuối; export chính thức tại `superset/exports/oulad-learning-analytics.zip`.
- `historical/`: producer code đã đóng băng để kiểm chứng lịch sử. Không sửa hoặc tự dùng credential fallback của mã lịch sử.

## 2. Local: cài môi trường, không tái tạo production ngầm

Clone release đã được xác minh; đối chiếu annotated tag và peeled commit với bằng chứng remote. Dùng đúng CPython 3.14.3 cho Silver/Gold/Prefect, và tách runtime Superset Python 3.10.21 trong image đã ghim. Không ghép dependency Superset vào venv ETL.

```powershell
git clone --branch v1.0.0-research-complete '<verified-repository-URL>' '<new-checkout>'
Set-Location '<new-checkout>'
git cat-file -t v1.0.0-research-complete
git rev-parse 'v1.0.0-research-complete^{}'
py -3.14 -m venv '<new-private-venv>'
& '<new-private-venv>\Scripts\python.exe' -c "import platform; assert platform.python_version() == '3.14.3'"
& '<new-private-venv>\Scripts\python.exe' -m pip install -r requirements.txt -r config/silver_dependencies.lock
& '<new-private-venv>\Scripts\python.exe' -m pip check
```

Đây là hướng dẫn cho môi trường mới, không phải yêu cầu cài lại máy đã nghiệm thu. Silver lock có 43 package; Gold lock tại `dbt/requirements.lock` có 65; Prefect Windows 106 và Linux 105 theo lock riêng; Admin 72. Hướng dẫn từng role ở `dbt/README.md` và `orchestration/README.md`. Không nâng package để sửa lỗi import mà chưa đối chiếu lock/platform marker. Các clone/venv đã nghiệm thu được ghi rõ trong ledger; G7 không dựng lại chúng.

Bảy CSV, HMAC v1, authoritative registry/trusted checkpoint, encrypted backups và mọi role credential được cấp từ bộ bàn giao private ngoài Git. Thiếu chúng thì dừng ở bước yêu cầu dữ liệu/bí mật, không sinh khóa mới hoặc seed dữ liệu giả. `.env.example` chỉ là mẫu. Không dùng `.env` cũ thay runtime được phê duyệt. File runtime/secret/cache giữ owner-only ACL; admin và pipeline role tách biệt. Không in nội dung secret hoặc đưa giá trị qua argv.

## 3. Azure: thành phần bền vững và thành phần mất khi tắt VM

VM hiện có `oulad-g5-e2e`, East Asia, Standard_D4as_v5 (4 vCPU, khoảng 15,56 GiB RAM); Data Disk 256 GiB tại `/srv/oulad-data`, ext4 `nosuid,nodev`. Docker Engine 29.1.3 giữ nguyên; Compose 5.5.1 G6 được đặt trong Docker config riêng. Không tạo thêm VM/disk hoặc đổi NSG. SSH chỉ source IP /32 đã phê duyệt, không `0.0.0.0/0`.

| Thành phần | Vị trí/phạm vi | Sau shutdown |
|---|---|---|
| MinIO objects, IAM và snapshot lịch sử | Data Disk / Docker data root | Bền vững; chỉ start container hiện có sau khi kiểm mount |
| Source export, venv role và config đã khóa | Data Disk private | Bền vững; đối chiếu checkpoint/hash trước khi dùng |
| HMAC v1 và registry phục hồi | `/run/oulad-g5-secrets` tmpfs; runtime mount `/run/recovery` | Mất khi reboot/deallocate; restore từ encrypted backup + independent trust anchor |
| Prefect Cloud profile | `prefect-home` trong private tmpfs | Mất; browser authorization lại nếu cần vận hành Prefect |
| PostgreSQL Superset metadata, web SECRET_KEY, private login | G6 Data Disk persistent directories/secrets | Bền vững; giữ nguyên, không rotate/init lại |
| Gold serving copy | `/srv/oulad-data/g6-superset/warehouse/releases/<version>/dimensions.duckdb` | Bền vững; hash/lineage + mount read-only vẫn bắt buộc |
| SSH tunnel trên PC | Localhost 18088 → private Superset IP:8088 | Phiên kết nối có thể đứt; tạo lại sau khi xác minh endpoint/host key |

Auto Shutdown cố định **02:00 UTC+7**. Không tự đổi lịch. Chừa thời gian đủ trước mọi tác vụ và lưu checkpoint khi gần hạn; không dựa vào cửa sổ PowerShell còn mở để suy rằng VM còn chạy.

## 4. Quy trình mở lại sau khi VM deallocated

1. Xem trạng thái Azure VM; operator start VM hiện có khi được phép. Không nhấn Restart để chữa timeout. Nếu IP PC đổi, đối chiếu SSH /32 và chỉ thay rule khi có phê duyệt tương ứng; không mở Internet.
2. Đăng nhập SSH bằng host key đã ghim. Kiểm Data Disk đúng UUID `e0543dc3-cb0d-426c-84ff-bce0e9589cb0`, mount ext4, dung lượng và Docker data root trước khi start container. Thiếu mount hoặc sai disk thì dừng, không khởi tạo database/volume vào OS disk.
3. Kiểm các container hiện có bằng `docker inspect`; chỉ start đúng container đang stopped cần cho công việc. Superset cần metadata PostgreSQL healthy trước web. Không pull/build, không `compose down -v`, không `superset db upgrade/init` cho lần khởi động thông thường, không tạo lại user/dataset/dashboard.
4. **Chỉ demo Dashboard:** dùng PostgreSQL/Superset hiện có, kiểm `/health`, serving SHA-256 và read-only mount, mở tunnel như hướng dẫn Superset. Không cần khôi phục HMAC/Prefect hoặc chạy ETL chỉ để xem Gold.
5. **Nếu sau này được phép dùng ETL/Prefect:** theo đúng quy trình post-boot đã nghiệm thu. Chỉ tạo lại tmpfs trống, không ghi đè RAM state còn một phần. Restore registry và HMAC từ encrypted backups hiện có tại hidden prompts; kiểm trust/hash, registry sequence 1, v1 ACTIVE, binding/fingerprint và 6/6 pseudonym cases. Không bootstrap registry hoặc tạo key thay thế.
6. Khôi phục/authorize Prefect Cloud qua browser nếu profile đã mất; không copy API key/profile vào chat hoặc command line. Kiểm đúng workspace/deployment, no schedule/no pool, giữ paused. Dựng lại private config ngoài repo với hash/binding đã kiểm; không suy rằng tmpfs restore tự tạo lại Cloud login.
7. Reconcile checkpoint/receipt, pointer/manifest/ETag và trạng thái Cloud run trước khi cân nhắc resume. Stage đã PASS được reuse sau khi verify; không chạy Full Build từ đầu khi checkpoint hợp lệ. Không tự unpause deployment hoặc start `flow.serve()` chỉ để kiểm trạng thái.

Các helper post-boot/recovery/Cloud login đã nghiệm thu được giữ trong evidence catalog private của operator. Tên helper giống nhau không đủ để tin cậy; dùng đúng package/checksum và checkpoint được bàn giao. Runtime Azure giữ helper restore trong source export đã ghim tại `/work/source/orchestration/azure/` (không phải thư mục trong Git checkout); mọi hidden passphrase phải do operator nhập. Không đưa script recovery chưa được đối chiếu lên VM.

## 5. Sao lưu, phục hồi và rollback

Danh mục bàn giao private gồm: 7 CSV với SHA-256; encrypted HMAC M1 backup + receipt; registry backup + trusted semantic checkpoint lưu độc lập; private role credentials; approved config bindings; manifests/receipts/source exports/locks; Data Disk/MinIO backup theo phạm vi; PostgreSQL metadata backup và Superset SECRET_KEY. Git không phải bản sao lưu raw data hoặc secrets.

Không ghi đè backup cũ, không để passphrase cùng ciphertext, không xuất key đang live. Restore HMAC/registry luôn vào vùng private mới/trống và đối chiếu lịch sử; restore cùng máy đã được thử, DR trên máy/VM khác chưa được chứng minh. Registry restore không được blind rollback sequence/head. Backup PostgreSQL cần auth-file/secret mount riêng và output private; không đưa mật khẩu vào lệnh. Chưa tuyên bố đã thực hiện mới một PostgreSQL full disaster-restore trong G7.

Rollback publication là hành động CAS được duyệt riêng về snapshot đã verify. Không DELETE pointer, không unconditional PUT, không overwrite immutable manifest và không reenable identity Bronze ngoại lệ đã disabled/deny-only. Lỗi timeout/CAS mơ hồ: giữ journal và đối soát read-only trước; không tự retry toàn pipeline hoặc rollback.

## 6. Trạng thái bàn giao và việc không được lặp lại

G7 read-only inventory ghi: VM running; 4 container ETL/MinIO/Superset/PostgreSQL running; MinIO/Superset HTTP health PASS; 2 Prefect deployments paused, schedules 0, work pool null, active owned runs 0, runner stopped. [Trạng thái có thời điểm đo](../reports/final_system/service_state.json) không thay cho kiểm tra trực tiếp vào ngày khác.

Không chạy lại G0–G6, không chạy Medallion/benchmark nặng, không sửa khóa/HMAC/IAM/ACL/ETL locks, không tái công bố snapshot, không recreate Dashboard production, không xóa tài nguyên/dữ liệu và không tự đổi Auto Shutdown. Bộ kiểm tra tài liệu G7 chỉ đọc evidence và relative links; không gọi Azure, Cloud, S3 hoặc DuckDB.
