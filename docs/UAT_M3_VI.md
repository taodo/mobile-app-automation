# UAT M3: AI tùy chọn với Hermes Agent

Mở PowerShell ở thư mục dự án:

```powershell
cd D:\Project\mobile-app-automation
```

## 1. Chạy không AI (như cũ)

Lệnh cũ giữ nguyên. Không cần API key. Báo cáo ghi `Gọi AI: 0`.

```powershell
powershell -ExecutionPolicy Bypass -File scripts\run_tests.ps1 -App banking -Case BANK-001
powershell -ExecutionPolicy Bypass -File scripts\run_tests.ps1 -App banking -Suite all
```

Kỳ vọng: BANK-001 PASS (exit 0); toàn bộ Banking 7 PASS, BANK-003 FAIL (lỗi sản phẩm đã biết), exit 1.

## 2. Cài đặt một lần

Hermes Agent chính thức (NousResearch) đã cài ở `D:\DevTools\Hermes` (bản 0.22.2). Không cần làm gì thêm cho Hermes:
lần chạy `-AI` đầu tiên tự tạo profile riêng `mda-banking` (hoặc `mda-saucelabs`), chỉ bật memory và skills.

Chỉ cần API key của **một** provider. Gói Claude Pro/Max hay ChatGPT Plus không phải là credit API; dùng key API
trả theo token. Đặt key **trong cửa sổ PowerShell đang dùng** (mất khi đóng cửa sổ, không ghi vào file):

```powershell
$env:OPENAI_API_KEY = [Net.NetworkCredential]::new('', (Read-Host -AsSecureString 'OpenAI API key')).Password
# hoặc
$env:ANTHROPIC_API_KEY = [Net.NetworkCredential]::new('', (Read-Host -AsSecureString 'Anthropic API key')).Password
```

Ký tự gõ vào được che bằng `*`.

Không dán key vào file của dự án, chat hay báo cáo. Báo cáo và evidence không ghi key.

## 3. Chạy có AI

Luôn ghi cả provider và model (Hermes yêu cầu có model khi chọn provider):

```powershell
powershell -ExecutionPolicy Bypass -File scripts\run_tests.ps1 -App banking -AI -Provider openai -Model <model-id>
powershell -ExecutionPolicy Bypass -File scripts\run_tests.ps1 -App banking -AI -Provider anthropic -Model <model-id>
```

AI chỉ được gọi khi một bước bị chặn: một element không tìm thấy liên tục 5 giây. Run bình thường vẫn `Gọi AI: 0`.
Mặc định tối đa 3 lần gọi Hermes mỗi run (`$env:MDA_AI_MAX_CALLS`). Mỗi lệnh Hermes (chuẩn bị profile, gọi agent) tối đa 120 giây (`$env:MDA_AI_TIMEOUT`); lần đầu với một app có thêm bước tạo profile nên có thể lâu hơn.

`-Provider` hoặc `-Model` mà thiếu `-AI` thì dừng ngay với exit 2.

## 4. Thử phục hồi locator (khuyến nghị cho UAT)

Lệnh dưới đây giả lập việc app đổi id nút Login, không sửa app hay test. Plugin chỉ có tác dụng khi đặt hai biến này.

```powershell
$env:MDA_FAULT_LOCATOR = 'id=com.example.mikebanks.bankscorpfinancial:id/btn_login'
$env:PYTEST_ADDOPTS = '-p scripts.locator_fault'
powershell -ExecutionPolicy Bypass -File scripts\run_tests.ps1 -App banking -Case BANK-001 -AI -Provider openai -Model <model-id>
powershell -ExecutionPolicy Bypass -File scripts\run_tests.ps1 -App banking -Case BANK-001 -AI -Provider openai -Model <model-id>
Remove-Item Env:MDA_FAULT_LOCATOR, Env:PYTEST_ADDOPTS
```

Kỳ vọng:

| Run | Báo cáo |
|---|---|
| Lần 1 | `AI: có, vì locator bị chặn: ...btn_login`, `Phục hồi: 1 lần thử, 1 được xác minh`, `Học mới: 1 locator thay thế đã xác minh`, `Gọi AI` từ 1 trở lên, BANK-001 PASS |
| Lần 2 | `Gọi AI: 0`, `Học mới: chưa có`, `dùng lại locator đã xác minh: 1`, BANK-001 PASS |

`Gọi AI` là số request model mà Hermes báo. `Hermes Agent: N lần gọi` là số lần gọi Hermes, tách riêng. Nếu Hermes đã
chạy nhưng không báo được số request thì báo cáo ghi `Không rõ`, không ghi 0. Kết quả owner UAT 2026-12-14: lần 1
(`20261214T1117307990660Z-replay`) gọi OpenAI thật, model `gpt-6-luna`, 1 request, 5.695 token, PASS; lần 2
(`20261214T1123162949020Z-replay`) tắt AI, dùng lại locator, 0 request, PASS.

Nếu model đề xuất sai, test không PASS nhờ AI: kết quả là ERROR (chưa kết luận), exit 2.

Lưu ý: lần 1 ghi locator thay thế đã xác minh (ví dụ theo chữ `LOGIN`) vào `memory\banking\knowledge.json`. Nó chỉ được
dùng khi locator gốc không tìm thấy, nên run bình thường không đổi.

## 5. Đọc kết quả

- Báo cáo mới nhất: `notepad evidence\report.md`. Các dòng đầu trả lời: bao nhiêu PASS/FAIL, có gọi AI không, vì sao,
  phục hồi có được xác minh không, có dùng lại giải pháp cũ không, bao nhiêu request model và token.
- Chi tiết một lần gọi Hermes: `evidence\runs\<run>\hermes-1.json` (prompt đã che, câu trả lời) và, khi Hermes báo được số liệu, `hermes-1-usage.json`.
- Kiến thức: `memory\<app>\knowledge.json`, mục `locator_alternatives` (không cần sửa tay).

## 6. Lỗi sản phẩm vẫn là lỗi

```powershell
powershell -ExecutionPolicy Bypass -File scripts\run_tests.ps1 -App banking -Case BANK-003 -AI -Provider openai -Model <model-id>
```

Kỳ vọng: BANK-003 FAIL (lỗi sản phẩm, lặp lại), `Gọi AI: 0`, exit 1. AI không được gọi cho check nghiệp vụ sai hay app crash.
