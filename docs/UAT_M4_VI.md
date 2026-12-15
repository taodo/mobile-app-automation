# UAT M4 — Persona tùy chọn

Không cần API key, không cần sửa file. Chạy trong PowerShell:

```powershell
cd D:\Project\mobile-app-automation
```

## 1. Lệnh cũ không đổi

```powershell
powershell -ExecutionPolicy Bypass -File scripts\run_tests.ps1 -App banking -Suite all
```

Kỳ vọng: 8 case như trước (7 PASS, BANK-003 FAIL lặp lại), exit 1, báo cáo không có dòng `Persona:`.

## 2. Xem case persona (không cần emulator)

```powershell
powershell -ExecutionPolicy Bypass -File scripts\run_tests.ps1 -App banking -ListCases
```

Case persona có thêm `persona=...` ở cuối dòng (BANK-P01 đến BANK-P04).

## 3. Chạy một persona

```powershell
powershell -ExecutionPolicy Bypass -File scripts\run_tests.ps1 -App banking -Persona chaotic
```

Kỳ vọng: dòng `Selected: suite all, persona chaotic, 1 case(s): BANK-P04`, chỉ BANK-P04 chạy, PASS, exit 0,
báo cáo có `Persona: chaotic 1 PASS`.

Các giá trị khác: `perfectionist` (giao diện), `diligent` (quy tắc nghiệp vụ và biên), `chaotic` (gián đoạn).

## 4. Chạy tất cả persona

```powershell
powershell -ExecutionPolicy Bypass -File scripts\run_tests.ps1 -App banking -Persona all
powershell -ExecutionPolicy Bypass -File scripts\run_tests.ps1 -Persona all
```

Kỳ vọng Banking: 4 case, `Persona: perfectionist 1 lỗi sản phẩm | diligent 2 PASS | chaotic 1 PASS`, exit 1.
BANK-P01 FAIL vì nút thêm tài khoản (`floating_action_btn`) không có nhãn đọc được: đây là phát hiện mới về giao
diện, cần QA xác nhận có phải lỗi hay không.
Kỳ vọng Sauce: 4 PASS, `Persona: perfectionist 1 PASS | diligent 2 PASS | chaotic 1 PASS`, exit 0.

## 5. Đọc báo cáo

```powershell
notepad evidence\report.md
```

Dòng `Persona:` cho kết quả từng persona. Phần `Lỗi:` nêu check sai. Ảnh và XML của từng bước nằm trong
`evidence\runs\<run>\`.

Persona sai tên, hoặc `-Persona` cùng `-Case`, bị từ chối trước khi bật emulator (exit 2).
