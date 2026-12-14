# Hermes Learn & Improve

Không AI, không mạng, 0 model call. `scripts\run_tests.ps1` tự gọi learner sau pytest.

```powershell
python scripts\learn.py --run <run folder> [--runs <runs root>] [--out <output root>]
```

| Đọc gì | Ở đâu |
|---|---|
| Report cho QA (mở đầu tiên) | `evidence\report.md` (bản mới nhất), `evidence\reports\<app_id>\report-<run_id>.md` |
| Kết quả cho máy | `evidence\reports\<app_id>\analysis-<run_id>.json` |
| Kiến thức | `memory\<app_id>\knowledge.json` (tách theo build = SHA-256 APK) |

- So sánh chỉ dùng run cùng app, cùng build, bắt đầu **trước** run đang xét. Memory dựng lại từ run folder, nên phân tích
  lại không nhân đôi. Verdict pytest không bị lịch sử thay đổi.
- Danh tính lỗi: crash = exception + message + frame đầu tiên của app; sai nghiệp vụ = assertion + expected/actual.
## Vòng đời kiến thức: chỉ dấu màn hình sẵn sàng (`screen_ready`)

Mọi app dùng chung, không cần sửa test hay adapter: `mda/knowledge.py` nghe lệnh WebDriver của từng test.

1. **Quan sát.** Với một bước bấm chưa từng thấy ở đúng app và build này, chụp XML ngay trước khi bấm, và chụp lại ngay
   trước lần bấm (hoặc Back) kế tiếp. Lần bấm kế tiếp chính là hậu điều kiện. Không đọc màn hình ngay sau khi bấm, nên
   toast vẫn đọc được.
2. **Học.** Learner chọn một element của chính app, có ở mọi màn "sau" và không có ở màn "trước" (run đầu tiên quan sát
   được bước đó quyết định). Không tìm được thì không tạo candidate.
3. **Áp dụng.** Run sau, ngay trước lần bấm kế tiếp, kiểm marker một lần, không chờ thêm. Ghi `apply_knowledge`.
4. **Đánh giá.** `PASS` cộng một check/test đạt sau đó thì candidate là `verified` (nghĩa là marker có mặt và test
   chạy tiếp được; không chứng minh marker làm test nhanh hơn hay ổn định hơn). `NOT_MET` thì ngừng dùng ngay trong
   run đó và ở mọi run sau. `ERROR` (lỗi lúc tra cứu) không thăng cũng không loại. Test luôn chạy tiếp theo cách thường;
   Hermes không bấm lại và không đổi verdict.

Kiến thức nằm ở `memory\<app_id>\knowledge.json`, tách theo app và build (SHA-256 của APK). Sauce còn đường cũ: bước
`open_product` trong `apps/saucelabs/pages.py` chờ marker đã học (tối đa 20 giây, một lần mỗi run nếu marker đã sai).

Đây là chốt kiểm màn hình, chưa phải tăng tốc. Chưa có: học locator thay thế, đổi thời gian chờ.

## Đo thời gian và so sánh

Mỗi run có `timing.json`: theo từng test, thời gian reset, tạo session, tìm element, thao tác, chụp evidence, phần của
Hermes, đóng session, phần còn lại; số lần tra cứu trượt và số test hết giờ chờ.

Report so sánh các run cùng app, build, tập test, loại thiết bị và chế độ cài, đều chạy đủ. Cần từ 3 run mỗi phía (có
và không dùng kiến thức) và hai khoảng không chồng nhau mới nói "nhanh hơn" hoặc "chậm hơn".

## Partial runs (`-Suite`, `-Case`, `-Filter`)

`run.json` records `selected_tests`, `selected_case_ids` and `executed_case_ids`. A history test that was not
selected is left out of the comparison: it is not missing, fixed or regressed, and a later full run compares it
with its last older result. Runs without this metadata count as full runs. Test function names stay the history
identity; knowledge stays per app and per build (APK SHA-256 read from the installed package).

## Verdict and failure identity

One row per executed case (`mda/verdict.py`). A teardown failure never replaces a product failure; after a passing
call it makes the case `ERROR_INCONCLUSIVE`. Either way the run's exit code is 2: any error, or a selected case
without a result, outranks product failures (1), which outrank a pass (0). The report quotes the runner's `RESULT:`
line. Both apps record
failed business checks as `action=check`, so the identity is the assertion. A confirmed crash of the app under
test takes precedence over an assertion as the failure identity.
