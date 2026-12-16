# UAT M6 trên Windows

Mục tiêu là kiểm tra công việc hằng ngày của QA. Dùng bản RC cục bộ đã chuẩn bị trên D: với APK demo và bản sao profile API Demos. Các lệnh dưới đây tắt AI theo mặc định. Không cần key.

## Chuẩn bị

Dùng PowerShell mới. Dừng nếu emulator-5580 đang được phiên khác sử dụng. Runner sẽ khởi động bản sao AVD. Chỉ dùng dữ liệu thử vì runner đặt lại ứng dụng và `fresh` gỡ bản đã cài.

```powershell
Set-Location D:\Project\mobile-app-automation-m6-rc
Set-ExecutionPolicy -Scope Process Bypass
$env:MDA_AVD_HOME = 'D:\Project\mobile-app-automation\.cache\m6\avd'
$env:MDA_JAVA_HOME = 'D:\Project\mobile-app-automation-m6\.tools\jdk'
& D:\Android\Sdk\platform-tools\adb.exe devices
Get-ChildItem apps\*\app.json | Select-Object DirectoryName
```

Sau khi xác nhận cổng 5580 trống, mở AVD có cửa sổ và chờ màn hình Android hoạt động.

```powershell
.\scripts\start_emulator.ps1 -ShowWindow
```

Khi khởi động nguội, nếu Android báo **System UI isn't responding**, chọn **Wait**. Nếu hộp thoại của chính System UI lặp lại trên máy thử, chọn **Close app** để Android khởi động lại System UI. Chờ máy phản hồi ổn định trước khi chạy. Nếu run đã bị chặn, giữ lại run ID và ảnh lỗi rồi mới chạy lại. Không bỏ qua hộp thoại crash của ứng dụng đang kiểm thử.

## Duyệt và chạy lại case

**Quy tắc nghiệp vụ là tùy chọn.** QA có thể nhập APK và chạy discovery trên profile mới mà không truyền `-Rules`. Profile cũ vẫn dùng quy tắc đã lưu. Nếu chưa có căn cứ cho kết quả mong đợi, giữ `| PENDING` cho đến khi QA xác nhận độc lập rồi đổi thành `| QA`. `-Export` bỏ qua case còn `PENDING` dù đã đặt `status: approved`.

```powershell
Get-Content apps\apidemos\review.md -Encoding UTF8
.\scripts\onboard.ps1 -App apidemos -Export
.\scripts\run_tests.ps1 -App apidemos -ListCases
.\scripts\run_tests.ps1 -App apidemos
$LASTEXITCODE
Get-Content evidence\report.md -Encoding UTF8 -First 25
```

Chỉ APIDEMOS-001 và 004 được xuất. Cả hai PASS, exit 0, 0 request model. Giữ nguyên 002, 003 và 005 chờ làm rõ. Để thử riêng một case dùng `.\scripts\run_tests.ps1 -App apidemos -Case APIDEMOS-001`. [Hướng dẫn M5](UAT_M5_VI.md) có ví dụ nhập APK, quy tắc và bổ sung case. Không cần chạy discovery có phí.

## Phân biệt lỗi ứng dụng và lỗi chạy

```powershell
.\scripts\run_tests.ps1 -App banking -InstallMode fresh
.\scripts\run_tests.ps1 -App banking -Case BANK-003
.\scripts\run_tests.ps1 -App banking -Persona all
.\scripts\run_tests.ps1 -App saucelabs
```

Đọc dòng RESULT và mở `evidence\report.md` sau từng lệnh. Đối chiếu app, build, case, thời gian, số request và ảnh trong `evidence\runs\<run_id>`.

- Banking mặc định có 2 PASS. BANK-003 ghi sổ hai lần, exit 1.
- Ba persona có tổng cộng 3 PASS và BANK-P01 báo nút thêm tài khoản thiếu nhãn, exit 1. Đây là kiểm tra UI tự động.
- Sauce có 2 PASS, sai số lượng và hai crash, exit 1.
- Nếu exit 2, ghi lại lỗi đầu tiên cùng run ID nếu có. Lỗi trước khi chạy có thể để lại báo cáo của lần trước.

## Dùng lại regression cho APK mới

Chạy sau Banking 1.0 ở trên. Lệnh thứ hai kiểm tra lưu dữ liệu độc lập, bắt đầu bằng cài mới 1.0 rồi nâng lên 1.1.

```powershell
.\scripts\run_tests.ps1 -App banking -Case BANK-001 -Apk .\apk\banking\bank-app-demo-1.1-2.apk -InstallMode upgrade
.\scripts\upgrade_check.ps1 -App banking
```

BANK-001 PASS trên 1.1 (2). Kiểm tra nâng cấp riêng phải giữ Cash 82.75, Reserve 67.25 và hai dòng lịch sử. Khi quay về 1.0 dùng `-InstallMode fresh` trên AVD thử.

Khi xong, kiểm tra đường dẫn trả về đúng thư mục AVD thử bên trên và không còn ai sử dụng trước khi tắt.

```powershell
& D:\Android\Sdk\platform-tools\adb.exe -s emulator-5580 emu avd path
& D:\Android\Sdk\platform-tools\adb.exe -s emulator-5580 emu kill
```

Gửi lại quyết định chấp nhận hoặc run ID và điểm sai khác. M6 vẫn cần owner phê duyệt trước khi tích hợp.
