# Hướng dẫn UAT M2: Hermes Learn & Improve

Không cần cài thêm, không cần API key, không sửa file nào. Chạy trong PowerShell.

```powershell
cd D:\Project\mobile-app-automation
git branch --show-current          # feature/m2-hermes-learn-improve
Set-ExecutionPolicy -Scope Process Bypass
$run = ".\scripts\run_tests.ps1"
```

Lưu ý: kết thúc mỗi run có vài dòng `Hermes:`. Bản đầy đủ ở `evidence\report.md`, mục `## Hermes` nằm ngay đầu.

```powershell
notepad evidence\report.md
```

## 1. Học và dùng lại (Banking)

```powershell
& $run -App banking -Case BANK-001; "exit $LASTEXITCODE"
```

Mong đợi: PASS, exit 0, `0 lần không đạt`, dòng `Dùng lại:` có số lần áp dụng lớn hơn 0.

Trên máy này Hermes đã học từ các run kiểm chứng, nên lần đầu của bạn đã dùng lại được. Run nguồn của từng kiến thức
ghi ở mục "Candidate đang lưu cho build này" (`học từ <run id>`). Bảng "Kiến thức cũ đã được runner dùng" cho biết mỗi
lần áp dụng và check nghiệp vụ ngay sau đó.

## 2. Đánh giá hiệu quả

Dòng `So sánh:` chỉ nói "nhanh hơn" hoặc "chậm hơn" khi có từ 3 run mỗi phía và khác biệt rõ. "chưa đủ dữ liệu" hoặc
"không đổi rõ rệt" là kết quả đúng, không phải lỗi.

## 3. Regression

```powershell
& $run; "exit $LASTEXITCODE"                              # Sauce: 2 PASS, 3 FAIL đã biết, exit 1
& $run -App banking; "exit $LASTEXITCODE"                 # 2 PASS, exit 0
& $run -App banking -Suite all; "exit $LASTEXITCODE"      # 7 PASS, 1 FAIL đã biết (BANK-003), exit 1
```

Lỗi đã biết vẫn phải là FAIL, và report ghi là lỗi lặp lại.

Run đầu tiên gặp một suite chưa học có thể lâu hơn, vì Hermes chụp thêm màn hình để quan sát.

## 4. Kiến thức lỗi thời

Phần này đã chạy trên emulator bằng bản sao kiến thức tách biệt, không đụng `memory\` thật; bạn không cần làm lại.
Report của hai run đó: `.cache\m2\demo\evidence\reports\banking\`. Run thứ nhất có 1 lần không đạt nhưng test vẫn PASS;
run thứ hai không dùng lại marker đó nữa.

## Ghi kết quả

Báo lại: từng lệnh ở mục 1 và 3 đúng mong đợi hay không, và phần `## Hermes` của report có đọc hiểu được không.
