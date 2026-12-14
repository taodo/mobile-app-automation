Task: onboard a second, real, external Android digital-banking DEMO app into the runner at D:\Project\mobile-app-automation. You own the whole banking task; work autonomously.
Read first: docs\orchestration\CONTRACT.md (file ownership, run schema, plug-in interface, emulator turn-taking; binding). SDK D:\Android\Sdk, AVD mda_api33 (Android 13 / API 33 google_apis x86_64). Python venv .venv, Appium local in .tools\appium (see scripts\env.ps1, run_tests.ps1, mda\evidence.py, tests\conftest.py, scripts\explore.py for existing infrastructure to reuse). Start offline (source/build) immediately; ask for the emulator only when you have an APK to try. The owner's task text follows verbatim (Vietnamese).

---
LẤY MỘT APP BANKING THẬT SỰ CHẠY ĐƯỢC
Ứng viên đầu tiên: https://github.com/gaber009/jbr-bank-demo
- Đọc source để xác minh có app Android build được, có đường vào bằng dữ liệu demo, có giao dịch giả lập và có kết quả quan sát được trên UI. Kiểm tra yêu cầu Flutter/Android trước khi tải thêm toolchain. Dùng dependency hiện hữu khi phù hợp.
- Ghi URL, commit/tag, package ID, version, cách build/lấy APK và SHA-256. Để source tham chiếu (_ref\) tách khỏi source automation. Không đưa clone upstream hoặc APK lớn vào Git của project.
- Build/cài APK trên emulator. Kiểm tra qua công cụ điều khiển rằng thực hiện được ít nhất một flow nghiệp vụ và xác định được trạng thái đầu cho replay. Một dashboard số dư tĩnh chưa đủ.
- Nếu JBR có blocker cụ thể (thiếu source Android, cần backend không có, flow giao dịch chỉ là màn hình minh họa), ghi rõ bằng chứng. Được phép chuyển sang một banking demo mã nguồn công khai khác có giao dịch giả lập và chạy local, giữ tiêu chí có một hành vi nghiệp vụ kiểm tra được. Không dùng app ngân hàng thật, tài khoản thật hoặc dịch vụ thanh toán thật.
- Nếu không app nào vượt qua, báo đúng blocker. Không tự viết app ngân hàng giả rồi báo đã onboard app bên ngoài.

EXPLORATORY VỚI MỘT CHARTER NGHIỆP VỤ
Charter: Một người dùng thực hiện chuyển tiền giả lập. App có giữ đúng người nhận, số tiền và kết quả giao dịch qua các bước nhập, xác nhận và hoàn tất không? Nếu người dùng sửa hoặc hủy trước khi xác nhận, điều gì thực sự xảy ra?
- Trực tiếp điều khiển app trên emulator. Ghi trạng thái đầu và thao tác đã làm. Dùng UI hierarchy, screenshot, dữ liệu demo. Đọc source để hiểu fixture hoặc chẩn đoán blocker, nhưng mỗi hành vi ghi "đã test" đều phải có evidence trên thiết bị.
- Ưu tiên một giao dịch thành công và một biến thể thực tế (quay lại sửa số tiền, hủy tại bước xác nhận, hoặc nhập giá trị không hợp lệ) mà app thực sự hỗ trợ.
- Theo dõi riêng từng kết quả quan sát: màn hình xác nhận, biên lai, số dư, lịch sử giao dịch. Nếu app chỉ mô phỏng biên lai, giới hạn assertion ở biên lai và các chuyển trạng thái thực sự quan sát được.
- Expected tính từ dữ liệu đã nhập, số dư ban đầu và quy tắc phí xác định được. Không sao chép giá trị ở màn kết quả thành expected. Không suy diễn đã hạch toán chỉ từ toast "Success".
- Ghi riêng: bug nghi ngờ, bug tái hiện được, hạn chế của app demo, phần chưa thử. Không cần đủ số lượng bug định trước.

EXPORT VÀ REPLAY
- Xuất các flow giá trị đã thực sự khám phá thành pytest/Appium test (2-4 case độc lập nếu app đủ nghiệp vụ). Ưu tiên một happy path và một case có khả năng phát hiện sai dữ liệu/sai trạng thái.
- Mỗi test tự thiết lập precondition và chạy riêng được. Xác minh cơ chế reset trên chính app banking. Với số tham chiếu/timestamp biến đổi, so sánh nhất quán giữa các màn hình thay vì hardcode.
- Dùng lại hạ tầng session, thiết bị, evidence, reporting khi phù hợp. Tách locator, screen flow, dữ liệu, assertion banking khỏi adapter Sauce Labs.
- Mỗi case truy ngược được về bước exploratory sinh ra nó. Lưu source test đọc được, evidence đủ để phân biệt lỗi app, lỗi locator, lỗi setup.
- Chạy lại suite banking từ trạng thái sạch, không model call, không API key, không persona. Sau khi sửa lỗi test, chạy lại bản cuối. Nếu tái hiện bug app, giữ FAIL và expected ban đầu.
- Entry point cuối (Lead tích hợp): powershell -ExecutionPolicy Bypass -File D:\Project\mobile-app-automation\scripts\run_tests.ps1 -App banking . Cung cấp apps\banking\app.json và apps\banking\tests\ đúng CONTRACT.md.

Báo cáo worker_done (tiếng Việt): app đã chọn (URL, commit, package, version, APK SHA-256, cách build); một flow cụ thể: đã nhập gì, expected tính thế nào, quan sát được gì trên emulator, test nào đã export; bảng case với verdict, run ID, đường dẫn evidence; bug/hạn chế/chưa thử; file đã tạo; blocker nếu có.
