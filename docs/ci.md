# CI tổng hợp — R1.3

Workflow `.github/workflows/ci.yml` chạy khi push `main` hoặc tạo/cập nhật Pull Request vào `main`. Runner `ubuntu-24.04`, CPython **3.14.3**; giữ nguyên `dbt/requirements.lock`: dbt-core **1.12.8**, dbt-duckdb **1.11.1**, DuckDB **1.5.4**. CI tạo **venv Gold riêng** trước khi cài lock (không dùng Python toàn cục); Actions Node 24 ghim commit SHA; `contents: read`, timeout 15 phút, không tiếp tục khi test lỗi. CI không cần repository secrets, Azure, Docker, MinIO hoặc Prefect Cloud.

## Những gì thực sự chạy

1. Cài Gold lock và `pip check` trong runner mới.
2. Chạy `unittest discover -s tests/gold`: fixture tổng hợp hiện có, gồm các kiểm tra arithmetic, NULL, temporal grain, integrity và historical source.
3. `scripts.ci_dbt` tái sử dụng `FactTests`/`DimensionTests`, bổ sung các cột metadata Silver pass-through rồi xuất bốn Parquet nhỏ vào thư mục mới. Student keys là chuỗi giả từ fixture, không HMAC thật và không raw student ID.
4. Chạy **`dbt run`** trên 14 model hiện có, sau đó **`dbt test`**. Không chỉ parse, không đổi model/test SQL hoặc Quality Gate.
5. Kiểm cả 14 model thành công; validator `validate_required_tests(..., 'warehouse')` có sẵn yêu cầu đúng 110 test ID, trạng thái PASS và definition/macro tương ứng registry đã khóa. Không học tập test kỳ vọng từ chính run đang kiểm.

Phạm vi CI: hồi quy SQL/contract trên fixture nhỏ. **110 dbt test trong CI không thay thế 110 test trên OULAD thật đã nghiệm thu G4/G5**, không chứng nhận lại số dòng/click thực, HMAC binding, S3 IAM/CAS, Cloud flow, Linux publication hoặc tải/hiệu năng. Test count trùng được ghi theo từng scope, không cộng thành tổng độc lập.

## Chạy từ checkout sạch

Tạo venv Gold riêng bằng CPython 3.14.3, cài `dbt/requirements.lock`, `pip check`, rồi từ root:

```powershell
python -B -m unittest discover -s tests/gold -v
python -B -m scripts.ci_dbt --work '<new-synthetic-directory>'
```

`--work` phải chưa tồn tại. Dữ liệu/database/profile/target/log được tạo trong đó; không dùng runtime production. Helper loại các biến môi trường endpoint/credentials trước khi gọi dbt. CI lưu summary, kết quả dbt và log tổng hợp 7 ngày; không upload snapshot hoặc file xác thực. Cần kết nối Internet để tải package theo lock; lock hiện tại chưa có wheel hashes/offline wheelhouse.

Tài liệu chính thức: [GitHub Python CI](https://docs.github.com/en/actions/tutorials/build-and-test-code/python), [dbt test](https://docs.getdbt.com/reference/commands/test).

## Sửa thiết lập từ lần CI đầu tiên

Lần đầu trên Ubuntu phát hiện hai vấn đề test setup, không phải lý do nới production gate:

- Archive Gold đã nghiệm thu ghi `CPython 3.14.3 / Windows / AMD64`. `processing_identity` bao gồm system/machine, nên verifier phải từ chối khi tính bằng Linux/x86_64. Test historical nay kiểm đúng hợp đồng: runtime trùng thì phải đạt fingerprint gốc; runtime khác thì phải nhận đúng lỗi runtime mismatch. Thêm archive **synthetic mới trong thư mục tạm** với runtime hiện tại để kiểm đường verify thành công. Không sửa bytes/manifest/archive historical, không mock platform hay bỏ fingerprint validation. Test corruption/wrong trusted fingerprint giữ nguyên.
- `actions/setup-python` cung cấp interpreter toàn cục, còn Gold yêu cầu venv riêng. CI nay tạo venv trước cài lock, để test lỗi cấu hình thật sự tới `load_config` và kiểm báo cáo lỗi đã sanitize, thay vì bị dedicated-venv gate chặn sớm.

Suite có 131 test được discover sau khi thêm fixture hiện tại. Trên Linux, hai test tạo Windows ACL giữ `skipTest` theo guard nền tảng có sẵn; không báo chúng PASS trên Linux. Không loại test bị lỗi khỏi suite. 110 dbt SQL test phải thực thi đủ. G5 đã có Linux lineage/fingerprint riêng; không dùng fingerprint Windows để chứng nhận Linux hoặc ngược lại. Các thay đổi test làm thay đổi processing-code identity cho lần build tương lai; R1 không rebuild hay sửa snapshot đã nghiệm thu.
