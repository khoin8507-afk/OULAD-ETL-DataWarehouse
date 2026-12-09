# Số liệu nghiên cứu, benchmark và giới hạn

Các số liệu dưới đây kế thừa nghiệm thu có hiệu lực và manifest đã đọc chỉ đọc tại G7. Không chạy lại ETL, không coi một file log mới là một phép đo mới. Số liệu máy đọc: [research metrics](../reports/final_system/research_metrics.json), [benchmark](../reports/final_system/benchmark.json), [manifest inventory](../reports/final_system/manifest_inventory.json).

## Quy mô và dung lượng

| Lớp/phạm vi | Số dòng/mô hình | Dung lượng byte | Loại bằng chứng |
|---|---:|---:|---|
| CSV nguồn | 7 CSV / 10.900.970 | 464.367.129 | File measurement đã nghiệm thu; 7/7 checksum bảo toàn |
| Bronze | 7 bảng / 10.900.970 | 33.909.135 | Rows/size trong manifest; tổng byte suy ra từ 7 file Parquet |
| Silver | 7 bảng / 10.900.970 | 41.042.079 | Rows/size trong manifest; tổng byte suy ra từ 7 file Parquet |
| Gold exports | 14 models, liệt kê theo model bên dưới | 142.688.604 | Tổng size 14 Parquet; không cộng rows giữa staging/fact/mart/view |
| Gold serving DuckDB | 12 tables + 2 KPI views | 460.861.440 | File size/hash đã nghiệm thu, mount read-only |

Không cộng Gold Parquet và DuckDB rồi gọi đó là dữ liệu nghiệp vụ không trùng; hai biểu diễn chứa thông tin chồng lặp. Không gồm manifest/report/archive, S3 metadata, Docker/OS hoặc workspace/cache trong các dung lượng Parquet trên.

| Bảng OULAD | Bronze rows | Silver rows | Bronze Parquet B | Silver Parquet B |
|---|---:|---:|---:|---:|
| assessments | 206 | 206 | 3.243 | 3.296 |
| courses | 22 | 22 | 1.462 | 1.452 |
| studentAssessment | 173.912 | 173.912 | 885.068 | 1.689.929 |
| studentInfo | 32.593 | 32.593 | 238.193 | 1.219.510 |
| studentRegistration | 32.593 | 32.593 | 214.700 | 1.182.980 |
| studentVle | 10.655.280 | 10.655.280 | 32.531.145 | 36.913.705 |
| vle | 6.364 | 6.364 | 35.324 | 31.207 |

| Gold model | Rows | Export Parquet B |
|---|---:|---:|
| dim_course | 22 | 1.897 |
| dim_relative_day | 569 | 3.276 |
| dim_resource | 6.364 | 242.812 |
| dim_student | 28.785 | 1.019.848 |
| fact_activity_daily | 8.459.320 | 101.999.732 |
| fact_enrollment | 32.593 | 1.130.206 |
| kpi_weekly_engagement | 817 | 32.348 |
| kpi_weekly_resource | 8.613 | 93.231 |
| mart_weekly_engagement | 817 | 11.511 |
| mart_weekly_resource | 8.613 | 24.399 |
| stg_courses | 22 | 1.452 |
| stg_student_registration | 32.593 | 1.182.980 |
| stg_student_vle | 10.655.280 | 36.913.705 |
| stg_vle | 6.364 | 31.207 |

## Đối soát và chất lượng

- Fact/source click: **39.605.099**. KPI eligible clicks: **37.342.849**. Chênh lệch **2.262.250** là số suy ra, khớp phân loại đã kiểm: trước khóa 2.147.947, từ ngày hủy 112.565, chưa biết đăng ký 1.738. Không phải mất click khi ETL.
- 10.655.280 source activity rows được bảo toàn thành 8.459.320 fact_activity_daily groups; đây là SUM đúng grain, không dedup làm mất multiplicity. fact_enrollment 32.593 rows; dim_student 28.785 keys distinct.
- HMAC reconciliation 10.894.378 dòng, mismatch 0; v1 ACTIVE/binding đã kiểm, 6/6 pseudonym cases sau recovery. G7 kế thừa bằng chứng full-row, không tuyên bố đã tái tính toàn bộ HMAC lần nữa.
- 244 Metric Registry rules, Schema Contract 7 bảng/75 cột, GX validation và 110 exact dbt test IDs. Không gọi 244 rules là 244 native GX expectations.
- KPI: 817 engagement rows, 8.613 resource rows; independent baseline khác biệt 0, absolute tolerance 1e-9. Grain offering/week và offering/week/activity_type; mẫu số 0 NULL.

## Benchmark Local và Azure

| Môi trường/phạm vi | Mode / n | Số đo giây | Giới hạn |
|---|---|---|---|
| Local Silver L2, 1 thread | full / n=3 | median 87.138801; min 85.379831; max 94.750089 | Silver-only processing; OS cache uncontrolled |
| Local Silver L2, 1 thread | reuse / n=3 | median 58.360601; min 56.530957; max 62.874952 | Silver-only processing; OS cache uncontrolled |
| Local Silver L2, 2 thread | full / n=1 | median 62.319885; min 62.319885; max 62.319885 | Silver-only processing; OS cache uncontrolled |
| Local Silver L2, 2 thread | reuse / n=1 | median 40.161631; min 40.161631; max 40.161631 | Silver-only processing; OS cache uncontrolled |
| Local Silver L2, 1 thread | verify / n=3 | median 2.914882; min 2.879120; max 3.054977 | Silver-only processing; OS cache uncontrolled |
| Local Gold G4.7, 1 thread | full / n=3 | median 1112.193317; min 1023.105598; max 1126.518493 | preflight→DB close scope, không phải CSV E2E |
| Local Gold G4.7 | verify-only / n=3 | 0.475036, 0.454105, 0.524047 | Không tương đương Silver L2 reuse hoặc Prefect whole-chain reuse |
| Azure Silver G5.5 | full stage / n=1 | processing 105,092; instrumentation elapsed 105,086176 | Hai scope gần nhưng không đồng nhất; resource monitor unavailable |
| Azure Gold G5.5 | full stage / n=1 | Cloud flow 17m54s; host segment 1.100,012 | Host bao gồm điều phối/kiểm tra; không cộng vào full E2E |
| Azure Prefect G5.6 | two whole-chain verification-only runs | Cloud 13,103905 và 9,177345 | 3 Completed tasks/run; warm/unspecified cache |
| Dashboard G6.4 | 33 API requests | p50 0,283430; p95 0,353670; max 0,570812 | SSH wall time, chart cache bypass, OS cache uncontrolled |
| Dashboard G6.4 | light load 12 requests, concurrency ≤2 | elapsed 2,735460; p95 0,416163 | 12/12 thành công, không phải SLA/capacity benchmark |
| UI G6.4 | default / multi-scope | observed within 5,652 / 6,268 | Upper bounds có native automation/sampling; không phải render p95 |

**Không tính speedup Local/Azure** vì phần cứng, source/runtime, phạm vi đo và cache khác nhau. Local: Windows 10, i3-12100F/8 logical CPU, khoảng 16 GiB RAM; Azure: D4as_v5/4 vCPU, khoảng 15,56 GiB. DuckDB memory limit không phải RAM toàn pipeline.

Local Silver full samples có Python-tree RSS khoảng 1,10×10^9 B, excludes Docker/MinIO/WSL2; Local Gold observed tree RSS khoảng 1,46–1,48×10^9 B. Azure Gold 5 s sampled cgroup peak 10,280 GiB, anonymous 1,674 GiB, spill 6,547 GiB và disk increment 9,593 GiB. Cgroup gồm page cache; anonymous không phải summed RSS. Các sampled peaks là lower bounds có thể bỏ lỡ đỉnh ngắn. Azure Silver monitor unavailable: các trường 0 là thiếu số đo, không phải dùng 0 RAM.

Không có continuous CSV→publication wall time hoặc continuous whole-pipeline peak disk độc lập; để **NULL/chưa thu thập**, không suy từ tổng segment. G5.6 host/reconciliation 37,801 s và CPU 21,221219 s có scope khác Cloud duration; cgroup peak 7.340.826.624 B lấy mẫu 2 s không phải RSS.

## Test/release ledger

| Release | Clone fixtures PASS | CLI checks | Phạm vi, không cộng dồn |
|---|---:|---:|---|
| v0.1.0-silver-hardened | 294 | 10 | Full Silver release clone suite; fresh locked venv; GR2 accepted |
| v0.2.0-gold-warehouse | 130 | Chưa tổng hợp số riêng | Gold fixtures on independent release clone; 110 dbt warehouse tests separate |
| v0.3.0-prefect-orchestration | 189 | 13 | 130 Gold + 59 orchestration fixtures; selected release scope, not all Silver tests |
| v0.4.0-superset-dashboard | 5 | 1 | G6 boundary fixtures; heavy G5 tests reused; no new ETL build |

Gold 110 dbt test IDs và G6.3 45 checks/G6.4 21 assertions là các loại bằng chứng riêng. 130 Gold fixtures đã xuất hiện trong cả release Gold và Prefect; không cộng thành số bài độc lập toàn dự án. Không nhân 110 theo số lần Full Build hoặc rerun. G7 chỉ chạy kiểm tra mới cho tài liệu/traceability và reuse các clone/runtime evidence hợp lệ.

## Chi phí và phân loại số liệu

**Thực đo:** count/hash/bytes trong manifests, thời gian và samples đã ghi, Cloud states/IDs, API response times. **Suy ra:** tổng byte của các file và chênh lệch click từ các thành phần đã đo. **Ước tính/kế hoạch:** mục tiêu 20–25 USD trước đây, không phải actual spend. **Chưa thu thập:** actual Azure cost do HTTP429; continuous full-pipeline wall/peak disk, cold-cache/capacity SLA, DR khác máy. G7 không gửi thêm cost query; giữ evidence rate-limit và không chặn nghiệm thu kỹ thuật vì thiếu cost. Chi phí không bằng 0.

## Sự cố thực tế và xử lý

| Sự cố đã ghi nhận | Xử lý trong phạm vi đã duyệt | Tình trạng/giới hạn |
|---|---|---|
| Thiếu dung lượng C | Dừng ở disk gate; dọn đúng bản dư checksum-pinned sau phê duyệt; resume theo budget | Không xóa snapshot tùy ý, không giảm reserve |
| SSH timeout do client IP đổi / VM deallocated | Read-only diagnosis; cập nhật đúng source /32 đã duyệt hoặc operator start VM | Không mở Internet, không restart để đoán lỗi |
| tmpfs mất sau boot | Restore encrypted HMAC/registry hiện có; verify binding/sequence/pseudonyms; browser auth Prefect | Không tạo lại v1; cross-machine DR chưa kiểm |
| Linux closure/provenance gate và newline transport | Linux marker profile đúng lock, anchored export; binary SSH giữ exact bytes | Không giả .git, không sửa receipt lịch sử |
| Flow stuck Submitting/no task | Kiểm process tree; dừng đúng no-task attempt; guarded serve continuation | Failed/Cancelled runs giữ nguyên, không đổi trạng thái cho đẹp |
| Gold thiếu OS Git; APT capability/private dirs; planned Perl upgrade | Dừng, mô phỏng transaction, ngoại lệ OS package được user phê duyệt trước khi tiếp tục | Không đổi Python locks hoặc mở container capabilities |
| Auxiliary quality upload / publication finish permissions | Giữ report gốc/failed-upload flag; append immutable delivery receipt; reconcile CAS trước resume | Không tạo giả kiểm định hoặc unconditional PUT |
| Superset official image dùng Python 3.10.21 | Pin actual official profile, dialect/read-only smoke, giữ image | Không nâng hệ thống để khớp giả định 3.11 |
| Host loopback publish không effective | Kiểm private container health; host-key-pinned tunnel tới private IP | Không chỉnh NSG/network để mở cổng |
| Clear All trạng thái chuyển tiếp | Ghi rõ hạn chế; dùng explicit selection và Apply trong kiểm chứng/demo | Không diễn giải dữ liệu đang chuyển scope |
