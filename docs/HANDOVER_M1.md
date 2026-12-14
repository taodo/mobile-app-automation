# Bàn giao M1 — Reusable Automation Core (2026-12-14)

**Trạng thái: owner đã chấp nhận M1** (mục 17). Tích hợp qua PR #1; chưa release.

## 1. Vai trò và model thực tế

| Vai trò | Model | Việc |
| --- | --- | --- |
| Lead | `claude-sonnet-5-5` (ưu tiên là Opus 5.5 nhưng Lead không tự đổi được model) | hợp đồng, tích hợp, vá ABI và 3 lỗi review, nghiệm thu |
| Worker A | `claude-sonnet-5-5` | runner, suite/case, APK, upgrade, Hermes, sửa addendum |
| Worker B | `gpt-6.2-sol` | khám phá banking, suite `transfer_validation`, review độc lập |

## 2. Git

- Nhánh: `feature/m1-reusable-automation-core`, tạo từ `origin/main` `f32a6ea` (local `main` vẫn ở `4ba9837`).
- Commit code runtime cuối: `577b492`. Sau đó chỉ có tài liệu, `qa_tools`, fixture test và dọn Git.
- Đã push nhánh tới `7c4e8c9` và mở Draft PR vào `main`; các commit đóng M1 được push khi tích hợp. Chưa release.
- `evidence/`, `memory/` không còn được Git track; file trên máy giữ nguyên. Lịch sử Git không bị viết lại.

## 3. Đã làm theo yêu cầu

| Mục | Kết quả |
| --- | --- |
| M1.1–1.2 | Mỗi app một `apps/<app>/app.json` (package, APK, SHA-256, suite, port). Giữ lệnh cũ và exit 0/1/2 |
| M1.3 | `-Apk`, `-InstallMode default/fresh/upgrade`; kiểm package, minSdk, ABI trước khi cài; ghi SHA-256 đọc từ máy |
| M1.4 | Sauce rồi banking liên tiếp; đóng hộp thoại crash cũ; lịch sử tách theo app và build |
| M1.5 | `-Suite`, `-Case`, `-ListSuites`, `-ListCases`; lựa chọn sai thoát 2 trước khi đụng thiết bị; case không chọn không bị so sánh |
| M1.6 | Suite `transfer_validation` (BANK-003..008) dùng lại screen, fixture, assertion có sẵn |

## 4. Lệnh

Chạy trong `D:\Project\mobile-app-automation`, tiền tố `powershell -ExecutionPolicy Bypass -File scripts\run_tests.ps1`.

| Việc | Tham số |
| --- | --- |
| Regression mặc định | (không) · `-App banking` |
| Liệt kê suite / case | `-App banking -ListSuites` · `-App banking -ListCases` |
| Một suite | `-App banking -Suite transfer_validation` |
| Một case | `-App banking -Case BANK-003` |
| Tất cả | `-App banking -Suite all` |
| Cài mới | `-App banking -InstallMode fresh` |
| Cài đè bản mới rồi regression (test `pm clear`, dữ liệu bị xoá) | `-App banking -Apk <apk mới> -InstallMode upgrade` |
| Kiểm dữ liệu sống sót qua upgrade | `scripts\upgrade_check.ps1` (script riêng; cài mới trước nên xoá dữ liệu demo đang có) |

## 5. Danh sách test và verdict

| App | Suite | Case | Mục tiêu | Verdict |
| --- | --- | --- | --- | --- |
| Sauce | purchase | SAUCE-001 | sửa giỏ hàng | PASS |
| Sauce | purchase | SAUCE-002 | review đơn khi đổi số lượng | PASS |
| Sauce | purchase | SAUCE-003 | chọn 1 thì giỏ có 1 | FAIL_PRODUCT (nhận 10) |
| Sauce | purchase | SAUCE-004 | mở sản phẩm thứ 2 | FAIL_PRODUCT (NullPointerException) |
| Sauce | purchase | SAUCE-005 | mở sản phẩm thứ 7 | FAIL_PRODUCT (ArrayIndexOutOfBoundsException) |
| Banking | transfer | BANK-001 | chuyển tiền cập nhật hai bên | PASS |
| Banking | transfer | BANK-002 | bỏ dở form không ghi sổ | PASS |
| Banking | transfer_validation | BANK-003 | Confirm lần hai | **FAIL_PRODUCT** |
| Banking | transfer_validation | BANK-004 | số tiền 0 | PASS |
| Banking | transfer_validation | BANK-005 | phím Minus | PASS |
| Banking | transfer_validation | BANK-006 | vượt số dư | PASS |
| Banking | transfer_validation | BANK-007 | đúng bằng số dư | PASS |
| Banking | transfer_validation | BANK-008 | còn dữ liệu sau khi mở lại app | PASS |

## 6. Phát hiện mới

**BANK-003:** sau khi chuyển $37.25 thành công, form vẫn giữ nút Confirm; bấm lại thì ghi sổ lần nữa: Cash $45.50
thay vì $82.75, mỗi bên hai dòng lịch sử. Tái hiện ở mọi lần chạy. Evidence: `docs/BANKING.md` và
`evidence/runs/20261214T0202118459149Z-replay`. Quy tắc "một lệnh đã hoàn tất không được ghi quá một lần" đã được owner duyệt cho app demo này (mục 17).

## 7. Ma trận nghiệm thu (run ID dạng `20261214T…`)

| AC | Kết quả | Bằng chứng | Commit |
| --- | --- | --- | --- |
| 01 Sauce mặc định, 5 case | PASS | `0322094330698Z`, exit 1 | 577b492 |
| 02 Banking mặc định, 2 case | PASS | `0326458297868Z`, exit 0 | 577b492 |
| 03 Liệt kê, không cần emulator | PASS | không emulator; AC17 liệt kê trong cây cách ly | bb2ddbf, 577b492 |
| 04 Chỉ transfer_validation | PASS | `0126133947513Z`, 6 case (chọn suite không đổi từ đó) | bb2ddbf |
| 05 Đúng một case | PASS | `0317153422427Z`, BANK-003 | 577b492 |
| 06 Banking all | PASS | `0304413020550Z`, 8 case: 7 PASS, BANK-003 lỗi lặp lại | 577b492 |
| 07 Lựa chọn sai: exit 2 | PASS | 0 thư mục run, không bật emulator | 577b492 |
| 08 APK chỉ định | PASS | `0318226943194Z`, 1.1 (2), `b2da6a2b…` | 577b492 |
| 09 APK app khác bị từ chối | PASS | exit 2 | 577b492 |
| 10 Cài mới | PASS | `0319304449907Z` | 577b492 |
| 11 Upgrade giữ dữ liệu | PASS, cặp build cục bộ | `0313101639780Z-upgrade` | 577b492 |
| 12 Sauce rồi ngay banking | PASS | `0322…` rồi `0326…` | 577b492 |
| 13 Chạy một phần không báo thiếu/hết lỗi | PASS | phân tích `0317…`: chỉ 1 case được so sánh | 577b492 |
| 14 Không AI, 0 model call | PASS | mọi run replay/upgrade `model_calls: 0` | — |
| 15 Test offline | PASS | 111 passed | 577b492 |
| 16 Evidence, exit code lệnh mặc định | PASS | như AC01, AC02 | 577b492 |
| 17 Onboard app mới, không sửa code chung | PASS (FIXTURE, offline) | `tests_offline/test_ac17_new_app.py` | 577b492 |

Cờ `-Filter`, `-AppiumPort`, `-ShowWindow`: chạy đạt ở `0154365813603Z` (trước refactor; `run_tests.ps1` không đổi).
Crash banking: kiểm bằng `am crash` cố ý trước refactor; sau refactor chỉ kiểm offline.

## 8. Addendum correctness

| Phát hiện | Kết luận | Nguyên nhân → sửa | Kiểm chứng |
| --- | --- | --- | --- |
| 1. Evidence assertion banking | Xác nhận, đã sửa | ghi `action`=tên check → `action=check`; learner đọc được cả dòng cũ | BANK-003 là `assertion`, `repeated_failure` |
| 2. Verdict khi teardown lỗi | Xác nhận, đã sửa | banking ghi đè, Sauce thêm dòng → một dòng, teardown là phụ | test offline (chưa tái hiện trên thiết bị) |
| 3. Crash banking | Xác nhận, đã sửa | chỉ assertion mới thành FAIL_PRODUCT → xét crash đúng package trong test | offline và crash cố ý |
| 4. Logic dùng chung | Đã làm | `mda/verdict.py` | — |

File (vị trí trước refactor): `mda/{verdict,app,catalog}.py`, `scripts/{learn.py,run_tests.ps1,exit_code.ps1,appium.ps1,upgrade_check.*}`,
`apps/banking/{screens.py,runtime.py,tests/conftest.py}`, `tests/conftest.py`, `tests_offline/`.

## 9. Giới hạn và việc còn mở

- Chỉ `upgrade_check` chứng minh cài đè giữ dữ liệu (run regression `-InstallMode upgrade` xoá dữ liệu, không chứng minh gì); hai build cùng code. 7 bản Sauce chính thức đã kiểm ký khác key nhau.
- Sau khi cài APK mới hơn, lệnh mặc định báo `VERSION_DOWNGRADE` cho tới khi chạy một lần `-InstallMode fresh`.
- Kỳ vọng BANK-006 (chặn vượt số dư) và BANK-007 (phí 0) lấy từ source của app, chưa phải yêu cầu nghiệp vụ.
  BANK-005 chỉ thử phím Minus, chưa thử dán chuỗi.
- Nếu app đã crash trong cửa sổ test, timeout kể cả từ server Appium được tính `FAIL_PRODUCT`; crash được ưu tiên
  hơn assertion khi định danh lỗi.
- Phân loại crash native chưa thấy trên thiết bị. `explore.py` chưa chạy lại sau khi đổi.
- Tắt emulator rồi bật lại ngay có thể lỗi boot một lần (đã gặp một lần; nhiều khả năng do `emulator.log` còn bị
  giữ; `start_emulator.ps1` không đổi trong M1). Chạy lại là được.
- Đổi APK Sauce khác bản mặc định mới do Worker A kiểm, Lead không chạy lại.

## 10. Roadmap

Các checkbox M1 trong `ROADMAP.md` đã tick theo bằng chứng trên. M2–M6 chưa bắt đầu.

## 11. Quyết định của owner

Đã quyết ngày 14/12/2026, xem mục 17. Hướng dẫn chạy: `docs/UAT_M1_VI.md`.

## 12. Tính tổng quát của framework (AC17)

**Phải sửa (loại A), đã xử lý.** Dòng tính theo `b29f305`.

| Chỗ gắn | Xử lý |
| --- | --- |
| `mda/evidence.py:15-17` nạp profile Sauce khi import | bỏ |
| `mda/app.py` là adapter Sauce nằm trong lõi | chuyển sang `apps/saucelabs/pages.py` |
| `mda/app.py:36` chỉ Sauce dùng được kiến thức đã học | `mda/knowledge.py` nhận `app_id` |
| `apps/banking/runtime.py:21-78`, hai conftest lặp vòng đời session và verdict | `mda/{testing,device,session}.py` |
| `apps/banking/screens.py:17,53-80` thao tác chung chỉ có ở một app | `mda/screen.py`, `mda/verdict.py` |
| `scripts/upgrade_check.py:13-32`, `.ps1:15-20` là flow banking | bước của app ở `apps/banking/upgrade.py`, có `-App` |
| `scripts/explore.py:27`, `setup.ps1:24-27` gắn Sauce | tham số app; `apk_url` trong profile |

**Giữ lại có chủ đích.** Adapter (B): locator, flow, expected value trong `apps/*`, `tests/`;
`scripts/build_upgrade_apk.ps1` (công cụ build demo banking). Mặc định/lịch sử (C): app mặc định `saucelabs`,
`learn.py` `DEFAULT_APP` cho run cũ, định dạng ngày được chuẩn hóa, test Sauce giữ ở `tests/`, AVD trong `env.ps1`.

**Ranh giới.** Lõi: session/driver, APK, thao tác UI chung, evidence, verdict, chọn test, learner. App: package,
activity, locator, flow, assertion, dữ liệu, suite, kiến thức theo app.

**Thêm app mới:** `apps/<id>/app.json`, adapter (ví dụ `screens.py`), `tests/conftest.py`, `tests/test_*.py`, APK;
`upgrade.py` nếu cần. **Không cần sửa code dùng chung** (đã chứng minh offline, chưa thử với APK thật thứ ba).

**Lỗi do refactor, đã sửa:** `adcdad7` làm mọi case banking lỗi setup (exit 2) vì file test còn đọc
`config.banking_run`; 108 test offline khi đó không chạy qua fixture thật nên không thấy. Sửa ở `577b492`, thêm
`test_real_suites_wiring.py` chạy mọi case đăng ký tới ranh giới thiết bị.

**Còn thiếu trước M5:** phải viết tay adapter và test; chưa sinh locator hay suite tự động; một APK đơn, AVD
x86_64 API 33, `pm clear`; app Sauce học marker, app khác phải tự ghi `transition` mới dùng được.

**Chập chờn đã gặp:** một lần `upgrade_check` thoát 2 vì UiAutomator2 lỗi `mSealed` khi đọc cây giao diện lúc có
toast; chạy lại đạt.

## 13. `qa_tools/` (của agent khác, do owner cho phép)

- Đã commit riêng, giữ nguyên chức năng. Thay đổi duy nhất: test dữ liệu thật skip kèm lý do khi thiếu SDK/Java,
  và README ghi điều kiện cần.
- Không thuộc runner; không code nào của runner import nó. `mda/apk.py` quyết định việc cài đặt, preflight chỉ tư vấn.

## 14. Tái lập từ bản clone sạch

- `tests_offline/fixtures/runs/`: trích đoạn đã lọc của 6 run thật; kết quả learner trên fixture trùng với run gốc.
- Clone sạch (không `evidence/`, `memory/`, `apk/`): `tests_offline` + `hermes/tests` + `qa_tools/tests`
  = 123 pass, 3 skip (hai test cần APK/Java, một test cần run crash-overlay), 0 fail.
- Máy này: 126 pass.
- Link tới `evidence/` trong tài liệu chỉ mở được trên máy có evidence.

## 15. Owner UAT (14/12/2026)

Bạn tự chạy trên banking 1.0 (1), `emulator-5580`, Android API 33; 0 model call. Số liệu đã đối chiếu với
`run.json`, `summary.json` và `pytest.log` trên máy.

| Kiểm | Run | Kết quả | Thời gian |
| --- | --- | --- | --- |
| Một case pass, BANK-001 | `20261214T0404241620844Z-replay` | 1 PASS | 74,15 s |
| Một lỗi đã biết, BANK-003 | `20261214T0406194424827Z-replay` | 1 FAIL_PRODUCT | 65,89 s |
| Mọi suite banking | `20261214T0407511704162Z-replay` | 8 chạy: 7 PASS, 1 FAIL_PRODUCT | 500,49 s |
| Suite `transfer_validation` | `20261214T0428071802907Z-replay` | 6 chạy: 5 PASS, 1 FAIL_PRODUCT | 400,09 s |

Đã xác nhận: chọn case, chọn suite, replay tất định, phân loại lỗi lặp lại. Ở run cuối, Hermes không so sánh hai case
không được chọn; BANK-003 là lỗi assertion lặp lại, danh tính `b8516b7742`, thấy ở 13 run replay (kỳ vọng Cash 82.75
/ Reserve 67.25, mỗi bên 1 giao dịch; thực tế 45.50 / 104.50, mỗi bên 2).

UAT này tự nó không phải phê duyệt cho các tiêu chí khác; các quyết định của owner sau đó ghi ở mục 17.

## 16. Đóng M1 sau UAT

- `-InstallMode upgrade`: runner cảnh báo trước khi cài rằng test sẽ xoá dữ liệu; kiểm dữ liệu sống sót dùng
  `scripts\upgrade_check.ps1`.
- Exit code: không còn báo pass khi không có test nào pass hoặc `summary.json` thiếu/sai. Quy tắc nằm ở
  `scripts/summary_check.py`, learner dùng chung. Mỗi lần chạy kết thúc bằng một dòng `RESULT:`.
- Vai trò: Lead `claude-sonnet-5-5`, implement `claude-sonnet-5-5`, kiểm độc lập `gpt-6.2-sol` (nhiều vòng; báo cáo
  implement ở `docs/orchestration/M1-task-closure-report.md`).
- Thứ tự ưu tiên exit code đã đổi theo quyết định của owner (mục 17).
- Lỗi ràng buộc tham số của chính PowerShell (lặp tham số, thiếu giá trị) xảy ra trước khi script chạy: không có dòng
  `RESULT:`, exit code do PowerShell chọn.

**Kiểm trên emulator sau khi sửa** (`emulator-5580`, qua runner thật):

| Lệnh | Run | Kết quả |
| --- | --- | --- |
| BANK-001 | `20261214T0517430918684Z-replay` | `RESULT: PASS`, exit 0 |
| BANK-001, `-InstallMode upgrade` 1.1 | `20261214T0518580395820Z-replay` | có cảnh báo trước khi cài, exit 0 |
| `upgrade_check.ps1` | `20261214T0520071772989Z-upgrade` | số dư và 2 dòng lịch sử còn sau upgrade, exit 0 |
| BANK-003, `-InstallMode fresh` 1.0 | `20261214T0521381682509Z-replay` | `FAIL_PRODUCT`, exit 1 |
| SAUCE-003 | `20261214T0522483201000Z-replay` | `FAIL_PRODUCT`, exit 1 |

## 17. Quyết định của owner (14/12/2026)

1. **BANK-003 được duyệt:** với app demo banking, một lệnh chuyển đã hoàn tất không được ghi quá một lần. Case giữ
   `FAIL_PRODUCT`. Đây là quy tắc của app, không đưa vào core dùng chung.
2. **AC11 được duyệt** với cặp APK build cục bộ. Giới hạn còn nguyên: chưa kiểm migration schema cơ sở dữ liệu.
3. **Exit code:** 2 (lỗi hạ tầng, setup, inconclusive, teardown, thiếu/sai kết quả) thắng 1 (lỗi sản phẩm) thắng 0.
   Verdict và evidence của từng case không đổi. Báo cáo Hermes ghi cùng dòng `RESULT:` với console.
4. **Chấp nhận M1 và giới hạn đã ghi**, với điều kiện thay đổi exit code qua được kiểm chứng; sau đó push, cập nhật và
   merge PR #1.

Lỗi của bước phân tích (learner) hoặc khi dừng Appium sau khi đã có verdict chỉ in cảnh báo, không đổi exit code.

**Kiểm chứng thay đổi exit code:** Codex kiểm độc lập nhiều vòng, vòng cuối chấp nhận. Các lỗi tìm được và đã sửa: case
đã chọn mà không có kết quả vẫn PASS; báo cáo Hermes tự tính lại và lệch console; lỗi force-stop bị bỏ qua; exception
thoát khỏi pytest bị tính là test fail; case ID có dấu phẩy bị tách đôi. Offline: 214 pass; bản sạch 211 pass, 3 skip.
Emulator: BANK-001 `20261214T0555208321151Z-replay` pass qua lớp bọc pytest và force-stop mới; các suite khác không chạy
lại vì không bị ảnh hưởng.

