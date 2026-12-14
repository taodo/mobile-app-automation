> Bàn giao M1 (2026-12-14): `docs/HANDOVER_M1.md`. Phần dưới là baseline của đêm 2026-12-13.

# Bàn giao sáng (chạy đêm 2026-12-13)

## 1. Lệnh chạy và report

```powershell
powershell -ExecutionPolicy Bypass -File D:\Project\mobile-app-automation\scripts\run_tests.ps1
powershell -ExecutionPolicy Bypass -File D:\Project\mobile-app-automation\scripts\run_tests.ps1 -App banking
```

Mở đầu tiên:
- `D:\Project\mobile-app-automation\evidence\reports\saucelabs\report-20261213T1532595730272Z-replay.md`
- `D:\Project\mobile-app-automation\evidence\reports\banking\report-20261213T1536531907020Z-replay.md`

`evidence\report.md` là bản sao của lần phân tích **cuối cùng**, của app nào cũng vậy.

## 2. Kết quả nghiệm thu (emulator thật, Lead tự chạy trên code cuối)

| App | Build | Case | PASS / FAIL / BLOCKED | Run ID | Exit |
|---|---|---|---|---|---|
| saucelabs `com.saucelabs.mydemoapp.android` | 2.2.0 (25) | 5 | 2 / 3 / 0 | `20261213T1532595730272Z-replay` | 1 |
| banking `com.example.mikebanks.bankscorpfinancial` | 1.0 (1) | 2 | 2 / 0 / 0 | `20261213T1536531907020Z-replay` | 0 |

| Case Sauce Labs | Verdict | So với lịch sử |
|---|---|---|
| cart edits | PASS | tiếp tục PASS |
| checkout review | PASS | tiếp tục PASS |
| Bolt T-Shirt chọn 1 (giỏ nhận 10) | FAIL_PRODUCT | lỗi lặp lại |
| mở sản phẩm thứ 2 (NullPointerException) | FAIL_PRODUCT | lỗi lặp lại |
| mở sản phẩm thứ 7 (ArrayIndexOutOfBounds) | FAIL_PRODUCT | lỗi lặp lại |

## 3. Flow banking

App: [Mike-Banks/BankAppDemo](https://github.com/Mike-Banks/BankAppDemo) `ba611a8`, SQLite cục bộ, build lại bằng Gradle 8.7
với patch chỉ sửa file build (`apps\banking\android-build.patch`). APK SHA-256 `daee0c5c…e89d`.

- Trạng thái đầu: `pm clear`, tạo hồ sơ demo, Cash $120.00, Reserve $30.00.
- Nhập chuyển $37.25 Cash → Reserve, Confirm. Expected tính từ số dư đầu và số đã nhập, phí $0:
  Cash $82.75, Reserve $67.25, mỗi tài khoản đúng một dòng lịch sử. Quan sát khớp.
- Biến thể: nhập $19.50 rồi rời form trước khi Confirm: số dư giữ nguyên, không có lịch sử, form mở lại trống.
- Test: `apps\banking\tests\test_transfers.py`. Chi tiết và giới hạn: `docs\BANKING.md`.
- App không có màn review, OTP hay biên lai riêng; không tìm thấy bug trong hai luồng đã chạy. Chưa thử: nhấn Confirm
  lặp (nút vẫn bấm được sau khi ghi sổ, **đáng thử tiếp**), số tiền sai hoặc vượt số dư, khởi động lại app.
- JBR Bank Demo bị loại theo phân tích source: UI không gọi `confirmTransfer`.

## 4. Hermes Learn → Apply và cách ly hai app

1. Run học `20261213T1509137260080Z-replay`: ghi XML trước/sau thao tác mở sản phẩm.
2. Kiến thức `ready-699e895e` (`memory\saucelabs\knowledge.json`): màn chi tiết sẵn sàng khi có element `cartBt`.
3. Dùng ở `20261213T1513387626577Z-replay` và ở run cuối `20261213T1532595730272Z-replay`: trace `apply_knowledge`
   (5 PASS, 2 APP_CRASHED ở hai case crash), assertion `detail product` chạy ngay sau và PASS.

Đây là điều kiện chờ màn hình, không làm suite nhanh hơn và không sửa lỗi nào. Việc scroll đến tên sản phẩm là code
người viết test, không phải Hermes học. Runner banking chưa đọc candidate nào.

Cách ly, trên run thật: report Sauce so với 8 run cũ, report banking so với 6 run cũ, không lẫn app nào; memory mỗi app
không chứa package của app kia. Trùng tên test/step `confirm`/nhãn `Continue` chỉ được kiểm bằng **fixture**.
Phân tích lại hai run cuối cho file giống hệt.

## 5. Kiểm thử offline

`.venv\Scripts\python.exe -m pytest tests_offline --rootdir .` : **37 passed** (9 trên dữ liệu thật, 28 fixture).
`hermes\tests` thêm 9 fixture test. Bộ offline từng bắt được 3 sai lệch contract của learner (4 test fail); Hermes đã sửa.

## 6. Vai trò → model thực tế

| Vai trò | Được giao | Thực tế |
|---|---|---|
| Lead | Claude Opus | **`claude-sonnet-5-5`** (phiên này; Lead không tự đổi model của mình) |
| Hermes | Claude Sonnet | `claude-sonnet-5-5` |
| Banking | Codex Sol 6.2 | `gpt-6.2-sol` |
| Offline test | Agy Gemini 4 Neon | `gemini-4-neon-high` |
| Dự phòng | Astra 6.2 | không dùng |

## 7. Sự cố đáng biết

- **Agy:** các lệnh shell/ghi file cần bạn cấp quyền trong lúc bạn offline. Lead từ chối (không duyệt thay bạn), dừng worker
  và tự viết `tests_offline\test_contract.py`. Sau đó transcript Agy có một tin nhắn gửi trực tiếp lúc 22:14, và Agy tạo
  thêm các file test khác lúc 22:17-22:18. Nếu không phải bạn nhắn, nên kiểm tra lại.
- **Banking chạy sau Sauce bị hỏng** (`20261213T1531444051391Z-replay`, 2 lỗi setup): hộp thoại "My Demo App keeps
  stopping" còn sót che màn hình. Đã sửa trong runner bằng `am force-stop` hai app test (không xoá dữ liệu), rồi chạy lại
  cả hai lệnh. Cùng lúc sửa: mọi case hỏng setup thì exit 2 (trước đó 1).
- Hermes từng gọi `adb` chỉ đọc khi chưa được cấp emulator (`pytest --collect-only`), đã tự khai và chặn lại.

## 8. Workspace, Git, phần còn lại

- Mọi thứ nằm ở workspace chính `D:\Project\mobile-app-automation`; không dùng worktree. Workspace **không phải Git repo**
  nên không có branch/HEAD/commit; không push hay publish gì. Bản source trước đêm: `.cache\baseline-overnight\`.
- 5 run gốc không đổi (đã đối chiếu SHA-256).
- Đổi so với baseline: `mda\app.py`, `tests\conftest.py`, `tests\test_purchase.py` (dùng `open_product`, assertion giữ
  nguyên), `scripts\learn.py`, `scripts\run_tests.ps1`, `README.md`. Mới: `apps\banking\`, `apk\banking\`, `hermes\tests\`,
  `tests_offline\`, `docs\` (BANKING, HERMES, TESTS_OFFLINE, HANDOVER, orchestration), `PROGRESS.md`.
  `memory\knowledge.json` và `run_history.jsonl` cũ được thay bằng `memory\<app_id>\knowledge.json`.
- Dung lượng thêm trên D: `.tools\banking-gradle` ~610 MB, `.tools\banking-flutter` ~140 MB (dùng khi thử ứng viên),
  bốn clone ứng viên trong `_ref\`. Xoá được nếu không cần build lại banking.
- Emulator đã tắt.
- Còn thiếu: runner banking chưa áp dụng kiến thức đã học; nhánh candidate `NOT_MET` chưa xảy ra trên emulator;
  chỉ kiểm chứng trên emulator API 33.
