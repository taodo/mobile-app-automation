# Adaptive Desktop 0.1.3 · bản portable cho Windows

Giao diện chạy các script của Adaptive Mobile App Automation v1.0.0 trong workspace bạn đã chuẩn bị. Gói chứa các file Python và hướng dẫn, dùng lại Python/Tk, SDK, Appium, APK, profile, evidence và AVD đã có trên máy.

Nếu cập nhật từ bản trước, chờ lượt chạy hiện tại kết thúc rồi đóng Desktop. Chép tất cả file Python mới vào thư mục Desktop cũ để giữ thiết lập. Mở lại `AdaptiveDesktop.py` bằng Python.

## Mở lần đầu

1. Giải nén ZIP vào D:, ví dụ `D:\Project\Adaptive-Desktop`.
2. Mở `AdaptiveDesktop.py` bằng Python đã dùng cho bản trước trên máy. Gói cập nhật chỉ có file Python và hướng dẫn.
3. Kiểm tra ô **Workspace**. Bản này ưu tiên thư mục RC nếu có, sau đó dùng thư mục dự án gốc. Bạn có thể bấm **Chọn thư mục** để đổi. Workspace cần được setup theo README của [v1.0.0](https://github.com/taodo/mobile-app-automation/releases/tag/v1.0.0).
4. Mở **Thiết lập** nếu SDK, JDK hoặc thư mục AVD khác mặc định. Với checkout UAT M6, dùng AVD thử và JDK ghi trong `docs\UAT_M6_VI.md`.

## Smoke đầu tiên trên máy Windows

- Tab **Run & Results** → chọn `apidemos`, suite `qa`, persona `standard`. Giữ AI recovery tắt.
- Bấm **Nạp danh sách case**. Checkout RC đã dùng cho M6 sẽ có `APIDEMOS-001` và `APIDEMOS-004` nếu dữ liệu UAT còn tại đó.
- Bấm **Chạy test**. Runner có thể khởi động AVD và đặt lại dữ liệu app. Kỳ vọng **2 PASS, exit 0, 0 model calls** với đúng APK và dữ liệu RC đã nghiệm thu.
- Bấm **Mở report** hoặc **Mở evidence** để xem kết quả của chính lượt vừa chạy. Nếu runner dừng trước khi ghi report, log vẫn hiển thị nguyên nhân.

## Khi profile chọn APK cũ hơn bản trong emulator

Ví dụ Banking 1.1 còn trên AVD nhưng profile chọn 1.0. Android từ chối downgrade
và runner trả exit 2. Nếu dữ liệu Banking trên AVD thử có thể xóa, chọn
**Cài mới · fresh** trong Run & Results, bấm **Chạy test** và đọc hộp thoại xác nhận.
Cách cài tự về mặc định sau khi chấp nhận lượt chạy. Trên AVD có dữ liệu muốn giữ,
giữ chế độ mặc định và chọn profile/build phù hợp.

## Onboarding

- Tab **Import APK & Discovery** → nhập ID, chọn APK rồi bấm **Tạo và chọn profile**. Business rules và dữ liệu demo là tùy chọn. Tạo thành công sẽ chọn profile mới và hiển thị package ở mục discovery. Nếu đổi ý, bấm **Xóa lựa chọn** cạnh APK để tiếp tục dùng profile sẵn có.
- Với profile sẵn có, chọn ngay trong **Profile dùng để discovery**. Nhập mục tiêu cho section mới. Tab **AI** có provider, model và key dùng trong phiên. Hermes đã được cấu hình thì có thể để trống key.
- Chạy discovery là bước dùng API và có thể phát sinh phí.
- Bấm **Duyệt case** ngay trong tab discovery, chọn case, xem bước chạy và evidence. Nếu cần, thêm kết quả mong đợi bằng cách chọn kiểu kiểm tra, loại locator, rồi điền locator đã xác minh. Với case có câu hỏi, giải quyết các câu hỏi trước khi tick **Đã xử lý các câu hỏi**.
- Bấm **Duyệt & export** để lưu xác nhận của QA cho case đã chọn và chạy exporter hiện có. Các case khác vẫn theo trạng thái duyệt của từng case. Nút **Export case** ngoài cửa sổ duyệt dùng để chạy lại export cho các case đã duyệt.
- Bản desktop này dùng suite đã cấu hình trong profile. Tạo suite theo nhóm hiện vẫn dùng cấu hình hiện tại của repo.

## Dừng lượt chạy

Bấm **Dừng** dưới khung log để kết thúc runner đang chạy và các tiến trình do lượt đó khởi động. Emulator đã mở trước lượt chạy vẫn mở. Chờ trạng thái **Đã dừng** trước khi chạy lại. Lượt đã dừng có thể để lại evidence chưa đầy đủ và dữ liệu app đã thay đổi.

## Phạm vi bản này

Giao diện và runner bridge tách riêng. Đây là ZIP portable dùng môi trường Windows sẵn có. Chưa có bộ cài tích hợp Android SDK hay giao diện duyệt case trực quan.
