# Nghiệm thu Hermes Learn & Improve (Sauce Labs My Demo App 2.2.0 (25))

**Mở đầu tiên:** `D:\Project\mobile-app-automation\evidence\report.md`
(cùng nội dung: `D:\Project\mobile-app-automation\evidence\reports\saucelabs\report-20261213T1513387626577Z-replay.md`)

## 5 case (emulator thật, run 20261213T1513387626577Z-replay)

Evidence nằm trong `D:\Project\mobile-app-automation\evidence\runs\20261213T1513387626577Z-replay\`.

| Case | Verdict | So với lịch sử | Evidence |
|---|---|---|---|
| cart edits | PASS | tiếp tục PASS | `steps.jsonl` (các check), `junit.xml` |
| checkout review | PASS | tiếp tục PASS | `steps.jsonl`, `junit.xml` |
| Bolt T-Shirt: chọn 1 | FAIL_PRODUCT | lỗi lặp lại (expected "1", got "10") | `157-…bolt…-check.png` / `.xml` |
| mở sản phẩm thứ 2 | FAIL_PRODUCT | lỗi lặp lại (NullPointerException, ProductCatalogFragment.java:156) | `crash-test_listed_product_opens_without_crash[2nd-position].log` |
| mở sản phẩm thứ 7 | FAIL_PRODUCT | lỗi lặp lại (ArrayIndexOutOfBoundsException length=6 index=6) | `crash-test_listed_product_opens_without_crash[7th-position].log` |

0 lỗi mới, 0 đổi biểu hiện. Exit code 1. 0 model call.

## Một vòng học và áp dụng (emulator thật)

1. **Run học** `20261213T1509137260080Z-replay`: runner ghi XML trước/sau thao tác mở sản phẩm (5 lần chuyển màn).
2. **Kiến thức** `ready-699e895e` trong `memory\saucelabs\knowledge.json`: màn chi tiết sẵn sàng khi có
   `com.saucelabs.mydemoapp.android:id/cartBt` (có ở mọi màn sau, không có ở màn trước). Bản chụp sau run học:
   `evidence\acceptance\hermes\knowledge-after-learning-run.json`.
3. **Run dùng** `20261213T1513387626577Z-replay`, khởi đầu sạch (`pm clear` mỗi test): `apply_knowledge` ở seq
   9, 22, 50, 76, 150.
4. **Hậu điều kiện và kết quả:** marker xuất hiện cả 5 lần, sau đó assertion `detail product` đều PASS; candidate thành
   `verified`. Ở 2 case crash (seq 163, 169) ghi `APP_CRASHED`, không tính là áp dụng thành công; test vẫn FAIL với
   cùng danh tính lỗi.

**Giới hạn:** đây là điều kiện chờ màn hình, không làm run nhanh hơn có ý nghĩa (249 s so với 237 s là dao động) và không
sửa lỗi nào đang xảy ra. Lợi ích là runner không còn dựa riêng vào `productTV`, id có ở cả catalog lẫn chi tiết.
Việc scroll đến tên sản phẩm là code người viết test, không phải Hermes học.

## Replay lịch sử (không dùng thiết bị)

`evidence\acceptance\hermes\history-replay\`: phân tích hai run cũ `…1333378708004Z` và `…1338510748561Z`. Report của run
sau: 2 tiếp tục PASS, 3 lỗi lặp lại, 0 lỗi mới; hai crash có danh tính riêng. Chạy lại cho file giống hệt từng byte.
Run exploratory được đọc riêng, ghi nguồn, không tính là verdict.

## Fixture (dữ liệu bịa, không phải bằng chứng về app)

- `hermes\tests\test_learn.py`: 9 test PASS: lỗi mới / đổi biểu hiện / trước fail nay pass / thiếu kết quả / lỗi setup;
  hai app cùng test `confirm`, cùng nhãn `Continue` (lịch sử, locator, candidate, số lần quan sát tách đúng app/build);
  build mới không dùng kiến thức cũ; candidate `NOT_MET` bị ngừng dùng.
- `tests_offline` (test của worker Agy và `test_contract.py` do Lead viết): 32 test PASS. Đợt kiểm sau phát hiện 4 lỗi
  của learner, đã sửa: run cùng thời điểm bắt đầu bị tính là lịch sử; build khác nhãn nhưng cùng APK bị trộn;
  `summary.json` rỗng (setup abort) không ra phân tích; case không có verdict có `signature` null (nay là mô tả
  `inconclusive: …` / `missing_result: …`, không dùng làm danh tính lỗi sản phẩm).

## File đã sửa

`scripts\learn.py`, `mda\app.py`, `tests\conftest.py`, `tests\test_purchase.py` (đổi sang `open_product`, assertion giữ
nguyên), `hermes\tests\test_learn.py`, `docs\HERMES.md`, `memory\saucelabs\knowledge.json` (thay
`memory\knowledge.json` và `run_history.jsonl` cũ, đã xóa), `evidence\report.md`, `evidence\reports\saucelabs\`,
`evidence\acceptance\hermes\`.

## Còn thiếu

- Chưa có run banking **replay** để phân tích. Run exploratory `20261213T1518053046740Z` (thiết bị thật, lúc đó chưa
  kết thúc) chạy qua learner được (`evidence\acceptance\hermes\banking-check\`); so sánh verdict và cách ly hai app mới
  chỉ được kiểm bằng fixture.
- Runner banking chưa dùng candidate; chỉ `mda.app` đọc.
- Nhánh `NOT_MET` chưa xảy ra trên emulator (chỉ fixture).
- `README.md` (của Lead) còn nhắc đường dẫn memory/report cũ.
- Sự cố đã báo Lead: `pytest --collect-only` của tôi từng gọi adb chỉ đọc khi chưa được cấp emulator và tạo một run rỗng
  (đã xóa; conftest nay không làm vậy nữa).
