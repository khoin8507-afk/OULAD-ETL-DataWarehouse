# R1.5 — Kiểm kê ZIP đang được Git theo dõi

Baseline: `26b5bba368a5bb2594894cc9d2bd667a83536372`, `ban-nop-1` / `v1.0.0-research-complete`. Kiểm kê theo `git ls-files`, đọc ZIP central directory và đối chiếu các tham chiếu trong source/docs/tests; không giải nén thực thi archive, không chạy lại pipeline.

| ZIP | Bytes | Members / bytes giải nén | Nội dung và mục đích | Đề xuất |
|---|---:|---:|---|---|
| `historical/gold-671b060f/source.zip` | 189909 | 71 / 908871 | Frozen accepted Gold producer; fingerprint reconstruction | Giữ nguyên |
| `historical/silver-2c46cbc5/source.zip` | 69397 | 21 / 331627 | Frozen Silver source plus processing identity specification | Giữ nguyên |
| `superset/exports/oulad-learning-analytics.zip` | 61603 | 16 / 57875 | Official Superset export for isolated reproduction | Giữ nguyên |

Tổng **320.909 bytes (~313,4 KiB)**. Silver có 20 source asset + 1 processing-identity specification; Gold có 71 source/config/dbt asset; Superset gồm metadata và YAML database/dataset/chart/dashboard, không phải PostgreSQL dump hay Gold data. Chúng là asset tái lập, không phải raw OULAD hoặc runtime secret. Danh sách đầy đủ member/size/SHA-256 và references ở [zip_inventory.json](../reports/repository_review/zip_inventory.json).

## Tham chiếu và tác động

- `historical/gold-671b060f/source.zip`: `README.md`, `docs/architecture.md`, `tests/gold/test_historical_gold.py`. Công cụ/test liên quan: `scripts/verify_historical_gold_source.py`.
- `historical/silver-2c46cbc5/source.zip`: `README.md`, `docs/architecture.md`, `docs/minio_iam.md`, `docs/silver_versioning.md`, `tests/test_release_reproducibility.py`. Công cụ/test liên quan: `scripts/verify_historical_source.py`.
- `superset/exports/oulad-learning-analytics.zip`: `FINAL_SYSTEM_ACCEPTANCE.md`, `docs/technical_handover.md`, `reports/final_system/evidence_index.json`, `tests/superset/test_dashboard.py`. Công cụ/test liên quan: `tests/superset/test_dashboard.py`.

Tên `source.zip` được một số test ghép từ `BASE`; vì vậy không chỉ tìm nguyên đường dẫn tuyệt đối. Các manifest historical ghim SHA/inventory; `reports/final_system/evidence_index.json` ghim export Superset. Xóa/move ngay sẽ làm hỏng test/checksum hoặc khiến checkout mới thiếu vật liệu tái lập.

## Phương án đề xuất, cần phê duyệt nếu thay đổi lưu trữ

**Đề xuất hiện tại: giữ cả ba ZIP trong Git.** Kích thước nhỏ, nội dung có mục đích tái lập rõ ràng. R1.5 hoàn tất kiểm kê; không có file nào bị chuyển/xóa và không sửa bằng chứng nghiệm thu.

Nếu nhóm/giảng viên vẫn muốn đưa archive ra ngoài repo: cần phê duyệt trước danh sách chính xác, nơi lưu bền vững có version/URL, SHA-256, quyền truy cập và cách tải xác minh cho checkout/CI; cập nhật các test/docs tham chiếu trong PR riêng. GitHub Release assets hoặc kho archive có version là lựa chọn có thể xem xét, chưa thực hiện. Không dùng URL tạm hết hạn, không rewrite lịch sử hoặc sửa tag `ban-nop-1` để giảm dung lượng.
