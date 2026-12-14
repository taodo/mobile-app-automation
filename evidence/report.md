# Hermes report: banking 1.0 (1)

- Run: `20261213T1536531907020Z-replay` (replay, AI điều khiển: không, model calls: 0)
- Evidence: `D:\Project\mobile-app-automation\evidence\runs\20261213T1536531907020Z-replay`
- Thiết bị: {"serial": "emulator-5580", "android": "13", "api": "33", "model": "sdk_gphone64_x86_64"}
- Lịch sử so sánh: 6 run cũ hơn, cùng app và build (20261213T1518053046740Z-exploratory .. 20261213T1531444051391Z-replay)

## Kết luận

- Verdict pytest của run này: **2 PASS, 0 FAIL, 0 ERROR, 0 SKIPPED**
- So với lịch sử: 2 tiếp tục PASS, 0 lỗi lặp lại, 0 lỗi mới, 0 đổi biểu hiện, 0 trước fail nay pass, 0 pass lần đầu, 0 thiếu kết quả
- Lỗi quen thuộc vẫn là FAIL.

| Test | Verdict | So với lịch sử | Run đối chiếu |
|---|---|---|---|
| `test_leaving_unconfirmed_transfer_preserves_balances_and_histories` | PASS | Tiếp tục PASS | 20261213T1526156600905Z-replay |
| `test_transfer_updates_both_balances_and_histories` | PASS | Tiếp tục PASS | 20261213T1525150086774Z-replay |

## Từng lỗi

Không có lỗi trong run này.

## Kiến thức mới rút ra từ run này

Không có gì mới để học từ run này (không candidate, lỗi hay locator nào chưa biết).

## Kiến thức cũ đã được runner dùng trong run này

Runner không dùng candidate nào trong run này.

## Candidate đang lưu cho build này

Chưa có.
