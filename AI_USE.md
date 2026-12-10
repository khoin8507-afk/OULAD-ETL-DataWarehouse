# Khai báo sử dụng AI — Nhóm 04

## Nguyễn Nguyên Khôi — MSSV 2324802010262

Khôi sử dụng **ChatGPT** và **OpenAI Codex** để hỗ trợ nghiên cứu công nghệ, đề xuất/so sánh kiến trúc, viết và chỉnh sửa mã nguồn, xây dựng kiểm thử, phân tích log/lỗi và hoàn thiện tài liệu. Trong đợt R1, Codex hỗ trợ workflow CI, fixture tổng hợp tái sử dụng test hiện có, kiểm kê ZIP, README và bản khai báo này.

AI có tham gia tạo mã và tài liệu; không chỉ sửa chính tả. Các đề xuất cần được con người kiểm tra và đối chiếu kết quả thực thi, không xem câu trả lời AI là bằng chứng nghiệm thu. Khôi chịu trách nhiệm kiểm tra phần việc do mình triển khai và chấp nhận kết quả từng giai đoạn; Git identity đang dùng là `khoin8507-afk`.

Phương pháp kiểm chứng đã áp dụng: thực thi trên dữ liệu OULAD thật trong các giai đoạn đã được phép; truy vấn SQL/Decimal độc lập; đối soát số dòng, click, SHA-256/lineage; kiểm thử tự động và negative tests; clone độc lập; nghiệm thu từng giai đoạn. R1 CI chỉ chạy fixture tổng hợp, không chạy lại ETL thật. Chi tiết scope và giới hạn ở [Final System Acceptance](FINAL_SYSTEM_ACCEPTANCE.md) và [CI](docs/ci.md).

Không đưa credentials, API key, khóa HMAC, private backup/passphrase hoặc dữ liệu định danh sinh viên vào mã nguồn/Git hay nội dung chat. Các agent thực thi có thể sử dụng đường dẫn private và thông tin xác thực hiện có trong tiến trình được phê duyệt; giá trị bí mật không được in ra chat/log hoặc đóng gói vào artifact công khai. Secret scan là một biện pháp kiểm tra, không chứng minh tuyệt đối rằng mọi bí mật lịch sử không biết trước đều vắng mặt.

## Nguyễn Duy Phúc — MSSV 2324802010323 — GitHub `bishadow27`

Phúc sử dụng **OpenAI Codex (ChatGPT)** để khảo sát máy, cài và kiểm tra môi trường phát triển, đọc mã Superset, đề xuất phạm vi R1.4, hỗ trợ viết kiểm thử SQL/metadata/export và tích hợp bước kiểm thử Superset vào GitHub Actions. AI có tham gia tạo mã kiểm thử và văn bản khai báo này; không chỉ đưa hướng dẫn lý thuyết.

Phúc tự xác nhận email Git `bishadow27@gmail.com`, dùng tài khoản `bishadow27` để merge PR #1 của Khôi và chịu trách nhiệm xem diff, kết quả test Local/CI trước khi chấp nhận các commit và PR của mình. Kiểm chứng R1.4 dùng fixture tổng hợp, kiểm tra âm có kiểm soát và CI Ubuntu cho DuckDB; không chạy lại OULAD thật hoặc chứng nhận lại G7. Windows chặn DLL DuckDB theo Application Control policy nên kết quả SQL thực thi phải lấy từ CI, không được ghi là đã chạy Local.

Nội dung này chỉ khai báo phần việc và việc kiểm tra của Phúc; không khai báo thay Khôi, không sửa tác giả hoặc lịch sử commit cũ để tạo tỷ lệ đóng góp. Phúc xác nhận nội dung trước khi commit.

## Trách nhiệm và tỷ lệ

Tỷ lệ **Khôi 65% / Phúc 35%** là phân công đã thống nhất trong báo cáo, không suy ra từ số commit hoặc số dòng AI tạo. Phân công cụ thể tại [README](README.md#thanh-vien-va-phan-cong-nhom-04). Không dùng AI để tạo commit hộ Phúc hoặc ghi nhận review chưa được chính Phúc thực hiện.
