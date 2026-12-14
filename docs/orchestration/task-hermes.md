Task: implement and accept "Hermes Learn & Improve" for D:\Project\mobile-app-automation. Work autonomously to a verifiable end.
Read first: docs\orchestration\CONTRACT.md (file ownership, run schema, emulator turn-taking; binding).
App: Sauce Labs My Demo App Android 2.2.0 (25). Emulator AVD mda_api33. Start at scripts\run_tests.ps1 (Lead-owned), scripts\learn.py, mda\app.py, tests\test_purchase.py, memory\, evidence\runs\. Reference: _ref\slot-games-automation (learn_from_run()). The owner's task text follows verbatim (Vietnamese); file ownership in CONTRACT.md overrides its "được phép chỉnh" scope.

---
MỤC TIÊU. Từ một lệnh chạy suite hiện có, QA phải biết:
1. Test nào pass/fail, lỗi nào mới xuất hiện, lỗi nào lặp lại, lỗi nào đổi biểu hiện.
2. Hermes học được gì từ evidence, kể cả khi toàn bộ run là deterministic và có 0 model calls.
3. Kiến thức nào đã thực sự được runner dùng trong một run sau, tại bước nào và kết quả ra sao.
Thực hiện theo thứ tự. Tích hợp và nghiệm thu từng phần trước khi đi tiếp.

A. GIỮ BASELINE VÀ ĐỌC IMPLEMENTATION HIỆN TẠI
- Đọc hướng dẫn và trạng thái hiện tại. Xem hai replay cuối (20261213T1333378708004Z-replay, 20261213T1338510748561Z-replay), schema evidence, learn.py và cách runner gọi learner sau pytest. Đọc learn_from_run() ở repo slot để tái sử dụng nguyên tắc.
- Baseline: 5 test cases: 2 PASS, 3 FAIL (Bolt T-Shirt chọn 1 nhận 10; crash mở sản phẩm thứ 2; crash mở sản phẩm thứ 7). Xác nhận bằng artifact. Dùng hai replay có sẵn cho đối chiếu lịch sử.
- Giữ evidence cũ làm đầu vào chỉ đọc. Output nghiệm thu mới vào thư mục riêng. Một run ID chỉ được tính là một lần quan sát dù phân tích nhiều lần.

B. HERMES SO SÁNH KẾT QUẢ GIỮA CÁC RUN
- Khi nhận một run, so sánh từng test case với lịch sử phù hợp có TRƯỚC thời điểm run đó. Khi phát lại dữ liệu cũ, dùng memory riêng hoặc dựng lại lịch sử theo thứ tự thời gian. Không đọc knowledge đã bao gồm chính run đang đánh giá.
- Giữ verdict pytest tách khỏi nhận xét lịch sử (lỗi quen thuộc vẫn là FAIL).
- Nhận diện riêng từng parameterized case. Với crash, dùng thông tin ổn định trong exception và vị trí lỗi nếu evidence có. Với sai nghiệp vụ, giữ assertion và expected/actual. Bỏ timestamp, session ID, giá trị ngẫu nhiên khỏi phần nhận dạng.
- Phân biệt: lỗi mới, lỗi lặp lại, cùng test nhưng biểu hiện lỗi đổi, test từng fail nay pass, test thiếu kết quả. Test vắng mặt hoặc lỗi setup không đủ để kết luận bug đã hết.
- Mỗi nhận xét truy được tới run và evidence. Dùng fixture nhỏ để kiểm tra các nhánh chưa có trong dữ liệu thật, ghi rõ là fixture.
- Nghiệm thu trên hai replay cuối: nếu artifact khớp baseline, report của replay thứ hai phải chỉ đúng 2 test tiếp tục PASS, 3 lỗi lặp lại, 0 lỗi mới. Hai crash có danh tính riêng. Phân tích lần nữa cho cùng kết luận và không nhân đôi memory.

C. CHỨNG MINH MỘT LẦN HỌC VÀ ÁP DỤNG THẬT
- Từ evidence hiện có, chọn MỘT bước UI mà runner có thể thực hiện tốt hơn nhờ observation từ deterministic run. Ưu tiên locator thay thế hoặc điều kiện chờ màn hình sẵn sàng. Chọn theo dữ liệu thực tế.
- Kiểm tra implementation đang làm gì trước. Ví dụ "scroll đến tên sản phẩm" đã được người viết test đưa vào code; nếu runner chỉ gọi lại logic có sẵn, ghi đúng nguồn gốc. Để chứng minh Hermes học, phải chỉ ra dữ liệu nào do learner rút ra và runner đã đọc dữ liệu đó ở đâu.
- Nếu evidence cũ thiếu UI hierarchy hoặc liên kết trước/sau thao tác, thêm instrumentation tối thiểu tại bước đã chọn rồi chạy một deterministic run để thu đủ dữ liệu. Không capture toàn bộ màn hình ở mọi step.
- Run học: ghi candidate vào memory cùng app, build, màn hình, bước, run nguồn, bằng chứng. Run sau từ trạng thái sạch: runner đọc candidate phù hợp và kiểm tra hậu điều kiện trước khi ghi nhận áp dụng thành công. Trace phải thể hiện candidate nào đã dùng và assertion nghiệp vụ nào chạy sau đó.
- Nếu cần mô phỏng locator cũ để kiểm tra recovery, làm trong một acceptance test riêng, ghi rõ là thay đổi có kiểm soát. Giữ nguyên 5 regression case chuẩn. Chỉ báo "đã áp dụng" khi trace chứng minh runner đi qua nhánh đó.
- Không thay expected bằng actual, tăng timeout hàng loạt, bỏ qua crash, xfail lỗi đã biết hoặc nới assertion. Nếu candidate không hiệu quả, ghi kết quả đó và giữ cách chạy đang hoạt động.
- Hermes phải hoạt động khi AI tắt. Persona tùy chọn (standard là đủ). Không AI fallback, không API key, không gọi model tính phí.

D. TÍCH HỢP VÀ NGHIỆM THU END-TO-END
- Lệnh hiện tại: powershell -ExecutionPolicy Bypass -File D:\Project\mobile-app-automation\scripts\run_tests.ps1
- Learner và report chạy cả khi pytest phát hiện lỗi app. Exit code: 0 pass hết, 1 có test fail, 2 lỗi setup. Nếu learner/report lỗi, hiển thị rõ rằng phân tích chưa hoàn tất. (run_tests.ps1 thuộc Lead: Lead đã gọi `learn.py --run <dir>`; yêu cầu thay đổi khác thì gửi Lead.)
- Chạy test tập trung cho logic mới, rồi chạy suite thật trên emulator từ trạng thái sạch đủ để chứng minh vòng học và áp dụng. Đúng serial. Khi kết quả khác baseline, điều tra từ evidence và báo đúng nguyên nhân.
- Mở và kiểm tra report như một QA sẽ đọc: verdict, thay đổi so với run trước, evidence từng lỗi, kiến thức mới và bước đã dùng kiến thức cũ. Không có gì mới để học thì report nói rõ.
- Đạt tiêu chí thì kết thúc; không loop để lấp thời gian.

Thêm (từ task tích hợp): Hermes phải phân tích deterministic runs của CẢ hai app (saucelabs và banking); lịch sử, locator, kiến thức từng app phân biệt rõ; kiểm tra cách ly bằng trường hợp cụ thể (hai app cùng có bước tên "confirm" / cùng nhãn "Continue": locator, lỗi cũ, số lần quan sát phải truy hồi đúng app/build) bằng fixture, ghi rõ là fixture. Xử lý cả exploratory evidence theo khả năng hiện có, ghi rõ nguồn từng quan sát. Không thêm app thứ hai do bạn tự viết, dashboard hay framework.

Báo cáo worker_done (tiếng Việt): report nên mở đầu tiên; bảng 5 case (verdict, đối chiếu lịch sử, evidence); ví dụ kiểm tra được: run nào tạo kiến thức -> kiến thức gì -> run nào dùng -> hậu điều kiện và kết quả; phân biệt kết quả emulator thật / replay lịch sử / fixture; file đã sửa; phần còn thiếu. Ghi đường dẫn tuyệt đối.
