# Final System Acceptance — OULAD research product

**Kết luận chức năng trong phạm vi nghiên cứu: PASS.** G0–G6 đã được nghiệm thu; G7 đối chiếu sản phẩm, tổng hợp bằng chứng và bàn giao. Chỉ xác nhận trạng thái cuối **G7_COMPLETE / TECHNICAL_PROJECT_COMPLETE** khi final native checkpoint ghi commit/tag annotated `v1.0.0-research-complete` đã verify trên remote, working tree sạch và ACL/preservation PASS. Không tuyên bố production-ready.

## Mục tiêu và sản phẩm

[Ma trận 10 mục tiêu](docs/final_requirements_matrix.md) nối yêu cầu → mã/tài liệu → bằng chứng → kết quả → giới hạn. Sản phẩm thực tế gồm 7 CSV/10.900.970 bản ghi, Medallion trên MinIO/Parquet, chất lượng GX/Metric Registry/Schema Contract/dbt, HMAC/IAM/ACL/registry, Star Schema/Data Marts/7 KPI, manifest/SHA-256/lineage/CAS/idempotency/rollback contract, Prefect Cloud/Azure Linux và Superset 2 Dataset/11 Chart/4 bộ lọc.

Bronze/Silver 7 bảng bảo toàn số dòng. Gold 14 models gồm 4 staging, 4 dimensions, 2 facts, 2 marts, 2 KPI views; source activity 10.655.280 dòng, fact_activity_daily 8.459.320 và fact_enrollment 32.593. Click Fact 39.605.099, eligible KPI 37.342.849; 22 offerings, 817 engagement và 8.613 resource rows. HMAC đối soát 10.894.378 dòng, mismatch 0; 28.785 keys distinct. KPI so baseline độc lập khác biệt 0, absolute tolerance 1e-9. Không cộng distinct students hoặc AVG rates qua grain.

Manifest metadata G7 xác nhận Bronze Parquet 33.909.135 B, Silver 41.042.079 B, Gold 14 Parquet 142.688.604 B; Gold serving DuckDB 460.861.440 B, read-only. Không cộng row counts giữa các Gold models chồng lặp hoặc gọi Parquet+DuckDB là dung lượng nghiệp vụ không trùng. [Số liệu máy đọc](reports/final_system/research_metrics.json), [manifest inventory](reports/final_system/manifest_inventory.json).

## Bằng chứng thực nghiệm và kiểm thử

[Research evidence](docs/research_evidence.md) và [benchmark JSON](reports/final_system/benchmark.json) tách Local/Azure, full/reuse/verify, cache, n và scope. Local Silver 1-thread full n=3 median 87,138801 s; Local Gold full n=3 median 1.112,193317 s. Azure Silver processing 105,092 s; Gold Cloud flow 17m54s/host segment 1.100,012 s là hai scope khác. Hai Prefect verification-only Cloud runs Completed trong 13,103905/9,177345 s; receipts/pointers không đổi. Không cộng các segment thành continuous E2E wall time hoặc suy speedup giữa môi trường.

G6.3 có 45 checks đã nghiệm thu; G6.4 thêm 21 operational assertions, 33 API queries p50/p95 0,283/0,354 s và tải nhẹ 12/12 requests, concurrency ≤2, p95 0,416 s. Metadata cách ly import/bootstrapping hai lần giữ inventory/IDs; Superset-only restart bảo toàn cấu hình. Đây không phải stress test hoặc SLA.

Release clone ledger: Silver 294 fixtures/10 CLI; Gold 130 fixtures/110 dbt IDs riêng; Prefect 189 selected fixtures/13 CLI; Superset 5 G6 fixtures/1 CLI. Không cộng thành số test độc lập toàn dự án. Các suite kế thừa được ghi rõ trong [ledger](reports/final_system/test_release_ledger.json). G7 chỉ chạy validator mới cho evidence/documents/links/locks và kiểm release; không chạy lại heavy suites hoặc Full Build.

## Bàn giao và trạng thái vận hành

[HANDOVER.md](HANDOVER.md), [runbook Local/Azure/recovery](docs/technical_handover.md), [Prefect](docs/prefect_operations.md), [Superset tunnel](docs/superset_operations.md), [Dashboard/demo](docs/demo_and_dashboard_guide.md), [nội dung Word Chương 2/3/Kết luận](docs/word_report_handover.md). Không trực tiếp chỉnh sửa file Word.

G7 read-only capture: VM running, Data Disk free 229.461 GiB; MinIO/Superset healthy và 4 container hiện có running; cả hai Prefect deployments paused, schedules 0, work pool null, active owned runs 0, runner stopped. Pointers/manifest identities và Local bảo toàn. Không thay đổi resource, IAM/HMAC/NSG/ACL, dependency ETL, Dashboard hoặc Auto Shutdown. 02:00 UTC+7 vẫn giữ; key/registry/profile tmpfs cần restore an toàn sau reboot, không tạo mới bí mật. [Service state có thời điểm đo](reports/final_system/service_state.json).

Ảnh thực tế ở [reports/superset/screenshots](reports/superset/screenshots/) và clean export ở [superset/exports/oulad-learning-analytics.zip](superset/exports/oulad-learning-analytics.zip). Bộ dữ liệu bàn giao chỉ chứa aggregate/metadata, không raw ID, API key, HMAC key hay private credentials. Các release trước và frozen producers được giữ nguyên; G7 không chứng nhận lại snapshot bằng processing fingerprint mới.

## Giới hạn còn tồn tại

- Warm/uncontrolled caches; sampled peaks có thể bỏ lỡ đỉnh ngắn. Cgroup gồm page cache và không phải RSS; anonymous memory không phải summed RSS.
- Chưa có continuous CSV-to-publication wall time/whole-pipeline peak disk. G5.5 là chuỗi lineage qua checkpoint nhiều Cloud run, không một flow liên tục duy nhất.
- Cost Azure thực tế chưa thu thập do HTTP429; không bằng 0; 20–25 USD chỉ là mục tiêu kế hoạch. G7 không gửi truy vấn cost bổ sung và thiếu cost không chặn nghiệm thu kỹ thuật.
- DR khác máy/VM, full PostgreSQL disaster-restore mới, viewer-role design, browser matrix, cold-cache/stress/capacity SLA chưa được chứng minh. Unknown retired secrets không được chứng minh tuyệt đối vắng mặt chỉ bởi scanner.
- Clear All có trạng thái chuyển tiếp; chọn filters rõ ràng và Apply trước khi diễn giải số liệu. Phạm vi resource chỉ tác động chart phù hợp, tỷ trọng giữ mẫu số đúng grain.

Các giới hạn đã công bố không bị che bằng số 0 hoặc PASS giả. Không có chức năng mới/hardening ngoài phạm vi G7; không xóa tài nguyên hoặc dữ liệu. Khi release gates PASS, dừng ở **G7_COMPLETE**, chuyển sang nghiệm thu người dùng và cập nhật báo cáo từ bộ minh chứng; không khởi động giai đoạn kỹ thuật mới tự động.
