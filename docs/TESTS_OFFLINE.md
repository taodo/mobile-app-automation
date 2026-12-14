# Offline Test Suite (`tests_offline/`)

Bộ kiểm thử offline black-box cho **Hermes** (`scripts/learn.py`) và cô lập đa ứng dụng (`saucelabs`, `banking`), kiểm chứng trực tiếp theo [`docs/orchestration/CONTRACT.md`](orchestration/CONTRACT.md).

## Nguyên tắc chạy offline

- **Không** dùng emulator, `adb`, Appium hay `scripts/run_tests.ps1`.
- **Không** đặt unit/offline test vào `tests/` (thư mục `tests/` dành riêng cho 5 test live của Sauce Labs).
- **Không** sửa dữ liệu gốc trong `evidence/runs/`; mọi run thật đều được sao chép sang thư mục tạm cô lập (`tmp_path`).
- Mọi lần gọi `scripts/learn.py` đều truyền tường minh `--runs <tmp>/runs` và `--out <tmp>/out` để không ghi gì ra `memory/` hay `evidence/reports/` của workspace.
- Toàn bộ cache và file tạm giữ trên ổ `D:` (nạp `. .\scripts\env.ps1` và trỏ `$env:TMPDIR = $env:TEMP`).

## Lệnh chạy

```powershell
. .\scripts\env.ps1
$env:TMPDIR = $env:TEMP
.\.venv\Scripts\python.exe -m pytest tests_offline --rootdir . -v
```

## Phân loại dữ liệu: Dữ liệu thật (Real Data) vs Fixture tổng hợp (Synthetic Fixture)

| Module | Loại dữ liệu | Nguồn / Mục đích |
|---|---|---|
| `tests_offline/test_real_replays_baseline.py` | **Real Data** (copy read-only) | 2 replay thật `evidence/runs/20261213T1333378708004Z-replay` và `20261213T1338510748561Z-replay` (baseline 5 case = 2 `PASS`, 3 `FAIL_PRODUCT`), exploratory run thật `20261213T130635805971Z-exploratory`, và exploratory run banking thật `20261213T1518053046740Z-exploratory`. |
| `tests_offline/test_idempotency_and_history.py` | **Real Data** (`test_real_*`) + **Synthetic Fixture** (`test_fixture_*`) | Kiểm tra idempotency khi phân tích lại cùng `run_id` (lịch sử & observation counts không nhân đôi) và lịch sử không bao gồm chính run đang đánh giá, run sau nó, run trùng `started_at` hay khác `build`. |
| `tests_offline/test_multiapp_isolation_fixture.py` | **Synthetic Fixture** | Kiểm tra cô lập giữa `saucelabs` và `banking` khi cố tình trùng `build`, tên test, step `"confirm"`, label `"Continue"`, locator và `transition` XML; kiểm tra legacy run không có `app_id` → `saucelabs`. |
| `tests_offline/test_comparisons_and_errors_fixture.py` | **Synthetic Fixture** | Kiểm tra `missing_result`, setup abort (`summary=[]`), `ERROR_INCONCLUSIVE`, `SKIPPED` (không bao giờ báo là đã sửa `now_passing`), `new_failure`, `changed_failure`, `now_passing` → `still_passing`, làm sạch signature (loại timestamp/UUID/PID), exploratory fixture cho `banking`, cô lập `--out` và exit khác 0 khi run folder thiếu/lỗi. |
| `tests_offline/test_contract.py` | **Real Data** + **Synthetic Fixture** | Bộ smoke contract ban đầu (giữ nguyên song song để đảm bảo tương thích ngược). |
| `tests_offline/fixtures_synthetic.py` | **Synthetic Fixture Factory** | Tạo run folder tổng hợp theo schema `CONTRACT.md` (chỉ trong `tmp_path`, `apk_sha256` sinh theo `(app_id, build)`). |
| `tests_offline/offline_helpers.py` | Helper / Validator | Gọi CLI `scripts/learn.py`, kiểm tra dòng cuối `Report: <absolute path>`, schema `analysis-<run_id>.json`, quy tắc `signature` theo `CONTRACT.md` L79 và snapshot `memory/`. |

## Ma trận bao phủ yêu cầu

| # | Yêu cầu (`CONTRACT.md` & task) | Test kiểm chứng |
|---|---|---|
| 1 | 2 replay thật theo thứ tự thời gian → replay 2 có đúng `2 still_passing`, `3 repeated_failure`, `0 new_failure`; `[2nd-position]` (NPE) và `[7th-position]` (`ArrayIndexOutOfBounds`) khác `signature` | `test_real_replays_baseline.py::test_real_replays_in_time_order_second_run_counts_and_signatures`, `test_contract.py::test_real_second_replay_is_two_still_passing_three_repeated` |
| 2 | Phân tích lại cùng `run_id` không nhân đôi lịch sử / observation counts và cho cùng kết luận | `test_idempotency_and_history.py::test_real_replay_reanalysis_is_idempotent`, `test_fixture_reanalysis_does_not_duplicate_history_or_observation_counts`, `test_contract.py::test_real_reanalysis_gives_same_conclusions_and_no_duplicate_memory` |
| 3 | Lịch sử không bao gồm chính run đang đánh giá, run sau nó, run trùng `started_at` hay khác `build` | `test_idempotency_and_history.py::*`, `test_contract.py::test_real_first_replay_never_sees_the_later_run`, `test_fixture_other_build_is_not_history` |
| 4 | 2 app (`saucelabs`, `banking`) trùng tên test / step `"confirm"` / label `"Continue"` / locator giữ riêng lịch sử, known failures, locator knowledge, candidates và observation counts | `test_multiapp_isolation_fixture.py::test_two_apps_colliding_test_step_label_and_locator_stay_isolated`, `test_two_apps_confirm_step_candidates_and_observation_counts_stay_isolated`, `test_contract.py::test_fixture_same_names_in_two_apps_stay_separate` |
| 5 | Thiếu kết quả (`missing_result`), setup abort, `ERROR_INCONCLUSIVE`, `SKIPPED` không bao giờ báo là đã sửa (`now_passing`) | `test_comparisons_and_errors_fixture.py::test_missing_result_*`, `test_empty_summary_setup_abort_*`, `test_error_inconclusive_*`, `test_skipped_*`, `test_contract.py::test_fixture_absent_or_setup_error_is_not_a_fix`, `test_fixture_bug_survives_an_inconclusive_run` |
| 6 | Nhánh `new_failure`, `changed_failure`, `now_passing`; chuẩn hóa `signature` sạch (null chỉ khi PASS, không có timestamp/UUID/PID); legacy không `app_id` → `saucelabs`; exploratory không crash; cô lập `--out`; exit != 0 khi input lỗi | `test_comparisons_and_errors_fixture.py::*`, `test_multiapp_isolation_fixture.py::test_legacy_run_without_app_id_*`, `test_real_replays_baseline.py::test_real_*exploratory*`, `test_contract.py::*` |

## Bằng chứng nghiệm thu

Xem `evidence/acceptance/offline/BAO_CAO.md` và `evidence/acceptance/offline/pytest-output.txt`.

## Tác giả

`test_contract.py` do Lead viết (khi Agy còn bị chặn bởi prompt cấp quyền); các file còn lại do worker Agy
(gemini-4-neon-high).
