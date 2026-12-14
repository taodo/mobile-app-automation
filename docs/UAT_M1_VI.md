# Hướng dẫn UAT M1

Chạy trong PowerShell. Exit code, theo thứ tự ưu tiên: `2` có lỗi hạ tầng, setup hoặc inconclusive (kể cả teardown), hoặc
thiếu/sai kết quả, dù có cả lỗi sản phẩm; `1` chỉ có lỗi sản phẩm; `0` có case pass, ngoài ra chỉ có skip. Verdict và evidence
của từng case được giữ nguyên. Dòng cuối `RESULT: ...` khớp với exit code. Không gọi model nào.
`-InstallMode upgrade` chỉ giữ dữ liệu lúc cài; test sau đó `pm clear`. Muốn kiểm dữ liệu sống sót, dùng
`scripts\upgrade_check.ps1` (cài mới trước nên xoá dữ liệu demo đang có).

## Lưu ý trước: `main` cũ trong thư mục này

`evidence/` và `memory/` không còn được Git track từ M1, nhưng nhánh `main` **cũ** ở máy này vẫn track chúng. Checkout
`main` cũ rồi pull có thể **xóa file evidence và memory trên đĩa**. Cập nhật `main` mà không checkout trước:
`git fetch origin main:main`. Sao lưu: `D:\Project\mobile-app-automation\.cache\backup-20261214-closure\`.

## Chuẩn bị

```powershell
cd D:\Project\mobile-app-automation
git status --short --branch
$run = ".\scripts\run_tests.ps1"
Set-ExecutionPolicy -Scope Process Bypass
```

### Hiện cửa sổ emulator

`-ShowWindow` chỉ có tác dụng khi emulator **chưa chạy**. Nếu đang chạy ẩn, tắt trước rồi đợi khoảng 30 giây:

```powershell
D:\Android\Sdk\platform-tools\adb.exe -s emulator-5580 emu kill
```

Sau đó thêm `-ShowWindow` vào lệnh chạy đầu tiên. Emulator được giữ lại cho các lệnh sau.

## 1. Liệt kê suite và case (không cần emulator)

```powershell
& $run -App saucelabs -ListSuites; & $run -App saucelabs -ListCases
& $run -App banking   -ListSuites; & $run -App banking   -ListCases
```

Mong đợi: Sauce có suite `purchase` (SAUCE-001..005). Banking có `transfer` (BANK-001..002, mặc định) và
`transfer_validation` (BANK-003..008).

## 2. Chạy một case

```powershell
& $run -App banking -Case BANK-001 -ShowWindow; "exit $LASTEXITCODE"
```

Mong đợi: 1 case PASS, exit 0.

## 3. Chạy một suite

```powershell
& $run -App banking -Suite transfer_validation; "exit $LASTEXITCODE"
```

Mong đợi: 6 case, 5 PASS, BANK-003 `FAIL_PRODUCT`, exit 1.

## 4. Chạy mọi suite của banking

```powershell
& $run -App banking -Suite all; "exit $LASTEXITCODE"
```

Mong đợi: 8 case, 7 PASS, BANK-003 `FAIL_PRODUCT`, exit 1.

## 5. Quan sát lỗi app đã biết

```powershell
& $run -App banking   -Case BANK-003      # bấm Confirm lần hai: tiền bị chuyển lần nữa
& $run -App saucelabs -Case SAUCE-003     # chọn số lượng 1, giỏ có 10
& $run -App saucelabs -Case SAUCE-004     # mở sản phẩm thứ 2: app crash
```

Mỗi lệnh: `FAIL_PRODUCT`, exit 1. Đây là lỗi của app, giữ nguyên là fail.

**Quy tắc đã duyệt (14/12/2026, riêng app demo banking):** một lệnh đã hoàn tất không được ghi quá một lần. Số dư Cash
đúng là 82.75, thực tế 45.50.

## 6. Xem phân loại lịch sử của Hermes

```powershell
Get-Content evidence\report.md                      # run vừa phân tích
Get-ChildItem evidence\reports\banking\report-*.md | Sort-Object LastWriteTime | Select-Object -Last 3
```

Mong đợi: BANK-003 là `repeated_failure`, BANK-001 là `still_passing`; báo cáo nêu run trước đó được so sánh.
Với case Sauce, chạy riêng một case không làm case khác bị tính là đã sửa.

## Vị trí báo cáo

| Nội dung | Đường dẫn |
| --- | --- |
| Báo cáo mới nhất | `evidence\report.md` |
| Theo app và run | `evidence\reports\<app>\report-<run_id>.md`, `analysis-<run_id>.json` |
| Bước, ảnh, UI XML, log | `evidence\runs\<run_id>\` |
| Kiến thức đã học | `memory\<app>\knowledge.json` |

Nghiệm thu chi tiết và giới hạn: `docs/HANDOVER_M1.md`.
