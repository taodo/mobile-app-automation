# Bàn giao M1 — Reusable Automation Core (2026-12-14)

**Trạng thái đề xuất: READY_FOR_OWNER_UAT** (đã implement, test, review). Chưa merge vào `main`, chưa push, chưa release.

## 1. Vai trò và model thực tế

| Vai trò | Model | Việc |
| --- | --- | --- |
| Lead | `claude-sonnet-5-5` (ưu tiên là Opus 5.5 nhưng Lead không tự đổi được model) | hợp đồng, tích hợp, vá ABI và 3 lỗi review, nghiệm thu |
| Worker A | `claude-sonnet-5-5` | runner, suite/case, APK, upgrade, Hermes, sửa addendum |
| Worker B | `gpt-6.2-sol` | khám phá banking, suite `transfer_validation`, review độc lập |

## 2. Git

- Nhánh: `feature/m1-reusable-automation-core`, tạo từ `origin/main` `f32a6ea` (local `main` vẫn ở `4ba9837`, chậm 1 commit).
- Commit code: `bb2ddbf`, `5f84e07`, `e44de64`, `c320009`; sau đó là commit tài liệu. Đích tích hợp: `main`.
- Chưa commit: thay đổi do các lần chạy trong `evidence/` và `memory/` (đã được track trên GitHub từ trước, tôi không
  gỡ). `.gitignore` nay chặn file mới ở hai thư mục này. Link evidence trong tài liệu trỏ tới file chỉ có trên máy này.
- APK không commit (`apk/` bị ignore).

## 3. Đã làm theo yêu cầu

| Mục | Kết quả |
| --- | --- |
| M1.1–1.2 | Mỗi app một `apps/<app>/app.json` (package, APK, SHA-256, suite, port). Giữ lệnh cũ và exit 0/1/2 |
| M1.3 | `-Apk`, `-InstallMode default/fresh/upgrade`; kiểm package, minSdk, ABI trước khi cài; ghi SHA-256 đọc từ máy |
| M1.4 | Sauce rồi banking liên tiếp; đóng hộp thoại crash cũ; lịch sử tách theo app và build |
| M1.5 | `-Suite`, `-Case`, `-ListSuites`, `-ListCases`; lựa chọn sai thoát 2 trước khi đụng thiết bị; case không chọn không bị so sánh |
| M1.6 | Suite `transfer_validation` (BANK-003..008) dùng lại screen, fixture, assertion có sẵn |

## 4. Lệnh

Chạy trong `D:\Project\mobile-app-automation`, tiền tố `powershell -ExecutionPolicy Bypass -File scripts\run_tests.ps1`.

| Việc | Tham số |
| --- | --- |
| Regression mặc định | (không) · `-App banking` |
| Liệt kê suite / case | `-App banking -ListSuites` · `-App banking -ListCases` |
| Một suite | `-App banking -Suite transfer_validation` |
| Một case | `-App banking -Case BANK-003` |
| Tất cả | `-App banking -Suite all` |
| Cài mới | `-App banking -InstallMode fresh` |
| Upgrade giữ dữ liệu | `-App banking -Apk <apk mới> -InstallMode upgrade` |
| Kiểm dữ liệu sống sót qua upgrade | `scripts\upgrade_check.ps1` (script riêng) |

## 5. Danh sách test và verdict

| App | Suite | Case | Mục tiêu | Verdict |
| --- | --- | --- | --- | --- |
| Sauce | purchase | SAUCE-001 | sửa giỏ hàng | PASS |
| Sauce | purchase | SAUCE-002 | review đơn khi đổi số lượng | PASS |
| Sauce | purchase | SAUCE-003 | chọn 1 thì giỏ có 1 | FAIL_PRODUCT (nhận 10) |
| Sauce | purchase | SAUCE-004 | mở sản phẩm thứ 2 | FAIL_PRODUCT (NullPointerException) |
| Sauce | purchase | SAUCE-005 | mở sản phẩm thứ 7 | FAIL_PRODUCT (ArrayIndexOutOfBoundsException) |
| Banking | transfer | BANK-001 | chuyển tiền cập nhật hai bên | PASS |
| Banking | transfer | BANK-002 | bỏ dở form không ghi sổ | PASS |
| Banking | transfer_validation | BANK-003 | Confirm lần hai | **FAIL_PRODUCT** |
| Banking | transfer_validation | BANK-004 | số tiền 0 | PASS |
| Banking | transfer_validation | BANK-005 | phím Minus | PASS |
| Banking | transfer_validation | BANK-006 | vượt số dư | PASS |
| Banking | transfer_validation | BANK-007 | đúng bằng số dư | PASS |
| Banking | transfer_validation | BANK-008 | còn dữ liệu sau khi mở lại app | PASS |

## 6. Phát hiện mới

**BANK-003:** sau khi chuyển $37.25 thành công, form vẫn giữ nút Confirm; bấm lại thì ghi sổ lần nữa: Cash $45.50
thay vì $82.75, mỗi bên hai dòng lịch sử. Tái hiện ở mọi lần chạy. Evidence: `docs/BANKING.md` và
`evidence/runs/20261214T0202118459149Z-replay`. Kỳ vọng "một lệnh chỉ ghi một lần" là **giả định QA**, cần bạn xác nhận.

## 7. Ma trận nghiệm thu (emulator thật, Lead chạy, run ID dạng `20261214T…`)

| AC | Kết quả | Bằng chứng | Commit |
| --- | --- | --- | --- |
| 01 Sauce mặc định, 5 case | PASS | `0204125427478Z`, exit 1 | e44de64 |
| 02 Banking mặc định, 2 case | PASS | `0208118863184Z`, exit 0 | e44de64 |
| 03 Liệt kê, không cần emulator | PASS | không emulator, 0 thư mục run; liệt kê lại trên c320009 | bb2ddbf |
| 04 Chỉ transfer_validation | PASS | `0126133947513Z`, 6 case | bb2ddbf |
| 05 Đúng một case | PASS | `0202118459149Z`, BANK-003 | e44de64 |
| 06 Banking all, mỗi case một lần | PASS | `0210136888758Z`, 8 case | e44de64 |
| 07 Suite/case sai: exit 2, không reset | PASS | không emulator được bật | bb2ddbf |
| 08 APK tương thích chỉ định | PASS | `0143267754094Z`, 1.1 (2), `b2da6a2b…` | bb2ddbf |
| 09 APK app khác bị từ chối | PASS | exit 2 trước khi boot | bb2ddbf |
| 10 Cài mới | PASS | `0224343957310Z` | c320009 |
| 11 Upgrade giữ dữ liệu | PASS, với cặp build cục bộ | `0223111097734Z-upgrade` | c320009 |
| 12 Sauce rồi banking | PASS | `0204…` rồi `0208…` | e44de64 |
| 13 Chạy một phần không báo thiếu/hết lỗi | PASS | phân tích `0202…`: chỉ 1 case được so sánh | e44de64 |
| 14 Không AI, 0 model call | PASS | mọi run replay/upgrade có `model_calls: 0` | — |
| 15 Test offline | PASS | 105 passed (learner, lịch sử, chọn case, verdict) | c320009 |
| 16 Evidence và exit code lệnh mặc định | PASS | như AC01, AC02 | e44de64 |

Sau `e44de64` chỉ còn đổi: kiểm trùng tên test, lọc crash native, và kết thúc `upgrade_check`; các dòng ghi `bb2ddbf`
không được chạy lại toàn bộ trên commit cuối. Cờ `-Filter`, `-AppiumPort`, `-ShowWindow`: chạy đạt ở
`0154365813603Z`. Nhận diện crash banking: kiểm bằng crash **cố ý** (`am crash`) ra `FAIL_PRODUCT`; evidence ở
`evidence/acceptance/m1-crash/injected`, để ngoài lịch sử Hermes.

## 8. Addendum correctness

| Phát hiện | Kết luận | Nguyên nhân → sửa | Kiểm chứng |
| --- | --- | --- | --- |
| 1. Evidence assertion banking | Xác nhận, đã sửa | ghi `action`=tên check → `action=check`; learner đọc được cả dòng cũ | BANK-003 là `assertion`, `repeated_failure` |
| 2. Verdict khi teardown lỗi | Xác nhận, đã sửa | banking ghi đè, Sauce thêm dòng → một dòng, teardown là phụ | test offline (chưa tái hiện trên thiết bị) |
| 3. Crash banking | Xác nhận, đã sửa | chỉ assertion mới thành FAIL_PRODUCT → xét crash đúng package trong test | offline và crash cố ý |
| 4. Logic dùng chung | Đã làm | `mda/verdict.py` | — |

File: `mda/{verdict,app,catalog}.py`, `scripts/{learn.py,run_tests.ps1,exit_code.ps1,appium.ps1,upgrade_check.*}`,
`apps/banking/{screens.py,runtime.py,tests/conftest.py}`, `tests/conftest.py`, `tests_offline/`.

## 9. Giới hạn và việc còn mở

- Upgrade chỉ chứng minh cài đè giữ dữ liệu; hai build cùng code. 7 bản Sauce chính thức đã kiểm ký khác key nhau.
- Sau khi cài APK mới hơn, lệnh mặc định báo `VERSION_DOWNGRADE` cho tới khi chạy một lần `-InstallMode fresh`.
- Kỳ vọng BANK-006 (chặn vượt số dư) và BANK-007 (phí 0) lấy từ source của app, chưa phải yêu cầu nghiệp vụ.
  BANK-005 chỉ thử phím Minus, chưa thử dán chuỗi.
- Nếu app đã crash trong cửa sổ test, timeout kể cả từ server Appium được tính `FAIL_PRODUCT`; crash được ưu tiên
  hơn assertion khi định danh lỗi.
- Phân loại crash native chưa thấy trên thiết bị. `explore.py` chưa chạy lại sau khi đổi.
- Tắt emulator rồi bật lại ngay có thể lỗi boot một lần (đã gặp một lần; nhiều khả năng do `emulator.log` còn bị
  giữ; `start_emulator.ps1` không đổi trong M1). Chạy lại là được.
- Đổi APK Sauce khác bản mặc định mới do Worker A kiểm, Lead không chạy lại.

## 10. Roadmap

Các checkbox M1 trong `ROADMAP.md` đã tick theo bằng chứng trên. M2–M6 chưa bắt đầu.

## 11. Việc cần bạn quyết (UAT)

1. Xác nhận quy tắc BANK-003.
2. Chấp nhận cặp upgrade build cục bộ cho AC11 hay không.
3. Có gỡ `evidence/`, `memory/` khỏi Git không.
4. Cho phép push nhánh và merge vào `main` không.
