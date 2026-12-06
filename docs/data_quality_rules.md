# Quy tắc xử lý và kiểm tra chất lượng

Thiết kế ngày 29/11/2026, cập nhật theo quyết định người dùng hoàn tất Giai đoạn 2. Các số liệu đã đo lấy từ [profiling](../reports/data_profiling/data_quality_report.md) và [analysis.json](../reports/student_vle_analysis/analysis.json). Các policy được duyệt ghi trong mục Chính sách đã được xác nhận; ngưỡng và hành động cần được đưa thành kiểm thử khi triển khai ETL. Bộ profiler hiện tại vẫn dùng PASS, FAIL, REVIEW, INFO; ánh xạ thiết kế FAIL → ERROR khi đúng điều kiện nghiệp vụ, REVIEW → WARNING, INFO → INFO.

## Phân tích trùng studentVle

Đã chạy script chỉ đọc trên dữ liệu thật, dùng DuckDB 1.5.4, giới hạn bộ đệm 768 MB và hai luồng, cho phép spill trong .cache. SHA-256 của cả bảy CSV được kiểm tra trước và sau và khớp manifest profiling. Script tạo các bảng tạm phục vụ phân tích, xuất số liệu tổng hợp. Quyết định làm sạch nguồn chưa được thực thi.

```powershell
.\.venv\Scripts\python.exe -m scripts.analyze_student_vle
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
```

Khóa nghiệp vụ K = (code_module, code_presentation, id_student, id_site, date). Trong 8.459.320 nhóm K, có 1.614.505 nhóm chứa nhiều dòng và 1.179.074 nhóm có nhiều giá trị sum_click. Có 642.613 nhóm giống cả sáu trường, chứa 1.429.783 dòng, tương ứng 787.170 dòng dư. 2.195.960 dòng dư theo K bao gồm 787.170 dòng dư toàn bộ; phần chênh 1.408.790 là số tổ hợp (K, sum_click) còn dư sau DISTINCT so với một dòng mỗi K.

| Phương án chỉ đọc | Số dòng đầu ra giả định | Tổng click | Chênh click so với nguồn |
|---|---:|---:|---:|
| Giữ nguyên multiplicity nguồn | 10.655.280 | 39.605.099 | 0 |
| DISTINCT toàn bộ sáu trường | 9.868.110 | 38.343.063 | −1.262.036, tương đương −3,18655% |
| GROUP BY K, SUM(sum_click) từ toàn bộ nguồn | 8.459.320 | 39.605.099 | 0 |

SUM sau DISTINCT là phương án kết hợp khác, có tổng 38.343.063; việc rút còn một dòng theo K không phục hồi lượng click bị DISTINCT loại. Không dùng MAX hoặc chọn dòng đầu tùy ý để thay thế SUM, vì chưa có căn cứ rằng nguồn là ảnh chụp cộng dồn.

Trong 879 nhóm học phần–đợt mở–tuần có hoạt động, DISTINCT thay đổi tổng click ở 876 nhóm; mức giảm tương đối lớn nhất đo được là khoảng 13,0769%. Đây là tuần floor(date/7), gồm cả tuần trước ngày 0. Ảnh hưởng không phân bố đều. Ví dụ forumng từ 7.973.390 còn 7.272.356, quiz từ 6.981.240 còn 6.635.922, homepage giữ 6.949.064. Báo cáo JSON có số liệu đầy đủ theo tuần và loại tài nguyên.

### Ảnh hưởng đến bảy KPI

| KPI | DISTINCT toàn dòng | SUM theo K từ toàn nguồn |
|---|---|---|
| Tổng click | Giảm theo lượng click trên dòng bị loại | Giữ nguyên |
| Sinh viên hoạt động | Giữ tập DISTINCT người học | Giữ nguyên |
| Tỷ lệ hoạt động | Giữ nguyên khi cùng tập đủ điều kiện và mẫu số | Giữ nguyên |
| Click / sinh viên hoạt động | Giảm khi click giảm, mẫu số dương | Giữ nguyên |
| Ngày hoạt động trung bình | Giữ tập người học–ngày | Giữ nguyên |
| Tương tác theo loại tài nguyên | Giảm không đều theo loại; tỷ trọng có thể đổi | Giữ nguyên nếu join học liệu là một–một |
| Sinh viên không hoạt động | Giữ nguyên khi cùng population | Giữ nguyên |

So sánh membership được assert trên tất cả nhóm tuần nguồn và trên bộ KPI có cửa sổ đăng ký dự kiến trong analysis.json. Tỷ lệ và trung bình có thể suy ra từ các thành phần tử/mẫu đã đối soát. Các số tổng nguồn ở bảng đầu gồm cả tương tác trước khóa, vì vậy không đồng nhất với tổng click KPI chính đã lọc ngày còn đăng ký.

### Chính sách đã được xác nhận

Giữ nguyên toàn bộ dòng nguồn tại Bronze và Silver có giả danh hóa. Tổng hợp SUM theo K tại Gold, đồng thời lưu source_row_count và phương pháp aggregation_policy_version. Cách này bảo toàn lượng click được công bố trong CSV và tạo grain duy nhất cho phân tích. Nó vẫn có thể giữ lại lượng click bị tính lặp nếu lỗi nguồn thực sự tồn tại. CSV thiếu định danh sự kiện để phân biệt hai tương tác bằng nhau với hai bản sao lỗi, nên tính duy nhất một mình không đủ chứng minh cần DISTINCT.

Người dùng đã xác nhận giữ multiplicity tại Bronze/Silver và SUM tại Gold. Duy trì số liệu DISTINCT như phân tích độ nhạy. Các lựa chọn được phiên bản hóa và nếu thay đổi phải xây lại cùng bộ KPI để so sánh.

## Danh sách quy tắc đề xuất

Ngưỡng 0 nghĩa là không cho phép vi phạm điều kiện đó trên tập công bố. WARNING ghi nhận số lượng và tỷ lệ, không tự bỏ dòng. ERROR ngăn publish bản mới và lưu báo cáo; raw/Bronze cùng bản Gold đã công bố trước đó vẫn tồn tại.

| ID | Bảng / trường | Điều kiện và căn cứ | Mức / ngưỡng đề xuất | Hiện trạng đã đo | Xử lý dự kiến và kiểm tra GX |
|---|---|---|---|---|---|
| SRC-01 | 7 CSV, header | Đủ tệp và thứ tự 43 trường đúng hợp đồng nguồn | ERROR / 0 sai | Header khớp lần profiling | Dừng đọc tệp lỗi; kiểm tra danh sách cột và count |
| SRC-02 | SHA-256, kích thước | Không đổi trong một lần chạy | ERROR / 0 đổi | 7/7 khớp | Dừng run, không công bố; Python checksum ngoài GX |
| TYP-01 | Mọi trường số | Cú pháp số nguyên có dấu; weight thập phân trong precision đã định | ERROR / 0 sai | 0 sai kiểu theo schema hiện tại | Cách ly có lý do, không ép sai thành NULL im lặng; kiểm tra kiểu sau đọc, SQL count trước ép |
| TXT-01 | Mã và nhãn | Cột bắt buộc không trống; phát hiện khoảng trắng | ERROR với khóa, WARNING với nhãn | 0 blank theo profiler | Giữ bản gốc; trim bằng mapping có log, đối soát trước/sau |
| KEY-01 | courses, studentInfo, studentRegistration, vle, assessments, studentAssessment | Khóa theo Data Dictionary không NULL và duy nhất | ERROR / 0 | 0 thiếu hoặc trùng | Compound uniqueness hoặc SQL GROUP BY; parent key lỗi chặn join |
| KEY-02 | studentVle, K | Đếm nhóm nhiều dòng, nhiều sum_click và excess | WARNING / ghi baseline; Gold ERROR / 0 trùng K sau tổng hợp được duyệt | 2.195.960 dòng dư K | Giữ multiplicity Silver; SQL metric; GX kiểm tra Gold |
| DUP-01 | studentVle, sáu trường | Đếm exact duplicate excess | WARNING / ghi baseline | 787.170 | Không tự DISTINCT; SQL count, kiểm tra độ nhạy |
| FK-01 | 12 phép tham chiếu | Tồn tại cha theo đúng khóa ngữ cảnh trong Data Dictionary | ERROR / 0 mồ côi hoặc thiếu khóa | 12/12 đạt | Quarantine có reason, chặn publish; custom SQL anti-join |
| CLK-01 | studentVle.sum_click | Nguyên dương trên dòng tương tác | ERROR / 0 | 0 vi phạm, 1..6.977 | Không chặn outlier theo trần tùy ý; range expectation và SQL parse |
| DOM-01 | assessment_type, is_banked, final_result | Tập hợp đã xác minh ở Data Dictionary | ERROR / 0 ngoài miền | 0 trong ba quy tắc hiện tại | In-set expectation; cờ banked chuyển BOOLEAN sau kiểm tra |
| DOM-02 | gender, disability, age_band, region, highest_education, activity_type, imd_band | So miền nguồn có phiên bản, chấp nhận NULL theo COL-02 | WARNING / phát hiện mới | Miền thực tế có trong analysis.json; chưa thử lỗi từng miền | In-set expectation; mã mới cần cập nhật hợp đồng |
| NUM-01 | length, attempts, credits, score, weight | length > 0; attempts/credits >= 0; điểm và trọng số 0..100 | ERROR / 0 | 0 vi phạm các range đã chạy | Between expectation, không bịa giá trị thay thế |
| COL-01 | studentRegistration.date_registration | Ngày đăng ký đủ để xác định population | WARNING trên Silver / ghi baseline 45; ERROR nếu thiếu coverage metadata | 45 NULL | Giữ NULL, cờ unknown; không suy diễn; loại khỏi tử/mẫu đủ điều kiện và báo coverage |
| COL-02 | score, imd_band | Thiếu thông tin, khác số 0 | WARNING / ghi baseline | 173 và 1.111 | Giữ NULL; not-null kiểm tra riêng tập bắt buộc |
| COL-03 | assessments.date | NULL được xem xét theo loại bài | INFO khi Exam; WARNING với TMA/CMA / 0 ngoài Exam mong đợi | 11 NULL, đều Exam | Giữ NULL, cờ deadline_unknown; conditional SQL |
| COL-04 | date_unregistration | NULL là cửa sổ mở đến cuối đợt theo lịch đăng ký dự kiến | INFO; WARNING khi kết quả Withdrawn | 22.521 NULL, trong đó 93 Withdrawn | Không suy ngày từ final_result; kiểm tra kết hợp studentInfo |
| COL-05 | vle.week_from, week_to | Cả hai trống giữ lịch unknown; một trống hoặc đảo thứ tự cần rà soát | INFO khi cả hai trống, WARNING nếu thiếu một, ERROR nếu from > to | 5.243 cặp trống; 0 thiếu một, 0 đảo | Không điền 0, giữ cờ planned_window_unknown; conditional SQL |
| TIM-01 | Mọi date có dấu | Ngày âm tự nó không là lỗi; kiểm tra theo trường | INFO / đếm | 688.988 tương tác trước khóa; 32.312 đăng ký trước khóa | Giữ Silver; loại khỏi cửa sổ KPI chính, báo nhóm trước khóa riêng |
| TIM-02 | date_submitted | Phân nhóm âm theo banked; quá length để rà soát | WARNING / đếm | 1.909 âm banked, 148 âm không banked, 85 sau length | Giữ và gắn cờ, không ép vào cuối khóa |
| TIM-03 | registration/unregistration | Nếu đủ hai mốc thì hủy không trước đăng ký | WARNING / 0 mong đợi | 0; có 1 ngày hủy sau length | Giữ và cách ly khỏi cửa sổ đủ điều kiện khi đảo; báo cáo riêng |
| CON-01 | final_result và ngày hủy | Đối soát hỗ trợ, không dùng final_result tạo mẫu số KPI cốt lõi | WARNING / đếm | 93 thiếu ngày hủy khi Withdrawn, 9 ngược lại | Cờ inconsistency, xin xác nhận |
| MAP-01 | imd_band | Ánh xạ nhãn 10-20 → 10-20%, giữ raw label | WARNING / mapping tường minh | Có nhãn 10-20 | Kiểm tra membership trước/sau; chưa triển khai |
| REC-01 | Bronze → Silver | accepted + quarantined = input; nguồn chỉ được đọc | ERROR / lệch 0 | Mới thiết kế | SQL metrics, manifest row_count và checksum |
| REC-02 | Silver → Gold | Tổng click và tập người học–ngày bảo toàn với policy SUM, cửa sổ/filter giống nhau | ERROR / lệch 0 | SUM phân tích đạt | SQL metrics + uniqueness Gold, không cộng distinct count qua ngày |
| SEC-01 | Silver/Gold | Không id_student thô; HMAC đồng nhất xuyên bảng và cùng phiên bản khóa | ERROR / 0 rò rỉ | Mới thiết kế | Schema expectation và tests HMAC; không log giá trị bí mật |
| PUB-01 | Bản phát hành | Mọi ERROR đạt, WARNING có thống kê, snapshot đầy đủ và version rõ | ERROR / 0 gate sai | Mới thiết kế | Validation result tổng hợp và manifest publish; failure giữ bản trước |

Great Expectations sẽ nhận dữ liệu theo batch hoặc kết quả SQL aggregate. Cần thử adapter DuckDB/SQLAlchemy trước khi chốt. Nếu chưa tương thích, Python–DuckDB thực hiện truy vấn kiểm tra rồi cấp metric một dòng cho GX kiểm định; không tải toàn bộ studentVle vào pandas. Exception kỹ thuật phải khác trạng thái vi phạm dữ liệu và chặn publish.

## Hợp đồng chuẩn hóa

- Read CSV strict, tách parse_invalid khỏi NULL nguồn. Bronze giữ lexical value, thứ tự bản ghi và source manifest.
- Giữ code_module/code_presentation dạng chuỗi. Kiểm tra trước khi trim hoặc đổi case vì có thể tạo va chạm khóa. Miền mã mới phải được phê duyệt, không tự nối vào đợt mở khác.
- Ngày âm giữ nguyên ở Silver. date_unregistration NULL không được đổi thành 0 hoặc ngày bắt đầu khóa. Mốc kết thúc phục vụ KPI được tính khi truy vấn.
- week_from/week_to là lịch sử dụng dự kiến; không phải thời điểm tương tác thực. Không dùng chúng lọc click hợp lệ hoặc lấp ngày trống.
- HMAC dùng cùng một canonical id_student và domain prefix cho mọi bảng. Chi tiết quản lý khóa và cổng công bố nằm trong architecture.md.
- Quarantine lưu giá trị gốc và reason codes ở vùng hạn chế; báo cáo Git/Prefect chỉ chứa số lượng tổng hợp. Chưa có quyết định xóa dữ liệu hoặc làm sạch tại chỗ.

## Kiểm tra đã thực thi và giới hạn

Bài kiểm thử bổ sung tạo bảng nhỏ trong bộ nhớ để xác minh exact/key excess, thay đổi tổng click và tuần âm. Bài kiểm thử SQL tài liệu còn xác minh đăng ký giữa tuần, loại ngày hủy, thiếu ngày đăng ký, click bằng 0 và tuần không có population. Bài kiểm thử biên cuối khóa xác minh ngày length bao gồm, nhưng ngày hủy trùng length vẫn bị loại. Bộ test tổng cộng tám bài đã đạt khi chốt thiết kế. Script có assert đối soát count/sum độc lập, tính bảo toàn người học–ngày, tổng click theo tài nguyên và checksum nguồn trước/sau.

Với cửa sổ KPI đã chốt trong architecture.md, tổng click đủ điều kiện là 37.342.849 ở phương án giữ nguyên hoặc SUM theo K; DISTINCT còn 36.139.737, giảm 1.203.112. Có 817 nhóm đợt mở–tuần có population. SQL tham chiếu trong architecture.md đã được thực thi độc lập trên nguồn và khớp thành phần của KPI, gồm 7.897 nhóm tương tác theo loại tài nguyên.

## Kiểm tra biên cuối khóa và sổ đối soát

Script phân tích đã bổ sung course_end_boundary. Cả 22 đợt mở có dữ liệu tại ngày length; tổng tại biên gồm 9.552 click, trong đó 9.551 đủ điều kiện và 1 click không đủ điều kiện theo lịch đăng ký. Không có click sau ngày length trong bộ nguồn hiện tại. Chọn cửa sổ khóa bao gồm ngày length; nếu dùng biên loại trừ sẽ mất 9.551 click KPI. Ngày hủy đăng ký vẫn loại trừ ngay cả khi trùng ngày length. Bài kiểm thử riêng xác minh đồng thời hai điều kiện biên.

| Phạm vi loại trừ lẫn nhau theo thứ tự phân loại | Click |
|---|---:|
| Trước ngày 0 | 2.147.947 |
| Trong khóa nhưng chưa biết ngày đăng ký | 1.738 |
| Trong khóa từ ngày hủy trở đi | 112.565 |
| Đủ điều kiện cho KPI, gồm ngày length | 37.342.849 |
| Tổng nguồn và Gold SUM trước lọc KPI | 39.605.099 |

Thứ tự phân loại là trước khóa, sau khóa, thiếu ngày đăng ký, trước ngày đăng ký, từ ngày hủy, click không hợp lệ, rồi đủ điều kiện. Các mục không có dòng có giá trị 0 và không xuất thành nhóm trong JSON. Vì vậy không cộng chồng nhiều lý do của cùng một dòng. Không có click bị mất do làm sạch ở phép đo hiện tại; toàn bộ chênh lệch 2.262.250 click là phạm vi KPI và thiếu ngày đăng ký. Với nguồn mới, đối soát thêm quality quarantine riêng và bắt buộc tổng input = accepted + quarantined trước khi tính các bucket KPI.

Chỉ đếm hoạt động khi tổng click trong tập ngày hợp lệ dương. SQL tham chiếu lọc click > 0; dữ liệu không dương phải qua CLK-01 và quality gate. Không suy sinh viên hoạt động từ một dòng click bằng 0.

Kết quả phương án là phép thử độ nhạy có điều kiện. Nó không chứng minh nguồn có hoặc không có lỗi sự kiện, và không chứng minh nguyên nhân nhân quả giữa mức tương tác và kết quả học tập. Người dùng đã duyệt policy SUM, tuần bắt đầu ngày 0, ngày âm, biên hủy loại trừ, NULL ngày đăng ký và cặp tuần kế hoạch NULL. Các adapter và hành động ETL vẫn cần kiểm thử tích hợp ở giai đoạn triển khai.


## L1 — Hợp đồng công bố cạnh tranh (2026-12-05)

- Manifest phải complete, đủ bảy bảng verified, đã tồn tại trên S3 và SHA-256 byte readback khớp manifest đã kiểm định. Silver bắt buộc callback kiểm định đầy đủ H2/M3–M6 trước CAS; việc kiểm định dữ liệu/quality/schema vẫn diễn ra trước upload/công bố trong pipeline.
- Pointer đang tồn tại: dùng nguyên ETag được GET cùng observation làm `If-Match`. Pointer chưa tồn tại: `If-None-Match: *`. Observation và ETag phải đi cùng nhau. Không sử dụng ETag làm checksum Parquet hoặc manifest.
- `create_client(..., max_attempts=1)` được dùng cho client pipeline công bố; helper từ chối SDK không có conditional parameters hoặc client vẫn bật auto-retry. Không fallback vô điều kiện; first-create và update đều nguyên tử tại S3.
- Reuse không PUT nhưng phải đọc lại xác nhận observation/ETag chưa đổi. HTTP 409/412: đọc lại, nếu đúng cùng pointer mục tiêu thì xác nhận idempotency; nếu khác thì `PublicationConflict`. Không lấy pointer mới và tự động ghi đè tiếp.
- Lỗi transport/5xx có thể đã ghi: đọc lại. Đúng pointer mục tiêu → xác nhận; khác observation cũ → conflict; observation cũ còn nguyên → `PublicationRetryable`, không tự retry; không đọc lại được → `PublicationIndeterminate`, dừng và đối soát sau. Pointer hỏng → integrity failure. HTTP 401/403 giữ loại `ClientError` để phân biệt quyền/xác thực. SDK/server từ chối conditional write → `PublicationUnsupported`.
- Retry là một quyết định mới của người vận hành/caller: GET mới, kiểm định lại input/manifest/quality/lineage/registry, rồi CAS một lần. Một lần rerun đầy đủ có thể công bố snapshot đã commit hợp lệ sau khi người vận hành đã xem xung đột; không tự vòng lặp ghi đè writer thắng.
- Fake S3 kiểm tra điều kiện và ghi trong cùng lock, dùng ETag theo nội dung thay cho độ dài. ETag là token opaque; cùng nội dung có thể có cùng ETag (giới hạn ABA của content ETag). Không tuyên bố cơ chế này là version counter toàn cục hoặc bảo vệ trước tác nhân có quyền ghi vô điều kiện.
- Phép thử thật `scripts/check_publication.py` dùng STS namespace riêng, hai subprocess độc lập đọc cùng ETag trước khi đồng thời CAS; không có quyền ghi prefix production. Chỉ xóa tập key UUID do chính phép thử tạo. Snapshot/registry thật chỉ được đọc khi audit; không tạo snapshot thật mới.

Nguồn semantics: [AWS S3 conditional writes](https://docs.aws.amazon.com/AmazonS3/latest/userguide/conditional-writes.html). Khả năng MinIO/SDK phải được kiểm chứng trên phiên bản đang chạy; không suy từ riêng tài liệu AWS. Lỗi mạng được fault injection quanh MinIO PUT/GET thật, không khẳng định đã mô phỏng mất mạng/mất điện vật lý.
