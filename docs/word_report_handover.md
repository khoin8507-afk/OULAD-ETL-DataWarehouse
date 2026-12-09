# Bộ nội dung bàn giao cho báo cáo Word Điện toán đám mây

Không chỉnh sửa file Word trong nhiệm vụ này. Tài liệu này cùng `reports/final_system/*.json` và ảnh thực tế cung cấp nội dung để người viết cập nhật Chương 2, Chương 3 và Kết luận. Giữ đơn vị, phạm vi đo, số mẫu và giới hạn khi chép sang Word; không chỉ chép số lớn mà bỏ chú thích.

## Chương 2 — Thiết kế và hiện thực hệ thống

**Đoạn mô tả có thể sử dụng:** Hệ thống tổ chức dữ liệu OULAD theo kiến trúc Medallion Bronze–Silver–Gold. Bảy CSV được chuyển sang Parquet trên MinIO, giữ thông tin nguồn và multiplicity. Silver chuẩn hóa theo hợp đồng dữ liệu, giả danh hóa khóa sinh viên bằng HMAC-SHA-256 và kiểm soát chất lượng bằng Metric Registry, Schema Contract và Great Expectations. Gold dùng DuckDB/dbt để hiện thực Star Schema, Data Marts và KPI tuần. Prefect Cloud điều phối các runtime riêng đã khóa trên môi trường Local và Azure Linux. Superset đọc bản sao Gold DuckDB bất biến đã xác minh, không truy cập tệp đang được pipeline ghi.

**Sơ đồ thực tế để vẽ lại trong báo cáo:**

```mermaid
flowchart LR
    CSV[7 CSV OULAD] --> B[Bronze Parquet / MinIO]
    B --> S[Silver / HMAC + Registry + Schema + GX]
    S --> G[Gold / Star Schema + dbt tests + KPI]
    P[Prefect Cloud + guarded flow.serve] -. điều phối runtime riêng .-> B
    P -.-> S
    P -.-> G
    G --> V[Approval + immutable manifest + CAS pointer + verify]
    V --> RO[Gold serving copy / SHA-256 / read-only mount]
    RO --> UI[Superset Learning Analytics]
    PG[PostgreSQL metadata bền vững] --- UI
    SSH[PC / localhost SSH tunnel] --> UI
```

Superset/PostgreSQL ở internal network riêng; MinIO/ETL không chung network G6. Không mở Superset Internet, không Work Pool/Serverless/schedule tự động. HMAC/registry/Prefect profile được bảo vệ ngoài Git; các phần tmpfs mất sau VM reboot phải khôi phục theo quy trình đã nghiệm thu.

| Thành phần | Phiên bản/phạm vi đã nghiệm thu |
|---|---|
| ETL | CPython 3.14.3; lock Silver 43, Gold 65, Admin 72 |
| Prefect | Runtime riêng; Windows 106 / Linux 105 packages; flow.serve() Hobby |
| Gold engine | DuckDB 1.5.4, 14 dbt models, 110 dbt test IDs |
| Superset | 6.1.0, Python 3.10.21, SQLAlchemy 1.4.54, duckdb-engine 0.17.0 |
| Metadata | PostgreSQL 16.16; Data Disk persistent |
| Azure G6 Docker | Engine 29.1.3, scoped Compose 5.5.1; dùng VM/Data Disk hiện có |

Không mô tả Python 3.14.3 là Python của Superset. Không gọi MinIO hoặc DuckDB là dịch vụ cloud database trả phí. Image digests và runtime inventory nằm trong `superset/deployment/`; môi trường cục bộ Docker/WSL có phiên bản/giới hạn khác Azure.

Hợp đồng 7 KPI và phạm vi bộ lọc: sao chép bảng từ [hướng dẫn Dashboard](demo_and_dashboard_guide.md). Nhấn mạnh offering/week grain, mẫu số 0 NULL, không SUM distinct student counts hoặc AVG tỷ lệ qua các grain. Tuần tương đối không được tự đổi thành ngày lịch. Giả danh hóa không có nghĩa dữ liệu vô danh tuyệt đối.

## Chương 3 — Thực nghiệm và đánh giá

**Bảng quy mô:** dùng [research_evidence.md](research_evidence.md), gồm số dòng/byte của 7 bảng Bronze/Silver và 14 Gold models. Tổng đầu vào là 10.900.970 bản ghi; không dùng con số này làm số người học. Gold không có tổng row count nghiệp vụ cho tất cả model vì staging/fact/mart/view chồng lặp.

| Kết quả chính | Giá trị đã kiểm chứng |
|---|---:|
| CSV / checksum | 7 / 7 khớp |
| Tổng click Fact | 39.605.099 |
| Click đủ điều kiện KPI | 37.342.849 |
| Student keys distinct | 28.785 |
| HMAC rows / mismatch | 10.894.378 / 0 |
| fact_activity_daily / fact_enrollment | 8.459.320 / 32.593 |
| Engagement / Resource rows | 817 / 8.613 |
| Đợt mở học phần | 22 |
| KPI independent comparison | Differences 0; absolute tolerance 1e-9 |
| Superset | 2 Dataset / 11 Chart / 4 filters / 7 KPI |

Giải thích chênh lệch 2.262.250 click giữa Fact và phạm vi KPI bằng ba nhóm đã kiểm: trước khóa 2.147.947, từ ngày hủy 112.565, chưa biết ngày đăng ký 1.738. Không ghi đây là dữ liệu bị mất do ETL. Fact bảo toàn 10.655.280 source activity rows khi tổng hợp đúng grain.

**Bảng benchmark:** dùng từng dòng scope trong [research_evidence.md](research_evidence.md) và JSON nguồn. Trình bày Local Silver n=3 ở 1 thread, n=1 ở 2 thread; Local Gold n=3; Azure Silver/Gold segment; hai Cloud Reuse-only; 33 API queries và tải nhẹ 12 requests. Không cộng các segment thành full E2E wall time; không suy speedup Local/Azure từ các scope/hardware/cache khác nhau. Phân biệt observed RSS với cgroup/anonymous memory và giới hạn lấy mẫu.

Số liệu thực đo API p50/p95 0,283/0,354 s và light-load p95 0,416 s không phải SLA. UI 5,652/6,268 s là observation upper bound có automation, không phải browser render p95. Actual Azure cost chưa lấy được do HTTP429; mục tiêu 20–25 USD chỉ là kế hoạch, không phải actual spend. Dùng “chưa thu thập được”, không ghi 0 USD.

**Kiểm thử:** dùng [test/release ledger](../reports/final_system/test_release_ledger.json). Silver clone 294 fixtures; Gold clone 130 fixtures và 110 dbt IDs riêng; Prefect clone 189 = 130 Gold + 59 orchestration; Superset clone 5 G6 boundary tests. Các suite kế thừa/chạy lại không được cộng thành một tổng “test độc lập toàn đề tài”. 45 checks G6.3 và 21 operational assertions G6.4 không được đánh đồng với unit-test IDs.

**Ảnh và chú thích đề xuất:**

| File ảnh đã có trong repository | Chú thích cho Word |
|---|---|
| `reports/superset/screenshots/01-final-overview.jpg` | Dashboard thực tế: default AAA/2013J/tuần 1, Total Clicks/Active/Rate |
| `reports/superset/screenshots/02-final-trend-participation.jpg` | Xu hướng tuần tương đối và Active/Inactive tại offering/week |
| `reports/superset/screenshots/03-final-intensity-resources.jpg` | Cường độ hoạt động và phân bố resource clicks/share |
| `reports/superset/screenshots/04-final-multi-grain.jpg` | Chọn nhiều học phần/tuần: C vẫn cộng dồn, thẻ không cộng dồn NULL và hướng dẫn scope |

Ảnh là capture thực tế 1920×1040, Edge 75% zoom. Không gắn nhãn “real-time benchmark” hoặc “production system”. Bằng chứng Cloud run và release IDs nằm trong public acceptance reports; nếu chụp bổ sung UI Cloud phải che token/credentials và không mở raw student IDs. Bộ này không thực hiện chụp mới hoặc chạy thêm flow.

Phần xử lý sự cố có thể dùng bảng trong research_evidence: disk gate, SSH /32, tmpfs recovery, Linux provenance/transport, guarded serve, OS Git prerequisite, auxiliary quality publication, Python profile Superset, private HTTP tunnel. Mô tả gate đã dừng an toàn và checkpoint được giữ, không biến lịch sử lỗi thành một run hoàn hảo liên tục.

## Kết luận và hướng phát triển

**Đoạn kết luận có thể sử dụng:** Sản phẩm kỹ thuật đã hiện thực và kiểm chứng chuỗi xử lý OULAD từ CSV qua Bronze–Silver–Gold, chất lượng dữ liệu, giả danh hóa, công bố có kiểm soát và truy vết, điều phối Prefect trên Azure và Dashboard Superset đúng hợp đồng KPI. Các release có annotated tags và bằng chứng clone/remote riêng; bộ bàn giao cung cấp số liệu, manifest metadata, runbook và ảnh thực tế phục vụ tái lập trong phạm vi môi trường nghiên cứu đã nghiệm thu. Việc hoàn thành kỹ thuật không đồng nghĩa hệ thống đã production-ready.

Các giới hạn phải giữ trong Kết luận: cache ấm/không kiểm soát; sampled memory/disk; thiếu continuous full-pipeline E2E wall/peak; cost HTTP429; DR khác máy chưa kiểm; chưa có stress/capacity SLA, viewer-role design và browser matrix; Clear All có trạng thái chuyển tiếp nên cần explicit selections/Apply. Đây là giới hạn phép chứng minh, không phải lý do tự mở rộng hardening hoặc triển khai thêm trong G7.

Các ý như cold-cache benchmark chuẩn hóa, đa người dùng, recovery ngoài máy và đo chi phí đầy đủ chỉ là hướng nghiên cứu tương lai, không được viết như tính năng đã thực hiện. Kết thúc phạm vi hiện tại ở `G7_COMPLETE / TECHNICAL_PROJECT_COMPLETE` khi final native release checkpoint xác nhận commit/tag `v1.0.0-research-complete` trên remote.
