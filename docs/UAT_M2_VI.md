# Hướng dẫn UAT M2: Hermes Learn & Improve

Không cần cài thêm, không cần API key, không sửa file nào. Chạy trong PowerShell.

```powershell
cd D:\Project\mobile-app-automation
git branch --show-current          # feature/m2-hermes-learn-improve
Set-ExecutionPolicy -Scope Process Bypass
$run = ".\scripts\run_tests.ps1"
```

Cuối mỗi run có một khối ngắn: kết quả, thời gian, số lần gọi AI, lỗi (nếu có) và một dòng Hermes. Cùng khối đó nằm
đầu `evidence\report.md`; chi tiết ở mục `## Chi tiết kỹ thuật` bên dưới.

```powershell
notepad evidence\report.md
```

## 1. Học và dùng lại (Banking)

```powershell
& $run -App banking -Case BANK-001; "exit $LASTEXITCODE"
```

Mong đợi: PASS, exit 0, `Gọi AI: 0`, dòng `Hermes: dùng lại N chỉ dấu màn hình: N có mặt đúng lúc, 0 không`.

Trên máy này Hermes đã học từ các run kiểm chứng, nên lần đầu của bạn đã dùng lại được. Run nguồn của từng kiến thức
nằm trong `memory\banking\knowledge.json`; bảng trong "Chi tiết kỹ thuật" cho biết mỗi chỉ dấu được dùng bao nhiêu lần
và có mặt hay không. "Có mặt" không có nghĩa là test nhanh hơn: dòng `Hiệu quả` nói riêng điều đó.

## 2. Đánh giá hiệu quả

Dòng `Hiệu quả:` chỉ nói "nhanh hơn" hoặc "chậm hơn" khi có từ 3 run mỗi phía và khác biệt rõ. "chưa đủ dữ liệu" hoặc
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

Báo lại: từng lệnh ở mục 1 và 3 đúng mong đợi hay không, và khối kết quả ở đầu report có đọc hiểu được không.
