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
- Kiến thức runner dùng được: **screen_ready**. Runner ghi XML trước/sau thao tác mở sản phẩm (`transition`); learner
  chọn element chỉ có ở màn sau (ưu tiên clickable, có text, có content-desc). Run sau, `apps/saucelabs/pages.py` (`App.apply_ready_marker`)
  đọc `memory\saucelabs\knowledge.json`, chờ marker, ghi `apply_knowledge` (`PASS` / `NOT_MET` / `APP_CRASHED`), rồi
  assertion nghiệp vụ cũ vẫn chạy nguyên. `NOT_MET` thì candidate bị ngừng dùng.
- Đây là điều kiện chờ, không phải tăng tốc: nó bảo đảm đã sang đúng màn trước khi đọc `productTV`
  (id này có ở cả catalog lẫn màn chi tiết).
- Banking: learner phân tích và so sánh lịch sử được; runner banking chưa đọc candidate (chỉ `apps/saucelabs/pages.py` + `mda/knowledge.py` đọc).

Test fixture (không phải bằng chứng về app):
`.venv\Scripts\python.exe -m pytest hermes\tests --rootdir . -p no:cacheprovider`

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
