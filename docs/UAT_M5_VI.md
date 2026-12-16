# UAT M5 — Onboard APK mới và thêm case

Không cần sửa code. Mọi lệnh chạy trong PowerShell:

```powershell
cd D:\Project\mobile-app-automation
```

## Luồng A — APK mới, profile trắng

**Quy tắc nghiệp vụ là tùy chọn khi nhập APK và chạy discovery.** Với profile mới, bạn có thể bỏ phần tạo `rules.txt` ở bước 1 và bỏ `-Rules .cache\uat-m5\rules.txt` ở bước 2. Bước 3 vẫn chạy được. Với profile cũ, bỏ `-Rules` vẫn dùng các quy tắc đã lưu.

1. Ví dụ tạo file quy tắc và dữ liệu demo:

```powershell
New-Item -ItemType Directory -Force D:\Project\mobile-app-automation\.cache\uat-m5 | Out-Null
@'
# một quy tắc mỗi dòng: RULE <ID> [topic=<chủ đề>] [build=<versionName>]: <nội dung>
RULE LOGIN-01: Người dùng đã tạo hồ sơ đăng nhập đúng thì thấy màn hình chào (txt_welcome).
RULE LOGIN-02: Đăng nhập với tài khoản chưa tồn tại bị từ chối: vẫn ở màn hình đăng nhập, không vào màn hình chào.
RULE PWD-01 topic=password-length: Mật khẩu tối thiểu 8 ký tự.
RULE PWD-02 topic=password-length build=1.0: Mật khẩu tối thiểu 6 ký tự.
'@ | Set-Content -Encoding UTF8 .cache\uat-m5\rules.txt
@'
first=Owner
last=Tester
country=Canada
user=OwnerDemo
password=OwnerPass123
'@ | Set-Content -Encoding UTF8 .cache\uat-m5\data.txt
```

2. Tạo profile trắng `bankdemo` từ APK, chưa dùng AI:

```powershell
.\scripts\onboard.ps1 -App bankdemo -Apk apk\banking\bank-app-demo-1.0-1.apk -Rules .cache\uat-m5\rules.txt -Data .cache\uat-m5\data.txt
```

Kỳ vọng: tạo `apps\bankdemo\app.json`, `apps\bankdemo\data.txt`, `apps\bankdemo\rules\rules.txt`,
`apps\bankdemo\review.md` (chỉ có ví dụ). Nếu bỏ `-Rules`, không cần có `rules.txt` trong profile. Exit 0.

3. Khám phá bằng Hermes Agent thật (tốn phí API, tối đa 25 request mặc định; key lấy từ cấu hình Hermes như M3):

```powershell
.\scripts\onboard.ps1 -App bankdemo -Charter "Đăng nhập: tài khoản chưa có bị từ chối, tạo hồ sơ rồi đăng nhập" -AI -Provider openai
```

Kỳ vọng: in `Discovery run: <run>-exploratory`, số lần gọi Hermes và số request model, rồi danh sách case mới trong
`apps\bankdemo\review.md`. Discovery cài lại app trên emulator test (dữ liệu app bị xóa). Nếu thiếu key, provider lỗi
hoặc hết giới hạn, lệnh vẫn kết thúc và giữ phần đã khám phá.

4. Mở `apps\bankdemo\review.md` và đọc từng case:
   - `precondition:` ghi điều kiện ban đầu để QA kiểm tra. Khi chạy độc lập, case cần đủ bước từ lúc mở app.
     Các dòng `expect` được kiểm tra sau bước cuối cùng.
   - `step:` là thao tác; `{user}` là tên trong `data.txt`, giá trị thật không bao giờ gửi cho model.
   - Mọi kỳ vọng do AI đề xuất đều bắt đầu bằng `PENDING`; AI không tự tạo được kỳ vọng xuất được.
   - `| PENDING rule LOGIN-01 (rules.txt:2)`: AI dẫn quy tắc LOGIN-01. Nếu đúng, xóa chữ `PENDING` (còn
     `| rule LOGIN-01 (rules.txt:2)`).
   - `| PENDING`: chưa có căn cứ (ví dụ chữ chỉ thấy trên màn hình). Giữ `PENDING` đến khi QA kiểm tra độc lập rồi đổi thành `| QA`. Chỉ đổi `status: approved` vẫn chưa xuất được case.
   - `question:` là điều cần bạn quyết định (ví dụ hai quy tắc PWD-01/PWD-02 mâu thuẫn). Xóa dòng sau khi quyết.
   - `observed:` và `hermes:` chỉ để tham khảo, không phải kỳ vọng.
   - Đổi `status: pending` thành `status: approved` cho case muốn giữ.

5. Xuất và chạy với AI tắt:

```powershell
.\scripts\onboard.ps1 -App bankdemo -Export
.\scripts\run_tests.ps1 -App bankdemo -ListCases
.\scripts\run_tests.ps1 -App bankdemo -Case BANKDEMO-001
.\scripts\run_tests.ps1 -App bankdemo
```

Kỳ vọng: mỗi case duyệt thành `apps\bankdemo\tests\test_bankdemo_00N.py`; case còn PENDING hoặc `question:` bị
bỏ qua kèm lý do. Báo cáo ghi `Gọi AI: 0`. Chạy `-Export` lần nữa: các case báo `unchanged`; file test bạn đã sửa tay
được giữ nguyên (`kept-edited`).

Từ M6, chạy lại `-Export` sau khi rút duyệt hoặc xóa case để gỡ case khỏi danh sách chạy. File vẫn còn trên đĩa. Xuất lại các case cũ dùng quy tắc theo phiên bản để bổ sung `rule_build`. Kiểm tra thủ công file đã sửa tay, nhất là khi đã xóa dòng nhận diện file sinh tự động. `-Charter` cần `-AI`.

6. Kiểm kỳ vọng bị lệch: trong `review.md` sửa giá trị một dòng `expect text ... = ...` của case đã duyệt thành chữ
khác, `-Export` (file chưa sửa tay sẽ được tạo lại), chạy lại case đó. Kỳ vọng: FAIL (lỗi sản phẩm), exit 1, báo cáo
ghi expected là giá trị của bạn và observed là chữ trên màn hình.

## Khi soạn case bị lỗi — soạn lại từ run đã khám phá

Nếu discovery in `Case drafting failed: ...` (exit 2), các bước đã khám phá vẫn được giữ. Lệnh sau chỉ soạn case
từ run API Demos đã lưu, không cài lại APK hay khởi động emulator. Dùng cửa sổ PowerShell đã cấu hình OpenAI
như khi khám phá. Lần soạn mới có phí API.

```powershell
.\scripts\onboard.ps1 -App apidemos -FromRun 20261215T035233954430Z-exploratory -AI -Provider openai -Model gpt-6-luna
```

Owner đã chạy thành công lệnh trên với GPT-6 Luna. Lần soạn lại tạo 5 đề xuất với 1 request và 8.504 token.
Hai case APIDEMOS-001 và APIDEMOS-004 đã được duyệt, xuất và chạy đạt với AI tắt. Ba case còn lại vẫn chờ QA.
Không cần chạy lại lệnh để xem các đề xuất đã lưu.

Mở `apps\apidemos\review.md` và kiểm tra từng kỳ vọng
`PENDING` theo quy tắc hoặc căn cứ độc lập. Chẳng hạn, chỉ thấy hộp thoại biến mất chưa đủ chứng minh Cancel
không xác nhận hành động. Giữ câu hỏi mở nếu chưa có căn cứ.

Run có thêm `discovery-retry-1.json` và `hermes-N.json`. File `discovery.json` gốc không đổi. Khi đã có đề xuất,
chạy lại sẽ báo `model requests: 0` và không thêm case trùng. Bỏ `-AI` để chỉ đọc bản soạn đã có. Nếu chưa có
case, xem lý do trên màn hình trước khi thử lại.

Dòng usage ghi `21 confirmed model request(s), 1 invocation(s) with unknown usage` khi có lần gọi Hermes không báo
số request: con số đó là phần đã xác nhận, không phải tổng.

## Luồng B — thêm case vào app đã có

1. Tạo file duyệt cho Banking (nếu chưa có):

```powershell
.\scripts\onboard.ps1 -App banking
```

2. Thêm vào cuối `apps\banking\review.md` (copy, sửa nếu muốn):

```
## CASE BANKING-001: Mật khẩu xác nhận khác thì không tạo hồ sơ
status: approved
goal: QA viết: hồ sơ không được tạo khi mật khẩu xác nhận khác mật khẩu.
step: tap id=btn_create_account
step: type id=edt_first_name | Qa
step: type id=edt_last_name | Author
step: type id=edt_country | Canada
step: type id=edt_username | QaAuthor
step: type id=edt_password | QaPass123
step: type id=edt_password_confirm | QaPass999
step: tap id=btn_create_account
expect visible id=edt_password_confirm | QA
expect absent id=btn_login | QA
```

3. Xuất, chạy riêng case mới, rồi chạy lại suite cũ:

```powershell
.\scripts\onboard.ps1 -App banking -Export
.\scripts\run_tests.ps1 -App banking -Case BANKING-001
.\scripts\run_tests.ps1 -App banking
```

Kỳ vọng: BANKING-001 PASS; suite mặc định Banking vẫn 2 PASS. Case mới nằm trong suite `qa`, không vào suite mặc định.

## Đọc kết quả

- Báo cáo mỗi lần chạy: `evidence\runs\<run>\` và `evidence\report.md`.
- Discovery: `evidence\runs\<run>-exploratory\discovery.json` (các bước, lý do dừng, đề xuất) và `hermes-N.json`.
- Dọn sau UAT (tùy chọn): xóa `apps\bankdemo`, `apps\banking\review.md`, `apps\banking\tests\test_banking_001.py`
  và hoàn tác `apps\banking\app.json` bằng `git checkout -- apps\banking\app.json`.
