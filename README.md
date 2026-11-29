# Xây dựng pipeline ETL và kho dữ liệu phân tích hoạt động học tập từ bộ dữ liệu OULAD

Đề tài xây dựng pipeline tự động để trích xuất, làm sạch, kiểm tra chất lượng và giả danh hóa dữ liệu OULAD, sau đó tổ chức dữ liệu trong kho dạng sao để phân tích mức độ tham gia học tập theo tuần.

## Thiết lập trên Windows

Chạy từ thư mục gốc của repo bằng PowerShell. Môi trường ở bước khảo sát dùng Python và DuckDB để đọc, thống kê và đối soát CSV bằng SQL.

```powershell
py -3 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m pip check
```

Khi cần cấu hình đường dẫn dữ liệu cho pipeline, dùng `.env.example` làm mẫu để tạo `.env` cục bộ. `OULAD_RAW_DIR` là đường dẫn tương đối từ gốc repo. Không đưa khóa bí mật vào tệp mẫu.

Tải bộ dữ liệu từ [The Open University](https://research.stem.open.ac.uk/ouanalyse/dataset/) và giải nén bảy CSV gốc vào `data/raw/`. Tạo thư mục này nếu chưa có sau khi clone.

`courses.csv`, `assessments.csv`, `studentAssessment.csv`, `studentInfo.csv`, `studentRegistration.csv`, `studentVle.csv` và `vle.csv`.

## Cấu trúc thư mục

```text
data/
  raw/           CSV gốc, lưu cục bộ
  samples/       Dữ liệu mẫu cho thử nghiệm
  fixtures/      Dữ liệu tạo lỗi có kiểm soát
src/
  extract/       Đọc dữ liệu nguồn
  transform/     Làm sạch và chuẩn hóa
  quality/       Kiểm tra chất lượng
  load/          Nạp dữ liệu
tests/           Kiểm thử tự động
experiments/     Khảo sát và thực nghiệm
reports/         Báo cáo nghiên cứu và chất lượng dữ liệu
docs/            Tài liệu dự án
config/          Cấu hình dùng chung
scripts/         Lệnh hỗ trợ
```

## Kiến trúc dự kiến

- **Bronze** lưu bản trích xuất từ nguồn để đối soát.
- **Silver** chuẩn hóa và kiểm tra dữ liệu, đồng thời giả danh hóa mã người học trước khi đưa vào kho phân tích.
- **Gold** tổ chức bảng sự kiện, bảng chiều và chỉ báo học tập theo tuần.

Khi triển khai pipeline, dự kiến dùng Python và Prefect để điều phối, Great Expectations để kiểm tra chất lượng, HMAC-SHA-256 để giả danh hóa, Parquet và MinIO để lưu trữ, dbt và DuckDB để xây kho dữ liệu, Apache Superset để trực quan hóa và Docker Compose để đóng gói môi trường.

## Trạng thái sản phẩm ngày 29/11/2026

- Đã thực thi Data Profiling trên bảy CSV, xác minh 10.900.970 bản ghi, checksum và kiểm thử nguồn.
- Đã bổ sung phân tích chỉ đọc dữ liệu trùng studentVle. Đã chạy tám bài kiểm thử, kiểm tra biên cuối khóa và SQL tham chiếu KPI trên dữ liệu thực.
- Bộ thiết kế Giai đoạn 2 đã được chốt cho phần sản phẩm kỹ thuật. Người dùng đã duyệt giữ multiplicity Bronze/Silver, SUM tại Gold, tuần bắt đầu ngày 0, biên hủy loại trừ và chính sách NULL. Sau kiểm tra 9.551 click đủ điều kiện ở ngày cuối khóa, cửa sổ KPI bao gồm ngày length. Chỉ đếm hoạt động có tổng click hợp lệ dương; sổ đối soát click nằm trong tài liệu chất lượng.

| Tài liệu | Nội dung |
|---|---|
| [Data Dictionary](docs/data_dictionary.md) | 43 trường, grain, khóa, NULL và ERD bảy bảng |
| [Quy tắc chất lượng](docs/data_quality_rules.md) | Rule IDs, mức nghiêm trọng, phân tích trùng và policy đề xuất |
| [Kiến trúc](docs/architecture.md) | Pipeline, storage, HMAC, publish gate, Star Schema, KPI, SQL và module kế tiếp |
| [Tiến độ](docs/research_progress.md) | Minh chứng kiểm tra, quyết định cần xác nhận và điều kiện sang Giai đoạn 3 |

Chạy lại phân tích bổ sung từ gốc repo bằng môi trường hiện có.

```powershell
.\.venv\Scripts\python.exe -m scripts.analyze_student_vle
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
```

Kết quả tổng hợp nằm tại [analysis.json](reports/student_vle_analysis/analysis.json), gồm các phương án xử lý, số liệu theo tuần và loại tài nguyên, miền phân loại và checksum nguồn. Phân tích giữ nguyên CSV nguồn. Các thành phần ETL, Compose, MinIO, dbt, Prefect và Superset đang ở mức thiết kế.

## Lộ trình triển khai

Xem [hướng dẫn chạy và đối soát Data Profiling](docs/data_profiling.md) để khảo sát bảy CSV.

1. Khởi tạo môi trường và bộ khung repo.
2. Khảo sát cả bảy bảng. Ghi nhận số dòng, kiểu dữ liệu, giá trị thiếu, khóa, bản ghi trùng và quan hệ giữa bảng. Ưu tiên `courses`, `studentRegistration`, `studentVle` và `vle` cho thiết kế pipeline.
3. Xây ETL theo lô, kiểm tra chất lượng và giả danh hóa. Thiết kế kho dạng sao và kiểm thử khả năng chạy lại.
4. Xây dashboard và báo cáo chất lượng. Đối soát chỉ báo theo tuần và đánh giá hiệu năng truy vấn.
