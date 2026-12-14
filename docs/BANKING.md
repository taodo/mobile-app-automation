# BankAppDemo trên Android 13

## Nguồn và APK

| Mục | Giá trị |
| --- | --- |
| Upstream | [Mike-Banks/BankAppDemo](https://github.com/Mike-Banks/BankAppDemo) |
| Commit | [ba611a8fd1ce04ce033f1b0bdfd5d6ff1147aae4](https://github.com/Mike-Banks/BankAppDemo/tree/ba611a8fd1ce04ce033f1b0bdfd5d6ff1147aae4) |
| Giấy phép | MIT, bản gốc đi kèm APK tại `apk/banking/LICENSE-BankAppDemo.txt` |
| Package | `com.example.mikebanks.bankscorpfinancial` |
| Launcher | `com.example.mikebanks.bankscorpfinancial.LaunchActivity` |
| Version | `1.0 (1)` |
| APK | `apk/banking/bank-app-demo-1.0-1.apk` |
| SHA-256 | `daee0c5c73497a919c995d89975b249d7a6275ec6edc7f9d0027e12110afe89d` |
| SDK | JDK Temurin 17.0.21.1, Android compile SDK 33, Build Tools 34.0.0, min SDK 19, target SDK 27 |
| Gradle | Gradle 8.7 từ [Gradle distributions](https://downloads.gradle.org/distributions/gradle-8.7-bin.zip), kiểm tra bằng [SHA-256 công bố](https://downloads.gradle.org/distributions/gradle-8.7-bin.zip.sha256), AGP 8.5.2 |

APK build từ clone `_ref/BankAppDemo` bằng các thay đổi trong `apps/banking/android-build.patch`. Patch chuyển kho JCenter sang Maven Central, đặt namespace và dùng SDK và build tools hiện hữu. Cờ `android.nonFinalResIds=false` hỗ trợ các `switch` theo resource ID của Java upstream. Java, UI và mô hình giao dịch SQLite giữ nguyên theo commit đã ghi.

Để build từ một clone mới tại commit trong bảng, chạy từ workspace. Nếu dùng clone đã dựng ở workspace này, patch đã được áp dụng. Gradle debug signing key cục bộ được tạo dưới thư mục tooling. APK dựng mới bằng khóa khác sẽ có hash khác.

```powershell
. .\scripts\env.ps1
$bankingSource = Join-Path $Root '_ref\BankAppDemo'
$bankingPatch = Join-Path $Root 'apps\banking\android-build.patch'
git -C $bankingSource apply $bankingPatch
$env:GRADLE_USER_HOME = Join-Path $Root '.tools\banking-gradle\cache'
$env:JAVA_TOOL_OPTIONS = "-Duser.home=$Root\.tools\banking-gradle"
& "$Root\.tools\banking-gradle\gradle-8.7\bin\gradle.bat" -p $bankingSource --console=plain --no-daemon '-Pandroid.nonFinalResIds=false' :app:assembleDebug
Get-FileHash "$bankingSource\app\build\outputs\apk\debug\app-debug.apk" -Algorithm SHA256
```

## Ứng viên đã xét

- [JBR Bank Demo](https://github.com/gaber009/jbr-bank-demo/tree/c0d11625a58851ea7acb17b31069de08283d54aa) có Android `com.jbrbank.jbr_bank_demo` phiên bản `1.0.0 (1)`, tài khoản demo được xác thực cục bộ qua `MockApi` và SDK Dart `^3.11.4` (Flutter 3.41.6 gồm Dart 3.11.4). Màn `transfers_screen.dart` chỉ gọi `initiateTransfer` tại dòng 279. Hàm này bật `otpSent`, nhưng màn hình không đọc trạng thái đó và không gọi `confirmTransfer`. Chỉ `confirmTransfer` gán `completedTransfer`, điều kiện để hiển thị biên lai. Git snapshot cũng thiếu các script/JAR Gradle wrapper, và Flutter mặc định cần compile SDK 36 trong khi workspace có platform 33. Phân tích bằng source, chưa cài JBR.
- [mbanking-flutter](https://github.com/luridarmawan/mbanking-flutter/tree/5ea208c653b8dd73276fec3b6bd84bcd0709b5c4) có APK `1.0.4 (2004)`, package `com.mbankingflutter.android`, SHA-256 `a0e13bad5773cd36404d16f6b77143846024d0cf23f7e836bbc3c8b37326ba09`. AVD chỉ công bố ABI `x86_64` và từ chối APK chỉ có `arm64-v8a` với `INSTALL_FAILED_NO_MATCHING_ABIS`. Mã nguồn P2P gửi tham số rỗng và đọc dữ liệu trả lời từ hai JSON cố định. Hai fixture hiển thị người nhận và số tiền khác nhau, độc lập với form.
- [theishansharma/BasicBankingApp](https://github.com/theishansharma/BasicBankingApp/tree/860c89357eacd92edd1122c992c9cf9344e5ce31) có APK x86_64. `lib/transfermoney.dart` ghi trực tiếp vào các collection `customers` và `transactions` của Cloud Firestore. Đọc source, chưa cài hoặc gọi backend.


## Exploratory trực tiếp trên emulator

Run [20261213T1518053046740Z-exploratory](../evidence/runs/20261213T1518053046740Z-exploratory/run.json) trên `emulator-5580`, Android 13 / API 33 x86_64. Sau `pm clear` cho riêng package banking, tạo hồ sơ cục bộ `ReplayDemo` và mở `Cash (A1)` với $120.00, `Reserve (A2)` với $30.00. Từng bước ghi screenshot và UI hierarchy. Bước 1 ghi nhận một hộp thoại hệ thống cũ của My Demo App đang phủ lên giao diện. Sau khi đóng bằng Back, bước 2 ghi màn đăng nhập trống của banking và các bước 3–22 thực hiện setup.

| Quan sát | Thao tác, expected và actual | Evidence |
| --- | --- | --- |
| Rời form trước xác nhận | Nhập $19.50 từ Cash sang Reserve rồi chọn Accounts mà chưa bấm Confirm Transfer. Số dư giữ $120.00 và $30.00, mỗi lịch sử chỉ có khoản nạp ban đầu. Mở lại Transfer thấy ô số tiền trống. | [Form](../evidence/runs/20261213T1518053046740Z-exploratory/025-draft-cancelled-before-confirm.png), [Số dư](../evidence/runs/20261213T1518053046740Z-exploratory/028-accounts-after-cancel.xml), [Cash](../evidence/runs/20261213T1518053046740Z-exploratory/029-cash-history-after-cancel.xml), [Reserve](../evidence/runs/20261213T1518053046740Z-exploratory/031-reserve-history-after-cancel.xml), [Form mở lại](../evidence/runs/20261213T1518053046740Z-exploratory/034-verify-empty-draft.xml) |
| Xác nhận | Form hiển thị Cash, Reserve và 37.25 trước khi nhấn Confirm Transfer. Thao tác ghi sổ tức thì trên form, cập nhật số dư ở hai bộ chọn và hiện toast “Transfer of $37.25 successfully made”. | [Form trước xác nhận](../evidence/runs/20261213T1518053046740Z-exploratory/036-hide-amount-keyboard.png), [Toast](../evidence/runs/20261213T1518053046740Z-exploratory/037-confirm-transfer.png) |
| Biên lai | Sau xác nhận, app vẫn ở form Transfer. Hai màn Transactions cung cấp chi tiết giao dịch. App không có màn review, OTP, nút hủy hoặc màn biên lai riêng cho luồng này. | [Transfer sau xác nhận](../evidence/runs/20261213T1518053046740Z-exploratory/037-confirm-transfer.png), [Transactions](../evidence/runs/20261213T1518053046740Z-exploratory/040-cash-history-after-transfer.xml) |
| Số dư | Phí $0.00 theo `Profile.addTransferTransaction`. Expected Cash = $120.00 − $37.25 = $82.75. Expected Reserve = $30.00 + $37.25 = $67.25. Màn Accounts hiển thị cả hai số dư này, tổng $150.00. | [Accounts](../evidence/runs/20261213T1518053046740Z-exploratory/039-balances-after-transfer.xml) |
| Lịch sử | Hai tài khoản đều có đúng một dòng TRANSFER với “From: Cash (A1) - To: Reserve (A2)” và “Amount: $37.25”. Mã dòng quan sát là T2-T1 ở cả hai tài khoản và timestamp khớp ở độ phân giải UI. Mã dòng do mỗi tài khoản sinh theo lịch sử riêng. | [Cash](../evidence/runs/20261213T1518053046740Z-exploratory/040-cash-history-after-transfer.xml), [Reserve](../evidence/runs/20261213T1518053046740Z-exploratory/042-reserve-history-after-transfer.xml) |
| Reset | `pm clear com.example.mikebanks.bankscorpfinancial` sau khi ghi sổ đưa app về màn đăng nhập trống. Fixture replay dùng thao tác này trước từng case và tạo lại hồ sơ cùng tên qua UI. | [Màn login sau reset](../evidence/runs/20261213T1518053046740Z-exploratory/043-clean-after-posted-transfer.xml) |

- **Bug tái hiện:** chưa thấy trong hai luồng đã chạy.
- **Điểm nghi ngờ:** ô số tiền và nút Confirm Transfer vẫn khả dụng sau khi ghi sổ. Chưa thử nhấn xác nhận lặp để đánh giá nguy cơ tạo giao dịch lần hai.
- **Hạn chế demo:** chuyển tiền nội bộ giữa hai tài khoản trong một hồ sơ cục bộ. Phần thử nghiệm xác nhận kết quả qua số dư và lịch sử.
- **Chưa thử:** thay số tiền ngay trên cùng form, số tiền sai hoặc vượt số dư, lưu trạng thái qua khởi động lại, điều kiện mất nguồn hay thao tác đồng thời.


## Replay pytest/Appium

```powershell
powershell -ExecutionPolicy Bypass -File D:\Project\mobile-app-automation\scripts\run_tests.ps1 -App banking
```

Bản cuối chạy trên AVD API 33, trả exit 0, `2 passed`, `ai_involved=false` và `model_calls=0`. Appium dùng port 4741. Mỗi case tạo lại hồ sơ và hai tài khoản, thiết lập kỳ vọng từ số dư ban đầu và số tiền đã nhập, rồi đọc UI từ package banking. Replay xác minh mã dòng lịch sử có định dạng của tài khoản và timestamp nhất quán giữa hai màn. Nhật ký đầu tiên [20261213T1521396333692Z-replay](../evidence/runs/20261213T1521396333692Z-replay/summary.json) có hai lỗi locator Appium do truy vấn cha bằng XPath giới hạn ngữ cảnh. Bản cuối nhóm thông tin từng dòng trong cùng UI hierarchy và giữ nguyên expected.

| Case | Verdict | Run ID | Evidence chính |
| --- | --- | --- | --- |
| `test_transfer_updates_both_balances_and_histories` | PASS | `20261213T1523113440188Z-replay` | [Số dư](../evidence/runs/20261213T1523113440188Z-replay/034-balances-in-account-overview.xml), [Cash](../evidence/runs/20261213T1523113440188Z-replay/036-Cash-history.xml), [Reserve](../evidence/runs/20261213T1523113440188Z-replay/038-Reserve-history.xml), [Nhật ký expected/actual](../evidence/runs/20261213T1523113440188Z-replay/steps.jsonl) |
| `test_leaving_unconfirmed_transfer_preserves_balances_and_histories` | PASS | `20261213T1523113440188Z-replay` | [Số dư](../evidence/runs/20261213T1523113440188Z-replay/079-balances-in-account-overview.xml), [Cash](../evidence/runs/20261213T1523113440188Z-replay/081-Cash-history.xml), [Reserve](../evidence/runs/20261213T1523113440188Z-replay/084-Reserve-history.xml), [Form trống](../evidence/runs/20261213T1523113440188Z-replay/088-reopened-transfer-has-no-draft-amount.xml) |

[Mã test và liên kết về bước khám phá](../apps/banking/tests/test_transfers.py), [summary.json](../evidence/runs/20261213T1523113440188Z-replay/summary.json), [run.json](../evidence/runs/20261213T1523113440188Z-replay/run.json), [báo cáo learner](../evidence/reports/banking/report-20261213T1523113440188Z-replay.md).

Các file bàn giao gồm `apps/banking/app.json`, `apps/banking/runtime.py`, `apps/banking/screens.py`, `apps/banking/explore.py`, `apps/banking/tests/conftest.py`, `apps/banking/tests/test_transfers.py`, `apps/banking/android-build.patch`, APK và giấy phép MIT trong `apk/banking/`, cùng schema và ảnh/XML trong các run trên. Thư mục `_ref` giữ clone tham chiếu tách khỏi automation.

Chạy riêng với `-Filter test_transfer_updates_both_balances_and_histories` cũng PASS, exit 0 trong [20261213T1525150086774Z-replay](../evidence/runs/20261213T1525150086774Z-replay/summary.json). Chạy riêng với `-Filter test_leaving_unconfirmed_transfer_preserves_balances_and_histories` cũng PASS, exit 0 trong [20261213T1526156600905Z-replay](../evidence/runs/20261213T1526156600905Z-replay/summary.json).

## M1 — Suite `transfer_validation`

Mỗi case bắt đầu bằng reset riêng package BankAppDemo trên `emulator-5580` chạy Android 13 (API 33). Fixture đăng nhập hồ sơ demo `ReplayDemo` và tạo Cash (A1) với $120.00, Reserve (A2) với $30.00 qua UI. Hướng chuyển luôn từ Cash sang Reserve. Mỗi lịch sử bắt đầu với khoản nạp mở tài khoản tương ứng. APK BankAppDemo 1.0 (1) có SHA-256 như bảng đầu trang.

| Case | Thao tác và kỳ vọng độc lập | Quan sát trên emulator | Bước khám phá |
| --- | --- | --- | --- |
| BANK-003 | Nhập $37.25, xác nhận thành công rồi bấm lại Confirm Transfer ngay trên cùng form. **Quy tắc QA, owner đã duyệt cho app demo này (14/12/2026):** một draft đã hoàn tất không được ghi sổ quá một lần. Kỳ vọng Cash $82.75, Reserve $67.25 và đúng một dòng chuyển $37.25 mỗi bên. | Form giữ $37.25 và nút xác nhận. Cả hai lần đều hiện thông báo thành công. Cash $45.50 và Reserve $104.50. Mỗi lịch sử có hai dòng $37.25 (`T2-T1`, `T3-T2`). **Lỗi sản phẩm (`FAIL_PRODUCT`) theo quy tắc đã duyệt.** | [35 Lần xác nhận thứ hai](../evidence/acceptance/banking/m1-transfer-validation/20261214T0034199094232Z-exploratory/035-transfer-confirmation-feedback.xml), [38 Số dư](../evidence/acceptance/banking/m1-transfer-validation/20261214T0034199094232Z-exploratory/038-account-overview-balances.xml), [40 Cash](../evidence/acceptance/banking/m1-transfer-validation/20261214T0034199094232Z-exploratory/040-Cash-history.xml), [42 Reserve](../evidence/acceptance/banking/m1-transfer-validation/20261214T0034199094232Z-exploratory/042-Reserve-history.xml) |
| BANK-004 | Nhập $0.00 rồi xác nhận. `TransferFragment.confirmTransfer` yêu cầu tối thiểu $0.01. Kỳ vọng thông báo mức tối thiểu, giữ nguyên số dư và khoản nạp ban đầu. | Hiện “The minimum amount for a transfer is $0.01”. Cash $120.00, Reserve $30.00 và mỗi lịch sử chỉ có khoản nạp ban đầu. **Đạt.** | [75 Thông báo](../evidence/acceptance/banking/m1-transfer-validation/20261214T0034199094232Z-exploratory/075-transfer-confirmation-feedback.xml), [78 Số dư](../evidence/acceptance/banking/m1-transfer-validation/20261214T0034199094232Z-exploratory/078-account-overview-balances.xml), [80 Cash](../evidence/acceptance/banking/m1-transfer-validation/20261214T0034199094232Z-exploratory/080-Cash-history.xml), [82 Reserve](../evidence/acceptance/banking/m1-transfer-validation/20261214T0034199094232Z-exploratory/082-Reserve-history.xml) |
| BANK-005 | Đặt focus vào ô trống, nhấn Minus rồi số 1 để kiểm tra ô vẫn nhận chữ số. `fragment_transfer.xml` đặt `numberDecimal` không có cờ nhập dấu. Kỳ vọng dấu bị lọc và chưa phát sinh giao dịch. | Sau Minus ô vẫn hiện “Transfer Amount”. Sau phím số ô hiển thị 1. Rời form với chữ số đối chứng và kiểm tra Cash $120.00, Reserve $30.00 cùng các khoản nạp ban đầu. **Đạt đối với thao tác phím đã thử.** | [112 Minus](../evidence/acceptance/banking/m1-transfer-validation/20261214T0034199094232Z-exploratory/112-amount-after-Minus-key.xml), [113 Chữ số](../evidence/acceptance/banking/m1-transfer-validation/20261214T0034199094232Z-exploratory/113-amount-after-digit-control.xml), [116 Số dư](../evidence/acceptance/banking/m1-transfer-validation/20261214T0034199094232Z-exploratory/116-account-overview-balances.xml), [118 Cash](../evidence/acceptance/banking/m1-transfer-validation/20261214T0034199094232Z-exploratory/118-Cash-history.xml), [120 Reserve](../evidence/acceptance/banking/m1-transfer-validation/20261214T0034199094232Z-exploratory/120-Reserve-history.xml) |
| BANK-006 | Nhập $120.01 rồi xác nhận. `TransferFragment.confirmTransfer` chặn số tiền lớn hơn số dư tài khoản gửi. Kỳ vọng báo thiếu tiền, giữ nguyên số dư và lịch sử. | Hiện thông báo thiếu tiền cho Cash ($120.00). Số dư vẫn $120.00 và $30.00. Hai lịch sử chỉ có các khoản nạp ban đầu. **Đạt.** | [153 Thông báo](../evidence/acceptance/banking/m1-transfer-validation/20261214T0034199094232Z-exploratory/153-transfer-confirmation-feedback.xml), [156 Số dư](../evidence/acceptance/banking/m1-transfer-validation/20261214T0034199094232Z-exploratory/156-account-overview-balances.xml), [158 Cash](../evidence/acceptance/banking/m1-transfer-validation/20261214T0034199094232Z-exploratory/158-Cash-history.xml), [160 Reserve](../evidence/acceptance/banking/m1-transfer-validation/20261214T0034199094232Z-exploratory/160-Reserve-history.xml) |
| BANK-007 | Nhập đúng số dư $120.00 rồi xác nhận. `TransferFragment.confirmTransfer` cho phép số tiền bằng số dư. `Profile.addTransferTransaction` cộng/trừ đúng số tiền, nên phí là $0.00. Kỳ vọng Cash $0.00, Reserve $150.00, mỗi bên một dòng chuyển $120.00. | Cash $0.00, Reserve $150.00. Cả hai lịch sử có một dòng chuyển $120.00 đúng hướng, cùng mã hiển thị và timestamp. **Đạt.** | [193 Thông báo](../evidence/acceptance/banking/m1-transfer-validation/20261214T0034199094232Z-exploratory/193-transfer-confirmation-feedback.xml), [196 Số dư](../evidence/acceptance/banking/m1-transfer-validation/20261214T0034199094232Z-exploratory/196-account-overview-balances.xml), [198 Cash](../evidence/acceptance/banking/m1-transfer-validation/20261214T0034199094232Z-exploratory/198-Cash-history.xml), [200 Reserve](../evidence/acceptance/banking/m1-transfer-validation/20261214T0034199094232Z-exploratory/200-Reserve-history.xml) |
| BANK-008 | Ghi sổ $37.25, đóng tiến trình banking, mở lại và đăng nhập cùng hồ sơ. `TransferFragment.confirmTransfer` ghi hai số dư và hai bản ghi lịch sử vào SQLite. Kỳ vọng Cash $82.75, Reserve $67.25 và các dòng lịch sử giữ nguyên. | Trước và sau khi mở lại đều thấy Cash $82.75, Reserve $67.25 và mỗi bên một dòng $37.25 có cùng thông tin như trước khi đóng app. **Đạt.** | [236 Trước khởi động lại](../evidence/acceptance/banking/m1-transfer-validation/20261214T0034199094232Z-exploratory/236-account-overview-balances.xml), [242 Đăng nhập lại](../evidence/acceptance/banking/m1-transfer-validation/20261214T0034199094232Z-exploratory/242-banking-login-after-relaunch.xml), [246 Số dư sau mở lại](../evidence/acceptance/banking/m1-transfer-validation/20261214T0034199094232Z-exploratory/246-account-overview-balances.xml), [248 Cash](../evidence/acceptance/banking/m1-transfer-validation/20261214T0034199094232Z-exploratory/248-Cash-history.xml), [250 Reserve](../evidence/acceptance/banking/m1-transfer-validation/20261214T0034199094232Z-exploratory/250-Reserve-history.xml) |

Run khám phá [20261214T0034199094232Z-exploratory](../evidence/acceptance/banking/m1-transfer-validation/20261214T0034199094232Z-exploratory/run.json) ghi [nhật ký thao tác](../evidence/acceptance/banking/m1-transfer-validation/20261214T0034199094232Z-exploratory/steps.jsonl) và [quan sát có cấu trúc](../evidence/acceptance/banking/m1-transfer-validation/20261214T0034199094232Z-exploratory/summary.json). Các file XML của màn Transactions lưu toàn bộ dòng hiển thị, gồm cả khoản nạp mở tài khoản.

| Case | Verdict replay | Run ID | Evidence chính |
| --- | --- | --- | --- |
| BANK-003 | FAIL_PRODUCT, FAIL_PRODUCT | [20261214T0040269749809Z-replay](../evidence/acceptance/banking/m1-transfer-validation/20261214T0040269749809Z-replay/run.json), [20261214T0046120016555Z-replay](../evidence/acceptance/banking/m1-transfer-validation/20261214T0046120016555Z-replay/run.json) | [43 đối chiếu](../evidence/acceptance/banking/m1-transfer-validation/20261214T0040269749809Z-replay/043-one-completed-draft-posts-once-on-each-side.xml), [40 Cash history](../evidence/acceptance/banking/m1-transfer-validation/20261214T0040269749809Z-replay/040-Cash-history.xml), [42 Reserve history](../evidence/acceptance/banking/m1-transfer-validation/20261214T0040269749809Z-replay/042-Reserve-history.xml), [43 đối chiếu](../evidence/acceptance/banking/m1-transfer-validation/20261214T0046120016555Z-replay/043-one-completed-draft-posts-once-on-each-side.xml), [40 Cash history](../evidence/acceptance/banking/m1-transfer-validation/20261214T0046120016555Z-replay/040-Cash-history.xml), [42 Reserve history](../evidence/acceptance/banking/m1-transfer-validation/20261214T0046120016555Z-replay/042-Reserve-history.xml) |
| BANK-004 | PASS | [20261214T0040269749809Z-replay](../evidence/acceptance/banking/m1-transfer-validation/20261214T0040269749809Z-replay/run.json) | [85 đối chiếu](../evidence/acceptance/banking/m1-transfer-validation/20261214T0040269749809Z-replay/085-transfer-feedback.xml), [76 transfer confirmation feedback](../evidence/acceptance/banking/m1-transfer-validation/20261214T0040269749809Z-replay/076-transfer-confirmation-feedback.xml) |
| BANK-005 | PASS | [20261214T0040269749809Z-replay](../evidence/acceptance/banking/m1-transfer-validation/20261214T0040269749809Z-replay/run.json) | [126 đối chiếu](../evidence/acceptance/banking/m1-transfer-validation/20261214T0040269749809Z-replay/126-digit-key-enters-an-unsigned-amount.xml), [115 amount after Minus key](../evidence/acceptance/banking/m1-transfer-validation/20261214T0040269749809Z-replay/115-amount-after-Minus-key.xml) |
| BANK-006 | PASS | [20261214T0040269749809Z-replay](../evidence/acceptance/banking/m1-transfer-validation/20261214T0040269749809Z-replay/run.json) | [168 đối chiếu](../evidence/acceptance/banking/m1-transfer-validation/20261214T0040269749809Z-replay/168-transfer-feedback.xml), [159 transfer confirmation feedback](../evidence/acceptance/banking/m1-transfer-validation/20261214T0040269749809Z-replay/159-transfer-confirmation-feedback.xml) |
| BANK-007 | PASS | [20261214T0040269749809Z-replay](../evidence/acceptance/banking/m1-transfer-validation/20261214T0040269749809Z-replay/run.json) | [216 đối chiếu](../evidence/acceptance/banking/m1-transfer-validation/20261214T0040269749809Z-replay/216-timestamp-agrees-across-account-histories.xml), [204 account overview balances](../evidence/acceptance/banking/m1-transfer-validation/20261214T0040269749809Z-replay/204-account-overview-balances.xml) |
| BANK-008 | PASS | [20261214T0040269749809Z-replay](../evidence/acceptance/banking/m1-transfer-validation/20261214T0040269749809Z-replay/run.json) | [275 đối chiếu](../evidence/acceptance/banking/m1-transfer-validation/20261214T0040269749809Z-replay/275-posted-balances-and-history-survive-relaunch.xml), [266 banking login after relaunch](../evidence/acceptance/banking/m1-transfer-validation/20261214T0040269749809Z-replay/266-banking-login-after-relaunch.xml) |

Replay chạy trực tiếp bằng pytest/Appium với `MDA_SERIAL=emulator-5580`, `MDA_APPIUM=http://127.0.0.1:4741` và `MDA_RUN_DIR` riêng cho mỗi lần. Replay metadata ghi `ai_involved=false` và `model_calls=0`.
`apps/banking/tests/test_transfer_validation.py` dùng marker `case` và `origin` để liên kết case với run khám phá và các bước ở bảng. [Mã kiểm thử](../apps/banking/tests/test_transfer_validation.py).

Suite dùng lại fixture `bank`, thiết lập hồ sơ/tài khoản, điều hướng, xác minh giao dịch và ghi evidence sẵn có trong `BankingScreen` và banking runtime. Phần thêm ở phía banking gồm driver khám phá, sáu test độc lập, đọc toast và lịch sử đầy đủ, thử nhập dấu, xác nhận lại và mở lại app. Suite dùng cùng cơ chế framework hiện có.

### Câu hỏi mở

- BANK-003 cần xác nhận chính sách chống ghi trùng ở cấp sản phẩm. Test dùng quy tắc QA một draft đã hoàn tất chỉ ghi sổ một lần. Sản phẩm cần quyết định trải nghiệm khi người dùng muốn chủ động tạo một giao dịch khác với cùng thông tin.
- BANK-005 mới kiểm tra phím Minus và phím số đối chứng trên emulator. Hành vi dán chuỗi hoặc dùng IME khác chưa được kiểm tra.
