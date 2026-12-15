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

Đây là chốt kiểm màn hình, chưa phải tăng tốc. Chưa có: đổi thời gian chờ. Locator thay thế: xem Hermes Agent bên dưới.

## Hermes Agent (M3, tùy chọn, tắt mặc định)

Hai phần khác nhau, cùng tên Hermes:

| Phần | Là gì | Khi nào chạy |
|---|---|---|
| Learner (`scripts/learn.py`, `mda/knowledge.py`) | Code của dự án, không AI | Mọi run |
| **Hermes Agent** chính thức (NousResearch, `hermes` CLI) | Agent có model, memory, skills | Chỉ khi chạy với `-AI` và một locator bị chặn |

Thứ tự khi một lệnh tìm **một** element (`find_element`) không thấy gì liên tục 5 giây, không có thao tác xen giữa:

1. Locator thay thế **đã xác minh** trong `memory\<app_id>\knowledge.json` (đúng app, đúng build). Không gọi AI.
2. Nếu chưa có và đang chạy `-AI`: gọi Hermes Agent một lần (`hermes -p mda-<app_id> -z ...`), gửi locator bị chặn,
   tên test, vài locator vừa dùng thành công và danh sách element trên màn hình (dữ liệu UI được đánh dấu không tin
   cậy, ô mật khẩu bị che, giá trị giống khóa bí mật bị che).
3. Chỉ nhận một locator `id`, `accessibility id`, `xpath`, hoặc chuỗi `new UiSelector()` (không cuộn). Phải khớp đúng
   một element. Không bấm, không chạy lệnh nào do model trả về. Element thay thế chỉ dùng để thao tác (bấm, nhập,
   xóa, kiểm tra hiển thị) cho đến hết test; nếu test đọc chữ, thuộc tính hay đưa nó vào script thì bị từ chối như không tìm thấy, nên giá trị
   nghiệp vụ luôn đọc từ locator gốc.
4. Test tự làm tiếp bước của nó. Thay thế chỉ được coi là đúng khi một check nghiệp vụ sau đó đạt hoặc test PASS. Nếu test fail sau
   một thay thế chưa được xác minh thì kết quả là `ERROR_INCONCLUSIVE`, không phải lỗi sản phẩm. Crash vẫn là
   `FAIL_PRODUCT`. AI không bao giờ làm test PASS thay cho check.
5. Learner lưu thay thế đã xác minh (kèm run, bước, phiên Hermes). Run sau dùng lại nó **trước khi** gọi AI, 0 model
   call. Nếu nó không còn khớp thì ngừng dùng và quay về cách thường.

Không bao giờ phục hồi: `find_elements` (số nhiều, dùng cho kiểm tra "đã biến mất"), chỉ dấu màn hình đã học, app đã
crash, quá ngân sách (`MDA_AI_MAX_CALLS`, mặc định 3 lần gọi mỗi run), quá thời gian (`MDA_AI_TIMEOUT`, mặc định 120 giây).
Kiểm tra "element đã biến mất" phải dùng `find_elements`.

Hermes Agent chạy trong profile riêng mỗi app (`mda-<app_id>`) trong Hermes home của bộ cài (`D:\DevTools\Hermes\home`;
nếu `HERMES_HOME` đã đặt thì dùng nó): memory, skills và session của profile đó tách khỏi profile mặc định của bạn.
Profile chỉ bật toolset `memory` và `skills` (không có công cụ đọc file hay chạy lệnh), tắt mượn đăng nhập Claude
Code/Codex CLI (`auth.adopt_external_logins: false`). Hermes chạy trong một thư mục tạm rỗng nên không nạp AGENTS.md hay
ngữ cảnh của repo. `MDA_AI_TIMEOUT` áp dụng cho từng lệnh Hermes (chuẩn bị profile, gọi agent).

Evidence mỗi lần gọi: `hermes-<n>.json` (prompt đã che, câu trả lời, mã thoát, trạng thái, launcher, Hermes home) và
`hermes-<n>-usage.json` (số request model, token, model, provider, session; chỉ có khi Hermes báo được) trong thư mục
run. Dòng `Gọi AI` của báo cáo là tổng số request model mà Hermes báo.

Giới hạn: chữ hiển thị trên màn hình (trừ ô mật khẩu và giá trị trùng biến môi trường bí mật) được gửi cho model. Không
bật `-AI` cho app hiển thị dữ liệu bí mật dạng chữ thường. Evidence thường của framework (XML, steps) vẫn ghi màn hình như
ở M1/M2. Không ghi khóa API.

## Đo thời gian và so sánh

Mỗi run có `timing.json`: theo từng test, thời gian reset, tạo session, tìm element, thao tác, chụp evidence, phần của
Hermes, đóng session, phần còn lại; số lần tra cứu trượt và số test hết giờ chờ.

Report so sánh các run cùng app, build, tập test, loại thiết bị và chế độ cài, đều chạy đủ. Cần từ 3 run mỗi phía (có
và không dùng kiến thức) và hai khoảng không chồng nhau mới nói "nhanh hơn" hoặc "chậm hơn".

## Partial runs (`-Suite`, `-Case`, `-Filter`)

`run.json` records `selected_tests`, `selected_case_ids` and `executed_case_ids`. A history test that was not
selected is left out of the comparison: it is not missing, fixed or regressed, and a later full run compares it
with its last older result. Runs without this metadata count as full runs. Test function names stay the history
identity. The runner checks case IDs and their pairing with planned tests.
Missing, duplicate or extra results invalidate the run. Knowledge is scoped by
app and installed APK SHA-256. Set `MDA_MEMORY` to isolate the memory root.
For independent analysis, `scripts\learn.py --run <run-directory> --out <folder>`
writes memory and reports under that folder, ignoring the memory override.

Explicit `MDA_HERMES_CMD` takes precedence, then
`D:\DevTools\Hermes\home\bin\hermes.cmd`, then PATH. Standard replay runs
without the agent. Use `-FaultLocator` only on the individual controlled
run ([example](UAT_M3_VI.md)). Generated business assertions keep their
approved targets even when recovery is enabled.

## Verdict and failure identity

One row per executed case (`mda/verdict.py`). A teardown failure never replaces a product failure; after a passing
call it makes the case `ERROR_INCONCLUSIVE`. Either way the run's exit code is 2: any error, or a selected case
without a result, outranks product failures (1), which outrank a pass (0). The report quotes the runner's `RESULT:`
line. Both apps record
failed business checks as `action=check`, so the identity is the assertion. A confirmed crash of the app under
test takes precedence over an assertion as the failure identity.
