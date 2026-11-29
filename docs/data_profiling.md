# Khảo sát và kiểm định dữ liệu nguồn OULAD

Chạy các lệnh trong PowerShell từ thư mục gốc của repo. Đặt đủ bảy CSV từ [The Open University](https://research.stem.open.ac.uk/ouanalyse/dataset/) vào data/raw và thiết lập môi trường Python theo README.

```powershell
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
.\.venv\Scripts\python.exe scripts/profile_oulad.py
```

Kết quả mặc định nằm trong reports/data_profiling. Dùng --raw để chọn thư mục bảy CSV và --output để chạy đối chứng ra thư mục khác. Khi thiếu CSV, header sai, trình đọc CSV báo lỗi hoặc tệp nguồn đổi trong lúc chạy, lệnh trả về mã thoát khác 0 trước khi xuất báo cáo mới. Khi lệnh hoàn tất, xem trạng thái từng quy tắc để phân biệt truy vấn chạy được với dữ liệu đạt kiểm định.

## Kiểm tra lại số liệu

- Đếm các bản ghi CSV bằng bộ đọc độc lập như csv.reader của Python, bỏ một dòng header mỗi tệp. So sánh với trường rows của từng bảng trong JSON. Một bản ghi CSV có thể trải trên nhiều dòng văn bản.
- Chạy Get-ChildItem data/raw -Filter *.csv | Get-FileHash -Algorithm SHA256 và so sánh tên tệp, mã băm với source_checksums.sha256. SHA-256 không phân biệt hoa/thường khi biểu diễn bằng hex.
- Chạy lại với --output .cache/profile-repeat. So sánh ba tệp JSON, CSV, SHA-256 theo byte và nội dung Markdown trước mục metadata. Mục metadata ở cuối Markdown lưu thời gian UTC và phiên bản.
- Báo cáo chỉ chứa số liệu tổng hợp. Các tệp spill cục bộ nằm dưới .cache, được Git bỏ qua. Cấu hình DuckDB giới hạn bộ đệm và cho phép ghi tạm ra đĩa, bộ nhớ thực tế của tiến trình có thể lớn hơn giới hạn bộ đệm. Cần dung lượng đĩa trống cho phép nhóm chính xác trên studentVle.

Các khóa là ứng viên dựa trên mức chi tiết và quan hệ công bố trong [Data Records và Hình 4](https://pmc.ncbi.nlm.nih.gov/articles/PMC5704676/#Sec5), được kiểm tra trên từng dòng CSV. Khóa ghép dùng ngữ cảnh đợt mở cho người học và học liệu. Bộ quy tắc có thể phát hiện bất thường so với các điều kiện công bố trong báo cáo. Việc quyết định có nên gộp tương tác, diễn giải ngoại lệ ngày và xử lý dữ liệu thiếu thuộc bước thiết kế ETL sau.
