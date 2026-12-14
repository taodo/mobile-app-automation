# Nghiệm thu bộ test offline cho Hermes & Multi-App (`tests_offline/`)

## Lệnh chạy đã thực thi

```powershell
. .\scripts\env.ps1
$env:TMPDIR = $env:TEMP
.\.venv\Scripts\python.exe -m pytest tests_offline --rootdir . -v
```

- **Kết quả:** **37 passed, 0 failed, 0 skipped** (11.60 s).
- **Môi trường:** hoàn toàn offline — không emulator, không `adb`, không Appium, không `run_tests.ps1`, không AI/network; toàn bộ cache/tmp nằm trên ổ `D:`; mọi lần gọi `scripts/learn.py` dùng `--runs` và `--out` trỏ vào `tmp_path` cô lập.
- **Log nguyên bản:** `evidence/acceptance/offline/pytest-output.txt`.

## Phân loại dữ liệu thật (Real Data) vs Fixture tổng hợp (Synthetic Fixture)

### Dữ liệu thật — 9 test (copy read-only từ `evidence/runs/`, đã đối chiếu SHA-256 không chỉnh sửa file gốc)

- **Nguồn dữ liệu thật:**
  - `evidence/runs/20261213T1333378708004Z-replay` (Sauce Labs replay 1, legacy không có `app_id`, baseline 5 case = 2 `PASS`, 3 `FAIL_PRODUCT`)
  - `evidence/runs/20261213T1338510748561Z-replay` (Sauce Labs replay 2, legacy không có `app_id`, baseline 5 case = 2 `PASS`, 3 `FAIL_PRODUCT`)
  - `evidence/runs/20261213T130635805971Z-exploratory` (Sauce Labs exploratory run, không có `summary.json`, không có `app_id`)
  - `evidence/runs/20261213T1518053046740Z-exploratory` (Banking exploratory run thật, `app_id="banking"`)
- **Các test chạy trên dữ liệu thật:**
  - `tests_offline/test_real_replays_baseline.py` (4 test):
    - `test_real_replays_in_time_order_second_run_counts_and_signatures`: kiểm tra replay 2 cho đúng `2 still_passing`, `3 repeated_failure`, `0 new_failure`, `[2nd-position]` (NPE) và `[7th-position]` (`ArrayIndexOutOfBoundsException`) khác `signature`, không rò PID/timestamp, giữ nguyên file gốc.
    - `test_real_exploratory_run_does_not_crash_learner`
    - `test_real_exploratory_coexisting_with_real_replays_preserves_replay_conclusions`
    - `test_real_banking_exploratory_does_not_crash_or_contaminate_saucelabs`
  - `tests_offline/test_idempotency_and_history.py` (2 test `test_real_*`):
    - `test_real_replay_reanalysis_is_idempotent`
    - `test_real_replay_history_never_includes_self_or_later_runs`
  - `tests_offline/test_contract.py` (3 test `test_real_*`):
    - `test_real_second_replay_is_two_still_passing_three_repeated`
    - `test_real_first_replay_never_sees_the_later_run`
    - `test_real_reanalysis_gives_same_conclusions_and_no_duplicate_memory`

### Fixture tổng hợp — 28 test (khởi tạo trong `tmp_path`, ghi rõ nhãn FIXTURE trong tên file & docstring)

- `tests_offline/test_idempotency_and_history.py` (4 test `test_fixture_*`): idempotency lịch sử & observation counts (kể cả phân tích lại không theo thứ tự), phân tích ngược `R3 -> R2 -> R1` loại trừ bản thân và run tương lai, loại trừ run khác `build`, loại trừ run trùng `started_at`.
- `tests_offline/test_multiapp_isolation_fixture.py` (3 test):
  - Cô lập 2 app (`saucelabs`, `banking`) khi cố tình trùng `build`, tên test, step `"confirm"`, label `"Continue"` và locator (so sánh đối chứng memory banking khi chạy chung vs chạy riêng).
  - Cô lập candidate học từ `transition` XML cùng step `"confirm"` / label `"Continue"` và số đếm `observations` (`3` vs `1`).
  - Legacy run không có `app_id` quy về `saucelabs` và không rò sang `banking`.
- `tests_offline/test_comparisons_and_errors_fixture.py` (13 test):
  - `missing_result` (vắng mặt trong run sau hoặc setup abort `summary=[]`), `ERROR_INCONCLUSIVE` (trên test từng fail / từng pass / lần đầu), `SKIPPED` → không bao giờ bị báo `now_passing`.
  - `signature` sạch (null chỉ khi `PASS`, không chứa timestamp/UUID/PID kể cả với `ERROR_INCONCLUSIVE` và `missing_result`).
  - Đủ các nhánh `new_failure`, `changed_failure` (đổi loại crash & đổi assertion), `now_passing` → `still_passing`.
  - Exploratory fixture cho `banking`, cô lập `--out` (không ghi gì ra workspace), mã thoát khác 0 khi run folder thiếu hoặc không có `run.json`.
- `tests_offline/test_contract.py` (8 test `test_fixture_*`): giữ nguyên bộ smoke contract ban đầu.

## Sai lệch contract đã phát hiện & trạng thái hiện tại

Trong lần chạy đầu (trên phiên bản `scripts/learn.py` trước khi Hermes worker cập nhật), bộ test offline đã phát hiện 3 sai lệch so với `docs/orchestration/CONTRACT.md`:
1. `ERROR_INCONCLUSIVE` trả về `signature: null` (trái `CONTRACT.md` dòng 79: *"`signature` is null for a pass; otherwise a string without timestamps, session ids or random values"*).
2. Hai run có cùng `started_at` bị phân thứ tự bằng `run_id`, khiến run không thực sự bắt đầu trước vẫn lọt vào `history_run_ids` (trái `CONTRACT.md` dòng 73: *"started before --run"*).
3. Replay có `summary.json = []` (`pytest_exit=2`) không xuất `missing_result` mà thoát lỗi.

Cả 3 điểm trên đều đã được cập nhật trong `scripts/learn.py` (bởi Hermes worker) và được xác nhận **PASS 37/37** trong lần chạy cuối cùng (`evidence/acceptance/offline/pytest-output.txt`). Không có defect mở nào còn lại đối với `CONTRACT.md`.

## Những phần chưa kiểm chứng (ngoài phạm vi offline)

- Chưa có run **replay thật** trên emulator của app `banking` trong `evidence/runs/` tại thời điểm nghiệm thu (chỉ mới có run exploratory thật `20261213T1518053046740Z-exploratory` của `banking`; các kịch bản replay `banking` và va chạm tên giữa 2 app được kiểm chứng bằng synthetic fixture).
- Không chạy live suite `tests/` trên emulator (thuộc phạm vi live/emulator, tách biệt hoàn toàn khỏi `tests_offline/`).

## Danh sách file thuộc phạm vi quản lý đã tạo / cập nhật

- `tests_offline/conftest.py`
- `tests_offline/offline_helpers.py`
- `tests_offline/fixtures_synthetic.py`
- `tests_offline/test_real_replays_baseline.py`
- `tests_offline/test_idempotency_and_history.py`
- `tests_offline/test_multiapp_isolation_fixture.py`
- `tests_offline/test_comparisons_and_errors_fixture.py`
- `tests_offline/test_contract.py` (giữ nguyên)
- `docs/TESTS_OFFLINE.md`
- `evidence/acceptance/offline/pytest-output.txt`
- `evidence/acceptance/offline/BAO_CAO.md`
